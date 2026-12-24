"""Nivå, XP och milstolpar för en profil.

Allt räknas ut ur sparade matcher, siktövningar och träningspass. Inget eget tillstånd.
"""

import json
from datetime import date, datetime, timedelta
from functools import lru_cache

from . import lagen, ovningar, stats
from .calibration import STANDARD
from .ovningar import EXERCISES
from .profiles import key

TITLES = ["Nybörjare", "Pubspelare", "Stammis", "Korpspelare", "Klubbräv", "Dubbelsnickare", "Tonmaskin", "Pubmästare", "Tavlans skräck", "Legend"]
TOP = 50
PARTY = ("erovra", "derby", "tornet", "ormar", "limbo", "trerad")
ROUNDS = ((180, 25), (140, 15), (100, 8), (60, 3))  # rundans summa och XP
DONE, LEG, WIN = 25, 20, 20  # avslutad match, vunnet leg, vinst
SESSION = 20  # genomfört pass, minst 30 pilar
CLEARED, PER_STAGE = 18, 2  # klarad övning, per steg
DRILL, HIT = 10, 1  # hel siktövning, träff i målet
CLICKED = "Pilarna klickades in, så de ger ingen XP."
BROKEN = (KeyError, TypeError, ValueError, IndexError, AttributeError, ZeroDivisionError)


def cost(level):
    """XP från nivån till nästa."""
    return 100 + 40 * (level - 1)


def _camera(ids):
    """Minst hälften av pilarna är avlästa av kameran."""
    return bool(ids) and 2 * sum(not str(i).startswith(("m", "b", "x")) for i in ids) >= len(ids)


def _result(parts=(), marks=(), why=""):
    parts = [{"text": t, "xp": x} for t, x in parts if x]
    return {"total": sum(p["xp"] for p in parts), "parts": parts, "counts": not why, "why": why, "marks": set(marks)}


def _public(r):
    return {"total": r["total"], "parts": [dict(p) for p in r["parts"]], "counts": r["counts"], "why": r["why"]}


def _rejected(ids):
    return _result(why=CLICKED if ids else "Inga kastade pilar.")


# --- matcher


def _x01(match, name, me):
    w = stats.walk(match, name)
    turns = w["turns"]
    ids = [d["id"] for t in turns for d in t["darts"]]
    if not _camera(ids):
        return _rejected(ids)
    darts = sum(t["thrown"] for t in turns)
    legs = [t for t in turns if t["result"] in ("leg", "set", "match")]
    scores = [t["score"] for t in turns if t["result"] != "bust"]
    high = [next((x for low, x in ROUNDS if s >= low), 0) for s in scores]
    marks = [m for m, ok in (
        ("out", legs), ("bnb", any(t["score"] == 26 and t["closed"] and not t["result"] for t in turns)),
        ("ton", any(s >= 100 for s in scores)), ("max", 180 in scores), ("bigout", any(t["score"] >= 100 for t in legs)),
        ("short", any(t["leg_darts"] <= 18 and t["start"] >= 501 for t in legs)),
        ("shanghai", any(_shanghai([d["field"] for d in t["darts"]]) for t in turns)),
    ) if ok]
    won = w["done"] and w["won"] and len(match["names"]) > 1
    if won and match.get("bots"):
        marks.append("bot")
    r = _result([
        (f"{darts} pilar", darts), ("Höga rundor", sum(high)), (f"{len(legs)} vunna leg" if len(legs) > 1 else "Vunnet leg", LEG * len(legs)),
        ("Matchen spelad klart", DONE * w["done"]), ("Vinst", WIN * won),
    ], marks)
    r["darts"] = darts
    return r


def _shanghai(fields):
    """Singel, dubbel och trippel i samma nummer i en runda."""
    return len(fields) == 3 and {f[:1] for f in fields} == {"S", "D", "T"} and len({f[1:] for f in fields}) == 1


