"""Rückwärtstest: Wie gut hätte das Modell in vergangenen Spielzeiten getippt?

Für jede Spielwoche wird das Modell nur mit den Spielen davor trainiert und
sagt dann die Spiele dieser Woche voraus – genau wie im echten Betrieb.

Gleichzeitig entscheidet der Test, welche Einflüsse wirklich helfen:
* Einflüsse (Ruhetage, Motivation, Form, Elo, Heimstärke, Auf-/Absteiger) werden
  schrittweise ausgewählt: Runde für Runde kommt der Einfluss dazu, der die
  Prognosen am meisten verbessert – bis zur Mindestverbesserung (kein Signifikanztest).
* Für die Buchmacherquoten wird das beste Mischgewicht gesucht (nur 1./2. BL,
  weil es nur dort kostenlose alte Quoten gibt).
* Für die Form wird die beste Halbwertszeit gesucht: Wie schnell verlieren alte
  Spiele an Gewicht? Kurz = aktuelle Form zählt mehr.
Ergebnis: data/einstellungen.json und data/backtest.json (run.py kopiert es auf die Seite)
"""
from __future__ import annotations
from .chancen import vergleich as chancenvergleich

import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone


from . import config, ml, labor, tippwahl
from .alternativ import Dynamisch
from .hierarchie import Hierarchie
from .bewertung import grundregel, kennzahlen
from .daten import Datenbestand
from .einfluesse import MERKMALE, Einfluesse
from .modell import ergebnis_matrix, tendenz
from .quoten import mische
from .vorhersage import passe_matrix_an, trainiere, waehle_kicktipp, waehle_tipp

GEWICHTE = [0.0, 0.2, 0.4, 0.5, 0.6, 0.7, 0.8, 1.0]
MINDEST_VERBESSERUNG = 0.001   # Log-Loss; kleinere Unterschiede gelten als Rauschen
HALBWERTSZEITEN = [90, 120, 180, 240, 365]   # Tage; Standard steht in config


def _teste_halbwertszeit(bestand, einfl, hwz: int, saisons, zeitvektoren=None) -> dict:
    """Rückwärtstest nur des Modells (ohne Quoten) mit einer bestimmten Halbwertszeit."""
    alt = config.HALBWERTSZEIT_TAGE
    config.HALBWERTSZEIT_TAGE = hwz
    try:
        start, eintraege = None, []
        for saison in saisons:
            spiele = [s for s in bestand.spiele if s.saison == saison and s.gespielt]
            for block in _bloecke(spiele):
                stichtag = min(s.anstoss for s in block) - timedelta(hours=1)
                modell, start = trainiere(bestand, einfl, stichtag, start)
                for s in block:
                    if einfl.aktiv and zeitvektoren is not None:
                        ind=[MERKMALE.index(m) for m in einfl.aktiv]
                        xh,xg=(v[ind] for v in zeitvektoren[s.id])
                    else:
                        xh,xg=einfl.vektoren(s) if einfl.aktiv else (None,None)
                    lam, mu = modell.erwartete_tore(s.heim_id, s.gast_id, s.liga, xh, xg)
                    m = ergebnis_matrix(lam, mu, modell.rho)
                    eintraege.append({"p": list(tendenz(m)), "tipp": list(waehle_tipp(m)),
                                      "h": s.tore_heim, "g": s.tore_gast})
        return kennzahlen(eintraege)
    finally:
        config.HALBWERTSZEIT_TAGE = alt


def _bloecke(spiele):
    """Gruppiert Spiele in Wochen Dienstag–Montag (ein Bundesliga-Spieltag)."""
    gruppen = defaultdict(list)
    for s in spiele:
        tag = (s.anstoss - timedelta(days=1)).date()
        gruppen[tag.isocalendar()[:2]].append(s)
    return [gruppen[k] for k in sorted(gruppen)]


