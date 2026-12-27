from datetime import datetime,timedelta,timezone
import json
from prognose import tippwahl,quoten
from prognose.daten import Spiel,Datenbestand

def test_auswahl_keine_testdaten():
    a={"p":[.5,.3,.2],"tipp":[1,0],"h":2,"g":1}
    b={**a,"tipp":[2,1]}
    c={**a,"tipp":[0,1]}
    zeilen={"gut":{2023:[(a,b)]*130,2024:[(a,b)]*130,2025:[(a,c)]*300},
            "schlecht":{2023:[(a,c)]*130,2024:[(a,b)]*130,2025:[(a,b)]*300}}
    name,details=tippwahl.waehle(zeilen,[2023,2024])
    assert name=="gut"
    assert details["gut"]["optimierung"]["n"]==260
    assert not details["schlecht"]["geeignet"]

def test_quoten_fallback_und_veraltete_werte(tmp_path,monkeypatch):
    t=datetime(2026,12,27,18,tzinfo=timezone.utc)
    s=Spiel(1,"bl1",2026,1,t+timedelta(days=1),1,2,None,None,False)
    b=Datenbestand([s],[],{})
    datei=tmp_path/"archiv.json"
    monkeypatch.setattr(quoten,"ARCHIV_DATEI",datei)
    monkeypatch.setattr(quoten,"BEOBACHTUNGEN",{})
    p=[.5,.3,.2]
    stand=(t-timedelta(hours=10)).isoformat()
    datei.write_text(json.dumps({"1":{"p":p,"stand":stand,"anstoss":s.anstoss.isoformat(),"quelle":"The Odds API"}}))
    assert quoten.sichere_aktuelle(b,{1:(.1,.2,.7)},t)=={1:tuple(p)}
    assert quoten.BEOBACHTUNGEN[1]["stand"]==stand
    assert quoten.BEOBACHTUNGEN[1]["cache_fallback"]
    assert quoten.sichere_aktuelle(b,{},t+timedelta(hours=15))=={}
    assert 1 not in quoten.BEOBACHTUNGEN
