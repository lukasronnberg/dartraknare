"""Träningspasset och coachen.

Passet sparas som block med pilar. Allt (poäng, mål, tips, steg) räknas ut ur dem på nytt,
så en rättad eller ångrad pil slår igenom överallt.
"""

import json
import math
import re
import zlib
from functools import lru_cache

import numpy as np

from .calibration import STANDARD
from .ovningar import EXERCISES, LIMITS, SIGMA, SKILLS, Run, goal_of, goal_text, name_of, play, position
from .stats import FIELDS, NOISE, centre, field_index

FIELD = re.compile(r"^(MISS|BULL|25|[SDT]([1-9]|1[0-9]|20))$")
CALIBRATED = 24  # så många pilar krävs för att kalibreringen ska räknas
FINISHERS = ("dubbel", "utgang")
PRECISION = ("linje", "hojd", "grupp", "klockan")

# --- tåliga läsningar


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _mm(v):
    return [float(v[0]), float(v[1])] if isinstance(v, (list, tuple)) and len(v) == 2 and all(map(_number, v)) else None


def _radii(v):
    return tuple(map(float, v)) if isinstance(v, (list, tuple)) and len(v) == 6 and all(map(_number, v)) else STANDARD


def _clean(session):
    """Kopia av ett sparat pass där trasiga block och pilar är bortsorterade eller ifyllda."""
    s = dict(session) if isinstance(session, dict) else {}
    blocks = []
    for b in s.get("blocks") if isinstance(s.get("blocks"), list) else []:
        if not isinstance(b, dict) or b.get("exercise") not in EXERCISES:
            continue
        ex = b["exercise"]
        stage = min(10, max(1, int(b["stage"]))) if _number(b.get("stage")) else 1
        darts = [
            {"id": str(d.get("id") or f"m{i}"), "field": d["field"], "mm": _mm(d.get("mm")), "lean": d.get("lean") if _number(d.get("lean")) else None, "aim": d.get("aim")}
            for i, d in enumerate(b["darts"] if isinstance(b.get("darts"), list) else [])
            if isinstance(d, dict) and FIELD.match(str(d.get("field")))
        ][: EXERCISES[ex]["count"]]
        goal = b.get("goal") if _number(b.get("goal")) and ex != "kalibrering" else goal_of(ex, stage)
        blocks.append({"exercise": ex, "stage": stage, "goal": goal, "seed": int(b["seed"]) if _number(b.get("seed")) else 0,
                       "closed": bool(b.get("closed")), "skipped": bool(b.get("skipped")), "darts": darts})
    at = int(s["at"]) if _number(s.get("at")) else 0
    at = min(max(at, 0), max(len(blocks) - 1, 0))
    phase = s.get("phase") if s.get("phase") in ("intro", "kast", "resultat", "klart") else "intro"
    if blocks and phase in ("kast", "resultat"):
        phase = "resultat" if _complete(blocks[at]) else "kast"
    s |= {"id": str(s.get("id") or ""), "date": str(s.get("date") or ""), "name": str(s.get("name") or ""), "kind": "start" if s.get("kind") == "start" else "pass",
          "radii": list(_radii(s["radii"])) if s.get("radii") else None, "at": at, "phase": phase if blocks else "klart", "blocks": blocks}
    return s


def _complete(b):
    return len(b["darts"]) >= EXERCISES[b["exercise"]]["count"]


# --- steg och färdigheter


@lru_cache(None)
def _odds(aim, stage):
    """Sannolikheten för varje fält för en spelare på steget."""
    pts = centre(aim) + NOISE * SIGMA[stage - 1]
    return np.bincount(field_index(pts), minlength=len(FIELDS)) / len(pts)


def estimate_stage(darts, radii=STANDARD):
    """Vilket steg pilarna (med sikte) motsvarar. Lägen i mm när de finns, annars bara fälten."""
    off, rest = [], []
    for d in darts:
        if d["id"][:1] == "x":
            continue
        p = d["mm"] and position(d, radii)
        if p:
            off.append(math.dist(p, centre(d["aim"], radii)))
        else:
            rest.append(d)
    if len(off) >= 6:
        sigma = max(float(np.median(off)) / 1.1774, 1.0)
        return 1 + min(range(10), key=lambda i: abs(math.log(sigma / SIGMA[i])))
    if not darts:
        return 1
    return max(range(1, 11), key=lambda s: sum(math.log(_odds(d["aim"], s)[FIELDS.index(d["field"])] + 1e-3) for d in rest))


