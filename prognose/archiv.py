"""Eingefrorene Prognosen: Was hat das Tool VOR dem Anpfiff gesagt?

Bei jedem Lauf wird für jedes noch nicht angepfiffene Spiel die aktuelle
Prognose gespeichert (spätere Läufe überschreiben frühere). Sobald das Spiel
angepfiffen ist, bleibt der letzte Stand für immer stehen. So entsteht eine
ehrliche Trefferquote ohne Rückschau-Effekte.

Varianten, die gegeneinander antreten:
* endprognose – was die Seite anzeigt (Modell, ggf. mit Quoten gemischt)
* modell      – das reine Rechenmodell
* markt       – nur Buchmacherquoten (wenn vorhanden)
* ki          – der eigene Tipp der KI
* kicktipp    – Tipp mit den meisten erwarteten Kicktipp-Punkten
* tipprunde   – der Tipp aus dem Tab Tipprunde (Kicktipp-Regel, Buchmacher voll
                genutzt) – also das, was man tatsächlich abgibt
"""
from __future__ import annotations

import json
import os
import hashlib
from datetime import datetime
from tempfile import NamedTemporaryFile

from . import config, labor, diagnose, freigabe
from .bewertung import grundregel, kennzahlen
from .daten import Datenbestand, jetzt

DATEI = config.DATEN / "archiv" / "prognosen.json"
VARIANTEN = ["endprognose", "kicktipp", "tipprunde", "modell", "markt", "ki"]


def lade() -> dict[str, dict]:
    if DATEI.exists():
        return json.loads(DATEI.read_text(encoding="utf-8"))
    return {}


def speichere(archiv: dict):
    DATEI.parent.mkdir(parents=True, exist_ok=True)
    # Atomar ersetzen: Ein abgebrochener Lauf darf das Archiv nicht zerstören.
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=DATEI.parent, delete=False) as tmp:
        name = tmp.name
        try:
            json.dump(archiv, tmp, ensure_ascii=False, indent=0)
            tmp.flush()
            os.fsync(tmp.fileno())
        except BaseException:
            tmp.close()
            os.unlink(name)
            raise
    try:
        os.replace(name, DATEI)
    finally:
        if os.path.exists(name):
            os.unlink(name)


# Nur tatsächlich gespeicherte Stände innerhalb von 6 Stunden VOR dem
# jeweiligen Stichtag; keine nachträgliche Rekonstruktion aus alten Buckets.
HORIZONTE = labor.HORIZONTE
TOLERANZ_H = 6  # abwärtskompatibel für 72/24h


def snapshot_gueltig(snapshot: dict, anstoss: datetime, horizont: int) -> bool:
    try:
        zeit = datetime.fromisoformat(snapshot["zeit"])
        h = (anstoss - zeit).total_seconds() / 3600
        return horizont <= h <= horizont + labor.TOLERANZEN.get(horizont,TOLERANZ_H)
    except (ValueError, KeyError, TypeError):
        return False


