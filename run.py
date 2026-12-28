"""Ein kompletter Lauf: Daten holen, rechnen, Seite aktualisieren.

Aufruf:
    python run.py              normaler Lauf (Rückwärtstest nur, wenn älter als 7 Tage)
    python run.py --backtest   Rückwärtstest erzwingen
    python run.py --ohne-ki    KI-Teil auslassen
    python run.py --nur-ki     nur den KI-Teil ausführen (z. B. lokal mit Ollama)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import time
from datetime import datetime, timedelta, timezone

from prognose import archiv, aufstellungen, backtest, config, daten, elo, ki, quoten, simulation, statistik, verletzungen, xg, labor, diagnose, adaptiv, personal
from prognose.alternativ import Dynamisch
from prognose.namen import reserve
from prognose.einfluesse import MERKMALE, Einfluesse
from prognose.modell import ergebnis_matrix
from prognose.vorhersage import passe_matrix_an, prognose, trainiere


def lade_einstellungen() -> dict | None:
    datei = config.DATEN / "einstellungen.json"
    if datei.exists():
        return json.loads(datei.read_text(encoding="utf-8"))
    return None


def schreibe(name: str, inhalt) -> None:
    config.SEITE_DATEN.mkdir(parents=True, exist_ok=True)
    (config.SEITE_DATEN / name).write_text(
        json.dumps(inhalt, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def direkter_vergleich(bestand, s, anzahl: int = 6) -> list[dict]:
    """Die letzten Duelle der beiden Teams (Liga und Pokal), neuestes zuerst."""
    paar = {s.heim_id, s.gast_id}
    duelle = [x for x in bestand.spiele + bestand.pokal
              if x.gespielt and {x.heim_id, x.gast_id} == paar and x.anstoss < s.anstoss]
    duelle.sort(key=lambda x: x.anstoss, reverse=True)
    return [{"datum": x.anstoss.date().isoformat(), "heim": x.heim_id, "gast": x.gast_id,
             "erg": [x.tore_heim, x.tore_gast], "pokal": x.liga == config.POKAL}
            for x in duelle[:anzahl]]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backtest", action="store_true")
    ap.add_argument("--ohne-ki", action="store_true")
    ap.add_argument("--nur-ki", action="store_true")
    args = ap.parse_args()
    t0 = time.time()

    print("1) Daten laden …")
    bestand = daten.lade_alles()
    nun = daten.jetzt()
    print(f"   {len(bestand.spiele)} Liga-Spiele, {len(bestand.teams)} Teams")

    print("2) Quoten laden …")
    markt = quoten.historisch(bestand)
    aktuell = quoten.aktuell_odds_api(bestand)
    markt.update(aktuell)   # The Odds API hat Vorrang (aktueller, auch 3. Liga)
    nun = daten.jetzt()  # nach Abruf: keine künstlich vorgezogenen Zeitstempel
    markt = quoten.sichere_aktuelle(bestand,markt,nun)
    markt.update(quoten.archiv_vor_anpfiff(bestand, markt, nun, beobachtungen=quoten.BEOBACHTUNGEN))
    print(f"   {len(markt)} Spiele mit Quoten ({len(aktuell)} aktuell über The Odds API)")

    # Ein reiner KI-Lauf darf beim Erststart ohne Backtest arbeiten.
    einst = lade_einstellungen()
    if args.nur_ki and einst is None:
        print("Keine Einstellungen vorhanden. KI-Vorschau mit reinem Basismodell.")
        einst = {"merkmale": [], "quoten_gewicht": 0.0}
    veraltet = (einst is None or einst.get("validierung_version") != config.VALIDIERUNG_VERSION or datetime.fromisoformat(einst["stand"])
                < nun - timedelta(days=7))
    if (args.backtest or veraltet) and not args.nur_ki:
        print("3) Rückwärtstest (entscheidet, welche Einflüsse helfen) …")
        backtest.lauf(bestand, markt, xg_daten=xg.lade(bestand, erneuern=True), marktphasen=quoten.HISTORISCHE_MAERKTE)
        einst = lade_einstellungen()
    print(f"   Aktive Einflüsse: {einst['merkmale'] or 'keine'}, Quoten-Gewicht: {einst['quoten_gewicht']}, "
          f"Halbwertszeit: {einst.get('halbwertszeit', config.HALBWERTSZEIT_TAGE)} Tage")

    # vom Rückwärtstest gewählte Form-Gewichtung (Halbwertszeit in Tagen)
    config.HALBWERTSZEIT_TAGE = einst.get("halbwertszeit", config.HALBWERTSZEIT_TAGE)
    print("4) Modell anpassen …")
    einfl = Einfluesse(bestand.spiele, bestand.pokal, MERKMALE).mit(einst["merkmale"])
    modell, _ = trainiere(bestand, einfl, nun)
    einfl_prognose = Einfluesse.zeitstand(bestand.spiele,bestand.pokal,einst["merkmale"],nun)

    ensemble_liga = einst.get("ensemble_liga", {})
    alternative = {name: Dynamisch(bestand.spiele, nun, hwz)
                   for name, hwz in (("dynamisch90", 90), ("dynamisch180", 180))
                   if any(e.get("modell") == name for e in ensemble_liga.values())}
    saison_spiele = [s for s in bestand.spiele if s.saison == config.AKTUELLE_SAISON]
    prognosen = {}
    matrizen = {}
    aufstellung_daten = aufstellungen.lade(bestand, nun)
    nun = daten.jetzt()
    zusatz = aufstellungen.bestaetigte_xg(bestand, aufstellung_daten, nun)
    chancen_daten = {**zusatz, **xg.lade(bestand)}
    labor_modelle = labor.modelle(bestand, nun, chancen_daten)
    lernstand=adaptiv.lernstand(bestand,archiv.lade(),nun)
    for s in saison_spiele:
        if s.gespielt:
            continue
        ensemble = ensemble_liga.get(s.liga, {})
        alt = alternative.get(ensemble.get("modell"))
        p = prognose(modell, s, einfl_prognose, markt.get(s.id), einst.get("quoten_gewicht_liga", {}).get(s.liga, einst["quoten_gewicht"]),
                      alternativ=alt.prognose(s) if alt else None, ensemble_gewicht=ensemble.get("gewicht", 0.0))
        if s.anstoss > nun:
            p["markt_info"] = quoten.BEOBACHTUNGEN.get(s.id) or {}
            p["tor_markt"] = quoten.TOR_MAERKTE.get(s.id) or {}
            p["labor"] = labor.kandidaten(p, s, labor_modelle,lernstand)
            p["modell_info"] = {"halbwertszeit":config.HALBWERTSZEIT_TAGE,"merkmale":einst["merkmale"],"quoten_gewicht":p.get("quoten_gewicht"),"ensemble_gewicht":p.get("ensemble_gewicht")}
        prognosen[s.id] = p
        # für die Simulation: Matrix passend zu den (ggf. gemischten) Prozenten
        m = ergebnis_matrix(p["lam"], p["mu"], p["rho"])
        matrizen[s.id] = passe_matrix_an(m, tuple(p["p"]))

    print("5) Verletzungen (API-Football, optional) …")
    ausfaelle = verletzungen.lade(bestand)

    print("6) KI-Teil …")
    if args.ohne_ki:
        ki_daten = ki.lade_gespeichert()
    else:
        ki_daten = ki.lauf(bestand, prognosen, ausfaelle=ausfaelle)
    if args.nur_ki:
        print(f"Fertig (nur KI) in {time.time() - t0:.0f} s")
        return 0

    print("7) Archiv und Trefferquote …")
    # Nur bestätigte, vor Anpfiff beobachtete Aufstellungen als Forschungsdaten.
    bisheriges_archiv=archiv.lade()
    personal_nun=daten.jetzt()
    koeff,personal_info=personal.trainiere(bestand,bisheriges_archiv,personal_nun)
    for s in saison_spiele:
        p = prognosen.get(s.id)
        a = aufstellung_daten.get(str(s.id),{}).get("vor_anpfiff",{})
        if p is not None and labor.zeit_vor(a.get("stand"),s.anstoss):
            p["aufstellung_vor_anpfiff"] = a
            p["aufstellungsvergleich"] = diagnose.aufstellungsvergleich(bestand,bisheriges_archiv,s,a)
            if s.anstoss>personal_nun and personal.vorab(a,s,personal_nun):
                p["personal_basis"]=personal.basis(p)
                neu=personal.matrix(p,a,s,personal_nun,koeff)
                if neu is not None:
                    m,info=neu
                    p.setdefault("labor",{})["personal_v1"]={**labor.variante(m),"info":info}
    arch = archiv.aktualisiere(bestand, prognosen, ki_daten)
    auswertung = archiv.auswertung(bestand, arch)
    auswertung["datenstatus"] = labor.datenstatus(bestand,prognosen,aufstellung_daten,ki_daten,daten.jetzt())
    for liga, status in auswertung["datenstatus"].items():
        aktuell = [s for s in saison_spiele if s.liga == liga]
        fertig = [s for s in aktuell if s.gespielt]
        bald = [s for s in aktuell if not s.gespielt and 0 < (s.anstoss-nun).total_seconds() <= 72*3600]
        status.update(gespielt=len(fertig), xg=sum(s.id in chancen_daten for s in fertig),
                      naechste72=len(bald), markt72=sum(bool(prognosen.get(s.id, {}).get("p_markt")) for s in bald))
    auswertung["adaptiv"]=adaptiv.bericht(lernstand)
    auswertung["personal"]=personal_info
    schreibe("trefferquote.json", auswertung)

    print("8) Elo und Simulation …")
    elo_werte, elo_verlauf = elo.berechne(bestand.spiele)
    index = {"stand": nun.isoformat(timespec="minutes"), "saison": config.AKTUELLE_SAISON,
             "ligen": [], "einstellungen": einst,
             "ki_aktiv": bool(config.GEMINI_API_KEY) or ki.ollama_erreichbar(),
             "quellen": {"odds_api": bool(config.ODDS_API_KEY),
                         "api_football": bool(config.API_FOOTBALL_KEY)},
             # ändert sich mit jeder neuen Programmversion der Seite -> App lädt sich neu
             "version": hashlib.sha1(b"".join((config.SEITE / f).read_bytes()
                                              for f in ("index.html", "app.js", "style.css", "live-math.js", "live-worker.js", "sw.js"))).hexdigest()[:12]}
    for liga, info in config.LIGEN.items():
        spiele = [s for s in saison_spiele if s.liga == liga]
        if not spiele:
            continue
        team_ids = sorted({t for s in spiele for t in (s.heim_id, s.gast_id)})
        nicht_aufstieg = [t for t in team_ids if liga == "bl3" and reserve(bestand.teams[t]["name"])]
        sim = simulation.simuliere(liga, spiele, matrizen, nicht_aufstieg=nicht_aufstieg)
        sensitiv = simulation.simuliere(liga, spiele, matrizen, n=20_000, seed=43, nicht_aufstieg=nicht_aufstieg, unsicherheit_sigma=0.12)
        tab = simulation.tabelle(spiele, team_ids)
        offen = [s for s in spiele if not s.gespielt]
        akt_spieltag = min((s.spieltag for s in offen), default=max(s.spieltag for s in spiele))
        teams = {}
        for t in team_ids:
            verlauf = [v for v in elo_verlauf.get(t, []) if v["saison"] == config.AKTUELLE_SAISON]
            a, d = modell.staerke(t, liga)
            teams[t] = {
                "chancen": labor_modelle["chancen_v1"].profile.get((liga, t)) if "chancen_v1" in labor_modelle else None,
                **bestand.teams[t],
                "elo": round(elo_werte.get(t, 0)),
                "elo_verlauf": [{"st": v["spieltag"], "elo": v["elo"], "e": v["ergebnis"],
                                 "tore": v["tore"], "geg": v["gegner"], "heim": v["heim"]}
                                for v in verlauf],
                "angriff": round(float(a), 3), "abwehr": round(float(d), 3),
                "ausfaelle": ausfaelle.get(t, []),
            }
        spiele_aus = []
        for s in spiele:
            eintrag = {"id": s.id, "st": s.spieltag, "anstoss": s.anstoss.isoformat(),
                       "heim": s.heim_id, "gast": s.gast_id, "beendet": s.beendet,
                       "erg": [s.tore_heim, s.tore_gast] if s.tore_heim is not None else None,
                       "tore": s.tore}
            auf = aufstellung_daten.get(str(s.id), {})
            if auf.get("aufstellung"):
                eintrag["aufstellung"] = auf["aufstellung"]
            if auf.get("live") and not s.gespielt:
                eintrag["live_beobachtet"] = auf["live"]
            if s.id in prognosen:
                eintrag["prognose"] = prognosen[s.id]
                eintrag["info"] = einfl_prognose.beschreibung(s)
                eintrag["h2h"] = direkter_vergleich(bestand, s)
            elif str(s.id) in arch:
                eintrag["prognose_vorher"] = arch[str(s.id)]["varianten"]
            if str(s.id) in ki_daten:
                eintrag["ki"] = ki_daten[str(s.id)]
            eintrag["verlauf"] = archiv.verlauf(arch.get(str(s.id), {}), s)
            spiele_aus.append(eintrag)
        schreibe(f"{liga}.json", {
            "liga": liga, "name": info["name"], "kurz": info["kurz"],
            "saison": config.AKTUELLE_SAISON, "stand": index["stand"],
            "zonen": info["zonen"], "aktueller_spieltag": akt_spieltag,
            "spieltage": max(s.spieltag for s in spiele),
            "teams": teams, "spiele": spiele_aus, "tabelle": tab, "simulation": sim, "simulationen": config.SIMULATIONEN,
            "nicht_aufstieg": nicht_aufstieg, "simulation_sensitivitaet": sensitiv,
            "sensitivitaet_sigma": 0.12, "sensitivitaet_n": 20_000,
            "statistik_vorjahre": statistik.vorjahre(bestand.spiele, liga, config.AKTUELLE_SAISON),
            "liga_staerke": {"angriff": round(float(modell.liga_angriff[list(config.LIGEN).index(liga)]), 3),
                             "abwehr": round(float(modell.liga_abwehr[list(config.LIGEN).index(liga)]), 3)},
        })
        index["ligen"].append({"id": liga, "name": info["name"], "kurz": info["kurz"]})
        print(f"   {info['name']}: Spieltag {akt_spieltag}, {len(offen)} offene Spiele")
    schreibe("index.json", index)
    if (config.DATEN / "backtest.json").exists():
        shutil.copy(config.DATEN / "backtest.json", config.SEITE_DATEN / "backtest.json")
    print(f"Fertig in {time.time() - t0:.0f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
