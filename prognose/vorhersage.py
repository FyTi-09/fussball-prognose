"""Vom Datenbestand zur fertigen Prognose eines Spiels.

* trainiere(): baut die Trainingsdaten bis zu einem Stichtag und passt das Modell an.
* prognose(): Ergebnis-Matrix, Prozente, Tipp und Begründung für ein Spiel.
"""
from __future__ import annotations

import itertools
import math
from datetime import datetime, timedelta

import numpy as np

from . import config
from .daten import Datenbestand, Spiel
from .einfluesse import Einfluesse
from .modell import LIGEN, Modell, Trainingsdaten, anpassen, ergebnis_matrix, tendenz, zeitgewicht
from .quoten import mische


def trainiere(bestand: Datenbestand, einfl: Einfluesse, stichtag: datetime,
              start: np.ndarray | None = None) -> tuple[Modell, np.ndarray]:
    grenze = stichtag - timedelta(days=365 * (config.TRAININGS_VORJAHRE + 1))
    spiele = [s for s in bestand.spiele if s.gespielt and grenze <= s.anstoss < stichtag]
    team_ids: list[int] = []
    index: dict[int, int] = {}
    letzte_liga: dict[int, int] = {}
    for s in spiele:  # chronologisch -> am Ende steht die jüngste Liga
        for t in (s.heim_id, s.gast_id):
            if t not in index:
                index[t] = len(team_ids)
                team_ids.append(t)
            letzte_liga[t] = LIGEN.index(s.liga)
    k = len(einfl.aktiv)
    xh = np.zeros((len(spiele), k))
    xg = np.zeros((len(spiele), k))
    for i, s in enumerate(spiele):
        if k:
            xh[i], xg[i] = einfl.vektoren(s)
    daten = Trainingsdaten(
        heim=np.array([index[s.heim_id] for s in spiele]),
        gast=np.array([index[s.gast_id] for s in spiele]),
        liga=np.array([LIGEN.index(s.liga) for s in spiele]),
        tore_h=np.array([s.tore_heim for s in spiele], dtype=float),
        tore_g=np.array([s.tore_gast for s in spiele], dtype=float),
        gewicht=zeitgewicht([s.anstoss for s in spiele], stichtag),
        x_heim=xh, x_gast=xg,
    )
    if config.SCHUSS_ANTEIL > 0:
        daten.ziel_h, daten.ziel_g = verdiente_tore(spiele, daten.tore_h, daten.tore_g,
                                                    config.SCHUSS_ANTEIL)
    team_liga = np.array([letzte_liga[t] for t in team_ids])
    return anpassen(daten, team_ids, team_liga, list(einfl.aktiv), start)


def verdiente_tore(spiele: list[Spiel], tore_h: np.ndarray, tore_g: np.ndarray,
                   anteil: float) -> tuple[np.ndarray, np.ndarray]:
    """Mischung aus echten Toren und Toren, die nach Schüssen aufs Tor 'verdient' waren.

    Umrechnung: Tore je Schuss aufs Tor aus denselben (vergangenen) Trainingsspielen.
    Spiele ohne Schussdaten (3. Liga) behalten ihre echten Tore."""
    mit = np.array([s.schuesse_tor is not None for s in spiele])
    if not mit.any():
        return tore_h, tore_g
    sh = np.array([s.schuesse_tor[0] if s.schuesse_tor else 0 for s in spiele], dtype=float)
    sg = np.array([s.schuesse_tor[1] if s.schuesse_tor else 0 for s in spiele], dtype=float)
    quote = (tore_h[mit].sum() + tore_g[mit].sum()) / max(sh[mit].sum() + sg[mit].sum(), 1.0)
    zh = np.where(mit, (1 - anteil) * tore_h + anteil * quote * sh, tore_h)
    zg = np.where(mit, (1 - anteil) * tore_g + anteil * quote * sg, tore_g)
    return zh, zg


def passe_matrix_an(m: np.ndarray, ziel: tuple[float, float, float]) -> np.ndarray:
    """Skaliert die Ergebnis-Matrix so, dass sie die gemischten 1X2-Prozente trifft."""
    alt = tendenz(m)
    m = m.copy()
    unten = np.tril(np.ones_like(m, dtype=bool), -1)   # Heimsiege
    diag = np.eye(len(m), dtype=bool)
    oben = np.triu(np.ones_like(m, dtype=bool), 1)     # Gastsiege
    for maske, a, z in ((unten, alt[0], ziel[0]), (diag, alt[1], ziel[1]), (oben, alt[2], ziel[2])):
        if a > 0:
            m[maske] *= z / a
    return m / m.sum()


def waehle_tipp(m: np.ndarray) -> tuple[int, int]:
    """Wahrscheinlichster Spielstand innerhalb der wahrscheinlichsten Tendenz."""
    p = tendenz(m)
    t = int(np.argmax(p))
    maske = [np.tril(np.ones_like(m, dtype=bool), -1), np.eye(len(m), dtype=bool),
             np.triu(np.ones_like(m, dtype=bool), 1)][t]
    werte = np.where(maske, m, -1)
    x, y = np.unravel_index(int(np.argmax(werte)), m.shape)
    return int(x), int(y)


