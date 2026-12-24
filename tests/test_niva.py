import json
import time
from datetime import date

import pytest

from dartraknare import lagen, niva
from dartraknare.game import Match, Rules
from dartraknare.profiles import Store

TODAY = date.today().isoformat() + "T12:00:00"


def throw(match, fields, prefix="c"):
    for field in fields:
        match.add(f"{prefix}{sum(map(len, match.turns))}-{len(match.turns)}", field)
        if match.state().full:
            match.end_turn()
    return match


def x01(fields, names=("A",), prefix="c", bots=(), start=501):
    m = throw(Match(list(names), Rules(start, 1, 1)), fields, prefix)
    return m.to_json() | {"date": TODAY, "bots": list(bots)}


NINE = ["T20"] * 6 + ["T20", "T19", "D12"]


def block(darts, goal=8, exercise="linje", prefix="c", **extra):
    return {"exercise": exercise, "stage": 3, "goal": goal, "seed": 1, "skipped": False,
            "darts": [{"id": f"{prefix}{i}", "field": f, "mm": None, "aim": "T20"} for i, f in enumerate(darts)], **extra}


def session(i, *blocks, phase="klart", day=TODAY, name="A"):
    return {"id": str(i), "date": day, "name": name, "kind": "pass", "radii": None, "phase": phase, "blocks": list(blocks)}


def texts(r):
    return {p["text"]: p["xp"] for p in r["parts"]}


def done(store, name="A"):
    return {b["id"] for b in niva.badges(store, name) if b["done"]}


def test_a_leg_counts_darts_highs_and_the_checkout(tmp_path):
    r = niva.match_xp(x01(NINE), "a")
    assert texts(r) == {"9 pilar": 9, "Höga rundor": 25 + 25 + 15, "Vunnet leg": 20, "Matchen spelad klart": 25}
    assert r["total"] == sum(texts(r).values()) and r["counts"] and r["why"] == ""
    store = Store(tmp_path)
    store.matches = {"1": x01(NINE)}
    assert done(store) == {"utgang", "ton", "storfisk", "max", "arton"}


def test_clicked_darts_give_nothing(tmp_path):
    r = niva.match_xp(x01(NINE, prefix="m"), "A")
    assert r == {"total": 0, "parts": [], "counts": False, "why": niva.CLICKED}
    store = Store(tmp_path)
    store.matches = {"1": x01(NINE, prefix="m")}
    assert niva.level(store, "A")["xp"] == 0 and not done(store)


def test_an_open_match_gives_darts_only():
    r = niva.match_xp(x01(["S20", "S5", "S1", "S3"]), "A")
    assert texts(r) == {"4 pilar": 4}


def test_a_corrected_dart_changes_the_xp():
    m = x01(["T20", "T20", "S20"])
    before = niva.match_xp(m, "A")["total"]
    m["turns"][0][2]["field"] = "T20"
    assert niva.match_xp(m, "A")["total"] == before + 25 - 15


def test_the_computer_and_removed_profiles_get_nothing(tmp_path):
    m = x01(NINE[:3] + ["S1"] * 3 + NINE[3:6] + ["S1"] * 3 + NINE[6:], names=("A", ""), bots=[1])
    assert texts(niva.match_xp(m, "A"))["Vinst"] == 20
    assert niva.match_xp(m, "")["total"] == 0
    store = Store(tmp_path)
    store.matches = {"1": m}
    assert "dator" in done(store) and niva.level(store, "")["xp"] == 0 and niva.level(store, "B")["xp"] == 0


@pytest.mark.parametrize("mode", [*niva.PARTY, "cricket", "clock", "killer"])
def test_other_modes_give_darts(mode):
    m = lagen.make(mode, ["A", "B"], seed=1)
    throw(m, ["S20", "S1", "S5"] * 2)
    r = niva.match_xp(m.to_json(), "A")
    assert r["total"] == 3 and r["counts"]


