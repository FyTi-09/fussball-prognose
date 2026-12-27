"""Entropie-Kalibrierung ganzer Ergebnisverteilungen.
Handicap: asiatische Ganz-, Halb- und Viertellinien. Faire 2-Wege-Quoten
werden als Verhältnis erwarteter Gewinn- zu Verlustanteile modelliert.
Kein echter Einsatz, keine Auswahl produktiver Tipps in diesem Modul.
"""
from __future__ import annotations

import math
import numpy as np
from scipy.optimize import minimize
from scipy.special import logsumexp


def handicap_anteile(shape, linie):
    """Gewinn-/Verlustanteil des Heim-Handicaps; Push trägt weder Gewinn
    noch Verlust bei. Viertellinien sind je eine halbe benachbarte Linie."""
    if not math.isfinite(linie) or abs(linie)>8 or abs(linie*4-round(linie*4))>1e-8:
        raise ValueError("Ungültige Handicap-Linie")
    i,j=np.indices(shape)
    k=round(linie*4)
    linien=(linie-.25,linie+.25) if k%2 else (linie,)
    gewinn=np.mean([(i-j+x)>0 for x in linien],axis=0)
    verlust=np.mean([(i-j+x)<0 for x in linien],axis=0)
    return gewinn,verlust


def kalibriere(m, markt, tor_markt):
    """Minimiere KL-Abstand zur Basismatrix bei linearen Marktvorgaben.
    Widersprüchliche, unvollständige oder numerisch nicht erfüllbare
    Vorgaben ergeben None statt einer scheinbar exakten Prognose."""
    basis=np.asarray(m,dtype=float)
    p=np.asarray(markt,dtype=float)
    if basis.ndim!=2 or basis.shape[0]!=basis.shape[1] or not np.isfinite(basis).all() or (basis<0).any() or basis.sum()<=0:
        return None
    if p.shape!=(3,) or not np.isfinite(p).all() or (p<=0).any() or abs(p.sum()-1)>.002:
        return None
    p=p/p.sum()
    i,j=np.indices(basis.shape)
    f=[(i>j).astype(float)-p[0],(i==j).astype(float)-p[1]]
    try:
        for key,maske in (("ueber25",i+j>=3),("btts",(i>0)&(j>0))):
            q=tor_markt.get(key)
            if q is not None:
                q=float(q)
                if not 0<q<1:return None
                f.append(maske.astype(float)-q)
        ah=tor_markt.get("handicap")
        if ah is not None:
            q=float(ah["p_heim"])
            if not 0<q<1:return None
            gewinn,verlust=handicap_anteile(basis.shape,float(ah["linie"]))
            f.append((1-q)*gewinn-q*verlust)
    except (ValueError,TypeError,KeyError):
        return None
    if len(f)==2:
        return None
    A=np.asarray(f).reshape(len(f),-1)
    logp=np.log(np.maximum(basis.ravel()/basis.sum(),1e-300))
    def dual(theta):
        z=logp+theta@A
        l=logsumexp(z)
        v=np.exp(z-l)
        return l,A@v
    fit=minimize(dual,np.zeros(len(f)),jac=True,method="L-BFGS-B",
                 bounds=[(-35,35)]*len(f),options={"maxiter":150,"ftol":1e-13,"gtol":1e-8})
    z=logp+fit.x@A
    v=np.exp(z-logsumexp(z))
    if not np.isfinite(v).all() or np.max(np.abs(A@v))>1e-5:
        return None
    return v.reshape(basis.shape)


def temperatur(m, faktor):
    """Ändert die Schärfe der Torverteilung; nur als Vergleichskandidat."""
    if faktor<=0:
        raise ValueError("Temperatur muss positiv sein")
    a=np.asarray(m,dtype=float)**(1/faktor)
    return a/a.sum()
