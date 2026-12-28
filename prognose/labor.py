"""Prospektives Prognoselabor. Kandidaten verändern produktive Tipps NICHT.
Alle Kandidaten werden vor Anpfiff gespeichert und auf identischen Spielen
verglichen. Keine automatische Modellfreigabe anhand derselben Testdaten.
"""
from __future__ import annotations

import math
from datetime import datetime
import numpy as np
from . import config, mehrmarkt, adaptiv
from .alternativ import Dynamisch
from .chancen import Chancen
from .hierarchie import Hierarchie
from .bewertung import kennzahlen, kicktipp_punkte
from .modell import ergebnis_matrix, tendenz
from .vorhersage import passe_matrix_an, waehle_kicktipp

HORIZONTE = (168, 72, 48, 24, 6, 1)
TOLERANZEN = {168: 12, 72: 6, 48: 6, 24: 6, 6: 2, 1: 1}


def zeit_vor(zeit, anstoss):
    try:
        return datetime.fromisoformat(zeit) < anstoss
    except (ValueError, TypeError):
        return False


def variante(m):
    tipp, erw = waehle_kicktipp(m)
    return {"p": [float(x) for x in tendenz(m)], "tipp": list(tipp),
            "erw": float(erw), "exakt_chance": float(m[tipp])}


def bivariates_poisson(lam, mu, gemeinsam):
    """Gemeinsame Poisson-Komponente mit unveränderten mittleren Torzahlen."""
    from scipy.stats import poisson
    c=min(gemeinsam,lam*.8,mu*.8)
    n=config.MAX_TORE
    k=np.arange(n+1)
    a,b,z=poisson.pmf(k,lam-c),poisson.pmf(k,mu-c),poisson.pmf(k,c)
    m=np.zeros((n+1,n+1))
    for j in range(n+1):
        m[j:,j:]+=z[j]*np.outer(a[:n+1-j],b[:n+1-j])
    return m/m.sum()


def kalibriere_tore(m, ziel_1x2, ueber25):
    """Iterative Anpassung an 1X2 und Over/Under 2.5. Nur konvergente
    Lösungen verwenden; keine fiktiven Quoten oder erzwungenen Ergebnisse."""
    if not (0<ueber25<1):
        return None
    y=np.asarray(ziel_1x2,dtype=float)
    if y.shape!=(3,) or not np.isfinite(y).all() or (y<=0).any():
        return None
    y/=y.sum()
    i,j=np.indices(m.shape)
    maske=i+j>=3
    x=np.asarray(m,dtype=float).copy()
    for _ in range(100):
        x=passe_matrix_an(x,tuple(y))
        s=x[maske].sum()
        if not 0<s<1:
            return None
        x[maske]*=ueber25/s
        x[~maske]*=(1-ueber25)/(1-s)
        if max(abs(np.asarray(tendenz(x))-y))<1e-7:
            return x
    return None


def kandidaten(p, spiel, modelle, lern=None):
    """Echte Torverteilungen statt ausschließlich 1X2-Mischung vergleichen."""
    dc = ergebnis_matrix(p["lam"], p["mu"], p["rho"])
    basis = passe_matrix_an(dc, tuple(p["p_modell"]))
    markt = p.get("p_markt")
    erg = {"dc_punkte": variante(dc), "basis_punkte": variante(basis)}
    matrizen={"basis_punkte":basis}
    if markt:
        for w in (0.4, 0.6, 0.8, 1.0):
            ziel = (1-w)*np.asarray(tendenz(basis)) + w*np.asarray(markt)
            m=passe_matrix_an(basis,tuple(ziel))
            erg[f"markt_{int(w*100)}"] = variante(m)
            if w==1.0: matrizen["markt_100"]=m
    konsens=p.get("markt_info",{}).get("konsens_test")
    if konsens:
        erg["anbieter_konsens"]=variante(passe_matrix_an(basis,tuple(konsens)))
    totals=p.get("tor_markt",{}).get("ueber25")
    if markt and totals is not None:
        m=kalibriere_tore(basis,markt,totals)
        if m is not None:
            erg["mehrmarkt_1x2_ueber25"]=variante(m)
    tor=p.get("tor_markt") or {}
    if markt and tor.get("handicap") is not None:
        for n,info in (("handicap",{"handicap":tor["handicap"]}),("mehrmarkt_handicap",tor)):
            m=mehrmarkt.kalibriere(basis,markt,info)
            if m is not None:
                erg[n]=variante(m)
    for temp in (.85,1.15):
        m=mehrmarkt.temperatur(basis,temp)
        erg[f"temperatur_{int(temp*100)}"]=variante(passe_matrix_an(m,tuple(markt) if markt else tuple(tendenz(basis))))
    familien=[basis]
    for c in (.1,.2):
        m=bivariates_poisson(p["lam"],p["mu"],c)
        if c==.1:
            familien.append(m)
        name=f"bivariat_{int(c*100)}"
        erg[name]=variante(m)
        matrizen[name]=m
        if markt:
            mm=passe_matrix_an(m,tuple(markt))
            erg[name+"_markt"]=variante(mm)
            matrizen[name+"_markt"]=mm
    for name, modell in modelle.items():
        # xG nur bei tatsächlichen Daten in der Liga, keine falsche Bezeichnung.
        if name == "xg120" and spiel.liga not in modell.xg_ligen:
            continue
        alt = modell.matrix(spiel)
        if alt is None:
            continue
        if name=="dynamisch90":
            familien.append(alt)
        for w in (0.5, 1.0):
            m = (1-w)*basis + w*alt
            erg[f"{name}_matrix_{int(w*100)}"] = variante(m)
            if name=="hierarchie150":
                erg[f"{name}_matrix_{int(w*100)}"]["info"]=modell.info(spiel)
            if w==1.0: matrizen[f"{name}_matrix_100"]=m
            if markt:
                mm=passe_matrix_an(m,tuple(markt))
                erg[f"{name}_matrix_{int(w*100)}_markt"] = variante(mm)
                if w==1.0: matrizen[f"{name}_matrix_100_markt"]=mm
    # Gleichgewichtete drei Modellfamilien; keine nachträgliche Auswahl.
    mix=np.mean(familien,axis=0)
    erg["familien_ensemble"]=variante(mix)
    if markt:
        erg["familien_ensemble_markt"]=variante(passe_matrix_an(mix,tuple(markt)))
    lern_info=(lern or {}).get((spiel.liga,bool(markt)))
    m=adaptiv.mische(matrizen,lern_info)
    if m is not None:
        erg["adaptiv_v1"]=variante(m)
        erg["adaptiv_v1"]["lernstand"]=lern_info
    return erg


