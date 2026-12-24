"""Hittar darttavlan i en bild och mäter om bilden duger för igenkänning."""

from dataclasses import dataclass

import cv2
import numpy as np

# Mått i mm från bulls mitt (standardtavla).
R_DOUBLE_OUT = 170.0
R_DOUBLE_IN = 162.0
R_TREBLE_OUT = 107.0
R_TREBLE_IN = 99.0
DETECT_SIZE = 1000  # längsta sida vid detektering


@dataclass
class Board:
    """Dubbelringens ytterkant som ellips, i bildens pixlar."""

    cx: float
    cy: float
    major: float  # halvaxlar
    minor: float
    angle: float  # storaxelns riktning i grader
    score: float  # 0-1, hur väl ringarna stämmer

    @property
    def view_angle(self) -> float:
        """Ungefärlig vinkel mellan kameran och rakt framifrån, i grader."""
        return float(np.degrees(np.arccos(np.clip(self.minor / self.major, 0, 1))))

    @property
    def px_per_mm(self) -> float:
        """Upplösning i den sämsta riktningen."""
        return self.minor / R_DOUBLE_OUT

    def points(self, radius_mm: float, n: int = 360) -> np.ndarray:
        t = np.linspace(0, 2 * np.pi, n, endpoint=False)
        k = radius_mm / R_DOUBLE_OUT
        x, y = self.major * k * np.cos(t), self.minor * k * np.sin(t)
        a = np.radians(self.angle)
        return np.stack(
            [self.cx + x * np.cos(a) - y * np.sin(a), self.cy + x * np.sin(a) + y * np.cos(a)], axis=1
        )


def _colour_masks(img):
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    red = cv2.inRange(hsv, (0, 90, 45), (12, 255, 255)) | cv2.inRange(hsv, (165, 90, 45), (180, 255, 255))
    green = cv2.inRange(hsv, (38, 55, 30), (95, 255, 255))
    return red, green


def _sample(mask, pts):
    x = np.round(pts[:, 0]).astype(int)
    y = np.round(pts[:, 1]).astype(int)
    ok = (x >= 0) & (y >= 0) & (x < mask.shape[1]) & (y < mask.shape[0])
    out = np.zeros(len(pts), bool)
    out[ok] = mask[y[ok], x[ok]] > 0
    return out


def _ring_score(board, red, green):
    """Andel av dubbel- och trippelringen som är röd/grön, med krav på växlande färg."""
    def ring(radius, dx=0.0, dy=0.0):
        pts = board.points(radius) + (dx, dy)
        r, g = _sample(red, pts), _sample(green, pts)
        return (r | g).mean() * min(1.0, min(r.mean(), g.mean()) / 0.25)

    # Perspektivet förskjuter de inre ringarna lite, så sök runt ellipsens mitt.
    offsets = np.array([-0.09, -0.06, -0.03, 0, 0.03, 0.06, 0.09]) * board.major
    treble, dx, dy = max((ring((R_TREBLE_IN + R_TREBLE_OUT) / 2, x, y), x, y) for x in offsets for y in offsets)
    # Mellan ringarna ska det vara svart/vitt, annars är det bara en färgad yta.
    pts = board.points(135) + (dx / 2, dy / 2)
    between = (_sample(red, pts) | _sample(green, pts)).mean()
    return float((ring((R_DOUBLE_IN + R_DOUBLE_OUT) / 2) + treble) / 2 * (1 - between))


def find_board(img, min_score=0.45):
    scale = min(1.0, DETECT_SIZE / max(img.shape[:2]))
    small = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else img
    red, green = _colour_masks(small)
    mask = red | green
    best = None
    for k in (3, 7, 11):
        closed = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
        contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        for c in contours:
            if len(c) < 100:
                continue
            hull = cv2.convexHull(c)
            if len(hull) < 5 or min(cv2.boundingRect(c)[2:]) < 80:
                continue
            (cx, cy), (d1, d2), ang = cv2.fitEllipse(hull)
            if min(d1, d2) <= 0 or not np.isfinite([cx, cy, d1, d2, ang]).all():
                continue
            if d1 < d2:
                d1, d2, ang = d2, d1, ang + 90
            if d2 / d1 < 0.4:
                continue
            b = Board(cx, cy, d1 / 2, d2 / 2, ang % 180, 0.0)
            b.score = _ring_score(b, red, green)
            if best is None or b.score > best.score:
                best = b
    if best is None or best.score < min_score:
        return None
    return Board(best.cx / scale, best.cy / scale, best.major / scale, best.minor / scale, best.angle, best.score)


