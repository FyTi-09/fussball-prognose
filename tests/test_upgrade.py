"""Regressionstests für die Modell- und Datenvalidierung."""
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from prognose import bewertung, ki, quoten
from prognose.daten import Datenbestand, Spiel
from prognose.namen import aehnlichkeit


@pytest.mark.parametrize("p", [[-1, 50, 51], [float("nan"), 50, 50],
                               [float("inf"), 50, 50], [True, 50, 49], [0, 0, 0]])
def test_ki_ungueltige_wahrscheinlichkeiten(p):
    e = [{"id": 1, "artikel": []}]
    assert ki._pruefe({"spiele": [{"id": 1, "wahrscheinlichkeiten": p}]}, e, "Test")[1]["p"] is None


def test_ki_fehlerhafte_struktur():
    assert ki._pruefe({"spiele": None}, [], "Test") == {}
    assert ki._pruefe({"spiele": [None, "x", 1]}, [], "Test") == {}


def test_reservemannschaften():
    assert aehnlichkeit("Hannover 96", "Hannover 96 II") == 0
    assert aehnlichkeit("Borussia Dortmund II", "Dortmund II") > 0.8


def test_quoten_nicht_endlich():
    assert quoten._wahrscheinlichkeiten("nan", 3, 4) is None
    assert quoten._wahrscheinlichkeiten(2, float("inf"), 4) is None


def test_quotenarchiv_vor_anpfiff(tmp_path, monkeypatch):
    monkeypatch.setattr(quoten, "ARCHIV_DATEI", tmp_path / "archiv.json")
    t = datetime(2026, 8, 1, 18, tzinfo=timezone.utc)
    s = Spiel(7, "bl3", 2026, 1, t, 1, 2, None, None, False)
    bestand = Datenbestand([s], [], {})
    p = (0.5, 0.3, 0.2)
    assert quoten.archiv_vor_anpfiff(bestand, {7: p}, t - timedelta(hours=1)) == {}
    s.tore_heim, s.tore_gast, s.beendet = 1, 0, True
    assert quoten.archiv_vor_anpfiff(bestand, {7: (0.1, 0.2, 0.7)}, t + timedelta(hours=2)) == {7: p}


def test_kalibrierung():
    erg = bewertung.kennzahlen([{"p": [0.6, 0.3, 0.1], "tipp": [1, 0], "h": 1, "g": 0}])
    assert erg["kalibrierung"][0] == [{"n": 1, "prognose": 0.6, "real": 1.0}]
    assert erg["kalibrierung"][1][0]["real"] == 0.0


def test_dynamisches_modell_keine_zukunft():
    from prognose.alternativ import Dynamisch
    t = datetime(2026, 8, 1, 18, tzinfo=timezone.utc)
    vergangen = Spiel(1, "bl3", 2026, 1, t-timedelta(days=7), 1, 2, 1, 2, True)
    laufend = Spiel(2, "bl3", 2026, 2, t-timedelta(minutes=40), 1, 2, 5, 0, True)
    zukunft = Spiel(3, "bl3", 2026, 3, t+timedelta(days=7), 1, 2, 0, 9, True)
    a = Dynamisch([vergangen], t)
    b = Dynamisch([vergangen, laufend, zukunft], t)
    assert b.n == 1
    assert np.allclose(a.matrix(zukunft), b.matrix(zukunft))
    assert np.isclose(b.matrix(zukunft).sum(), 1)
    assert np.all(b.matrix(zukunft) >= 0)


def test_dynamisch_fehlende_xg_nicht_null():
    from prognose.alternativ import Dynamisch
    t = datetime(2026, 8, 1, 18, tzinfo=timezone.utc)
    vergangen = Spiel(1, "bl3", 2026, 1, t-timedelta(days=7), 1, 2, 3, 0, True)
    assert np.allclose(Dynamisch([vergangen], t).matrix(vergangen), Dynamisch([vergangen], t, xg={99:(0,0)}).matrix(vergangen))