def _aimed(block, radii):
    _, rows = play(block["exercise"], block["stage"], block["seed"], block["darts"], radii)
    return [{**d, "aim": r["aim"]} for d, r in zip(block["darts"], rows)]


def _ledger(sessions, start=None):
    """Steg, pilar och historik per färdighet, i den ordning passen kördes. `start` = räkna vidare därifrån."""
    out = {k: {**v, "history": list(v["history"])} for k, v in start.items()} if start else {k: {"stage": None, "n": 0, "wins": 0, "misses": 0, "share": 0.0, "history": []} for k in SKILLS}
    for s in sessions:
        radii = _radii(s.get("radii"))
        for b in s["blocks"]:
            ex, darts = b["exercise"], b["darts"]
            if ex == "kalibrering":
                if len(darts) < CALIBRATED:
                    continue
                aimed = _aimed(b, radii)
                whole = estimate_stage(aimed, radii)
                for skill, aims in (("precision", None), ("trippel", ("T20",)), ("bull", ("BULL",)), ("dubbel", ("D16",)), ("avslut", ("D16",))):
                    part = [d for d in aimed if aims is None or d["aim"] in aims]
                    own = whole if aims is None or not part else estimate_stage(part, radii)
                    out[skill] |= {"stage": int((2 * whole + own) / 3 + 0.5), "n": out[skill]["n"] + len(part), "wins": 0, "misses": 0, "share": 0.0}
                continue
            k = out[EXERCISES[ex]["skill"]]
            k["n"] += len(darts)
            if b["skipped"] or not _complete(b):
                continue
            if k["stage"] is None:
                k["stage"] = b["stage"]
            run, _ = play(ex, b["stage"], b["seed"], darts, radii)
            if run.score >= b["goal"]:
                k["wins"], k["misses"], k["share"] = k["wins"] + 1, 0, 0.5
                if k["wins"] == 2:  # två klarade mål i rad, så att steget följer spelaren och inte turen
                    k["stage"], k["wins"], k["share"] = min(10, k["stage"] + 1), 0, 0.0
            else:
                k["misses"], k["wins"] = k["misses"] + 1, 0
                k["share"] = min(0.45, run.score / max(b["goal"], 1) / 2)
                if k["misses"] == 2:
                    k["stage"], k["misses"], k["share"] = max(1, k["stage"] - 1), 0, 0.0
        for k in out.values():
            k["history"].append(k["stage"])
    return out


def _skills(sessions, start=None):
    out = []
    for key, k in _ledger(sessions, start).items():
        past = [v for v in k["history"][-4:] if v is not None]
        trend = (past[-1] > past[0]) - (past[-1] < past[0]) if past else 0
        out.append({"id": key, "name": SKILLS[key], "stage": k["stage"], "share": round(k["share"], 2), "n": k["n"], "trend": trend})
    return out


def _sessions(store, name, but=None):
    return [c for c in map(_clean, store.trainings_of(name)) if c["id"] != but]


def skills(store, name):
    return _skills(_sessions(store, name))


def _calibrated(sessions):
    return any(b["exercise"] == "kalibrering" and len(b["darts"]) >= CALIBRATED for s in sessions for b in s["blocks"])


# --- upplägg


def _plan(sessions, focus, camera):
    known = {k["id"]: k for k in _skills(sessions)}
    nth = sum(s["kind"] == "pass" for s in sessions)
    warm = [e for e in PRECISION if camera or e != "grupp"]
    first = warm[nth % len(warm)]
    low = lambda s: (known[s]["stage"] or 1, known[s]["n"])
    finisher = ("utgang", "dubbel")[nth % 2]
    if focus == "precision":
        return [warm[(nth + i) % len(warm)] for i in range(3)] + [finisher]
    if focus in ("trippel", "bull"):
        return [first, focus, focus, finisher]
    if focus == "dubbel":
        return [first, "dubbel", "utgang", "dubbel"]
    if focus == "avslut":
        return [first, "dubbel", "utgang", "utgang"]
    weak = min(SKILLS, key=low)
    finisher = {"dubbel": "dubbel", "avslut": "utgang"}.get(weak, finisher)
    middle = sorted(("trippel", "bull"), key=low)
    return [first, *middle, finisher]


