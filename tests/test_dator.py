import math
import random
import time
from types import SimpleNamespace as NS

from dartraknare import dator
from dartraknare.calibration import STANDARD, score_at
from dartraknare.game import Match, Rules, is_double


def play(level, legs, seed, rules=None):
    """Spela ensam ett antal leg och ge treparssnittet."""
    rng, points, darts = random.Random(seed), 0, 0
    for _ in range(legs):
        m = Match(["a"], rules or Rules(legs=1))
        while not m.finished:
            for i in range(3):
                s = m.state()
                if s.full:
                    break
                d = dator.throw(m, s, level, STANDARD, rng)
                m.add(len(m.turns) * 3 + i, d["field"], d["mm"], d["lean"])
            m.end_turn()
            assert len(m.turns) < 300
        p = m.state().players[0]
        points, darts = points + p.points, darts + p.darts
    return 3 * points / darts


def test_snitt_per_niva():
    for level, info in dator.LEVELS.items():
        got = play(level, 200, 2)  # långa leg i de svaga nivåerna ger mycket slump
        assert abs(got - info["average"]) <= max(1.5, 0.1 * info["average"]), (level, got)


def test_andra_regler():
    for rules in (Rules(301, legs=1, double_in=True), Rules(701, legs=1), Rules(301, legs=1, double_out=False)):
        for level in ("nyborjare", "proffs"):
            assert play(level, 3, 2, rules) > 10


class Fake:
    def __init__(self, mode, rules, board):
        self.mode, self.rules, self.turns, self._board = mode, rules, [[]], board

    def board(self, state):
        return self._board


def random_game(rng):
    names = rng.randint(1, 4)
    me = rng.randrange(names)
    mode = rng.choice(["x01", "cricket", "clock", "killer"])
    players = [NS(left=rng.randint(2, 701), opened=rng.random() < 0.8) for _ in range(names)]
    out = rng.random() < 0.7
    if mode == "x01":
        return Fake(None, Rules(double_out=out), None), players, me
    numbers = [20, 19, 18, 17, 16, 15, 25]
    if mode == "cricket":
        board = {"numbers": numbers, "closed": [], "players": [
            {"marks": {str(n): rng.randint(0, 3) for n in numbers}, "points": rng.randint(0, 200)} for _ in range(names)]}
    elif mode == "clock":
        targets = [str(n) for n in range(1, 21)] + ["25", "BULL"]
        board = {"targets": targets, "players": [{"pos": rng.randrange(len(targets))} for _ in range(names)]}
    else:
        board = {"players": [{"number": rng.randint(1, 20), "lives": rng.randint(0, 3), "killer": rng.random() < 0.5,
                              "out": rng.random() < 0.2} for _ in range(names)]}
    return Fake(mode, NS(mode=mode, jump=rng.random() < 0.5, cutthroat=rng.random() < 0.5), board), players, me


def test_slumpade_lagen():
    rng, slowest = random.Random(3), 0
    for _ in range(3000):
        match, players, me = random_game(rng)
        level = rng.choice(list(dator.LEVELS))
        turn = []
        state = NS(players=players, current=me, turn=turn)
        for _ in range(3):
            t = time.perf_counter()
            d = dator.throw(match, state, level, STANDARD, rng)
            slowest = max(slowest, time.perf_counter() - t)
            assert d["field"] == score_at(*d["mm"], STANDARD)
            assert math.hypot(*d["mm"]) < 260
            assert all(math.dist(d["mm"], o["mm"]) >= 5 for o in turn)
            if match.mode is None:
                left, out = players[me].left, match.rules.double_out
                rest = left - dator.points_for(d["aim"])
                assert rest >= (2 if out else 0) or (rest == 0 and (is_double(d["aim"]) or not out)), (left, d["aim"])
            turn.append(d)
    assert slowest < 0.05  # marginal för en lastad maskin


def test_pilar_pa_samma_plats_flyttas():
    rng = random.Random(4)
    for _ in range(200):
        others = [(0.0, 0.0), (5.4, 0.0)]
        x, y = dator._apart(0.0, 0.0, others, rng)
        assert all(math.dist((x, y), o) >= 5 for o in others)


def test_samma_fro_ger_samma_kast():
    def one():
        m = Match(["a"])
        return dator.throw(m, m.state(), "klubb", STANDARD, random.Random(5))

    assert one() == one()


def test_spridningen_minskar_med_nivan():
    values = [dator.sigma_for(a) for a in (20, 30, 50, 70, 90, 100, 120)]
    assert values == sorted(values, reverse=True)
