"""Prospektive Fehlerdiagnose und Aufstellungskontinuität.
Keine rückwirkend konstruierten Wahrscheinlichkeiten oder Kausalbehauptungen.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime
import math
from . import config
from .bewertung import kennzahlen, kicktipp_punkte, tendenz_von


def gueltige_p(p):
    return isinstance(p,(list,tuple)) and len(p)==3 and all(type(x) in (float,int) and math.isfinite(x) and 0<=x<=1 for x in p) and abs(sum(p)-1)<.002


def fehler(zeilen):
    punkte=Counter()
    matrix=[[0]*3 for _ in range(3)]
    gruppen={}
    bins=[{"n":0,"summe":0.0,"treffer":0} for _ in range(10)]
    exakt_bins=[{"n":0,"summe":0.0,"treffer":0} for _ in range(10)]
    überraschungen=[]
    erwartungen=[]
    alle=[]
    for e,s in sorted(zeilen,key=lambda x:x[1].anstoss):
        v=e.get("varianten",{}).get("tipprunde")
        if not v or not v.get("tipp"):
            continue
        h,g=s.tore_heim,s.tore_gast
        t=v["tipp"]
        a,b=tendenz_von(*t),tendenz_von(h,g)
        pk=kicktipp_punkte(t,h,g)
        punkte[pk]+=1
        matrix[a][b]+=1
        p=v.get("p")
        z={"p":p,"tipp":t,"h":h,"g":g}
        alle.append(z)
        meta=e.get("markt_info") or {}
        q="markt_belegt" if meta.get("stand") and e.get("varianten",{}).get("markt") else "markt_ohne_nachweis" if e.get("varianten",{}).get("markt") else "ohne_markt"
        gruppen.setdefault(q,[]).append(z)
        if gueltige_p(p):
            x=p[a]
            i=min(9,int(x*10))
            bins[i]["n"]+=1; bins[i]["summe"]+=x; bins[i]["treffer"]+=int(a==b)
            if a!=b:
                überraschungen.append({"id":s.id,"heim":s.heim_id,"gast":s.gast_id,"tipp":t,"ergebnis":[h,g],"chance":round(x,4),"real_chance":round(p[b],4)})
        x=v.get("exakt_chance")
        if type(x) in (int,float) and math.isfinite(x) and 0<=x<=1:
            i=min(9,int(x*10))
            exakt_bins[i]["n"]+=1; exakt_bins[i]["summe"]+=x; exakt_bins[i]["treffer"]+=int(list(t)==[h,g])
        erw=v.get("erw")
        if type(erw) in (int,float) and math.isfinite(erw) and 0<=erw<=4:
            erwartungen.append((erw,pk))
    def aus_bins(liste):
        return [{"von":i/10,"bis":(i+1)/10,"n":x["n"],"prognose":round(x["summe"]/x["n"],4),"real":round(x["treffer"]/x["n"],4)} for i,x in enumerate(liste) if x["n"]]
    n=len(alle)
    kal=aus_bins(bins)
    en=len(erwartungen)
    return {"n":n,"punkteverteilung":{str(k):punkte[k] for k in (0,2,3,4)},
            "tendenzmatrix":matrix,"quellengruppen":{k:kennzahlen(v) for k,v in gruppen.items()},
            "kalibrierung_tipp":kal,"kalibrierung_exakt":aus_bins(exakt_bins),
            "kalibrierung_n":sum(x["n"] for x in kal),
            "erwartete_punkte":{"n":en,"erwartet":round(sum(a for a,b in erwartungen)/en,4),"real":round(sum(b for a,b in erwartungen)/en,4)} if en else {"n":0},
            "letzte_30":kennzahlen(alle[-30:]),"davor_30":kennzahlen(alle[-60:-30]),
            "ueberraschungen":sorted(überraschungen,key=lambda x:-x["chance"])[:10]}


def auswertung(zeilen):
    return {liga:fehler([(e,s) for e,s in zeilen if liga=="gesamt" or s.liga==liga]) for liga in ("gesamt",*config.LIGEN)}


def aufstellungsvergleich(bestand, archiv, spiel, aktuell):
    """Vergleich gegen die letzte nachweislich vor Anpfiff beobachtete Startelf
    eines abgeschlossenen Spiels, nicht gegen eine erfundene Idealbesetzung."""
    try:
        stand=datetime.fromisoformat(aktuell["stand"])
        if not stand<spiel.anstoss:
            return {}
    except (KeyError,TypeError,ValueError):
        return {}
    fertig={str(s.id):s for s in bestand.spiele if s.gespielt and s.anstoss<stand}
    def ids(auf):
        return {p["id"] for p in auf.get("spieler",[]) if p.get("id") is not None}
    aus={}
    for rolle,tid in (("heim",spiel.heim_id),("gast",spiel.gast_id)):
        neue=ids(aktuell.get("teams",{}).get(rolle,{}))
        if len(neue)!=11:
            continue
        kandidaten=[]
        for sid,e in archiv.items():
            s=fertig.get(sid)
            if not s or tid not in (s.heim_id,s.gast_id):
                continue
            alt=e.get("aufstellung") or {}
            try:
                if not datetime.fromisoformat(alt["stand"])<s.anstoss:
                    continue
            except (KeyError,TypeError,ValueError):
                continue
            ar="heim" if tid==s.heim_id else "gast"
            alte=ids(alt.get("teams",{}).get(ar,{}))
            if len(alte)==11:
                kandidaten.append((s.anstoss,s.id,alte))
        if kandidaten:
            zeit,sid,alte=max(kandidaten,key=lambda x:x[0])
            vorher=fertig[str(sid)]
            ar="heim" if tid==vorher.heim_id else "gast"
            altteam=(archiv[str(sid)].get("aufstellung") or {}).get("teams",{}).get(ar,{})
            neu_team=aktuell.get("teams",{}).get(rolle,{})
            t1,t2=altteam.get("trainer_id"),neu_team.get("trainer_id")
            aus[rolle]={"gleiche":len(neue&alte),"wechsel":len(neue-alte),"vergleich_id":sid,"vergleich_anstoss":zeit.isoformat(),
                        "trainerwechsel":t1!=t2 if t1 is not None and t2 is not None else None}
    return aus
