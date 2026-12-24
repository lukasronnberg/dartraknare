"""Hittar en ny pil genom att jämföra bilden före och efter kastet."""

from dataclasses import dataclass

import cv2
import numpy as np

from .tip_net import find_tip

STRONG = 24  # skillnad i ljusstyrka som säkert är en förändring
SHARP = 9  # skillnad i skarpa detaljer som är pil och inte skugga
MIN_SURE = 0.05  # hellre en osäker gissning som går att rätta än ingen alls
BOARD_MM = 228  # hela tavlans radie, med sifferringen
DART_MM = 130  # synlig längd på en vanlig pil


@dataclass
class Dart:
    field: str
    mm: tuple  # träffpunkt på tavlan
    px: tuple  # spetsen i bilden
    tail: tuple  # bortre änden i bilden
    margin: float  # mm till närmaste fältgräns
    length: float
    spread: float = 0.0  # nätets osäkerhet i pixlar
    sure: float = 1.0  # hur säkert det är en spets, 0-1
    lean: float | None = None  # grader, plus när fenan pekar uppåt
    axis: tuple | None = None  # riktning från spetsen mot fenan


def region(cal, margin_mm=45, tail_mm=150):
    """Del av bilden där tavlan och pilarna syns, som (x0, y0, x1, y1)."""
    t = np.linspace(0, 2 * np.pi, 60)
    r = cal.radii[-1] + margin_mm
    p = cal.image_points(np.stack([r * np.sin(t), -r * np.cos(t)], axis=1))
    tails = [np.add(q, cal.normal_direction(q)[0] * cal.normal_direction(q)[1] * tail_mm) for q in p]
    p = np.vstack([p, tails])
    w, h = cal.size
    lo, hi = np.floor(p.min(0)).astype(int), np.ceil(p.max(0)).astype(int)
    return max(0, lo[0]), max(0, lo[1]), min(w, hi[0]), min(h, hi[1])


def _matched(before, after):
    """Båda bilderna lätt suddade, med samma exponering och vitbalans."""
    a = cv2.GaussianBlur(before, (3, 3), 0).astype(np.float32)
    b = cv2.GaussianBlur(after, (3, 3), 0).astype(np.float32)
    sa, sb = a[::6, ::6].reshape(-1, 3), b[::6, ::6].reshape(-1, 3)
    for ch in range(3):
        ok = (sa[:, ch] > 30) & (sa[:, ch] < 235) & (sb[:, ch] > 15) & (sb[:, ch] < 245)
        if ok.sum() > 200:
            b[..., ch] /= np.clip(np.median(sb[ok, ch] / sa[ok, ch]), 0.6, 1.6)
    return a, b


def difference(before, after):
    """Skillnad per pixel, okänslig för att kameran ändrar exponering eller vitbalans."""
    a, b = _matched(before, after)
    return np.abs(a - b).max(axis=2)


def unexplained(before, after, slack=2):
    """Skillnad som inte försvinner om något får ha flyttat sig `slack` pixlar.

    En sifferring på sned försvinner då, men en pil blir kvar.
    """
    a, b = _matched(before, after)
    h, w = a.shape[:2]
    # Har hela bilden rört sig, till exempel kameran, får den även flyttas så på delar av en pixel.
    (dx, dy), _ = cv2.phaseCorrelate(cv2.cvtColor(a, cv2.COLOR_BGR2GRAY), cv2.cvtColor(b, cv2.COLOR_BGR2GRAY))
    moves = [(a, b)]
    if 0.2 < np.hypot(dx, dy) < 4:
        move = np.float32([[1, 0, dx], [0, 1, dy]])
        moves.append((cv2.warpAffine(a, move, (w, h), borderMode=cv2.BORDER_REPLICATE), b))

    def nearest(x, y):
        p = cv2.copyMakeBorder(x, slack, slack, slack, slack, cv2.BORDER_REPLICATE)
        steps = range(2 * slack + 1)
        return np.minimum.reduce([cv2.absdiff(p[i:i + h, j:j + w], y).max(axis=2) for i in steps for j in steps])

    # Åt båda håll, så att både det som tillkommit och det som försvunnit räknas.
    d = np.minimum.reduce([np.maximum(nearest(x, y), nearest(y, x)) for x, y in moves])
    # Längst ut i bilden kan det förflyttade ligga utanför, så kanten säger inget.
    d[:slack] = d[-slack:] = 0
    d[:, :slack] = d[:, -slack:] = 0
    return d


def sharpness(before, after):
    """Hur mycket skarpa detaljer har ändrats. Pilen har skarpa kanter, medan dess skugga är suddig."""
    def detail(img):
        f = img.astype(np.float32)
        return f - cv2.GaussianBlur(f, (0, 0), 2)

    # Detaljen ska finnas i den nya bilden. Annars räknas även tavlans egen struktur när skuggan döljer den.
    new = detail(after)
    return cv2.blur(np.minimum(np.abs(new - detail(before)), np.abs(new)).max(axis=2), (5, 5))


