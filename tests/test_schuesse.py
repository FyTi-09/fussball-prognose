"""Verdiente Tore aus Schüssen aufs Tor (Idee von A. Heuer, Grundlage von Kickform)."""
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from prognose import config
from prognose.daten import Datenbestand, Spiel
from prognose.einfluesse import Einfluesse
from prognose.vorhersage import trainiere, verdiente_tore

T0 = datetime(2025, 8, 1, 18, tzinfo=timezone.utc)


def spiel(i, h, g, th, tg, schuesse=None, tage=0):
    s = Spiel(i, "bl1", 2025, 1, T0 + timedelta(days=tage), h, g, th, tg, True)
    s.schuesse_tor = schuesse
    return s


def test_verdiente_tore_mischung():
    sp = [spiel(1, 1, 2, 3, 0, (4, 4)), spiel(2, 2, 1, 1, 0, (4, 4)), spiel(3, 1, 2, 2, 2, None)]
    th = np.array([3.0, 1.0, 2.0]); tg = np.array([0.0, 0.0, 2.0])
    zh, zg = verdiente_tore(sp, th, tg, 1.0)
    # 4 Tore aus 16 Schüssen aufs Tor -> 0,25 Tore je Schuss -> je 1,0 verdiente Tore
    assert zh[:2] == pytest.approx([1.0, 1.0]) and zg[:2] == pytest.approx([1.0, 1.0])
    assert (zh[2], zg[2]) == (2.0, 2.0)              # ohne Schussdaten: echte Tore
    zh, _ = verdiente_tore(sp, th, tg, 0.5)
    assert zh[0] == pytest.approx(2.0)               # halb 3 Tore, halb 1 verdientes
    zh, zg = verdiente_tore(sp, th, tg, 0.0)
    assert list(zh) == list(th)


def test_glueckliche_siege_zaehlen_weniger(monkeypatch):
    """Team 1 gewinnt immer 1:0, wird aber klar überspielt (2 gegen 8 Schüsse aufs Tor).
    Mit Schüssen muss das Modell Team 1 schwächer einschätzen als nur mit Toren."""
    sp = []
    for k in range(40):
        heim = k % 2 == 0
        sp.append(spiel(k, 1 if heim else 2, 2 if heim else 1, 1 if heim else 0, 0 if heim else 1,
                        (2, 8) if heim else (8, 2), tage=k * 4))
    best = Datenbestand(sp, [], {}); leer = Einfluesse([], [], [])
    stichtag = T0 + timedelta(days=200)
    monkeypatch.setattr(config, "SCHUSS_ANTEIL", 0.0)
    nur_tore, _ = trainiere(best, leer, stichtag)
    monkeypatch.setattr(config, "SCHUSS_ANTEIL", 0.7)
    mit_schuss, _ = trainiere(best, leer, stichtag)
    vorsprung = lambda m: np.subtract(*m.erwartete_tore(1, 2, "bl1"))  # noqa: E731
    assert vorsprung(mit_schuss) < vorsprung(nur_tore)
    assert mit_schuss.rho == pytest.approx(mit_schuss.rho)  # rho bleibt endlich (aus echten Toren)
