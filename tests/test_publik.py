"""Publiken ska förstå reglerna i varje läge."""

import random
import time

import pytest

from dartraknare import dator, lagen, publik
from dartraknare.calibration import STANDARD


def game(mode, names="AB", beginner=False, **rules):
    m = lagen.make(mode, list(names), {"beginner": beginner}, seed=3)
    for k, v in rules.items():
        setattr(m.rules, k, v)
    return m


def throw(m, *fields):
    """Kasta och ge publikens ljud för varje pil."""
    out = []
    for f in fields:
        before = m.state()
        assert m.add(f"p{sum(map(len, m.turns))}", f)
        out.append(lagen.on_hit(m, before, m.state()))
    return out


def turn(m, *fields):
    out = throw(m, *fields)
    m.end_turn()
    return out


def test_erovra_steal_beats_claim_and_bomb():
    m = game("erovra")
    assert turn(m, "S20", "T5", "S20") == ["nice", "nice_big", "clap_small"]
    assert throw(m, "T20", "BULL", "S20") == ["steal", "bomb", "clap_small"]


def test_erovra_last_field_is_the_match():
    m = game("erovra")
    for n in (20, 1, 18), (4, 13, 6), (10, 15, 2):
        turn(m, *[f"S{k}" for k in n])
        turn(m, "MISS", "MISS", "MISS")
    throw(m, "S17")
    assert lagen.stake(m, m.state()) == 0.95
    assert throw(m, "S20", "MISS") == ["clap_small", "groan_big"]


def test_derby_teases_and_steals():
    fields = {"7": 0, "9": 1, "3": "bromsa", "4": "sno"}
    m = game("derby", fields=fields, length=10)
    assert turn(m, "T7", "S7", "S15") == ["nice_big", "nice", "hum"]
    assert throw(m, "S3", "S4", "S7") == ["tease", "steal", "ouch"]  # sist: gav bort ett steg
    m = game("derby", fields=fields, length=10)
    turn(m, "T7", "T7", "S7")
    assert lagen.stake(m, m.state()) == 0.5 and throw(m, "D3") == ["steal"]


def test_killer_hits_hurt():
    m = game("killer", numbers=[7, 9], lives=2)
    assert throw(m, "D7", "D9") == ["cheer", "steal"]
    assert lagen.stake(m, m.state()) == 0.85
    assert throw(m, "S9") == ["groan"]  # sista pilen, och segern var en dubbel bort


def test_tornet_collapse():
    m = game("tornet")
    turn(m, "T20", "T20", "S20")
    turn(m, "MISS", "MISS", "MISS")
    assert throw(m, "S20", "T20") == ["nice", "ouch"]
    m = game("tornet", beginner=True)
    turn(m, "T20", "T20", "S20")
    turn(m, "MISS", "MISS", "MISS")
    assert throw(m, "T20") == ["groan_big"]  # nybörjare blir inte utskrattade


def test_ormar_snake_and_ladder():
    m = game("ormar", jumps={"1": 12, "14": 5})
    assert throw(m, "S1", "D1") == ["cheer_big", "ouch"]


def test_limbo_low_is_good():
    m = game("limbo")
    assert turn(m, "S1", "S5", "S2") == ["nice", "nice", "cheer"]
    assert throw(m, "S20") == ["ouch"]
    m = game("limbo")
    throw(m, "S20", "S20")
    assert lagen.stake(m, m.state()) == 0.75


def test_trerad_block():
    m = game("trerad", numbers=[1, 2, 3, 4, 5, 6, 7, 8])  # rad ett är 1, 2 och 3
    assert turn(m, "S1", "S2", "S20") == ["nice", "cheer", "groan_big"]
    assert throw(m, "S3") == ["steal"]


def test_clock_builds_up():
    m = game("clock", names="A")
    assert throw(m, "S1", "S2", "S3") == ["nice"] * 3 and lagen.row(m, m.state()) == 3
    m = game("clock", names="A")
    throw(m, "S1", "S20")
    assert lagen.row(m, m.state()) == 0


def test_beginner_gets_comfort():
    m = game("cricket", beginner=True)
    throw(m, "S1", "S2", "S3")
    assert lagen.on_total(m, m.state()) == "cheer_on"
    m = game("cricket")
    throw(m, "S1", "S2", "S3")
    assert lagen.on_total(m, m.state()) == ""


def test_bot_is_the_villain():
    assert publik.about_bot("steal") == "groan" and publik.about_bot("ouch") == "laugh" and publik.about_bot("oh") == "oh"


def play_out(mode, level, seed, beginner=False):
    m, rng, heard, stakes, spent = game(mode, "ABC", beginner), random.Random(seed), [], [], []
    for _ in range(600):
        s = m.state()
        if s.result:
            break
        if s.full:
            m.end_turn()
            continue
        t = time.perf_counter()
        stakes.append(lagen.stake(m, s))
        spent.append(time.perf_counter() - t)
        d = dator.throw(m, s, level, STANDARD, rng)
        assert m.add(f"q{len(heard)}", d["field"], d["mm"], d["lean"])
        after = m.state()
        heard.append((d["field"], lagen.on_hit(m, s, after)))
    return heard, stakes, spent


@pytest.mark.parametrize("mode", [m for m in lagen.MODES if m != "zombie"])
def test_whole_matches(mode):
    for seed, beginner in ((1, False), (2, True)):
        heard, stakes, spent = play_out(mode, "motionar", seed, beginner)
        for field, sound in heard:
            assert sound in lagen_sounds
            assert field != "MISS" or sound in ("oh", "groan", "groan_big", "ouch", "win_match")  # någon annan kan vinna på missen
        assert sum(spent) / len(spent) < 0.02
        assert all(0 <= x <= 1 for x in stakes)


lagen_sounds = {"hum", "nod", "nice", "nice_big", "cheer", "cheer_big", "steal", "tease", "bomb", "ouch", "oh", "groan", "groan_big", "hush", "clap_small", "win_match"}
