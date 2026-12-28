"""Experimentelles dynamisches Gamma-Poisson-Modell mit Liga-Shrinkage.

Nur Ergebnisse, deren Anstoß mindestens 3 Stunden vor dem Prognosestichtag liegt.
xG ist optional; fehlende Werte werden nicht als null interpretiert. Die
posterior-prädiktive Negativbinomial-Approximation bildet auch die Unsicherheit
der Mannschaftsstärke ab. Aktivierung ausschließlich nach zeitlichem Vergleich.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
import math

import numpy as np
from scipy.stats import nbinom, poisson

from . import config
from .modell import tendenz


class Dynamisch:
    def __init__(self, spiele, stichtag, halbwert=120, prior=8.0, xg=None):
        self.prior = prior
        self.xg_n = 0
        self.xg_ligen = set()
        self.n = 0
        self.ligen = defaultdict(lambda: [0.0, 0.0, 0.0])
        self.teams = defaultdict(lambda: [0.0, 0.0, 0.0, 0.0])
        werte = []
        for s in spiele:
            if not s.gespielt or s.anstoss + timedelta(hours=3) > stichtag:
                continue
            tage = (stichtag - s.anstoss).total_seconds() / 86400
            if tage > 3 * 365:
                continue
            w = 0.5 ** (tage / halbwert)
            h, g = float(s.tore_heim), float(s.tore_gast)
            if xg and s.id in xg:
                xh, xg_ = xg[s.id]
                if all(math.isfinite(x) and 0 <= x <= 15 for x in (xh, xg_)):
                    h, g = (h + 2 * xh) / 3, (g + 2 * xg_) / 3
                    self.xg_n += 1
                    self.xg_ligen.add(s.liga)
            self.n += 1
            werte.append((s, h, g, w))
            l = self.ligen[s.liga]
            l[0] += w * h
            l[1] += w * g
            l[2] += w
        for s, h, g, w in werte:
            lh, lg = self.liga_raten(s.liga)
            heim = self.teams[(s.liga, s.heim_id)]
            gast = self.teams[(s.liga, s.gast_id)]
            heim[0] += w * h; heim[1] += w * lh
            heim[2] += w * g; heim[3] += w * lg
            gast[0] += w * g; gast[1] += w * lg
            gast[2] += w * h; gast[3] += w * lh

    def liga_raten(self, liga):
        h, g, w = self.ligen[liga]
        # schwache, feste Liga-Priors verhindern Nullraten bei kleinen Stichproben
        return (h + 15.0) / (w + 10), (g + 12.0) / (w + 10)

    def _gamma(self, liga, team, offset):
        s = self.teams[(liga, team)]
        shape = self.prior + s[offset]
        rate = self.prior + s[offset + 1]
        return shape / rate, shape / rate ** 2

    def _verteilung(self, basis, a, b):
        am, av = a
        bm, bv = b
        mittel = basis * am * bm
        var_rate = basis ** 2 * (av * bv + av * bm ** 2 + bv * am ** 2)
        k = np.arange(config.MAX_TORE + 1)
        if var_rate < 1e-10:
            return poisson.pmf(k, mittel)
        return nbinom.pmf(k, mittel ** 2 / var_rate, mittel / (mittel + var_rate))

    def matrix(self, spiel):
        lh, lg = self.liga_raten(spiel.liga)
        h, g = spiel.heim_id, spiel.gast_id
        a = self._verteilung(lh, self._gamma(spiel.liga, h, 0), self._gamma(spiel.liga, g, 2))
        b = self._verteilung(lg, self._gamma(spiel.liga, g, 0), self._gamma(spiel.liga, h, 2))
        m = np.outer(a, b)
        return m / m.sum()

    def prognose(self, spiel):
        return tendenz(self.matrix(spiel))
