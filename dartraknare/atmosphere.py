"""Hur publiken mår: hur spänt det är och hur den reagerar på varje pil."""

import numpy as np

from .calibration import SECTORS, STANDARD
from .game import checkout


def distance_to(field, mm, radii=STANDARD):
    """Avstånd i mm från pilen till ett fält. None om pilens läge är okänt."""
    if mm is None or field == "MISS":
        return None
    bull, outer, treble_in, treble_out, double_in, double_out = radii
    x, y = mm
    r = float(np.hypot(x, y))
    if field == "BULL":
        return max(0.0, r - bull)
    if field == "25":
        return max(0.0, r - outer, bull - r)
    low, high = {"T": (treble_in, treble_out), "D": (double_in, double_out), "S": (outer, double_in)}[field[0]]
    off = (np.degrees(np.arctan2(x, -y)) - 18 * SECTORS.index(int(field[1:])) + 180) % 360 - 180
    side = r * np.sin(np.radians(min(90, max(0.0, abs(off) - 9))))
    return float(np.hypot(max(0.0, low - r, r - high), side))


def _finishable(player, rules, darts=3):
    return checkout(player.left, darts, rules.double_out) if player.opened else None


def _wins_match(state, rules):
    p = state.players[state.current]
    return p.legs + 1 >= rules.legs and p.sets + 1 >= rules.sets


def tension(state, rules):
    """0 = avslappnat, 1 = alla håller andan."""
    if state.result:
        return 0.0
    p = state.players[state.current]
    used = sum(d["counted"] for d in state.turn)
    route = None if state.full else _finishable(p, rules, 3 - used)
    level = 0.0
    if route:
        level = {1: 0.75, 2: 0.55, 3: 0.35}[len(route)]
        if _wins_match(state, rules):
            level += 0.2
    fields = [d["field"] for d in state.turn if d["counted"]]
    if fields == ["T20", "T20"]:
        level = max(level, 0.85)
    elif fields == ["T20"]:
        level = max(level, 0.3)
    others = [q for i, q in enumerate(state.players) if i != state.current]
    if any(_finishable(q, rules) for q in others):
        level += 0.1  # någon annan står på utgång, så det brådskar
    return round(min(1.0, level), 2)


def _chance(before, rules):
    """Utgången spelaren hade inför pilen, om publiken tror på den. Ger None annars."""
    route = _finishable(before.players[before.current], rules, 3 - sum(d["counted"] for d in before.turn))
    if route and len(route) == 3 and before.players[before.current].left > 120:
        return None  # för långt bort för att någon ska hoppas än
    return route


def _hard(route):
    """En ensam trippel som utgång (vid rakt avslut) är mer en chansning än en chans."""
    return len(route) == 1 and route[0][0] == "T"


def swell(state, rules):
    """Hur starkt publikens "ooooh" ska vara inför nästa pil, 0-1. 0 = bara sorl."""
    if state.result or state.full:
        return 0.0
    turn = [d for d in state.turn if d["counted"]]
    route = _chance(state, rules)
    fields, score = [d["field"] for d in turn], sum(d["points"] for d in turn)
    good = 35 if rules.beginner else 60  # två pilar som lovar en bra runda
    level = 0.0
    if route:
        level = 0.5 if _hard(route) else {1: 0.8, 2: 0.45, 3: 0.2}[len(route)]
        level += 0.2 if _wins_match(state, rules) else 0
    if fields == ["T20", "T20"]:
        level = max(level, 0.95)
    elif len(turn) == 2:
        level = max(level, 0.65 if score >= 100 else 0.5 if score >= good else 0.25)
    elif len(turn) == 1:
        level = max(level, 0.4 if score >= (20 if rules.beginner else 50) else 0)
    return round(min(1.0, level), 2)


LADDER = [None, "clap_small", "clap", "cheer", "cheer_big", "roar"]
STEPS = {False: (45, 60, 90, 140, 180), True: (26, 40, 50, 80, 120)}


def _by_score(score, streak, rules, average=None):
    """Hur glad publiken blir av rundan. Den blir gladare när någon överträffar sig själv."""
    level = sum(score >= limit for limit in STEPS[rules.beginner])
    if level < 4 and (score >= 100 and streak >= 2 or average and score >= 40 and score >= 1.7 * average):
        level += 1
    return LADDER[level]


GOOD = {False: (30, 50), True: (15, 39)}  # mer än så här många poäng är en bra pil, respektive en riktigt bra
OKAY = {False: 16, True: 13}  # från så här många poäng kommer enstaka klappar
STRENGTH = [None, "hum", "nod", "clap_small", "nice", "clap", "nice_big", "cheer", "cheer_big", "roar"]


