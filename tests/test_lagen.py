import json

import pytest

from dartraknare import lagen
from dartraknare.game import Match
from dartraknare.lagen import make


def add(m, darts):
    for i, f in enumerate(darts.split()):
        assert m.add(f"{len(m.turns)}-{i}", f)


def play(m, *turns):
    for t in turns:
        add(m, t)
        m.end_turn()
    return m.state()


def marks(m, i):
    return {int(k): v for k, v in m.board(m.state())["players"][i]["marks"].items() if v}


def pts(m):
    return [p.points for p in m.state().players]


def killer(names="ABC", lives=3):
    m = make("killer", list(names), {"lives": lives}, seed=1)
    m.rules.numbers = [1, 2, 3, 4, 5, 6, 7, 8][: len(names)]
    return m


# --- cricket


def test_marks_and_effects():
    m = make("cricket", ["A", "B"])
    add(m, "S20 D19 BULL")
    s = m.state()
    assert marks(m, 0) == {20: 1, 19: 2, 25: 2}
    assert [d["effect"] for d in s.turn] == ["1 märke", "2 märken", "2 märken"]
    assert s.full and s.result is None and not m.add("x", "S1")


def test_close_and_score_with_same_dart():
    m = make("cricket", ["A", "B"])
    add(m, "D20 T20")  # ett märke saknas: trippeln stänger och ger 2 * 20
    s = m.state()
    assert marks(m, 0) == {20: 3} and pts(m) == [40, 0]
    assert s.turn[-1]["effect"] == "Stängt! +40" and s.turn[-1]["points"] == 40 and s.score == 40


def test_no_points_when_everyone_closed():
    m = make("cricket", ["A", "B"])
    play(m, "T20", "D20 T20")  # B stänger när A redan stängt: inga poäng
    add(m, "T20")
    assert pts(m) == [0, 0] and m.state().turn[0]["effect"] == ""
    assert m.board(m.state())["closed"] == [20]


def test_bull_scoring():
    m = make("cricket", ["A", "B"])
    add(m, "BULL BULL 25")
    assert pts(m) == [50, 0]  # 2 + 2 märken: ett extra, sedan 25


def test_cutthroat_gives_points_to_open_opponents():
    m = make("cricket", ["A", "B", "C"], {"cutthroat": True})
    play(m, "MISS", "T19", "MISS")
    add(m, "T19 T19")
    assert pts(m) == [0, 0, 57]


ALL = ["T20 T19 T18", "T17 T16 T15", "BULL 25"]


@pytest.mark.parametrize("cutthroat", [False, True])
def test_solo_closes_everything(cutthroat):
    m = make("cricket", ["A"], {"cutthroat": cutthroat})
    s = play(m, *ALL)
    assert s.result == "match" and s.winner == 0 and m.finished and pts(m) == [0]
    assert len(s.turn) == 2 and s.players[0].darts == 8 and s.players[0].legs == 1


def test_must_lead_on_points_to_win():
    m = make("cricket", ["A", "B"])
    play(m, "MISS", "T20 T20")  # B: 60
    for t in ALL:
        play(m, t, "MISS")
    s = m.state()
    assert s.result is None and not m.finished
    assert lagen.aim(m, s) == "T19"  # ligger före, men 20 är död
    add(m, "T19")  # 57 räcker inte
    assert m.state().result is None
    add(m, "S19")  # 76 >= 60: vinst direkt
    assert m.state().winner == 0 and m.state().full


def test_cutthroat_win_for_non_thrower():
    m = make("cricket", ["A", "B", "C"], {"cutthroat": True})
    play(m, "MISS", "MISS", "T19")
    play(m, "T19 S19")  # bara B är öppen: B får 19
    play(m, "T20 T19 T18", "MISS")
    play(m, "MISS", "T17 T16 T15", "MISS")
    play(m, "MISS", "BULL 25", "MISS")  # B har allt men flest poäng
    play(m, "T20 T20", "MISS")  # C får 60
    assert m.state().result is None
    add(m, "T18 T18")  # A får 54: nu har B lägst, fast C kastar
    s = m.state()
    assert s.winner == 1 and s.current == 2 and pts(m) == [54, 19, 60]


