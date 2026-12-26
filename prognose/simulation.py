"""Restsaison-Simulation mit Tabellenkriterien nach DFL §2 und DFB §46.

Punkte, Tordifferenz, Tore; bei vollständigem direkten Vergleich: dessen
Gesamttordifferenz, direkte Auswärtstore, alle Auswärtstore. Mehrfachgleichstände
werden über alle betroffenen Teams verglichen. Ein letztes Entscheidungsspiel
wird in der Simulation neutral (50:50 bei zwei Teams) angenähert, nicht gespielt.
Punktabzüge/Lizenzentscheidungen sind ohne separate amtliche Daten nicht enthalten.
"""
from __future__ import annotations

import numpy as np

from . import config
from .daten import Spiel


def _sortiere_gruppen(ordnung, pkt, tore, gegen, heimtore, gasttore, paar, rng=None):
    """Ergänzt direkte Kriterien nur bei tatsächlich vollständigen Duellen."""
    def global_key(i):
        return (pkt[i], tore[i] - gegen[i], tore[i])
    i = 0
    while i < len(ordnung):
        j = i + 1
        while j < len(ordnung) and global_key(ordnung[j]) == global_key(ordnung[i]):
            j += 1
        if j - i > 1:
            gruppe = list(ordnung[i:j])
            komplett = all(paar[a, b] > 0 for a in gruppe for b in gruppe if a != b)
            if komplett:
                def direkt(a):
                    diff = sum(int(heimtore[a, b]) + int(gasttore[b, a]) -
                               int(gasttore[a, b]) - int(heimtore[b, a]) for b in gruppe if b != a)
                    aus = sum(int(gasttore[b, a]) for b in gruppe if b != a)
                    return (diff, aus, int(gasttore[:, a].sum()), rng.random() if rng else -int(a))
                ordnung[i:j] = sorted(gruppe, key=direkt, reverse=True)
            elif rng:
                # Unvollständige Spielpläne: kein erfundener direkter Vergleich.
                ordnung[i:j] = rng.permutation(gruppe)
        i = j
    return ordnung


def tabelle(spiele: list[Spiel], team_ids: list[int]) -> list[dict]:
    idx = {tid: i for i, tid in enumerate(team_ids)}
    T = len(team_ids)
    t = {tid: {"id": tid, "sp": 0, "s": 0, "u": 0, "n": 0, "tore": 0, "gegentore": 0, "pkt": 0}
         for tid in team_ids}
    ht = np.zeros((T, T), dtype=int)
    gt = np.zeros((T, T), dtype=int)
    paar = np.zeros((T, T), dtype=int)
    for s in spiele:
        if not s.gespielt:
            continue
        h, g = t[s.heim_id], t[s.gast_id]
        hi, gi = idx[s.heim_id], idx[s.gast_id]
        ht[hi, gi] += s.tore_heim
        gt[hi, gi] += s.tore_gast
        paar[hi, gi] += 1
        h["sp"] += 1; g["sp"] += 1
        h["tore"] += s.tore_heim; h["gegentore"] += s.tore_gast
        g["tore"] += s.tore_gast; g["gegentore"] += s.tore_heim
        if s.tore_heim > s.tore_gast:
            h["s"] += 1; g["n"] += 1; h["pkt"] += 3
        elif s.tore_heim < s.tore_gast:
            g["s"] += 1; h["n"] += 1; g["pkt"] += 3
        else:
            h["u"] += 1; g["u"] += 1; h["pkt"] += 1; g["pkt"] += 1
    liste = list(t.values())
    pkt = [z["pkt"] for z in liste]
    tore = [z["tore"] for z in liste]
    gegen = [z["gegentore"] for z in liste]
    ordnung = sorted(range(T), key=lambda i: (pkt[i], tore[i]-gegen[i], tore[i]), reverse=True)
    ordnung = _sortiere_gruppen(ordnung, pkt, tore, gegen, ht, gt, paar)
    liste = [liste[i] for i in ordnung]
    for i, z in enumerate(liste, 1):
        z["platz"] = i
    return liste


