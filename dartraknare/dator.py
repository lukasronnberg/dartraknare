"""Datormotståndaren: väljer sikte som en spelare på sin nivå och sprider kasten som en människa.

Sikte -> drift för rundan + 2D-normalfördelat fel (lite mer i höjdled) -> fält via `score_at`.
All slump kommer från `rng`.
"""

import math

from .calibration import STANDARD, points_for, score_at
from .game import checkout, is_double
from .stats import centre

LEVELS = {
    "nyborjare": {"name": "Nybörjare", "average": 13},
    "motionar": {"name": "Motionär", "average": 20},
    "klubb": {"name": "Klubbspelare", "average": 30},
    "tavling": {"name": "Tävlingsspelare", "average": 45},
    "proffs": {"name": "Proffs", "average": 60},
}
# (snitt, spridning i mm per axel), uppmätt med simulerade 501-leg med dubbel ut.
# Nybörjaren sprider som riktiga hemmaspelare gjorde på samma tavla, cirka 50 mm.
SIGMA = ((13, 50.0), (20, 36.5), (30, 26.5), (45, 18.4), (60, 13.2))
WEAK = 50  # upp till detta snitt siktar man säkert på stora fält
NERVES = 14.0  # minsta spridning i Limbo, mm
PARTY = ("erovra", "derby", "tornet", "ormar", "limbo", "trerad", "zombie")
LEAVES = (32, 40, 16, 24, 36, 20, 8, 28, 12, 4, 38, 34, 30, 26, 22, 18, 14, 10, 6, 2)
SX, SY, DRIFT, GAP, EDGE = 0.92, 1.08, 0.3, 5.0, 255.0

# Utgångarna räknas fram en gång så att inget kast blir långsamt
for _left in range(1, 181):
    for _darts in (1, 2, 3):
        checkout(_left, _darts, True)
        checkout(_left, _darts, False)


def sigma_for(average):
    """Spridning i mm för ett treparssnitt, linjärt mellan tabellvärdena."""
    if average <= SIGMA[0][0]:
        return SIGMA[0][1]
    for (a, s), (b, t) in zip(SIGMA, SIGMA[1:]):
        if average <= b:
            return s + (t - s) * (average - a) / (b - a)
    return SIGMA[-1][1]


# --- sikte


def _legal(field, left, double_out):
    """Falskt om en träff i fältet ger bust."""
    rest = left - points_for(field)
    if not double_out:
        return rest >= 0
    return rest >= 2 or (rest == 0 and is_double(field))


def _x01(match, state, average):
    p, rules = state.players[state.current], match.rules
    left, out, weak = p.left, rules.double_out, average <= WEAK
    darts = max(1, 3 - len(state.turn))
    if not getattr(p, "opened", True):
        return "D20" if _legal("D20", left, out) else "D1"
    scoring = "T19" if average <= 65 else "T20"
    if out:
        if left <= 40 and left % 2 == 0:
            return f"D{left // 2}"
        if left == 50 and not weak:
            return "BULL"
    else:
        if left <= 20:
            return f"S{left}"
        for field in (f"D{left // 2}" if left % 2 == 0 and left <= 40 else None, "25" if left == 25 else None):
            if field:
                return field
    if not weak:
        route = checkout(left, darts, out)
        if route:
            return route[0]
    if left <= 70:
        # Lämna en bra dubbel (rakt ut: ett tal som går att ta med en pil) med en stor singel
        for leave in LEAVES:
            if 1 <= left - leave <= 20:
                return f"S{left - leave}"
        return "S19" if _legal("S19", left, out) else "S1"
    return scoring


def _cricket(match, state, board):
    me = state.current
    marks = [{str(k): v for k, v in p["marks"].items()} for p in board["players"]]
    numbers = sorted(board["numbers"], key=lambda n: (n != 25, n), reverse=True)  # 20..15, sist 25
    others = [i for i in range(len(marks)) if i != me]
    mine = [n for n in numbers if marks[me].get(str(n), 0) < 3 and n not in board.get("closed", ())]
    score = [n for n in numbers if marks[me].get(str(n), 0) >= 3 and any(marks[i].get(str(n), 0) < 3 for i in others)]
    points = [p.get("points", 0) for p in board["players"]]
    cut = getattr(match.rules, "cutthroat", False)
    behind = bool(others) and (points[me] > min(points[i] for i in others) if cut else points[me] <= max(points[i] for i in others))
    if score and (behind or not mine):
        n = score[0]
    else:
        n = (mine or score or numbers)[0]
    return "BULL" if n == 25 else f"T{n}"


