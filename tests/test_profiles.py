import json

import numpy as np
import pytest

from dartraknare import stats
from dartraknare.calibration import STANDARD, Calibration, score_at
from dartraknare.game import Match, Rules, checkout
from dartraknare.play import Game
from dartraknare.profiles import Store
from dartraknare.throw_test import Log

RULES = {"start": 501, "legs": 1, "sets": 1, "double_in": False, "double_out": True}


def make(tmp_path):
    return Game(log=Log(tmp_path / "throws", "spel"), saved=tmp_path / "match.json")


@pytest.fixture
def game(tmp_path):
    g = make(tmp_path)
    g.command("/start", {"names": ["Anna", "Spelare 2"], "rules": RULES})
    return g


def simulate(store, sx, sy, bias, legs=8, double_out=True, seed=3):
    rng = np.random.default_rng(seed)
    for k in range(legs):
        m = Match(["Sim"], Rules(501, 1, 1, False, double_out))
        while not m.finished:
            while not (s := m.state()).full:
                route = checkout(s.players[0].left, 3 - len(s.turn), double_out)
                aim = route[0] if route else "T20"
                p = stats.centre("BULL" if aim == "25" else aim) + rng.normal(0, 1, 2) * (sx, sy) + bias
                m.add(f"{k}-{len(m.turns)}-{len(s.turn)}", score_at(*p), p.tolist())
            m.end_turn()
        store.save(f"{k:03}", m, STANDARD)


def test_names_become_profiles_and_survive_a_restart(game, tmp_path):
    assert [p["name"] for p in game.profile_list()] == ["Anna"]  # platshållaren får ingen
    game.command("/dart", {"field": "T20"})
    game.command("/dart", {"field": "S5"})
    again = make(tmp_path)
    again.command("/dart", {"field": "S1"})
    assert len(again.profiles.matches) == 1  # samma match fortsätter
    assert again.profile("anna")["overview"]["avg"] == 66
    again.command("/end", {})
    assert make(tmp_path).profile("ANNA")["overview"]["darts"] == 3
    game.command("/start", {"names": ["  anna "], "rules": RULES})
    assert game.match.names == ["Anna"] and len(game.profiles.names) == 1


def test_corrections_and_undo_reach_the_profile(game):
    for f in ("T20", "T20", "S20"):
        game.command("/dart", {"field": f})
    assert game.profile("Anna")["overview"]["high"] == 140
    game.command("/correct", {"id": game.match.turns[-1][2]["id"], "field": "T20"})
    assert game.profile("Anna")["overview"]["high"] == 180
    for _ in range(3):
        game.command("/undo", {})
    assert game.profile("Anna")["overview"]["matches"] == 0


def test_removing_a_profile_keeps_the_opponent(tmp_path):
    store = Store(tmp_path)
    m = Match(["A", "B"], Rules())
    m.add("1", "T20"); m.end_turn(); m.add("2", "S1")
    store.add("A"); store.add("B"); store.save("x", m)
    assert store.remove("a") and not store.of("A") and len(store.of("B")) == 1
    assert "A" not in json.loads((tmp_path / "matcher/x.json").read_text())["names"]
    assert store.remove("B") and not Store(tmp_path).matches


def test_reset_keeps_the_name_and_the_opponent(tmp_path):
    store = Store(tmp_path)
    m = Match(["A", "B"], Rules())
    m.add("1", "T20"); m.end_turn(); m.add("2", "S1")
    store.add("A"); store.add("B"); store.save("x", m)
    store.save_drill({"id": "d", "name": "A", "darts": [{"id": "1"}]})
    assert store.remove("a", keep=True)
    fresh = Store(tmp_path)
    assert fresh.names == ["A", "B"] and not fresh.of("A") and not fresh.drills_of("A") and len(fresh.of("B")) == 1


def test_player_in_a_match_cannot_be_removed(game):
    assert game.command("/profile-delete", {"name": "Anna"}) is None
    assert game.command("/profile-reset", {"name": "Anna"}) is None
    game.command("/end", {})
    assert game.command("/profile-delete", {"name": "Anna"}) == {}


