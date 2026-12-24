import json
import os
import time

import numpy as np
import pytest

from dartraknare import larande, tip_net
from dartraknare.play import Game
from dartraknare.replay import load
from dartraknare.throw_test import Log
from real import turn


@pytest.fixture(autouse=True)
def medfoljande():
    yield
    tip_net.use(None)


def show(g, img, n, rng):
    for _ in range(n):
        g.process(np.clip(img.astype(np.int16) + rng.integers(-2, 3, img.shape), 0, 255).astype(np.uint8))


@pytest.fixture
def played(tmp_path, monkeypatch):
    """Ett spel där tre riktiga pilar har lästs av."""
    learning = larande.Learning(tmp_path / "natverk")
    g = Game(log=Log(tmp_path / "throws", "spel"), saved=tmp_path / "match.json", learning=learning)
    monkeypatch.setattr("dartraknare.replay.THROWS", tmp_path / "throws")
    g.command("/start", {"names": ["A"], "rules": {"start": 501, "legs": 1, "sets": 1, "double_in": False, "double_out": True}})
    rng = np.random.default_rng(1)
    frames, _ = turn("154516")
    show(g, frames[0], 3, rng)
    for f in frames[1:]:
        show(g, f, 12, rng)
    return g, learning


def test_facit_ur_spelade_kast(played, monkeypatch):
    g, _ = played
    assert larande.label(g.log.throws[0]) is None  # orättad men 0,4 mm från en tråd: för osäker som facit
    monkeypatch.setattr(larande, "MARGIN", 0.0)
    t = g.log.throws[2]
    tip, axis, weight = larande.label(t)
    assert weight == larande.CONFIDENT and np.hypot(*np.subtract(tip, t["px"])) < 1 and np.isclose(np.hypot(*axis), 1, atol=1e-3)
    # En rättning till fältet bredvid flyttar spetsen dit, längs pilen
    cal = load(t)[2]
    from dartraknare.darts import locate_axes
    before, after, _, offset = load(t)
    start, d, _ = locate_axes(before, after, cal, offset)[1][0]
    near = {cal.score(mm) for mm in cal.board_points(start + d * np.arange(-30, 60)[:, None] + offset)} - {t["guess"], "MISS"}
    found = [larande.label(t | {"truth": f}) for f in near]
    for f, m in zip(near, found):
        assert m is None or m[2] == larande.CORRECTED and cal.score(cal.board_points([m[0]])[0]) == f
    # Ett fält långt från pilen är en feltryckning och används inte
    far = next(f for f in ("D3", "D11", "D20", "D6") if f not in near and f[1:] != t["guess"][1:])
    assert larande.label(t | {"truth": far}) is None
    assert larande.verdict(t) and not larande.verdict(t | {"truth": far})


def test_bara_bevisat_battre_nat_vinner():
    old = {str(i): i >= 20 for i in range(300)}
    assert larande.better(old, old | {str(i): True for i in range(8)})["passed"]
    assert not larande.better(old, old)["passed"]
    def test(won, lost):
        return larande.better(old, old | {str(i): True for i in range(won)} | {str(i): False for i in range(100, 100 + lost)})
    assert not test(4, 0)["passed"] and test(5, 0)["passed"]  # 1/16 mot 1/32
    assert test(5, 0)["p"] == 0.0312 and test(0, 0)["p"] == 1
    assert not test(7, 2)["passed"] and test(8, 1)["passed"] and test(11, 2)["passed"] and not test(2, 8)["passed"]
    assert len({larande.fold_of(f"runda{i}") for i in range(50)}) == larande.FOLDS and larande.fold_of("a") == larande.fold_of("a")


def test_versioner_byts_och_backas(tmp_path):
    s = larande.Learning(tmp_path)
    assert s.load() is None and not s.back()
    (tmp_path / "v1").mkdir()
    np.savez(tmp_path / "v1" / "nat.npz", **{f"0_{k}": v for k, v in tip_net.saved()[0].items()})
    s.write(active="v1", history=[None])
    assert s.load() == "v1" and len(tip_net.saved()) == 1
    assert s.back() and s.load() is None and len(tip_net.saved()) == 3
    s.write(active="borta")
    assert s.load() is None
    (tmp_path / "v2").mkdir()
    (tmp_path / "v2" / "nat.npz").write_bytes(b"trasig")
    s.write(active="v2")
    assert s.load() is None and len(tip_net.saved()) == 3  # spelet fortsätter med det medföljande
    (tmp_path / "status.json").write_text("{trasig")
    assert s.status() == {} and s.load() is None


def test_nar_det_ar_dags(tmp_path):
    s = larande.Learning(tmp_path)
    s.write(at=100)
    assert not s.due(100 + larande.EVERY - 1) and s.due(100 + larande.EVERY)
    s.write(auto=False)
    assert not s.due(1000)
    s.write(auto=True, failed=time.time())
    assert not s.due(1000)
    s.write(failed=None)
    (tmp_path / "process").write_text(str(os.getpid()))
    assert s.running() and not s.due(1000)
    os.utime(tmp_path / "process", (0, 0))  # en gammal fil efter en krasch räknas inte
    assert not s.running()


def test_spelet_gar_fore_och_tar_nytt_nat_i_bruk(played, monkeypatch):
    g, learning = played
    started = []
    monkeypatch.setattr(learning, "start", lambda: started.append(1) or True)
    monkeypatch.setattr(larande, "EVERY", 3)
    learning.folder.mkdir(exist_ok=True)
    now = time.monotonic()
    g.learn(now)
    assert learning.playing() and not started  # någon kastade nyss
    g.learn(now + 600)
    assert started  # matchen ligger kvar men ingen spelar
    learning.write(at=3)
    (learning.folder / "v1").mkdir()
    np.savez(learning.folder / "v1" / "nat.npz", **{f"0_{k}": v for k, v in tip_net.read(tip_net.WEIGHTS)[0].items()})
    learning.write(active="v1", history=[None])
    g.learn(now + 600)
    assert g.log.net == "v1" and len(tip_net.saved()) == 1
    info = json.loads(json.dumps(g.learning_info()))
    assert info["active"] == "v1" and info["pending"] == 0 and info["total"] == 3
    assert g.command("/learn-back", {}) == {} and g.log.net is None
    assert g.command("/learn-auto", {"on": False}) == {} and g.learning_info()["auto"] is False
    assert Game(log=Log(learning.folder / "t"), saved=learning.folder / "m.json").command("/learn-now", {}) is None
