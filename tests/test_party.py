import json
import random

import pytest

from dartraknare import dator, lagen, party
from dartraknare.calibration import STANDARD
from dartraknare.lagen import make

ALL = ("erovra", "derby", "tornet", "ormar", "limbo", "trerad")


def add(m, darts):
    for i, f in enumerate(darts.split()):
        assert m.add(f"{len(m.turns)}-{i}", f), f


def play(m, *turns):
    for t in turns:
        add(m, t)
        m.end_turn()
    return m.state()


def game(mode, names="AB", **options):
    m = make(mode, list(names), options, seed=1)
    if mode == "derby":
        m.rules.fields = {str(i + 1): i for i in range(len(names))} | {"10": "gasa", "11": "sno", "12": "bromsa"}
    if mode == "trerad":
        m.rules.numbers = [1, 2, 3, 4, 5, 6, 7, 8]  # rutorna: 1 2 3 / 4 bull 5 / 6 7 8
    if mode == "ormar":
        m.rules.jumps = {"4": 12, "10": 3, "15": 20, "17": 9}
    return m


def board(m):
    return m.board(m.state())


def effects(m):
    return [d["effect"] for d in m.state().turn]


def undo(m):
    """Ta bort sista pilen, som i spelet."""
    if not m.turns[-1]:
        assert m.reopen()
    m.turns[-1].pop()


# --- erövra


def test_erovra_claim_defend_steal_overflow():
    m = game("erovra")
    add(m, "S20 D20 D20")
    assert effects(m) == ["Erövrat!", "+2 sköld", ""] and board(m)["shield"]["20"] == 3 and board(m)["last"] == []
    m.end_turn()
    add(m, "D20 T19")
    assert effects(m) == ["−2 sköld för A", "Erövrat!"]
    add(m, "T20")  # sköld 1, trippel: överskottet 2
    b = board(m)
    assert b["owner"]["20"] == 1 and b["shield"]["20"] == 2 and effects(m)[-1] == "Stulet från A!"
    assert b["last"] == [{"field": "20", "kind": "steal"}]
    m.end_turn()
    add(m, "D20")  # exakt noll ger ändå sköld 1
    assert board(m)["owner"]["20"] == 0 and board(m)["shield"]["20"] == 1


def test_erovra_bull_and_25():
    m = game("erovra")
    play(m, "D5 S6 MISS")
    add(m, "BULL BULL")
    b = board(m)
    assert b["shield"]["5"] == 1 and b["shield"]["6"] == 1 and effects(m) == ["Bomb!", ""]  # aldrig under 1
    add(m, "25")
    assert effects(m)[-1] == ""  # B har inget eget fält
    m.end_turn()
    add(m, "25 25 25")
    assert (board(m)["shield"]["5"], board(m)["shield"]["6"]) == (3, 2)  # svagaste först


def test_erovra_eleven_fields_wins_at_once():
    m = game("erovra")
    for a in ("S1 S2 S3", "S4 S5 S6", "S7 S8 S9", "S10"):
        play(m, a, "MISS")
    s = m.state()
    assert s.result is None
    m = game("erovra")
    for a in ("S1 S2 S3", "S4 S5 S6", "S7 S8 S9"):
        play(m, a, "MISS")
    add(m, "S10 S11")
    s = m.state()
    assert s.result == "match" and s.winner == 0 and s.full and not m.add("x", "S1")


def test_erovra_last_round_decided_on_close():
    m = game("erovra", rounds=5)
    for _ in range(4):
        play(m, "MISS", "MISS")
    play(m, "MISS")
    add(m, "S7")  # två pilar kvar räknas som missar
    assert m.state().result is None
    m.end_turn()
    s = m.state()
    assert s.result == "match" and s.winner == 1 and not m.finished and not m.add("x", "S1")
    assert [d["field"] for d in s.turn] == ["S7"] and board(m)["round"] == 5 and not board(m)["extra"]
    undo(m)
    assert m.state().result is None


@pytest.mark.parametrize("a, b, winner", [
    ("D1 MISS MISS", "S2 MISS MISS", 0),  # lika många fält, mest sköld
    ("S20 S5 MISS", "S1 S18 S4", 1),  # flest fält går före
    ("S20 S3 MISS", "S1 S18 MISS", 1),  # längsta kedjan: 1-18 är grannar
])
def test_erovra_tiebreaks(a, b, winner):
    m = game("erovra", rounds=5)
    play(m, a, b)
    for _ in range(4):
        play(m, "MISS", "MISS")
    assert m.state().winner == winner