def test_correction_wins_and_unwins():
    m = make("cricket", ["A"])
    play(m, *ALL[:2])
    add(m, "BULL S1")
    assert m.state().result is None
    assert m.correct(f"3-1", "25") and m.state().result == "match"
    m.end_turn()
    assert m.finished
    assert m.correct(f"3-1", "MISS") and m.state().result is None
    assert m.reopen() and not m.finished and m.remove("3-0") and marks(m, 0).get(25) is None


def test_correcting_previous_turn_to_win_ignores_later_darts():
    m = make("cricket", ["A", "B"])
    for t in ALL[:2]:
        play(m, t, "MISS")
    play(m, "BULL")
    add(m, "T20")
    assert m.correct("5-0", "BULL") and m.state().result is None
    m.turns[-2].append({"id": "y", "field": "25", "mm": None, "lean": None})
    s = m.state()
    assert s.winner == 0 and s.current == 0 and marks(m, 1) == {}


def test_undo_across_turns():
    m = make("cricket", ["A", "B"])
    play(m, "T20")
    assert m.reopen() and m.state().current == 0 and m.remove("1-0") and marks(m, 0) == {}


def test_eight_players_and_unseen_misses():
    m = make("cricket", list("ABCDEFGH"))
    s = play(m, "T20 T20")
    assert s.current == 1 and s.players[0].darts == 3 and pts(m)[0] == 60 and s.players[0].last == 60
    for _ in range(7):
        play(m, "MISS")
    assert m.state().current == 0


def test_eight_players_cutthroat():
    m = make("cricket", list("ABCDEFGH"), {"cutthroat": True})
    add(m, "T20 T20")
    assert pts(m) == [0] + [60] * 7


# --- clock


def test_clock_steps_and_finish():
    m = make("clock", ["A"])
    add(m, "T1 D2 S4")
    assert m.board(m.state())["players"] == [{"pos": 2, "hits": 2, "darts": 3}]
    assert lagen.aim(m, m.state()) is None  # rundan är full
    m.end_turn()
    assert lagen.aim(m, m.state()) == "S3"
    for n in range(3, 21):
        play(m, f"S{n}")
    s = play(m, "BULL")  # för 25 räknas även bull
    assert s.result is None and lagen.aim(m, s) == "BULL"
    s = play(m, "25")  # bull kräver bull
    assert s.result is None
    add(m, "BULL")
    assert m.state().result == "match" and m.board(m.state())["players"][0]["pos"] == 22


def test_clock_jump_never_passes_bull():
    m = make("clock", ["A", "B"], {"jump": True})
    play(m, "T1 D4 T6")
    assert m.board(m.state())["players"][0]["pos"] == 8
    play(m, "MISS", "T9 T12 T15", "MISS", "T18")
    assert m.board(m.state())["players"][0]["pos"] == 20
    play(m, "MISS")
    add(m, "25")
    assert m.board(m.state())["players"][0]["pos"] == 21 and m.state().result is None


# --- killer


def test_killer_flow_self_hit_and_skip():
    m = killer(lives=1)
    add(m, "D2 D1 D2")  # inget, killer, B ute
    assert [d["effect"] for d in m.state().turn] == ["", "Killer!", "B ute!"]
    m.end_turn()
    s = m.state()
    assert s.current == 2  # B hoppas över
    assert [p["out"] for p in m.board(s)["players"]] == [False, True, False]
    s = play(m, "MISS")
    assert s.current == 0
    assert m.reopen() and m.state().current == 2  # ångra förbi den utslagna


def test_killer_two_eliminations_one_turn():
    m = killer("ABCD", lives=1)
    add(m, "D1 D2 D3")
    s = m.state()
    assert [d["effect"] for d in s.turn] == ["Killer!", "B ute!", "C ute!"]
    m.end_turn()
    assert m.state().current == 3


def test_killer_self_hit():
    m = killer(lives=2)
    add(m, "D1 D1")
    s = m.state()
    assert s.turn[-1]["effect"] == "−1 liv för A" and not s.full
    assert lagen.on_hit(m, s, s) == "ouch"
    add(m, "D2")
    assert m.board(m.state())["players"][1]["lives"] == 1


