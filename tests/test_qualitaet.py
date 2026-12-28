from datetime import datetime, timedelta, timezone

from prognose import aufstellungen, tippwahl
from prognose.daten import Spiel, Datenbestand
from prognose.modell import ergebnis_matrix


def test_endwerte_erst_nach_abschluss():
    zeit = datetime(2026, 9, 1, tzinfo=timezone.utc)
    s = Spiel(3, "bl3", 2026, 1, zeit, 1, 2, 1, 0, True)
    bestand = Datenbestand([s], [], {})
    f = {"fixture": {"date": zeit.isoformat(), "status": {"short": "FT"}},
         "teams": {"home": {"id": 9}, "away": {"id": 8}},
         "goals": {"home": 1, "away": 0},
         "statistics": [{"team": {"id": k}, "statistics": [{"type": "expected_goals", "value": v}]}
                        for k, v in [(8, .2), (9, 1.1)]]}
    ende = zeit + timedelta(hours=4)
    cache = {"3": {"endwerte": aufstellungen.endwerte(s, f, ende)}}
    assert aufstellungen.bestaetigte_xg(bestand, cache, ende) == {3: (1.1, .2)}
    assert not aufstellungen.bestaetigte_xg(bestand, cache, zeit)
    f["goals"]["home"] = 0
    assert aufstellungen.endwerte(s, f, ende) is None
    f["goals"]["home"] = 1
    f["fixture"]["status"]["short"] = "2H"
    assert aufstellungen.endwerte(s, f, ende) is None


def test_exaktvergleich_nutzt_nur_fruehere_saisons():
    d = dict(liga="bl1", saison=2024, h=3, g=0, var={"m": (.5, .5, 0)},
             alternative_matrix={"dynamisch90": ergebnis_matrix(3.2, .5, 0)})
    for tore in [0, 3]:
        test = dict(d, saison=2025, h=tore)
        v = tippwahl.exaktvergleich([d]*250+[test], "m", [2024], 2025)["bl1"]
        assert v["gewicht"] == 1 and v["n"] == 1
        assert v["mischung"]["treffer"] == int(tore == 3)