@pytest.mark.parametrize("sx, sy, bias", [(9, 12, (0, 0)), (20, 26, (12, 0)), (33, 25, (0, -13))])
def test_spread_is_recovered(tmp_path, sx, sy, bias):
    store = Store(tmp_path)
    store.add("Sim")
    simulate(store, sx, sy, bias)
    p = stats.profile(store, "Sim")
    s = p["spread"]
    assert s["sx"] == pytest.approx(sx, rel=0.15) and s["sy"] == pytest.approx(sy, rel=0.15)
    assert np.allclose(s["bias"], bias, atol=4) and s["sure"] == [bias[0] != 0, bias[1] != 0]
    titles = [i["title"] for i in p["insights"]]
    assert ("Du drar åt höger" in titles) == (bias[0] > 0) and ("Du kastar högt" in titles) == (bias[1] < 0)
    json.dumps(p)


@pytest.mark.parametrize("seed", range(4))
def test_wild_throws_are_not_blamed_on_a_drift(tmp_path, seed):
    store = Store(tmp_path)
    simulate(store, 50, 54, (0, 0), legs=6, double_out=False, seed=seed)
    p = stats.profile(store, "Sim")
    assert p["spread"]["sure"] == [False, False]
    titles = [i["title"] for i in p["insights"]]
    assert "Spridningen är viktigast" in titles and "Rakt sikte" not in titles


def test_fields_agree_with_the_scorer():
    pts = np.random.default_rng(1).uniform(-190, 190, (5000, 2))
    assert [stats.FIELDS[i] for i in stats.field_index(pts)] == [score_at(*p) for p in pts]


def test_plan_matches_hand_calculation():
    p = stats.outcomes([0, 0], [[400, 0], [0, 400]])
    turns, first = stats.plan(p, True, top=40)
    # Från 2 kvar vinner bara D1, en pil utanför ger en ny chans och allt annat är bust.
    chance = max(row[stats.FIELDS.index("D1")] * (1 + row[0] + row[0] ** 2) for row in p)
    assert turns[2] == pytest.approx(1 / chance, rel=1e-3) and first[2] == "D1"
    sharp, aims = stats.plan(stats.outcomes([0, 0], [[1, 0], [0, 1]]), True, top=170)
    assert sharp[40] == pytest.approx(1, abs=0.01) and sharp[170] == pytest.approx(1, abs=0.01) and sharp[169] == pytest.approx(2, abs=0.02)
    assert aims[170] == "T20"


def test_few_darts_give_no_advice(game):
    game.command("/dart", {"field": "T20"})
    p = game.profile("Anna")
    assert p["strategy"] is None and p["spread"]["n"] == 0 and p["insights"] == []


# --- pilens vinkel och siktövning


def camera_image(side=35, high=0, f=2200.0, distance=1100, size=(1920, 1440)):
    """En kalibrering från en påhittad kamera, och funktionen från 3D-punkt till pixel."""
    a, b = np.radians(side), np.radians(high)
    place = distance * np.array([np.sin(a) * np.cos(b), -np.sin(b), -np.cos(a) * np.cos(b)])
    ahead = -place / np.linalg.norm(place)
    right = np.cross([0, 1.0, 0], ahead)
    right /= np.linalg.norm(right)
    turn = np.stack([right, np.cross(ahead, right), ahead])
    k = np.array([[f, 0, size[0] / 2], [0, f, size[1] / 2], [0, 0, 1]])
    m = k @ np.column_stack([turn[:, 0], turn[:, 1], -turn @ place])

    def pixel(p):
        q = k @ turn @ (np.array(p, float) - place)
        return q[:2] / q[2]

    return Calibration(m / m[2, 2], 0.0, size), pixel, place


