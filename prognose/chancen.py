"""Experimentelle gegnerbereinigte xG mit getrennten Heim-/Gastmittelwerten."""
from collections import defaultdict
from datetime import timedelta

import numpy as np

from .modell import ergebnis_matrix


class Chancen:
    def __init__(self, spiele, zeit, daten):
        gruppen = defaultdict(list)
        self.profile = {}
        self.basis = {}
        for s in spiele:
            if not s.gespielt or s.id not in daten or s.liga not in ("bl1", "bl2", "bl3"):
                continue
            alter = zeit - s.anstoss
            if timedelta(hours=3) <= alter <= timedelta(days=365):
                gruppen[s.liga].append((s, daten[s.id], .5 ** (alter.total_seconds()/86400/120)))
        for liga, gruppe in gruppen.items():
            self._fit(liga, gruppe)

    def _fit(self, liga, gruppe):
        ids = sorted({t for s, _, _ in gruppe for t in (s.heim_id, s.gast_id)})
        idx = {t: i for i, t in enumerate(ids)}
        n = len(ids)
        design = np.zeros((2*len(gruppe), 2*n+2))
        werte, gewichte = [], []
        bilanz = defaultdict(lambda: np.zeros(5))
        for i, (s, (h, g), w) in enumerate(gruppe):
            for j, (a, b, x, gegen, tore) in enumerate([
                    (s.heim_id, s.gast_id, h, g, s.tore_heim),
                    (s.gast_id, s.heim_id, g, h, s.tore_gast)]):
                design[2*i+j, [idx[a], n+idx[b], 2*n+j]] = 1
                werte.append(x)
                gewichte.append(w)
                bilanz[a] += [1, w, w*x, w*gegen, w*(tore-x)]
        # Ridge stabilisiert Teamwerte bei wenig Daten. Ligamittel bleiben frei.
        xtw = design.T * gewichte
        strafe = np.diag([8.]*(2*n) + [0., 0.])
        beta = np.linalg.solve(xtw @ design + strafe, xtw @ werte)
        self.basis[liga] = beta[-2:]
        for t, i in idx.items():
            anzahl, w, x, gegen, abschluss = bilanz[t]
            if anzahl >= 6 and w >= 3:
                self.profile[liga, t] = dict(n=int(anzahl), xg=x/w, xga=gegen/w,
                    angriff=beta[i], abwehr=beta[n+i], abschluss=abschluss/(20+w))

    def matrix(self, spiel):
        teams = [self.profile.get((spiel.liga, t)) for t in (spiel.heim_id, spiel.gast_id)]
        if not all(teams):
            return None
        raten = [self.basis[spiel.liga][i] + t["angriff"] + teams[1-i]["abwehr"]
                 + t["abschluss"] for i, t in enumerate(teams)]
        return ergebnis_matrix(*np.clip(raten, .15, 5), 0)


def vergleich(spiele, daten, saison):
    """Wochenweise, nur identische Partien mit ausreichend xG-Historie."""
    from .alternativ import Dynamisch
    from .backtest import _bloecke
    from .bewertung import kennzahlen, kicktipp_punkte
    from scipy.stats import t
    from .modell import tendenz
    from .vorhersage import waehle_kicktipp

    zeilen = {liga: {"xg120": [], "chancen_v1": []} for liga in ("bl1", "bl2", "bl3")}
    differenzen = defaultdict(list)
    for block in _bloecke([s for s in spiele if s.gespielt and s.saison == saison and s.liga in zeilen]):
        zeit = min(s.anstoss for s in block) - timedelta(hours=24)
        neu = Chancen(spiele, zeit, daten)
        alt = Dynamisch(spiele, zeit, 120, xg=daten)
        delta = defaultdict(list)
        for s in block:
            m = neu.matrix(s)
            if m is None:
                continue
            for name, matrix in (("xg120", alt.matrix(s)), ("chancen_v1", m)):
                zeilen[s.liga][name].append(dict(p=list(tendenz(matrix)),
                    tipp=list(waehle_kicktipp(matrix)[0]), h=s.tore_heim, g=s.tore_gast))
            vorher, nachher = (zeilen[s.liga][k][-1]["tipp"] for k in ("xg120", "chancen_v1"))
            delta[s.liga].append(kicktipp_punkte(nachher, s.tore_heim, s.tore_gast)
                                 - kicktipp_punkte(vorher, s.tore_heim, s.tore_gast))
        for liga, werte in delta.items():
            differenzen[liga].append(werte)
    aus = {liga: {name: kennzahlen(rows) for name, rows in v.items()} for liga, v in zeilen.items()}
    for liga, gruppen in differenzen.items():
        k = len(gruppen)
        if k < 2:
            continue
        n = sum(map(len, gruppen))
        mittel = sum(map(sum, gruppen)) / n
        var = sum((sum(g) - len(g)*mittel)**2 for g in gruppen) * k/(k-1)/n**2
        rand = float(t.ppf(.975, k-1)) * var**.5
        aus[liga]["wochen"] = k
        aus[liga]["delta95"] = [round(mittel-rand, 4), round(mittel+rand, 4)]
    return aus
