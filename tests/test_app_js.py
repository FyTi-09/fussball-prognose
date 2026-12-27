"""Die Webseite rechnet Tipps im Browser neu (Tab Tipprunde). Sie muss dasselbe
ergeben wie Python – sonst tippst du etwas anderes, als der Test gemessen hat."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from prognose.bewertung import kicktipp_punkte
from prognose.modell import ergebnis_matrix, tendenz
from prognose.vorhersage import passe_matrix_an, waehle_kicktipp

APP = Path(__file__).resolve().parent.parent / "site" / "app.js"
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="node nicht installiert")


def _js_funktionen() -> str:
    """Schneidet die reinen Rechenfunktionen aus app.js heraus."""
    src = (APP.parent / "live-math.js").read_text(encoding="utf-8") + "\n" + APP.read_text(encoding="utf-8")
    teile = []
    for name in ("poissonPmf", "matrix", "tendenzAus", "passeAn", "punkteFuer"):
        m = re.search(rf"^function {name}\(.*?^}}", src, re.S | re.M)
        assert m, f"{name} nicht in app.js gefunden"
        teile.append(m.group(0))
    tend = re.search(r"^const tendenz = .*?;$", src, re.M).group(0)
    vorl = re.search(r"^const REGEL_VORLAGEN = \{.*?^\};", src, re.S | re.M).group(0)
    bt = re.search(r"^function besterTipp\(.*?^}", src, re.S | re.M).group(0)
    return "\n".join([tend, vorl, *teile, bt])


def _node(code: str):
    out = subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


FAELLE = [(1.6, 1.1, -0.06, None), (0.9, 1.9, -0.04, None), (1.3, 1.2, -0.05, [0.62, 0.22, 0.16]),
          (1.2, 1.2, 0.0, [0.30, 0.34, 0.36])]


@pytest.mark.parametrize("lam, mu, rho, markt", FAELLE)
def test_tipprunde_gleich_python(lam, mu, rho, markt):
    m = ergebnis_matrix(lam, mu, rho)
    p = tendenz(m)
    prog = {"lam": lam, "mu": mu, "rho": rho, "p": list(p), "p_markt": markt}
    js = _js_funktionen() + f"""
      const r = {{...REGEL_VORLAGEN.kicktipp, modus: "punkte"}};
      console.log(JSON.stringify(besterTipp({{prognose: {json.dumps(prog)}}}, r)));"""
    erg = _node(js)
    ziel = markt if markt else p
    py_tipp, py_erw = waehle_kicktipp(passe_matrix_an(m, ziel))
    assert erg["tipp"] == list(py_tipp)
    assert erg["erw"] == pytest.approx(py_erw, abs=1e-9)


def test_punkteregel_js_gleich_python():
    js = _js_funktionen() + """
      const r = REGEL_VORLAGEN.kicktipp, aus = [];
      for (let a=0;a<5;a++) for (let b=0;b<5;b++) for (let i=0;i<5;i++) for (let j=0;j<5;j++)
        aus.push([a,b,i,j,punkteFuer(a,b,i,j,r)]);
      console.log(JSON.stringify(aus));"""
    for a, b, i, j, pkt in _node(js):
        assert pkt == kicktipp_punkte((a, b), i, j), (a, b, i, j)


@pytest.mark.parametrize("markt", [None, (0.55, 0.25, 0.20), (0.20, 0.27, 0.53)])
def test_gespeicherter_tipprunde_tipp_gleich_seite(markt):
    """Was im Archiv als 'tipprunde' gemessen wird, muss genau der Tipp sein,
    den der Tab Tipprunde anzeigt."""
    import numpy as np
    from datetime import datetime, timezone
    from prognose.daten import Spiel
    from prognose.einfluesse import Einfluesse
    from prognose.modell import Modell
    from prognose.vorhersage import prognose

    mod = Modell(team_index={1: 0, 2: 1}, team_liga=np.array([0, 0]), basis=0.2,
                 heimvorteil=np.array([0.25, 0.2, 0.2]), angriff=np.array([0.2, -0.1]),
                 abwehr=np.array([0.1, -0.15]), liga_angriff=np.zeros(3), liga_abwehr=np.zeros(3),
                 beta=np.array([]), rho=-0.05, merkmale=[])
    s = Spiel(1, "bl1", 2026, 1, datetime(2026, 12, 1, tzinfo=timezone.utc), 1, 2, None, None, False)
    p = prognose(mod, s, Einfluesse([], [], []), markt, 0.5, mit_begruendung=False)
    js = _js_funktionen() + f"""
      const r = {{...REGEL_VORLAGEN.kicktipp, modus: "punkte"}};
      console.log(JSON.stringify(besterTipp({{prognose: {json.dumps(p)}}}, r)));"""
    assert _node(js)["tipp"] == p["tipp_tipprunde"]


def test_live_matrix_vor_anpfiff_und_spielende():
    src = (APP.parent / "live-math.js").read_text(encoding="utf-8") + "\n" + APP.read_text(encoding="utf-8")
    live = re.search(r"^function liveMatrix\(.*?^}", src, re.S | re.M).group(0)
    js = _js_funktionen() + "\n" + live + """
      const p = {lam: 1.6, mu: 1.1, rho: -0.05, p: [0.6, 0.25, 0.15]};
      const a = liveMatrix(p, [0,0], 0);
      const b = liveMatrix(p, [2,1], 60);
      const c = liveMatrix(p, [2,1], 90);
      console.log(JSON.stringify({start: tendenzAus(a), sum: b.flat().reduce((a,b)=>a+b,0), ende: c[0][0]}));
    """
    erg = _node(js)
    assert erg["start"] == pytest.approx([0.6, 0.25, 0.15], abs=1e-9)
    assert erg["sum"] == pytest.approx(1.0)
    assert erg["ende"] == pytest.approx(1.0)


def test_dashboard_auswahl_und_filter():
    src = APP.read_text(encoding="utf-8")
    teile = [re.search(rf"^function {name}\(.*?^}}", src, re.S | re.M).group(0)
             for name in ("uebersichtAuswahl", "passtSpiel")]
    # Einzeilige Hilfsfunktion separat, da die anderen mehrzeilig sind.
    js = "\n".join(teile) + """
      const spiele=[
        {id:1,anstoss:"2026-12-27T16:00:00Z",beendet:true},
        {id:2,anstoss:"2026-12-27T18:00:00Z",live:true},
        {id:3,anstoss:"2026-12-28T18:00:00Z"},
        {id:4,anstoss:"2026-12-29T18:00:00Z"},
        {id:5,anstoss:"2026-12-26T18:00:00Z"}];
      const x=uebersichtAuswahl(spiele,Date.parse("2026-12-27T18:30:00Z"));
      console.log(JSON.stringify({live:x.live.map(s=>s.id),offen:x.offen.map(s=>s.id),
        filter:[passtSpiel("alle"," BAYERN ","offen","FC Bayern"),passtSpiel("live","","offen","FC Bayern"),passtSpiel("offen","Dortmund","offen","FC Bayern")]}));
    """
    assert _node(js) == {"live":[2],"offen":[3,4],"filter":[True,False,False]}


def test_scoreboard_zeigt_keinen_tipp_nach_anpfiff():
    src = APP.read_text(encoding="utf-8")
    fn = re.search(r"^function spielKurz\(.*?^}", src, re.S | re.M).group(0)
    js = fn + """
      const nun=Date.parse("2026-12-27T18:00:00Z");
      const b=s=>({tipp:[2,1],p:[0.5,0.3,0.2]}), l=s=>({p:[0.7,0.2,0.1]});
      const basis={anstoss:"2026-12-28T18:00:00Z",prognose:{}};
      console.log(JSON.stringify([
        spielKurz(basis,nun,b,l),
        spielKurz({...basis,anstoss:"2026-12-26T18:00:00Z"},nun,b,l),
        spielKurz({...basis,live:true,erg:[1,0]},nun,b,l),
        spielKurz({...basis,beendet:true,erg:[3,2],prognose_vorher:{tipprunde:{tipp:[2,1]}}},nun,b,l)
      ]));
    """
    a,b,c,d=_node(js)
    assert a["wert"]=="2:1" and a["label"]=="Tipp"
    assert b["p"] is None and b["status"]=="Status offen"
    assert c["wert"]=="1:0" and c["label"]=="Spielstand"
    assert d["wert"]=="3:2" and d["tipp"]=="2:1" and d["p"] is None
