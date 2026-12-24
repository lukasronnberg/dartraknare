"""Pilar utanför poängen: rundan ska alltid avslutas, och tavlan får se lite annorlunda ut efteråt."""

import numpy as np
import pytest

from dartraknare import tracker as tracker_module
from dartraknare.calibration import calibrate
from dartraknare.darts import Dart
from dartraknare.tracker import Tracker
from real import hand, moved, noisy, pasted, turn

FRAMES, FIELDS = turn("154516")
EMPTY, ONE, TWO, THREE = FRAMES
CAL = calibrate(EMPTY)


def outside(img, mm):
    """Första pilen en gång till, men med spetsen i väggen vid `mm`."""
    tip = CAL.image_points([[-89.3, -62.6]])[0]
    return pasted(img, EMPTY, ONE, CAL.image_points([mm])[0] - tip)


def ring(img, deg=0.45):
    """Sifferringen och tavlans kant har hamnat lite snett."""
    return moved(CAL, img, 178, 235, deg)


@pytest.fixture
def feed():
    rng = np.random.default_rng(7)
    tracker = Tracker(CAL, EMPTY)

    def run(img, n=90):
        return [e[0] for e in (tracker.update(noisy(img, rng)) for _ in range(n)) if e]

    run(EMPTY, 15)
    return run


def test_only_darts_in_the_wall_still_end_the_turn(feed):
    first = outside(EMPTY, (-260, 0))
    second = outside(first, (-235, 110))
    assert feed(first) == ["unknown"] and feed(second) == ["unknown"]
    assert feed(first) == []  # en pil kvar
    assert feed(EMPTY) == ["cleared"] and feed(EMPTY) == []
    assert feed(ONE, 20) == ["dart"]


def test_wall_and_board_darts_pulled_one_at_a_time(feed):
    wall = outside(ONE, (-260, 0))
    assert feed(ONE, 20) == ["dart"] and feed(wall) == ["unknown"]
    assert feed(outside(EMPTY, (-260, 0))) == []  # tavlans pil ut, väggens sitter kvar
    assert feed(EMPTY) == ["cleared"] and feed(EMPTY) == []


@pytest.mark.parametrize("wall", [False, True])
def test_a_board_that_ends_up_slightly_different_is_still_empty(feed, wall):
    darts = outside(TWO, (-260, 0)) if wall else TWO
    feed(ONE, 20), feed(TWO, 20)
    if wall:
        feed(darts)
    assert feed(ring(EMPTY)) == ["cleared"] and feed(ring(EMPTY)) == []
    assert feed(ring(ONE), 20) == ["dart"]  # nästa pil läses mot den nya tomma tavlan
    assert feed(ring(EMPTY)) == ["cleared"]


def test_moved_ring_and_darts_pulled_one_at_a_time(feed):
    for img in (ONE, TWO, THREE):
        assert feed(img, 20) == ["dart"]
    assert feed(ring(TWO)) == [] and feed(ring(ONE)) == []
    assert feed(ring(EMPTY)) == ["cleared"]


def test_darts_left_in_a_moved_board_do_not_end_the_turn(feed):
    feed(ONE, 20), feed(TWO, 20)
    assert feed(ring(TWO), 300) in ([], ["unknown"])  # knuffen kan räknas som en studs, men rundan går vidare
    one_left = pasted(ring(EMPTY), ONE, TWO, (0, 0))
    assert feed(one_left, 300) == []
    wall = outside(ring(EMPTY), (-260, 0))
    assert "cleared" not in feed(wall, 300)


def test_hand_or_shadow_does_not_end_the_turn(feed):
    feed(ONE, 20), feed(TWO, 20)
    for x in (500, 900, 1200):
        assert "cleared" not in feed(hand(TWO, x), 200)
    shadow = TWO.copy()
    shadow[:, :800] = (shadow[:, :800] * 0.7).astype(np.uint8)
    assert "cleared" not in feed(shadow, 200)
    assert feed((TWO * 0.8).astype(np.uint8), 200) == []


def test_ring_knocked_by_a_bouncing_dart_does_not_end_the_turn(feed):
    """Pilen studsar ut: den räknas, men spelaren har pilar kvar."""
    assert feed(ring(EMPTY), 200) == ["unknown"]
    assert feed(ring(EMPTY, -0.45), 200) == ["unknown"]
    assert feed(ring(ONE, -0.45), 20) == ["dart"]
    assert feed(ring(EMPTY, -0.45)) == ["cleared"]


def test_unsure_miss_is_counted_without_a_position(monkeypatch):
    """En miss där spetsen är osäker räknas direkt, men utan påhittad träffpunkt."""
    wall = outside(EMPTY, (-260, 0))
    for sure, kind in ((0.9, "dart"), (0.3, "unknown")):
        found = Dart("MISS", (-200.0, 0.0), tuple(CAL.image_points([[-200, 0]])[0]), (400.0, 550.0), 0.0, 90.0, sure=sure)
        monkeypatch.setattr(tracker_module, "find_in_crop", lambda *a: found)
        t, rng = Tracker(CAL, EMPTY), np.random.default_rng(8)
        events = [e for img in [EMPTY] * 15 + [wall] * 10 if (e := t.update(noisy(img, rng)))]
        assert [e[0] for e in events] == [kind]
