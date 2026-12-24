import cv2
import numpy as np
import pytest

from dartraknare.board import find_board, judge, measure

PX = 4  # px/mm i den platta tavlan
C = 230 * PX


def flat_board():
    img = np.full((2 * C, 2 * C, 3), (150, 165, 175), np.uint8)
    cv2.circle(img, (C, C), 225 * PX, (25, 25, 25), -1)
    yy, xx = np.mgrid[: 2 * C, : 2 * C]
    r = np.hypot(xx - C, yy - C) / PX
    even = (np.floor((np.degrees(np.arctan2(yy - C, xx - C)) + 9) / 18).astype(int) % 2) == 1  # 20 rakt upp är svart
    dark, light, red, green = (30, 30, 30), (170, 205, 215), (45, 40, 190), (70, 120, 30)
    play = r < 170
    img[play & even], img[play & ~even] = dark, light
    ring = ((r > 162) & play) | ((r > 99) & (r < 107))
    img[ring & even], img[ring & ~even] = red, green
    img[r < 16], img[r < 6.35] = green, red
    return img


def photo(angle, distance=900, f=1900, size=(1920, 1440)):
    """Fotar tavlan med en hålkamera som står `angle` grader åt sidan."""
    a = np.radians(angle)
    w, h = size
    k = np.array([[f, 0, w / 2], [0, f, h / 2], [0, 0, 1.0]])
    rot = np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])
    plane = np.column_stack([rot[:, 0], rot[:, 1], [0, 0, distance]])
    to_mm = np.array([[1 / PX, 0, -C / PX], [0, 1 / PX, -C / PX], [0, 0, 1.0]])
    # Halvera först så att nedskalningen inte ger falska skarpa kanter.
    return cv2.warpPerspective(flat_board(), k @ plane @ to_mm, size, flags=cv2.INTER_AREA, borderValue=(150, 165, 175))


@pytest.mark.parametrize("angle", [0, 15, 30, 40])
def test_finds_board_and_angle(angle):
    b = find_board(photo(angle))
    assert b is not None
    assert b.view_angle == pytest.approx(angle, abs=8 if angle == 0 else 5)
    assert b.cx == pytest.approx(960, abs=60) and b.cy == pytest.approx(720, abs=10)


def test_resolution():
    b = find_board(photo(0))
    assert b.px_per_mm == pytest.approx(1900 / 900, rel=0.03)


def test_no_board():
    rng = np.random.default_rng(1)
    assert find_board(rng.integers(0, 255, (1440, 1920, 3), np.uint8)) is None
    plain = np.full((1440, 1920, 3), 120, np.uint8)
    cv2.circle(plain, (900, 700), 400, (40, 40, 200), -1)
    assert find_board(plain) is None


def test_blur_and_light_are_measured():
    img = photo(20)
    sharp = measure(img, find_board(img))
    blurred = cv2.GaussianBlur(img, (0, 0), 5)
    soft = measure(blurred, find_board(blurred))
    assert sharp["edge_mm"] < 2.0 and soft["edge_mm"] > 3.0
    ramp = np.linspace(0.45, 1, img.shape[1])[None, :, None]
    side = (img * ramp).astype(np.uint8)
    assert measure(side, find_board(side))["evenness"] < sharp["evenness"] - 0.1


def test_cropped_board_is_flagged():
    img = photo(0)[:, 700:]
    rows = {r["name"]: r for r in judge(measure(img, find_board(img)))}
    assert rows["Tavlan i bild"]["level"] == "bad"
