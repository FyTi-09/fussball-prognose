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
import random
import math

from . import config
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
    tmp = DATEI.with_suffix('.tmp')
    tmp.write_text(json.dumps(archiv, ensure_ascii=False, indent=0), encoding="utf-8")
    tmp.replace(DATEI)


def aktualisiere(bestand: Datenbestand, prognosen: dict[int, dict], ki: dict[str, dict]) -> dict:
    archiv = lade()
    nun = jetzt()
    version = os.environ.get('GITHUB_SHA') or hashlib.sha256(b''.join(p.read_bytes() for p in sorted(config.WURZEL.joinpath('prognose').glob('*.py')))).hexdigest()[:16]
    for s in bestand.spiele:
        if s.saison != config.AKTUELLE_SAISON or s.id not in prognosen or s.anstoss <= nun:
            continue
        p = prognosen[s.id]
        alt = archiv.get(str(s.id), {})
        varianten = {
            "endprognose": {"p": p["p"], "tipp": p["tipp"]},
            "modell": {"p": p["p_modell"], "tipp": p["tipp_modell"]},
        }
        if p.get("tipp_kicktipp"):
            varianten["kicktipp"] = {"p": p["p"], "tipp": p["tipp_kicktipp"]}
        if p.get("tipp_tipprunde"):
            varianten["tipprunde"] = {"p": p.get("p_markt") or p["p"], "tipp": p["tipp_tipprunde"]}
        if p.get("p_markt"):
            varianten["markt"] = {"p": p["p_markt"], "tipp": p.get("tipp_markt")}
        k = ki.get(str(s.id))
        if k and k.get("tipp"):
            varianten["ki"] = {"p": k.get("p"), "tipp": k["tipp"]}
        elif alt.get("varianten", {}).get("ki"):
            varianten["ki"] = alt["varianten"]["ki"]
        stunden = (s.anstoss - nun).total_seconds() / 3600
        horizont = 'unter_1h' if stunden <= 1 else '1_bis_6h' if stunden <= 6 else '6_bis_24h' if stunden <= 24 else 'ueber_24h'
        snapshots = dict(alt.get('snapshots', {}))
        snapshots[horizont] = {'zeit': nun.isoformat(), 'version': version, 'varianten': varianten}
        archiv[str(s.id)] = {
            "liga": s.liga, "saison": s.saison, "spieltag": s.spieltag,
            "anstoss": s.anstoss.isoformat(), "heim": s.heim_id, "gast": s.gast_id,
            "gespeichert": nun.isoformat(timespec="minutes"), "varianten": varianten,
            "modell_version": version, "snapshots": snapshots,
        }
    speichere(archiv)
    return archiv


def auswertung(bestand: Datenbestand, archiv: dict) -> dict:
    """Trefferquote der eingefrorenen Prognosen je Variante und Liga."""
    ergebnisse = {str(s.id): s for s in bestand.spiele if s.gespielt}
    zeilen = []
    for sid, e in archiv.items():
        s = ergebnisse.get(sid)
        if not s:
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
    erg['fair'] = faire_auswertung(zeilen)
    erg['horizonte'] = horizont_auswertung(zeilen)
    erg['fair_je_liga'] = {l: faire_auswertung([(e,s) for e,s in zeilen if e['liga']==l]) for l in config.LIGEN}
    erg['horizonte_je_liga'] = {l: horizont_auswertung([(e,s) for e,s in zeilen if e['liga']==l]) for l in config.LIGEN}
    for liga in config.LIGEN:
        erg["je_liga"][liga] = sammle(lambda e, l=liga: e["liga"] == l)
    # die letzten Spiele zum Durchsehen
    zeilen.sort(key=lambda x: x[1].anstoss, reverse=True)
    erg["letzte"] = [{
        "id": s.id, "liga": s.liga, "spieltag": s.spieltag, "heim": s.heim_id, "gast": s.gast_id,
        "ergebnis": [s.tore_heim, s.tore_gast],
        "tipps": {v: e["varianten"][v]["tipp"] for v in VARIANTEN
                  if v in e["varianten"] and e["varianten"][v].get("tipp")},
    } for e, s in zeilen[:120]]
    return erg


