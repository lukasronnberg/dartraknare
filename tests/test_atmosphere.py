import json
import re
from pathlib import Path

import pytest

from dartraknare import atmosphere as a
from dartraknare import caller, crowd, music
from dartraknare.calibration import STANDARD
from dartraknare.game import Match, Rules


def play(turns, names=("A", "B"), **rules):
    """Reaktionerna i sista rundan: en per pil, sedan en efter utropet. Och ställningen efteråt."""
    m, out = Match(list(names), Rules(**rules)), []
    for i, turn in enumerate(turns):
        out = []
        for j, f in enumerate(turn):
            name, mm = f if isinstance(f, tuple) else (f, None)
            before = m.state()
            assert m.add(f"{i}-{j}", name, mm)
            after = m.state()
            miss = a.missed(before, after, m.rules, mm)
            out.append(a.on_hit(before, after, m.rules, mm))
        out.append(a.on_total(m.state(), m.rules, miss))
        if i < len(turns) - 1:
            m.end_turn()
    return out, m


BIG = [["T20", "T20", "T20"], ["S1", "S1", "S1"]] * 2  # A har 141 kvar
NEAR_D12 = (157.0 * -0.588, 157.0 * -0.809)


@pytest.mark.parametrize("turns, reactions", [
    ([["T20", "T20", "T20"]], ["build", "build_big", "roar", None]),
    ([["T20", "T20", "S20"]], ["build", "build_big", "groan", "clap"]),
    ([["T20", "T20", ("S20", (0.0, -94.0))]], ["build", "build_big", "groan_big", "clap"]),
    ([["S20", "S5", "S1"]], ["nod", "hum", "hum", "laugh"]),
    ([["MISS", "S20", "MISS"]], ["oh", "nod", "oh", None]),
    ([["S20", "S20", "S20"]], ["nod", "nod", "nod", "clap"]),
    ([["T20", "S20", "MISS"]], ["build", "nod", "oh", None]),
    ([["T20", "S20", "S20"]], ["build", "nod", "nod", "cheer"]),
    ([["S20", "T20", "T20"]], ["nod", "build", "cheer_big", None]),
    ([["D16", "BULL", "T19"]], ["nice", "nice", "cheer", None]),
    ([["T17", "S1", "T12"]], ["nice_big", "hum", "clap", None]),
    (BIG + [["T20", "T19", "D12"]], ["build", "nice_big", "win_leg", None]),
    (BIG + [["T20", "T19", "MISS"]], ["build", "nice_big", "groan_big", None]),
    (BIG + [["T20", "T19", ("S12", NEAR_D12)]], ["build", "nice_big", "groan_big", "clap"]),
    (BIG + [["T20", "T20", "T20"]], ["build", "build_big", "groan_big", None]),
])
def test_reactions(turns, reactions):
    assert play(turns, legs=3)[0] == reactions


@pytest.mark.parametrize("turns, reactions", [
    ([["S20", "S20", "S12"]], ["nice", "nice", "hum", "cheer"]),  # 52 är bra för en nybörjare
    ([["S12", "S20", "S20"]], ["hum", "nice", "cheer", None]),
    ([["S20", "S5", "S1"]], ["nice", "hum", "hum", "clap_small"]),
    ([["S12", "S13", "S15"]], ["hum", "nod", "nod", "clap"]),
    ([["S15", "S16", "T20"]], ["nod", "nice", "cheer_big", None]),
    ([["MISS", "S1", "S5"]], ["oh", "hum", "hum", "cheer_on"]),
    ([["S1", "S5", "MISS"]], ["hum", "hum", "oh", None]),
    ([["D20", "T3", "S9"]], ["nice_big", "hum", "hum", "cheer"]),
    (BIG + [["T20", "T19", "MISS"]], ["build", "nice_big", "groan_big", None]),
])
def test_beginner_crowd_is_kinder(turns, reactions):
    assert play(turns, legs=3, beginner=True)[0] == reactions