def _best_axes(sharp, direction, length, spread=(-70, 110), count=4):
    """Raka streck av pilens längd med mest skärpa, bäst först. Ger vinkel och en punkt på varje linje.

    Fenan pekar oftast mot kameran men kan också hänga eller stå rakt upp.
    """
    small = cv2.resize(np.clip(sharp - SHARP, 0, 20), None, fx=1 / 3, fy=1 / 3, interpolation=cv2.INTER_AREA)
    ys, xs = np.nonzero(small > 1)
    w = small[ys, xs]
    q = np.stack([xs, ys], axis=1).astype(float)
    centre = q.mean(0)
    q -= centre
    base = np.degrees(np.arctan2(direction[1], direction[0]))
    span = max(10, int(length / 3))
    found = []
    for ang in np.arange(base + spread[0], base + spread[1], 2):
        a = np.radians(ang)
        d, n = np.array([np.cos(a), np.sin(a)]), np.array([-np.sin(a), np.cos(a)])
        u, v = q @ d, q @ n
        u0, v0 = u.min(), v.min()
        ui, vi = np.round(u - u0).astype(int), np.round(v - v0).astype(int)
        shape = (vi.max() + 1, ui.max() + 1 + span)
        grid = np.bincount(vi * shape[1] + ui, w, shape[0] * shape[1]).reshape(shape)
        # Kroppen är några rader bred. Begränsa varje ruta så att en ljus fläck inte vinner.
        grid = np.minimum(grid, 20)
        grid[1:-1] = grid[1:-1] + 0.7 * (grid[:-2] + grid[2:])
        c = np.cumsum(grid, axis=1)
        window = c[:, span:] - c[:, :-span]
        i = int(window.argmax())
        row, col = divmod(i, window.shape[1])
        found.append((window.flat[i], a, (centre + d * (u0 + col + span / 2) + n * (v0 + row) + 0.5) * 3 - 0.5))
    found.sort(key=lambda f: -f[0])
    axes = []
    for score, a, p in found:
        if len(axes) == count or score < 0.35 * found[0][0]:
            break
        if all(abs(a - b) > np.radians(12) for b, _ in axes):
            axes.append((a, p))
    return axes


def _strip(img, origin, a, us, half):
    """Bilden längs axeln: en rad per sidläge, en kolumn per steg."""
    vs = np.arange(-half, half + 0.1, 0.5)
    d, n = np.array([np.cos(a), np.sin(a)]), np.array([-np.sin(a), np.cos(a)])
    g = origin + us[None, :, None] * d + vs[:, None, None] * n
    return cv2.remap(img, g[..., 0].astype(np.float32), g[..., 1].astype(np.float32), cv2.INTER_LINEAR), vs


def _segment(profile, us, level, gap):
    """Längsta sammanhängande delen över nivån, med små luckor tillåtna."""
    on = np.flatnonzero(profile > level)
    if len(on) == 0:
        return None
    parts = np.split(on, np.flatnonzero(np.diff(on) > gap) + 1)
    p = max(parts, key=lambda k: k[-1] - k[0])
    return us[p[0]], us[p[-1]]


def _dart_segment(profile, us, expected):
    seg = _segment(profile, us, SHARP, 14)
    if seg is None or seg[1] - seg[0] < 0.8 * expected:
        # Kroppen kan delvis döljas av en annan pil eller ha samma färg som bakgrunden.
        seg = _segment(profile, us, SHARP, 0.3 * expected)
    return seg


def _body_profile(sharp, origin, a, us):
    """Skärpa på den svagaste sidan av axeln. Skuggan viker av åt ena sidan och räknas därför inte."""
    strip, vs = _strip(sharp, origin, a, us, 9)
    left = strip[(vs >= -6) & (vs <= -1)].mean(0)
    right = strip[(vs >= 1) & (vs <= 6)].mean(0)
    return np.convolve(np.minimum(left, right), np.ones(3) / 3, "same"), strip, vs


def find_dart(before, after, cal, box=None):
    """Ny pil i `after` jämfört med `before`. None om ingen pil syns."""
    x0, y0, x1, y1 = box or region(cal)
    return find_in_crop(before[y0:y1, x0:x1], after[y0:y1, x0:x1], cal, (x0, y0))


def locate_axes(before, after, cal, offset=(0, 0)):
    """Skärpebilden och möjliga pilar som (ungefärlig början, riktning mot fenan, bortre änden)."""
    sharp = sharpness(before, after)
    # Behåll bara stora sammanhängande delar, så att trådar och brus försvinner.
    mask = (sharp > SHARP).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(cv2.dilate(mask, np.ones((7, 7), np.uint8)))
    keep = np.isin(labels, 1 + np.flatnonzero(stats[1:, cv2.CC_STAT_AREA] > 700))
    sharp = np.where(keep, sharp, 0).astype(np.float32)
    ys, xs = np.nonzero(sharp > SHARP)
    if len(xs) < 300:
        return sharp, []
    outward, px_per_mm, _ = cal.normal_direction(np.array([np.median(xs), np.median(ys)]) + offset)
    expected = max(60.0, px_per_mm * DART_MM)
    found = (_refine(sharp, a, p, expected) for a, p in _best_axes(sharp, outward, expected))
    return sharp, [f for f in found if f]


