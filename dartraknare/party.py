"""Partylägena Erövra, Derby, Riv tornet, Ormar och stegar, Limbo och Tre i rad.

Som i övriga lägen räknas allt om från rundorna. Bara slumpen (nummer, bana) sparas i reglerna.
`_aim(s, weak)` ger siktet, där weak betyder att en svag spelare väljer säkrare.
"""

import math
import random
from dataclasses import replace

from .calibration import SECTORS, points_for
from .game import checkout
from .lagen import MODES, _Mode, _split

FIELDS = 20
WIN_FIELDS = 11  # erovra
EXTRA_ROUNDS = 5
HEIGHT = 180  # tornet
SIZE = 36  # ormar
STEPS = (1, 2, 3, 4, 6)
BAR = 60  # limbo
LINES = ((0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6))


class _Party(_Mode):
    def _start(self, i):
        return {}

    def _winner(self, s):
        return None

    def _advance(self, s):
        prev = s.current
        super()._advance(s)
        self._fresh(s, prev)

    def _fresh(self, s, prev):
        """Nollställ det som bara gäller en runda."""


# --- erövra


class Erovra(_Party):
    mode = "erovra"
    least = 2

    def _init(self, s):
        keys = [str(n) for n in range(1, FIELDS + 1)]
        s.shared = {"owner": dict.fromkeys(keys), "shield": dict.fromkeys(keys, 0), "done": 0, "last": []}

    def _fresh(self, s, prev):
        s.shared["done"] += 1
        s.shared["last"] = []

    def _mine(self, s, i):
        return [n for n, o in s.shared["owner"].items() if o == i]

    def _dart(self, s, name):
        me, owner, shield = s.current, s.shared["owner"], s.shared["shield"]
        number, w = _split(name)
        last = s.shared["last"] = []
        if name == "BULL":
            for n, o in owner.items():
                if o not in (None, me) and shield[n] > 1:
                    shield[n] -= 1
                    last.append({"field": n, "kind": "bomb"})
            return (0, "Bomb!", 3) if last else (0, "", 0)
        if name == "25":
            weak = [n for n in self._mine(s, me) if shield[n] < 3]
            if not weak:
                return 0, "", 0
            n = min(weak, key=shield.get)
            shield[n] += 1
            last.append({"field": n, "kind": "defend"})
            return 0, "+1 sköld", 1
        if not number:
            return 0, "", 0
        n = str(number)
        had, who = shield[n], owner[n]
        if who is None:
            owner[n], shield[n], kind, effect, rank = me, w, "claim", "Erövrat!", 2 if w == 1 else 3
        elif who == me:
            shield[n] = min(3, had + w)
            if shield[n] == had:
                return 0, "", 0
            kind, effect, rank = "defend", f"+{shield[n] - had} sköld", 1
        elif w >= had:
            owner[n], shield[n] = me, max(1, w - had)
            kind, effect, rank = "steal", f"Stulet från {s.players[who].name}!", 3
        else:
            shield[n] = had - w
            kind, effect, rank = "damage", f"−{w} sköld för {s.players[who].name}", 2
        last.append({"field": n, "kind": kind})
        return 0, effect, rank

    def _winner(self, s):
        return s.current if len(self._mine(s, s.current)) >= WIN_FIELDS else None

    def _standing(self, s, i):
        """(fält, sköldar, längsta kedja av grannar på tavlan)"""
        mine = self._mine(s, i)
        chain = run = 0
        for n in SECTORS * 2:  # två varv, kedjan kan gå förbi 20
            run = run + 1 if str(n) in mine else 0
            chain = max(chain, run)
        return len(mine), sum(s.shared["shield"][n] for n in mine), min(chain, len(mine))

    def _end(self, s, closed):
        n, turns = len(s.players), s.shared["done"] + 1
        over = turns // n - self.rules.rounds  # antal spelade extrarundor
        if turns % n or over < 0:
            return
        standing = [self._standing(s, i) for i in range(n)]
        best = [i for i in range(n) if standing[i] == max(standing)]
        if len(best) == 1 or over >= EXTRA_ROUNDS:
            s.winner = best[0]

    def board(self, s):
        round_ = s.shared["done"] // len(s.players) + 1
        players = [dict(zip(("fields", "shields", "chain"), self._standing(s, i))) for i in range(len(s.players))]
        return {"round": round_, "rounds": self.rules.rounds, "extra": round_ > self.rules.rounds, "owner": dict(s.shared["owner"]),
                "shield": dict(s.shared["shield"]), "players": players, "last": [dict(e) for e in s.shared["last"]]}

    def _choices(self, s):
        """(värde, nummer), bäst först: stjäl, erövra, försvara."""
        me, owner, shield = s.current, s.shared["owner"], s.shared["shield"]
        free = None in owner.values()
        out = []
        for i, number in enumerate(SECTORS):
            n = str(number)
            who = owner[n]
            if who is None:
                value = 7
            elif who == me:
                value = (0, 5 if free else 8, 2, 0)[shield[n]]
            else:
                value = (0, 10, 8, 6)[shield[n]] + len(self._mine(s, who)) / 10
            neighbours = sum(owner[str(SECTORS[(i + k) % FIELDS])] == me for k in (-1, 1))
            out.append((value + 0.4 * neighbours, number))
        return sorted(out, key=lambda c: -c[0])

    def _aim(self, s, weak=False):
        return f"{'S' if weak else 'T'}{self._choices(s)[0][1]}"

    def _tension(self, s):
        most = max(len(self._mine(s, i)) for i in range(len(s.players)))
        done = min(1.0, (s.shared["done"] + 1) / (self.rules.rounds * len(s.players)))
        return max(0.8 * (most / WIN_FIELDS) ** 2, 0.8 * done**3) + (0.2 if most >= WIN_FIELDS - 1 else 0)


