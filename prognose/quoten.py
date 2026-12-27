"""Buchmacherquoten als zusätzliche Information.

Quellen:
* football-data.co.uk (kostenlos, ohne Schlüssel): Quoten vergangener Spiele und
  eine Datei mit den kommenden Spielen der 1. und 2. Bundesliga.
* The Odds API (kostenloser Schlüssel, optional): aktuelle Quoten aller drei Ligen.

Aus Quoten werden Wahrscheinlichkeiten: 1/Quote, dann so skaliert, dass die
Summe 1 ergibt (das entfernt die Marge des Buchmachers).
"""
from __future__ import annotations

import csv
import io
import math
import time
from datetime import datetime, timezone

import requests

from . import config
from .daten import Datenbestand, Spiel
from .namen import ordne_spiel_zu

FD = "https://www.football-data.co.uk"
SITZUNG = requests.Session()
SITZUNG.headers["User-Agent"] = "fussball-prognose (privates Hobbyprojekt)"
# Nur aktuelle, tatsächlich beobachtete Quellen; nie historische Quoten als Live-Abruf ausgeben.
BEOBACHTUNGEN: dict[int, dict] = {}
TOR_MAERKTE: dict[int, dict] = {}
HISTORISCHE_MAERKTE: dict[int, dict] = {}


def _get_text(url: str) -> str | None:
    for i in range(3):
        try:
            r = SITZUNG.get(url, timeout=40)
            if r.status_code == 404:
                return None
            r.raise_for_status()
            return r.content.decode("utf-8-sig", errors="replace")
        except requests.RequestException:
            time.sleep(2 * (i + 1))
    return None


def _wahrscheinlichkeiten(h, d, a) -> tuple[float, float, float] | None:
    try:
        q = [float(h), float(d), float(a)]
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(x) and x > 1.0 for x in q):
        return None
    inv = [1 / x for x in q]
    s = sum(inv)
    return inv[0] / s, inv[1] / s, inv[2] / s


def _zweiweg(a,b):
    try:
        q1,q2=float(a),float(b)
        if not all(math.isfinite(x) and x>1 for x in (q1,q2)):
            return None
        return (1/q1)/(1/q1+1/q2)
    except (ValueError,TypeError):
        return None


def _handicap(z):
    """Nur zusammengehörige dokumentierte Football-Data-Spalten."""
    try:
        linie=float(z.get("AHh"))
        if not math.isfinite(linie) or abs(linie)>8 or abs(linie*4-round(linie*4))>1e-8:
            return None
        p=_zweiweg(z.get("AvgAHH"),z.get("AvgAHA"))
        return {"linie":linie,"p_heim":p} if p is not None else None
    except (ValueError,TypeError):
        return None