APPLAUSE = {"nod", "nice", "nice_big", "clap", "clap_small", "cheer", "cheer_big", "cheer_on", "roar", "build", "build_big", "whoop"}


def test_a_dart_off_the_board_never_gets_applause():
    for kind in (False, True):
        for first in (["T20", "T20"], ["S20", "S20"], ["S1", "S1"], ["MISS", "MISS"], ["T19", "D20"]):
            for start in ([], BIG):
                hit, after = play(start + [first + ["MISS"]], legs=3, beginner=kind)[0][2:]
                assert hit in ("oh", "groan", "groan_big") and after not in APPLAUSE
        for i in (0, 1):
            turn = ["S20"] * i + ["MISS"]
            assert play([turn], beginner=kind)[0][i] == "oh"


def test_every_dart_gets_a_reaction():
    fields = ["MISS", "25", "BULL"] + [f"{k}{n}" for k in "SDT" for n in range(1, 21)]
    for kind, limit in ((False, 30), (True, 15)):
        for f in fields:
            for before in ([], ["S5"], ["S5", "S5"]):
                out, m = play([before + [f]], beginner=kind)
                reaction, points = out[len(before)], m.state().turn[-1]["points"]
                assert reaction, (f, before)
                assert (reaction in APPLAUSE - {"nod"}) == (points > limit), (f, reaction)


def test_beginners_never_get_less():
    best = lambda out: max((a.STRENGTH.index(x) for x in out[2:] if x in a.STRENGTH), default=0)
    for turn in (["S20"] * 3, ["S5"] * 3, ["T20", "S20", "S5"], ["S18", "S9", "S17"], ["T19", "S1", "T7"]):
        normal, kind = (play([turn], beginner=k)[0] for k in (False, True))
        assert best(kind) >= best(normal)


def test_a_miss_never_gets_a_cheer():
    for kind in (False, True):
        for last in ("MISS", "S20", "S1", "T1", "S5"):
            for turns in ([["T20", "T20", last]], BIG + [["T20", "T19", last]]):
                assert play(turns, legs=3, beginner=kind)[0][2] in ("groan", "groan_big")


def test_losing_the_checkout_gets_a_sigh():
    """Utgången kan försvinna redan innan sista pilen."""
    at_40_or_so = BIG + [["T20", "S1", "MISS"], ["S1"]]  # 80 kvar: T20 D10
    assert play(at_40_or_so + [["S1", "S1"]], legs=3)[0][:2] == ["hum", "groan"]
    for kind in (False, True):
        for _ in range(3):
            out = play(BIG + [["T20", "T19"], ["S1"]] + [["MISS"] * 3], legs=3, beginner=kind)[0]
        assert out[:3] == ["groan", "groan", "groan_big"]  # 24 kvar, tre missar på D12


def test_good_darts_in_a_row():
    row = lambda turns, kind=True: a.in_a_row(play(turns, beginner=kind)[1].state(), Rules(beginner=kind))
    assert [row([["S20"] * n]) for n in (1, 2, 3)] == [1, 2, 3]
    assert row([["S20", "S5"]]) == 0 and row([["S20", "S5", "S20"]]) == 1 and row([["S5", "S20", "S20"]]) == 2
    assert row([["S20"] * 3, ["S20"]]) == 1  # ny runda börjar om
    assert row([["S20"] * 3], False) == 0 and row([["T20", "T19", "D20"]], False) == 3
    assert row([["S20", "S20", "MISS"]]) == 0


def test_beating_your_own_average():
    low = [["S5", "S5", "S5"], ["S1"]] * 3
    assert play([["S20", "S20", "S1"]])[0][3] is None
    assert play(low + [["S20", "S20", "S1"]])[0][3] == "clap_small"


