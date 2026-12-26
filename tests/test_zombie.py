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
    m.pace, m.stretch = (13.0, 8.0, 60.0, 48.0), 0.8  # egna tal, så att svårigheten kan ändras utan att testerna gör det
    return m


@pytest.fixture(autouse=True)
def nothing_lying_around(request, monkeypatch):
    if "loot" not in request.keywords:
        monkeypatch.setattr(zombie, "LOOT_FIRST", 1e9)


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
    assert effects(s) == ["Nere!", "2 träffar kvar", "Knuff!"] and s.shared["combo"] == 0  # 17 ligger bredvid 3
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
    s = at(m, 81, "S20", "D20")
    assert effects(s) == ["2 träffar kvar", "Fältet räddat!"] and m.board(s)["sick"] == 0


def test_bull_and_25():
    m = night((1, "vanlig", 20), (1, "vanlig", 6), (1, "stor", 3))
    s = at(m, 31, "25")
    assert effects(s) == ["Alla backar!"] and m.board(s)["fields"]["20"]["p"] == pytest.approx(0.2)
    s = at(m, 32, "BULL")
    assert effects(s)[-1] == "Granat! 2 nere" and m.board(s)["fields"]["3"]["hp"] == 1


def test_dawn_wins_and_five_infected_loses():
    m = night()
    s = at(m, 500)
    assert s.result == "match" and s.winner == 0 and s.full and not m.add("x", "S1")
    m = night(*[(1, "snabb", n) for n in range(1, 6)])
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


@pytest.mark.loot
def test_round_trip_and_random_nights():
    for seed in range(4):
        m, rng = lagen.make("zombie", ["A"], {"minutes": seed % 2 * 5, "pace": 3}, seed=seed), random.Random(seed)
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


@pytest.mark.loot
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


def test_the_last_ones_keep_walking_after_dawn():
    m = night((150, "stor", 20), (150, "vanlig", 6))
    s = at(m, 185)
    assert not s.result and m.board(s)["left"] == 2
    s = at(m, 186, "T20", "S6")
    assert s.result == "match" and s.winner == 0 and s.full
    m = night((150, "vanlig", 20))
    s = at(m, 230)  # den hann fram, men puben står kvar
    assert s.winner == 0 and m.board(s)["sick"] == 1


def test_old_nights_keep_the_old_rules():
    m = night(*[(1, "snabb", n) for n in range(1, 10)], (150, "vanlig", 20))
    d = m.to_json()
    del d["rules"]["night"]
    old = lagen.load(json.loads(json.dumps(d)))
    old.plan, old.clock = m.plan, 40
    assert not old.state().result and old.board(old.state())["limit"] == 10


def lying(kind, *plan, field=1):
    """En natt där en viss sak ligger på ett fält från början."""
    m, init = night(*plan), zombie.Zombie._init

    def with_thing(s):
        init(m, s)
        s.shared["loot"][field] = {"id": 999, "kind": kind, "until": 100.0}
    m._init = with_thing
    return m


def test_shield_stops_one_zombie():
    m = lying("skold", (1, "snabb", 20), (20, "snabb", 6))
    assert effects(at(m, 10, "S1")) == ["Sköld på puben!"]
    s = at(m, 50)
    assert s.shared["blocks"] == [[37.0, 20]] and m.board(s)["sick"] == 0 and m.board(s)["shield"] == 0
    assert m.board(at(m, 57))["sick"] == 1  # den andra kommer igenom


def test_gun_hits_three_fields_and_waits_for_a_target():
    m = lying("bossa", (1, "jatte", 20), (1, "vanlig", 5), (1, "vanlig", 1), field=3)
    s = at(m, 10, "S3", "S10")
    assert effects(s) == ["Bössan laddad!", ""] and m.board(s)["loaded"] == 1
    s = at(m, 11, "D20")
    assert effects(s)[-1] == "Pang! 3 nere" and m.board(s)["fields"] == {} and m.board(s)["loaded"] == 0


