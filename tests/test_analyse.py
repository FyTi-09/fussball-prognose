from datetime import datetime, timezone
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from prognose import archiv, ki
from prognose.aufstellungen import live_xg


def test_verlauf():
    spiel = SimpleNamespace(heim_id=1, gast_id=2, anstoss=datetime(2026, 1, 4, tzinfo=timezone.utc))
    snap = {"zeit": "2026-01-03T00:00:00+00:00",
            "varianten": {"endprognose": {"p": [.4, .3, .3]}}}
    e = dict(heim=1, gast=2, anstoss=spiel.anstoss.isoformat(),
             snapshots={"a": snap, "b": dict(snap, zeit=spiel.anstoss.isoformat())},
             stichtage={"24": snap, "72": snap})
    assert archiv.verlauf(e, spiel) == [{"stunden": 24, "zeit": snap["zeit"], "p": [.4, .3, .3]}]
    assert archiv.verlauf(dict(e, gast=3), spiel) == []
    assert archiv.verlauf(dict(e, anstoss=snap["zeit"]), spiel) == []


def test_live_xg():
    def team(i, x):
        return {"team": {"id": i}, "statistics": [{"type": "expected_goals", "value": x}]}
    f = {"teams": {"home": {"id": 1}, "away": {"id": 2}},
         "statistics": [team(2, "0.66"), team(1, "0")]}
    assert live_xg(f) == [0, .66]
    f["statistics"][0] = team(2, "NaN")
    assert live_xg(f) is None


def test_nachrichten(monkeypatch):
    daten = ["Mon, 01 Jan 2024 12:00:00 GMT", "Wed, 01 Jan 2098 12:00:00 GMT", ""]
    rss = "<rss>" + "".join(f"<item><title>A</title><link>https://example.org</link><pubDate>{d}</pubDate></item>" for d in daten) + "</rss>"
    monkeypatch.setattr(ki.SITZUNG, "get", lambda *a, **k: SimpleNamespace(
        content=rss.encode(), raise_for_status=lambda: None))
    assert len(ki.nachrichten("Test")) == 1


@pytest.mark.skipif(not shutil.which("node"), reason="Node fehlt")
def test_live_szenario():
    src = (Path(__file__).parents[1] / "site/live-math.js").read_text()
    subprocess.run(["node"], input=src + """
const assert = require("node:assert/strict");
const p = {lam:1.2,mu:1.2};
const test = (rot, xg=null) => liveSzenario(p,[0,0],60,30,rot,xg,[1,1]);
const basis = test([0,0]);
assert(Math.abs(basis[0]-basis[2])<1e-10);
assert(test([1,0])[0]<basis[0]);
assert(test([0,0],[2,0])[0]>basis[0]);
assert.deepEqual(liveSzenario(p,[1,0],93,0,[0,0],null,[1,1]),[1,0,0]);
const sp = {erg:[0,0],live_beobachtet:{minute:60,stand:new Date(),erg:[0,1]}};
assert.equal(frischerStand(sp), null);
""", text=True, check=True)


def test_quellennummer_allein_reicht_nicht():
    artikel = dict(team="heim", titel="Start offen", quelle="Sport", link="https://example.org")
    daten = [dict(id=1, artikel=[artikel])]
    info = dict(team="heim", text="Start offen", quellen=[1, 1])
    antwort = {"spiele": [dict(id=1, infos=[info, dict(info, team="gast"), dict(info, text="Start sicher")])]}
    infos = ki._pruefe(antwort, daten, "Test")[1]["infos"]
    assert len(infos) == len(infos[0]["quellen"]) == 1


def test_chancen_zeitgrenze():
    from datetime import timedelta
    from prognose.chancen import Chancen

    zeit = datetime(2026, 1, 1, tzinfo=timezone.utc)
    spiele = [SimpleNamespace(heim_id=1, gast_id=2, liga="bl1", id=i, gespielt=True,
                              tore_heim=1, tore_gast=0, anstoss=zeit-timedelta(days=i))
              for i in range(7)]
    werte = {s.id: (1.3, .7) for s in spiele}
    assert Chancen(spiele[:-1], zeit, werte).matrix(spiele[0]) is None
    fit = Chancen(spiele, zeit, werte)
    assert fit.profile["bl1", 1]["n"] == 6
    assert fit.profile["bl1", 2]["xga"] == pytest.approx(1.3)
    assert fit.matrix(spiele[0]).sum() == pytest.approx(1)


def test_marktzeit_verlangt_identische_spiele():
    from datetime import timedelta
    zeit = datetime(2026, 1, 4, tzinfo=timezone.utc)
    s = SimpleNamespace(heim_id=1, gast_id=2, anstoss=zeit, tore_heim=1, tore_gast=0)
    p = [.5, .3, .2]
    fix = {}
    for h in (72, 24, 6, 1):
        stand = (zeit-timedelta(hours=h)).isoformat()
        fix[str(h)] = dict(zeit=stand, markt_info=dict(stand=stand, p=p, zeitart="abruf"),
                           varianten=dict(tipprunde=dict(p=p, tipp=[1, 0])))
    e = dict(heim=1, gast=2, anstoss=zeit.isoformat(), stichtage=fix)
    assert archiv.marktvergleich([(e, s)])["n"] == 1
    fix["6"]["markt_info"]["stand"] = fix["1"]["zeit"]
    v = archiv.marktvergleich([(e, s)])
    assert v["abdeckung"]["72"] == 1 and v["vergleich"]["72"]["n"] == 0
