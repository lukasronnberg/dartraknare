"""Statistik och strategiråd ur sparade matcher.

Kameran ser var pilen sitter, inte var spelaren siktade. Siktet uppskattas därför: vid en utgång är det
den vanliga vägen ut, annars det av de vanliga poängfälten som bäst förklarar rundans alla pilar.
"""

from functools import lru_cache

import numpy as np

from .calibration import STANDARD
from .game import DOUBLES, Match, Player, State, checkout, is_double
from .profiles import key

SECTORS = [20, 1, 18, 4, 13, 6, 10, 15, 2, 17, 3, 19, 7, 16, 8, 11, 14, 9, 12, 5]
FIELDS = ["MISS", "25", "BULL"] + [f"{k}{n}" for k in "SDT" for n in range(1, 21)]
POINTS = np.array([0, 25, 50] + [k * n for k in (1, 2, 3) for n in range(1, 21)])
DOUBLE = np.array([is_double(f) for f in FIELDS])
AIMS = ["BULL"] + [f"{k}{n}" for k in "TDS" for n in range(20, 0, -1)]
SCORING = {"T20": 0.74, "T19": 0.10, "T18": 0.05, "T17": 0.04, "BULL": 0.07}  # hur vanligt siktet är från början
ENOUGH = 30  # så många pilar med känt läge behövs för spridning och råd
BINS = [(0, 19), (20, 39), (40, 59), (60, 79), (80, 99), (100, 139), (140, 179), (180, 180)]


def centre(field, radii=STANDARD):
    if field == "BULL":
        return np.zeros(2)
    r = {"S": radii[3] + radii[4], "T": radii[2] + radii[3], "D": radii[4] + radii[5]}[field[0]] / 2
    a = np.radians(SECTORS.index(int(field[1:])) * 18)
    return np.array([r * np.sin(a), -r * np.cos(a)])