def _why(ex, at, steps, stage, earlier):
    skill = EXERCISES[ex]["skill"]
    if ex == "kalibrering":
        return "Först vill jag se var dina pilar hamnar, så att målen blir lagom."
    stages = [k["stage"] for k in earlier if k["stage"]]
    mine = next(k["stage"] for k in earlier if k["id"] == skill)
    if at == 0 and ex in PRECISION:
        return "Vi börjar lugnt med precisionen för att få igång armen."
    if at == steps - 1 and ex in FINISHERS:
        return "Vi avslutar på dubblarna, för det är där matcherna vinns."
    if mine and stages and mine == min(stages) and min(stages) < max(stages):
        return f"{SKILLS[skill]} ligger lägst just nu, så där finns mest att hämta."
    if mine and stages and mine == max(stages) and min(stages) < max(stages):
        return "Här är du redan stark, så det får bli en riktig utmaning."
    return f"Dags att ge {SKILLS[skill].lower()} lite tid."


# --- tips

Z = 3.2  # så många medelfel krävs för att kalla något ett drag
SIDE = {
    1: ("Du drar åt höger", "Pilarna landar i snitt {mm} mm till höger om siktet", ("Prova att rikta in armen mot målet innan varje kast och följ med rakt fram.", "Ställ dig någon centimeter längre åt vänster vid kastlinjen och se vad som händer.", "Det beror ofta på att armen viker av. Sikta in handen och för den rakt mot målet.")),
    -1: ("Du drar åt vänster", "Pilarna landar i snitt {mm} mm till vänster om siktet", ("Prova att rikta in armen mot målet innan varje kast och följ med rakt fram.", "Ställ dig någon centimeter längre åt höger vid kastlinjen och se vad som händer.", "Det beror ofta på att armen viker av. Sikta in handen och för den rakt mot målet.")),
}
HEIGHT = {
    1: ("Pilarna sitter lågt", "De landar i snitt {mm} mm under siktet", ("Det beror ofta på ett sent släpp. Låt handen fortsätta hela vägen upp mot målet.", "Prova att hålla armbågen stilla och sträcka ut ordentligt efter släppet.", "Ge pilen lite mer fart och följ med mot målet.")),
    -1: ("Pilarna sitter högt", "De landar i snitt {mm} mm över siktet", ("Det beror ofta på ett tidigt släpp. Håll kvar pilen ett ögonblick längre.", "Prova ett lugnare kast med samma rytm varje gång.", "Låt handen peka mot målet när du släpper, inte över det.")),
}


def _record(ex, d, row, radii, nr, round_nr):
    """En pil som coachen ser den: avstånd till siktet i mm (bara med säker mätning) och åt vilket håll fältet ligger."""
    aim, field = row["aim"], d["field"]
    target = centre(aim, radii)
    seen = d["mm"] and position(d, radii)
    return {"ex": ex, "field": field, "aim": aim, "hit": row["hit"], "lean": d["lean"], "nr": nr, "round": round_nr,
            "err": (seen[0] - float(target[0]), seen[1] - float(target[1])) if seen else None}


def bias(records):
    """Drag i sidled och höjd: (axel, riktning, mm eller None, z) för det som är säkert."""
    use = [r for r in records if r["err"] and r["ex"] not in ("klockan", "grupp")][-48:]
    found = []
    if len(use) >= 15:
        e = np.array([r["err"] for r in use])
        mid = np.median(e, axis=0)
        dist = np.linalg.norm(e - mid, axis=1)
        e = e[dist <= max(3.5 * float(np.median(dist)), 40)]  # studsar ska inte styra
        mean, se = e.mean(axis=0), e.std(axis=0, ddof=1) / math.sqrt(len(e))
        for axis in (0, 1):
            m, z = float(mean[axis]), abs(float(mean[axis])) / max(float(se[axis]), 1.0)
            recent = float(e[-9:, axis].mean())
            if abs(m) > 8 and z > Z and recent * m > 0 and abs(recent) > 0.4 * abs(m):
                found.append((axis, 1 if m > 0 else -1, abs(m), z))
    elif not any(r["err"] for r in records):
        found = _field_bias([r for r in records if r["field"] != "MISS" and r["ex"] not in ("klockan", "grupp")][-48:])
    return sorted(found, key=lambda f: -f[3])


@lru_cache(None)
def _expected(aim, stage):
    """Väntat läge (och varians) för det träffade fältets mitt, för en spelare utan drag."""
    p = _odds(aim, stage)[1:]
    c = np.array([(0.0, 0.0) if f in ("BULL", "25") else centre(f) for f in FIELDS[1:]])
    mean = p @ c / p.sum()
    return mean, p @ (c - mean) ** 2 / p.sum()


