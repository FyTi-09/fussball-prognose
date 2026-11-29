"""Liga-Statistiken der Vorjahre – Vergleichswerte für den Tab Statistik.

Die laufende Saison rechnet die Webseite selbst aus den Spielen (live aktuell).
Hier entstehen nur die Vergleichszahlen der abgeschlossenen Spielzeiten.
"""
from __future__ import annotations

from collections import Counter

from .daten import Spiel


def kennzahlen(spiele: list[Spiel]) -> dict:
    """Ø Tore, Anteil Heimsieg/Remis/Auswärtssieg, Über 2,5, beide treffen, Ergebnisse."""
    gespielt = [s for s in spiele if s.gespielt]
    n = len(gespielt)
    if not n:
        return {"n": 0}
    tore = sum(s.tore_heim + s.tore_gast for s in gespielt)
    heim = sum(1 for s in gespielt if s.tore_heim > s.tore_gast)
    remis = sum(1 for s in gespielt if s.tore_heim == s.tore_gast)
    ergebnisse = Counter(f"{s.tore_heim}:{s.tore_gast}" for s in gespielt)
    return {
        "n": n,
        "tore_schnitt": round(tore / n, 3),
        "anteile": [round(heim / n, 4), round(remis / n, 4), round((n - heim - remis) / n, 4)],
        "ueber25": round(sum(1 for s in gespielt if s.tore_heim + s.tore_gast > 2) / n, 4),
        "beide_treffen": round(sum(1 for s in gespielt if s.tore_heim and s.tore_gast) / n, 4),
        "ergebnisse": {e: round(k / n, 4) for e, k in ergebnisse.most_common(12)},
    }


def vorjahre(spiele: list[Spiel], liga: str, aktuelle_saison: int, anzahl: int = 5) -> dict:
    """Kennzahlen der letzten `anzahl` abgeschlossenen Spielzeiten zusammen."""
    saisons = list(range(aktuelle_saison - anzahl, aktuelle_saison))
    auswahl = [s for s in spiele if s.liga == liga and s.saison in saisons]
    return {"saisons": saisons, **kennzahlen(auswahl)}
