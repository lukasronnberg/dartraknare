"""Spellägena Cricket, Around the Clock och Killer. Partylägena finns i party.py.

Precis som i 501 sparas bara rundorna med pilar, och ställningen räknas alltid ut från början.
"""

import random
from dataclasses import asdict, dataclass, field, replace

from .game import Match, Player, State

NUMBERS = (20, 19, 18, 17, 16, 15, 25)  # cricket
TARGETS = [str(n) for n in range(1, 21)] + ["25", "BULL"]  # around the clock
RING = {"S": 1, "D": 2, "T": 3}


@dataclass
class Rules:
    mode: str
    beginner: bool = False
    cutthroat: bool = False  # cricket
    jump: bool = False  # clock
    whole: bool = False  # killer: hela fältet räknas, inte bara dubbeln
    lives: int = 3  # killer, limbo
    numbers: list = field(default_factory=list)  # slumpade nummer: killer, derby, trerad
    rounds: int = 8  # erovra
    length: int = 15  # derby
    jumps: dict = field(default_factory=dict)  # ormar: {"från": till}
    fields: dict = field(default_factory=dict)  # derby: {"nummer": spelarens plats eller sort}
    minutes: int = 5  # zombie, 0 = oändligt
    pace: int = 2  # zombie: 1 lugnt, 3 tufft
    night: int = 1  # zombie: regelversion. Sparade nätter utan den räknas med de gamla reglerna


@dataclass
class ModeState(State):
    extra: list = field(default_factory=list)  # lägets ställning, en dict per spelare
    shared: dict = field(default_factory=dict)  # det som inte hör till en spelare


def _split(name):
    """Fält till (nummer, märken). Miss ger (0, 0)."""
    if name == "MISS":
        return 0, 0
    if name in ("25", "BULL"):
        return 25, 2 if name == "BULL" else 1
    return int(name[1:]), RING[name[0]]


class _Mode(Match):
    mode = ""
    least = 1  # minsta antal spelare

    def __init__(self, names, rules=None, seed=None):
        super().__init__(names, rules or Rules(self.mode))

    def to_json(self):
        return super().to_json() | {"mode": self.mode}

    @classmethod
    def from_json(cls, d):
        m = cls(d["names"], Rules(**d["rules"]))
        m.turns, m.finished = d["turns"], d["finished"]
        return m

    def state(self):
        s = ModeState([Player(n, 0) for n in self.names], extra=[self._start(i) for i in range(len(self.names))])
        self._init(s)
        for i, turn in enumerate(self.turns):
            closed = i < len(self.turns) - 1 or self.finished
            self._play(s, turn, closed)
            if s.result == "match":
                break  # inget efter vinsten räknas
            if closed:
                self._advance(s)
        return s

    def _play(self, s, turn, closed):
        p = s.players[s.current]
        s.turn, s.score, used, done = [], 0, 0, False
        for d in turn:
            counted, points, effect, rank = not done and used < 3, 0, "", 0
            if counted:
                used += 1
                points, effect, rank = self._dart(s, d["field"])
                s.score += points
                s.winner = self._winner(s)
                if s.winner is not None:
                    s.result = "match"
                done = s.result is not None or self._stop(s)
            s.turn.append({**d, "points": points, "counted": counted, "effect": effect, "rank": rank})
        s.full = done or used >= 3
        if s.result is None and (s.full or closed):
            self._end(s, closed)
            if s.winner is not None:
                s.result, s.full = "match", True
        # En stängd runda räknas som tre pilar, om den inte tog slut i förtid.
        thrown = used if done or not closed else 3
        p.darts += thrown
        p.leg_darts += thrown
        if s.full or closed:
            p.last = s.score
        if s.result == "match":
            s.players[s.winner].legs += 1
            s.players[s.winner].sets += 1

    def _advance(self, s):
        for _ in s.players:
            s.current = (s.current + 1) % len(s.players)
            if not self._out(s, s.current):
                break
        s.turn, s.score, s.full = [], 0, False

    def _out(self, s, i):
        return False

    def _init(self, s):
        pass

    def _stop(self, s):
        """Sant om rundan tog slut före tredje pilen."""
        return self._out(s, s.current)

    def _end(self, s, closed):
        """Rundan är full eller stängd. Får sätta s.winner."""

    def _total(self, s):
        total = sum(d["rank"] for d in s.turn if d["counted"])
        good = 2 if self.rules.beginner else 3
        return "cheer" if total >= good + 3 else "clap" if total >= good else ""