def test_every_win_is_celebrated():
    out = [["T20", "T19", "D12"]]
    assert play(BIG + out, legs=2)[0][2] == "win_leg"
    assert play(BIG + out, legs=1, sets=2)[0][2] == "win_set"
    assert play(BIG + out, legs=1)[0][2] == "win_match"
    # En vinst som kommer av en rättning firas också
    m = play(BIG + [["T20", "T19", "S12"]], legs=1)[1]
    m.correct("4-2", "D12")
    assert a.on_total(m.state(), m.rules, "groan", corrected=True) == "win_match"


def test_swell_grows_with_the_stakes():
    level = lambda turns, **r: (lambda m: a.swell(m.state(), m.rules))(play(turns, **r)[1])
    calm, treble, two = level([["S5", "S5"]]), level([["T20"]]), level([["T20", "T20"]])
    assert level([["S5"]]) == 0 < calm < treble < two <= 1
    assert level([["S20", "S20"]], beginner=True) > level([["S20", "S20"]])
    leg, match = level(BIG + [["T20", "T19"]], legs=3), level(BIG + [["T20", "T19"]], legs=1)
    assert treble < leg < match == 1
    assert level([["T20", "T20", "T20"]]) == 0
    assert a.tension(play([["S20"]])[1].state(), Rules()) == 0


def test_every_reaction_has_a_recipe():
    """En reaktion utan ljud blir tystnad, som när matchvinsten saknades."""
    root = Path(a.__file__).parent
    engine, made = (root / "ljud.js").read_text(), set(crowd.recipes()) | {"murmur"}
    assert set(caller.STAND_IN.values()) <= made | {"allsang"}
    arena = set(caller.STAND_IN)
    mix = dict(re.findall(r"^  (\w+): (\[\[.*\]\]),$", engine, re.M))
    names = {n for n in re.findall(r'"([a-z_]+)"', Path(a.__file__).read_text()) if n in made | set(mix) or n.startswith(("win_", "groan", "cheer"))} | {"aim", "lone"}
    assert {"win_match", "win_set", "win_leg", "roar", "groan_big", "laugh", "hush"} <= names
    for name in names:
        layers = re.findall(r'\["(\w+)"', mix[name]) if name in mix else [name]
        assert layers and set(layers) <= made | arena, name


def test_distance():
    assert a.distance_to("T20", (0, -100)) == 0
    assert a.distance_to("D20", (0, -(STANDARD[5] + 3))) == pytest.approx(3)
    assert a.distance_to("BULL", (0, 0)) == 0
    assert 5 < a.distance_to("T20", (30, -98)) < 20
    assert a.distance_to("T20", None) is None


def test_music(tmp_path):
    music.ensure(tmp_path)
    (tmp_path / "leg" / "Låt ett.mp3").write_bytes(b"x")
    (tmp_path / "leg" / "läsmig.txt").write_text("x")
    s, = music.songs(tmp_path)
    assert (s["title"], s["moment"], s["start"]) == ("Låt ett", "leg", 0)
    assert music.set_start(s["id"], 42, tmp_path) and music.songs(tmp_path)[0]["start"] == 42
    assert music.find(s["id"], tmp_path).name == "Låt ett.mp3"
    assert not music.set_start("nej", 1, tmp_path) and not music.set_start(s["id"], -1, tmp_path) and music.find("../../.env", tmp_path) is None
    json.loads((tmp_path / "val.json").read_text())


def test_crowd_files(tmp_path):
    (tmp_path / "publik").mkdir()
    for n in ("murmur", "murmur_high", "cheer_1", "cheer_2", "cheer_big_1"):
        (tmp_path / "publik" / f"{n}.wav").write_bytes(b"")
    assert caller.crowd_sounds(tmp_path) == {"murmur": ["murmur"], "murmur_high": ["murmur_high"], "cheer": ["cheer_1", "cheer_2"], "cheer_big": ["cheer_big_1"],
                                             "a_cheer": ["cheer_1", "cheer_2"]}  # ersätter arenaklippet som saknas
