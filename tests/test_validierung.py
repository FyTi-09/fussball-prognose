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