class Cricket(_Mode):
    mode = "cricket"

    def _start(self, i):
        return {"marks": {str(n): 0 for n in NUMBERS}}

    def _dart(self, s, name):
        number, hits = _split(name)
        if number not in NUMBERS:
            return 0, "", 0
        key, me = str(number), s.current
        have = s.extra[me]["marks"][key]
        new = min(3 - have, hits)
        s.extra[me]["marks"][key] = have + new
        open_for = [i for i in range(len(s.players)) if i != me and s.extra[i]["marks"][key] < 3]
        points = (hits - new) * number if open_for else 0
        for i in (open_for if self.rules.cutthroat else [me]) if points else []:
            s.players[i].points += points
        closed = new and have + new == 3
        big = 3 if points >= 40 else 2 if points else 0
        if closed:
            return points, f"Stängt! +{points}" if points else "Stängt!", 3
        if points:
            return points, f"+{points}", big
        if not new:
            return 0, "", 0
        return 0, "1 märke" if new == 1 else f"{new} märken", new

    def _closed(self, s, i):
        return all(v >= 3 for v in s.extra[i]["marks"].values())

    def _winner(self, s):
        best = (min if self.rules.cutthroat else max)(p.points for p in s.players)
        order = [s.current, *range(len(s.players))]  # kastaren går före vid lika
        return next((i for i in order if s.players[i].points == best and self._closed(s, i)), None)

    def board(self, s):
        players = [{"marks": dict(e["marks"]), "points": p.points} for e, p in zip(s.extra, s.players)]
        closed = [n for n in NUMBERS if all(e["marks"][str(n)] >= 3 for e in s.extra)]
        return {"numbers": list(NUMBERS), "players": players, "closed": closed}

    def _aim(self, s):
        me = s.current
        mine = s.extra[me]["marks"]
        others = [i for i in range(len(s.players)) if i != me]
        scoring = [n for n in NUMBERS if mine[str(n)] >= 3 and any(s.extra[i]["marks"][str(n)] < 3 for i in others)]
        closing = [n for n in NUMBERS if mine[str(n)] < 3]
        points = [s.players[i].points for i in others]
        behind = bool(points) and (s.players[me].points > min(points) if self.rules.cutthroat else s.players[me].points < max(points))
        pick = scoring if scoring and (behind or not closing) else closing or scoring
        if not pick:
            return None
        return "BULL" if pick[0] == 25 else f"T{pick[0]}"

    def _tension(self, s):
        need = [sum(3 - v for v in e["marks"].values()) for e in s.extra]
        level = 0.7 * max(1 - n / 21 for n in need) ** 2
        if need[s.current] <= 3 * (3 - len(s.turn)):
            level += 0.3  # kan stänga allt i den här rundan
        return level


class Clock(_Mode):
    mode = "clock"

    def _start(self, i):
        return {"pos": 0, "hits": 0}

    def _dart(self, s, name):
        e = s.extra[s.current]
        target = TARGETS[e["pos"]]
        number, hits = _split(name)
        if target == "BULL":
            ok, step = name == "BULL", 1
        else:
            ok = number == int(target)
            step = hits if self.rules.jump and number != 25 else 1
        if not ok:
            return 0, "", 0
        e["hits"] += 1
        # Hopp går aldrig förbi bull, den måste alltid träffas.
        e["pos"] = len(TARGETS) if target == "BULL" else min(e["pos"] + step, len(TARGETS) - 1)
        return 0, f"{step} steg!" if step > 1 else "Träff!", 3 if step > 1 else 2

    def _winner(self, s):
        return s.current if s.extra[s.current]["pos"] >= len(TARGETS) else None

    def board(self, s):
        players = [{"pos": e["pos"], "hits": e["hits"], "darts": p.darts} for e, p in zip(s.extra, s.players)]
        return {"targets": list(TARGETS), "players": players}

    def _aim(self, s):
        pos = s.extra[s.current]["pos"]
        if pos >= len(TARGETS):
            return None
        target = TARGETS[pos]
        return target if pos >= 20 else f"{'T' if self.rules.jump else 'S'}{target}"

    def _tension(self, s):
        level = 0.6 * max(e["pos"] / len(TARGETS) for e in s.extra) ** 2
        left = len(TARGETS) - s.extra[s.current]["pos"]
        if left <= 3 - len(s.turn):
            level += 0.4
        return level


