"""Publiken i spellägena: vad nästa pil kan avgöra, och hur salen reagerar på det som hände.

Ljuden: hum och nod (sus), nice, nice_big, cheer, cheer_big, steal (tog något från en motståndare), tease (skadeglatt),
bomb, ouch (olyckan är framme), oh, groan, groan_big, hush (det tätnar), clap_small och win_match.
"""

import copy

from .atmosphere import distance_to
from .calibration import points_for

FIELDS = ["BULL", "25"] + [f"{k}{n}" for k in "SDT" for n in range(1, 21)]
RANKS = ("hum", "nod", "nice", "cheer", "cheer_big")
CALM = ("hum", "nod")


# --- vad står på spel?


def winners(match, s):
    """Fälten som vinner matchen direkt för den som kastar."""
    out = []
    for f in FIELDS:
        t = copy.deepcopy(s)
        match._dart(t, f)
        if match._winner(t) == s.current:
            out.append(f)
    return out


def _others(s):
    return [e for i, e in enumerate(s.extra) if i != s.current and not e.get("out")]


def _killer(m, s):
    if not s.extra[s.current]["killer"]:
        return 0.35
    return 0.65 if any(e["lives"] == 1 for e in _others(s)) else 0.3


def _limbo(m, s):
    room = s.shared["bar"] - s.shared["sum"]
    level = 0 if room > 20 else 0.75 if len(s.turn) == 2 else 0.5
    return level + (0.15 if level and s.extra[s.current]["lives"] == 1 else 0)


def _ormar(m, s):
    pos = s.extra[s.current]["pos"]
    jumps = [m.rules.jumps.get(str(pos + k), 0) - pos - k for k in (1, 2, 3) if str(pos + k) in m.rules.jumps]
    return 0.45 if any(j >= 7 for j in jumps) else 0.3 if any(j < 0 for j in jumps) else 0


def _derby(m, s):
    return 0.5 if any(e["pos"] >= m.rules.length - 3 for e in _others(s)) else 0  # någon måste knuffas tillbaka


def _trerad(m, s):
    return 0.55 if m._open(s.shared["cells"], 1 - s.current % 2) else 0


def _cricket(m, s):
    return 0.4 if sum(3 - v for v in s.extra[s.current]["marks"].values()) <= 3 else 0


STAKES = {"killer": _killer, "limbo": _limbo, "ormar": _ormar, "derby": _derby, "trerad": _trerad, "cricket": _cricket}


def stake(match, s):
    """0-1: hur mycket nästa pil kan avgöra. Styr hur starkt publikens "ooooh" är."""
    if s.result or s.full:
        return 0.0
    if getattr(match, "coop", False):
        return match._stake(s)  # går på klockan, inte bara på pilarna
    key = (len(match.turns), tuple(d["field"] for t in match.turns for d in t), len(s.turn))
    old = getattr(match, "_stake", None)
    if old and old[0] == key:
        return old[1]
    win = {f[0] for f in winners(match, s)}
    level = 0.95 if "S" in win else 0.85 if win & set("D2") else 0.6 if win else 0  # ensam bull eller trippel är mer en chansning
    level = min(1.0, max(level, STAKES.get(match.mode, lambda m, s: 0)(match, s)))
    match._stake = key, level
    return level


def row(match, s):
    """Lyckade pilar i rad som rundan slutar med. Publiken trappar upp efter det."""
    n = 0
    for d in reversed([d for d in s.turn if d["counted"]]):
        if d["rank"] < 2:
            break
        n += 1
    return n


# --- vad hände?


def _lead(count, before, after):
    """Gick kastaren upp i ensam ledning?"""
    alone = lambda s: count(s, s.current) > max(count(s, i) for i in range(len(s.players)) if i != s.current)
    return alone(after) and not alone(before)


def _hit_erovra(m, a, b, d):
    kinds = {x["kind"] for x in b.shared["last"]}
    if "bomb" in kinds:
        return "bomb"
    if "steal" in kinds:  # störst när det svider: ett försvarat fält, eller ett från den som leder
        n = b.shared["last"][0]["field"]
        who = a.shared["owner"][n]
        leads = len(m._mine(a, who)) == max(len(m._mine(a, i)) for i in range(len(a.players))) >= 3
        return "steal" if leads or a.shared["shield"][n] >= 2 else "nice_big"
    count = lambda s, i: len(m._mine(s, i))
    if "claim" in kinds:
        return "cheer" if count(b, b.current) >= 4 and _lead(count, a, b) else "nice_big" if d["rank"] >= 3 else "nice"
    return "clap_small" if "defend" in kinds else "nice" if "damage" in kinds else None