def _mode(match, me):
    m = lagen.load(match)
    if m is None:
        return _result(why="Okänt spelläge.")
    # Samma gång som i state(), men vi behöver veta vems rundorna var.
    s = lagen.ModeState([lagen.Player(n, 0) for n in m.names], extra=[m._start(i) for i in range(len(m.names))])
    m._init(s)
    ids = []
    for i, turn in enumerate(m.turns):
        closed = i < len(m.turns) - 1 or m.finished
        who = s.current
        m._play(s, turn, closed)
        if who in me:
            ids += [d["id"] for d in s.turn if d["counted"]]
        if s.result == "match":
            break
        if closed:
            m._advance(s)
    if not _camera(ids):
        return _rejected(ids)
    darts = sum(s.players[i].darts for i in me)
    done = s.result == "match"
    team = 2 if match["mode"] == "trerad" else len(m.names)  # i Tre i rad vinner hela laget
    if getattr(m, "coop", False):
        won = done and s.winner is not None  # alla vann tillsammans
    else:
        won = done and len(m.names) > 1 and any(i % team == s.winner % team for i in me)
    marks = [f"mode:{match['mode']}"] + (["bot"] if won and match.get("bots") and not getattr(m, "coop", False) else [])
    r = _result([(f"{darts} pilar", darts), ("Matchen spelad klart", DONE * done), ("Vinst", WIN * won)], marks)
    r["darts"] = darts
    return r


@lru_cache(4096)
def _match(text, name):
    try:
        match = json.loads(text)
        me = [i for i, n in enumerate(match["names"]) if key(n) == name and i not in match.get("bots", ())]
        if not name or not me:
            return _result(why="Spelaren var inte med.")
        return _mode(match, me) if match.get("mode") else _x01(match, name, me)
    except BROKEN:
        return _result(why="Matchen gick inte att läsa.")


def _of_match(match, name):
    # Cachen går på innehållet, så ett rättat kast slår igenom.
    try:
        return _match(json.dumps(match), key(name))
    except BROKEN:
        return _result(why="Matchen gick inte att läsa.")


def match_xp(match, name):
    return _public(_of_match(match, name))


# --- siktövningar


def _drill(drill):
    try:
        darts, target = drill["darts"], drill["target"]
        ids = [d["id"] for d in darts]
        if not _camera(ids):
            return _rejected(ids)
        hits = sum(d["field"] == target for d in darts)
        full = len(darts) >= drill["count"]
        r = _result([(f"{len(darts)} pilar", len(darts)), ("Träffar i målet", HIT * hits), ("Hela övningen", DRILL * full)])
        r["darts"] = len(darts)
        return r
    except BROKEN:
        return _result(why="Övningen gick inte att läsa.")


def drill_xp(drill):
    return _public(_drill(drill))


# --- träningspass


def passed(block, radii=None):
    """Sant om övningens mål nåddes. Poängen räknas av övningen själv."""
    if block.get("skipped") or block.get("exercise") not in EXERCISES or not block.get("goal") or not block.get("darts"):
        return False
    try:
        if len(block["darts"]) < EXERCISES[block["exercise"]]["count"]:
            return False  # bara hela övningar bedöms
        run, _ = ovningar.play(block["exercise"], block["stage"], block["seed"], block["darts"], radii or STANDARD)
        return run.score >= block["goal"]
    except BROKEN:
        return False


def _session(session):
    try:
        blocks = [b for b in session["blocks"] if b.get("darts")]
        ids = [d["id"] for b in blocks for d in b["darts"]]
        if not _camera(ids):
            return _rejected(ids)
        parts = [(f"{len(ids)} pilar", len(ids))]
        marks = []
        for b in blocks:
            # En övning som mest klickats in kan inte klaras.
            if not _camera([d["id"] for d in b["darts"]]) or not passed(b, session.get("radii")):
                continue
            stage = min(10, max(1, int(b.get("stage") or 1)))
            title = EXERCISES[b["exercise"]]["title"]
            parts.append((f"{title} klarad", CLEARED + PER_STAGE * stage))
        if session.get("phase") == "klart" and len(ids) >= 30:  # inte ett bortklickat pass
            parts.append(("Passet klart", SESSION))
            marks.append("session")
        r = _result(parts, marks)
        r["darts"] = len(ids)
        return r
    except BROKEN:
        return _result(why="Passet gick inte att läsa.")


