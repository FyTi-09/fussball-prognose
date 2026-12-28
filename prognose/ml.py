"""Experiment: LightGBM auf zeitlich erzeugten Prognosemerkmalen.
Kein Training auf den Testspielen, kein produktiver Einsatz ohne Folgetest.
"""
from __future__ import annotations

import numpy as np

from . import config
from .bewertung import kennzahlen, tendenz_von
from .modell import ergebnis_matrix, tendenz
from .vorhersage import passe_matrix_an, waehle_tipp


def _merkmale(d, name):
    lam, mu, rho = d["var"][name]
    p = tendenz(ergebnis_matrix(lam, mu, rho))
    a = d["alternative"]["dynamisch90"]
    b = d["alternative"]["dynamisch180"]
    liga = [float(d["liga"] == l) for l in config.LIGEN]
    # Kein Markt: fairer Vergleich des eigenständigen Modells (auch 3. Liga).
    return [lam, mu, rho, *p, *a, *b, *liga]


def vergleiche(datensaetze, name, optimierung, test):
    try:
        import lightgbm as lgb
    except (ImportError, OSError):
        return {}
    train = [d for d in datensaetze if optimierung(d)]
    holdout = [d for d in datensaetze if test(d)]
    labels = [tendenz_von(d["h"], d["g"]) for d in train]
    if len(train) < 500 or len(set(labels)) != 3 or not holdout:
        return {}
    x = np.asarray([_merkmale(d, name) for d in train])
    clf = lgb.train({"objective": "multiclass", "num_class": 3,
                     "learning_rate": 0.035, "num_leaves": 7,
                     "min_data_in_leaf": 60, "lambda_l2": 5.0,
                     "verbosity": -1, "num_threads": 1,
                     "deterministic": True, "force_col_wise": True, "seed": 42},
                    lgb.Dataset(x, label=labels), num_boost_round=80)
    pred = clf.predict(np.asarray([_merkmale(d, name) for d in holdout]))
    zeilen = {liga: [] for liga in config.LIGEN}
    for d, p in zip(holdout, pred):
        if not np.isfinite(p).all() or (p < 0).any() or p.sum() <= 0:
            continue
        p = p / p.sum()
        m = passe_matrix_an(ergebnis_matrix(*d["var"][name]), tuple(p))
        zeilen[d["liga"]].append({"p": list(p), "tipp": list(waehle_tipp(m)),
                                  "h": d["h"], "g": d["g"]})
    return {liga: kennzahlen(z) for liga, z in zeilen.items() if z}


def vergleiche_weitere(datensaetze,name,optimierung,test):
    """CatBoost/XGBoost, nur historischer Holdout; optionale Bibliotheken.
    Dieselben marktfreien Features, feste Hyperparameter, keine Testauswahl."""
    from .vorhersage import waehle_kicktipp
    train=[d for d in datensaetze if optimierung(d)]
    holdout=[d for d in datensaetze if test(d)]
    y=np.array([tendenz_von(d["h"],d["g"]) for d in train])
    if len(train)<500 or len(set(y))!=3 or not holdout:
        return {"status":{"catboost":"zu_wenig_daten","xgboost":"zu_wenig_daten"},"modelle":{}}
    x=np.asarray([_merkmale(d,name) for d in train])
    xt=np.asarray([_merkmale(d,name) for d in holdout])
    aus={"status":{},"modelle":{}}
    prognosen = {}
    for typ in ("catboost","xgboost"):
        try:
            if typ=="catboost":
                from catboost import CatBoostClassifier
                clf=CatBoostClassifier(iterations=100,depth=4,learning_rate=.035,l2_leaf_reg=8,loss_function="MultiClass",random_seed=42,thread_count=1,verbose=False,allow_writing_files=False)
            else:
                from xgboost import XGBClassifier
                clf=XGBClassifier(n_estimators=100,max_depth=3,learning_rate=.035,reg_lambda=8,min_child_weight=10,objective="multi:softprob",num_class=3,random_state=42,n_jobs=1,tree_method="hist")
            clf.fit(x,y)
            pred=clf.predict_proba(xt)
        except (ImportError,OSError) as exc:
            aus["status"][typ]="bibliothek_fehlt"
            continue
        except Exception as exc:
            aus["status"][typ]="fit_fehler_"+type(exc).__name__
            continue
        pred = np.asarray(pred, dtype=float)
        if (pred.shape != (len(holdout), 3) or not np.isfinite(pred).all()
                or (pred < 0).any() or (pred.sum(axis=1) <= 0).any()):
            aus["status"][typ] = "ungueltige_prognosen"
            continue
        prognosen[typ] = pred / pred.sum(axis=1, keepdims=True)
    if len(prognosen) == 2:
        prognosen["ensemble_50_50"] = (prognosen["catboost"] + prognosen["xgboost"]) / 2
    for typ, pred in prognosen.items():
        z={l:[] for l in config.LIGEN}
        for d,p in zip(holdout,pred):
            m=passe_matrix_an(ergebnis_matrix(*d["var"][name]),tuple(p))
            z[d["liga"]].append({"p":list(p),"tipp":list(waehle_kicktipp(m)[0]),"h":d["h"],"g":d["g"]})
        aus["modelle"][typ]={l:kennzahlen(v) for l,v in z.items() if v}
        aus["status"][typ]="historisch_getestet"
    return aus


def pruefe_installation():
    """Prüft auch Fit und Wahrscheinlichkeiten der sklearn-Schnittstellen."""
    from catboost import CatBoostClassifier
    from xgboost import XGBClassifier
    x = np.arange(60).reshape(30, 2)
    y = np.arange(30) % 3
    for clf in (CatBoostClassifier(iterations=2, verbose=False, allow_writing_files=False, thread_count=1),
                XGBClassifier(n_estimators=2, n_jobs=1)):
        p = clf.fit(x, y).predict_proba(x[:3])
        if p.shape != (3, 3) or not np.allclose(p.sum(axis=1), 1):
            raise RuntimeError(f"Ungültige Testprognose von {type(clf).__name__}")


if __name__ == "__main__":
    pruefe_installation()