def lauf(bestand: Datenbestand, markt: dict, ausgabe: bool = True, xg_daten: dict | None = None, marktphasen: dict | None = None) -> dict:
    saisons = sorted(set(config.BACKTEST_SAISONS))
    if len(saisons) < 2:
        raise ValueError("Mindestens zwei Backtest-Saisons erforderlich")
    test_saison = saisons[-1]
    optimierungs_saisons = saisons[:-1]
    optimierung = lambda d: d["saison"] in optimierungs_saisons
    test = lambda d: d["saison"] == test_saison
    basis = Einfluesse(bestand.spiele, bestand.pokal, MERKMALE)
    wochen = []   # je Woche: (Stichtag, Spiele)
    for saison in config.BACKTEST_SAISONS:
        spiele = [s for s in bestand.spiele if s.saison == saison and s.gespielt]
        bloecke = _bloecke(spiele)
        if ausgabe:
            print(f"  Saison {saison}/{(saison + 1) % 100:02d}: {len(spiele)} Spiele, {len(bloecke)} Wochen")
        wochen += [(min(s.anstoss for s in b) - timedelta(hours=1), b) for b in bloecke]
    datensaetze = [{"id":s.id,"liga": s.liga, "saison": s.saison, "h": s.tore_heim, "g": s.tore_gast,
                    "markt": markt.get(s.id), "var": {}} for _, b in wochen for s in b]

    if not any(test(d) for d in datensaetze) or not any(optimierung(d) for d in datensaetze):
        raise ValueError("Keine ausreichenden Test- und Optimierungsdaten")

    # Vektoren der Testpartien zum gemeinsamen Prognosestichtag, einmal berechnen.
    zeitvektoren = {}
    for stichtag, block in wochen:
        sicht = Einfluesse.zeitstand(bestand.spiele,bestand.pokal,MERKMALE,stichtag)
        zeitvektoren.update({s.id:sicht.vektoren(s) for s in block})

    # Alle Kandidaten verwenden ausschließlich abgeschlossene historische Spiele.
    alternative_namen = ["dynamisch90", "dynamisch180"]
    if xg_daten:
        alternative_namen.append("xg120")
    i = 0
    for stichtag, block in wochen:
        modelle = {
            "dynamisch90": Dynamisch(bestand.spiele, stichtag, 90),
            "dynamisch180": Dynamisch(bestand.spiele, stichtag, 180),
            "hierarchie150": Hierarchie(bestand.spiele,stichtag,150),
        }
        if xg_daten:
            modelle["xg120"] = Dynamisch(bestand.spiele, stichtag, 120, xg=xg_daten)
        for s in block:
            matrizen = {name: m.matrix(s) for name, m in modelle.items()}
            datensaetze[i]["xg_liga"] = bool(xg_daten and s.liga in modelle["xg120"].xg_ligen)
            datensaetze[i]["alternative_matrix"] = matrizen
            datensaetze[i]["alternative"] = {name: tendenz(m) for name,m in matrizen.items()}
            i += 1

    def rechne(merkmale: tuple) -> str:
        """Rückwärtstest einer Auswahl von Einflüssen; Ergebnis landet in datensaetze."""
        name = "+".join(merkmale) or "ohne"
        if name in datensaetze[0]["var"]:
            return name
        einfl, start, i = basis.mit(list(merkmale)), None, 0
        for stichtag, block in wochen:
            modell, start = trainiere(bestand, einfl, stichtag, start)
            for s in block:
                if einfl.aktiv:
                    ind=[MERKMALE.index(m) for m in einfl.aktiv]
                    xh,xg=(v[ind] for v in zeitvektoren[s.id])
                else:
                    xh,xg=None,None
                lam, mu = modell.erwartete_tore(s.heim_id, s.gast_id, s.liga, xh, xg)
                datensaetze[i]["var"][name] = (lam, mu, modell.rho)
                i += 1
        return name

    def eintraege(name, gewicht=0.0, filter_fn=lambda d: True, kicktipp=False, ensemble=None):
        aus = []
        for d in datensaetze:
            if not filter_fn(d):
                continue
            lam, mu, rho = d["var"][name]
            m = ergebnis_matrix(lam, mu, rho)
            variante = (ensemble or {}).get(d["liga"], {})
            if variante.get("gewicht") and variante.get("modell") in d["alternative"]:
                m = passe_matrix_an(m, mische(tendenz(m), d["alternative"][variante["modell"]], variante["gewicht"]))
            w = gewicht.get(d["liga"], 0.0) if isinstance(gewicht, dict) else gewicht
            if w and d["markt"]:
                m = passe_matrix_an(m, mische(tendenz(m), d["markt"], w))
            tipp = waehle_kicktipp(m)[0] if kicktipp else waehle_tipp(m)
            aus.append({"p": list(tendenz(m)), "tipp": list(tipp),
                        "h": d["h"], "g": d["g"]})
        return aus

    # 1) Einflüsse schrittweise auswählen (vorwärts): immer den besten dazunehmen
    bewertung_var = {}

    def bewerte(merkmale):
        name = rechne(tuple(m for m in MERKMALE if m in merkmale))
        if name not in bewertung_var:
            bewertung_var[name] = kennzahlen(eintraege(name, filter_fn=optimierung))
            if ausgabe:
                print(f"    {name}: Log-Loss {bewertung_var[name]['logloss']:.4f}")
        return name

    aktiv: list[str] = []
    aktuell = bewerte(aktiv)
    while True:
        kandidaten = {m: bewerte(aktiv + [m]) for m in MERKMALE if m not in aktiv}
        if not kandidaten:
            break
        m_best = min(kandidaten, key=lambda m: bewertung_var[kandidaten[m]]["logloss"])
        gewinn = bewertung_var[aktuell]["logloss"] - bewertung_var[kandidaten[m_best]]["logloss"]
        if gewinn < MINDEST_VERBESSERUNG:
            break
        aktiv.append(m_best)
        aktuell = kandidaten[m_best]
        if ausgabe:
            print(f"  + {m_best} (besser um {gewinn:.4f})")
    beste = aktuell
    aktiv = [m for m in MERKMALE if m in aktiv]
    # Wirkung jedes einzelnen Einflusses allein (für die Anzeige)
    einzeln = {m: round(bewertung_var["ohne"]["logloss"] - bewertung_var[bewerte([m])]["logloss"], 4)
               for m in MERKMALE}
    varianten = {beste: basis.mit(aktiv)}

    # 2) bestes Quoten-Gewicht (nur Spiele, für die es Quoten gibt)
    mit_markt = lambda d: optimierung(d) and d["markt"] is not None  # noqa: E731
    gewicht_bewertung = {
        str(w): kennzahlen(eintraege(beste, w, mit_markt)) for w in GEWICHTE
    }
    if sum(1 for d in datensaetze if mit_markt(d)) >= 300:
        erlaubt = [w for w in GEWICHTE if w <= config.MAX_QUOTEN_GEWICHT]
        bestes_gewicht = min(erlaubt, key=lambda w: gewicht_bewertung[str(w)]["logloss"])
        if gewicht_bewertung["0.0"]["logloss"] - gewicht_bewertung[str(bestes_gewicht)]["logloss"] \
                < MINDEST_VERBESSERUNG:
            bestes_gewicht = 0.0
    else:
        bestes_gewicht = 0.0

    # 2b) Form: beste Halbwertszeit (nur übernehmen, wenn klar besser als der Standard)
    if ausgabe:
        print("  Form (Halbwertszeit) …")
    hwz_bewertung = {}
    for hwz in HALBWERTSZEITEN:
        if hwz == config.HALBWERTSZEIT_TAGE:
            hwz_bewertung[hwz] = bewertung_var[beste]
        else:
            hwz_bewertung[hwz] = _teste_halbwertszeit(bestand, varianten[beste], hwz, optimierungs_saisons, zeitvektoren)
    beste_hwz = min(hwz_bewertung, key=lambda h: hwz_bewertung[h]["logloss"])
    standard = hwz_bewertung.get(config.HALBWERTSZEIT_TAGE)
    if standard and standard["logloss"] - hwz_bewertung[beste_hwz]["logloss"] < MINDEST_VERBESSERUNG:
        beste_hwz = config.HALBWERTSZEIT_TAGE

    # Gewählte Halbwertszeit tatsächlich für die Endauswertung verwenden.
    if beste_hwz != config.HALBWERTSZEIT_TAGE:
        alt = config.HALBWERTSZEIT_TAGE
        try:
            config.HALBWERTSZEIT_TAGE = beste_hwz
            for d in datensaetze:
                d["var"].pop(beste, None)
            rechne(tuple(aktiv))
        finally:
            config.HALBWERTSZEIT_TAGE = alt

    # Modell- und Ensemblewahl je Liga ausschließlich auf Optimierungsdaten.
    ensembles = {}
    modellvergleich = {}
    for liga in config.LIGEN:
        f_opt = lambda d, l=liga: optimierung(d) and d["liga"] == l
        f_test = lambda d, l=liga: test(d) and d["liga"] == l
        basis_score = kennzahlen(eintraege(beste, filter_fn=f_opt))
        modellvergleich[liga] = {"dixon_coles": kennzahlen(eintraege(beste, filter_fn=f_test))}
        kandidaten = []
        for name in alternative_namen:
            if name == "xg120" and not all(d["xg_liga"] for d in datensaetze if f_test(d)):
                continue  # keine durchgängige xG-Historie in dieser Liga
            for w in (0.25, 0.5, 1.0):
                ein = {liga: {"modell": name, "gewicht": w}}
                score = kennzahlen(eintraege(beste, filter_fn=f_opt, ensemble=ein))
                # xG retrospektiv: nur Vergleich, bis prospektive Datenqualität belegt ist.
                if name != "xg120" and score.get("n", 0) >= 300:
                    kandidaten.append((score["logloss"], name, w))
                modellvergleich[liga][f"{name}_{w}"] = kennzahlen(eintraege(beste, filter_fn=f_test, ensemble=ein))
        if kandidaten:
            score, name, w = min(kandidaten)
            if basis_score["logloss"] - score >= MINDEST_VERBESSERUNG:
                ensembles[liga] = {"modell": name, "gewicht": w}

    for liga, score in ml.vergleiche(datensaetze, beste, optimierung, test).items():
        modellvergleich[liga]['lightgbm'] = score

    weitere_ml=ml.vergleiche_weitere(datensaetze,beste,optimierung,test)

    chancen_test = chancenvergleich(bestand.spiele, xg_daten, test_saison) if xg_daten else {}

    # Gewichte nach Halbwertszeitwahl auf Optimierungsdaten neu bewerten.
    erlaubt = [w for w in GEWICHTE if w <= config.MAX_QUOTEN_GEWICHT]
    gewicht_bewertung = {str(w): kennzahlen(eintraege(beste, w, mit_markt, ensemble=ensembles)) for w in GEWICHTE}
    if sum(mit_markt(d) for d in datensaetze) >= 300:
        bestes_gewicht = min(erlaubt, key=lambda w: gewicht_bewertung[str(w)]["logloss"])
        if gewicht_bewertung["0.0"]["logloss"] - gewicht_bewertung[str(bestes_gewicht)]["logloss"] < MINDEST_VERBESSERUNG:
            bestes_gewicht = 0.0
    gewichte_liga = {}
    kicktipp_gewichte = {}
    for liga in config.LIGEN:
        f_opt = lambda d, l=liga: mit_markt(d) and d["liga"] == l
        if sum(f_opt(d) for d in datensaetze) < 300:
            gewichte_liga[liga] = bestes_gewicht
            continue
        scores = {w: kennzahlen(eintraege(beste, w, f_opt, ensemble=ensembles))["logloss"] for w in erlaubt}
        punkte = {w: kennzahlen(eintraege(beste, w, f_opt, kicktipp=True, ensemble=ensembles))["punkte_schnitt"] for w in erlaubt}
        kandidat = min(scores, key=scores.get)
        gewichte_liga[liga] = kandidat if scores.get(bestes_gewicht, float("inf")) - scores[kandidat] >= MINDEST_VERBESSERUNG else bestes_gewicht
        kicktipp_gewichte[liga] = max(punkte, key=punkte.get)

    # 3) Endauswertung nur auf der nicht zur Auswahl verwendeten Saison
    je_liga = {}
    for liga in config.LIGEN:
        f = lambda d, l=liga: test(d) and d["liga"] == l  # noqa: E731
        final = eintraege(beste, gewichte_liga, f, ensemble=ensembles)
        je_liga[liga] = {
            "modell": kennzahlen(final),
            "kicktipp": kennzahlen(eintraege(beste, gewichte_liga, f, kicktipp=True, ensemble=ensembles)),
            # Tab Tipprunde: Buchmacher voll (wo vorhanden), Kicktipp-optimaler Tipp
            "tipprunde": kennzahlen(eintraege(beste, 1.0, f, kicktipp=True, ensemble=ensembles)),
            "nur_modell_ohne_einfluesse": kennzahlen(eintraege("ohne", 0.0, f)),
            "grundregel": grundregel(final),
            "kicktipp_experiment": kennzahlen(eintraege(beste, kicktipp_gewichte.get(liga, bestes_gewicht), f, kicktipp=True, ensemble=ensembles)),
        }
        if any(test(d) and d["liga"] == liga and d["markt"] is not None for d in datensaetze):
            je_liga[liga]["nur_markt"] = kennzahlen(
                eintraege(beste, 1.0, lambda d, l=liga: test(d) and d["liga"] == l and d["markt"] is not None))
    gesamt = eintraege(beste, gewichte_liga, test, ensemble=ensembles)
    # Retrospektiver, gepaarter Marktphasenvergleich auf der Test-Saison.
    # CSV-Felder sind keine nachgewiesenen 72/24h-Zeitpunkte.
    phasen = {}
    for liga in config.LIGEN:
        frueh, schluss, basis_tore, mehrmarkt = [], [], [], []
        for d in datensaetze:
            if not test(d) or d["liga"]!=liga:
                continue
            q=(marktphasen or {}).get(d["id"],{})
            p0,p1=q.get("frueher_1x2"),q.get("schluss_1x2")
            if not p0:
                continue
            m=ergebnis_matrix(*d["var"][beste])
            def zeile(x):
                return {"p":list(tendenz(x)),"tipp":list(waehle_kicktipp(x)[0]),"h":d["h"],"g":d["g"]}
            a=passe_matrix_an(m,p0)
            if p1:
                frueh.append(zeile(a))
                schluss.append(zeile(passe_matrix_an(m,p1)))
            over=q.get("frueher_ueber25")
            if over is not None:
                b=labor.kalibriere_tore(m,p0,over)
                if b is not None:
                    basis_tore.append(zeile(a))
                    mehrmarkt.append(zeile(b))
        phasen[liga]={"frueher":kennzahlen(frueh),"schluss":kennzahlen(schluss),
                      "1x2_basis":kennzahlen(basis_tore),"1x2_und_ueber25":kennzahlen(mehrmarkt)}
    optimierte_tipps = tippwahl.lauf(datensaetze,beste,ensembles,optimierungs_saisons,test_saison,marktphasen)
    ergebnis = {
        "validierung_version":config.VALIDIERUNG_VERSION,
        "weitere_ml":weitere_ml,
        "chancen_test": chancen_test,
        "tippwahl":optimierte_tipps,
        "exaktvergleich": tippwahl.exaktvergleich(datensaetze, beste, optimierungs_saisons, test_saison),
        "marktphasen":phasen,
        "stand": datetime.now(timezone.utc).isoformat(timespec="minutes"),
        "saisons": [test_saison],
        "optimierungs_saisons": optimierungs_saisons,
        "modellvergleich": modellvergleich,
        "xg_spiele": len(xg_daten or {}),
        "gesamt": {"modell": kennzahlen(gesamt), "grundregel": grundregel(gesamt)},
        "je_liga": je_liga,
        "einfluesse": {
            "getestet": {k: v.get("logloss") for k, v in bewertung_var.items()},
            "einzeln": einzeln,
            "aktiv": aktiv,
            "quoten_gewichte": {k: v.get("logloss") for k, v in gewicht_bewertung.items()},
            "quoten_gewicht": bestes_gewicht,
            "spiele_mit_quoten": sum(1 for d in datensaetze if mit_markt(d)),
            "quoten_gewicht_liga": gewichte_liga,
            "ensemble_liga": ensembles,
            "kicktipp_gewicht_experiment": kicktipp_gewichte,
            "halbwertszeiten": {str(h): v.get("logloss") for h, v in hwz_bewertung.items()},
            "halbwertszeit": beste_hwz,
        },
    }
    einstellungen = {"merkmale": aktiv, "quoten_gewicht": bestes_gewicht, "halbwertszeit": beste_hwz,
                     "stand": ergebnis["stand"], "validierung_version": config.VALIDIERUNG_VERSION, "quoten_gewicht_liga": gewichte_liga, "ensemble_liga": ensembles}
    config.DATEN.mkdir(parents=True, exist_ok=True)
    (config.DATEN / "einstellungen.json").write_text(
        json.dumps(einstellungen, indent=2, ensure_ascii=False), encoding="utf-8")
    # in data/ (wird committet), run.py kopiert es bei jedem Lauf auf die Seite
    (config.DATEN / "backtest.json").write_text(
        json.dumps(ergebnis, ensure_ascii=False), encoding="utf-8")
    return ergebnis


