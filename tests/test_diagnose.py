from datetime import datetime,timedelta,timezone
from types import SimpleNamespace
import pytest
from prognose import diagnose, labor
from prognose.daten import Spiel,Datenbestand

T=datetime(2026,12,27,18,tzinfo=timezone.utc)

def test_fehleranalyse_nur_belegte_daten():
    def e(t,p,**kw):
        return {"varianten":{"tipprunde":{"tipp":t,"p":p,**kw}}}
    s=SimpleNamespace(id=1,heim_id=1,gast_id=2,anstoss=T,tore_heim=2,tore_gast=1)
    a=diagnose.fehler([(e([2,1],[.6,.2,.2],erw=1.6,exakt_chance=.12),s),(e([0,1],[.5,.25,.25]),s)])
    assert a["n"]==2
    assert a["punkteverteilung"]=={"0":1,"2":0,"3":0,"4":1}
    assert a["tendenzmatrix"][2][0]==1
    assert a["erwartete_punkte"]=={"n":1,"erwartet":1.6,"real":4.0}
    assert a["kalibrierung_exakt"][0]["n"]==1
    assert a["ueberraschungen"][0]["chance"]==.25

def test_startelf_vergleich_nur_vor_anpfiff():
    alt=Spiel(1,"bl1",2026,1,T-timedelta(days=7),1,2,2,1,True)
    neu=Spiel(2,"bl1",2026,2,T,1,3,None,None,False)
    b=Datenbestand([alt,neu],[],{})
    def elf(ids):
        return {"spieler":[{"id":i} for i in ids]}
    auf={"stand":(alt.anstoss-timedelta(hours=1)).isoformat(),"teams":{"heim":elf(range(1,12))}}
    aktuell={"stand":(T-timedelta(hours=1)).isoformat(),"teams":{"heim":elf(range(3,14))}}
    assert diagnose.aufstellungsvergleich(b,{"1":{"aufstellung":auf}},neu,aktuell)["heim"]["wechsel"]==2
    auf["stand"]=alt.anstoss.isoformat()
    assert diagnose.aufstellungsvergleich(b,{"1":{"aufstellung":auf}},neu,aktuell)=={}

def test_familien_ensemble():
    p={"lam":1.5,"mu":1.1,"rho":-.04,"p_modell":[.5,.3,.2],"p_markt":[.55,.25,.2]}
    v=labor.kandidaten(p,SimpleNamespace(liga="bl1"),{})
    assert sum(v["familien_ensemble"]["p"])==pytest.approx(1)
    assert v["familien_ensemble_markt"]["p"]==pytest.approx(p["p_markt"])
