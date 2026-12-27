from datetime import datetime, timezone, timedelta
from types import SimpleNamespace
from prognose.bewertung import wilson, kennzahlen
from prognose.archiv import faire_auswertung, horizont_auswertung


def test_wilson():
    assert wilson(0, 0) is None
    lo, hi = wilson(50, 100)
    assert lo < .5 < hi
    assert kennzahlen([{'p':[.5,.2,.3], 'tipp':[2,1],'h':2,'g':1}])['n_wahrscheinlichkeiten'] == 1


def test_paarung_und_horizont():
    s = SimpleNamespace(anstoss=datetime(2026,1,1,tzinfo=timezone.utc),tore_heim=2,tore_gast=1)
    v = {'p':[.5,.2,.3],'tipp':[2,1]}
    e = {'varianten':{'endprognose':v,'markt':v},'snapshots':{'1_bis_6h':{'zeit':(s.anstoss-timedelta(hours=3)).isoformat(),'varianten':{'endprognose':v}}}}
    assert faire_auswertung([(e,s)])['markt']['basis']['n']==1
    assert horizont_auswertung([(e,s)])['1_bis_6h']['endprognose']['n']==1
    e['snapshots']['1_bis_6h']['zeit']=(s.anstoss+timedelta(hours=1)).isoformat()
    assert not horizont_auswertung([(e,s)])


def test_verlauf_zeitfolge_und_altarchiv():
    from prognose.archiv import prognoseverlauf

    anstoss = datetime(2026, 12, 27, 15, tzinfo=timezone.utc)
    varianten = {"endprognose": {"tipp": [1, 0], "p": [.5, .3, .2]}}

    def snapshot(stunden):
        return {"zeit": (anstoss - timedelta(hours=stunden)).isoformat(), "varianten": varianten}

    archiv = {"snapshots": {"nah": snapshot(1), "spaet": snapshot(-1), "frueh": snapshot(12)}}
    assert [s["zeit"] for s in prognoseverlauf(archiv, anstoss)] == [snapshot(12)["zeit"], snapshot(1)["zeit"]]
    alt = {"gespeichert": snapshot(3)["zeit"], "varianten": varianten}
    assert prognoseverlauf(alt, anstoss) == [{"zeit": alt["gespeichert"], **varianten["endprognose"]}]
    assert prognoseverlauf({}, anstoss) == []
