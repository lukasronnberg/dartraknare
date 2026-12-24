"""Reglerna för 301/501/701 med legs och sets.

Matchen sparas som en lista av rundor med pilar. Ställningen räknas alltid ut från början,
så en rättad eller ångrad pil slår igenom överallt.
"""

from dataclasses import asdict, dataclass, field
from functools import lru_cache

from .calibration import points_for

# Dubblar i den ordning spelare helst vill lämna dem
DOUBLES = [20, 16, 18, 12, 10, 8, 14, 4, 6, 19, 17, 15, 13, 11, 9, 7, 5, 3, 2, 1]


@dataclass
class Rules:
    start: int = 501
    legs: int = 3  # vunna leg för ett set
    sets: int = 1  # vunna set för matchen
    double_in: bool = False
    double_out: bool = True
    beginner: bool = False  # snällare publik som jublar för lägre poäng


def is_double(name):
    return name == "BULL" or name.startswith("D")


def _finishers(double_out):
    out = [(f"D{n}", 2 * n, i) for i, n in enumerate(DOUBLES)] + [("BULL", 50, 9)]
    if not double_out:
        out = [(f"S{n}", n, 0) for n in range(1, 21)] + [("25", 25, 6)] + [(f, p, c + 8) for f, p, c in out]
        out += [(f"T{n}", 3 * n, 8 + (20 - n)) for n in range(1, 21)]
    return out


SETUPS = (
    [(f"T{n}", 3 * n, 20 - n if n > 14 else 16 - n / 2) for n in range(20, 0, -1)]
    + [(f"S{n}", n, 1 + (20 - n) / 10) for n in range(20, 0, -1)]
    + [("25", 25, 8), ("BULL", 50, 9)]
)


@lru_cache(None)
def _route(left, darts, double_out):
    best = None
    for name, points, cost in _finishers(double_out):
        if points == left and (best is None or cost < best[0]):
            best = cost, (name,)
    if best or darts == 1:
        return best
    for n in range(2, darts + 1):
        for name, points, cost in SETUPS:
            rest = _route(left - points, n - 1, double_out) if left - points > 0 else None
            if rest and (best is None or cost + rest[0] < best[0]):
                best = cost + rest[0], (name, *rest[1])
        if best:
            return best
    return None


def checkout(left, darts=3, double_out=True):
    """Föreslagen utgång som en lista av fält, eller None om det inte går."""
    if left < 1 or left > 60 * darts or darts < 1:
        return None
    found = _route(left, darts, double_out)
    return list(found[1]) if found else None


@dataclass
class Player:
    name: str
    left: int
    legs: int = 0
    sets: int = 0
    opened: bool = True
    points: int = 0
    darts: int = 0
    s180: int = 0
    s140: int = 0
    s100: int = 0
    best_out: int = 0
    last: int | None = None
    leg_darts: int = 0


@dataclass
class State:
    players: list
    current: int = 0
    starter: int = 0
    leg: int = 1  # i setet
    set: int = 1
    turn: list = field(default_factory=list)  # [{id, field, points, counted, mm}]
    score: int = 0  # rundans summa, 0 vid bust
    before: int = 0  # kvar när rundan började
    result: str | None = None  # bust, leg, set, match
    full: bool = False  # inga fler pilar räknas i rundan
    winner: int | None = None


class Match:
    def __init__(self, names, rules=None):
        self.names, self.rules = list(names), rules or Rules()
        self.turns = [[]]  # sista rundan är den öppna
        self.finished = False  # sant när sista rundan är stängd efter matchvinst

    def to_json(self):
        return {"names": self.names, "rules": asdict(self.rules), "turns": self.turns, "finished": self.finished}

    @classmethod
    def from_json(cls, d):
        m = cls(d["names"], Rules(**d["rules"]))
        m.turns, m.finished = d["turns"], d["finished"]
        return m

    # --- ändringar

    def add(self, dart_id, name, mm=None, lean=None):
        """Lägg till en pil i rundan. Falskt om rundan redan är slut."""
        if self.finished or self.state().full:
            return False
        self.turns[-1].append({"id": dart_id, "field": name, "mm": mm, "lean": lean})
        return True

    def find(self, dart_id):
        """Bara den här och förra rundan går att ändra."""
        return next(((t, d) for t in self.turns[-2:] for d in t if d["id"] == dart_id), None)

    def correct(self, dart_id, name, mm=None):
        found = self.find(dart_id)
        if not found:
            return False
        found[1].update(field=name, mm=mm)
        return True

    def remove(self, dart_id):
        found = self.find(dart_id)
        if not found:
            return False
        found[0].remove(found[1])
        return True

    def end_turn(self):
        if self.finished:
            return
        if self.state().result == "match":
            self.finished = True
        else:
            self.turns.append([])

    def reopen(self):
        """Gå tillbaka till förra rundan."""
        if self.finished:
            self.finished = False
        elif len(self.turns) > 1 and not self.turns[-1]:
            self.turns.pop()
        else:
            return False
        return True

    # --- uträkning

    def state(self):
        r = self.rules
        s = State([Player(n, r.start, opened=not r.double_in) for n in self.names])
        for i, turn in enumerate(self.turns):
            closed = i < len(self.turns) - 1 or self.finished
            self._play(s, turn, closed)
            if closed and s.result != "match":
                self._advance(s)
        return s

    def _play(self, s, turn, closed):
        r, p = self.rules, s.players[s.current]
        s.before, s.result, s.turn, s.score, s.winner = p.left, None, [], 0, None
        left, opened, used = p.left, p.opened, 0
        for d in turn:
            points, counted = points_for(d["field"]), s.result is None and used < 3
            if counted:
                used += 1
                opened = opened or is_double(d["field"])
                if opened:
                    left -= points
                else:
                    points = 0
                if left == 0 and (is_double(d["field"]) or not r.double_out):
                    s.result = "leg"
                elif left < (2 if r.double_out else 1):
                    s.result = "bust"
            s.turn.append({**d, "points": points if counted else 0, "counted": counted})
        s.full = s.result is not None or used >= 3
        if s.result == "bust":
            left, opened = p.left, p.opened
        s.score = p.left - left
        p.left, p.opened = left, opened
        # En stängd runda räknas som tre pilar även om missar aldrig syntes.
        thrown = used if s.result == "leg" or not closed else 3
        p.darts += thrown
        p.leg_darts += thrown
        p.points += s.score
        if s.full or closed:
            p.last = s.score
            p.s180 += s.score == 180
            p.s140 += 140 <= s.score < 180
            p.s100 += 100 <= s.score < 140
        if s.result == "leg":
            s.winner = s.current
            p.best_out = max(p.best_out, s.score)
            p.legs += 1
            if p.legs >= r.legs:
                p.sets += 1
                s.result = "match" if p.sets >= r.sets else "set"

    def _advance(self, s):
        n, r = len(s.players), self.rules
        if s.result in ("leg", "set"):
            if s.result == "set":
                s.set, s.leg = s.set + 1, 1
            else:
                s.leg += 1
            s.starter = s.current = (s.set - 1 + s.leg - 1) % n
            for p in s.players:
                p.left, p.opened, p.leg_darts, p.last = r.start, not r.double_in, 0, None
                if s.result == "set":
                    p.legs = 0
        else:
            s.current = (s.current + 1) % n
        s.turn, s.score, s.result, s.full, s.winner = [], 0, None, False, None
        s.before = s.players[s.current].left