def test_ice_stops_everyone_for_twenty_seconds():
    m = lying("is", (1, "vanlig", 20))
    s = at(m, 31, "S1")
    assert m.board(s)["fields"]["20"]["p"] == pytest.approx(0.5)
    assert zombie.place(m.state().shared["fields"][20], 50) == pytest.approx(0.5)
    assert m.board(at(m, 80))["sick"] == 0 and m.board(at(m, 81.5))["sick"] == 1


def test_mending_saves_a_field_and_things_disappear():
    m = lying("lagning", (1, "snabb", 20))
    s = at(m, 40, "S1")
    assert effects(s) == ["Fältet lagat!"] and m.board(s)["sick"] == 0 and s.extra[0]["saves"] == 1
    s = at(lying("lagning"), 5, "S1")  # inget att laga: plankorna blir en sköld
    assert effects(s) == ["Sköld på puben!"] and s.shared["shield"] == 1 and s.extra[0]["saves"] == 0
    assert m.board(at(lying("is"), 101))["loot"] == {}


def as_version(m, night):
    d = m.to_json()
    d["rules"]["night"] = night
    return lagen.load(json.loads(json.dumps(d)))


@pytest.mark.loot
def test_endless_gets_harder():
    waves = [zombie.wave4(1, k, 2) for k in range(1, 11)]
    assert [len(w) for w in waves] == [5 + k for k in range(1, 11)]
    assert [sum(x[1] == "jatte" for x in w) for w in waves] == [0, 0, 0, 0, 1, 0, 0, 0, 0, 2]
    assert [zombie.tough("vanlig", k) for k in (1, 4, 5, 9)] == [1, 1, 1, 2]
    m = lagen.make("zombie", ["A"], {"minutes": 0}, seed=1)
    for k in range(400):
        s = m.state()
        if s.shared["wave"] == 3:
            break
        m.clock += 0 if s.shared["rest"] else 1
        walkers = m._walkers(s)
        if s.full:
            m.end_turn()
        elif s.shared["rest"]:
            m.add(str(k), "S20")
        elif walkers:
            m.add(str(k), f"T{walkers[0]}")
    b = m.board(m.state())
    assert b["wave"] == 3 and b["length"] is None and b["rest"] and b["points"] == {"skada": 3} and b["skills"] == {"skada": 1}
    m = lagen.make("zombie", ["A"], {"minutes": 0}, seed=1)
    m.clock = 900
    assert m.state().result == "match" and m.state().winner is None


def pause3(*sick, players="AB"):
    """Oändligt, i andrummet före runda 2."""
    m = lagen.make("zombie", list(players), {"minutes": 0}, seed=1)
    m = as_version(m, 3)
    init = zombie.Zombie._init

    def rested(s):
        init(m, s)
        s.shared.update({"wave": 2, "from": 25.0, "picks": 3})
        for i, n in enumerate(sick):
            s.shared["fields"][n] = {"id": 900 + i, "kind": "smitta", "hp": 3, "max": 3, "p": 1.0, "at": 0.0, "walk": 0, "next": 500.0 + i}
    m._init = rested
    return m


def test_every_field_gives_something():
    for n in range(1, 21):
        for ring in "SDT":
            s = at(pause3(), 1, f"{ring}{n}")
            assert effects(s)[0] and s.shared["picks"] == 2 and s.shared["combo"] == 0, (ring, n)
    s = at(pause3(), 1, "S1", "D3", "S7")
    assert (s.shared["strong"], s.shared["loaded"], s.shared["from"]) == (3, 1, 7.0)  # sista pilen startar nästa runda
    s = at(pause3(), 1, "T19", "S19", "D20")
    assert effects(s) == ["Tunga pilar, nivå 2", "Tunga pilar, nivå 3", "Extra liv!"] and s.shared["limit"] == 7
    s = at(pause3(), 1, "T17", "S17", "MISS")
    assert effects(s) == ["Läkare, nivå 2", "Sköld", ""] and s.shared["picks"] == 0  # full förmåga blir en sköld
    s = at(pause3(4, 9), 1, "BULL", "25")
    assert not s.shared["fields"] and s.shared["limit"] == 6 and s.extra[0]["saves"] == 2 and s.shared["skills"] == {"splitter": 1}