def aktualisiere(bestand: Datenbestand, prognosen: dict[int, dict], ki: dict[str, dict]) -> dict:
    archiv = lade()
    nun = jetzt()
    version = os.environ.get('GITHUB_SHA') or hashlib.sha256(b''.join(p.read_bytes() for p in sorted(config.WURZEL.joinpath('prognose').glob('*.py')))).hexdigest()[:16]
    for s in bestand.spiele:
        if s.saison != config.AKTUELLE_SAISON or s.id not in prognosen or s.gespielt or s.anstoss <= nun:
            continue
        p = prognosen[s.id]
        alt = archiv.get(str(s.id), {})
        if (alt.get("anstoss"), alt.get("heim"), alt.get("gast")) != (s.anstoss.isoformat(), s.heim_id, s.gast_id):
            alt = {}
        varianten = {
            "endprognose": {"p": p["p"], "tipp": p["tipp"]},
            "modell": {"p": p["p_modell"], "tipp": p["tipp_modell"]},
        }
        if p.get("tipp_kicktipp"):
            varianten["kicktipp"] = {"p": p["p"], "tipp": p["tipp_kicktipp"]}
        if p.get("tipp_tipprunde"):
            varianten["tipprunde"] = {"p": p.get("p_markt") or p["p"], "tipp": p["tipp_tipprunde"]}
            if p.get("tipprunde_erw") is not None:
                varianten["tipprunde"]["erw"] = p["tipprunde_erw"]
                varianten["tipprunde"]["exakt_chance"] = p["tipprunde_exakt_chance"]
        if p.get("p_markt"):
            varianten["markt"] = {"p": p["p_markt"], "tipp": p.get("tipp_markt")}
        for name, v in p.get("labor",{}).items():
            varianten["labor_"+name] = v
        k = ki.get(str(s.id))
        if k and k.get("tipp") and labor.zeit_vor(k.get("stand"),min(s.anstoss,nun)):
            varianten["ki"] = {"p": k.get("p"), "tipp": k["tipp"], "stand": k["stand"]}
        elif labor.zeit_vor(alt.get("varianten",{}).get("ki",{}).get("stand"),s.anstoss):
            varianten["ki"] = alt["varianten"]["ki"]
        stunden = (s.anstoss - nun).total_seconds() / 3600
        horizont = 'unter_1h' if stunden <= 1 else '1_bis_6h' if stunden <= 6 else '6_bis_24h' if stunden <= 24 else 'ueber_24h'
        snapshots = dict(alt.get('snapshots', {}))
        snapshots[horizont] = {'zeit': nun.isoformat(), 'version': version, 'varianten': varianten}
        # Fester Stichtag: jüngsten beobachteten Stand VOR der Grenze halten.
        # Sobald die Grenze überschritten ist, bleibt dieser Eintrag unverändert.
        fix = dict(alt.get("stichtage", {}))
        for h in HORIZONTE:
            if h <= stunden <= h + labor.TOLERANZEN[h]:
                kandidat = {"zeit": nun.isoformat(), "version": version, "varianten": varianten, "markt_info":p.get("markt_info"), "tor_markt":p.get("tor_markt"), "aufstellung":p.get("aufstellung_vor_anpfiff"), "aufstellungsvergleich":p.get("aufstellungsvergleich"), "personal_basis":p.get("personal_basis"), "regel":[4,3,2], "einstellungen":p.get("modell_info")}
                alt_fix = fix.get(str(h), {})
                if not snapshot_gueltig(alt_fix, s.anstoss, h) or datetime.fromisoformat(alt_fix["zeit"]) <= nun:
                    fix[str(h)] = kandidat
        archiv[str(s.id)] = {
            "liga": s.liga, "saison": s.saison, "spieltag": s.spieltag,
            "anstoss": s.anstoss.isoformat(), "heim": s.heim_id, "gast": s.gast_id,
            "gespeichert": nun.isoformat(), "varianten": varianten,
            "modell_version": version, "snapshots": snapshots, "stichtage": fix,
            "markt_info":p.get("markt_info"), "tor_markt":p.get("tor_markt"), "aufstellung":p.get("aufstellung_vor_anpfiff"), "aufstellungsvergleich":p.get("aufstellungsvergleich"), "personal_basis":p.get("personal_basis"), "regel":[4,3,2], "einstellungen":p.get("modell_info"),
        }
    speichere(archiv)
    return archiv


def auswertung(bestand: Datenbestand, archiv: dict) -> dict:
    """Trefferquote der eingefrorenen Prognosen je Variante und Liga."""
    ergebnisse = {str(s.id): s for s in bestand.spiele if s.gespielt}
    zeilen = []
    for sid, e in archiv.items():
        s = ergebnisse.get(sid)
        if not s or not labor.zeit_vor(e.get("gespeichert"),s.anstoss):
            continue
        zeilen.append((e, s))
    erg = {"n": len(zeilen), "je_liga": {}, "gesamt": {}}

    def sammle(filter_fn):
        aus = {}
        basis = []
        for v in VARIANTEN:
            eintraege = [{"p": e["varianten"][v].get("p"), "tipp": e["varianten"][v]["tipp"],
                          "h": s.tore_heim, "g": s.tore_gast}
                         for e, s in zeilen if filter_fn(e) and v in e["varianten"]
                         and e["varianten"][v].get("tipp")]
            if eintraege:
                aus[v] = kennzahlen(eintraege)
            if v == "endprognose":
                basis = eintraege
        if basis:
            aus["grundregel"] = grundregel(basis)
        return aus

    erg["gesamt"] = sammle(lambda e: True)
    for liga in config.LIGEN:
        erg["je_liga"][liga] = sammle(lambda e, l=liga: e["liga"] == l)
    erg["direktvergleich"] = {}
    for liga in config.LIGEN:
        gruppe = [(e, s) for e, s in zeilen if s.liga == liga]
        ref = "tipprunde" if "tipprunde" in erg["je_liga"][liga] else "kicktipp"
        erg["direktvergleich"][liga] = {
            name: labor.gepaart(gruppe, name, ref) for name in ("modell", "markt", "ki")
        }
    # Gleiche Spielmenge für den direkten 72/24h-Vergleich; fehlende Stände
    # bleiben fehlend. Ungepaarte Abdeckung separat ausweisen.
    def stichtage(liga=None):
        gruppe = [(e, s) for e, s in zeilen if liga is None or s.liga == liga]
        verfuegbar = {str(h): 0 for h in (72,24)}
        paare = []
        for e, s in gruppe:
            werte = {}
            for h in (72,24):
                snap = e.get("stichtage", {}).get(str(h), {})
                if snapshot_gueltig(snap, s.anstoss, h):
                    v = snap.get("varianten", {}).get("endprognose", {})
                    if v.get("tipp"):
                        verfuegbar[str(h)] += 1
                        werte[str(h)] = {"p": v.get("p"), "tipp": v["tipp"],
                                         "h": s.tore_heim, "g": s.tore_gast}
            if len(werte) == 2:
                paare.append(werte)
        return {"n_gesamt": len(gruppe), "abdeckung": verfuegbar, "n_paare": len(paare),
                "vergleich": {str(h): kennzahlen([p[str(h)] for p in paare]) for h in (72,24)}}
    erg["stichtage"] = {"gesamt": stichtage(), "je_liga": {l: stichtage(l) for l in config.LIGEN}}
    # Alle Zeitfenster getrennt auswerten, 72/24 zusätzlich gepaart für Kicktipp.
    erg["labor"] = labor.auswertung(zeilen)
    erg["fehleranalyse"] = diagnose.auswertung(zeilen)
    erg["freigabe"]=freigabe.bericht(zeilen)
    erg["tipp_stichtage"] = {}
    for liga in ("gesamt", *config.LIGEN):
        gruppe = [(e,s) for e,s in zeilen if liga=="gesamt" or s.liga==liga]
        fenster, paare = {str(h):[] for h in HORIZONTE}, []
        for e,s in gruppe:
            werte={}
            for h in HORIZONTE:
                snap=e.get("stichtage",{}).get(str(h),{})
                v=snap.get("varianten",{}).get("tipprunde",{})
                if snapshot_gueltig(snap,s.anstoss,h) and v.get("tipp"):
                    wert={"p":v.get("p"),"tipp":v["tipp"],"h":s.tore_heim,"g":s.tore_gast}
                    fenster[str(h)].append(wert)
                    werte[h]=wert
            if 72 in werte and 24 in werte:
                paare.append(werte)
        erg["tipp_stichtage"][liga]={"n":len(gruppe),"fenster":{h:kennzahlen(v) for h,v in fenster.items()},
            "marktvergleich": marktvergleich(gruppe), "n_paare_72_24":len(paare),"vergleich_72_24":{str(h):kennzahlen([v[h] for v in paare]) for h in (72,24)}}
    # die letzten Spiele zum Durchsehen
    zeilen.sort(key=lambda x: x[1].anstoss, reverse=True)
    erg["letzte"] = [{
        "id": s.id, "liga": s.liga, "spieltag": s.spieltag, "heim": s.heim_id, "gast": s.gast_id,
        "ergebnis": [s.tore_heim, s.tore_gast],
        "tipps": {v: e["varianten"][v]["tipp"] for v in VARIANTEN
                  if v in e["varianten"] and e["varianten"][v].get("tipp")},
    } for e, s in zeilen[:120]]
    return erg


