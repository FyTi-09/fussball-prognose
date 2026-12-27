"""Experimentelles hierarchisches Gamma-Poisson-Näherungsmodell.

Liga-Basisraten und zeitgewichtete Teamraten werden getrennt geschätzt.
Vorinformationen aus anderen Ligen werden bewusst konservativ übertragen.
Gegnerstärken werden iterativ bei den Expositionen berücksichtigt.
Dies ist ein approximatives Empirical-Bayes-Verfahren, kein vollständiger
gemeinsamer Bayes-Posterior und keine automatisch freigegebene Prognose.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
import math
import numpy as np
from scipy.stats import nbinom, poisson
from . import config
from .modell import tendenz


class Hierarchie:
    def __init__(self, spiele, stichtag, halbwert=150, prior=8.0, transfer=.3):
        if halbwert<=0 or prior<=0 or not 0<=transfer<=1:
            raise ValueError("Ungültige Modellparameter")
        self.prior=prior
        self.transfer=transfer
        self.ligen=defaultdict(lambda:np.zeros(3))
        self.teams={}
        self.effektiv={}
        self.n=0
        zeilen=[]
        for s in spiele:
            if not s.gespielt or s.anstoss+timedelta(hours=3)>stichtag:
                continue
            tage=(stichtag-s.anstoss).total_seconds()/86400
            if tage>3*365:
                continue
            h,g=s.tore_heim,s.tore_gast
            if h is None or g is None or min(h,g)<0:
                continue
            w=.5**(tage/halbwert)
            zeilen.append((s,w,h,g))
            self.ligen[s.liga]+=np.array([w*h,w*g,w])
            self.n+=1
        # Effektive Spiele und gegnerunbereinigte relative Tore als Transferprior.
        roh=defaultdict(lambda:np.zeros(4))
        for s,w,h,g in zeilen:
            lh,lg=self.liga_raten(s.liga)
            for tid,x,y,bx,by in ((s.heim_id,h,g,lh,lg),(s.gast_id,g,h,lg,lh)):
                key=(s.liga,tid)
                roh[key]+=np.array([w*x,w*bx,w*y,w*by])
                self.effektiv[key]=self.effektiv.get(key,0)+w
        by_team=defaultdict(list)
        for key,v in roh.items():
            by_team[key[1]].append((key[0],v))
        self.prioren={}
        for liga in config.LIGEN:
            for tid,werte in by_team.items():
                fremd=sum((v for l,v in werte if l!=liga),np.zeros(4))
                # Kein fixer Liga-Stärkeunterschied behauptet: relative Leistung
                # aus anderen Ligen Richtung neutral ziehen und Exposition kappen.
                pa=(prior+fremd[0])/(prior+fremd[1])
                pd=(prior+fremd[2])/(prior+fremd[3])
                self.prioren[(liga,tid)]=(1+transfer*(pa-1),1+transfer*(pd-1))
        werte={k:np.array([1.,1.]) for k in roh}
        # Dämpfung stabilisiert die iterative Gegnerbereinigung.
        for _ in range(8):
            stats=defaultdict(lambda:np.zeros(4))
            for s,w,h,g in zeilen:
                lh,lg=self.liga_raten(s.liga)
                hk,gk=(s.liga,s.heim_id),(s.liga,s.gast_id)
                ha,hd=werte[hk]; ga,gd=werte[gk]
                stats[hk]+=np.array([w*h,w*lh*gd,w*g,w*lg*ga])
                stats[gk]+=np.array([w*g,w*lg*hd,w*h,w*lh*ha])
            for key,v in stats.items():
                pa,pd=self.prioren[key]
                ziel=np.array([(prior*pa+v[0])/(prior+v[1]),(prior*pd+v[2])/(prior+v[3])])
                werte[key]=.5*werte[key]+.5*np.clip(ziel,.3,3.)
        self.teams=dict(stats) if zeilen else {}

    def liga_raten(self,liga):
        h,g,w=self.ligen[liga]
        return (h+15)/(w+10),(g+12)/(w+10)

    def gamma(self,liga,tid,offset):
        v=self.teams.get((liga,tid),np.zeros(4))
        p=self.prioren.get((liga,tid),(1.,1.))[offset//2]
        shape=self.prior*p+v[offset]
        rate=self.prior+v[offset+1]
        return shape/rate,shape/rate**2

    def _pmf(self,basis,a,b):
        am,av=a; bm,bv=b
        mittel=basis*am*bm
        var=basis**2*(av*bv+av*bm**2+bv*am**2)
        k=np.arange(config.MAX_TORE+1)
        if var<1e-10:
            return poisson.pmf(k,mittel)
        return nbinom.pmf(k,mittel**2/var,mittel/(mittel+var))

    def matrix(self,spiel):
        lh,lg=self.liga_raten(spiel.liga)
        h,g=spiel.heim_id,spiel.gast_id
        a=self._pmf(lh,self.gamma(spiel.liga,h,0),self.gamma(spiel.liga,g,2))
        b=self._pmf(lg,self.gamma(spiel.liga,g,0),self.gamma(spiel.liga,h,2))
        m=np.outer(a,b)
        return m/m.sum()

    def prognose(self,spiel):
        return tendenz(self.matrix(spiel))

    def info(self,spiel):
        return {r:{"effektive_spiele":round(self.effektiv.get((spiel.liga,t),0),2),
                   "angriff_prior":round(self.prioren.get((spiel.liga,t),(1.,1.))[0],3),
                   "gegentor_prior":round(self.prioren.get((spiel.liga,t),(1.,1.))[1],3)}
                for r,t in (("heim",spiel.heim_id),("gast",spiel.gast_id))}
