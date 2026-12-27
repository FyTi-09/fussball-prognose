"""Konservativer Freigabebericht für EINEN vorab festgelegten Kandidaten.
Kein automatischer Produktionswechsel. Die Zeitgrenze wird nicht optimiert.
"""
from datetime import datetime, timedelta, timezone
from collections import defaultdict
import math
from . import config
from .bewertung import kicktipp_punkte

START=datetime(2026,12,28,tzinfo=timezone.utc)
GRENZE=START+timedelta(days=180)
MIN_N=150
MIN_WOCHEN=20
KANDIDAT="labor_adaptiv_v1"

def block_stat(rows):
    gruppen=defaultdict(list)
    for zeit,d in rows:
        gruppen[zeit.date().isocalendar()[:2]].append(d)
    n=len(rows)
    if not n:return {"n":0,"wochen":0,"delta":None,"untergrenze":None}
    m=sum(d for _,d in rows)/n
    k=len(gruppen)
    # Cluster-robuste Näherung nach Kalenderwochen, keine Garantie für Unabhängigkeit.
    se=math.sqrt(k/(k-1)*sum((sum(v)-m*len(v))**2 for v in gruppen.values()))/n if k>1 else None
    return {"n":n,"wochen":k,"delta":round(m,5),"untergrenze":round(m-2.40*se,5) if se is not None else None}

def bericht(zeilen):
    out={}
    for liga in config.LIGEN:
        abschnitte=[[],[]]
        for e,s in zeilen:
            if s.liga!=liga or s.anstoss<START or e.get("regel")!=[4,3,2] or e.get("anstoss")!=s.anstoss.isoformat():continue
            v=e.get("varianten",{})
            a=v.get("tipprunde",{}).get("tipp")
            b=v.get(KANDIDAT,{}).get("tipp")
            if not a or not b:continue
            delta=kicktipp_punkte(b,s.tore_heim,s.tore_gast)-kicktipp_punkte(a,s.tore_heim,s.tore_gast)
            abschnitte[int(s.anstoss>=GRENZE)].append((s.anstoss,delta))
        a,b=map(block_stat,abschnitte)
        # Beide Perioden müssen positive robuste Untergrenzen und Umfang erreichen.
        ok=all(v["n"]>=MIN_N and v["wochen"]>=MIN_WOCHEN and v["delta"]>=.025 and v["untergrenze"] is not None and v["untergrenze"]>0 for v in (a,b))
        out[liga]={"kandidat":KANDIDAT,"start":START.isoformat(),"grenze":GRENZE.isoformat(),
                   "phase1":a,"phase2":b,"status":"freigabe_pruefen" if ok else "nicht_freigegeben"}
    return out