def test_the_whole_team_wins_three_in_a_row():
    m = lagen.make("trerad", ["A", "B", "C", "D"], seed=1)
    a, b, c = (f"S{n}" for n in m.rules.numbers[:3])
    throw(m, [a, b, "MISS"] + ["MISS"] * 3 + [c])
    m.end_turn()
    assert m.finished
    wins = ["Vinst" in texts(niva.match_xp(m.to_json(), n)) for n in "ABCD"]
    assert wins == [True, False, True, False]


def test_all_party_modes_make_a_badge(tmp_path):
    store = Store(tmp_path)
    for i, mode in enumerate(niva.PARTY):
        store.modes[str(i)] = throw(lagen.make(mode, ["A", "B"], seed=1), ["S1"] * 3).to_json() | {"date": TODAY}
        assert ("fest" in done(store)) == (i == len(niva.PARTY) - 1)


def test_cleared_exercises_and_finished_sessions_pay_extra():
    hit, miss = ["S20"] * 15, ["S1"] * 15
    r = niva.training_xp(session(1, block(hit), block(miss), block(hit, skipped=True)))
    assert texts(r) == {"45 pilar": 45, "Raka linjen klarad": 24, "Passet klart": 20}
    assert texts(niva.training_xp(session(1, block(hit, prefix="m")))) == {}


def test_a_drill():
    drill = {"id": "1", "date": TODAY, "name": "A", "target": "T20", "count": 3, "darts": [{"id": str(i), "field": "T20"} for i in range(3)]}
    assert niva.drill_xp(drill)["total"] == 3 + 3 + 10


def test_sessions_in_a_week_and_ten_in_all(tmp_path):
    store = Store(tmp_path)
    for i in range(10):
        store.trainings[str(i)] = session(i, block(["S20"] * 30), day=f"2026-0{1 + i // 4}-{1 + 10 * (i % 3):02}T12:00:00")
    assert "vecka" not in done(store) and "pass" in done(store)
    for i in (10, 11):
        store.trainings[str(i)] = session(i, block(["S20"] * 30), day=f"2026-01-0{i - 8}T12:00:00")
    assert "vecka" in done(store)


def test_levels_and_titles(tmp_path):
    store = Store(tmp_path)
    empty = niva.level(store, "A")
    assert (empty["level"], empty["title"], empty["into"], empty["need"], empty["next_title_level"]) == (1, "Nybörjare", 0, 100, 5)
    assert len(empty["badges"]) == 12 and len(niva.TITLES) == 10
    store.matches = {str(i): x01(NINE) for i in range(20)}
    one = niva.match_xp(x01(NINE), "A")["total"]
    now = niva.level(store, "A")
    assert now["xp"] == now["week"] == 20 * one
    assert now["xp"] == sum(niva.cost(n) for n in range(1, now["level"])) + now["into"] and now["into"] < now["need"]
    assert json.dumps(now) and niva.level(store, "A") == now


def test_broken_files_never_crash(tmp_path):
    store = Store(tmp_path)
    junk = [{}, [], None, {"names": ["A"]}, {"names": ["A"], "mode": "nope"}, {"name": "A"}, {"name": "A", "blocks": [{"darts": [{}]}]},
            {"name": "A", "darts": [{"id": "1"}]}, x01([]), x01(["S1"]) | {"turns": [[{"id": "1"}]]}, x01(["S1"]) | {"date": "igår"},
            session(1, block(["S1"], goal=None), block(["S1"], exercise="okänd"), block(["S1"], seed=None, exercise="utgang"))]
    for i, x in enumerate(junk):
        store.matches[str(i)] = store.modes[str(i)] = store.drills[str(i)] = store.trainings[str(i)] = x
    assert niva.level(store, "A")["level"] >= 1
    for x in junk:
        niva.match_xp(x, "A"), niva.drill_xp(x), niva.training_xp(x)


def test_three_hundred_matches_are_quick(tmp_path):
    store = Store(tmp_path)
    store.matches = {str(i): x01(["T20", "S5", "S1"] * 20) | {"nr": i} for i in range(300)}
    start = time.time()
    niva.level(store, "A")
    assert time.time() - start < 1