def _field_bias(records):
    """Utan mm: ligger fälten oftare åt ett håll än spridningen själv förklarar?"""
    if len(records) < 15:
        return []
    stage = estimate_stage([{"id": "m", "field": r["field"], "mm": None, "aim": r["aim"]} for r in records])
    diff, var = np.zeros(2), np.zeros(2)
    for r in records:
        mean, v = _expected(r["aim"], stage)
        diff += (0 if r["field"] in ("BULL", "25") else centre(r["field"])) - mean
        var += v
    z = diff / np.sqrt(np.maximum(var, 1))
    return [(axis, 1 if z[axis] > 0 else -1, None, abs(float(z[axis]))) for axis in (0, 1) if abs(z[axis]) > Z]


def _tip(kind, title, seen, try_this=""):
    return {"kind": kind, "title": title, "text": f"{seen}. {try_this}".strip() if try_this else f"{seen}."}


def _candidates(records, ex, limit):
    """Tänkbara tips efter en runda, viktigast först: (nyckel, tipsmall). Mallen tar ett variantnummer."""
    mine = [r for r in records if r["ex"] == ex]
    if not mine:
        return []
    last = [r for r in mine if r["round"] == mine[-1]["round"]]
    out = []
    pick = lambda options, v: options[v % len(options)]
    if len(last) == 3 and all(r["hit"] for r in last) and ex != "kalibrering":
        out.append(("bra-runda", lambda v: _tip("bra", pick(("Tre av tre", "Hela rundan satt", "Fin runda"), v),
                    "Alla tre gjorde det de skulle", pick(("Behåll samma takt.", "Kom ihåg hur det kändes och gör likadant.", "Gör exakt samma sak en gång till."), v))))
    for axis, sign, mm, _ in bias(records):
        title, seen, tries = (SIDE if axis == 0 else HEIGHT)[sign]
        if mm is None:
            where = (("till höger om", "till vänster om"), ("under", "över"))[axis][sign < 0]
            seen = f"Fälten du träffar ligger oftare {where} målet än väntat"
        else:
            seen = seen.format(mm=round(mm))
        out.append((f"drag{axis}{sign}", lambda v, t=title, s=seen, o=tries: _tip("prova", t, s, pick(o, v))))
    # Mot en dubbel hamnar många utanför även när kastet är bra, så de pilarna räknas inte
    recent = [r for r in mine if r["aim"][0] != "D" and (r["err"] is not None or r["field"] == "MISS")][-9:]
    misses = sum(r["field"] == "MISS" for r in recent)
    if len(recent) >= 6 and misses >= 4:
        out.append(("utanfor", lambda v: _tip("prova", "Många utanför", f"{misses} av de senaste {len(recent)} pilarna hamnade utanför",
                    pick(("Sänk farten lite och tänk bara på att träffa tavlan.", "Ta ett andetag och sikta klart innan du drar tillbaka.", "Kasta mjukare och låt handen sluta mot målet."), v))))
    errors = [r for r in records if r["err"] and r["ex"] not in ("klockan", "grupp")]
    rounds = {}
    for r in errors:
        rounds.setdefault((r["ex"], r["round"]), {})[r["nr"]] = math.hypot(*r["err"])
    pairs = [g[2] - g[0] for g in rounds.values() if 0 in g and 2 in g][-12:]
    if len(pairs) >= 6:
        d = np.array(pairs)
        if d.mean() > max(10, 2.8 * d.std(ddof=1) / math.sqrt(len(d))):
            worse = round(float(d.mean()))
            out.append(("tredje", lambda v: _tip("prova", "Tredje pilen tappar", f"Din tredje pil landar {worse} mm längre från siktet än din första",
                        pick(("Ställ om dig inför tredje pilen, som om den vore den första.", "Stressa inte den sista. Sikta klart en gång till.", "Hitta tillbaka till samma grepp innan sista pilen."), v))))
    if len(errors) >= 18:
        e = np.array([r["err"] for r in errors[-24:]])
        dist = np.linalg.norm(e - np.median(e, axis=0), axis=1)
        sx, sy = e[dist <= max(3.5 * float(np.median(dist)), 40)].std(axis=0, ddof=1)
        if sy > 1.7 * sx:
            out.append(("hojdspridning", lambda v: _tip("prova", "Höjden varierar mest", f"Pilarna sprider {round(float(sy))} mm i höjd men {round(float(sx))} mm i sidled",
                        pick(("Håll samma rytm och samma fart i varje kast.", "Släpp på samma punkt varje gång och följ med ut."), v))))
        elif sx > 1.7 * sy:
            out.append(("sidspridning", lambda v: _tip("prova", "Sidledes varierar mest", f"Pilarna sprider {round(float(sx))} mm i sidled men {round(float(sy))} mm i höjd",
                        pick(("Stå likadant varje gång och för handen rakt mot målet.", "Lås fötterna och låt bara underarmen röra sig."), v))))
    leans = [r["lean"] for r in mine if r["lean"] is not None][-12:]
    if len(leans) >= 9:
        down = sum(x < -5 for x in leans)
        if down > len(leans) / 2:
            out.append(("lutning-ner", lambda v: _tip("prova", "Fenan pekar nedåt", f"{down} av {len(leans)} pilar sitter med fenan nedåt",
                        pick(("Det beror ofta på ett ryckigt släpp. Prova att släppa mjukare.", "Det beror ofta på ett löst kast. Följ med hela vägen ut."), v))))
        elif float(np.std(leans)) > 11:
            spread = round(float(np.std(leans)))
            out.append(("lutning-varierar", lambda v: _tip("prova", "Olika vinkel varje gång", f"Pilens lutning varierar med ungefär {spread} grader",
                        pick(("Det beror ofta på att greppet skiftar. Håll på samma ställe varje gång.", "Prova att ta pilen på exakt samma sätt inför varje kast."), v))))
    measured = [math.hypot(*r["err"]) for r in mine if r["err"]][-12:]
    if len(measured) == 12:
        a, b = float(np.median(measured[:6])), float(np.median(measured[6:]))
        if b < 0.65 * a:
            out.append(("battre", lambda v: _tip("bra", pick(("Det stramar till sig", "Närmare nu"), v), f"Senaste sex pilarna sitter {round(a - b)} mm närmare siktet än de sex före",
                        pick(("Fortsätt i samma takt.", "Ändra ingenting."), v))))
    if ex == "grupp" and len(last) == 3 and last[-1]["hit"]:
        out.insert(0, ("grupp", lambda v: _tip("bra", pick(("Tät grupp", "Fint samlat"), v), f"Alla tre inom {limit} mm", pick(("Samma takt en gång till.", "Gör precis likadant."), v))))
    return out