def kicktipp_erwartung(m: np.ndarray, max_tipp: int = 5) -> np.ndarray:
    """Erwartete Kicktipp-Punkte (4 exakt / 3 Tordifferenz / 2 Tendenz) für jeden Tipp a:b.

    Wie bei Kicktipp gibt es bei Unentschieden keine Tordifferenz-Punkte."""
    n = len(m)
    i, j = np.indices((n, n))
    diff = i - j
    tend = np.sign(diff)
    erw = np.zeros((max_tipp + 1, max_tipp + 1))
    for a in range(max_tipp + 1):
        for b in range(max_tipp + 1):
            gleiche_tend = tend == np.sign(a - b)
            gleiche_diff = (diff == a - b) & (a != b)
            exakt = (i == a) & (j == b)
            erw[a, b] = (4 * m[exakt].sum() + 3 * m[gleiche_diff & ~exakt].sum()
                         + 2 * m[gleiche_tend & ~gleiche_diff & ~exakt].sum())
    return erw


def waehle_kicktipp(m: np.ndarray) -> tuple[tuple[int, int], float]:
    """Tipp mit den meisten erwarteten Kicktipp-Punkten."""
    erw = kicktipp_erwartung(m)
    a, b = np.unravel_index(int(np.argmax(erw)), erw.shape)
    return (int(a), int(b)), float(erw[a, b])


def zerlege(modell: Modell, s: Spiel, xh=None, xg=None) -> dict:
    """Warum kommt diese Prognose heraus? Zerlegt Heim/Remis/Gast in die Beiträge
    der einzelnen Modellteile (Shapley-Werte: faire Aufteilung, Summe = Gesamtwirkung).

    Ausgangslage: zwei durchschnittliche Teams dieser Liga auf neutralem Platz.
    Beiträge in Wahrscheinlichkeit (0..1) für [Heimsieg, Remis, Gastsieg]."""
    li = LIGEN.index(s.liga)
    A, D = modell.liga_angriff[li], modell.liga_abwehr[li]
    ah, dh = modell.staerke(s.heim_id, s.liga)
    ag, dg = modell.staerke(s.gast_id, s.liga)
    # Faktor: (Name, Wirkung auf log(Heimtore), Wirkung auf log(Gasttore), Kennzahl)
    faktoren = [
        ("heimvorteil", float(modell.heimvorteil[li]), 0.0, math.exp(modell.heimvorteil[li])),
        ("angriff_heim", ah - A, 0.0, math.exp(ah - A)),
        ("abwehr_gast", -(dg - D), 0.0, math.exp(-(dg - D))),
        ("angriff_gast", 0.0, ag - A, math.exp(ag - A)),
        ("abwehr_heim", 0.0, -(dh - D), math.exp(-(dh - D))),
    ]
    # jeder aktive Einfluss als eigener Faktor (die 4 stärksten einzeln, Rest zusammen)
    if xh is not None and len(modell.beta):
        wirkung = [(name, float(xh[k] * modell.beta[k]), float(xg[k] * modell.beta[k]))
                   for k, name in enumerate(modell.merkmale)]
        wirkung = [w for w in wirkung if abs(w[1]) + abs(w[2]) > 0.005]
        wirkung.sort(key=lambda w: abs(w[1]) + abs(w[2]), reverse=True)
        for name, a, b in wirkung[:4]:
            faktoren.append((f"einfluss_{name}", a, b, None))
        if len(wirkung) > 4:
            faktoren.append(("einfluss_weitere", sum(w[1] for w in wirkung[4:]),
                             sum(w[2] for w in wirkung[4:]), None))
    n = len(faktoren)
    basis = modell.basis + A - D

    def p_fuer(maske) -> np.ndarray:
        lh = basis + sum(f[1] for f, an in zip(faktoren, maske) if an)
        lg = basis + sum(f[2] for f, an in zip(faktoren, maske) if an)
        return np.array(tendenz(ergebnis_matrix(math.exp(lh), math.exp(lg), modell.rho)))

    werte = {m: p_fuer(m) for m in itertools.product((False, True), repeat=n)}
    beitraege = []
    for k, f in enumerate(faktoren):
        phi = np.zeros(3)
        for m, p in werte.items():
            if m[k]:
                continue
            mit = tuple(True if i == k else x for i, x in enumerate(m))
            g = sum(m)
            phi += math.factorial(g) * math.factorial(n - g - 1) / math.factorial(n) * (werte[mit] - p)
        beitraege.append({"art": f[0], "kennzahl": None if f[3] is None else round(f[3], 3),
                          "pp": [round(float(x) * 100, 1) for x in phi]})
    return {"basis": [round(float(x), 4) for x in werte[(False,) * n]], "faktoren": beitraege}