def training_xp(session):
    return _public(_session(session))


# --- profilen


def _history(store, name):
    """(datum, resultat) för allt som profilen har gjort och som räknas, äldst först."""
    who = key(name)
    if not who:
        return []
    out = []
    for found in (store.matches, store.modes):
        for m in list(found.values()):
            if isinstance(m, dict):
                r = _of_match(m, name)
                if r["counts"]:
                    out.append((str(m.get("date") or ""), r))
    for found, read in ((store.drills, _drill), (store.trainings, _session)):
        for x in list(found.values()):
            if isinstance(x, dict) and key(x.get("name") or "") == who:
                r = read(x)
                if r["counts"]:
                    out.append((str(x.get("date") or ""), r))
    return sorted(out, key=lambda h: h[0])


def _day(text):
    try:
        return datetime.fromisoformat(text).date()
    except ValueError:
        return None


# id, titel, text, märke, antal
BADGES = (
    ("utgang", "Dubbel upp", "Gå ut från ett leg.", "out", 1),
    ("bnb", "Bed and breakfast", "26 poäng på en runda. Alla har bott där.", "bnb", 1),
    ("ton", "Hundralappen", "En runda på minst 100.", "ton", 1),
    ("fest", "Festfixaren", "Spela alla sex partylägena.", "party", len(PARTY)),
    ("pass", "Eget glas bakom baren", "Gör tio träningspass.", "session", 10),
    ("vecka", "Fast bord", "Tre träningspass på en vecka.", "week", 3),
    ("dator", "Människa mot maskin", "Vinn en match mot datorn.", "bot", 1),
    ("shanghai", "Shanghai", "Singel, dubbel och trippel i samma nummer på en runda.", "shanghai", 1),
    ("storfisk", "Storfisken", "Gå ut från 100 eller mer.", "bigout", 1),
    ("max", "Hundraåttio!", "Tre pilar i trippel 20.", "max", 1),
    ("arton", "Sista beställningen kan vänta", "Ta ett leg 501 på högst 18 pilar.", "short", 1),
    ("pilar", "Tiotusen pilar", "Kasta 10 000 pilar.", "darts", 10000),
)


def _badges(history):
    have = {b[0]: (0, None) for b in BADGES}  # hur långt, och när det blev klart
    modes, sessions, darts = set(), [], 0
    for when, r in history:
        marks = r["marks"]
        modes |= {m[5:] for m in marks if m.startswith("mode:") and m[5:] in PARTY}
        darts += r.get("darts", 0)
        if "session" in marks and _day(when):
            sessions.append(_day(when))
        week = sum(0 <= (sessions[-1] - d).days < 7 for d in sessions) if sessions else 0
        now = {"party": len(modes), "session": len(sessions), "week": week, "darts": darts}
        for i, _, _, mark, goal in BADGES:
            n, done = have[i]
            if not done:
                n = max(n, now[mark] if mark in now else int(mark in marks))
                have[i] = (min(n, goal), when if n >= goal else None)
    return [{"id": i, "title": title, "text": text, "done": have[i][1] is not None, "date": have[i][1] or None, "share": round(have[i][0] / goal, 3)} for i, title, text, _, goal in BADGES]


def badges(store, name):
    return _badges(_history(store, name))


def level(store, name):
    history = _history(store, name)
    xp = sum(r["total"] for _, r in history)
    n, into = 1, xp
    while n < TOP and into >= cost(n):
        into -= cost(n)
        n += 1
    title = min(len(TITLES) - 1, n // 5)
    last = title == len(TITLES) - 1
    since = date.today() - timedelta(days=6)
    return {
        "level": n, "title": TITLES[title], "xp": xp, "into": into, "need": cost(n), "share": 1.0 if n == TOP else round(into / cost(n), 3),
        "next_title": None if last else TITLES[title + 1], "next_title_level": None if last else 5 * (title + 1),
        "week": sum(r["total"] for when, r in history if (d := _day(when)) and d >= since), "badges": _badges(history),
    }
