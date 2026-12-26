"""Optionale xG-Daten: 11footy, CC BY-NC 4.0 (nur nicht-kommerzielle Nutzung).

https://github.com/fm-devlab/11footy-dataset
https://creativecommons.org/licenses/by-nc/4.0/
Nur tatsächlich vorhandene Tracking-xG für beendete Spiele; keine erfundenen
Werte. Keine Spielerprofile oder Rohdaten werden veröffentlicht. Der kleine
abgeleitete Cache speichert Quellenangabe und Release, nicht den SQLite-Dump.
"""
from __future__ import annotations

import hashlib
import json
import lzma
import math
import sqlite3
import tempfile
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

from . import config
from .namen import ordne_spiel_zu

REPO = "fm-devlab/11footy-dataset"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
DATEI = config.DATEN / "xg_11footy.json"
LIGEN = {"bl1": "germany.bundesliga.db.xz", "bl2": "germany.2-bundesliga.db.xz"}
MAX_DOWNLOAD = 100 * 1024 * 1024
MAX_DB = 400 * 1024 * 1024


def _download(url, datei, limit):
    sha = hashlib.sha256()
    n = 0
    with requests.get(url, timeout=(10, 90), stream=True) as r:
        r.raise_for_status()
        with open(datei, "wb") as f:
            for chunk in r.iter_content(1024 * 1024):
                n += len(chunk)
                if n > limit:
                    raise ValueError("11footy-Datei überschreitet Größenlimit")
                sha.update(chunk)
                f.write(chunk)
    return sha.hexdigest()


def _aus_db(db, liga, bestand):
    kandidaten = defaultdict(list)
    for s in bestand.spiele:
        if s.liga == liga and s.gespielt:
            kandidaten[s.anstoss.date()].append(s)
    sql = """
      SELECT m.kickoff_utc, h.name, a.name, m.home_goals, m.away_goals,
             SUM(CASE WHEN s.team_id=m.home_team_id THEN s.xg END),
             SUM(CASE WHEN s.team_id=m.away_team_id THEN s.xg END),
             SUM(CASE WHEN s.team_id=m.home_team_id THEN 1 ELSE 0 END),
             SUM(CASE WHEN s.team_id=m.away_team_id THEN 1 ELSE 0 END),
             COUNT(s.xg), COUNT(*)
      FROM matches m
      JOIN teams h ON h.team_id=m.home_team_id
      JOIN teams a ON a.team_id=m.away_team_id
      JOIN shots s ON s.match_id=m.match_id AND s.layer='tracked'
      WHERE m.home_goals IS NOT NULL AND m.away_goals IS NOT NULL
      GROUP BY m.match_id
    """
    erg = {}
    with sqlite3.connect(Path(db).resolve().as_uri() + "?mode=ro", uri=True) as conn:
        conn.execute("PRAGMA trusted_schema=OFF")
        for dt, h, a, gh, ga, xh, xa, nh, na, nx, n in conn.execute(sql):
            if nh < 3 or na < 3 or nx != n or xh is None or xa is None:
                continue
            if not all(math.isfinite(x) and 0 <= x <= 15 for x in (xh, xa)):
                continue
            try:
                zeit = datetime.fromisoformat(dt.replace("Z", "+00:00"))
                if zeit.tzinfo is None:
                    continue
            except (ValueError, AttributeError):
                continue
            k = [s for tage in (-1, 0, 1)
                 for s in kandidaten.get(zeit.date() + timedelta(days=tage), [])
                 if abs((s.anstoss - zeit).total_seconds()) < 36 * 3600]
            s = ordne_spiel_zu(h, a, k, bestand.teams)
            if s and (s.tore_heim, s.tore_gast) == (gh, ga):
                erg[str(s.id)] = [round(xh, 4), round(xa, 4)]
    return erg


def lade(bestand, erneuern=False):
    nun = datetime.now(timezone.utc)
    try:
        alt = json.loads(DATEI.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        alt = {}
    if erneuern:
        try:
            r = requests.get(API, timeout=(10, 30))
            r.raise_for_status()
            release = r.json()
            tag = release["tag_name"]
            assets = {x["name"]: x["browser_download_url"] for x in release["assets"]}
            def url(name):
                u = assets[name]
                if not u.startswith(f"https://github.com/{REPO}/releases/download/"):
                    raise ValueError("Unbekannte 11footy-Downloadquelle")
                return u
            if tag != alt.get("release"):
                with tempfile.TemporaryDirectory() as tmp:
                    tmp = Path(tmp)
                    _download(url("SHA256SUMS"), tmp / "sums", 1024 * 1024)
                    sums = {p[1].lstrip("*"): p[0] for l in (tmp / "sums").read_text().splitlines()
                            if len(p := l.split(maxsplit=1)) == 2}
                    xg = {}
                    for liga, name in LIGEN.items():
                        komprimiert = tmp / name
                        if _download(url(name), komprimiert, MAX_DOWNLOAD) != sums.get(name):
                            raise ValueError("11footy-Prüfsumme stimmt nicht")
                        db = tmp / "liga.db"
                        n = 0
                        with lzma.open(komprimiert, "rb") as src, open(db, "wb") as dst:
                            while chunk := src.read(1024 * 1024):
                                n += len(chunk)
                                if n > MAX_DB:
                                    raise ValueError("11footy-Datenbank zu groß")
                                dst.write(chunk)
                        xg.update(_aus_db(db, liga, bestand))
                        db.unlink()
                        komprimiert.unlink()
                    if xg:
                        alt = {"quelle": "11footy", "lizenz": "CC BY-NC 4.0",
                               "release": tag, "stand": nun.isoformat(), "spiele": xg}
                        DATEI.parent.mkdir(parents=True, exist_ok=True)
                        temp = DATEI.with_suffix(".tmp")
                        temp.write_text(json.dumps(alt, ensure_ascii=False), encoding="utf-8")
                        temp.replace(DATEI)
        except (requests.RequestException, OSError, ValueError, KeyError, TypeError, sqlite3.Error, lzma.LZMAError) as e:
            print(f"  xG: Import nicht verfügbar ({type(e).__name__}); vorhandener Cache bleibt erhalten")
    erg = {}
    for sid, v in alt.get("spiele", {}).items():
        try:
            if len(v) == 2 and all(math.isfinite(x) and 0 <= x <= 15 for x in v):
                erg[int(sid)] = tuple(v)
        except (ValueError, TypeError):
            continue
    return erg
