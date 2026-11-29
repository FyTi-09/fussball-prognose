from datetime import datetime, timezone

import pytest

from prognose.daten import Spiel
from prognose.statistik import kennzahlen, vorjahre

T = datetime(2024, 8, 1, tzinfo=timezone.utc)


def sp(i, h, g, saison=2024, liga="bl1"):
    return Spiel(i, liga, saison, 1, T, 1, 2, h, g, True)


def test_kennzahlen():
    k = kennzahlen([sp(1, 2, 1), sp(2, 1, 1), sp(3, 0, 2), sp(4, 2, 1)])
    assert k["n"] == 4
    assert k["tore_schnitt"] == pytest.approx(10 / 4)
    assert k["anteile"] == [0.5, 0.25, 0.25]
    assert k["ueber25"] == 0.5                 # 2:1 und 2:1
    assert k["beide_treffen"] == 0.75          # 2:1, 1:1, 2:1
    assert list(k["ergebnisse"])[0] == "2:1" and k["ergebnisse"]["2:1"] == 0.5


def test_vorjahre_nur_abgeschlossene_saisons_der_liga():
    spiele = [sp(1, 1, 0, 2025), sp(2, 3, 0, 2026), sp(3, 0, 0, 2025, "bl2"), sp(4, 2, 2, 2020)]
    v = vorjahre(spiele, "bl1", 2026)
    assert v["saisons"] == [2021, 2022, 2023, 2024, 2025]
    assert v["n"] == 1 and v["tore_schnitt"] == 1.0


def test_leer():
    assert kennzahlen([]) == {"n": 0}