def _is_good(dart, rules):
    return dart["points"] > GOOD[rules.beginner][0]


def _by_dart(dart, rules):
    """Varje pil hörs: "åh" för en miss, sus för en vanlig, applåd för en bra."""
    good, great = GOOD[rules.beginner]
    if dart["field"] == "MISS":
        return "oh"
    if dart["points"] > great:
        return "nice_big"
    if dart["points"] > good:
        return "nice"
    return "nod" if dart["points"] >= OKAY[rules.beginner] else "hum"


def in_a_row(state, rules):
    """Hur många bra pilar i rad rundan slutar med just nu, 0-3. Publiken trappar upp efter det."""
    n = 0
    for dart in reversed([d for d in state.turn if d["counted"]]):
        if not _is_good(dart, rules):
            break
        n += 1
    return n


def missed(before, after, rules, mm=None, radii=STANDARD):
    """Missade spelaren något publiken väntade på? Ger "oh", "groan", "groan_big" eller None."""
    if after.result == "bust":
        return "groan_big"
    if after.result:
        return None
    used = len(before.turn)
    route = _chance(before, rules)
    if route and len(route) == 1:
        near = distance_to(route[0], mm, radii)
        if _wins_match(before, rules) or (near is not None and near < 8):
            return "groan_big"
        if _hard(route):
            return "oh"
        return "groan_big" if used == 2 else "groan"  # sista chansen i rundan
    if [d["field"] for d in before.turn] == ["T20", "T20"] and after.turn[-1]["field"] != "T20":
        near = distance_to("T20", mm, radii)
        return "groan_big" if near is not None and near < 8 else "groan"
    if route and after.turn[-1]["points"] < 57 and not _finishable(after.players[after.current], rules, 2 - used):
        return "groan" if len(route) == 2 and before.players[before.current].left <= 100 else "oh"  # utgången försvann
    return None


def on_hit(before, after, rules, mm=None, radii=STANDARD, streak=0):
    """Publikens reaktion i samma ögonblick som pilen landar. Varje pil ger någon reaktion.

    En miss ger aldrig applåd eller jubel, även om rundan blev bra.
    """
    if after.result == "match":
        return "win_match"
    if after.result in ("leg", "set"):
        return "win_set" if after.result == "set" else "win_leg"
    miss = missed(before, after, rules, mm, radii)
    if miss:
        return miss
    dart, p = after.turn[-1], before.players[before.current]
    reaction = _by_dart(dart, rules)
    if after.full:
        if not _is_good(dart, rules):
            return reaction  # rundan hyllas i så fall efter utropet
        done = p.darts - sum(d["counted"] for d in before.turn)
        average = 3 * (p.points - before.score) / done if done >= 9 else None
        return max(reaction, _by_score(after.score, streak, rules, average), key=STRENGTH.index)
    if dart["field"] == "T20":
        return "build_big" if [d["field"] for d in before.turn] == ["T20"] else "build"
    left = _finishable(after.players[after.current], rules, 3 - len(after.turn))
    if left and len(left) == 1 and not _hard(left) and reaction in ("hum", "nod"):
        return "hush"
    return reaction


def on_total(state, rules, missed=None, corrected=False):
    """Det som kommer efter callerns utrop: hyllningen av rundan, om sista pilen inte redan gav den.

    Efter en rättning reagerar publiken bara om rättningen gav en vinst.
    """
    if corrected:
        return {"match": "win_match", "set": "win_set", "leg": "win_leg"}.get(state.result)
    if state.result == "bust":
        return "cheer_on" if rules.beginner else None
    if state.result or not state.turn:
        return None
    last, darts = state.turn[-1], sum(d["counted"] for d in state.turn)
    low = darts == 3 and (state.score == 26 or state.score <= 10) and not checkout(state.before, 3, rules.double_out)
    if last["field"] == "MISS":
        return "laugh" if low and not rules.beginner else None  # aldrig applåder efter en miss
    if missed:
        if state.score >= STEPS[rules.beginner][2]:
            return "clap"
        return "cheer_on" if rules.beginner else "clap_small"
    if low and not (rules.beginner and state.score > 10):
        return "cheer_on" if rules.beginner else "laugh"
    if _is_good(last, rules):
        return None
    p = state.players[state.current]
    average = 3 * (p.points - state.score) / (p.darts - darts) if p.darts - darts >= 9 else None
    return min(_by_score(state.score, 0, rules, average), "cheer", key=STRENGTH.index)
