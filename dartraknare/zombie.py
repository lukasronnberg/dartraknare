"""Zombieläget: alla spelar tillsammans och håller puben mitt på tavlan tills solen går upp.

Zombierna kommer utifrån och går in mot bull, även medan pilarna hämtas. När en når fram smittas fältet,
och smittan sprider sig till grannarna. Ställningen räknas alltid om från början: varje pil sparar klockslaget "t",
och allt annat följer av slumpfröet. Därför går det att rätta och ångra som i andra lägen.
"""

import random
from dataclasses import replace

from .calibration import SECTORS
from .lagen import MODES, _split
from .party import _Party

LIMIT = 10  # så många smittade fält och puben faller
HOURS = 6  # midnatt till gryning
BREATH = 5.0  # sekunder innan den första kommer
# tempo: (sekunder mellan zombierna första timmen, sista timmen, sekunder in till puben, sekunder mellan smittspridning)
PACE = {1: (17.0, 11.0, 75.0, 60.0), 2: (13.0, 8.0, 60.0, 48.0), 3: (9.5, 5.5, 48.0, 36.0)}
STRETCH = {3: 0.8, 5: 1.35, 8: 1.85}  # längre nätter är glesare, annars hinner smittan alltid vinna
# sort: (träffar som behövs, gångtid jämfört med en vanlig)
KINDS = {"vanlig": (1, 1.0), "snabb": (1, 0.6), "stor": (3, 1.4), "jatte": (6, 1.8)}
SHOVE, HOLY = 0.2, 0.3  # så långt tillbaka de knuffas av ett nära skott och av 25


def schedule(seed, minutes, pace):
    """Hela nattens zombier: [(tid, sort, fälten i den ordning de provas)]."""
    rng, (first, last, _, _), length, slow = random.Random(seed), PACE[pace], minutes * 60, STRETCH[minutes]
    out, t, giant = [], BREATH, False
    while t < length - 6:
        night = t / length
        kind, roll = "vanlig", rng.random()
        if night >= 5 / 6 and not giant:
            kind, giant = "jatte", True
        elif night >= 1 / 3 and roll < 0.18:
            kind = "stor"
        elif night >= 1 / 6 and roll > 0.78:
            kind = "snabb"
        out.append((round(t, 2), kind, rng.sample(range(1, 21), 20)))
        t += (first + (last - first) * night) * slow * rng.uniform(0.8, 1.2)
    return out


def place(z, t):
    """Hur långt en zombie har kommit: 0 vid dubbelringen, 1 framme vid puben."""
    if z["kind"] == "smitta":
        return 1.0
    return min(1.0, z["p"] + (t - z["at"]) / z["walk"])


