"""Zombieläget: natten går på klockan, men allt ska gå att räkna om från början."""

import json
import random
import time

import pytest

from dartraknare import dator, lagen, niva, publik, zombie
from dartraknare.calibration import STANDARD
from dartraknare.play import Game
from dartraknare.throw_test import Log


def night(*plan, names="AB", **options):
    """En natt med bestämda zombier: (tid, sort, fält)."""
    m = lagen.make("zombie", list(names), {"minutes": 3, **options}, seed=1)
    m.plan = [(t, kind, [n]) for t, kind, n in plan]
    return m


def at(m, t, *fields):
    m.clock = t
    for f in fields:
        assert m.add(f"d{random.random()}", f)
    return m.state()


def effects(s):
    return [d["effect"] for d in s.turn]


def test_kill_hurt_and_shove():
    m = night((1, "vanlig", 20), (1, "stor", 6), (1, "vanlig", 3))
    s = at(m, 31, "S20", "S6", "S17")
    assert effects(s) == ["Nere!", "2 träffar kvar", "Knuff!"]  # 17 ligger bredvid 3
    b = m.board(s)
    assert list(b["fields"]) == ["3", "6"] and b["kills"] == 1 and b["players"][0]["kills"] == 1
    assert b["fields"]["3"]["p"] == pytest.approx(0.3) and b["fields"]["3"]["at"] == 31


def test_reaching_the_pub_infects_and_spreads():
    m = night((1, "snabb", 20))
    assert m.board(at(m, 30))["sick"] == 0
    s = at(m, 38)
    b = m.board(s)
    assert b["sick"] == 1 and s.shared["bites"] == [[37.0, 20]]
    s = at(m, 80)  # smittan har skickat en zombie till en granne
    assert set(m.board(s)["fields"]) in ({"20", "1"}, {"20", "5"})
    s = at(m, 81, "S20", "S20")
    assert effects(s) == ["1 träff kvar", "Fältet räddat!"] and m.board(s)["sick"] == 0


def test_bull_and_25():
    m = night((1, "vanlig", 20), (1, "vanlig", 6), (1, "stor", 3))
    s = at(m, 31, "25")
    assert effects(s) == ["Alla backar!"] and m.board(s)["fields"]["20"]["p"] == pytest.approx(0.2)
    s = at(m, 32, "BULL")
    assert effects(s)[-1] == "Granat! 2 nere" and m.board(s)["fields"]["3"]["hp"] == 1


def test_dawn_wins_and_ten_infected_loses():
    m = night()
    s = at(m, 500)
    assert s.result == "match" and s.winner == 0 and s.full and not m.add("x", "S1")
    m = night(*[(1, "snabb", n) for n in range(1, 11)])
    s = at(m, 60)
    assert s.result == "match" and s.winner is None and m.board(s)["over"] == "lost" and s.shared["t"] == 37


def test_correct_and_undo_replay_the_night():
    m = night((1, "vanlig", 20))
    m.clock = 20
    m.add("a", "S5")
    m.clock = 70
    assert m.board(m.state())["sick"] == 0  # knuffen köpte tid
    m.correct("a", "S20")
    assert m.board(m.state())["fields"] == {} and m.state().extra[0]["kills"] == 1
    m.remove("a")
    assert m.board(m.state())["sick"] == 1


def test_round_trip_and_random_nights():
    for seed in range(3):
        m, rng = lagen.make("zombie", ["A"], {"minutes": 5, "pace": 3}, seed=seed), random.Random(seed)
        while not (s := m.state()).result:
            if s.full:
                m.end_turn()
            m.clock += rng.uniform(2, 14)
            s = m.state()
            if s.result:
                break
            m.add(str(m.clock), dator.throw(m, s, "klubb", STANDARD, rng)["field"])
            t = m.state()
            assert 0 <= lagen.tension(m, t) <= 1 and 0 <= lagen.stake(m, t) <= 1
            assert t.result or publik.on_hit(m, s, t)
        again = lagen.load(json.loads(json.dumps(m.to_json())))
        assert again.state() == m.state() and again.plan == m.plan