def test_killer_self_elimination_ends_turn():
    m = killer(lives=1)
    add(m, "D1 D1")
    s = m.state()
    assert s.full and s.result is None and s.turn[-1]["effect"] == "A ute!" and not m.add("x", "D2")
    m.end_turn()
    assert m.state().current == 1 and m.state().players[0].darts == 2
    play(m, "MISS", "MISS")
    assert m.state().current == 1  # A är borta


def test_killer_self_elimination_gives_other_the_win():
    m = killer("AB", lives=1)
    add(m, "D1 D1")
    s = m.state()
    assert s.result == "match" and s.winner == 1
    assert m.remove("1-1") and m.state().result is None


def test_killer_correction_revives():
    m = killer(lives=1)
    play(m, "D1 D2")
    assert m.state().current == 2
    assert m.correct("1-1", "S2") and m.state().current == 1
    assert not m.board(m.state())["players"][1]["out"]


def test_killer_eight_and_aim():
    m = killer("ABCDEFGH", lives=2)
    assert lagen.aim(m, m.state()) == "D1"
    play(m, "D1", "D2")
    for _ in range(6):
        play(m, "MISS")
    assert lagen.aim(m, m.state()) == "D2"  # killern först


def test_killer_random_numbers():
    a, b = make("killer", list("ABCDEFGH"), seed=5), make("killer", list("ABCDEFGH"), seed=5)
    assert a.rules.numbers == b.rules.numbers and len(set(a.rules.numbers)) == 8


# --- gemensamt


@pytest.mark.parametrize("args", [
    (None, ["A"]), (["cricket"], ["A"]), ("x", ["A"]), ("cricket", "A"), ("cricket", [1]), ("cricket", []),
    ("cricket", ["  "]), ("cricket", list("ABCDEFGHI")), ("killer", ["A"]), ("cricket", ["A"], []),
    ("killer", ["A", "B"], {"lives": 0}), ("killer", ["A", "B"], {"lives": "3"}), ("killer", ["A", "B"], {"lives": True}),
    ("clock", ["A"], {"jump": "no"}),
])
def test_make_rejects(args):
    assert make(*args) is None


@pytest.mark.parametrize("mode", ["cricket", "clock", "killer"])
def test_round_trip(mode):
    m = make(mode, ["A", "B"], {"beginner": True})
    play(m, "T20 D1", "S1")
    add(m, "D5")
    n = lagen.load(json.loads(json.dumps(m.to_json())))
    assert type(n) is type(m) and n.mode == mode and n.rules == m.rules and n.state() == m.state()
    json.dumps(m.board(m.state()))


def test_load_501_and_unknown():
    m = Match(["A"])
    assert lagen.load(m.to_json()).state() == m.state()
    assert lagen.load({"mode": "x"}) is None


def sound(m, f, mm=None):
    before = m.state()
    assert m.add(f"s{sum(map(len, m.turns))}", f, mm)
    return lagen.on_hit(m, before, m.state())


def test_sounds_and_tension():
    m = make("cricket", ["A", "B"])
    assert sound(m, "MISS") == "oh"
    assert sound(m, "S1") == "hum"
    assert sound(m, "T20") == "cheer"
    assert lagen.on_total(m, m.state()) == "clap"
    assert 0 <= lagen.tension(m, m.state()) <= 1
    k = killer("AB", lives=1)
    assert sound(k, "D1") == "cheer"
    assert lagen.tension(k, k.state()) >= 0.6
    assert sound(k, "MISS", [0, -171]) == "oh"
    assert sound(k, "D2") == "win_match" and lagen.tension(k, k.state()) == 0
    assert lagen.on_total(k, k.state()) == ""


def test_killer_whole_fields():
    m = make("killer", ["A", "B"], {"lives": 2, "whole": True}, seed=1)
    m.rules.numbers = [1, 2]
    assert lagen.aim(m, m.state()) == "S1"
    add(m, "S1 T2 S2")
    s = m.state()
    assert [d["effect"] for d in s.turn] == ["Killer!", "−1 liv för B", "B ute!"] and s.winner == 0
    m = make("killer", ["A", "B"], {"lives": 2, "whole": True}, seed=1)
    m.rules.numbers = [1, 2]
    add(m, "25 BULL MISS")
    assert not any(d["effect"] for d in m.state().turn)
