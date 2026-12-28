"""Retrospektive Tippwahl je Liga: getrennte Daten für Auswahl und Vergleich.
Keine automatische Produktionsfreigabe. Bereits betrachtete Testsaisons sind
keine neue unabhängige Bestätigung; dafür dient das prospektive Archiv.
"""
from __future__ import annotations

from collections import defaultdict
import math
import numpy as np
from .bewertung import kennzahlen, kicktipp_punkte
from .modell import ergebnis_matrix, tendenz
from .vorhersage import passe_matrix_an, waehle_kicktipp
from .labor import bivariates_poisson, kalibriere_tore
from . import mehrmarkt

MIN_SPIELE = 250
MIN_PLUS = .025


def kandidaten(d, name, ensemble, marktphasen):
    lam,mu,rho=d["var"][name]
    basis=ergebnis_matrix(lam,mu,rho)
    e=ensemble.get(d["liga"],{})
    if e.get("gewicht") and e.get("modell") in d["alternative"]:
        w=e["gewicht"]
        basis=passe_matrix_an(basis,tuple((1-w)*np.asarray(tendenz(basis))+w*np.asarray(d["alternative"][e["modell"]])))
    markt=d.get("markt")
    ref=passe_matrix_an(basis,markt) if markt else basis
    aus={"standard":ref,"ohne_markt":basis}
    for w in (.4,.6,.8):
        if markt:
            ziel=tuple((1-w)*np.asarray(tendenz(basis))+w*np.asarray(markt))
            aus[f"markt_{int(w*100)}"]=passe_matrix_an(basis,ziel)
    for c in (.1,.2):
        m=bivariates_poisson(lam,mu,c)
        aus[f"bivariat_{int(c*100)}"]=passe_matrix_an(m,markt) if markt else m
    for n,m in d.get("alternative_matrix",{}).items():
        if n=="xg120" and not d.get("xg_liga"):
            continue
        for w in (.5,1.):
            x=(1-w)*basis+w*m
            aus[f"{n}_matrix_{int(w*100)}"]=passe_matrix_an(x,markt) if markt else x
    over=(marktphasen.get(d["id"]) or {}).get("frueher_ueber25")
    if markt and over is not None:
        x=kalibriere_tore(basis,markt,over)
        if x is not None:
            aus["mehrmarkt"]=x
    ah=(marktphasen.get(d["id"]) or {}).get("frueher_handicap")
    if markt and ah is not None:
        for n,info in (("handicap",{"handicap":ah}),("mehrmarkt_handicap",{"handicap":ah,"ueber25":over})):
            x=mehrmarkt.kalibriere(basis,markt,info)
            if x is not None:
                aus[n]=x
    for temp in (.85,1.15):
        x=mehrmarkt.temperatur(basis,temp)
        aus[f"temperatur_{int(temp*100)}"]=passe_matrix_an(x,markt if markt else tuple(tendenz(basis)))
    return {n:{"p":list(tendenz(m)),"tipp":list(waehle_kicktipp(m)[0]),
               "h":d["h"],"g":d["g"]} for n,m in aus.items()}


def vergleiche(paare):
    n=len(paare)
    if not n:
        return {"n":0}
    alt,neu=zip(*paare)
    delta=[kicktipp_punkte(b["tipp"],b["h"],b["g"])-kicktipp_punkte(a["tipp"],a["h"],a["g"]) for a,b in paare]
    mittel=sum(delta)/n
    se=math.sqrt(sum((x-mittel)**2 for x in delta)/(n-1)/n) if n>1 else None
    return {"n":n,"standard":kennzahlen(list(alt)),"kandidat":kennzahlen(list(neu)),
            "delta":round(mittel,4),"intervall95_deskriptiv":[round(mittel-1.96*se,4),round(mittel+1.96*se,4)] if se is not None else None}


def waehle(zeilen, saisons):
    """Jeder Kandidat muss in jeder Optimierungssaison auf denselben Spielen
    einen nichtnegativen Vorteil haben. Holdout wird erst danach betrachtet."""
    ergebnisse={}
    for n,gruppen in zeilen.items():
        jahre={str(s):vergleiche(gruppen.get(s,[])) for s in saisons}
        pool=vergleiche([p for s in saisons for p in gruppen.get(s,[])])
        ok=pool["n"]>=MIN_SPIELE and pool.get("delta",0)>=MIN_PLUS and all(v["n"]>=50 and v.get("delta",-1)>=0 for v in jahre.values())
        ergebnisse[n]={"optimierung":pool,"je_saison":jahre,"geeignet":ok}
    erlaubt=[(v["optimierung"]["delta"],n) for n,v in ergebnisse.items() if v["geeignet"]]
    return (max(erlaubt)[1] if erlaubt else "standard"),ergebnisse


def lauf(datensaetze, name, ensemble, opt_saisons, test_saison, marktphasen=None):
    nach_liga=defaultdict(lambda:defaultdict(lambda:defaultdict(list)))
    for d in datensaetze:
        v=kandidaten(d,name,ensemble,marktphasen or {})
        for n,b in v.items():
            if n!="standard":
                nach_liga[d["liga"]][n][d["saison"]].append((v["standard"],b))
    aus={}
    for liga,zeilen in nach_liga.items():
        gewählt,details=waehle(zeilen,opt_saisons)
        # Erst nach der Wahl die nicht zur Auswahl genutzte Saison auswerten.
        for n,v in details.items():
            v["test"]=vergleiche(zeilen[n].get(test_saison,[]))
        aus[liga]={"auswahl":gewählt,"varianten":details,"test_saison":test_saison,
                   "status":"nur_retrospektiv","min_spiele":MIN_SPIELE,"min_vorteil":MIN_PLUS}
    return aus


def exaktvergleich(daten, name, opt_saisons, test_saison):
    """Ergebnisverteilungen anhand der Log-Likelihood auf früheren Spielzeiten mischen."""
    aus = {}
    for liga in sorted({d["liga"] for d in daten}):
        train, test = [], []
        for d in daten:
            if d["liga"] != liga or "dynamisch90" not in d.get("alternative_matrix", {}):
                continue
            basis = ergebnis_matrix(*d["var"][name])
            alt = d["alternative_matrix"]["dynamisch90"]
            if d.get("markt"):
                basis, alt = (passe_matrix_an(m, d["markt"]) for m in (basis, alt))
            h, g = d["h"], d["g"]
            if d["saison"] in opt_saisons:
                train.append([m[h,g] if max(h,g) < len(m) else 0 for m in (basis, alt)])
            elif d["saison"] == test_saison:
                test.append((basis, alt, h, g))
        if len(train) < MIN_SPIELE or not test:
            continue
        a, b = np.asarray(train).T
        gewicht = min((0., .25, .5, .75, 1.),
                      key=lambda w: -np.log(np.maximum((1-w)*a + w*b, 1e-12)).mean())
        def messung(w):
            treffer, verlust = 0, 0.
            for basis, alt, h, g in test:
                m = (1-w)*basis + w*alt
                treffer += int(np.unravel_index(m.argmax(), m.shape) == (h, g))
                p = m[h,g] if max(h,g) < len(m) else 0
                verlust -= math.log(max(p, 1e-12))
            return {"treffer": treffer, "logloss": round(verlust/len(test), 4)}
        aus[liga] = {"n": len(test), "training": len(train), "gewicht": gewicht,
                     "basis": messung(0), "mischung": messung(gewicht)}
    return aus
