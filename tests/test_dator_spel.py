import json
import random
import re

import pytest

from dartraknare import caller
from dartraknare.play import HERE, Game
from dartraknare.throw_test import Log

X01 = {"start": 301, "legs": 1, "sets": 1, "double_in": False, "double_out": True}


@pytest.fixture
def game(tmp_path):
    g = Game(log=Log(tmp_path / "throws", "spel"), saved=tmp_path / "match.json")
    g.rng = random.Random(4)
    return g


def start(g, bots, mode="501", names=("Alex", "Datorn"), **rules):
    assert g.command("/start", {"names": list(names), "bots": bots, "mode": mode, "rules": {**X01, **rules}}) == {}


def run(g, seconds, now=0.0):
    """Låt klockan gå i simulerad tid med sidan öppen."""
    for i in range(int(seconds * 10)):
        now += 0.1
        g.polled = now
        g.tick(now)
    return now


def dart(g, *fields):
    return [g.command("/dart", {"field": f}) for f in fields]


def test_bot_throws_and_hands_over(game):
    start(game, [None, "klubb"])
    dart(game, "S20", "S20", "S20")
    game.command("/next", {})
    run(game, 14)
    m = game.state()["match"]
    assert m["current"] == 0 and m["players"][1]["last"] is not None and m["players"][1]["bot"] == "klubb"
    throws = [e for e in game.events if e["kind"] == "throw"]
    hits = [e for e in game.events if e["kind"] == "hit" and e["bot"]]
    assert [t["id"] for t in throws] == [h["id"] for h in hits] and len(throws) == 3
    json.dumps(game.state())


def test_nothing_else_scores_during_the_bots_turn(game):
    start(game, ["klubb", None], names=("Datorn", "Alex"))
    assert dart(game, "T20") == [None] and game.command("/next", {}) is None
    game._handle(("cleared", None, None, None))
    assert game.state()["match"]["current"] == 0


def test_bot_waits_for_replay_and_closed_page(game):
    start(game, ["klubb", None], names=("Datorn", "Alex"))
    for i in range(100):
        game.tick(i / 10 + 100)  # sidan är stängd
    game.polled = game.busy = 0
    now = 200.0
    for i in range(100):
        now += 0.1
        game.polled = game.busy = now
        game.tick(now)
    assert not any(e["kind"] == "throw" for e in game.events)
    run(game, 4, now)
    assert any(e["kind"] == "throw" for e in game.events)


def test_undo_goes_back_to_the_human(game):
    start(game, [None, "klubb"])
    dart(game, "S20", "S5")
    game.command("/next", {})
    now = run(game, 5)
    assert game.state()["match"]["current"] == 1
    game.command("/undo", {})
    m = game.state()["match"]
    assert m["current"] == 0 and [d["field"] for d in m["turn"]] == ["S20", "S5"]
    game.command("/next", {})
    run(game, 14, now)
    game.command("/undo", {})
    m = game.state()["match"]
    assert m["current"] == 0 and [d["field"] for d in m["turn"]] == ["S20", "S5"]


@pytest.mark.parametrize("mode", ["501", "cricket", "clock", "killer"])
def test_two_bots_finish_and_rematch(game, mode):
    start(game, ["proffs", "tavling"], mode, names=("Datorn 1", "Datorn 2"))
    now = 0.0
    for _ in range(60):
        now = run(game, 20, now)
        json.dumps(game.state()), json.dumps(game.highlight_list())
        if game.match.finished:
            break
    assert game.match.finished and game.highlights[-1]["kind"] == "match"
    assert game.profiles.names == []
    assert game.command("/rematch", {}) == {} and game.bots == {0: "tavling", 1: "proffs"}
    assert game.state()["match"]["turn"] == []


def test_modes_survive_restart_and_stay_out_of_the_501_average(game, tmp_path):
    start(game, [None, "klubb"], "cricket")
    dart(game, "T20", "S19", "MISS")
    again = Game(log=game.log, saved=tmp_path / "match.json")
    m = again.state()["match"]
    assert m["mode"] == "cricket" and m["board"]["players"][0]["marks"]["20"] == 3 and again.bots == {1: "klubb"}
    assert game.profiles.matches == {} and len(game.profiles.modes) == 1
    assert game.profile("Alex")["n"] == 0 if "n" in game.profile("Alex") else True


PARTY = ["erovra", "derby", "tornet", "ormar", "limbo", "trerad"]


@pytest.mark.parametrize("mode", PARTY)
def test_party_modes_finish_against_the_computer(game, mode):
    start(game, ["proffs", "klubb", "klubb"], mode, ("Ett", "Två", "Tre"), rounds=5, length=10, lives=1)
    now = 0.0
    for _ in range(40):
        now = run(game, 60, now)
        if game.match.finished:
            break
    m = game.state()["match"]
    assert m["finished"] and m["winner"] is not None
    wins = [e for e in game.events if e["kind"] == "total" and e["result"] == "match"]
    assert len(wins) <= 1  # äldre händelser rensas, men vinsten får aldrig ropas ut två gånger


@pytest.mark.parametrize("mode", PARTY)
def test_party_modes_undo_back_to_the_start(game, mode):
    start(game, [None, None], mode, ("Alex", "Robin"), rounds=5, length=10, lives=3)
    first = game.state()["match"]["board"]
    dart(game, "S5", "T1", "S3")
    game.command("/next", {})
    dart(game, "S20")
    for _ in range(5):  # fyra pilar och ett spelarbyte
        assert game.command("/undo", {}) is not None
    m = game.state()["match"]
    assert m["board"] == first and m["current"] == 0 and not m["turn"]


def test_limbo_is_won_when_the_turn_closes(game):
    start(game, [None, None], "limbo", ("Alex", "Robin"), lives=1)
    dart(game, "S5", "S1", "S3")
    game.command("/next", {})
    dart(game, "T20")
    assert game.state()["match"]["result"] == "match" and game.state()["match"]["winner"] == 0


def test_every_stage_sound_exists():
    """scen.js får bara be om ljud som finns, annars blir det tyst utan felmeddelande."""
    js = (HERE / "scen.js").read_text()
    names = caller.variants(caller.STAGE)
    files = {f for v in names.values() for f in v}
    asked = set(re.findall(r'play\("([a-z_]+)"', js)) | {"fly_long", "fly_mid", "slam_win", "slam", "acc_bull", "acc_double", "acc_treble", "ladder", "snake", "ui_tap", "ui_pick", "ui_open", "ui_back", "ui_go", "ui_start"}
    assert len(asked) > 25 and asked <= set(names)
    assert {f"{k}_{i}" for k in ("shield", "gallop", "bricks") for i in (1, 2, 3)} <= files


def test_miss_is_never_applauded(game):
    for mode in ("cricket", "clock", "killer"):
        start(game, [], mode, names=("A", "B"))
        dart(game, "MISS")
        assert [e for e in game.events if e["kind"] == "hit"][-1]["crowd"] in ("oh", "groan")


def test_bad_starts_are_refused(game):
    for body in ({"names": ["A"], "mode": "killer"}, {"names": [], "mode": "cricket"}, {"names": ["A", "B"], "mode": "cricket", "rules": 3}):
        assert game.command("/start", body) is None
