import numpy as np

from dartraknare.throw_test import Log, Session
from real import noisy, turn


def play(session, img, n, rng):
    for _ in range(n):
        session.process(noisy(img, rng))


def test_session_logs_and_corrects(tmp_path):
    rng = np.random.default_rng(3)
    (EMPTY, one, two, _), _ = turn("155815")  # S1, S17, S11
    s = Session("test", Log(tmp_path))
    play(s, EMPTY, 12, rng)
    assert s.state()["calibrated"]
    play(s, one, 15, rng)
    play(s, two, 15, rng)
    st = s.state()
    assert [d["field"] for d in st["darts"]] == ["S1", "S17"] and st["sum"] == 18
    # Rättning, falskt kast och missad pil
    assert s.command("/correct", {"id": st["darts"][1]["id"], "field": "S10"}) == {}
    assert s.command("/correct", {"id": st["darts"][1]["id"], "field": "S21"}) is None
    assert s.state()["sum"] == 11 and s.state()["stats"]["right"] == 1
    new = s.command("/missed", {})["id"]
    s.command("/correct", {"id": new, "field": "D20"})
    assert s.state()["sum"] == 51
    stats = s.state()["stats"]
    assert (stats["total"], stats["right"], stats["missed"]) == (3, 1, 1)
    play(s, EMPTY, 15, rng)
    assert s.state()["done"]
    play(s, one, 15, rng)
    assert [d["field"] for d in s.state()["darts"]] == ["S1"]
    # Allt finns kvar efter omstart
    assert Log(tmp_path).stats() == s.state()["stats"]


def test_old_versions_are_kept_but_not_counted(tmp_path):
    (tmp_path / "1.json").write_text('{"id": "1", "turn": "1", "guess": "S1", "truth": null, "status": "ok"}')
    log = Log(tmp_path)
    assert len(log.throws) == 1 and log.stats()["total"] == 0
