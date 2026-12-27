from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import numpy as np
from prognose import labor, quoten
from prognose.daten import Spiel, Datenbestand

T=datetime(2026,12,27,18,tzinfo=timezone.utc)

def test_kandidaten_normalisiert_und_markt():
    p={"lam":1.5,"mu":1.0,"rho":-.04,"p_modell":[.5,.3,.2],"p_markt":[.6,.25,.15]}
    s=SimpleNamespace(liga="bl1")
    a=labor.kandidaten(p,s,{})
    assert np.isclose(sum(a["dc_punkte"]["p"]),1)
    assert np.allclose(a["markt_100"]["p"],p["p_markt"])
    assert 0<=a["markt_100"]["exakt_chance"]<=1

def test_gepaart_nur_gleiche_spiele():
    s=SimpleNamespace(tore_heim=2,tore_gast=1)
    ref={"p":[.5,.3,.2],"tipp":[1,0]}
    neu={"p":[.5,.3,.2],"tipp":[2,1]}
    v=labor.gepaart([({"varianten":{"tipprunde":ref,"labor_x":neu}},s),({"varianten":{"tipprunde":ref}},s)],"labor_x")
    assert v["n"]==1 and v["delta_punkte"]==1
    assert v["intervall95_deskriptiv"] is None

def test_quoten_cache_zeit_bleibt(tmp_path,monkeypatch):
    monkeypatch.setattr(quoten,"ARCHIV_DATEI",tmp_path/"q.json")
    s=Spiel(7,"bl3",2026,1,T,1,2,None,None,False)
    b=Datenbestand([s],[],{})
    p=(.5,.3,.2)
    beob={7:{"stand":(T-timedelta(hours=8)).isoformat(),"quelle":"Test","p":list(p)}}
    quoten.archiv_vor_anpfiff(b,{7:p},T-timedelta(hours=1),beobachtungen=beob)
    import json
    a=json.loads(quoten.ARCHIV_DATEI.read_text())
    assert a["7"]["stand"]==beob[7]["stand"]
    quoten.archiv_vor_anpfiff(b,{7:(.6,.2,.2)},T-timedelta(minutes=1),beobachtungen={})
    assert json.loads(quoten.ARCHIV_DATEI.read_text())==a

def test_zeit_vor():
    assert not labor.zeit_vor(None,T)
    assert not labor.zeit_vor(T.isoformat(),T)
    assert labor.zeit_vor((T-timedelta(seconds=1)).isoformat(),T)


def test_mehrmarkt_matrix():
    from prognose.modell import ergebnis_matrix,tendenz
    m=ergebnis_matrix(1.5,1.1,-.04)
    ziel=[.55,.25,.20]
    x=labor.kalibriere_tore(m,ziel,.62)
    assert x is not None
    assert np.allclose(tendenz(x),ziel,atol=1e-6)
    i,j=np.indices(x.shape)
    assert np.isclose(x[i+j>=3].sum(),.62)
    assert np.isclose(x.sum(),1)

def test_bivariate_matrix():
    x=labor.bivariates_poisson(1.5,1.1,.2)
    assert np.isclose(x.sum(),1)
    assert np.all(x>=0)
    i,j=np.indices(x.shape)
    assert abs((i*x).sum()-1.5)<.001
    assert abs((j*x).sum()-1.1)<.001


def test_einfluss_stichtag_maskiert_wochenresultat():
    from prognose.einfluesse import Einfluesse
    fr=Spiel(1,"bl1",2026,1,T,1,2,7,0,True)
    so=Spiel(2,"bl1",2026,1,T+timedelta(days=2),3,4,0,0,False)
    spaeter=Spiel(3,"bl1",2026,2,T+timedelta(days=4),1,3,None,None,False)
    e=Einfluesse.zeitstand([fr,so,spaeter],[],["form","elo"],T-timedelta(hours=1))
    assert e.verlauf[3]["form_heim"]==0
    assert fr.gespielt and fr.tore_heim==7
    a=Einfluesse([fr,so,spaeter],[],["form","elo"])
    assert a.verlauf[3]["form_heim"]==7
