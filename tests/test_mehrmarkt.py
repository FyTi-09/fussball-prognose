import numpy as np
import pytest
from prognose import mehrmarkt,quoten
from prognose.modell import ergebnis_matrix,tendenz

@pytest.mark.parametrize("linie,gewinn,verlust",[(0,0,0),(.25,.5,0),(-.25,0,.5),(.5,1,0),(-.5,0,1)])
def test_handicap_remis(linie,gewinn,verlust):
    w,l=mehrmarkt.handicap_anteile((11,11),linie)
    assert w[1,1]==gewinn
    assert l[1,1]==verlust

def test_mehrmarkt_passende_zielwerte():
    m=ergebnis_matrix(1.7,1.1,-.04)
    z=ergebnis_matrix(1.9,1.2,-.08)
    i,j=np.indices(m.shape)
    w,l=mehrmarkt.handicap_anteile(m.shape,-.75)
    q=(z*w).sum()/((z*w).sum()+(z*l).sum())
    p=tendenz(z)
    over=z[i+j>=3].sum()
    btts=z[(i>0)&(j>0)].sum()
    x=mehrmarkt.kalibriere(m,p,{"handicap":{"linie":-.75,"p_heim":q},"ueber25":over,"btts":btts})
    assert x is not None
    assert np.allclose(tendenz(x),p,atol=2e-5)
    assert x[i+j>=3].sum()==pytest.approx(over,abs=2e-5)
    assert x[(i>0)&(j>0)].sum()==pytest.approx(btts,abs=2e-5)
    assert (x*w).sum()/((x*w).sum()+(x*l).sum())==pytest.approx(q,abs=2e-5)

def test_widerspruch_und_falsche_linie():
    m=ergebnis_matrix(1.5,1.1,-.04)
    assert mehrmarkt.kalibriere(m,[.6,.2,.2],{"handicap":{"linie":-.5,"p_heim":.1}}) is None
    assert mehrmarkt.kalibriere(m,[.6,.2,.2],{"handicap":{"linie":.3,"p_heim":.5}}) is None

def test_csv_handicap():
    assert quoten._handicap({"AHh":"-0.75","AvgAHH":"1.9","AvgAHA":"1.9"})=={"linie":-.75,"p_heim":.5}
    assert quoten._handicap({"AHh":"0.3","AvgAHH":"1.9","AvgAHA":"1.9"}) is None
    assert quoten._handicap({"AHh":"0.5","AvgAHH":"1.9"}) is None

def test_temperatur():
    m=ergebnis_matrix(1.5,1.1,-.04)
    assert mehrmarkt.temperatur(m,.85).max()>m.max()
    assert mehrmarkt.temperatur(m,1.15).sum()==pytest.approx(1)
