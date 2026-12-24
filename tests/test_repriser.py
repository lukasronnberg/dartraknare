"""Repriserna: nedslaget hittas, klippet går att läsa och inget går sönder."""

import os
import time

import cv2
import numpy as np
import pytest

from dartraknare.calibration import Calibration
from dartraknare.repriser import FPS, KEEP, PRE, Recorder

# Tavlan rakt framifrån: 1,5 pixlar per mm, bull mitt i en 960x720-bild.
CAL = Calibration(np.array([[1.5, 0, 480], [0, 1.5, 360], [0, 0, 1.0]]), 0.1, (960, 720))


def picture(dart):
    img = np.full((720, 960, 3), 60, np.uint8)
    cv2.circle(img, (480, 360), 300, (200, 200, 200), -1)
    if dart:
        cv2.line(img, (500, 250), (560, 330), (0, 0, 255), 12)
    return img


def feed(rec, start, end, impact=1.0, cal=CAL):
    for i in range(round(start * FPS), round(end * FPS)):
        rec.push(picture(i / FPS >= impact - 1e-9), i / FPS, cal)


def wait(rec, dart_id):
    end = time.monotonic() + 4
    while rec.find(dart_id) is None and time.monotonic() < end:
        time.sleep(0.02)
    return rec.find(dart_id)


@pytest.fixture
def rec(tmp_path):
    r = Recorder(tmp_path / "klipp")
    yield r
    r.close()


def test_clip_contains_impact_and_waits_for_later_frames(rec):
    feed(rec, 0, 1.3)  # pilen upptäcks sent i en riktig körning, men här behövs även bilder efter
    began = time.monotonic()
    rec.mark("a-1", 1.3)
    assert time.monotonic() - began < 0.05
    feed(rec, 1.3, 2.2)
    path = wait(rec, "a-1")
    info = rec.clip_info("a-1")
    assert info["url"] == "/klipp/a-1.mp4" and info["fps"] == FPS
    assert info["impact"] == pytest.approx(PRE, abs=0.07)
    video = cv2.VideoCapture(str(path))
    frames = []
    while (got := video.read())[0]:
        frames.append(got[1])
    assert len(frames) == pytest.approx(1.5 * FPS, abs=2)
    h, w = frames[0].shape[:2]
    assert max(w, h) <= 480
    red = [np.count_nonzero((f[..., 2] > 180) & (f[..., 1] < 90)) > 50 for f in frames]
    assert red.index(True) / FPS == pytest.approx(info["impact"], abs=0.07)


def test_late_detection(rec):
    feed(rec, 0, 3.2)
    rec.mark("sen", 3.2)
    assert wait(rec, "sen")
    assert rec.clip_info("sen")["impact"] == pytest.approx(PRE, abs=0.07)


def test_survives_missing_calibration_bad_input_and_shutdown(rec):
    assert not rec.folder.exists()
    rec.push(picture(False), 0, None)
    rec.mark("tom", 0)
    rec.push(np.zeros((4, 4)), 0, CAL)
    rec.push(picture(False), 0, object())
    feed(rec, 0, 1.2)
    feed(rec, 1.2, 1.5, cal=CAL.rotated(2))  # omkalibrerad
    rec.mark("../ute", 1.5)
    rec.mark("b", 1.5)  # inga fler bilder kommer
    rec.close()
    assert rec.find("b") and rec.find("tom") is None and rec.clip_info("../ute") is None
    assert not list(rec.folder.glob("*.tmp.mp4"))


def test_keeps_at_most_sixty(rec):
    rec.folder.mkdir()
    for i in range(KEEP + 3):
        p = rec.folder / f"g{i:02}.mp4"
        p.write_bytes(b"x")
        os.utime(p, (i, i))
    rec._prune()
    assert len(list(rec.folder.glob("*.mp4"))) == KEEP and rec.find("g00") is None
