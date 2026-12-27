"""Prospektives, regularisiertes Personalmodell mit Poisson-Offset.
Nur belegte Startelf und Vorab-Basisraten abgeschlossener Spiele.
Koeffizienten beschreiben Zusammenhänge, keine kausalen Spielerstärken.
"""
from collections import Counter
from datetime import datetime, timedelta
import math
import numpy as np
from scipy.sparse import csr_matrix
from scipy.optimize import minimize
from . import config
from .modell import ergebnis_matrix
from .vorhersage import passe_matrix_an

MIN_SPIELE=200
MIN_EINSATZ=8
RIDGE=30.

def vorab(auf,s,nun):
    try:
        return datetime.fromisoformat(auf["stand"])<=nun and datetime.fromisoformat(auf["stand"])<s.anstoss and all(
            len({p["id"] for p in auf["teams"][r]["spieler"] if p.get("id") is not None})==11 for r in ("heim","gast"))
    except (KeyError,ValueError,TypeError):
        return False

def merkmale(auf,rolle):
    gegen="gast" if rolle=="heim" else "heim"
    aus=[]
    for r,art in ((rolle,"angriff"),(gegen,"gegentreffer")):
        x=auf["teams"][r]
        aus.extend(f"{art}:spieler:{p['id']}" for p in x["spieler"])
        if x.get("trainer_id") is not None:
            aus.append(f"{art}:trainer:{x['trainer_id']}")
        if x.get("formation"):
            aus.append(f"{art}:formation:{x['formation']}")
    if auf.get("schiedsrichter"):
        aus.append("ref:"+auf["schiedsrichter"])
    return sorted(set(aus))

def trainiere(bestand,arch,nun):
    zeilen=[]; n=0
    for s in bestand.spiele:
        if not s.gespielt or s.tore_gast is None or s.anstoss+timedelta(hours=3)>nun or nun-s.anstoss>timedelta(days=730):
            continue
        e=arch.get(str(s.id),{})
        auf=e.get("aufstellung") or {}
        basis=e.get("personal_basis") or {}
        try:
            if e.get("anstoss")!=s.anstoss.isoformat() or not datetime.fromisoformat(e["gespeichert"])<s.anstoss or not vorab(auf,s,nun):
                continue
            raten=[float(basis["heim"]),float(basis["gast"])]
            if not all(math.isfinite(x) and .05<=x<=10 for x in raten):
                continue
        except (ValueError,TypeError,KeyError):
            continue
        n+=1
        for rolle,rate,tor in zip(("heim","gast"),raten,(s.tore_heim,s.tore_gast)):
            zeilen.append((merkmale(auf,rolle),rate,tor))
    info={"n":n,"status":"zu_wenig_daten","merkmale":0}
    if n<MIN_SPIELE:
        return {},info
    counts=Counter(k for ks,_,_ in zeilen for k in ks)
    idx={k:i for i,k in enumerate(sorted(k for k,v in counts.items() if v>=MIN_EINSATZ))}
    if not idx:return {},info
    row=[]; col=[]
    for i,(ks,_,_) in enumerate(zeilen):
        for k in ks:
            if k in idx:row.append(i);col.append(idx[k])
    X=csr_matrix((np.ones(len(row)),(row,col)),shape=(len(zeilen),len(idx)))
    offset=np.log([r for _,r,_ in zeilen]); y=np.asarray([t for _,_,t in zeilen])
    def ziel(b):
        eta=offset+X@b; mu=np.exp(eta)
        return float(np.sum(mu-y*eta)+RIDGE/2*(b@b)), np.asarray(X.T@(mu-y))+RIDGE*b
    fit=minimize(ziel,np.zeros(len(idx)),jac=True,method="L-BFGS-B",bounds=[(-.2,.2)]*len(idx),options={"maxiter":200})
    if not fit.success or not np.isfinite(fit.x).all():
        return {},{**info,"status":"fit_fehlgeschlagen"}
    return {k:float(fit.x[i]) for k,i in idx.items()},{**info,"status":"experimentell","merkmale":len(idx)}

def basis(p):
    m=passe_matrix_an(ergebnis_matrix(p["lam"],p["mu"],p["rho"]),tuple(p.get("p_markt") or p["p"]))
    i,j=np.indices(m.shape)
    return {"heim":float((i*m).sum()),"gast":float((j*m).sum())}

def matrix(p,auf,s,nun,koeff):
    if not koeff or not vorab(auf,s,nun):
        return None
    r=basis(p)
    faktoren=[math.exp(float(np.clip(sum(koeff.get(k,0) for k in merkmale(auf,rolle)),-.25,.25))) for rolle in ("heim","gast")]
    if all(abs(x-1)<1e-10 for x in faktoren):return None
    m=ergebnis_matrix(r["heim"]*faktoren[0],r["gast"]*faktoren[1],p["rho"])
    return m,{"heim_faktor":faktoren[0],"gast_faktor":faktoren[1]}
