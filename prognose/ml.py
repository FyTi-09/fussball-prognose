"""Experiment: LightGBM auf zeitlich erzeugten Prognosemerkmalen.
Kein Training auf den Testspielen, kein produktiver Einsatz ohne Folgetest.
"""
from __future__ import annotations

import numpy as np

from . import config
from .bewertung import kennzahlen, tendenz_von
from .modell import ergebnis_matrix, tendenz
from .vorhersage import passe_matrix_an, waehle_kicktipp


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
        zeilen[d["liga"]].append({"p": list(p), "tipp": list(waehle_kicktipp(m)[0]),
                                  "h": d["h"], "g": d["g"]})
    return {liga: kennzahlen(z) for liga, z in zeilen.items() if z}
