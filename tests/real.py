"""Riktiga rundor från kasttestet: tom tavla och sedan en, två och tre pilar."""

import json
from pathlib import Path

import cv2
import numpy as np

DATA = Path(__file__).parent / "data"


def turn(name):
    meta = json.loads((DATA / f"{name}.json").read_text())
    x0, y0, x1, y1 = meta["box"]
    frames = []
    for i in range(4):
        full = np.full((meta["size"][1], meta["size"][0], 3), 120, np.uint8)
        full[y0:y1, x0:x1] = cv2.imread(str(DATA / f"{name}-{i}.jpg"))
        frames.append(full)
    return frames, meta["fields"]


def noisy(img, rng):
    return np.clip(img.astype(np.int16) + rng.integers(-3, 4, img.shape, np.int16), 0, 255).astype(np.uint8)


def hand(img, x):
    out = img.copy()
    cv2.ellipse(out, (x, 900), (260, 420), 20, 0, 360, (110, 140, 190), -1)
    return out


def moved(cal, img, inner, outer, deg):
    """Tavlan mellan två radier (mm) vriden några grader, som när en pil knuffar på sifferringen."""
    a = np.radians(deg)
    turn_ = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]])
    warped = cv2.warpPerspective(img, cal.to_image @ turn_ @ np.linalg.inv(cal.to_image), cal.size)
    t = np.linspace(0, 2 * np.pi, 180)
    mask = np.zeros(img.shape[:2], np.uint8)
    for r, value in ((outer, 1), (inner, 0)):
        cv2.fillPoly(mask, [cal.image_points(np.stack([r * np.sin(t), -r * np.cos(t)], 1)).astype(np.int32)], value)
    return np.where(mask[..., None] > 0, warped, img)


def pasted(img, before, after, shift):
    """Pilen som skiljer `after` från `before`, inklistrad i `img` och flyttad `shift` pixlar."""
    mask = (cv2.absdiff(before, after).max(2) > 25).astype(np.uint8)
    mask = cv2.dilate(cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3))), np.ones((5, 5)))
    m = np.float32([[1, 0, shift[0]], [0, 1, shift[1]]])
    size = (img.shape[1], img.shape[0])
    return np.where(cv2.warpAffine(mask, m, size)[..., None] > 0, cv2.warpAffine(after, m, size), img)