# --- derby

FENCE = 5  # var femte steg är ett staket: den som hoppat det kan inte skickas tillbaka förbi
OWN = {2: 3, 3: 2, 4: 2}  # egna fält per spelare, annars ett
SPECIAL = {"gasa": 4, "sno": 4, "bromsa": 4}  # du fram, ta stegen från ledaren, ledaren bakåt


def _spread(n, rng):
    """Fält till de tävlande och specialfälten, utspridda så att samma sort aldrig ligger bredvid varandra."""
    kinds = [i for i in range(n) for _ in range(OWN.get(n, 1))] + [k for k, many in SPECIAL.items() for _ in range(many)]
    while True:
        left, ring = kinds + [None] * (FIELDS - len(kinds)), []
        while left:
            free = [k for k in left if k is None or not ring or k != ring[-1]]
            if not free:
                break
            ring.append(rng.choice(free))
            left.remove(ring[-1])
        if not left and (ring[0] is None or ring[0] != ring[-1]):
            return {str(number): k for number, k in zip(SECTORS, ring) if k is not None}


class Derby(_Party):
    mode = "derby"
    least = 2

    def __init__(self, names, rules=None, seed=None):
        super().__init__(names, rules)
        if not self.rules.fields:
            if len(self.rules.numbers) == len(self.names):  # sparad innan specialfälten fanns
                self.rules = replace(self.rules, fields={str(n): i for i, n in enumerate(self.rules.numbers)})
            else:
                self.rules = replace(self.rules, fields=_spread(len(self.names), random.Random(seed)))

    def _start(self, i):
        return {"pos": 0, "moved": 0, "safe": 0}

    def _fresh(self, s, prev):
        for e in s.extra:
            e["moved"] = 0

    def _ranked(self, s):
        """Motståndarna, ledaren först. Vid lika går den som kastar härnäst före."""
        n = len(s.players)
        return sorted(((s.current + k) % n for k in range(1, n)), key=lambda i: -s.extra[i]["pos"])

    def _move(self, s, i, steps):
        """Hur långt det faktiskt blev: aldrig bakom senaste staketet eller förbi målet."""
        e = s.extra[i]
        new = max(e["safe"], min(self.rules.length, e["pos"] + steps))
        e["safe"] = max(e["safe"], new // FENCE * FENCE)
        e["moved"], e["pos"] = new - e["pos"], new
        return e["moved"]

    def _dart(self, s, name):
        number, w = _split(name)
        self._fresh(s, s.current)
        me, kind = s.current, "gasa" if number == 25 else self.rules.fields.get(str(number))
        if kind is None:
            return 0, "", 0
        if kind in ("gasa", me):
            self._move(s, me, w)
            return 0, f"{w} steg fram!", min(3, w + 1)
        ranked = self._ranked(s)
        if kind == "sno":
            took = -self._move(s, ranked[0], -w)
            if not took:
                return 0, "Ledaren är säker", 1
            self._move(s, me, took)
            return 0, f"Snor {took} av {s.players[ranked[0]].name}!", min(4, 2 + took)
        if kind == "bromsa":
            back = -self._move(s, ranked[0], -w)
            return (0, f"{s.players[ranked[0]].name} backar {back}", min(3, 1 + back)) if back else (0, "Ledaren är säker", 1)
        return 0, f"Oj! {s.players[kind].name} får {self._move(s, kind, w)}", 0  # en motståndares fält flyttar motståndaren

    def _winner(self, s):
        order = [s.current, *range(len(s.players))]
        return next((i for i in order if s.extra[i]["pos"] >= self.rules.length), None)

    def board(self, s):
        mine = lambda i: [n for n in SECTORS if self.rules.fields.get(str(n)) == i]
        return {"length": self.rules.length, "fence": FENCE, "fields": dict(self.rules.fields), "players": [{**e, "numbers": mine(i)} for i, e in enumerate(s.extra)]}

    def _value(self, s, number):
        """Vad en enkel i fältet är värd för den som kastar."""
        kind, ranked = self.rules.fields.get(str(number)), self._ranked(s)
        lead = s.extra[ranked[0]]["pos"]
        danger = 1.0 if lead >= self.rules.length - 3 and lead - s.extra[s.current]["pos"] >= 3 else 0.0
        loose = lead > s.extra[ranked[0]]["safe"]  # går det att skicka tillbaka ledaren?
        if kind is None:
            return 0.0
        if kind in ("gasa", s.current):
            return 1.0
        if kind == "sno":
            return 1.4 + danger if loose else 0.0
        if kind == "bromsa":
            return 0.6 + danger if loose else 0.0
        return -0.8 - (2 if s.extra[kind]["pos"] >= self.rules.length - 3 else 0)  # skänk inte bort segern

    def _aim(self, s, weak=False):
        value = [self._value(s, n) for n in SECTORS]
        # Grannarna räknas med, för pilen hamnar ofta bredvid
        best = max(range(FIELDS), key=lambda i: value[i] + (0.45 if weak else 0.2) * (value[i - 1] + value[(i + 1) % FIELDS]))
        return f"{'S' if weak else 'T'}{SECTORS[best]}"

    def _tension(self, s):
        level = 0.6 * (max(e["pos"] for e in s.extra) / self.rules.length) ** 2
        if self.rules.length - s.extra[s.current]["pos"] <= 3 * (3 - len(s.turn)):
            level += 0.4
        return level


# --- riv tornet


class Tornet(_Party):
    mode = "tornet"

    def _init(self, s):
        s.shared = {"fell": False}

    def _start(self, i):
        return {"left": HEIGHT, "before": HEIGHT}

    def _fresh(self, s, prev):
        s.shared["fell"] = False
        s.extra[prev]["before"] = s.extra[prev]["left"]

    def _stop(self, s):
        return s.shared["fell"]

    def _dart(self, s, name):
        e, points = s.extra[s.current], points_for(name)
        if points > e["left"]:
            e["left"], s.score, s.shared["fell"] = e["before"], 0, True
            return 0, "Ras!", 0
        if not points:
            return 0, "", 0
        e["left"] -= points
        return points, f"−{points}" if e["left"] else "Tornet är rivet!", 3 if points >= 40 else 2 if points >= 20 else 1

    def _winner(self, s):
        return s.current if s.extra[s.current]["left"] == 0 else None

    def board(self, s):
        return {"height": HEIGHT, "players": [dict(e) for e in s.extra]}

    def _aim(self, s, weak=False):
        left = s.extra[s.current]["left"]
        if weak:
            return "S20" if left > 20 else f"S{left}"
        route = checkout(left, max(1, 3 - len(s.turn)), False)
        if route:
            return route[0]
        return "T20" if left > 60 else f"S{max(1, min(20, left - 20))}"

    def _tension(self, s):
        level = 0.6 * (1 - min(e["left"] for e in s.extra) / HEIGHT) ** 2
        if checkout(s.extra[s.current]["left"], max(1, 3 - len(s.turn)), False):
            level += 0.4
        return level


# --- ormar och stegar


def _reachable(jumps):
    """Sant om målet går att nå från varje ruta."""
    good = {SIZE}
    for _ in range(SIZE):
        for pos in range(SIZE):
            if any((SIZE if pos + k >= SIZE else jumps.get(pos + k, pos + k)) in good for k in STEPS):
                good.add(pos)
    return len(good) == SIZE + 1


def _middle(square):
    """Rutans mitt i banans bild (9 x 4 rutor, 132 x 134 per ruta, varannan rad åt andra hållet)."""
    row, col = divmod(square - 1, 9)
    return (8 - col if row % 2 else col) * 132.0, -row * 134.0


def _gap(a, b, c, d):
    """Minsta avståndet mellan två sträckor."""
    def point(p, q, r):
        dx, dy = r[0] - q[0], r[1] - q[1]
        t = max(0, min(1, ((p[0] - q[0]) * dx + (p[1] - q[1]) * dy) / (dx * dx + dy * dy)))
        return math.hypot(p[0] - q[0] - t * dx, p[1] - q[1] - t * dy)

    def side(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    if side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0:
        return 0.0
    return min(point(a, c, d), point(b, c, d), point(c, a, b), point(d, a, b))


LADDERS, SNAKES, CLEAR = 4, 3, 100  # så många ryms utan att banan blir rörig


def _track(rng):
    """Fyra stegar och tre ormar som aldrig korsar eller trängs med varandra."""
    while True:
        jumps, lines = {}, []
        for _ in range(400):
            if len(jumps) == LADDERS + SNAKES:
                break
            a = rng.randint(2, SIZE - 4)  # inga ormar precis före målet
            b = a + (rng.randint(5, 14) if len(jumps) < LADDERS else -rng.randint(4, 8))
            if not 1 <= b < SIZE:
                continue
            p, q = _middle(a), _middle(b)
            if p[1] == q[1] or abs(p[0] - q[0]) > 2 * 132:  # hellre branta än liggande
                continue
            if all(_gap(p, q, *line) >= CLEAR for line in lines):
                jumps[a] = b
                lines.append((p, q))
        starts = [k // 12 for k in jumps]
        if len(jumps) == LADDERS + SNAKES and len(set(starts)) == 3 and _reachable(jumps):  # något att hoppas på längs hela banan
            return {str(a): b for a, b in jumps.items()}


class Ormar(_Party):
    mode = "ormar"

    def __init__(self, names, rules=None, seed=None):
        super().__init__(names, rules)
        if not self.rules.jumps:
            self.rules = replace(self.rules, jumps=_track(random.Random(seed)))

    def _start(self, i):
        return {"pos": 0, "path": []}

    def _fresh(self, s, prev):
        for e in s.extra:
            e["path"] = []

    def _dart(self, s, name):
        e = s.extra[s.current]
        e["path"] = []
        step = {"MISS": 0, "25": 4, "BULL": 6}.get(name)
        step = _split(name)[1] if step is None else step
        if not step:
            return 0, "", 0
        start, land = e["pos"], min(SIZE, e["pos"] + step)
        end = self.rules.jumps.get(str(land), land)
        e["pos"], e["path"] = end, [start, land] + ([end] if end != land else [])
        if end > land:
            return 0, f"Stege upp till {end}!", 4 if end - land >= 7 else 3
        if end < land:
            return 0, f"Orm ner till {end}", 0
        return 0, "I mål!" if end == SIZE else f"{step} steg", 2 if step >= 3 else 1

    def _winner(self, s):
        return s.current if s.extra[s.current]["pos"] >= SIZE else None

    def board(self, s):
        return {"size": SIZE, "jumps": dict(self.rules.jumps), "players": [{"pos": e["pos"], "path": list(e["path"])} for e in s.extra]}

    def _aim(self, s, weak=False):
        pos = s.extra[s.current]["pos"]

        def value(option):
            step, cost = option[1], option[2] * (2 if weak else 1)
            land = pos + step
            end = SIZE if land >= SIZE else self.rules.jumps.get(str(land), land)
            return (100 if end == SIZE else end - pos) - cost

        # (sikte, steg, hur svårt)
        return max((("S20", 1, 0), ("D20", 2, 1.5), ("T20", 3, 1.5), ("25", 4, 2), ("BULL", 6, 3)), key=value)[0]

    def _tension(self, s):
        level = 0.6 * (max(e["pos"] for e in s.extra) / SIZE) ** 2
        if SIZE - s.extra[s.current]["pos"] <= 6:
            level += 0.4
        return level


# --- limbo


class Limbo(_Party):
    mode = "limbo"
    least = 2

    def _init(self, s):
        # now = den här rundans utfall, last = senast avslutade rundans
        s.shared = {"bar": BAR, "sum": 0, "now": None, "last": None}

    def _start(self, i):
        return {"lives": self.rules.lives, "out": False}

    def _fresh(self, s, prev):
        s.shared.update(sum=0, now=None)

    def _out(self, s, i):
        return s.extra[i]["out"]

    def _stop(self, s):
        return s.shared["now"] == "fail"

    def _fail(self, s):
        e = s.extra[s.current]
        e["lives"] -= 1
        e["out"] = e["lives"] <= 0
        s.shared.update(bar=BAR, now="fail", last="fail")

    def _dart(self, s, name):
        value = 20 if name == "MISS" else points_for(name)
        s.shared["sum"] += value
        if s.shared["sum"] >= s.shared["bar"]:
            self._fail(s)
            return value, f"{s.players[s.current].name} ute!" if s.extra[s.current]["out"] else "Ribban river!", 0
        if name == "MISS":
            return value, "Miss = 20", 0
        rank = 2 if value <= 3 else 1 if value <= 10 else 0
        return value, f"+{value}" if rank else "", rank

    def _end(self, s, closed):
        if s.shared["now"] is None:
            missing = 3 - sum(d["counted"] for d in s.turn)  # okastade pilar är 20
            total = s.shared["sum"] = s.shared["sum"] + 20 * missing
            if total >= s.shared["bar"]:
                self._fail(s)
            else:
                bar = total if total > 3 else BAR
                s.shared.update(bar=bar, now="pass", last="pass")
                d = s.turn[-1] if not missing else None
                if d and d["field"] != "MISS":
                    d.update(effect=f"Klarat! Ribban {bar}", rank=max(2, d["rank"]))
        s.winner = self._winner(s)

    def _winner(self, s):
        alive = [i for i, e in enumerate(s.extra) if not e["out"]]
        return alive[0] if len(alive) == 1 else None

    def _total(self, s):
        if s.shared["now"] != "pass":
            return ""
        return "cheer" if s.shared["sum"] <= (30 if self.rules.beginner else 20) else "clap"

    def board(self, s):
        return {"bar": s.shared["bar"], "start": BAR, "sum": s.shared["sum"], "players": [dict(e) for e in s.extra], "last": s.shared["last"]}

    def _aim(self, s, weak=False):
        # Ribba 4 är värst för nästa spelare (3 återställer), så sista pilen går gärna på 2:an
        if len(s.turn) == 2 and s.shared["sum"] == 2 and s.shared["bar"] > 4:
            return "S2"
        return "S2" if weak else "S1"  # S2 har snällare grannar än S1

    def _tension(self, s):
        level = 0.5 * (BAR - s.shared["bar"]) / BAR
        if s.extra[s.current]["lives"] == 1:
            level += 0.3
        if s.turn and s.shared["bar"] - s.shared["sum"] <= 20:
            level += 0.3
        return level


# --- tre i rad


class Trerad(_Party):
    mode = "trerad"
    least = 2

    def __init__(self, names, rules=None, seed=None):
        super().__init__(names, rules)
        if len(self.rules.numbers) != 8:
            self.rules = replace(self.rules, numbers=random.Random(seed).sample(range(1, 21), 8))

    def _targets(self):
        n = [str(x) for x in self.rules.numbers]
        return n[:4] + ["BULL"] + n[4:]

    def _init(self, s):
        s.shared = {"cells": [None] * 9, "line": None, "boards": 1, "last": None}

    def _fresh(self, s, prev):
        s.shared["last"] = None

    def _dart(self, s, name):
        number = _split(name)[0]
        target = "BULL" if number == 25 else str(number)
        targets, cells = self._targets(), s.shared["cells"]
        s.shared["last"] = None
        if target not in targets or cells[targets.index(target)] is not None:
            return 0, "", 0
        i, team = targets.index(target), s.current % 2
        cells[i], s.shared["last"] = team, i
        line = next((list(l) for l in LINES if all(cells[k] == team for k in l)), None)
        if line:
            s.shared["line"] = line
            return 0, "Tre i rad!", 4
        if None not in cells:
            s.shared["cells"] = [None] * 9
            s.shared["boards"] += 1
            return 0, "Fullt, ny bricka!", 1
        return 0, "Ruta tagen!", 3 if self._open(cells, team) else 2

    @staticmethod
    def _open(cells, team):
        """Rutor som ger laget tre i rad."""
        return [k for l in LINES for k in l if cells[k] is None and sum(cells[j] == team for j in l) == 2]

    def _winner(self, s):
        return s.current if s.shared["line"] else None

    def board(self, s):
        cells = [{"target": t, "team": c} for t, c in zip(self._targets(), s.shared["cells"])]
        teams = [list(range(k, len(s.players), 2)) for k in (0, 1)]
        return {"cells": cells, "line": s.shared["line"], "boards": s.shared["boards"], "teams": teams, "last": s.shared["last"]}

    def _aim(self, s, weak=False):
        cells, team = s.shared["cells"], s.current % 2

        def value(i):
            score = 100 * (i in self._open(cells, team)) + 50 * (i in self._open(cells, 1 - team))
            for line in LINES:
                if i in line:
                    have = [cells[k] for k in line if cells[k] is not None]
                    score += 0 if len(set(have)) > 1 else 1 + 2 * len(have)
            return score - (6 if i == 4 and weak else 2 if i == 4 else 0)  # bull är svårast

        i = max((i for i in range(9) if cells[i] is None), key=value)
        return "BULL" if i == 4 else f"S{self._targets()[i]}"

    def _tension(self, s):
        cells = s.shared["cells"]
        level = 0.3 * sum(c is not None for c in cells) / 9
        if self._open(cells, s.current % 2):
            level += 0.6
        elif self._open(cells, 1 - s.current % 2):
            level += 0.4
        return level


MODES.update({c.mode: c for c in (Erovra, Derby, Tornet, Ormar, Limbo, Trerad)})