def test_a_long_night_is_quick_to_count():
    m, rng = lagen.make("zombie", ["A"], {"minutes": 8, "pace": 1}, seed=1), random.Random(1)
    for k in range(180):
        m.clock = 2.5 * k
        if m.state().full:
            m.end_turn()
        m.add(str(k), dator.throw(m, m.state(), "klubb", STANDARD, rng)["field"])
    start = time.perf_counter()
    for _ in range(20):
        m.state()
    assert (time.perf_counter() - start) / 20 < 0.02


@pytest.mark.parametrize("options", [{"minutes": 4}, {"pace": 0}, {"pace": True}, {"minutes": "5"}])
def test_make_rejects(options):
    assert lagen.make("zombie", ["A"], options) is None


def test_whole_team_gets_the_win(monkeypatch):
    monkeypatch.setattr(zombie, "schedule", lambda *a: [])
    m = night(names="ABC")
    for k in range(9):
        m.clock = k
        m.add(str(k), "S1")
        if k % 3 == 2:
            m.end_turn()
    m.clock = 180
    assert m.state().result == "match"
    m.end_turn()
    for n in "ABC":
        assert "Vinst" in [p["text"] for p in niva.match_xp(m.to_json(), n)["parts"]]


# --- i spelet


@pytest.fixture
def game(tmp_path):
    (tmp_path / "throws").mkdir()
    g = Game(log=Log(tmp_path / "throws", "spel"), saved=tmp_path / "match.json")
    assert g.command("/start", {"names": ["A", "B"], "mode": "zombie", "rules": {"minutes": 3, "pace": 2}}) == {}
    return g


def run(g, seconds, watch=True, busy=False):
    now = getattr(g, "test_now", 1000.0)
    for _ in range(int(seconds * 4)):
        now += 0.25
        if watch:
            g.polled = now
        if busy:
            g.busy = now
        g.tick(now)
    g.test_now = now


def test_clock_runs_only_while_someone_plays(game):
    run(game, 10)
    t = game.match.clock
    assert t == pytest.approx(9.75, abs=0.3)
    run(game, 5, busy=True)
    assert game.match.clock == t
    run(game, 1)
    game.command("/pause", {})
    t = game.match.clock
    run(game, 10)
    assert game.match.clock == t and game.state()["match"]["clock"]["paused"]
    game.command("/pause", {})
    game.polled = game.test_now  # state() använder den riktiga klockan
    run(game, 20, watch=False)
    assert game.match.clock < t + 2.5


def test_lost_night_is_announced_once(game):
    game.match.plan = [(1, "snabb", [n]) for n in range(1, 11)]
    run(game, 60)
    ends = [e for e in game.events if e["kind"] == "total"]
    assert game.match.finished and len(ends) == 1 and ends[0]["lost"] and ends[0]["crowd"] == "groan_big"
    assert len([e for e in game.events if e["kind"] == "infected"]) == 10
    m = game.state()["match"]
    assert m["finished"] and m["winner"] is None and game.highlight_list() == []
    assert game.command("/rematch", {}) == {} and not game.match.finished and game.match.clock == 0


def test_saved_night_waits(game, tmp_path):
    run(game, 30)
    game.command("/dart", {"field": "S20"})
    again = Game(log=game.log, saved=tmp_path / "match.json")
    assert again.paused and again.match.clock == pytest.approx(game.match.clock, abs=0.1)


def test_the_computer_helps(tmp_path):
    (tmp_path / "throws").mkdir()
    g = Game(log=Log(tmp_path / "throws", "spel"), saved=tmp_path / "match.json")
    g.command("/start", {"names": ["Datorn 1", "Datorn 2"], "bots": ["proffs", "proffs"], "mode": "zombie", "rules": {"minutes": 3, "pace": 1}})
    run(g, 200)
    assert g.match.finished and g.match.state().winner == 0
