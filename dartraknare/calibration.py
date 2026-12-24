"""Exakt koppling mellan bildens pixlar och tavlans millimeter."""

from dataclasses import dataclass

import cv2
import numpy as np

from .board import R_DOUBLE_IN, R_DOUBLE_OUT, R_TREBLE_IN, R_TREBLE_OUT, _colour_masks, find_board

SECTORS = (20, 1, 18, 4, 13, 6, 10, 15, 2, 17, 3, 19, 7, 16, 8, 11, 14, 9, 12, 5)
R_BULL = 6.35
R_OUTER_BULL = 15.9
RINGS = (R_TREBLE_IN, R_TREBLE_OUT, R_DOUBLE_IN, R_DOUBLE_OUT)
STANDARD = (R_BULL, R_OUTER_BULL, *RINGS)


def score_at(x, y, radii=STANDARD):
    """Fältet vid en punkt i mm. x åt höger, y nedåt, 20 rakt upp. Ger t.ex. "T20", "S5", "BULL", "25", "MISS"."""
    bull, outer_bull, treble_in, treble_out, double_in, double_out = radii
    r = np.hypot(x, y)
    if r <= bull:
        return "BULL"
    if r <= outer_bull:
        return "25"
    if r > double_out:
        return "MISS"
    number = SECTORS[int(((np.degrees(np.arctan2(x, -y)) + 9) % 360) // 18)]
    ring = "T" if treble_in <= r <= treble_out else "D" if r >= double_in else "S"
    return f"{ring}{number}"


def points_for(field):
    if field == "BULL":
        return 50
    if field == "25":
        return 25
    if field == "MISS":
        return 0
    return {"S": 1, "D": 2, "T": 3}[field[0]] * int(field[1:])


def margin_at(x, y, radii=STANDARD):
    """Avstånd i mm till närmaste gräns mellan två fält."""
    r = np.hypot(x, y)
    d = min(abs(r - k) for k in radii)
    if radii[1] < r < radii[-1]:
        a = (np.degrees(np.arctan2(x, -y)) + 9) % 18
        d = min(d, r * np.sin(np.radians(min(a, 18 - a))))
    return float(d)


@dataclass
class Calibration:
    to_image: np.ndarray  # mm -> pixlar
    error_mm: float
    size: tuple  # (bredd, höjd)
    radii: tuple = STANDARD  # uppmätta gränser: bull, 25, trippel in/ut, dubbel in/ut

    @property
    def to_board(self):
        return np.linalg.inv(self.to_image)

    def image_points(self, mm):
        return apply(self.to_image, mm)

    def board_points(self, px):
        return apply(self.to_board, px)

    def score(self, mm):
        return score_at(*mm, self.radii)

    def margin(self, mm):
        return margin_at(*mm, self.radii)

    def rotated(self, steps):
        """Vrid sifferringen, `steps` fält medurs."""
        a = np.radians(18 * steps)
        r = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]])
        return Calibration(self.to_image @ r, self.error_mm, self.size, self.radii)

    def view(self):
        """Kamerans plats i tavlans mm (x höger, y nedåt, z in i väggen) och funktionen pixel -> siktlinje.

        Samma antaganden som `normal_direction`. None om brännvidden inte går att räkna ut.
        """
        w, h = self.size
        a, b, t = (np.array([[1, 0, -w / 2], [0, 1, -h / 2], [0, 0, 1.0]]) @ self.to_image).T
        d2 = b[2] ** 2 - a[2] ** 2
        f2 = (a[0] ** 2 + a[1] ** 2 - b[0] ** 2 - b[1] ** 2) / d2 if abs(d2) > 1e-12 else 0
        if not (0.5 * w) ** 2 < f2 < (4 * w) ** 2:
            return None
        k = np.array([1 / np.sqrt(f2), 1 / np.sqrt(f2), 1.0])
        a, b, t = a * k, b * k, t * k
        s = (np.linalg.norm(a) + np.linalg.norm(b)) / 2 * (1 if t[2] > 0 else -1)
        a, b, t = a / s, b / s, t / s
        u, _, v = np.linalg.svd(np.stack([a, b, np.cross(a, b)], axis=1))
        turn = (u @ v).T
        return -turn @ t, lambda p: turn @ (np.array([p[0] - w / 2, p[1] - h / 2, 1.0]) * k)

    def lean(self, tip, along):
        """Pilens lutning i höjdled i grader, plus när fenan pekar uppåt. `along` är en punkt längre bak på pilen.

        En kamera ser inte hur pilen lutar i sidled, så den antas peka rakt ut från tavlan.
        """
        view = self.view()
        if view is None:
            return None
        camera, ray = view
        normal = np.cross(ray(tip), ray(along))  # pilen ligger i planet genom kameran och strecket i bilden
        if abs(normal[1]) < 0.35 * np.linalg.norm(normal):
            return None  # strecket är nästan lodrätt i bilden, och då betyder sidledes för mycket
        # Pilens riktning (0, y, -1) i planet: normal . riktning = 0
        up = -normal[2] / normal[1]
        return round(float(np.degrees(np.arctan(up))), 1)

    def normal_direction(self, px):
        """Riktningen i bilden som en pil pekar ut från tavlan, från spets mot fena.

        Antar kvadratiska pixlar och optisk mitt i bildens mitt.
        """
        w, h = self.size
        c = np.array([[1, 0, -w / 2], [0, 1, -h / 2], [0, 0, 1.0]])
        a, b, t = (c @ self.to_image).T
        denom = a[2] * b[2]
        f2 = -(a[0] * b[0] + a[1] * b[1]) / denom if abs(denom) > 1e-12 else 0
        d2 = b[2] ** 2 - a[2] ** 2
        g2 = (a[0] ** 2 + a[1] ** 2 - b[0] ** 2 - b[1] ** 2) / d2 if abs(d2) > 1e-12 else 0
        f = next((np.sqrt(v) for v in (g2, f2) if (0.5 * w) ** 2 < v < (4 * w) ** 2), 1.1 * w)
        k = np.array([1 / f, 1 / f, 1.0])
        r1, r2, t = a * k, b * k, t * k
        s = (np.linalg.norm(r1) + np.linalg.norm(r2)) / 2
        n = np.cross(r1 / s, r2 / s)
        t = t / s
        if t[2] < 0:
            t, n = -t, n
        if n @ t > 0:  # ska peka mot kameran
            n = -n
        p = np.array([(px[0] - w / 2) / f, (px[1] - h / 2) / f, 1.0]) * t[2]
        q = p + n * 100
        d = np.array([q[0] / q[2] - p[0] / p[2], q[1] / q[2] - p[1] / p[2]]) * f
        return d / max(np.linalg.norm(d), 1e-9), float(np.linalg.norm(d) / 100), f


