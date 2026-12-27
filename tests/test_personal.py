from datetime import datetime,timedelta,timezone
from prognose import personal
from prognose.daten import Spiel,Datenbestand

def test_personal_zeitgrenze_und_leer():
    t=datetime(2026,12,28,tzinfo=timezone.utc)
    s=Spiel(1,"bl1",2026,1,t,1,2,None,None,False)
    elf={"spieler":[{"id":i} for i in range(11)],"trainer_id":42,"formation":"4-4-2"}
    auf={"stand":(t-timedelta(hours=1)).isoformat(),"teams":{"heim":elf,"gast":elf},"schiedsrichter":"Test"}
    assert personal.vorab(auf,s,t-timedelta(minutes=1))
    assert "angriff:trainer:42" in personal.merkmale(auf,"heim")
    assert not personal.vorab(auf,s,t-timedelta(hours=2))
    assert personal.trainiere(Datenbestand([s],[],{}),{},t)[1]["n"]==0
    assert personal.matrix({},auf,s,t,{}) is None