def test_erovra_extra_rounds_then_lowest_index():
    m = game("erovra", "ABC", rounds=5)
    for _ in range(5 * 3):
        play(m, "MISS")
    assert m.state().result is None and board(m)["extra"] and board(m)["round"] == 6
    for _ in range(5 * 3 - 1):
        play(m, "MISS")
    add(m, "MISS MISS MISS")  # tredje pilen avgör direkt
    assert m.state().winner == 0


# --- derby


def pos(m):
    return [p["pos"] for p in board(m)["players"]]


def test_derby_own_field_boost_and_gift():
    m = game("derby", length=20)
    add(m, "S1 25 D10")
    assert pos(m) == [4, 0] and effects(m) == ["1 steg fram!", "1 steg fram!", "2 steg fram!"]
    m.end_turn()
    add(m, "D1 S15 S2")  # A:s fält hjälper A
    assert pos(m) == [6, 1] and effects(m) == ["Oj! A får 2", "", "1 steg fram!"]


def test_derby_steal_brake_and_fence():
    m = game("derby", "ABC", length=20)
    play(m, "T1 T1 S1", "S2")  # A 7, B 1
    add(m, "S11 D12 S12")
    assert effects(m) == ["Snor 1 av A!", "A backar 1", "Ledaren är säker"]  # A stannar vid staketet på 5
    assert pos(m) == [5, 1, 1]


def test_derby_gift_can_hand_over_the_win():
    m = game("derby", length=10)
    play(m, "T1 T1 T1", "MISS", "MISS")
    add(m, "S1")
    assert m.state().winner == 0 and pos(m)[0] == 10


def test_derby_old_saves_keep_their_numbers():
    d = game("derby").to_json()
    d["rules"].pop("fields")
    d["rules"]["numbers"] = [7, 9]
    m = lagen.load(d)
    assert m.rules.fields == {"7": 0, "9": 1} and board(m)["players"][1]["numbers"] == [9]


@pytest.mark.parametrize("names", ["AB", "ABC", "ABCD", "ABCDE", "ABCDEFGH"])
def test_derby_fields_are_spread_out(names):
    for seed in range(30):
        f = make("derby", list(names), seed=seed).rules.fields
        ring = [f.get(str(n)) for n in party.SECTORS]
        assert all(ring[i] is None or ring[i] != ring[i - 1] for i in range(20))
        assert {k: ring.count(k) for k in party.SPECIAL} == party.SPECIAL
        assert {ring.count(i) for i in range(len(names))} == {party.OWN.get(len(names), 1)}


# --- tornet


def test_tornet_collapse_and_exact_zero():
    m = game("tornet")
    play(m, "T20 T20 MISS", "MISS")
    add(m, "S20 T20")  # 60 - 20 - 60 går under noll
    s = m.state()
    assert effects(m) == ["−20", "Ras!"] and s.full and s.score == 0 and not m.add("x", "S1")
    assert board(m)["players"][0] == {"left": 60, "before": 60}
    assert lagen.on_hit(m, s, s) == "ouch"
    m.end_turn()
    play(m, "MISS")
    add(m, "S20 D20")
    s = m.state()
    assert s.result == "match" and s.winner == 0 and board(m)["players"][0]["left"] == 0
    undo(m)
    assert m.state().result is None and board(m)["players"][0] == {"left": 40, "before": 60}


@pytest.mark.parametrize("weak", [False, True])
def test_tornet_aim_reaches_zero(weak):
    for left in range(1, 181):
        m = game("tornet", "A")
        s = m.state()
        s.extra[0]["left"] = left
        field = m._aim(s, weak)
        assert field in ("BULL", "25") or 1 <= int(field[1:]) <= 20
        if left <= 20:
            assert field == f"S{left}"


# --- ormar


def test_ormar_ladder_snake_and_goal():
    m = game("ormar")
    add(m, "D1 D1")
    assert board(m)["players"][0] == {"pos": 12, "path": [2, 4, 12]} and effects(m)[-1] == "Stege upp till 12!"
    add(m, "MISS")
    assert board(m)["players"][0]["path"] == [] and m.state().turn[-1]["rank"] == 0
    m.end_turn()
    play(m, "BULL 25")  # B: 6, 10 -> 3
    assert board(m)["players"][1]["pos"] == 3
    add(m, "D1 T1")
    assert effects(m)[-1] == "Orm ner till 9" and m.state().turn[-1]["rank"] == 0
    m = game("ormar", "A")
    m.rules.jumps = {}
    m.rules.jumps["35"] = 2
    play(m, "BULL BULL BULL", "BULL BULL BULL")  # 36 efter sex bull
    assert m.state().result == "match" and board(m)["players"][0]["pos"] == 36