class Killer(_Mode):
    mode = "killer"
    least = 2

    def __init__(self, names, rules=None, seed=None):
        super().__init__(names, rules)
        if len(self.rules.numbers) != len(self.names):
            self.rules = replace(self.rules, numbers=random.Random(seed).sample(range(1, 21), len(self.names)))

    @property
    def ring(self):
        return "S" if self.rules.whole else "D"

    def _start(self, i):
        return {"number": self.rules.numbers[i], "lives": self.rules.lives, "killer": False, "out": False}

    def _out(self, s, i):
        return s.extra[i]["out"]

    def _dart(self, s, name):
        if name in ("MISS", "25", "BULL") or not (self.rules.whole or name[0] == "D"):
            return 0, "", 0
        number, me = int(name[1:]), s.extra[s.current]
        hit = next((i for i, e in enumerate(s.extra) if e["number"] == number and not e["out"]), None)
        if hit is None:
            return 0, "", 0
        if hit == s.current and not me["killer"]:
            me["killer"] = True
            return 0, "Killer!", 3
        if not me["killer"]:
            return 0, "", 0
        e, who = s.extra[hit], s.players[hit].name
        e["lives"] -= 1
        e["out"] = e["lives"] <= 0
        rank = 0 if hit == s.current else 4 if e["out"] else 3  # eget liv jublar ingen åt
        return 0, f"{who} ute!" if e["out"] else f"−1 liv för {who}", rank

    def _winner(self, s):
        alive = [i for i, e in enumerate(s.extra) if not e["out"]]
        return alive[0] if len(alive) == 1 else None

    def board(self, s):
        return {"players": [dict(e) for e in s.extra]}

    def _aim(self, s):
        me = s.extra[s.current]
        if not me["killer"]:
            return f"{self.ring}{me['number']}"
        others = [e for i, e in enumerate(s.extra) if i != s.current and not e["out"]]
        if not others:
            return None
        return f"{self.ring}{min(others, key=lambda e: (not e['killer'], e['lives']))['number']}"

    def _tension(self, s):
        alive = [(i, e) for i, e in enumerate(s.extra) if not e["out"]]
        level = 0.3 * 2 / max(2, len(alive))
        if s.extra[s.current]["killer"] and any(e["lives"] == 1 for i, e in alive if i != s.current):
            level += 0.4
        if len(alive) == 2 and any(e["lives"] == 1 for _, e in alive) and any(e["killer"] for _, e in alive):
            level += 0.3
        return level


MODES = {"cricket": Cricket, "clock": Clock, "killer": Killer}


def make(mode, names, options=None, seed=None):
    """En ny match från rådata ur HTTP, eller None om något är fel."""
    options = {} if options is None else options
    if not isinstance(mode, str) or mode not in MODES or not isinstance(options, dict):
        return None
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        return None
    names = [n.strip()[:16] for n in names if n.strip()]
    if not MODES[mode].least <= len(names) <= 8:
        return None
    flags = {k: options.get(k, False) for k in ("beginner", "cutthroat", "jump", "whole")}
    allowed = {"lives": (range(1, 6), 3), "rounds": ((5, 8, 12), 8), "length": ((10, 15, 20), 15), "minutes": ((0, 3, 5, 8), 5), "pace": ((1, 2, 3), 2)}
    numbers = {k: options.get(k, default) for k, (_, default) in allowed.items()}
    if not all(isinstance(v, bool) for v in flags.values()) or not all(type(v) is int and v in allowed[k][0] for k, v in numbers.items()):
        return None
    return MODES[mode](names, Rules(mode, **flags, **numbers, night=5), seed)


def load(data):
    """Läs en sparad match. Utan "mode" är det en vanlig 501."""
    mode = data.get("mode")
    if mode is None:
        return Match.from_json(data)
    return MODES[mode].from_json(data) if mode in MODES else None


def aim(match, state):
    """Fältet att sikta på nu, eller None."""
    return None if state.result or state.full else match._aim(state)


def tension(match, state):
    """0 = avslappnat, 1 = alla håller andan."""
    return 0.0 if state.result else round(min(1.0, match._tension(state)), 2)


from . import party, zombie  # noqa: E402, F401  (sist: de lägger in sina lägen i MODES)
from .publik import on_hit, on_total, row, stake  # noqa: E402, F401