def verlauf(e, spiel):
    """Nur beobachtete Endprognosen für diese konkrete Ansetzung."""
    if (e.get("heim"), e.get("gast")) != (spiel.heim_id, spiel.gast_id):
        return []
    if e.get("anstoss") != spiel.anstoss.isoformat():
        return []
    result = {}

    def add(snap, h=None):
        try:
            zeit = datetime.fromisoformat(snap["zeit"])
            p = snap["varianten"]["endprognose"]["p"]
            if zeit < spiel.anstoss and len(p) == 3 and all(0 <= v <= 1 for v in p):
                result[zeit] = {"stunden": h, "zeit": snap["zeit"], "p": p}
        except (ValueError, KeyError, TypeError):
            return

    for snap in e.get("snapshots", {}).values():
        add(snap)
    add({"zeit": e.get("gespeichert"), "varianten": e.get("varianten")})
    for h in HORIZONTE:
        snap = e.get("stichtage", {}).get(str(h), {})
        if snapshot_gueltig(snap, spiel.anstoss, h):
            add(snap, h)
    return [result[t] for t in sorted(result)]


def marktvergleich(gruppe):
    """Gemeinsame Stichprobe mit belegtem Abruf an allen vier Stichtagen."""
    zeiten = (72, 24, 6, 1)
    voll = []
    abdeckung = {str(h): 0 for h in zeiten}
    for e, s in gruppe:
        if (e.get("anstoss"), e.get("heim"), e.get("gast")) != (
                s.anstoss.isoformat(), s.heim_id, s.gast_id):
            continue
        werte = {}
        for h in zeiten:
            snap = e.get("stichtage", {}).get(str(h), {})
            if not snapshot_gueltig(snap, s.anstoss, h):
                continue
            info = snap.get("markt_info") or {}
            v = snap.get("varianten", {}).get("tipprunde", {})
            if info.get("zeitart") != "abruf" or not v.get("tipp"):
                continue
            try:
                if datetime.fromisoformat(info["stand"]) > datetime.fromisoformat(snap["zeit"]):
                    continue
                p = v["p"]
                if (len(p) != 3 or len(info["p"]) != 3 or not abs(sum(p)-1) < .002
                        or not all(0 <= a <= 1 and abs(a-b) <= .0001 for a, b in zip(p, info["p"]))):
                    continue
            except (TypeError, KeyError, ValueError):
                continue
            abdeckung[str(h)] += 1
            werte[h] = dict(p=p, tipp=v["tipp"], h=s.tore_heim, g=s.tore_gast)
        if len(werte) == len(zeiten):
            voll.append(werte)
    return {"n": len(voll), "abdeckung": abdeckung,
            "vergleich": {str(h): kennzahlen([w[h] for w in voll]) for h in zeiten}}