def apply(m, pts):
    return cv2.perspectiveTransform(np.asarray(pts, np.float64).reshape(-1, 1, 2), m).reshape(-1, 2)


def _crossings(profile, positions, rising_only=False):
    """Subpixelläge för starkaste kanten i varje rad."""
    g = np.abs(np.diff(profile, axis=1))
    i = g.argmax(axis=1)
    rows = np.arange(len(g))
    strength = g[rows, i]
    lo, hi = np.clip(i - 1, 0, None), np.clip(i + 1, None, g.shape[1] - 1)
    a, b, c = g[rows, lo], strength, g[rows, hi]
    den = a - 2 * b + c
    off = np.where(np.abs(den) > 1e-6, 0.5 * (a - c) / np.where(den == 0, 1, den), 0)
    step = positions[1] - positions[0]
    return positions[0] + (i + 0.5 + np.clip(off, -1, 1)) * step, strength


def _observe(channels, m, span):
    """Mät var ringar och sektorgränser ligger. Ger bildpunkter och vad de ska motsvara."""
    colour, grey = channels
    pts, kind, target = [], [], []

    def read(img, mm):
        p = apply(m, mm.reshape(-1, 2)).astype(np.float32).reshape(mm.shape)
        return cv2.remap(img, p[..., 0], p[..., 1], cv2.INTER_LINEAR).astype(np.float64)

    offs = np.arange(-span, span + 0.01, 0.25)
    # Ringar: färgmättnaden byter vid ringkanten. Undvik trådarna mellan sektorerna.
    ang = np.radians([18 * s + d for s in range(20) for d in (-6, -4, -2, 0, 2, 4, 6)])
    for r in RINGS:
        rad = r + offs[None, :]
        mm = np.stack([rad * np.sin(ang)[:, None], -rad * np.cos(ang)[:, None]], axis=-1)
        pos, strength = _crossings(read(colour, mm), offs)
        ok = strength > 0.4 * np.median(strength)
        rr = r + pos[ok]
        pts.append(np.stack([rr * np.sin(ang[ok]), -rr * np.cos(ang[ok])], axis=1))
        kind += [0] * ok.sum()
        target += [r] * ok.sum()
    # Sektorgränser: svart mot vitt.
    base = np.radians(np.arange(20) * 18 + 9)
    for r in (50, 65, 80, 92, 114, 128, 142, 155):
        a = base[:, None] + offs[None, :] / r
        mm = np.stack([r * np.sin(a), -r * np.cos(a)], axis=-1)
        prof = cv2.GaussianBlur(read(grey, mm), (9, 1), 0)
        pos, strength = _crossings(prof, offs)
        ok = strength > 0.4 * np.median(strength)
        aa = base[ok] + pos[ok] / r
        pts.append(np.stack([r * np.sin(aa), -r * np.cos(aa)], axis=1))
        kind += [1] * ok.sum()
        target += list(base[ok])
    return apply(m, np.concatenate(pts)), np.array(kind), np.array(target)


