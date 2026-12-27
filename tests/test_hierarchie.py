from datetime import datetime,timedelta,timezone
import numpy as np
import pytest
from prognose.daten import Spiel
from prognose.hierarchie import Hierarchie
from prognose.modell import ergebnis_matrix,tendenz
from prognose.vorhersage import kicktipp_erwartung
from prognose.bewertung import kicktipp_punkte

T=datetime(2026,12,27,18,tzinfo=timezone.utc)

def spiel(i,liga,h,g,th,tg,tage):
    return Spiel(i,liga,2026,1,T+timedelta(days=tage),h,g,th,tg,th is not None)

def test_hierarchie_zeitgrenze_und_normierung():
    alt=[spiel(i,"bl2",1,2,2,0,-10-i*7) for i in range(12)]
    neu=spiel(99,"bl1",1,3,None,None,2)
    a=Hierarchie(alt,T)
    b=Hierarchie(alt+[spiel(100,"bl1",1,3,0,9,1)],T)
    assert np.allclose(a.matrix(neu),b.matrix(neu))
    assert np.isclose(a.matrix(neu).sum(),1)
    assert np.all(a.matrix(neu)>=0)
    assert a.info(neu)["heim"]["effektive_spiele"]==0
    assert a.info(neu)["heim"]["angriff_prior"]>1
    assert a.info(neu)["gast"]["angriff_prior"]==1

def test_hierarchie_leere_daten():
    neu=spiel(99,"bl3",1,3,None,None,2)
    x=Hierarchie([],T).matrix(neu)
    assert np.isclose(x.sum(),1)
    assert np.isfinite(x).all()

@pytest.mark.parametrize("n,max_tipp",[(2,5),(10,5),(10,10)])
def test_schnelle_punkteformel(n,max_tipp):
    m=ergebnis_matrix(1.7,1.3,-.05,n=n)
    x=kicktipp_erwartung(m,max_tipp)
    for a,b in np.ndindex(x.shape):
        soll=sum(m[i,j]*kicktipp_punkte((a,b),i,j) for i,j in np.ndindex(m.shape))
        assert x[a,b]==pytest.approx(soll,abs=1e-12)
