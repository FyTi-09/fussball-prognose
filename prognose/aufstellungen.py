"""Optionale Aufstellungen und beobachtete Spielminute von API-Football.

Anbieter-IDs werden nach eindeutiger Zuordnung gespeichert. Maximal 12
Aufstellungsabrufe pro UTC-Tag (zusätzlich zu den Verletzungsabrufen).
Keine automatische Veränderung der Siegchancen ohne historischen Nachweis.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import requests

from . import config
from .namen import ordne_spiel_zu

DATEI = config.DATEN / "aufstellungen.json"
API = "https://v3.football.api-sports.io"


def lade(bestand, nun=None):
    nun = nun or datetime.now(timezone.utc)
    try:
        speicher = json.loads(DATEI.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        speicher = {}
    spiele = speicher.setdefault("spiele", {})
    if not config.API_FOOTBALL_KEY:
        return spiele
    tag = nun.date().isoformat()
    budget = speicher.get("budget", {})
    if budget.get("tag") != tag:
        budget = {"tag": tag, "abrufe": 0}
    speicher["budget"] = budget
    kopf = {"x-apisports-key": config.API_FOOTBALL_KEY}
    relevant = [s for s in bestand.spiele if s.saison == config.AKTUELLE_SAISON
                and not s.gespielt and -timedelta(hours=3) <= s.anstoss - nun <= timedelta(hours=2)]
    def hole(params):
        if budget["abrufe"] >= 12:
            return []
        budget["abrufe"] += 1
        try:
            r = requests.get(API + "/fixtures", params=params, headers=kopf, timeout=20)
            r.raise_for_status()
            daten = r.json()
            rest = r.headers.get("x-ratelimit-requests-remaining")
            if rest is not None and int(rest) <= 8:
                budget["abrufe"] = 12
            return daten.get("response", []) if not daten.get("errors") else []
        except (requests.RequestException, ValueError, TypeError):
            return []
    def erfasse(s, f):
        fixture = f.get("fixture") or {}
        teams = f.get("teams") or {}
        sid = str(s.id)
        alt = spiele.get(sid, {})
        if alt.get("anbieter_id") not in (None, fixture.get("id")):
            return
        eintrag = dict(alt, anbieter_id=fixture.get("id"),
                       heim_anbieter_id=(teams.get("home") or {}).get("id"),
                       gast_anbieter_id=(teams.get("away") or {}).get("id"))
        abruf = datetime.now(timezone.utc)
        status = fixture.get("status") or {}
        if status.get("short") in ("1H", "HT", "2H", "ET", "BT", "P") and isinstance(status.get("elapsed"), int):
            tore=f.get("goals") or {}
            rot={"heim":0,"gast":0}
            ereignisse=f.get("events")
            if isinstance(ereignisse,list):
                for ev in ereignisse:
                    if ev.get("type")!="Card" or ev.get("detail") not in ("Red Card","Second Yellow card","Second Yellow Card"):continue
                    tid=(ev.get("team") or {}).get("id")
                    rolle="heim" if tid==eintrag["heim_anbieter_id"] else "gast" if tid==eintrag["gast_anbieter_id"] else None
                    if rolle:rot[rolle]+=1
            eintrag["live"] = {"minute": status["elapsed"], "status": status["short"], "stand": abruf.isoformat(),
                               "extra": status.get("extra"), "xg": live_xg(f),
                               "erg":[tore.get("home"),tore.get("away")], "rot":rot if isinstance(ereignisse,list) else None}
        auf = {}
        for l in f.get("lineups") or []:
            tid = (l.get("team") or {}).get("id")
            rolle = "heim" if tid == eintrag["heim_anbieter_id"] else "gast" if tid == eintrag["gast_anbieter_id"] else None
            if not rolle:
                continue
            start = [{"id": p.get("id"), "name": p.get("name"), "position": p.get("pos")}
                     for x in l.get("startXI") or [] if (p := x.get("player") or {}).get("id") is not None]
            if len(start) == 11 and len({p["id"] for p in start}) == 11:
                auf[rolle] = {"formation": l.get("formation"), "spieler": start, "trainer_id":(l.get("coach") or {}).get("id"), "trainer":(l.get("coach") or {}).get("name")}
        if len(auf) == 2:
            if abruf < s.anstoss and status.get("short") in ("NS","TBD"):
                eintrag["vor_anpfiff"] = {"stand": abruf.isoformat(), "teams": auf,"schiedsrichter":fixture.get("referee")}
            eintrag["aufstellung"] = {"stand": abruf.isoformat(), "teams": auf,"schiedsrichter":fixture.get("referee")}
        spiele[sid] = eintrag
    # Feste IDs bevorzugen; bei erstmaligem Abruf Liga und Datum einschränken.
    for liga in config.LIGEN:
        kandidaten = [s for s in relevant if s.liga == liga]
        for datum in sorted({s.anstoss.date().isoformat() for s in kandidaten if not spiele.get(str(s.id), {}).get("anbieter_id")}):
            for f in hole({"league": config.LIGEN[liga]["api_football"], "season": config.AKTUELLE_SAISON, "date": datum}):
                try:
                    zeit = datetime.fromisoformat(f["fixture"]["date"].replace("Z", "+00:00"))
                    h, g = f["teams"]["home"]["name"], f["teams"]["away"]["name"]
                except (KeyError, ValueError, TypeError, AttributeError):
                    continue
                s = ordne_spiel_zu(h, g, [s for s in kandidaten if abs((s.anstoss - zeit).total_seconds()) < 3600], bestand.teams, schwelle=0.8)
                if s:
                    erfasse(s, f)
    ids = {str(spiele[str(s.id)]["anbieter_id"]): s for s in relevant if spiele.get(str(s.id), {}).get("anbieter_id")}
    keys = list(ids)
    for i in range(0, len(keys), 20):
        for f in hole({"ids": "-".join(keys[i:i+20])}):
            s = ids.get(str((f.get("fixture") or {}).get("id")))
            if s:
                erfasse(s, f)
    # Nach den Live-Abfragen höchstens eine Sammelabfrage je Lauf.
    # Vorab zugeordnete IDs verwenden und das vorhandene Tagesbudget teilen.
    fertig = {}
    for s in bestand.spiele:
        alt = spiele.get(str(s.id), {})
        if (s.gespielt and alt.get("anbieter_id") and not alt.get("endwerte")
                and timedelta(hours=3) <= nun - s.anstoss <= timedelta(days=2)
                and alt.get("xg_tag") != tag):
            fertig[str(alt["anbieter_id"])] = s
    if fertig and budget["abrufe"] < 12:
        for f in hole({"ids": "-".join(list(fertig)[:20])}):
            s = fertig.get(str((f.get("fixture") or {}).get("id")))
            if s is None:
                continue
            alt = spiele[str(s.id)]
            alt["xg_tag"] = tag
            werte = endwerte(s, f, datetime.now(timezone.utc))
            if werte:
                alt["endwerte"] = werte
    DATEI.parent.mkdir(parents=True, exist_ok=True)
    tmp = DATEI.with_suffix(".tmp")
    tmp.write_text(json.dumps(speicher, ensure_ascii=False), encoding="utf-8")
    tmp.replace(DATEI)
    return spiele


def live_xg(f):
    """Nur vollständige Paare aus derselben Fixture-Antwort."""
    werte = {}
    for team in f.get("statistics") or []:
        tid = (team.get("team") or {}).get("id")
        for stat in team.get("statistics") or []:
            if tid and stat.get("type") == "expected_goals":
                try:
                    wert = float(stat.get("value"))
                except (ValueError, TypeError):
                    continue
                if 0 <= wert <= 30:
                    werte[tid] = wert
    ids = [(f["teams"].get(k) or {}).get("id") for k in ("home", "away")]
    if len(set(ids)) == 2 and all(i in werte for i in ids):
        return [werte[i] for i in ids]


def endwerte(s, f, zeit):
    """xG erst nach Spielende und bei übereinstimmenden Ergebnissen sichern."""
    fixture = f.get("fixture") or {}
    if not s.gespielt or (fixture.get("status") or {}).get("short") != "FT":
        return None
    tore = f.get("goals") or {}
    if (tore.get("home"), tore.get("away")) != (s.tore_heim, s.tore_gast):
        return None
    try:
        start = datetime.fromisoformat(fixture["date"])
        if abs(start - s.anstoss) >= timedelta(hours=1) or zeit <= s.anstoss:
            return None
        werte = live_xg(f)
    except (KeyError, ValueError, TypeError, AttributeError):
        return None
    if werte and max(werte) <= 15:
        return {"stand": zeit.isoformat(), "anstoss": s.anstoss.isoformat(),
                "teams": [s.heim_id, s.gast_id], "erg": [s.tore_heim, s.tore_gast], "xg": werte}


def bestaetigte_xg(bestand, cache, nun):
    aus = {}
    for s in bestand.spiele:
        e = cache.get(str(s.id), {}).get("endwerte")
        if not e or not s.gespielt or e.get("anstoss") != s.anstoss.isoformat():
            continue
        try:
            if (e["teams"] == [s.heim_id, s.gast_id] and e["erg"] == [s.tore_heim, s.tore_gast]
                    and s.anstoss < datetime.fromisoformat(e["stand"]) <= nun
                    and len(e["xg"]) == 2 and all(0 <= v <= 15 for v in e["xg"])):
                aus[s.id] = tuple(e["xg"])
        except (ValueError, KeyError, TypeError):
            continue
    return aus