def test_gifts_end_when_the_round_starts():
    m = pause3()
    assert m.board(at(m, 24))["picks"] == 3 and m.board(at(m, 26))["picks"] == 0
    m = pause3(4)
    s = at(m, 1, "S17", "S4")  # ett smittat fält räddas som vanligt, och ger ändå sin belöning
    assert m.board(s)["fields"]["4"]["hp"] == 1 and s.shared["strong"] == 1


def early(*sick, names="AB"):
    """Oändligt: en enda zombie i runda 1, på fält 20."""
    m = lagen.make("zombie", list(names), {"minutes": 0}, seed=1)
    m.waves = {1: [(0.0, "vanlig", [20])], 2: [(0.0, "vanlig", [6]), (0.0, "stor", [3])], 3: [(0.0, "vanlig", [6])]}
    init = m._init

    def with_sick(s):
        init(s)
        for i, n in enumerate(sick):
            s.shared["fields"][n] = {"id": 900 + i, "kind": "smitta", "hp": 3, "max": 3, "p": 1.0, "at": 0.0, "walk": 0, "next": 500.0 + i}
    m._init = with_sick
    return m


@pytest.mark.parametrize("before", [0, 1, 2])
def test_a_round_that_ends_early_gives_three_new_darts(before):
    m = early()
    s = at(m, 10, *["MISS"] * before, "S20")
    b = m.board(s)
    assert s.full and b["rest"] == "fetch" and b["picks"] == 3 and b["stay"] == (before < 2)
    assert not m.add("x", "S20")  # den som redan är i luften räknas inte
    m.end_turn()
    s = m.state()
    assert s.current == (0 if before < 2 else 1) and m.board(s)["rest"] == "pick" and not s.full
    s = at(m, 10, "S5", "T13", "S3")
    assert effects(s) == ["Skada +1", "Kritisk nivå 1!", "Kedja +1"] and s.full and m.board(s)["rest"] == "done"
    m.end_turn()
    s = m.state()
    assert s.shared["from"] == 20.0 and not s.shared["rest"] and s.current == (1 if before < 2 else 0)
    assert set(m.board(at(m, 21))["fields"]) == {"6", "3"}


def test_the_break_has_no_clock():
    m = early(5)
    at(m, 10, "S20")
    m.end_turn()
    s = at(m, 1000)  # hur länge som helst
    assert s.shared["rest"] == "pick" and list(s.shared["fields"]) == [5] and s.shared["fields"][5]["next"] == 1490.0
    m.end_turn()  # hoppar över belöningarna
    assert m.state().shared["from"] == 1010.0
    again = lagen.load(json.loads(json.dumps(m.to_json())))
    again.waves, again._init = m.waves, m._init
    assert again.state() == m.state()
    assert m.reopen() and m.state().shared["rest"] == "pick" and len(m.ends) == 1


def test_round_that_ends_between_turns_goes_straight_to_the_rewards():
    m = early()
    s = at(m, 100)  # den hann fram, och ingen har kastat
    assert s.shared["rest"] == "pick" and m.board(s)["sick"] == 1 and not s.full


def rewards(*fields, sick=()):
    m = early(*sick)
    at(m, 10, "S20")
    m.end_turn()
    return m, at(m, 10, *fields)