def coach(blocks, at, seed, radii):
    """Tipset efter varje färdig runda i passet fram till och med block `at`. Ger (rundor i blocket, alla pilar)."""
    records, mine, told = [], [], []
    for i, b in enumerate(blocks[: at + 1]):
        ex = b["exercise"]
        run = Run(ex, b["stage"], b["seed"], radii)
        for j, d in enumerate(b["darts"]):
            row = run.add(d)
            if d["id"][:1] != "x" or ex not in ("utgang", "klockan"):
                records.append(_record(ex, d, row, radii, j % 3, (i, j // 3)))
            if j % 3 < 2:
                continue
            chosen, key = None, None
            if ex != "kalibrering" and records:
                for key, make in _candidates(records, ex, LIMITS[b["stage"] - 1]):
                    if key not in told[-3:]:  # inte samma sak inom tre rundor
                        chosen = make(seed + told.count(key) + (i if key.startswith("bra") else 0))
                        break
            told.append(key if chosen else None)
            if i == at:
                mine.append(chosen)
    return mine, records


# --- resultat i siffror


def _figures(block, radii):
    """Siffrorna för ett block: [(etikett, värde som text)]."""
    ex, darts = block["exercise"], block["darts"]
    run, rows = play(ex, block["stage"], block["seed"], darts, radii)
    records = [_record(ex, d, r, radii, i % 3, i // 3) for i, (d, r) in enumerate(zip(darts, rows))]
    label = {"linje": "Träffar", "hojd": "Träffar", "klockan": "Siffror", "grupp": "Täta rundor", "kalibrering": "Träffar"}.get(ex, "Poäng")
    out = [(label, str(sum(r["hit"] for r in rows) if ex == "kalibrering" else run.score))]
    if ex == "utgang":
        out.append(("Utgångar", str(sum(r["points"] == 3 for r in rows))))
    elif ex in ("trippel", "dubbel"):
        out.append(("Trippelträffar" if ex == "trippel" else "Dubbelträffar", str(sum(r["points"] == 3 for r in rows))))
    off = [math.hypot(*r["err"]) for r in records if r["err"]]
    if len(off) >= 6 and ex not in ("grupp", "klockan", "utgang"):
        out.append(("Mitt avstånd", f"{round(float(np.median(off)))} mm"))
    out.append(("Utanför", str(sum(d["field"] == "MISS" and d["id"][:1] != "x" for d in darts))))
    return out


def _facts(block, radii, before):
    old = dict(_figures(*before)) if before else {}
    return [[k, v, old.get(k)] for k, v in _figures(block, radii)]


# --- passet


class Training:
    def __init__(self, store, data):
        self.store, self.data = store, data
        self.earlier = _sessions(store, data["name"], data["id"])  # det som var sparat före passet
        self.ledger = _ledger(self.earlier)
        self.before = _skills([], self.ledger)
        self.old = {}  # övning -> färdiga block i tidigare pass, med poäng
        for s in self.earlier:
            radii = _radii(s.get("radii"))
            for b in s["blocks"]:
                if _complete(b) and not b["skipped"]:
                    score = play(b["exercise"], b["stage"], b["seed"], b["darts"], radii)[0].score
                    self.old.setdefault(b["exercise"], []).append((b, radii, score))
        self._cache = (None, None)

    @classmethod
    def new(cls, store, name, id, date, focus=None, camera=True):
        sessions = _sessions(store, name, str(id))
        kind = "pass" if _calibrated(sessions) else "start"
        focus = focus if focus in SKILLS else None
        stages = {k["id"]: k["stage"] or 1 for k in _skills(sessions)}
        plan = ["kalibrering"] if kind == "start" else _plan(sessions, focus, camera)
        base = zlib.crc32(str(id).encode())
        blocks = []
        for i, ex in enumerate(plan):
            stage = stages[EXERCISES[ex]["skill"]]
            blocks.append({"exercise": ex, "stage": stage, "goal": goal_of(ex, stage), "seed": (base + i * 7919) % 100000, "closed": False, "skipped": False, "darts": []})
        return cls(store, {"id": str(id), "date": date, "name": name, "kind": kind, "radii": None, "at": 0, "phase": "intro", "blocks": blocks})

    @classmethod
    def load(cls, store, data):
        return cls(store, _clean(json.loads(json.dumps(data))))

    # --- händelser

    @property
    def block(self):
        blocks = self.data["blocks"]
        return blocks[self.data["at"]] if blocks else None

    @property
    def radii(self):
        return _radii(self.data.get("radii"))

    def _run(self):
        b = self.block
        return play(b["exercise"], b["stage"], b["seed"], b["darts"], self.radii)

    def _changed(self):
        """Skriv in siktet på varje pil och välj läge efter hur många pilar som finns."""
        b = self.block
        for d, row in zip(b["darts"], self._run()[1]):
            d["aim"] = row["aim"]
        self.data["phase"] = "resultat" if _complete(b) else "kast"

    def add(self, dart_id, field, mm=None, lean=None, radii=None):
        b = self.block
        if self.data["phase"] != "kast" or not b or _complete(b) or not FIELD.match(str(field)):
            return None
        if radii is not None:
            self.data["radii"] = list(_radii(radii))
        b["darts"].append({"id": str(dart_id), "field": field, "mm": _mm(mm), "lean": lean if _number(lean) else None, "aim": None})
        b["closed"] = False
        self._changed()
        run, rows = self._run()
        done = _complete(b)
        return {"hit": rows[-1]["hit"], "points": rows[-1]["points"], "row": run.row, "round_done": len(b["darts"]) % 3 == 0, "done": done,
                "passed": run.score >= b["goal"] if done and b["goal"] is not None else None}

    def correct(self, dart_id, field):
        b = self.block
        if self.data["phase"] not in ("kast", "resultat") or not b or field != "FALSE" and not FIELD.match(str(field)):
            return False
        dart = next((d for d in b["darts"] if d["id"] == dart_id), None)
        if dart is None:
            return False
        if field == "FALSE":
            b["darts"].remove(dart)
            b["closed"] = False
        elif field != dart["field"]:
            dart.update(field=field, mm=None)
        self._changed()
        return True

    def undo(self):
        b = self.block
        if self.data["phase"] not in ("kast", "resultat") or not b or not b["darts"]:
            return False
        b["darts"].pop()
        b["closed"] = False
        self._changed()
        return True

    def close_round(self):
        b = self.block
        if self.data["phase"] not in ("kast", "resultat") or not b or not b["darts"] or b["closed"]:
            return
        n = len(b["darts"])
        for i in range(min(-n % 3, EXERCISES[b["exercise"]]["count"] - n)):
            b["darts"].append({"id": f"x{self.data['id']}-{self.data['at']}-{n + i}", "field": "MISS", "mm": None, "lean": None, "aim": None})
        b["closed"] = True
        self._changed()

    def _advance(self):
        if self.data["at"] + 1 < len(self.data["blocks"]):
            self.data["at"] += 1
            self.data["phase"] = "intro"
        else:
            self.data["phase"] = "klart"

    def go(self):
        phase = self.data["phase"]
        if phase == "intro":
            self.data["phase"] = "resultat" if _complete(self.block) else "kast"
        elif phase == "resultat":
            self._advance()
        else:
            return False
        return True

    def skip(self):
        if self.data["phase"] == "klart":
            return False
        if not _complete(self.block):
            self.block["skipped"] = True
        self._advance()
        return True

    # --- vyn

    def view(self):
        d = self.data
        sign = (d["phase"], d["at"], d.get("radii") and tuple(d["radii"]), tuple(
            (b["exercise"], b["closed"], b["skipped"], tuple((x["id"], x["field"], x["mm"] is None) for x in b["darts"])) for b in d["blocks"]))
        if sign != self._cache[0]:
            self._cache = sign, self._view()
        return dict(self._cache[1])

    def _previous(self, at):
        """Färdiga block med samma övning före det här: (block, radier, poäng)."""
        ex = self.data["blocks"][at]["exercise"]
        now = [(b, self.radii, play(ex, b["stage"], b["seed"], b["darts"], self.radii)[0].score)
               for b in self.data["blocks"][:at] if b["exercise"] == ex and _complete(b) and not b["skipped"]]
        return self.old.get(ex, []) + now

    def _skills_to(self, end):
        """Färdigheterna efter de `end` första blocken i passet."""
        return _skills([{**self.data, "blocks": self.data["blocks"][:end]}], self.ledger)

    def _view(self):
        d = self.data
        blocks, phase, at = d["blocks"], d["phase"], d["at"]
        plan = []
        for i, b in enumerate(blocks):
            score = play(b["exercise"], b["stage"], b["seed"], b["darts"], self.radii)[0].score
            over = i < at or phase == "klart" or i == at and phase == "resultat"
            state = "hoppad" if b["skipped"] else "klar" if over else "nu" if i == at else "kvar"
            passed = score >= b["goal"] if state == "klar" and b["goal"] is not None and _complete(b) else None
            plan.append({"exercise": b["exercise"], "title": EXERCISES[b["exercise"]]["title"], "count": EXERCISES[b["exercise"]]["count"], "state": state, "passed": passed})
        return {"name": d["name"], "kind": d["kind"], "phase": phase, "step": at + 1 if blocks else 0, "steps": len(blocks), "plan": plan,
                "block": self._block_view() if blocks else None, "summary": self._summary(plan) if phase == "klart" else None}

    def _block_view(self):
        d, b = self.data, self.block
        at, ex, radii = d["at"], b["exercise"], self.radii
        info, darts, n = EXERCISES[ex], b["darts"], len(b["darts"])
        run, rows = self._run()
        done = _complete(b)
        closed = b["closed"]
        size = n % 3 or (0 if closed or not n else 3)
        previous = self._previous(at)
        best = max((score for _, _, score in previous), default=None)
        aim = rows[-1]["aim"] if done and rows else run.aim
        tips, records = coach(d["blocks"], at, b["seed"], radii)
        out = {
            "exercise": ex, "title": info["title"], "skill": info["skill"], "skill_name": SKILLS[info["skill"]], "stage": b["stage"],
            "why": _why(ex, at, len(d["blocks"]), b["stage"], self.before), "how": info["how"],
            "goal_text": goal_text(ex, b["stage"], b["goal"]), "count": info["count"], "n": n, "aim": [aim],
            "aim_text": name_of(aim).capitalize(), "score": run.score, "unit": info["unit"], "goal": b["goal"], "best": best,
            "left": run.left if ex == "utgang" else None,
            "rest": 0 if done else 3 - n % 3 if n % 3 else 3 if closed or not n else 0,
            "turn": [{**{k: x[k] for k in ("id", "field", "mm", "lean")}, "aim": r["aim"], "hit": r["hit"], "text": r["text"]} for x, r in zip(darts[n - size :], rows[n - size :])],
            "closed": closed, "tip": tips[-1] if tips else None, "result": None,
        }
        if d["phase"] in ("resultat", "klart") and done:
            out["result"] = self._result(run, records)
        return out

    def _result(self, run, records):
        d, b = self.data, self.block
        at, ex, radii, goal = d["at"], b["exercise"], self.radii, b["goal"]
        passed = None if goal is None else run.score >= goal
        after = {k["id"]: k["stage"] for k in self._skills_to(at + 1)}
        stage_to = after[EXERCISES[ex]["skill"]] or b["stage"]
        previous = self._previous(at)
        v = b["seed"] + at
        if passed is None:
            headline, stage_from = "Kalibreringen är klar", stage_to
        else:
            stage_from = {k["id"]: k["stage"] for k in self._skills_to(at)}[EXERCISES[ex]["skill"]] or b["stage"]
            if passed:
                headline = ("Målet klarat", "Det satt", "Godkänt")[v % 3]
            else:
                headline = "Nära den här gången" if run.score >= 0.7 * goal else ("Inte den här gången", "Målet står kvar")[v % 2]
        _, rows = play(ex, b["stage"], b["seed"], b["darts"], radii)
        points = [_record(ex, x, r, radii, 0, 0)["err"] for x, r in zip(b["darts"], rows)]
        return {"passed": passed, "headline": headline, "facts": _facts(b, radii, previous[-1][:2] if previous else None), "tip": self._closing(records, ex, passed, run.score),
                "stage_from": stage_from, "stage_to": stage_to, "again": bool(passed) and stage_to == stage_from < 10, "points": [[round(p[0], 1), round(p[1], 1)] for p in points if p]}

    def _closing(self, records, ex, passed, score):
        """Tipset på resultatsidan: hela blockets bild."""
        found = _candidates(records, ex, LIMITS[self.block["stage"] - 1]) if records else []
        for key, make in sorted(found, key=lambda c: not c[0].startswith("drag")):
            if key not in ("bra-runda", "grupp"):
                return make(self.block["seed"])
        if passed is None:
            return _tip("info", "Nu vet jag mer", "Målen i nästa pass utgår från de här pilarna")
        if passed:
            return _tip("bra", "Bra jobbat", "Du klarade målet", "Ta med dig samma takt till nästa övning.")
        return _tip("info", "En sak i taget", f"Du fick {score} och målet var {self.block['goal']}", "Börja om lugnt och tänk bara på nästa pil.")

    def _summary(self, plan):
        d = self.data
        now = self._skills_to(len(d["blocks"]))
        was = {k["id"]: k["stage"] for k in self.before}
        after = [{**k, "from": was[k["id"]]} for k in now]
        darts = sum(x["id"][:1] != "x" for b in d["blocks"] for x in b["darts"])
        judged = [p for p in plan if p["passed"] is not None]
        passed = sum(p["passed"] for p in judged)
        up = [k for k in after if k["from"] and k["stage"] and k["stage"] > k["from"]]
        records = coach(d["blocks"], d["at"], 0, self.radii)[1] if d["blocks"] else []
        drag = bias(records)
        last = next((s for s in reversed(self.earlier) if s["kind"] == "pass"), None)
        earlier_darts = sum(x["id"][:1] != "x" for b in last["blocks"] for x in b["darts"]) if last else None
        facts = [["Pilar", str(darts), None if earlier_darts is None else str(earlier_darts)]]
        if d["kind"] == "start":
            headline = "Nu känner jag ditt kast" if _calibrated([d]) else "Kalibreringen blev inte klar"
            text = ["Målen är satta efter dina pilar." if _calibrated([d]) else f"Det behövs minst {CALIBRATED} pilar för att sätta målen."]
        else:
            facts.append(["Klarade övningar", f"{passed} av {len(judged)}", None])
            headline = "Starkt pass" if judged and passed == len(judged) else "Bra pass" if passed else "Passet är klart"
            text = [f"Du klarade {passed} av {len(judged)} mål." if judged else "Inget mål hann avgöras den här gången."]
        if up:
            text.append(f"{up[0]['name']} gick upp till steg {up[0]['stage']}.")
        if drag:
            axis, sign, mm, _ = drag[0]
            where = (("åt höger", "åt vänster"), ("lågt", "högt"))[axis][sign < 0]
            text.append(f"Det tydligaste att jobba med är att pilarna går {where}" + (f", i snitt {round(mm)} mm." if mm else "."))
        elif len(text) < 2:
            text.append("Jämnheten kommer av att göra samma sak många gånger.")
        measured = [k for k in now if k["stage"]]
        if measured:
            weak = min(measured, key=lambda k: (k["stage"], k["n"]))
            nxt = {"title": f"Nästa pass: {weak['name'].lower()}", "text": f"Där ligger du på steg {weak['stage']}, så det är där du vinner mest."}
        else:
            nxt = {"title": "Nästa pass: kalibrering", "text": "Kasta klart kalibreringen så får du egna mål."}
        return {"headline": headline, "text": " ".join(text[:3]), "facts": facts, "skills": after, "next": nxt, "darts": darts}
