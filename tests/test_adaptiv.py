from datetime import datetime,timedelta,timezone
import numpy as np
import pytest
from prognose import adaptiv
from prognose.daten import Spiel,Datenbestand

T=datetime(2026,12,27,18,tzinfo=timezone.utc)

def daten(n):
    spiele=[]; a={}
    for i in range(n):
        s=Spiel(i,"bl1",2026,1,T-timedelta(days=i+1),1,2,2,1,True)
        spiele.append(s)
        varianten={"tipprunde":{"tipp":[1,0]}}
        varianten.update({"labor_"+k:{"tipp":[2,1] if j==1 else [1,0]} for j,k in enumerate(adaptiv.FAMILIEN[False])})
        a[str(i)]={"gespeichert":(s.anstoss-timedelta(hours=1)).isoformat(),"anstoss":s.anstoss.isoformat(),"regel":[4,3,2],"varianten":varianten}
    return Datenbestand(spiele,[],{}),a

def test_adaptiv_kleine_stichprobe():
    b,a=daten(49)
    q=adaptiv.lernstand(b,a,T)[("bl1",False)]
    assert q["status"]=="zu_wenig_daten"
    assert list(q["gewichte"].values())==[1,0,0,0]
    assert adaptiv.mische({},q) is None

def test_adaptiv_gepaarte_zeitliche_auswahl():
    b,a=daten(65)
    a["0"]["gespeichert"]=T.isoformat()
    a["1"]["varianten"].pop("labor_bivariat_10")
    b.spiele[2].anstoss=T+timedelta(days=1)
    q=adaptiv.lernstand(b,a,T)[("bl1",False)]
    assert q["n"]==62
    assert q["status"]=="experimentell"
    w=q["gewichte"]
    assert sum(w.values())==pytest.approx(1)
    assert w["basis_punkte"]>=.5
    assert w["dynamisch90_matrix_100"]>w["bivariat_10"]
    assert adaptiv.lernstand(b,a,T)[("bl1",True)]["n"]==0
    m={k:np.eye(3)/3 for k in w}
    assert np.allclose(adaptiv.mische(m,q),np.eye(3)/3)