def _hit_derby(m, a, b, d):
    moved = [(i, y["pos"] - x["pos"]) for i, (x, y) in enumerate(zip(a.extra, b.extra)) if y["pos"] != x["pos"]]
    if not moved:
        return None
    i, step = min(moved, key=lambda x: x[1])
    if i != a.current:  # knuffade tillbaka, snodde från eller bromsade någon
        snatched = any(k == a.current for k, _ in moved)
        return "steal" if snatched or a.extra[i]["pos"] >= m.rules.length - 5 else "tease"
    ahead = _lead(lambda s, i: s.extra[i]["pos"], a, b) and b.extra[i]["pos"] >= m.rules.length / 2
    return "cheer" if ahead else "nice_big" if step >= 3 else "nice"


def _hit_killer(m, a, b, d):
    return "steal" if d["rank"] == 3 and a.extra[a.current]["killer"] else None


def _hit_trerad(m, a, b, d):
    blocked = b.shared["last"] in m._open(a.shared["cells"], 1 - a.current % 2)
    return "steal" if b.shared["last"] is not None and blocked else None


def _hit_zombie(m, a, b, d):
    if d["field"] == "BULL" and d["effect"]:
        return "bomb"
    if len(b.shared["bolts"]) > len(a.shared["bolts"]):
        return "cheer"
    if a.shared["picks"] > b.shared["picks"]:  # andrummet: jubel för det som räcker hela natten
        return {4: "cheer", 3: "nice_big", 2: "nice"}.get(d["rank"], "oh")
    if b.extra[a.current]["loot"] > a.extra[a.current]["loot"]:
        return "nice_big"
    if d["effect"].startswith("Pang!"):
        return "cheer"
    if "Jätten" in d["effect"] or d["effect"].startswith("Kritisk!") and "kvar" not in d["effect"]:
        return "cheer_big" if "Jätten" in d["effect"] else "cheer"
    if "I sista stund" in d["effect"] or d["rank"] == 4:
        return "cheer"
    return {"I sista stund!": "cheer", "Jätten är nere!": "cheer_big", "Fältet räddat!": "nice_big", "Knuff!": "clap_small"}.get(d["effect"])


def _hit_limbo(m, a, b, d):
    if b.shared["now"] == "pass":
        return "cheer" if b.shared["sum"] <= 20 else "nice_big"
    value = points_for(d["field"])
    return "nice_big" if value <= 3 and a.shared["bar"] <= 25 else "nice" if value <= 10 else "oh" if value > 20 else None


HITS = {"erovra": _hit_erovra, "derby": _hit_derby, "killer": _hit_killer, "trerad": _hit_trerad, "limbo": _hit_limbo, "zombie": _hit_zombie}


def on_hit(match, before, after):
    """Publikens ljud när pilen landar. En miss ger aldrig applåd eller jubel."""
    if after.result == "match":
        return "win_match"
    d, kind = after.turn[-1], match.rules.beginner
    if d["rank"] == 0 and d["effect"] and d["field"] != "MISS":  # ras, orm, eget liv, ribban
        return "groan_big" if kind else "ouch"
    if match.mode == "limbo" and after.shared["now"] == "fail":
        return "groan_big" if kind else "ouch"
    at_stake = stake(match, before) if len(before.turn) < len(after.turn) or before.current != after.current else 0
    sound = None if d["field"] == "MISS" else HITS.get(match.mode, lambda *a: None)(match, before, after, d)
    if d["field"] == "MISS" or d["rank"] == 0 and sound in (None, "oh"):
        near = distance_to(match._aim(before), d.get("mm")) if d.get("mm") and at_stake else None
        close = after.full or near is not None and near < 8  # sista chansen, eller nära ögat
        if at_stake >= 0.9:
            return "groan_big" if close else "groan"
        if at_stake >= 0.5 and close:
            return "groan"
        if d["field"] == "MISS":
            return "oh"
    sound = sound or RANKS[max(d["rank"], 2 if kind and d["rank"] == 1 else 0)]
    if sound in CALM and stake(match, after) >= 0.8:
        return "hush"
    return sound


def on_total(match, s):
    """Hyllningen efter rundan: "clap", "cheer", "cheer_on" (tröst till nybörjare) eller ""."""
    if s.result or not s.turn:
        return ""
    if match.rules.beginner and s.full and not any(d["rank"] for d in s.turn):
        return "cheer_on"
    return "" if s.turn[-1]["field"] == "MISS" else match._total(s)


def about_bot(sound):
    """Publiken håller på människorna: när datorn lyckas stönar den, och när datorn klantar sig skrattar den."""
    return {"steal": "groan", "bomb": "groan", "ouch": "laugh", "groan_big": "laugh", "cheer_big": "clap", "cheer": "nice", "cheer_on": ""}.get(sound, sound)