def prognose(modell: Modell, s: Spiel, einfl: Einfluesse,
             markt: tuple | None = None, quoten_gewicht: float = 0.0,
             mit_begruendung: bool = True) -> dict:
    xh, xg = einfl.vektoren(s) if einfl.aktiv else (None, None)
    lam, mu = modell.erwartete_tore(s.heim_id, s.gast_id, s.liga, xh, xg)
    m = ergebnis_matrix(lam, mu, modell.rho)
    p_basis = tendenz(m)
    tipp_markt = list(waehle_tipp(passe_matrix_an(m, markt))) if markt else None
    # Tab Tipprunde (Kicktipp-Regel): Buchmacher voll nutzen, sonst wie Kicktipp-Tipp
    tipp_tipprunde = list(waehle_kicktipp(passe_matrix_an(m, markt))[0]) if markt else None
    p = mische(p_basis, markt, quoten_gewicht) if markt else p_basis
    if p is not p_basis:
        m = passe_matrix_an(m, p)
    p = tendenz(m)
    tipp = waehle_tipp(m)
    kt_tipp, kt_erw = waehle_kicktipp(m)
    flach = [(m[i, j], i, j) for i in range(6) for j in range(6)]
    flach.sort(reverse=True)
    erg = {
        "lam": round(lam, 3), "mu": round(mu, 3), "rho": round(modell.rho, 4),
        "p": [round(x, 4) for x in p],
        "p_modell": [round(x, 4) for x in p_basis],
        "p_markt": [round(x, 4) for x in markt] if markt else None,
        "tipp": list(tipp),
        "tipp_modell": list(waehle_tipp(ergebnis_matrix(lam, mu, modell.rho))),
        "tipp_markt": tipp_markt,
        "top": [{"e": f"{i}:{j}", "p": round(float(w), 4)} for w, i, j in flach[:6]],
        "tipp_kicktipp": list(kt_tipp),
        "tipp_tipprunde": tipp_tipprunde or list(kt_tipp),
        "kicktipp_erw": round(kt_erw, 3),
        "kicktipp_erw_tipp": round(float(kicktipp_erwartung(m)[tipp]), 3) if max(tipp) <= 5 else None,
        "beide_treffen": round(float(m[1:, 1:].sum()), 4),
        "zu_null": [round(float(m[:, 0].sum()), 4), round(float(m[0, :].sum()), 4)],
        "ueber25": round(float(sum(m[i, j] for i in range(len(m)) for j in range(len(m)) if i + j > 2)), 4),
    }
    if mit_begruendung:
        erg["begruendung"] = begruende(modell, s, einfl, p_basis, p, markt, quoten_gewicht)
        erg["warum"] = zerlege(modell, s, xh, xg)
        erg["quoten_gewicht"] = quoten_gewicht if markt else 0.0
    return erg


def begruende(modell, s, einfl, p_basis, p_final, markt, quoten_gewicht) -> list[dict]:
    """Wie stark verschiebt jeder Einfluss die Heimsieg-Chance? (in Prozentpunkten)"""
    gruende = []
    info = einfl.beschreibung(s)
    if einfl.aktiv:
        # Modell ohne jeden Einfluss
        lam0, mu0 = modell.erwartete_tore(s.heim_id, s.gast_id, s.liga)
        p0 = tendenz(ergebnis_matrix(lam0, mu0, modell.rho))
        xh, xg = einfl.vektoren(s)
        for k, name in enumerate(einfl.aktiv):
            if xh[k] == 0 and xg[k] == 0:
                continue
            nur_h = np.zeros_like(xh); nur_g = np.zeros_like(xg)
            nur_h[k], nur_g[k] = xh[k], xg[k]
            l1, m1 = modell.erwartete_tore(s.heim_id, s.gast_id, s.liga, nur_h, nur_g)
            p1 = tendenz(ergebnis_matrix(l1, m1, modell.rho))
            delta = (p1[0] - p0[0]) * 100
            if abs(delta) < 0.5:
                continue
            if name == "ruhetage":
                text = f"Ruhetage: Heim {info['ruhe_heim']:.0f}, Gast {info['ruhe_gast']:.0f}"
            elif name == "nichts_eigen" or name == "nichts_gegner":
                wer = [w for w, f in (("Heim", info["nichts_heim"]), ("Gast", info["nichts_gast"])) if f]
                text = f"{' und '.join(wer)} hat tabellarisch nichts mehr zu spielen"
            else:
                text = name
            gruende.append({"text": text, "heimsieg_pp": round(delta, 1)})
        # doppelte Motivations-Texte zusammenfassen
        gesehen = {}
        for g in gruende:
            if g["text"] in gesehen:
                gesehen[g["text"]]["heimsieg_pp"] = round(gesehen[g["text"]]["heimsieg_pp"] + g["heimsieg_pp"], 1)
            else:
                gesehen[g["text"]] = g
        gruende = list(gesehen.values())
    if markt and quoten_gewicht > 0:
        delta = (p_final[0] - p_basis[0]) * 100
        gruende.append({
            "text": f"Buchmacher sehen Heimsieg bei {markt[0] * 100:.0f} % "
                    f"(Gewicht {quoten_gewicht * 100:.0f} %)",
            "heimsieg_pp": round(delta, 1),
        })
    return gruende