def _residuals(inv, img_pts, kind, target):
    p = apply(inv, img_pts)
    r = np.hypot(p[:, 0], p[:, 1])
    radial = r - target
    # avstånd i mm till sektorgränsens stråle
    side = p[:, 0] * np.cos(target) + p[:, 1] * np.sin(target)
    return np.where(kind == 0, radial, side)


def _fit(inv, img_pts, kind, target):
    # Räkna i normaliserade pixlar för stabil lösning.
    mean, sc = img_pts.mean(0), img_pts.std()
    norm = np.array([[1 / sc, 0, -mean[0] / sc], [0, 1 / sc, -mean[1] / sc], [0, 0, 1]])
    q = apply(norm, img_pts)
    h = inv @ np.linalg.inv(norm)
    h = h / h[2, 2]
    for _ in range(12):
        res = _residuals(h, q, kind, target)
        scale = 1.4826 * np.median(np.abs(res)) + 0.05
        w = np.minimum(1, 1.5 * scale / np.maximum(np.abs(res), 1e-9))
        w[np.abs(res) > 5 * scale] = 0
        jac = np.empty((len(q), 8))
        for i in range(8):
            e = 1e-5 * max(1, abs(h.flat[i]))
            hh = h.copy()
            hh.flat[i] += e
            jac[:, i] = (_residuals(hh, q, kind, target) - res) / e
        sw = np.sqrt(w)[:, None]
        step = np.linalg.lstsq(jac * sw, -res * sw[:, 0], rcond=None)[0]
        h.flat[:8] += step
        if np.abs(step).max() < 1e-7:
            break
    res = _residuals(h, q, kind, target)
    return h @ norm, res


def calibrate(img, max_error=1.5):
    """Hittar tavlan och passar in den mot ringar och trådar. None om det inte går."""
    board = find_board(img)
    if board is None:
        return None
    a = np.radians(board.angle)
    k = 1 / R_DOUBLE_OUT
    rot = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
    m2 = rot @ np.diag([board.major * k, board.minor * k]) @ rot.T
    base = np.array([[*m2[0], board.cx], [*m2[1], board.cy], [0, 0, 1.0]])
    red, green = _colour_masks(img)
    colour = cv2.GaussianBlur(red | green, (0, 0), 1.0)
    # Hitta mittpunkten via bulls: största färgade fläcken nära ellipsens mitt.
    base = _align_centre(base, colour, board)
    base = _align_rotation(base, red, green)
    grey = cv2.GaussianBlur(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (0, 0), 0.8)
    m, res, rings = base, None, {r: r for r in RINGS}
    for span in (7, 5, 3.5, 3, 3):
        pts, kind, target = _observe((colour, grey), m, span)
        if len(pts) < 100:
            return None
        for _ in range(3):
            goal = target.copy()
            for nominal, real in rings.items():
                goal[(kind == 0) & (target == nominal)] = real
            inv, res = _fit(np.linalg.inv(m), pts, kind, goal)
            m = np.linalg.inv(inv)
            # Ringarnas bredd skiljer mellan tavlor, så mät dem. Medelvärdet låses så att skalan inte glider.
            seen = {n: rings[n] + np.median(res[(kind == 0) & (target == n)]) for n in rings}
            drift = np.mean([seen[n] - n for n in rings])
            rings = {n: float(np.clip(v - drift, n - 3, n + 3)) for n, v in seen.items()}
    m = m / m[2, 2]
    err = float(np.sqrt(np.mean(np.clip(np.abs(res), 0, 4) ** 2)))
    if not np.isfinite(err) or err > max_error:
        return None
    return Calibration(m, err, (img.shape[1], img.shape[0]), (*_bull_radii(m, red, colour), *rings.values()))