def test_camera_position_and_lean_are_recovered():
    for high in (0, 12, -10):
        cal, pixel, place = camera_image(high=high)
        assert np.allclose(cal.view()[0], place, atol=1)
        for tip in ([0, 0, 0], [80, -120, 0], [-100, 60, 0]):
            for up in (-20, -5, 0, 8, 25):
                a = np.radians(up)
                tail = np.array(tip) + 70 * np.array([0, -np.sin(a), -np.cos(a)])
                assert cal.lean(pixel(tip), pixel(tail)) == pytest.approx(up, abs=0.2)


def test_sideways_lean_only_disturbs_a_little():
    cal, pixel, _ = camera_image()
    for side in (-8, 8):
        s, a = np.radians(side), np.radians(10)
        tail = 70 * np.array([np.sin(s), -np.sin(a), -np.cos(a)])
        assert cal.lean(pixel([0, 0, 0]), pixel(tail)) == pytest.approx(10, abs=3.5)


def test_drill_counts_saves_and_ends(tmp_path):
    g = make(tmp_path)
    assert g.command("/drill", {"name": "Eva", "target": "S20", "count": 15}) is None
    assert g.command("/drill", {"name": "Eva", "target": "T20", "count": 15}) == {}
    for f in ("T20", "S20", "S5"):
        g.command("/dart", {"field": f})
    d = g.state()["drill"]
    assert (d["n"], d["hit"], d["same"], len(d["turn"])) == (3, 1, 2, 3)
    g._handle(("cleared", 3, None, None))
    assert g.state()["drill"]["turn"] == []
    g.command("/dart", {"field": "T20"})
    g._handle(("cleared", 1, None, None))  # två pilar fastnade aldrig
    assert g.state()["drill"]["n"] == 6
    g._handle(("cleared", 0, None, None))
    assert g.state()["drill"]["n"] == 6
    g.command("/undo", {})
    assert g.state()["drill"]["n"] == 5
    for _ in range(12):
        g.command("/dart", {"field": "T20"})
    d = g.state()["drill"]
    assert d["n"] == 15 and d["done"]
    assert g.command("/profile-delete", {"name": "Eva"}) is None
    assert g.command("/drill-end", {}) == {} and g.state()["drill"] is None
    again = make(tmp_path)
    assert again.profile("Eva")["drills"][0]["n"] == 15
    assert again.command("/profile-delete", {"name": "eva"}) == {} and not make(tmp_path).profiles.drills


def test_camera_feeds_the_drill(tmp_path):
    from real import turn
    from test_play import show

    rng = np.random.default_rng(1)
    g = make(tmp_path)
    g.command("/drill", {"name": "Eva", "target": "T20", "count": 15})
    frames, fields = turn("154516")
    show(g, frames[0], 3, rng)
    for f in frames[1:]:
        show(g, f, 12, rng)
    d = g.state()["drill"]
    assert [x["field"] for x in d["turn"]] == fields and all(x["mm"] and x["lean"] is not None for x in d["turn"])
    show(g, frames[0], 12, rng)
    assert g.state()["drill"]["turn"] == [] and g.state()["drill"]["n"] == 3


def test_known_aim_is_preferred_and_lean_is_judged(tmp_path):
    store, rng = Store(tmp_path), np.random.default_rng(2)
    store.add("Eva")
    pts = stats.centre("T20") + rng.normal(0, 1, (60, 2)) * (45, 50) + (14, 0)
    lean = rng.normal(-12, 12, 60)
    store.save_drill({"id": "1", "date": "2026-12-23T20:00:00", "name": "Eva", "target": "T20", "count": 60, "radii": list(STANDARD),
                      "darts": [{"id": str(i), "field": score_at(*p), "mm": p.tolist(), "lean": float(v)} for i, (p, v) in enumerate(zip(pts, lean))]})
    p = stats.profile(store, "Eva")
    assert p["spread"]["known"] and p["spread"]["sx"] == pytest.approx(45, rel=0.25) and p["strategy"]
    titles = [i["title"] for i in p["insights"]]
    assert "Pilen landar olika varje gång" in titles and "Fenan pekar ofta nedåt" in titles
    json.dumps(p)