def test_four_big_fields_and_bull():
    fields = {"skada": (12, 5, 20, 1, 18), "krit": (4, 13, 6, 10, 15), "kedja": (2, 17, 3, 19, 7), "spridning": (16, 8, 11, 14, 9)}
    for kind, numbers in fields.items():
        for n in numbers:
            for ring, more in (("S", 1), ("D", 2), ("T", 3)):
                s = rewards(f"{ring}{n}")[1]
                assert s.shared["points"] == {kind: more} and s.shared["skills"] == {kind: more // 3} and s.shared["picks"] == 2 and s.shared["combo"] == 1, (ring, n)
    s = rewards("S20", "D18", "D5")[1]  # tre poäng för varje nivå, resten sparas
    assert effects(s) == ["Skada +1", "Skada nivå 1!", "Skada +2"] and s.shared["skills"] == {"skada": 1} and s.shared["points"] == {"skada": 5}
    s = rewards("25", "BULL", "MISS")[1]
    assert effects(s) == ["Extra liv!", "Två liv!", ""] and s.shared["limit"] == 8 and s.shared["rest"] == "done"
    s = rewards("BULL", "BULL", "BULL")[1]
    assert effects(s) == ["Två liv!", "Extra liv!", "Allt är fullt"] and s.shared["limit"] == 8
    s = rewards("25", "BULL", sick=(4, 9))[1]  # ett liv lagar först det som är smittat
    assert not s.shared["fields"] and s.shared["limit"] == 6


def test_a_full_skill_gives_a_life_instead():
    m = early()
    init = m._init

    def strong(s):
        init(s)
        s.shared["skills"]["skada"] = 5
    m._init = strong
    at(m, 10, "S20")
    m.end_turn()
    s = at(m, 10, "T20")
    assert effects(s) == ["Extra liv!"] and s.shared["limit"] == 6


def test_the_evening_with_version_four_gets_the_simple_rewards():
    assert as_version(early(), 4).rules.night == 5


def armed(monkeypatch, dice, *plan, **skills):
    m = night(*plan)
    init = m._init

    def ready(s):
        init(s)
        s.shared["skills"] = skills
    m._init = ready
    if dice is not None:
        monkeypatch.setattr(zombie, "CRIT", dice)
        monkeypatch.setattr(zombie, "CHAIN", dice)
    return m


def test_the_darts_get_stronger(monkeypatch):
    m = armed(monkeypatch, None, (1, "jatte", 20), (1, "stor", 5), (1, "vanlig", 1), skada=2, spridning=1)
    monkeypatch.setattr(zombie, "SPREAD", 1)
    s = at(m, 10, "S20")
    assert effects(s) == ["1 nere!"] and s.shared["fields"][5]["hp"] == 1 and s.shared["fx"]["splash"] == [5, 1]
    monkeypatch.setattr(zombie, "SPREAD", 0)  # utan tur händer inget bredvid
    m = armed(monkeypatch, None, (1, "vanlig", 20), (1, "vanlig", 5), spridning=5)
    assert effects(at(m, 10, "S20")) == ["Nere!"]
    monkeypatch.setattr(zombie, "SPREAD", 1)  # en pil i ett tomt fält knuffar bara
    m = armed(monkeypatch, None, (1, "vanlig", 5), spridning=5)
    s = at(m, 10, "S20")
    assert effects(s) == ["Knuff!"] and 5 in s.shared["fields"]
    m = armed(monkeypatch, 1, (1, "stor", 20), (1, "stor", 6), krit=1, kedja=1)
    s = at(m, 10, "S20")
    assert effects(s) == ["Kritisk! Nere!"] and s.shared["fields"][6]["hp"] == 1 and s.shared["fx"]["chain"] == [6]


def test_undo_and_correct_across_the_break():
    m = early()
    at(m, 10, "S20")
    m.end_turn()
    at(m, 10, "S6")
    m.correct(m.turns[0][0]["id"], "S7")  # den satt inte i 20: då är rundan inte slut
    s = m.state()
    assert s.shared["wave"] == 1 and not s.shared["rest"] and s.shared["skills"] == {}


def test_combo_strikes_the_nearest_and_waits_for_a_target():
    m = night((1, "vanlig", 20), (1, "vanlig", 6), (1, "vanlig", 3), (2, "stor", 11), (3, "stor", 8), (40, "vanlig", 14))
    s = at(m, 10, "S20", "S6", "S3")
    assert s.shared["combo"] == 3 and not s.shared["bolts"]
    m.end_turn()
    s = at(m, 11, "S11")
    assert s.shared["combo"] == 0 and s.shared["bolts"] == [[11, 11]] and list(s.shared["fields"]) == [8]
    m = night((1, "vanlig", 20), (1, "vanlig", 6), (1, "vanlig", 3), (1, "vanlig", 11), (20, "vanlig", 8), (20, "vanlig", 14))
    at(m, 10, "S20", "S6", "S3")
    m.end_turn()
    s = at(m, 11, "S11", "S1")
    assert s.shared["combo"] == 4 and not s.shared["bolts"]  # full, men tavlan är tom
    s = at(m, 25, "S8")
    assert s.shared["combo"] == 0 and not s.shared["fields"]


def test_nights_from_before_the_combo_are_counted_as_they_were():
    m = night((1, "vanlig", 20), (1, "vanlig", 6), (1, "vanlig", 3), (1, "stor", 11), (1, "stor", 8))
    m.rules = zombie.replace(m.rules, night=2)
    old = lagen.load(json.loads(json.dumps(m.to_json())))
    old.plan, old.clock = m.plan, 10
    at(old, 10, "S20", "S6", "S3")
    old.end_turn()
    s = at(old, 11, "S11")
    assert old.limit == 5 and not s.shared["bolts"] and s.shared["fields"][11]["hp"] == 2 and old.board(s)["combo"] is None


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
    game.match.plan = [(1, "snabb", [n]) for n in range(1, 6)]
    game.match.pace = (13.0, 8.0, 60.0, 48.0)
    run(game, 60)
    ends = [e for e in game.events if e["kind"] == "total"]
    assert game.match.finished and len(ends) == 1 and ends[0]["lost"] and ends[0]["crowd"] == "groan_big"
    assert len([e for e in game.events if e["kind"] == "infected"]) == 5
    m = game.state()["match"]
    assert m["finished"] and m["winner"] is None and game.highlight_list() == []
    assert game.command("/rematch", {}) == {} and not game.match.finished and game.match.clock == 0


def test_saved_night_waits(game, tmp_path):
    run(game, 30)
    game.command("/dart", {"field": "S20"})
    again = Game(log=game.log, saved=tmp_path / "match.json")
    assert again.paused and again.match.clock == pytest.approx(game.match.clock, abs=0.1)


def test_a_night_saved_in_the_break_goes_on_by_itself(game):
    game.command("/start", {"names": ["A", "B"], "mode": "zombie", "rules": {"minutes": 0, "pace": 2}})
    game.match.waves = {1: [(0, "vanlig", [20])]}
    run(game, 8)
    game.command("/dart", {"field": "S20"})
    assert game.state()["match"]["board"]["rest"] == "fetch"
    game.paused = True  # som när spelet har startats om
    game.command("/next", {})
    assert not game.paused and game.state()["match"]["board"]["rest"] == "pick"


def test_the_computer_helps(tmp_path):
    (tmp_path / "throws").mkdir()
    g = Game(log=Log(tmp_path / "throws", "spel"), saved=tmp_path / "match.json")
    g.command("/start", {"names": ["Datorn 1", "Datorn 2"], "bots": ["proffs", "proffs"], "mode": "zombie", "rules": {"minutes": 3, "pace": 1}})
    run(g, 400)
    assert g.match.finished and g.match.state().winner == 0


def test_the_clock_waits_between_rounds(game):
    game.command("/start", {"names": ["A", "B"], "mode": "zombie", "rules": {"minutes": 0, "pace": 2}})
    game.match.waves = {1: [(0.0, "vanlig", [20])], 2: [(0.0, "vanlig", [6])]}
    run(game, 8)
    game.command("/dart", {"field": "S20"})
    t = game.match.clock
    run(game, 120)
    assert game.match.clock == t and game.state()["match"]["board"]["rest"] == "fetch"
    game.command("/next", {})
    run(game, 120)
    m = game.state()["match"]
    assert game.match.clock == t and m["board"]["rest"] == "pick" and m["current"] == 0
    for f in ("S20", "S6", "S3"):
        game.command("/dart", {"field": f})
    game.command("/next", {})
    run(game, 12)
    m = game.state()["match"]
    assert game.match.clock > t + 10 and list(m["board"]["fields"]) == ["6"] and m["current"] == 1