def _bull_radii(m, red, colour):
    red = cv2.GaussianBlur(red, (0, 0), 1.0)
    out = []
    ang = np.radians(np.arange(0, 360, 5))
    for img, r, span in ((red, R_BULL, 2.5), (colour, R_OUTER_BULL, 3.5)):
        offs = np.arange(-span, span + 0.01, 0.1)
        rad = r + offs[None, :]
        mm = np.stack([rad * np.sin(ang)[:, None], -rad * np.cos(ang)[:, None]], axis=-1)
        p = apply(m, mm.reshape(-1, 2)).astype(np.float32).reshape(mm.shape)
        prof = cv2.remap(img, p[..., 0], p[..., 1], cv2.INTER_LINEAR).astype(np.float64)
        pos, strength = _crossings(prof, offs)
        ok = strength > 0
        out.append(r + float(np.median(pos[ok])) if ok.sum() > 36 else r)
    return out


def _align_centre(m, colour, board):
    """Lägg till perspektiv så att bull hamnar rätt medan dubbelringen ligger kvar."""
    n, _, stats, cent = cv2.connectedComponentsWithStats((colour > 127).astype(np.uint8))
    expected = np.pi * R_OUTER_BULL**2 * board.major * board.minor / R_DOUBLE_OUT**2
    best = None
    for i in range(1, n):
        p = apply(np.linalg.inv(m), cent[i])[0]
        d = np.hypot(*p)
        if d < 25 and 0.35 * expected < stats[i, cv2.CC_STAT_AREA] < 1.8 * expected:
            if best is None or d < best[0]:
                best = (d, p)
    if best is None:
        return m
    # Projektiv avbildning som bevarar enhetscirkeln och flyttar origo till u.
    u = best[1] / R_DOUBLE_OUT
    b = np.hypot(*u)
    if b < 1e-6:
        return m
    g = 1 / np.sqrt(1 - b * b)
    e = u / b
    boost = np.eye(3)
    boost[:2, :2] += (g - 1) * np.outer(e, e)
    boost[:2, 2] = g * u
    boost[2, :2] = g * u
    boost[2, 2] = g
    s = np.diag([R_DOUBLE_OUT, R_DOUBLE_OUT, 1])
    return m @ s @ boost @ np.linalg.inv(s)


def _align_rotation(m, red, green):
    """Vrid så att de röda fälten hamnar på 20, 18 osv. Kameran antas stå högst 18 grader snett."""
    t = np.radians(np.arange(0, 360, 1.0))
    sign = np.where(((np.degrees(t) + 9) // 18).astype(int) % 2 == 0, 1.0, -1.0)
    val = np.zeros(360)
    for r in (103, 166):
        p = np.round(apply(m, np.stack([r * np.sin(t), -r * np.cos(t)], axis=1))).astype(int)
        x, y = np.clip(p[:, 0], 0, red.shape[1] - 1), np.clip(p[:, 1], 0, red.shape[0] - 1)
        val += (red[y, x] > 0).astype(float) - (green[y, x] > 0)
    shifts = np.arange(-17, 19)
    best = max(shifts, key=lambda s: (np.roll(sign, s) * val).sum() - 0.01 * abs(s))
    a = np.radians(best)
    return m @ np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]])