def simuliere(liga: str, spiele: list[Spiel], matrizen: dict[int, np.ndarray],
              n: int = config.SIMULATIONEN, seed: int = 42, nicht_aufstieg=(),
              unsicherheit_sigma: float = 0.0) -> dict:
    if n <= 0 or not 0 <= unsicherheit_sigma <= 1:
        raise ValueError("Ungültige Simulationsparameter")
    rng = np.random.default_rng(seed)
    team_ids = sorted({t for s in spiele for t in (s.heim_id, s.gast_id)})
    idx = {t: i for i, t in enumerate(team_ids)}
    T = len(team_ids)
    if not T:
        return {}
    pkt = np.zeros((n, T), dtype=np.int16)
    tore = np.zeros_like(pkt); gegen = np.zeros_like(pkt)
    # Nur die Torzahlen je Heim-/Auswärtspaar, für seltene Gleichstände.
    ht = np.zeros((n, T, T), dtype=np.int16)
    gt = np.zeros_like(ht)
    paar = np.zeros((T, T), dtype=np.int16)
    for z in tabelle(spiele, team_ids):
        i = idx[z["id"]]
        pkt[:, i] = z["pkt"]; tore[:, i] = z["tore"]; gegen[:, i] = z["gegentore"]
    for s in spiele:
        if s.gespielt:
            h, g = idx[s.heim_id], idx[s.gast_id]
            ht[:, h, g] += s.tore_heim
            gt[:, h, g] += s.tore_gast
            paar[h, g] += 1
    # Optionale Sensitivität: je Saison ein gemeinsamer, nicht kalibrierter
    # Stärke-Schock pro Team; gleiche Abweichung in allen verbleibenden Spielen.
    szenarien = min(32, n) if unsicherheit_sigma else 1
    grenzen = np.linspace(0, n, szenarien + 1, dtype=int)
    latent = rng.normal(0, unsicherheit_sigma, (szenarien, T)) if unsicherheit_sigma else None
    for s in spiele:
        if s.gespielt:
            continue
        if s.id not in matrizen:
            raise ValueError(f"Fehlende Ergebnismatrix für Spiel {s.id}")
        m = np.asarray(matrizen[s.id], dtype=float)
        if m.ndim != 2 or m.shape[0] != m.shape[1] or not np.isfinite(m).all() or (m < 0).any() or m.sum() <= 0:
            raise ValueError(f"Ungültige Ergebnismatrix für Spiel {s.id}")
        k = m.shape[0]
        h, g = idx[s.heim_id], idx[s.gast_id]
        if latent is None:
            zug = rng.choice(k * k, size=n, p=m.ravel() / m.sum())
        else:
            i, j = np.indices(m.shape)
            zug = np.empty(n, dtype=int)
            for z in range(szenarien):
                delta = np.clip(latent[z, h] - latent[z, g], -1, 1)
                pm = m * np.exp(delta * (i-j))
                lo, hi = grenzen[z:z+2]
                zug[lo:hi] = rng.choice(k*k, size=hi-lo, p=pm.ravel()/pm.sum())
        th, tg = zug // k, zug % k
        ht[:, h, g] += th; gt[:, h, g] += tg
        paar[h, g] += 1
        tore[:, h] += th; gegen[:, h] += tg
        tore[:, g] += tg; gegen[:, g] += th
        pkt[:, h] += np.where(th > tg, 3, np.where(th == tg, 1, 0))
        pkt[:, g] += np.where(tg > th, 3, np.where(th == tg, 1, 0))
    diff = tore - gegen
    reihenfolge = np.lexsort((-tore, -diff, -pkt), axis=1)
    if T > 1:
        p = np.take_along_axis(pkt, reihenfolge, axis=1)
        d = np.take_along_axis(diff, reihenfolge, axis=1)
        t = np.take_along_axis(tore, reihenfolge, axis=1)
        gleich = (p[:, :-1] == p[:, 1:]) & (d[:, :-1] == d[:, 1:]) & (t[:, :-1] == t[:, 1:])
        for r in np.flatnonzero(gleich.any(axis=1)):
            _sortiere_gruppen(reihenfolge[r], pkt[r], tore[r], gegen[r], ht[r], gt[r], paar, rng)
    plaetze = np.empty_like(reihenfolge)
    zeilen = np.arange(n)[:, None]
    plaetze[zeilen, reihenfolge] = np.arange(1, T + 1)
    zonen = config.LIGEN[liga]["zonen"]
    berechtigt = np.array([t not in nicht_aufstieg for t in team_ids])
    aufstiegsplaetze = np.zeros_like(plaetze)
    if liga == "bl3":
        berechtigt_sortiert = berechtigt[reihenfolge]
        aufstiegsplaetze[zeilen, reihenfolge] = np.cumsum(berechtigt_sortiert, axis=1) * berechtigt_sortiert
    erg = {}
    for t, i in idx.items():
        verteilung = np.bincount(plaetze[:, i], minlength=T + 1)[1:] / n
        erg[t] = {
            "punkte_schnitt": round(float(pkt[:, i].mean()), 1),
            "punkte_p10": int(np.percentile(pkt[:, i], 10)),
            "punkte_p90": int(np.percentile(pkt[:, i], 90)),
            "platz_schnitt": round(float(plaetze[:, i].mean()), 2),
            "plaetze": [round(float(x), 4) for x in verteilung],
            "zonen": {name: round(float(np.isin(aufstiegsplaetze[:, i] if liga == "bl3" and name in ("Aufstieg", "Relegation") else plaetze[:, i], p).mean()), 4)
                      for name, p in zonen.items()},
        }
    return erg
