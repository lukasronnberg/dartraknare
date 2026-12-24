import json

import pytest

from dartraknare.calibration import points_for
from dartraknare.game import Match, Rules, checkout, is_double


def play(m, *turns):
    for t in turns:
        for i, f in enumerate(t.split()):
            m.add(f"{len(m.turns)}-{i}", f)
        m.end_turn()
    return m.state()


def test_scores_and_turn_order():
    s = play(Match(["A", "B"]), "T20 T20 T20", "S20 S5 S1")
    assert [p.left for p in s.players] == [321, 475]
    assert s.current == 0 and s.players[0].s180 == 1


def test_bust_restores_score_and_ignores_rest():
    m = Match(["A", "B"], Rules(start=101))
    play(m, "T20", "MISS")  # 41 kvar
    for i, f in enumerate(["S20", "S20", "S5"]):  # 1 kvar är bust
        m.add(f"x{i}", f)
    s = m.state()
    assert s.result == "bust" and s.score == 0 and s.players[0].left == 41 and len(s.turn) == 2


@pytest.mark.parametrize("last,result", [("D20", "match"), ("S20", None), ("T20", "bust"), ("BULL", "bust")])
def test_double_out(last, result):
    m = Match(["A"], Rules(start=40, legs=1))
    m.add("a", last)
    assert m.state().result == result


def test_zero_on_single_is_bust_unless_straight_out():
    for double_out, result in ((True, "bust"), (False, "match")):
        m = Match(["A"], Rules(start=20, legs=1, double_out=double_out))
        m.add("a", "S20")
        assert m.state().result == result


def test_double_in():
    s = play(Match(["A"], Rules(start=301, double_in=True)), "T20 D10 S5")
    assert s.players[0].left == 301 - 25


def test_legs_sets_and_starters():
    m = Match(["A", "B", "C"], Rules(start=40, legs=2, sets=2))
    s = play(m, "D20")
    assert (s.players[0].legs, s.leg, s.current) == (1, 2, 1)
    s = play(m, "MISS", "MISS", "D20")  # B, C, A
    assert (s.players[0].sets, s.players[0].legs, s.set, s.leg, s.current) == (1, 0, 2, 1, 1)
    play(m, "MISS", "MISS", "D20", "D20" if False else "MISS", "D20")
    s = m.state()
    assert s.result == "match" and s.winner == 0 and m.finished
    assert not m.add("z", "S1")


def test_correcting_previous_turn_changes_everything():
    m = Match(["A", "B"], Rules(start=40, legs=1))
    m.add("a", "D20")
    assert m.state().result == "match"
    m.end_turn()
    assert m.correct("a", "S20")
    m.finished = False
    assert m.state().result is None and m.state().players[0].left == 20
    m.end_turn()
    assert m.state().current == 1
    assert m.reopen() and m.state().current == 0
    assert m.remove("a") and m.state().players[0].left == 40


def test_average_counts_unseen_misses():
    s = play(Match(["A", "B"]), "T20", "MISS")
    assert s.players[0].darts == 3 and s.players[0].points == 60


def test_saved_match_is_identical():
    m = Match(["A", "B"], Rules(301, 1, 1, True, False))
    play(m, "D20 T20", "S1")
    assert Match.from_json(json.loads(json.dumps(m.to_json()))).state() == m.state()


def test_checkouts():
    assert checkout(170) == ["T20", "T20", "BULL"]
    assert checkout(40) == ["D20"] and checkout(32) == ["D16"]
    assert checkout(141) == ["T20", "T19", "D12"]
    assert [n for n in range(2, 171) if not checkout(n)] == [159, 162, 163, 165, 166, 168, 169]
    assert checkout(1) is None and checkout(111, 2) is None and checkout(180, 3, False)
    for n in range(2, 171):
        c = checkout(n)
        assert not c or (sum(map(points_for, c)) == n and is_double(c[-1]))
    print({n: checkout(n) for n in (121, 100, 81, 60, 50, 45, 25, 7, 3)})