def test_ormar_track():
    for seed in range(200):
        jumps = {int(a): b for a, b in make("ormar", ["A"], seed=seed).rules.jumps.items()}
        ends = list(jumps) + list(jumps.values())
        assert len(set(ends)) == 14 and all(0 < x < 36 for x in ends)
        assert sorted(b > a for a, b in jumps.items()) == [False] * 3 + [True] * 4
        assert all(5 <= b - a <= 14 or 4 <= a - b <= 8 for a, b in jumps.items())
        lines = [(party._middle(a), party._middle(b)) for a, b in jumps.items()]
        assert all(party._gap(*x, *y) >= party.CLEAR for i, x in enumerate(lines) for y in lines[:i])  # inget korsar


def test_ormar_aim_avoids_snake():
    m = game("ormar", "A")
    s = m.state()
    s.extra[0]["pos"] = 9  # ett steg är en orm
    assert m._aim(s) != "S20"
    s.extra[0]["pos"] = 32
    assert m._aim(s) == "25"


# --- limbo


def test_limbo_pass_fail_and_missing_darts():
    m = game("limbo")
    add(m, "S1 S5 S6")
    b = board(m)
    assert b["bar"] == 12 and b["sum"] == 12 and b["last"] == "pass"
    assert effects(m)[-1] == "Klarat! Ribban 12" and lagen.on_total(m, m.state()) == "cheer"
    m.end_turn()
    assert board(m)["sum"] == 0 and board(m)["last"] == "pass"
    add(m, "S2 S11")  # 13 river direkt
    s = m.state()
    assert s.full and board(m)["bar"] == 60 and board(m)["players"][1]["lives"] == 2 and effects(m)[-1] == "Ribban river!"
    m.end_turn()
    play(m, "S19")  # 19 + 20 + 20 = 59 klarar
    assert board(m)["bar"] == 59
    add(m, "MISS MISS")  # 40, tredje pilen aldrig kastad
    m.end_turn()
    assert board(m)["players"][1]["lives"] == 1 and board(m)["bar"] == 60


def test_limbo_bar_at_three_resets():
    m = game("limbo")
    add(m, "S1 S1 S1")
    assert board(m)["bar"] == 60 and board(m)["last"] == "pass"


def test_limbo_elimination():
    m = game("limbo", "ABC", lives=1)
    add(m, "T20")
    assert m.state().full and board(m)["players"][0]["out"] and m.state().result is None
    m.end_turn()
    play(m, "S1 S1 S2")
    assert m.state().current == 2
    add(m, "S4")  # 4 >= 4: river direkt och B vinner
    assert m.state().winner == 1
    undo(m)
    add(m, "S1")  # 1 + 20 + 20 river först när rundan stängs
    assert m.state().result is None
    m.end_turn()
    s = m.state()
    assert s.result == "match" and s.winner == 1 and not m.finished
    m.end_turn()
    assert m.finished and m.state().winner == 1 and m.reopen() and m.reopen() and m.state().result is None


# --- tre i rad


def test_trerad_line_and_locked_cells():
    m = game("trerad", "ABCD")
    add(m, "T1 D4")
    assert board(m)["last"] == 3 and board(m)["teams"] == [[0, 2], [1, 3]]
    m.end_turn()
    add(m, "S1 25")
    assert effects(m) == ["", "Ruta tagen!"] and board(m)["cells"][0]["team"] == 0
    m.end_turn()
    play(m, "S2 S9")
    play(m, "MISS")
    assert m.state().result is None
    add(m, "D3")
    s = m.state()
    assert s.winner == 0 and s.current == 0 and board(m)["line"] == [0, 1, 2] and effects(m) == ["Tre i rad!"]


def test_trerad_diagonal_with_bull():
    m = game("trerad")
    play(m, "S1 S2 S4", "S3 BULL S6")
    assert m.state().winner == 1 and board(m)["line"] == [2, 4, 6]


def test_trerad_draw():
    m = game("trerad")
    # A: 0 1 5 6 8, B: 2 3 4 7
    play(m, "S1 S2", "S3 S4", "S5 S6", "BULL S7", "S8")
    b = board(m)
    assert m.state().result is None and b["boards"] == 2 and all(c["team"] is None for c in b["cells"])
    assert [c["target"] for c in b["cells"]] == ["1", "2", "3", "4", "BULL", "5", "6", "7", "8"]