def _midline(strip, vs, us, body):
    """Mittlinjen (lutning, sidläge) för det skarpa i remsan."""
    weights = np.clip(strip[:, body] - 0.6 * SHARP, 0, 25)
    total = weights.sum(0)
    ok = total > 40
    if ok.sum() < 15:
        return None
    mid, ub = (weights * vs[:, None]).sum(0)[ok] / total[ok], us[body][ok]
    for _ in range(3):
        k, m = np.polyfit(ub, mid, 1)
        res = np.abs(mid - (k * ub + m))
        good = res < max(0.8, 2 * np.median(res))
        if good.all() or good.sum() < 12:
            break
        ub, mid = ub[good], mid[good]
    return k, m


def _realign(sharp, tip, d):
    """Passar in linjen igen på bara pilkroppen, när spetsen är känd och skuggan kan uteslutas."""
    a, point = np.arctan2(d[1], d[0]), tip
    us = np.arange(0, 75.0)
    for _ in range(3):
        strip, vs = _strip(sharp, point, a, us, 9)
        line = _midline(strip, vs, us, us > 8)
        if line is None or abs(line[1]) > 8 or abs(line[0]) > 0.25:
            return tip, d
        point = point + np.array([-np.sin(a), np.cos(a)]) * line[1]
        a += np.arctan(line[0])
    return point, np.array([np.cos(a), np.sin(a)])


def _refine(sharp, a, origin, expected):
    """Passar in linjen mitt på pilkroppen."""
    us = np.arange(-450, 450.0)
    seg = None
    for step in range(6):
        profile, strip, vs = _body_profile(sharp, origin, a, us)
        seg = _dart_segment(profile, us, expected)
        if seg is None or seg[1] - seg[0] < 0.35 * expected:
            return None
        # Passa in mittlinjen på kroppen, som är rak och smal till skillnad från fenan.
        line = _midline(strip, vs, us, (us > seg[0] + 3) & (us < seg[0] + 0.5 * (seg[1] - seg[0])))
        if line is None:
            break
        origin = origin + np.array([-np.sin(a), np.cos(a)]) * line[1]
        a += np.arctan(line[0])
    # En pil är smal. Skuggor och händer fyller även ytan på båda sidor om axeln.
    inner = us[(us > seg[0] + 10) & (us < seg[0] + 0.4 * (seg[1] - seg[0]))]
    wide, wv = _strip(sharp, origin, a, inner, 20)
    if min((wide[s] > SHARP).mean() for s in (wv < -14, wv > 14)) > 0.5:
        return None
    d = np.array([np.cos(a), np.sin(a)])
    profile, _, _ = _body_profile(sharp, origin, a, us)
    seg = _dart_segment(profile, us, expected)
    if seg is None:
        return None
    return origin + d * seg[0], d, origin + d * seg[1]


def find_in_crop(before, after, cal, offset=(0, 0), nets=None):
    best = None
    sharp, axes = locate_axes(before, after, cal, offset)
    for start, d, tail in axes:
        tip, spread, sure = find_tip(before, after, start, d, nets)
        # Första linjen är nästan alltid rätt, så en annan måste vara klart säkrare.
        if best is None or sure > best[-1] + 0.35:
            best = tip, d, tail, spread, sure
        if best[-1] > 0.65:
            break
    if best is None or best[-1] < MIN_SURE:
        return None
    tip, d, tail, spread, sure = best
    point, d2 = _realign(sharp, tip, d)
    again = find_tip(before, after, point, d2, nets)
    if again[2] > sure - 0.2 and np.hypot(*(again[0] - tip)) < 40:
        (tip, spread, sure), d = again, d2
    length = float((tail - tip) @ d)
    tip, tail = tip + offset, tail + offset
    mm = cal.board_points([tip])[0]
    if np.hypot(*mm) > BOARD_MM:
        return None  # sitter i väggen eller är något annat
    return Dart(cal.score(mm), tuple(np.round(mm, 1).tolist()), tuple(np.round(tip, 1).tolist()),
                tuple(np.round(tail, 1).tolist()), round(cal.margin(mm), 1), length, round(spread, 1), round(sure, 2), cal.lean(tip, tip + 60 * d), tuple(np.round(d, 4).tolist()))


def is_removal(before, after, cal, offset=(0, 0), nets=None):
    """Sant om en pil plockats ut: då syns den tydligare när bilderna byter plats."""
    came, went = find_in_crop(before, after, cal, offset, nets), find_in_crop(after, before, cal, offset, nets)
    return went is not None and (came is None or went.sure > came.sure + 0.1)
