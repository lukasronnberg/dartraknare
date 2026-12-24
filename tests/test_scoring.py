import cv2
import numpy as np
import pytest

from dartraknare.calibration import SECTORS, calibrate, margin_at, points_for, score_at
from dartraknare.darts import find_dart
from dartraknare.tracker import Tracker
from real import noisy, turn, hand
from test_board import photo

EMPTY = cv2.GaussianBlur(photo(33, distance=880), (0, 0), 0.8)
CAL = calibrate(EMPTY)


def polar(r, clockwise):
    a = np.radians(clockwise)
    return r * np.sin(a), -r * np.cos(a)


def test_scores():
    assert score_at(0, 0) == "BULL" and score_at(10, 0) == "25" and score_at(0, 200) == "MISS"
    assert score_at(0, -103) == "T20" and score_at(0, 166) == "D3" and score_at(130, 0) == "S6"
    for i, n in enumerate(SECTORS):
        assert score_at(*polar(130, 18 * i)) == f"S{n}"
        assert score_at(*polar(130, 18 * i + 8.9)) == f"S{n}"
    assert [points_for(f) for f in ("BULL", "25", "MISS", "T20", "D16", "S5")] == [50, 25, 0, 60, 32, 5]
    assert margin_at(0, -103) == pytest.approx(4)


def test_calibration_finds_true_geometry():
    assert CAL.error_mm < 0.3
    # Tavlans mitt hamnar i bildens mitt i den simulerade kameran.
    assert np.allclose(CAL.image_points([[0, 0]])[0], (960, 720), atol=1.0)
    assert np.allclose(CAL.radii, (6.35, 16, 99, 107, 162, 170), atol=0.6)


@pytest.mark.parametrize("roll", [-12, 0, 12])
def test_twenty_is_up_even_when_tilted(roll):
    m = cv2.getRotationMatrix2D((960, 720), -roll, 1)
    img = cv2.warpAffine(EMPTY, m, (1920, 1440), borderValue=(150, 165, 175))
    img = noisy(img, np.random.default_rng(5))
    x, y = np.subtract(*calibrate(img).image_points([[0, -103], [0, 0]]))
    assert np.degrees(np.arctan2(x, -y)) == pytest.approx(roll, abs=3)


TURNS = {name: turn(name) for name in ("154516", "155815")}


@pytest.mark.parametrize("name", TURNS)
@pytest.mark.parametrize("light", [1.0, 0.8])
def test_real_darts(name, light):
    frames, fields = TURNS[name]
    cal = calibrate(frames[0])
    for before, after, field in zip(frames, frames[1:], fields):
        assert find_dart(before, (after * light).astype(np.uint8), cal).field == field


@pytest.mark.parametrize("name", TURNS)
def test_real_calibration_puts_twenty_on_top(name):
    x, y = np.subtract(*calibrate(TURNS[name][0][0]).image_points([[0, -103], [0, 0]]))
    assert abs(np.degrees(np.arctan2(x, -y))) < 5


def feed(tracker, img, n, rng):
    return [e for e in (tracker.update(noisy(img, rng)) for _ in range(n)) if e]


def test_whole_turn():
    rng = np.random.default_rng(1)
    frames, fields = TURNS["155815"]
    t = Tracker(calibrate(frames[0]), frames[0])
    assert feed(t, frames[0], 15, rng) == []
    for img, field in zip(frames[1:], fields):
        events = feed(t, img, 20, rng)
        assert [(e[0], e[1].field) for e in events] == [("dart", field)]
    # Handen kommer in, pilarna tas en i taget och ingen ny pil registreras.
    for x in (300, 700, 900):
        feed(t, hand(frames[3], x), 1, rng)
    assert feed(t, frames[2], 20, rng) == []
    assert feed(t, frames[1], 20, rng) == []
    assert [e[:2] for e in feed(t, frames[0], 20, rng)] == [("cleared", 3)]
    # Nästa runda fungerar direkt.
    assert feed(t, frames[1], 15, rng)[0][1].field == fields[0]


def test_impact_is_seen_before_the_dart_is_read():
    rng = np.random.default_rng(4)
    frames, _ = TURNS["155815"]
    t = Tracker(calibrate(frames[0]), frames[0])
    feed(t, frames[0], 15, rng)
    assert not t.impact
    assert t.update(noisy(frames[1], rng)) is None and t.impact
    assert t.update(noisy(frames[1], rng)) is None and not t.impact
    feed(t, frames[1], 20, rng)
    t.update(noisy(hand(frames[1], 500), rng))
    assert not t.impact  # en hand är inget kast


def test_exposure_change_is_not_a_dart():
    rng = np.random.default_rng(2)
    frames, fields = TURNS["155815"]
    t = Tracker(calibrate(frames[0]), frames[0])
    assert feed(t, (frames[0] * 0.8).astype(np.uint8), 20, rng) == []
    assert feed(t, (frames[1] * 0.8).astype(np.uint8), 15, rng)[0][1].field == fields[0]


def test_starting_with_darts_in_the_board():
    rng = np.random.default_rng(3)
    frames, fields = TURNS["154516"]
    t = Tracker(calibrate(frames[0]), frames[3])  # startad med tre pilar kvar
    for img in (frames[3], frames[2], frames[1], frames[0]):
        assert feed(t, img, 15, rng) == []
    assert feed(t, frames[1], 15, rng)[0][1].field == fields[0]