def _clock(match, state, board, average):
    targets = board["targets"]
    target = str(targets[min(board["players"][state.current]["pos"], len(targets) - 1)])
    if target in ("25", "BULL"):
        return target
    jump = getattr(match.rules, "jump", False)
    return f"T{target}" if jump and average > WEAK else f"S{target}"


def _killer(state, board, ring="D"):
    me = board["players"][state.current]
    if not me.get("killer"):
        return f"{ring}{me['number']}"
    foes = [p for i, p in enumerate(board["players"]) if i != state.current and not p.get("out")]
    if not foes:
        return f"{ring}{me['number']}"
    # Farligast först: andra killers, sedan den med minst liv
    return f"{ring}{min(foes, key=lambda p: (not p.get('killer'), p['lives']))['number']}"


def _party(match, state, average, rng):
    """Lägets egen taktik, säkrare för svaga. I Erövra väljs bland de nästan lika bra."""
    weak = average <= WEAK
    if match.mode == "erovra" and rng:
        choices = match._choices(state)
        n = rng.choice([n for value, n in choices if value >= choices[0][0] - 1])
        return f"{'S' if weak else 'T'}{n}"
    return match._aim(state, weak) or "BULL"  # inga zombier just nu


def aim_for(match, state, average, rng=None):
    mode = getattr(match, "mode", None) or getattr(match.rules, "mode", None)
    if mode == "cricket":
        return _cricket(match, state, match.board(state))
    if mode == "clock":
        return _clock(match, state, match.board(state), average)
    if mode == "killer":
        return _killer(state, match.board(state), "S" if getattr(match.rules, "whole", False) else "D")
    if mode in PARTY:
        return _party(match, state, average, rng)
    return _x01(match, state, average)


# --- kastet


def _point(field, radii):
    if field == "25":
        return 0.0, -(radii[0] + radii[1]) / 2
    x, y = centre(field, radii)
    return float(x), float(y)


def _drift(match, state, sigma, rng):
    """Samma lilla systematiska fel för rundans pilar."""
    key = (len(getattr(match, "turns", ())), state.current)
    saved = getattr(match, "_drift", None)
    if not state.turn or not saved or saved[0] != key:
        saved = match._drift = (key, rng.gauss(0, DRIFT * sigma * SX), rng.gauss(0, DRIFT * sigma * SY))
    return saved[1:]


def _apart(x, y, others, rng):
    """Flytta isär från sittande pilar och håll kvar inom räckhåll."""
    r = math.hypot(x, y)
    if r > EDGE:
        x, y = x * EDGE / r, y * EDGE / r
    for _ in range(20):
        near = next(((a, b) for a, b in others if math.hypot(x - a, y - b) < GAP + 0.2), None)
        if not near:
            break
        a, b = near
        angle = math.atan2(y - b, x - a) if (x, y) != near else rng.uniform(-math.pi, math.pi)
        angle += rng.uniform(-0.5, 0.5)
        x, y = a + (GAP + 0.4) * math.cos(angle), b + (GAP + 0.4) * math.sin(angle)
    return x, y


def _throw(match, state, average, sigma, radii, rng):
    if getattr(match, "mode", None) == "limbo":
        sigma = max(sigma, NERVES)  # annars klarar de bästa ribban i all evighet
    aim = aim_for(match, state, average, rng)
    if getattr(match, "mode", None) == "ormar" and aim != "S20":
        sigma = min(sigma, max(NERVES, sigma * 0.6))  # skärper sig när en enkel inte duger, annars tar ormarna aldrig slut
    ax, ay = _point(aim, radii)
    dx, dy = _drift(match, state, sigma, rng)
    s = sigma * math.sqrt(1 - DRIFT**2)  # driften räknas in i den totala spridningen
    x, y = ax + dx + rng.gauss(0, s * SX), ay + dy + rng.gauss(0, s * SY)
    x, y = _apart(x, y, [d["mm"] for d in state.turn if d.get("mm")], rng)
    x, y = round(x, 1), round(y, 1)
    return {"field": score_at(x, y, radii), "mm": [x, y], "lean": round(rng.gauss(8, 4), 1), "aim": aim,
            "aim_mm": [round(ax, 1), round(ay, 1)]}


def throw(match, state, level, radii, rng):
    """Ett kast för spelaren i tur. `level` är en nyckel i LEVELS."""
    average = LEVELS[level]["average"]
    return _throw(match, state, average, sigma_for(average), radii or STANDARD, rng)