def _datum(text: str) -> datetime | None:
    for fmt in ("%d/%m/%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(text.strip(), fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _kandidaten(spiele: list[Spiel], liga: str, tag: datetime) -> list[Spiel]:
    return [s for s in spiele if s.liga == liga
            and abs((s.anstoss - tag).total_seconds()) < 2 * 86400]


def _zeilen_zuordnen(zeilen, liga, bestand: Datenbestand, erg: dict, abruf=None):
    nach_liga = [s for s in bestand.spiele if s.liga == liga]
    for z in zeilen:
        tag = _datum(z.get("Date", ""))
        if not tag:
            continue
        p = None
        for pre in ("Avg", "B365", "BW", "PS"):
            p = _wahrscheinlichkeiten(z.get(f"{pre}H"), z.get(f"{pre}D"), z.get(f"{pre}A"))
            if p:
                break
        if not p:
            continue
        s = ordne_spiel_zu(z.get("HomeTeam", ""), z.get("AwayTeam", ""),
                           _kandidaten(nach_liga, liga, tag), bestand.teams)
        if s:
            erg[s.id] = p
            over = _zweiweg(z.get("Avg>2.5"),z.get("Avg<2.5"))
            if over is None:
                over = _zweiweg(z.get("B365>2.5"),z.get("B365<2.5"))
            ah=_handicap(z)
            if abruf is not None and not s.gespielt and abruf<s.anstoss and (over is not None or ah is not None):
                TOR_MAERKTE[s.id]={"ueber25":over,"handicap":ah,"stand":abruf.isoformat(),"quelle":"football-data fixtures"}
            if abruf is None and s.gespielt:
                closing=_wahrscheinlichkeiten(z.get("AvgCH"),z.get("AvgCD"),z.get("AvgCA"))
                HISTORISCHE_MAERKTE[s.id]={"frueher_1x2":p,"schluss_1x2":closing,"frueher_ueber25":over,"frueher_handicap":ah}

 
def historisch(bestand: Datenbestand) -> dict[int, tuple[float, float, float]]:
    """Spiel-ID -> Markt-Wahrscheinlichkeiten (Heim, Remis, Gast) für 1. und 2. BL."""
    BEOBACHTUNGEN.clear()
    TOR_MAERKTE.clear()
    HISTORISCHE_MAERKTE.clear()
    erg: dict[int, tuple] = {}
    saisons = sorted({s.saison for s in bestand.spiele})
    config.ROH.mkdir(parents=True, exist_ok=True)
    for liga, info in config.LIGEN.items():
        code = info.get("football_data")
        if not code:
            continue
        for saison in saisons:
            kurz = f"{saison % 100:02d}{(saison + 1) % 100:02d}"
            datei = config.ROH / f"fd_{code}_{saison}.csv"
            if datei.exists() and saison < config.AKTUELLE_SAISON:
                text = datei.read_text(encoding="utf-8")
            else:
                text = _get_text(f"{FD}/mmz4281/{kurz}/{code}.csv")
                if text and saison < config.AKTUELLE_SAISON:
                    datei.write_text(text, encoding="utf-8")
            if text:
                _zeilen_zuordnen(list(csv.DictReader(io.StringIO(text))), liga, bestand, erg)
    # kommende Spiele (wird freitags und dienstags aktualisiert)
    text = _get_text(f"{FD}/fixtures.csv")
    if text:
        stand = datetime.now(timezone.utc)
        neu = {}
        zeilen = list(csv.DictReader(io.StringIO(text)))
        for liga, info in config.LIGEN.items():
            if info.get("football_data"):
                _zeilen_zuordnen([z for z in zeilen if z.get("Div") == info["football_data"]],
                                 liga, bestand, neu, abruf=stand)
        erg.update(neu)
        for s in bestand.spiele:
            if s.id in neu and not s.gespielt and stand < s.anstoss:
                BEOBACHTUNGEN[s.id] = {"quelle":"football-data fixtures","stand":stand.isoformat(),"p":list(neu[s.id]),"zeitart":"abruf"}
    return erg


ODDS_API_SPEICHER = config.DATEN / "quoten_aktuell.json"
ODDS_API_ABSTAND_H = 8   # höchstens alle 8 Stunden abfragen: ~3 × 3 × 30 = 270 der 500 Freiabfragen/Monat


ARCHIV_DATEI = config.DATEN / "quoten_vor_anpfiff.json"


def archiv_vor_anpfiff(bestand: Datenbestand, quoten: dict, jetzt=None, beobachtungen=None) -> dict:
    """Letzter tatsächlich beobachteter Vor-Anpfiff-Stand je Spiel; nie nachträglich überschreiben."""
    import json
    nun = jetzt or datetime.now(timezone.utc)
    try:
        bisher = json.loads(ARCHIV_DATEI.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        bisher = {}
    spiele = {s.id: s for s in bestand.spiele}
    for sid, p in quoten.items():
        s = spiele.get(sid)
        if s and not s.gespielt and nun < s.anstoss and len(p) == 3 and all(math.isfinite(x) and 0 <= x <= 1 for x in p) and abs(sum(p) - 1) < 0.002:
            info = beobachtungen.get(sid) if beobachtungen is not None else {"stand":nun.isoformat(),"quelle":"direkter Abruf"}
            if not info:
                continue
            try:
                stand = datetime.fromisoformat(info["stand"])
                if not stand <= nun or not stand < s.anstoss:
                    continue
                if "p" in info and tuple(info["p"]) != tuple(p):
                    continue
                alt = bisher.get(str(sid), {})
                if alt.get("stand") and datetime.fromisoformat(alt["stand"]) > stand:
                    continue
            except (ValueError, KeyError, TypeError):
                continue
            bisher[str(sid)] = {"p": list(p), "stand": stand.isoformat(), "anstoss": s.anstoss.isoformat(), "liga": s.liga, "quelle":info.get("quelle"),"info":info}
    ARCHIV_DATEI.parent.mkdir(parents=True, exist_ok=True)
    tmp = ARCHIV_DATEI.with_suffix(".tmp")
    tmp.write_text(json.dumps(bisher, ensure_ascii=False), encoding="utf-8")
    tmp.replace(ARCHIV_DATEI)
    erg = {}
    for sid, eintrag in bisher.items():
        try:
            s = spiele.get(int(sid))
            if s and s.gespielt and datetime.fromisoformat(eintrag["stand"]) < s.anstoss:
                erg[s.id] = tuple(eintrag["p"])
        except (ValueError, KeyError, TypeError):
            continue
    return erg


def sichere_aktuelle(bestand, markt, nun):
    """Kein historischer oder nach Anpfiff beobachteter Markt für offene Spiele.
    Bei Quellenausfall nur nachweislich beobachtete, hinreichend frische Werte
    mit identischem Anstoß wiederverwenden. Abrufzeit bleibt unverändert."""
    import json
    from datetime import timedelta
    try:
        archiv = json.loads(ARCHIV_DATEI.read_text(encoding="utf-8"))
    except (OSError,ValueError):
        archiv={}
    aus=dict(markt)
    for s in bestand.spiele:
        if s.gespielt:
            continue
        if s.anstoss<=nun:
            # keine neu abrufbaren In-play-Quoten als Pre-Match-Markt
            aus.pop(s.id,None)
            continue
        info=BEOBACHTUNGEN.get(s.id)
        p=aus.get(s.id)
        def gültig(v, p):
            try:
                zeit=datetime.fromisoformat(v["stand"])
                maxalter=48 if v.get("quelle")=="football-data fixtures" else 24
                return (zeit<=nun< s.anstoss and nun-zeit<=timedelta(hours=maxalter)
                        and len(p)==3 and all(math.isfinite(x) and 0<=x<=1 for x in p)
                        and abs(sum(p)-1)<.002)
            except (TypeError,ValueError,KeyError):
                return False
        if info and gültig(info,p) and tuple(info.get("p",[]))==tuple(p):
            continue
        alt=archiv.get(str(s.id),{})
        ap=alt.get("p")
        if alt.get("anstoss")==s.anstoss.isoformat() and gültig(alt,ap):
            aus[s.id]=tuple(ap)
            BEOBACHTUNGEN[s.id]={**(alt.get("info") or {}),"p":ap,"stand":alt["stand"],"quelle":alt.get("quelle"),"cache_fallback":True}
        else:
            aus.pop(s.id,None)
            BEOBACHTUNGEN.pop(s.id,None)
    return aus


def aktuell_odds_api(bestand: Datenbestand) -> dict[int, tuple[float, float, float]]:
    """Aktuelle Quoten aller drei Ligen über The Odds API (nur mit Schlüssel).

    Die Seite läuft stündlich; damit das kostenlose Kontingent reicht, wird die API
    nur alle ODDS_API_ABSTAND_H Stunden gefragt und dazwischen der Speicher genutzt."""
    if not config.ODDS_API_KEY:
        return {}
    import json
    from datetime import timedelta
    try:
        alt = json.loads(ODDS_API_SPEICHER.read_text(encoding="utf-8"))
        stand = datetime.fromisoformat(alt["stand"])
        if timedelta(0) <= datetime.now(timezone.utc) - stand < timedelta(hours=ODDS_API_ABSTAND_H):
            offen = {s.id for s in bestand.spiele if not s.gespielt}
            erg = {int(k): tuple(v) for k, v in alt["quoten"].items() if int(k) in offen}
            for sid,p in erg.items():
                meta = alt.get("beobachtungen",{}).get(str(sid),{})
                BEOBACHTUNGEN[sid] = {**meta,"quelle":"The Odds API","stand":meta.get("stand",stand.isoformat()),"p":list(p),"zeitart":"abruf"}
            return erg
    except (OSError, ValueError, KeyError):
        pass
    erg = _odds_api_abfragen(bestand)
    # Auch ein leerer Abruf wird zwischengespeichert, damit Winterpause/Fehler
    # nicht stündlich drei neue API-Anfragen auslösen.
    ODDS_API_SPEICHER.parent.mkdir(parents=True,exist_ok=True)
    tmp=ODDS_API_SPEICHER.with_suffix(".tmp")
    tmp.write_text(json.dumps(
        {"stand": datetime.now(timezone.utc).isoformat(timespec="minutes"),
         "quoten": {str(k): list(v) for k, v in erg.items()},
         "beobachtungen": {str(k): BEOBACHTUNGEN[k] for k in erg if k in BEOBACHTUNGEN}}), encoding="utf-8")
    tmp.replace(ODDS_API_SPEICHER)
    return erg


def _odds_api_abfragen(bestand: Datenbestand) -> dict[int, tuple[float, float, float]]:
    erg = {}
    for liga, info in config.LIGEN.items():
        try:
            r = SITZUNG.get(
                f"https://api.the-odds-api.com/v4/sports/{info['odds_api']}/odds",
                params={"apiKey": config.ODDS_API_KEY, "regions": "eu",
                        "markets": "h2h", "oddsFormat": "decimal"},
                timeout=30)
            r.raise_for_status()
            daten = r.json()
        except (requests.RequestException, ValueError) as e:
            print(f"  The Odds API ({liga}) nicht erreichbar: {type(e).__name__}")
            continue
        nach_liga = [s for s in bestand.spiele if s.liga == liga and not s.gespielt]
        for ev in daten:
            heim, gast = ev.get("home_team", ""), ev.get("away_team", "")
            probs = []
            anbieter = []
            summen = {"h":[],"d":[],"a":[]}
            for bm in ev.get("bookmakers", []):
                for markt in bm.get("markets", []):
                    if markt.get("key") != "h2h":
                        continue
                    q = {o.get("name"):o.get("price") for o in markt.get("outcomes", [])}
                    for k,n in (("h",heim),("d","Draw"),("a",gast)):
                        if n in q and isinstance(q[n],(int,float)) and math.isfinite(q[n]) and q[n]>1:
                            summen[k].append(q[n])
                    p_b = _wahrscheinlichkeiten(q.get(heim),q.get("Draw"),q.get(gast))
                    if p_b:
                        probs.append(p_b)
                        anbieter.append({"name":bm.get("key"),"aktualisiert":markt.get("last_update") or bm.get("last_update")})
            if not all(summen.values()):
                continue
            # Produktionsmethode unverändert; Konsens pro Anbieter nur als Testkandidat.
            p = _wahrscheinlichkeiten(*(sum(v)/len(v) for v in summen.values()))
            konsens = [sum(v[i] for v in probs)/len(probs) for i in range(3)] if probs else None
            try:
                tag = datetime.fromisoformat(ev["commence_time"].replace("Z", "+00:00"))
            except (KeyError, ValueError):
                continue
            s = ordne_spiel_zu(heim, gast, _kandidaten(nach_liga, liga, tag), bestand.teams)
            if s and p and s.anstoss > datetime.now(timezone.utc):
                erg[s.id] = p
                BEOBACHTUNGEN[s.id] = {"quelle":"The Odds API","stand":datetime.now(timezone.utc).isoformat(),"p":list(p),"zeitart":"abruf","anbieter":anbieter,"konsens_test":konsens}
    return erg


def mische(p_modell, p_markt, gewicht: float):
    """Gewichtetes Mittel aus Modell- und Markt-Wahrscheinlichkeiten."""
    if not p_markt or gewicht <= 0:
        return p_modell
    return tuple((1 - gewicht) * m + gewicht * q for m, q in zip(p_modell, p_markt))
