"""Konservative adaptive Mischung im Schattenbetrieb.

Lernt nur aus echten Vor-Anpfiff-Archiven abgeschlossener Spiele derselben
Liga und Marktverfügbarkeit. Fester Kandidatensatz, gemeinsame Stichprobe,
keine Nutzung des gerade vorherzusagenden Spiels oder späterer Ergebnisse.
Die Gewichte sind heuristisch, nicht nachgewiesen optimal.
"""
from __future__ import annotations

from datetime import datetime, timedelta
import math
import numpy as np
from . import config
from .bewertung import kicktipp_punkte

MIN_N = 50
PRIOR_N = 100
HALBWERT = 180
MAX_FENSTER = 365
FAMILIEN = {
    False: ("basis_punkte","dynamisch90_matrix_100","hierarchie150_matrix_100","bivariat_10"),
    True: ("markt_100","dynamisch90_matrix_100_markt","hierarchie150_matrix_100_markt","bivariat_10_markt"),
}


def gueltiger_tipp(t):
    return isinstance(t,(list,tuple)) and len(t)==2 and all(type(x) is int and 0<=x<=config.MAX_TORE for x in t)


def lernstand(bestand, archiv, nun):
    aus={}
    for liga in config.LIGEN:
        for markt,namen in FAMILIEN.items():
            n=0
            summe=0.
            delta=np.zeros(len(namen)-1)
            for s in bestand.spiele:
                if s.liga!=liga or not s.gespielt or s.tore_gast is None or s.anstoss+timedelta(hours=3)>nun:
                    continue
                alter=(nun-s.anstoss).total_seconds()/86400
                if alter>MAX_FENSTER:
                    continue
                e=archiv.get(str(s.id),{})
                try:
                    zeit=datetime.fromisoformat(e["gespeichert"])
                    if not zeit<s.anstoss or e.get("anstoss")!=s.anstoss.isoformat():
                        continue
                except (KeyError,TypeError,ValueError):
                    continue
                v=e.get("varianten",{})
                if bool(v.get("markt"))!=markt or e.get("regel")!=[4,3,2]:
                    continue
                ts=[v.get("labor_"+k,{}).get("tipp") for k in namen]
                ref=v.get("tipprunde",{}).get("tipp")
                if not gueltiger_tipp(ref) or not all(gueltiger_tipp(t) for t in ts):
                    continue
                # Die archivierte Basismatrix kann durch Rundung abweichen;
                # Vergleich mit dem tatsächlich empfohlenen Standardtipp.
                w=.5**(alter/HALBWERT)
                r=kicktipp_punkte(ref,s.tore_heim,s.tore_gast)
                delta+=w*np.array([kicktipp_punkte(t,s.tore_heim,s.tore_gast)-r for t in ts[1:]])
                summe+=w
                n+=1
            d=delta/(summe+PRIOR_N)
            # Mindestens 50 % Standard, bei kleiner Stichprobe sogar 100 %.
            # Rest konservativ proportional zu exponentierten, geschrumpften
            # Punktedifferenzen. Keine Auswahl nach dem Test des Ensembles.
            if n<MIN_N:
                gewichte=np.array([1.,0.,0.,0.])
                status="zu_wenig_daten"
            else:
                z=np.exp(np.clip(4*d,-5,5))
                anteil=min(.5,.5*summe/(summe+PRIOR_N))
                gewichte=np.r_[1-anteil,anteil*z/z.sum()]
                status="experimentell"
            aus[(liga,markt)]={"n":n,"effektive_spiele":round(summe,2),
                "status":status,"gewichte":dict(zip(namen,map(float,gewichte))),
                "delta_geschrumpft":dict(zip(namen[1:],map(float,d)))}
    return aus


def mische(matrizen, lern):
    if not lern or lern["status"]!="experimentell":
        return None
    if not all(n in matrizen for n in lern["gewichte"]):
        return None
    m=sum(w*matrizen[n] for n,w in lern["gewichte"].items())
    return m/m.sum()


def bericht(stand):
    return {liga:{"mit_markt" if markt else "ohne_markt":v for (l,markt),v in stand.items() if l==liga} for liga in config.LIGEN}