def field_index(pts, radii=STANDARD):
    """Som calibration.score_at, men för många punkter på en gång. Ger index i FIELDS."""
    x, y = pts[..., 0], pts[..., 1]
    r = np.hypot(x, y)
    n = np.array(SECTORS)[(((np.degrees(np.arctan2(x, -y)) + 369) % 360) // 18).astype(int) % 20]
    ring = np.where((r >= radii[2]) & (r <= radii[3]), 40, np.where(r >= radii[4], 20, 0))
    out = 2 + ring + n
    return np.where(r > radii[5], 0, np.where(r <= radii[0], 2, np.where(r <= radii[1], 1, out)))


# --- från matcher till pilar


def walk(match, name):
    """Spelarens rundor och pilar med läget före varje pil."""
    m = Match.from_json(match)
    r, me = m.rules, [i for i, n in enumerate(m.names) if key(n) == key(name)]
    s = State([Player(n, r.start, opened=not r.double_in) for n in m.names])
    turns, legs, won = [], {}, False
    leg = 0
    for i, turn in enumerate(m.turns):
        closed = i < len(m.turns) - 1 or m.finished
        p = s.players[s.current]
        left, opened, first = p.left, p.opened, legs.get((leg, s.current), 0)
        m._play(s, turn, closed)
        if s.current in me and (turn or closed):
            darts = []
            for j, d in enumerate(x for x in s.turn if x["counted"]):
                darts.append({**d, "left": left, "opened": opened, "nr": j, "rest": 3 - j})
                opened = opened or is_double(d["field"])
                left -= d["points"]
            thrown = len(darts) if s.result in ("leg", "set", "match") or not closed else 3
            turns.append({"darts": darts, "score": s.score, "result": s.result, "thrown": thrown, "closed": closed or s.full,
                          "before": s.before, "nr": first, "leg_darts": p.leg_darts, "double_out": r.double_out, "start": r.start})
        legs[leg, s.current] = first + 1
        if s.result == "match":
            won = s.current in me
        if s.result in ("leg", "set", "match"):
            leg += 1
        if closed and s.result != "match":
            m._advance(s)
    return {"turns": turns, "won": won, "done": s.result == "match", "legs": leg, "rules": r}


def _route(d, double_out):
    return checkout(d["left"], d["rest"], double_out) if d["opened"] and d["left"] > 0 else None


def add_aims(turn, radii):
    """Uppskatta siktet för varje pil i rundan."""
    spread = 2 * 30.0**2
    cost = lambda d, f, prior: (np.sum((np.array(d["mm"]) - centre(f, radii)) ** 2) / spread if d["mm"] else 0) - np.log(prior)
    scoring = []
    for d in turn["darts"]:
        route = _route(d, turn["double_out"])
        d["route"], d["aim"] = route, None
        if route and (len(route) == 1 or route[0][0] in "SD2"):
            d["aim"] = route[0]
        elif route:
            d["aim"] = min(((cost(d, f, p), f) for f, p in {"T20": 0.25, route[0]: 0.7}.items()))[1]
        elif d["opened"]:
            scoring.append(d)
    if any(d["mm"] for d in scoring):
        total = {f: sum(cost(d, f, 1) for d in scoring) - np.log(p) for f, p in SCORING.items()}
        best = min(total, key=total.get)
        for d in scoring:
            d["aim"] = best


# --- spridning


def spread(darts, turns, known=False):
    """Medelfel och spridning i mm runt siktet. x åt höger, y nedåt. `known` när siktet kommer från övningar."""
    aimed = [d for d in darts if d["mm"] and d["aim"] and d["aim"] != "25" and d["aim"][0] in "TDB"]
    if len(aimed) < ENOUGH:
        return {"n": len(aimed), "need": ENOUGH}
    e = np.array([np.array(d["mm"]) - centre(d["aim"], d["radii"]) for d in aimed])
    # Studsar och pilar som slinter ska inte styra hela bilden.
    mid = np.median(e, axis=0)
    dist = np.linalg.norm(e - mid, axis=1)
    e = e[dist <= max(3.5 * np.median(dist), 40)]
    bias, cov = e.mean(axis=0), np.cov(e.T)
    sx, sy = np.sqrt(np.diag(cov))
    pairs = []
    for t in turns:
        g = [d for d in t["darts"] if d["mm"] and d["aim"]]
        pairs += [np.linalg.norm(np.subtract(a["mm"], b["mm"])) for i, a in enumerate(g) for b in g[i + 1 :] if a["aim"] == b["aim"]]
    values, vectors = np.linalg.eigh(cov)
    # Ju större spridning, desto osäkrare är siktet, så då krävs ett tydligare drag.
    return {
        "n": len(aimed), "need": ENOUGH, "known": known, "bias": bias.round(1).tolist(), "cov": cov.round(1).tolist(), "sx": round(float(sx), 1), "sy": round(float(sy), 1),
        "sure": [bool(abs(b) > max(5, 0 if known else 0.25 * s, 2.6 * s / np.sqrt(len(e)))) for b, s in zip(bias, (sx, sy))],
        "half": round(float(np.median(np.linalg.norm(e - bias, axis=1))), 1),
        "group": round(float(np.median(pairs)), 1) if len(pairs) >= 15 else None,
        "axes": np.sqrt(np.maximum(values, 0)).round(1).tolist(), "tilt": round(float(np.degrees(np.arctan2(vectors[1, 1], vectors[0, 1]))), 1),
        "errors": e[-400:].round(1).tolist(),
    }


# --- pilens vinkel

FLAT = 5  # grader som räknas som rakt
LEANS = [(-90, -15), (-15, -5), (-5, 5), (5, 15), (15, 90)]


def leaning(darts):
    """Pilens lutning i höjdled när den sitter i tavlan. Plus betyder att fenan pekar uppåt."""
    use = [d for d in darts if d.get("lean") is not None]
    v = np.array([d["lean"] for d in use])
    if len(v) < ENOUGH:
        return {"n": len(v), "need": ENOUGH}
    q = np.percentile(v, [10, 25, 50, 75, 90])
    out = {
        "n": len(v), "need": ENOUGH, "mid": round(float(q[2]), 1), "sd": round(float((q[3] - q[1]) / 1.35), 1), "ends": q[[0, 4]].round(1).tolist(),
        "bins": [int(((v >= a) & (v < b)).sum()) for a, b in LEANS], "down": round(float((v < -FLAT).mean()), 3), "up": round(float((v > 15).mean()), 3),
        "nth": [round(float(np.median(g)), 1) if len(g := [d["lean"] for d in use if d.get("nr") == i]) >= 10 else None for i in range(3)], "last": v[-60:].tolist(),
    }
    # Träffar de som sitter nära din vanliga vinkel bättre än de som avviker?
    off = [(abs(d["lean"] - q[2]), np.linalg.norm(np.array(d["mm"]) - centre(d["aim"], d["radii"]))) for d in use if d["mm"] and d["aim"] and d["aim"] != "25" and d["aim"][0] in "TDB"]
    if len(off) >= 60:
        off = np.array(off)
        near, far = off[off[:, 0] <= np.median(off[:, 0]), 1], off[off[:, 0] > np.median(off[:, 0]), 1]
        out["near"], out["far"] = round(float(near.mean()), 1), round(float(far.mean()), 1)
        out["matters"] = bool(far.mean() - near.mean() > 2.5 * np.hypot(near.std() / np.sqrt(len(near)), far.std() / np.sqrt(len(far))))
    return out


# --- siktövning


def drill_darts(drill):
    """Övningens pilar i samma form som en matchs, men med känt sikte."""
    return [{**d, "aim": drill["target"], "radii": tuple(drill.get("radii") or STANDARD), "nr": i % 3} for i, d in enumerate(drill["darts"])]


def training_darts(session):
    """Träningspassets pilar per övning. Siktet är känt utom i Utgången, där spelaren väljer väg själv."""
    radii = tuple(session.get("radii") or STANDARD)
    return [[{**d, "radii": radii, "nr": i % 3} for i, d in enumerate(b["darts"])] for b in session["blocks"] if b["exercise"] != "utgang"]


def drill_result(drill):
    darts, target = drill_darts(drill), drill["target"]
    number = target if target == "BULL" else target[1:]
    same = lambda f: f in ("BULL", "25") if target == "BULL" else f[1:] == number and f[0] in "SDT"
    e = np.array([np.array(d["mm"]) - centre(target, d["radii"]) for d in darts if d["mm"]]).reshape(-1, 2)
    lean = [d["lean"] for d in darts if d.get("lean") is not None]
    enough = len(e) >= 6
    mid = np.median(e, axis=0) if enough else None
    return {
        "id": drill["id"], "date": drill["date"], "target": target, "count": drill["count"], "n": len(darts), "seen": len(e),
        "hit": sum(d["field"] == target for d in darts), "same": sum(same(d["field"]) for d in darts),
        "bias": mid.round(1).tolist() if enough else None,
        "half": round(float(np.median(np.linalg.norm(e - mid, axis=1))), 1) if enough else None,
        "off": round(float(np.median(np.linalg.norm(e, axis=1))), 1) if enough else None,
        "lean": round(float(np.median(lean)), 1) if len(lean) >= 6 else None,
        "points": e.round(1).tolist(),
    }


# --- strategi

_rng = np.random.default_rng(501)
_half = _rng.standard_normal((4000, 2))
NOISE = np.concatenate([_half, -_half])


@lru_cache(8)
def _landing(bias, cov):
    w, v = np.linalg.eigh(np.array(cov).reshape(2, 2))
    return NOISE @ (v * np.sqrt(np.maximum(w, 1))).T + np.array(bias)


def outcomes(bias, cov, radii=STANDARD):
    """Sannolikheten för varje fält (kolumn) när man siktar mitt i varje sikte (rad)."""
    land = _landing(tuple(bias), tuple(np.ravel(cov)))
    out = np.zeros((len(AIMS), len(FIELDS)))
    for i, a in enumerate(AIMS):
        out[i] = np.bincount(field_index(centre(a, radii) + land, radii), minlength=len(FIELDS)) / len(land)
    return out


def heat(bias, cov, radii=STANDARD, step=6):
    """Väntad poäng per pil för varje siktpunkt på tavlan."""
    land = _landing(tuple(bias), tuple(np.ravel(cov)))[::8]
    axis = np.arange(-168, 169, step)
    grid = np.stack(np.meshgrid(axis, axis), axis=-1).reshape(-1, 2)
    grid = grid[np.linalg.norm(grid, axis=1) <= 170]
    value = np.concatenate([POINTS[field_index(g[:, None] + land, radii)].mean(axis=1) for g in np.array_split(grid, 12)])
    return grid, value


def plan(p, double_out=True, top=170):
    """Minsta väntade antal rundor för att gå ut från varje poäng, och bästa siktet för rundans första pil.

    En bust för tillbaka till poängen före rundan, så varje poäng löses för sig, nerifrån och upp.
    """
    turns, first = np.full(top + 1, np.inf), [None] * (top + 1)
    lowest = 2 if double_out else 1
    after = np.arange(top + 1)[:, None] - POINTS[None]
    done = (after == 0) & (DOUBLE[None] | (not double_out))
    bust = ~done & (after < lowest)
    index = np.maximum(after, 0)
    for s in range(lowest, top + 1):
        low = max(lowest, s - 120)

        def value(v):
            base = turns.copy()
            base[s] = v
            nxt = 1 + base
            for dart in range(3):
                rows = slice(low, s + 1) if dart < 2 else slice(s, s + 1)
                table = np.where(done[rows], 1.0, np.where(bust[rows], 1 + v, nxt[index[rows]]))
                cost = table @ p.T
                nxt = nxt.copy()
                nxt[rows] = cost.min(axis=1)
            return float(nxt[s]), int(cost[-1].argmin())

        v = 3.0 if s == lowest else float(np.min(turns[lowest:s])) + 1
        for _ in range(40):
            a, b = value(v)[0], value(v + 1)[0]
            slope = min(b - a, 0.999999)
            new = (a - slope * v) / (1 - slope)
            if abs(new - v) < 1e-4 * max(1, v):
                break
            v = new
        turns[s], first[s] = v, AIMS[value(v)[1]]
    return turns, first


def strategy(sp, double_out, radii):
    bias, cov = sp["bias"], sp["cov"]
    p = outcomes(bias, cov, radii)
    score = dict(zip(AIMS, (p @ POINTS).round(2).tolist()))
    grid, value = heat(bias, cov, radii)
    zero, tight = outcomes([0, 0], cov, radii), outcomes(bias, (np.array(cov) * 0.81).tolist(), radii)
    turns, first = plan(p, double_out)
    doubles = [{"field": f, "chance": round(float(p[AIMS.index(f), FIELDS.index(f)]), 4)} for f in ["BULL"] + [f"D{n}" for n in DOUBLES]]
    leaves = [{"left": s, "turns": round(float(turns[s]), 2), "aim": first[s]} for s in ([40, 36, 32, 28, 24, 20, 16, 12, 8] if double_out else [40, 36, 32, 25, 20, 19, 18, 17, 16, 14, 12, 11, 10, 8])]
    routes = [None] * 171
    for s in range(1, 171):
        usual = checkout(s, 3, double_out)
        if first[s]:
            routes[s] = {"aim": first[s], "usual": usual, "turns": round(float(turns[s]), 1)}
    best = max(("T20", "T19", "T18", "T17", "T16", "BULL"), key=score.get)
    return {
        "double_out": double_out, "best": best, "score": {k: score[k] for k in ("T20", "T19", "T18", "T17", "T16", "BULL")},
        "now": round(float((p @ POINTS).max()), 2), "straight": round(float((zero @ POINTS).max()), 2), "tight": round(float((tight @ POINTS).max()), 2),
        "heat": [[int(x), int(y), round(float(v), 1)] for (x, y), v in zip(grid, value)],
        "doubles": sorted(doubles, key=lambda d: -d["chance"]), "leaves": sorted(leaves, key=lambda x: x["turns"]), "routes": routes,
    }


# --- styrkor och svagheter i ord


def _num(v, n=1):
    return f"{v:.{n}f}".replace(".", ",")


def insights(o, sp, plan_, nth, trebles, lean):
    """Bara sådant som siffrorna bär. Varje rad har typ, rubrik och förklaring."""
    out = []
    add = lambda kind, title, text: out.append({"kind": kind, "title": title, "text": text})
    if "cov" in sp:
        dx, dy = sp["bias"]
        side, height = sp["sure"]
        if side:
            add("weak", f"Du drar {'åt höger' if dx > 0 else 'åt vänster'}", f"Pilarna landar i snitt {_num(abs(dx), 0)} mm {'till höger' if dx > 0 else 'till vänster'} om siktet. Kontrollera att armen pekar rakt mot tavlan hela vägen ut, eller flytta fötterna lite i sidled.")
        if height:
            add("weak", "Du kastar lågt" if dy > 0 else "Du kastar högt", f"Pilarna landar i snitt {_num(abs(dy), 0)} mm {'under' if dy > 0 else 'över'} siktet. " + ("Det beror ofta på att pilen släpps sent eller att armen inte följer med ut." if dy > 0 else "Det beror ofta på att pilen släpps för tidigt."))
        wide = (sp["sx"] + sp["sy"]) / 2 > 38
        if wide:
            add("weak", "Spridningen är viktigast", f"Hälften av pilarna landar inom {_num(sp['half'], 0)} mm från din medelpunkt. Stå likadant, håll likadant och kasta i samma takt varje gång, så krymper gruppen. Exakt vilket fält du siktar på spelar mindre roll än så länge.")
        elif not side and not height:
            add("strong", "Rakt sikte", "Pilarna samlas runt punkten du siktar på, utan tydligt drag åt något håll. Det som ger mer poäng nu är tätare grupper.")
        k = sp["sy"] / sp["sx"]
        margin = 1 + 2.5 / np.sqrt(sp["n"])
        if k > max(1.15, margin):
            add("weak", "Höjden varierar mest", f"Spridningen är {_num(sp['sy'], 0)} mm i höjd men {_num(sp['sx'], 0)} mm i sidled. Höjden styrs mest av när du släpper pilen och hur hårt du kastar, så öva på samma rytm varje gång.")
        elif 1 / k > max(1.15, margin):
            add("weak", "Sidledes varierar mest", f"Spridningen är {_num(sp['sx'], 0)} mm i sidled men {_num(sp['sy'], 0)} mm i höjd. Sidledes styrs mest av armens och kroppens linje, så öva på att stå likadant varje gång.")
    if "mid" in lean:
        if lean["sd"] > 8:
            add("weak", "Pilen landar olika varje gång", f"Pilens lutning varierar med ungefär ±{_num(lean['sd'], 0)} grader. Det tyder på att greppet eller släppet skiljer sig, eller att pilen fortfarande vinglar när den träffar. Håll på samma ställe på pilen och följ med hela vägen ut." + (f" För dig spelar det roll: pilar med din vanliga vinkel landar {_num(lean['far'] - lean['near'], 0)} mm närmare siktet." if lean.get("matters") else ""))
        elif lean["sd"] < 5:
            add("strong", "Jämnt släpp", f"Pilen sitter med nästan samma lutning varje gång (±{_num(lean['sd'], 0)} grader).")
        if lean["down"] > 0.35:
            add("weak", "Fenan pekar ofta nedåt", f"{_num(100 * lean['down'], 0)} % av pilarna sitter med fenan nedåt. Då har pilen oftast inte hunnit räta upp sig. Vanliga orsaker är ett ryckigt släpp, ett löst kast eller små fenor.")
        elif lean["mid"] > 15:
            add("weak", "Pilen landar brant", f"Fenan pekar {_num(lean['mid'], 0)} grader uppåt i snitt. Vanliga orsaker är ett grepp långt bak på pilen eller ett löst kast i hög båge.")
        elif lean["sd"] <= 8 and -FLAT <= lean["mid"] <= 12:
            add("strong", "Bra vinkel in i tavlan", "Pilen sitter rakt eller med fenan lite uppåt, så att den lämnar plats för nästa.")
    if all(n["n"] >= 25 for n in nth):
        means, se = [n["avg"] for n in nth], [n["sd"] / np.sqrt(n["n"]) for n in nth]
        i, j = int(np.argmin(means)), int(np.argmax(means))
        if means[j] - means[i] > 2.5 * np.hypot(se[i], se[j]):
            names = ["Första", "Andra", "Tredje"]
            tip = ["Ta ett par extra sekunder innan rundan, så att du är redo redan från början.", "Börja om från samma utgångsläge efter första pilen.", "Stressa inte den sista pilen, och hitta tillbaka till samma grepp."][i]
            add("weak", f"{names[i]} pilen är svagast", f"Den ger {_num(means[i])} poäng i snitt, mot {_num(means[j])} för din {names[j].lower()} pil. {tip}")
    if o["attempts"] >= 15:
        c = 100 * o["outs"] / o["attempts"]
        text = f"Du har satt {o['outs']} av {o['attempts']} pilar när en pil räckte för att gå ut ({_num(c, 0)} %)."
        if c >= 25:
            add("strong", "Säker avslutare", text)
        elif c < 10:
            add("weak", "Utgångarna kostar mest", text + " Avsluta gärna träningen med tio minuter på bara utgångar.")
    if trebles["n"] >= 30:
        share = trebles["hit"] / trebles["n"]
        text = f"{_num(100 * share, 0)} % av pilarna mot en trippel träffar den."
        if share >= 0.2:
            add("strong", "Bra på tripplar", text)
    if o["darts"] >= 60:
        off = 100 * o["misses"] / o["darts"]
        if off > 8:
            add("weak", "Många pilar utanför", f"{_num(off, 0)} % av pilarna ger noll poäng. Fler pilar på tavlan höjer snittet snabbare än fler tripplar.")
        elif off < 2:
            add("strong", "Nästan allt i tavlan", f"Bara {_num(off, 1)} % av pilarna ger noll poäng.")
    if plan_:
        s, best = plan_["score"], plan_["best"]
        gain = s[best] - s["T20"]
        named = lambda f: "bull" if f == "BULL" else f"trippel {f[1:]}"
        if best != "T20" and gain > 0.03 * s["T20"]:
            add("plan", f"Sikta på {named(best)}", f"Med din spridning ger det {_num(3 * s[best])} poäng per runda, mot {_num(3 * s['T20'])} för trippel 20. Missarna hamnar i bättre fält.")
        else:
            second = max((f for f in s if f != "T20"), key=s.get)
            add("plan", "Håll dig till trippel 20", f"Den ger {_num(3 * s['T20'])} poäng per runda med din spridning. Näst bäst är {named(second)} med {_num(3 * s[second])}.")
        if any(sp["sure"]) and plan_["straight"] - plan_["now"] > 0.3:
            add("plan", "Rätta draget först", f"Utan draget skulle samma spridning ge ungefär {_num(3 * (plan_['straight'] - plan_['now']))} poäng mer per runda.")
        add("plan", "Tätare grupper", f"Om spridningen minskar med 10 % är det värt ungefär {_num(max(0, 3 * (plan_['tight'] - plan_['now'])))} poäng per runda.")
        a = plan_["leaves"][0]
        rest = next((x for x in plan_["leaves"] if x["left"] == 40), None)
        if rest and rest["turns"] - a["turns"] > max(0.15, 0.05 * rest["turns"]):
            add("plan", f"Lämna gärna {a['left']}", f"Därifrån behöver du i snitt {_num(a['turns'])} rundor för att gå ut, mot {_num(rest['turns'])} från 40.")
    return out


# --- allt ihop


def summary(store, name):
    """Kort rad till profillistan."""
    points = thrown = 0
    matches = store.of(name)
    for m in matches:
        for t in walk(m, name)["turns"]:
            points, thrown = points + t["score"], thrown + t["thrown"]
    return {"name": name, "matches": len(matches), "darts": thrown, "avg": round(3 * points / thrown, 1) if thrown else None, "last": matches[-1]["date"] if matches else None}


def profile(store, name):
    games, turns, darts = [], [], []
    for m in store.of(name):
        w = walk(m, name)
        radii = tuple(m.get("radii") or STANDARD)
        for t in w["turns"]:
            add_aims(t, radii)
            for d in t["darts"]:
                d["radii"] = radii
                darts.append(d)
        turns += w["turns"]
        thrown, points = sum(t["thrown"] for t in w["turns"]), sum(t["score"] for t in w["turns"])
        games.append({
            "date": m["date"], "against": [n or ("Datorn" if i in m.get("bots", ()) else "Borttagen") for i, n in enumerate(m["names"]) if key(n) != key(name)], "won": w["won"], "done": w["done"],
            "start": w["rules"].start, "legs": sum(t["result"] in ("leg", "set", "match") for t in w["turns"]), "of": w["legs"], "darts": thrown,
            "avg": round(3 * points / thrown, 1) if thrown else None, "best": max((t["score"] for t in w["turns"]), default=0),
        })
    thrown, points = sum(t["thrown"] for t in turns), sum(t["score"] for t in turns)
    closed = [t for t in turns if t["closed"]]
    wins = [t for t in turns if t["result"] in ("leg", "set", "match")]
    nine = [t for t in turns if t["nr"] < 3 and t["closed"]]
    chances = [d for t in turns for d in t["darts"] if d["route"] and len(d["route"]) == 1]
    lasts = [t["darts"][-1] for t in wins if t["darts"]]
    o = {
        "matches": len(games), "finished": sum(g["done"] for g in games), "won": sum(g["won"] for g in games), "legs": len(wins), "of": sum(g["of"] for g in games),
        "darts": thrown, "avg": round(3 * points / thrown, 1) if thrown else None,
        "nine": round(3 * sum(t["score"] for t in nine) / sum(t["thrown"] for t in nine), 1) if nine else None,
        "high": max((t["score"] for t in turns), default=0), "best_leg": min(({"darts": t["leg_darts"], "start": t["start"]} for t in wins), key=lambda x: x["darts"], default=None),
        "best_out": max((t["score"] for t in wins), default=0), "attempts": len(chances), "outs": len(lasts),
        "misses": sum(d["field"] == "MISS" for d in darts) + sum(t["thrown"] - len(t["darts"]) for t in turns if t["closed"] and not t["result"]),
        "bust": sum(t["result"] == "bust" for t in turns), "turns": len(closed),
    }
    nth = []
    for i in range(3):
        v = [d["points"] for d in darts if d["nr"] == i and not d["route"] and d["opened"]]
        nth.append({"n": len(v), "avg": round(float(np.mean(v)), 1) if v else None, "sd": float(np.std(v)) if v else 0})
    at = [d for d in darts if d["aim"] and d["aim"][0] == "T"]
    trebles = {"n": len(at), "hit": sum(d["field"] == d["aim"] for d in at)}
    count = {}
    for d in darts:
        count[d["field"]] = count.get(d["field"], 0) + 1
    tries = {}
    for d in darts:
        if d["aim"] and (d["aim"][0] in "D" or d["aim"] == "BULL") and d["route"]:
            hit = tries.setdefault(d["aim"], [0, 0])
            hit[0] += d["field"] == d["aim"]
            hit[1] += 1
    double_out = not games or store.of(name)[-1]["rules"].get("double_out", True)
    radii = darts[-1]["radii"] if darts else STANDARD
    drills = store.drills_of(name)
    aimed = [drill_darts(d) for d in drills]
    aimed += [a for t in store.trainings_of(name) for a in training_darts(t)]
    known = [d for a in aimed for d in a]
    rounds = [{"darts": a[i : i + 3]} for a in aimed for i in range(0, len(a), 3)]
    # I en övning är siktet känt, så de pilarna går före när de räcker.
    if sum(d["mm"] is not None for d in known) >= ENOUGH:
        sp = spread(known, rounds, True)
    else:
        sp = spread(darts + known, turns + rounds)
    lean = leaning(darts + known)
    radii = known[-1]["radii"] if known and not darts else radii
    plan_ = strategy(sp, bool(double_out), radii) if "cov" in sp else None
    return {
        "name": name, "overview": o, "games": games[::-1][:60], "nth": nth, "trebles": trebles, "count": count,
        "bins": [{"from": a, "to": b, "n": sum(a <= t["score"] <= b for t in closed)} for a, b in BINS],
        "tries": [{"field": f, "hit": h, "n": n} for f, (h, n) in sorted(tries.items(), key=lambda x: -x[1][1])],
        "points": [[*np.round(d["mm"], 1).tolist(), d["field"]] for d in darts if d["mm"]][-600:],
        "radii": list(radii), "spread": sp, "strategy": plan_, "insights": insights(o, sp, plan_, nth, trebles, lean),
        "lean": lean, "drills": [{k: v for k, v in drill_result(d).items() if k != "points"} for d in drills[::-1]][:60],
    }