def _zeile(v, s):
    return {"p": v.get("p"), "tipp": v["tipp"], "h": s.tore_heim, "g": s.tore_gast}


def faire_auswertung(zeilen):
    """Paarweise Vergleiche auf exakt derselben Spielmenge."""
    from .bewertung import kicktipp_punkte
    erg = {}
    for name in VARIANTEN:
        if name == 'endprognose':
            continue
        paare = [(e['varianten']['endprognose'], e['varianten'][name], s) for e,s in zeilen
                 if e.get('varianten',{}).get('endprognose',{}).get('tipp') and e['varianten'].get(name,{}).get('tipp')]
        if not paare:
            continue
        a = [_zeile(x,s) for x,y,s in paare]
        b = [_zeile(y,s) for x,y,s in paare]
        # Block-Bootstrap nach ISO-Woche berücksichtigt gemeinsame Spieltags-Effekte.
        gruppen = {}
        for x,y,s in paare:
            k = s.anstoss.isocalendar()[:2]
            gruppen.setdefault(k, []).append(kicktipp_punkte(y['tipp'],s.tore_heim,s.tore_gast)-kicktipp_punkte(x['tipp'],s.tore_heim,s.tore_gast))
        bloecke = list(gruppen.values())
        ci = None
        if len(bloecke) >= 8:
            rng = random.Random(42)
            werte = []
            for _ in range(1000):
                sample = rng.choices(bloecke,k=len(bloecke))
                werte.append(sum(map(sum,sample))/sum(map(len,sample)))
            werte.sort()
            ci = [round(werte[25],4),round(werte[974],4)]
        erg[name] = {'basis': kennzahlen(a), 'variante': kennzahlen(b), 'punkte_delta_ci95': ci, 'wochen':len(bloecke)}
    return erg


def horizont_auswertung(zeilen):
    """Nur nachweislich vor Anpfiff gespeicherte Snapshots; keine Rückdatierung."""
    gruppen = {}
    for e,s in zeilen:
        for name, snap in e.get('snapshots',{}).items():
            try:
                zeit = datetime.fromisoformat(snap['zeit'])
                h = (s.anstoss-zeit).total_seconds()/3600
            except (TypeError, ValueError, KeyError):
                continue
            if h <= 0:
                continue
            k = 'unter_1h' if h <= 1 else '1_bis_6h' if h <= 6 else '6_bis_24h' if h <= 24 else 'ueber_24h'
            if k != name:
                continue
            for v, p in snap.get('varianten',{}).items():
                if p.get('tipp'):
                    gruppen.setdefault(k,{}).setdefault(v,[]).append(_zeile(p,s))
    return {k:{v:kennzahlen(z) for v,z in varianten.items()} for k,varianten in gruppen.items()}


def prognoseverlauf(eintrag, anstoss):
    """Archivierte Endprognosen nach Beobachtungszeit, maximal eine je Zeitfenster."""
    snapshots = eintrag.get("snapshots") or {}
    if not snapshots and eintrag.get("gespeichert"):
        snapshots = {"alt": {"zeit": eintrag["gespeichert"], "varianten": eintrag.get("varianten", {})}}
    staende = []
    for snap in snapshots.values():
        try:
            zeit = datetime.fromisoformat(snap["zeit"])
            prognose = snap["varianten"]["endprognose"]
            p, tipp = prognose["p"], prognose["tipp"]
            if zeit >= anstoss or len(p) != 3 or len(tipp) != 2:
                continue
            if not all(type(w) in (float, int) and 0 <= w <= 1 for w in p):
                continue
            if not all(type(t) is int and t >= 0 for t in tipp):
                continue
        except (KeyError, ValueError, TypeError):
            continue
        staende.append((zeit, {"zeit": zeit.isoformat(), "p": p, "tipp": tipp}))
    return [stand for _, stand in sorted(staende, key=lambda paar: paar[0])]