def measure(img, board):
    """Mätvärden för en bild där tavlan är hittad."""
    h, w = img.shape[:2]
    grey = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    mask = np.zeros((h, w), np.uint8)
    cv2.fillPoly(mask, [np.round(board.points(R_DOUBLE_OUT)).astype(np.int32)], 255)
    inside = mask > 0

    vals = grey[inside]
    # Ljus: varje sektor på 36 grader har lika mycket ljust och mörkt fält.
    rings = np.stack([board.points(r, 720) for r in range(116, 156, 4)])
    band = cv2.remap(grey, rings[..., 0].astype(np.float32), rings[..., 1].astype(np.float32), cv2.INTER_LINEAR)
    sectors = [float(np.percentile(q, 80)) for q in np.split(band, 10, axis=1)]
    evenness = min(sectors) / max(max(sectors), 1.0)

    pts = board.points(R_DOUBLE_OUT * 1.02)
    inside_frame = ((pts[:, 0] >= 0) & (pts[:, 1] >= 0) & (pts[:, 0] < w) & (pts[:, 1] < h)).mean()
    return {
        "score": round(board.score, 2),
        "angle": round(board.view_angle, 1),
        "px_per_mm": round(board.px_per_mm, 2),
        "treble_px": round(board.px_per_mm * 8, 1),
        "edge_mm": round(_edge_width(grey, board) / board.px_per_mm, 2),
        "brightness": round(float(np.percentile(vals, 80))),
        "clipped_pct": round(float((vals >= 250).mean() * 100), 1),
        "evenness": round(evenness, 2),
        "inside_pct": round(float(inside_frame * 100)),
    }


def _edge_width(grey, board):
    """Kantbredd i pixlar längs en cirkel mellan bull och trippelringen.

    Cirkeln korsar 20 gränser mellan svart och vitt. Bredden är stegets höjd
    delat med dess brantaste lutning.
    """
    widths = []
    for radius in (60, 75, 130, 145):
        circumference = 2 * np.pi * radius * board.major / R_DOUBLE_OUT
        n = max(360, int(circumference * 2))
        pts = board.points(radius, n).astype(np.float32)
        line = cv2.remap(grey, pts[None, :, 0], pts[None, :, 1], cv2.INTER_LINEAR)[0].astype(float)
        step_px = circumference / n
        grad = np.abs(np.roll(line, -2) - np.roll(line, 2)) / (4 * step_px)
        contrast = np.percentile(line, 85) - np.percentile(line, 15)
        seg = n // 20
        peaks = [grad[i * seg:(i + 1) * seg].max() for i in range(20)]
        steepest = np.median(peaks)
        if steepest > 0:
            widths.append(contrast / steepest)
    return float(np.median(widths)) if widths else 99.0


# (nyckel, namn, enhet, bra, godkänt, högre är bättre, råd)
RULES = [
    ("inside_pct", "Tavlan i bild", "%", 100, 100, True, "Hela tavlan måste synas. Flytta kameran bakåt eller rikta om den."),
    ("px_per_mm", "Upplösning", "px/mm", 2.5, 1.8, True, "Flytta kameran närmare så att tavlan fyller bilden."),
    ("angle", "Vinkel från sidan", "°", 35, 45, False, "Kameran står för snett. Flytta den mer rakt framför tavlan."),
    ("edge_mm", "Kantbredd (skärpa)", "mm", 2.0, 3.0, False, "Bilden är oskarp. Kontrollera fokus, linsen och att stativet står still."),
    ("brightness", "Ljusstyrka", "", 110, 75, True, "För mörkt. Rikta en lampa mot tavlan."),
    ("clipped_pct", "Utfrätt yta", "%", 2, 8, False, "För ljust eller blänk. Flytta lampan eller sänk ljuset."),
    ("evenness", "Jämnt ljus", "", 0.75, 0.55, True, "Ena sidan är mörkare. Flytta lampan mer rakt framför tavlan."),
]


def judge(m):
    rows = []
    for key, name, unit, good, ok, higher, tip in RULES:
        v = m[key]
        level = "good" if (v >= good if higher else v <= good) else "ok" if (v >= ok if higher else v <= ok) else "bad"
        rows.append({"name": name, "value": v, "unit": unit, "level": level, "tip": "" if level == "good" else tip})
    return rows