def modelle(bestand, nun, xg):
    aus = {f"dynamisch{h}": Dynamisch(bestand.spiele, nun, h) for h in (90, 180)}
    aus["hierarchie150"] = Hierarchie(bestand.spiele,nun,150)
    if xg:
        aus["chancen_v1"] = Chancen(bestand.spiele, nun, xg)
        kandidat = Dynamisch(bestand.spiele, nun, 120, xg=xg)
        if kandidat.xg_n:
            aus["xg120"] = kandidat
    return aus


def gepaart(zeilen, variante_name, referenz_name="tipprunde"):
    """Gleiche Partien; 95%-Intervall der mittleren Punktedifferenz (deskriptiv,
    keine Korrektur für Abhängigkeit zwischen Spielen oder Mehrfachtests)."""
    a, b, delta = [], [], []
    for e, s in zeilen:
        v = e.get("varianten", {})
        ref, neu = v.get(referenz_name), v.get(variante_name)
        if not ref or not neu or not ref.get("tipp") or not neu.get("tipp"):
            continue
        h, g = s.tore_heim, s.tore_gast
        a.append({"p": ref.get("p"), "tipp": ref["tipp"], "h": h, "g": g})
        b.append({"p": neu.get("p"), "tipp": neu["tipp"], "h": h, "g": g})
        delta.append(kicktipp_punkte(neu["tipp"], h, g)-kicktipp_punkte(ref["tipp"], h, g))
    n = len(delta)
    if not n:
        return {"n": 0}
    mittel = sum(delta)/n
    se = math.sqrt(sum((x-mittel)**2 for x in delta)/(n-1)/n) if n > 1 else None
    return {"n": n, "referenz": kennzahlen(a), "kandidat": kennzahlen(b),
            "delta_punkte": round(mittel, 4),
            "intervall95_deskriptiv": [round(mittel-1.96*se,4),round(mittel+1.96*se,4)] if se is not None else None,
            "status": "zu_wenig_daten" if n < 300 else "unabhaengige_folgepruefung_noetig"}


def auswertung(zeilen):
    ergebnis = {}
    for liga in ("gesamt", *config.LIGEN):
        gruppe = [(e,s) for e,s in zeilen if liga=="gesamt" or s.liga==liga]
        namen = sorted({v for e,s in gruppe for v in e.get("varianten",{}) if v.startswith("labor_")})
        ergebnis[liga] = {n.removeprefix("labor_"): gepaart(gruppe,n) for n in namen}
    return ergebnis


def datenstatus(bestand, prognosen, aufstellungen, ki, nun):
    erg={}
    for liga in config.LIGEN:
        spiele=[s for s in bestand.spiele if s.liga==liga and s.saison==config.AKTUELLE_SAISON and not s.gespielt and s.anstoss>nun and s.id in prognosen]
        erg[liga]={"offen":len(spiele),"markt":sum(bool(prognosen[s.id].get("p_markt")) for s in spiele),
                   "tor_markt":sum(prognosen[s.id].get("tor_markt",{}).get("ueber25") is not None for s in spiele),
                   "handicap":sum(prognosen[s.id].get("tor_markt",{}).get("handicap") is not None for s in spiele),
                   "markt_mit_abrufzeit":sum(bool(prognosen[s.id].get("markt_info",{}).get("stand")) for s in spiele),
                   "aufstellung_vor_anpfiff":sum(zeit_vor(aufstellungen.get(str(s.id),{}).get("vor_anpfiff",{}).get("stand"),s.anstoss) for s in spiele),
                   "ki_vor_anpfiff":sum(zeit_vor(ki.get(str(s.id),{}).get("stand"),s.anstoss) for s in spiele)}
    return erg