# --- gemensamt


@pytest.mark.parametrize("mode, names, options", [
    ("erovra", "A", {}), ("derby", "A", {}), ("limbo", "A", {}), ("trerad", "A", {}), ("tornet", "", {}),
    ("ormar", "ABCDEFGHI", {}), ("erovra", "AB", {"rounds": 6}), ("erovra", "AB", {"rounds": "8"}),
    ("erovra", "AB", {"rounds": 8.0}), ("derby", "AB", {"length": 11}), ("derby", "AB", {"length": [15]}),
    ("limbo", "AB", {"lives": 6}), ("limbo", "AB", {"beginner": 1}),
])
def test_make_rejects(mode, names, options):
    assert make(mode, list(names), options) is None


@pytest.mark.parametrize("mode", ALL)
def test_round_trip_rematch_and_old_saves(mode):
    m = make(mode, ["A", "B"], {"beginner": True, "rounds": 5, "length": 10, "lives": 2}, seed=3)
    play(m, "S20 D1 BULL", "S1 MISS")
    add(m, "D5")
    n = lagen.load(json.loads(json.dumps(m.to_json())))
    assert type(n) is type(m) and n.rules == m.rules and n.state() == m.state() and n.board(n.state()) == m.board(m.state())
    again = make(mode, m.names, vars(m.rules), seed=4)
    assert (again.rules.rounds, again.rules.length, again.rules.lives) == (5, 10, 2)
    if mode == "derby":
        assert again.rules.fields != m.rules.fields
    if mode == "trerad":
        assert again.rules.numbers != m.rules.numbers
    if mode == "ormar":
        assert again.rules.jumps != m.rules.jumps
    old = lagen.load({"mode": "cricket", "names": ["A"], "rules": {"mode": "cricket", "lives": 3, "numbers": []}, "turns": [[]], "finished": False})
    assert old.rules.rounds == 8 and old.state().result is None


@pytest.mark.parametrize("mode", ALL)
def test_undo_every_dart(mode):
    """Ångra hela vägen tillbaka ger exakt samma ställningar."""
    m, rng, seen = make(mode, ["A", "B", "C"], seed=2), random.Random(5), []
    fields = ["MISS", "25", "BULL"] + [f"{r}{n}" for r in "SDT" for n in range(1, 21)]
    for _ in range(40):
        s = m.state()
        if s.result:
            break
        if s.full:
            m.end_turn()
            continue
        seen.append(m.board(s))
        add(m, rng.choice(fields))
        s = m.state()
        d = s.turn[-1]
        assert 0 <= d["rank"] <= 4 and (d["field"] != "MISS" or d["rank"] == 0)
        assert 0 <= lagen.tension(m, s) <= 1
        assert s.result or s.full or lagen.aim(m, s)
        json.dumps(m.board(s))
    for before in reversed(seen):
        undo(m)
        assert m.board(m.state()) == before


def test_miss_never_applauded():
    for mode in ALL:
        m = game(mode)
        before = m.state()
        add(m, "MISS")
        assert lagen.on_hit(m, before, m.state()) in ("oh", "groan") and lagen.on_total(m, m.state()) == ""


def bots(mode, level, names, seed, **options):
    """Hela matchen dator mot dator, ger antalet rundor."""
    m, rng = make(mode, [str(i) for i in range(names)], options, seed=seed), random.Random(seed)
    while True:
        s = m.state()
        if s.result:
            return len([t for t in m.turns if t]) or 1
        if s.full:
            m.end_turn()
            assert len(m.turns) <= 250, (mode, level, names)
            continue
        d = dator.throw(m, s, level, STANDARD, rng)
        m.turns[-1].append({"id": len(m.turns) * 3 + len(m.turns[-1]), "field": d["field"], "mm": d["mm"], "lean": d["lean"]})


@pytest.mark.parametrize("mode", ALL)
def test_bots_finish(mode):
    for level in dator.LEVELS:
        for names in (2, 4):
            bots(mode, level, names, 1)


def test_bots_are_deterministic():
    m = make("erovra", ["A", "B"])
    s = m.state()
    a = [dator.throw(m, s, "klubb", STANDARD, random.Random(7)) for _ in range(2)]
    assert a[0] == a[1]
    rng = random.Random(1)
    assert len({dator.throw(m, s, "klubb", STANDARD, rng)["aim"] for _ in range(20)}) > 3