class Zombie(_Party):
    mode = "zombie"
    coop = True  # alla vinner eller förlorar tillsammans

    def __init__(self, names, rules=None, seed=None):
        super().__init__(names, rules)
        self.clock = 0.0  # spelade sekunder, pauser oräknade
        if len(self.rules.numbers) != 1:
            self.rules = replace(self.rules, numbers=[random.Random(seed).randrange(10**6)])
        self.plan = schedule(self.rules.numbers[0], self.rules.minutes, self.rules.pace)

    @property
    def length(self):
        return self.rules.minutes * 60.0

    def to_json(self):
        return super().to_json() | {"clock": round(self.clock, 2)}

    @classmethod
    def from_json(cls, d):
        m = super().from_json(d)
        m.clock = float(d.get("clock", 0))
        return m

    def add(self, dart_id, name, mm=None, lean=None):
        if not super().add(dart_id, name, mm, lean):
            return False
        self.turns[-1][-1]["t"] = round(self.clock, 2)
        return True

    # --- natten

    def _init(self, s):
        s.shared = {"t": 0.0, "next": 0, "id": 0, "fields": {}, "kills": 0, "worst": 0, "bites": [], "over": None}

    def _start(self, i):
        return {"kills": 0, "saves": 0}

    def _spawn(self, s, n, kind, t):
        hp, slow = KINDS[kind]
        s.shared["id"] += 1
        s.shared["fields"][n] = {"id": s.shared["id"], "kind": kind, "hp": hp, "max": hp, "p": 0.0, "at": t, "walk": PACE[self.rules.pace][2] * slow}

    def _run(self, s, until):
        """Låt tiden gå. Bara det som händer räknas ut, inget däremellan."""
        w, spread = s.shared, PACE[self.rules.pace][3] * STRETCH[self.rules.minutes]
        until = min(until, self.length)
        while not w["over"]:
            events = [(z["next"] if z["kind"] == "smitta" else z["at"] + (1 - z["p"]) * z["walk"], n) for n, z in w["fields"].items()]
            at, n = min(events, default=(1e9, 0))
            come = self.plan[w["next"]][0] if w["next"] < len(self.plan) else 1e9
            if min(at, come) > until:
                break
            if come <= at:
                _, kind, order = self.plan[w["next"]]
                w["next"] += 1
                free = next((k for k in order if k not in w["fields"]), None)
                if free:
                    self._spawn(s, free, kind, come)
                continue
            z = w["fields"][n]
            if z["kind"] != "smitta":
                w["id"] += 1
                w["fields"][n] = {"id": w["id"], "kind": "smitta", "hp": 2, "max": 2, "p": 1.0, "at": at, "walk": 0, "next": at + spread}
                w["bites"].append([round(at, 2), n])
                count = self._sick(s)
                w["worst"] = max(w["worst"], count)
                if count >= LIMIT:
                    w["over"], w["t"] = "lost", at
                continue
            z["next"] += spread
            i = SECTORS.index(n)
            for k in (1, -1) if z["id"] % 2 else (-1, 1):
                near = SECTORS[(i + k) % 20]
                if near not in w["fields"]:
                    self._spawn(s, near, "vanlig", at)
                    break
        if not w["over"]:
            w["t"] = max(w["t"], until)
            if w["t"] >= self.length:
                w["over"] = "won"

    @staticmethod
    def _sick(s):
        return sum(z["kind"] == "smitta" for z in s.shared["fields"].values())

    @staticmethod
    def _back(s, n, much):
        z = s.shared["fields"].get(n)
        if not z or z["kind"] == "smitta":
            return False
        z["p"], z["at"] = round(max(0.0, place(z, s.shared["t"]) - much), 4), s.shared["t"]
        return True

    def _hurt(self, s, n, w):
        """Ger "kill", "save" (smittan borta), "hurt" eller None."""
        z = s.shared["fields"].get(n)
        if not z:
            return None
        z["hp"] -= w
        if z["hp"] > 0:
            return "hurt"
        del s.shared["fields"][n]
        sick = z["kind"] == "smitta"
        s.extra[s.current]["saves" if sick else "kills"] += 1
        s.shared["kills"] += not sick
        return "save" if sick else "kill"

    def _dart(self, s, name):
        number, w = _split(name)
        fields, t = s.shared["fields"], s.shared["t"]
        if not number:
            return 0, "", 0
        if name == "BULL":
            hits = [self._hurt(s, n, 2) for n in list(fields)]
            down = sum(h in ("kill", "save") for h in hits)
            return (0, f"Granat! {down} nere", 4 if down > 1 else 3) if hits else (0, "", 0)
        if name == "25":
            moved = sum([self._back(s, n, HOLY) for n in list(fields)])
            return (0, "Alla backar!", 2) if moved else (0, "", 0)
        z = fields.get(number)
        if not z:
            i = SECTORS.index(number)
            near = [self._back(s, SECTORS[(i + k) % 20], SHOVE) for k in (-1, 1)]
            return (0, "Knuff!", 1) if any(near) else (0, "", 0)
        close, giant = place(z, t) >= 0.75, z["kind"] == "jatte"
        what = self._hurt(s, number, w)
        if what == "hurt":
            return 0, f"{z['hp']} träff{'ar' if z['hp'] > 1 else ''} kvar", 2
        if what == "save":
            return 0, "Fältet räddat!", 3
        return 0, "Jätten är nere!" if giant else "I sista stund!" if close else "Nere!", 4 if giant else 3 if close else 2

    def _play(self, s, turn, closed):
        s.turn, s.score, used, w = [], 0, 0, s.shared
        for d in turn:
            self._run(s, d.get("t", w["t"]))
            counted, effect, rank = used < 3 and not w["over"], "", 0
            if counted:
                used += 1
                _, effect, rank = self._dart(s, d["field"])
            s.turn.append({**d, "points": 0, "counted": counted, "effect": effect, "rank": rank})
        if turn is self.turns[-1]:
            self._run(s, self.clock)
        s.full = used >= 3 or bool(w["over"])
        p = s.players[s.current]
        p.darts += used
        p.leg_darts += used
        if w["over"]:
            s.result = "match"
            s.winner = 0 if w["over"] == "won" else None  # platsen betyder inget, laget vann

    # --- det som visas

    def board(self, s):
        w = s.shared
        fields = {str(n): {k: z[k] for k in ("id", "kind", "hp", "max", "p", "at", "walk")} for n, z in sorted(w["fields"].items())}
        return {"length": self.length, "limit": LIMIT, "sick": self._sick(s), "kills": w["kills"], "worst": w["worst"], "over": w["over"], "fields": fields,
                "hour": min(HOURS - 1, int(HOURS * w["t"] / self.length)), "players": [{**e, "darts": p.darts} for e, p in zip(s.extra, s.players)]}

    def _urgent(self, s):
        """(hur bråttom, nummer), värst först."""
        out = []
        for n, z in s.shared["fields"].items():
            left = (1 - place(z, s.shared["t"])) * z["walk"]
            out.append((left if z["kind"] != "smitta" else 22.0 + 3 * z["hp"], n))
        return sorted(out)

    def _aim(self, s, weak=False):
        for _, n in self._urgent(s):
            return f"{'T' if s.shared['fields'][n]['hp'] > 1 and not weak else 'S'}{n}"
        return None

    def _tension(self, s):
        near = max((place(z, s.shared["t"]) for z in s.shared["fields"].values() if z["kind"] != "smitta"), default=0)
        return 0.7 * self._sick(s) / LIMIT + 0.3 * near**3 + (0.2 if s.shared["t"] > self.length - 30 else 0)

    def _stake(self, s):
        """Bara när någon står på tröskeln, annars skulle publiken stöna hela natten."""
        near = [z for z in s.shared["fields"].values() if z["kind"] != "smitta" and place(z, s.shared["t"]) >= 0.85]
        return (0.8 if self._sick(s) >= LIMIT - 2 else 0.5) if near else 0.0

    def _total(self, s):
        return "clap" if sum(d["rank"] >= 2 for d in s.turn) == 3 else ""


MODES["zombie"] = Zombie
