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

LIMIT = {1: 10, 2: 5}  # så många smittade fält och puben faller, per regelversion
SICK = {1: 2, 2: 3}  # träffar för att rädda ett fält
HOURS = 6  # midnatt till gryning
BREATH = 5.0  # sekunder innan den första kommer
# tempo: (sekunder mellan zombierna första timmen, sista timmen, sekunder in till puben, sekunder mellan smittspridning)
PACE = {1: {1: (17.0, 11.0, 75.0, 60.0), 2: (13.0, 8.0, 60.0, 48.0), 3: (9.5, 5.5, 48.0, 36.0)},
        2: {1: (15.0, 10.0, 70.0, 65.0), 2: (12.0, 7.5, 60.0, 55.0), 3: (9.5, 6.0, 52.0, 45.0)}}
STRETCH = {1: {3: 0.8, 5: 1.35, 8: 1.85}, 2: {0: 1.0, 3: 0.86, 5: 1.13, 8: 1.36}}  # längre nätter är glesare, annars hinner smittan alltid vinna
# sort: (träffar som behövs, gångtid jämfört med en vanlig)
KINDS = {"vanlig": (1, 1.0), "snabb": (1, 0.6), "stor": (3, 1.4), "jatte": (6, 1.8)}
SHOVE, HOLY = 0.2, 0.3  # så långt tillbaka de knuffas av ett nära skott och av 25
REST, READY, PICKS = {2: 10.0, 3: 25.0}, 6.0, 3  # andrum mellan rundorna i det oändliga läget, hur snart nästa börjar efter sista pilen, och pilar som ger något
# Vad fälten ger i andrummet: låga nummer hjälper en gång, 11 till 15 i en runda och de högsta hela natten.
GIFTS = {**dict.fromkeys(range(1, 6), "stark"), 6: "bossa", 7: "bossa", 8: "skold", 9: "skold", 10: "lagning", 11: "tradrunda", 12: "tradrunda",
         13: "tungrunda", 14: "tungrunda", 15: "fyndrunda", 16: "staket", 17: "lakare", 18: "aska", 19: "tunga", 20: "liv", 25: "splitter"}
SKILLS = {"tunga": 4, "splitter": 3, "staket": 5, "aska": 4, "lakare": 2}  # högsta nivå
NAMES = {"stark": "Stark pil", "bossa": "Bössan laddad", "skold": "Sköld", "lagning": "Lagning", "tradrunda": "Taggtråd en runda", "tungrunda": "Tunga pilar en runda", "fyndrunda": "Fynd en runda",
         "staket": "Taggtråd", "lakare": "Läkare", "aska": "Åska", "tunga": "Tunga pilar", "splitter": "Splitter", "liv": "Extra liv"}
MOST_LIVES = 8
# Regelversion 5: andrummet har ingen klocka, och tavlan delas i fyra stora fält som höjer var sin egenskap. Samma ordning i zombie.js.
QUARTERS = (("skada", "Skada"), ("krit", "Kritisk"), ("kedja", "Kedja"), ("spridning", "Spridning"))  # kring 20, 6, 3 och 11
TOP, COST = 5, 3  # högsta nivå, och poäng för varje: enkel ger 1, dubbel 2 och trippel 3
CRIT, CRIT_TIMES, CHAIN, CHAIN_HIT, SPREAD, SPREAD_HIT = 0.15, 3, 0.2, 2, 0.15, 2  # chans per nivå, gånger skadan, chans per nivå, skada, chans per nivå, skada
START = 10.0  # sekunder från att pilarna är hämtade tills nästa runda börjar
COMBO, BOLT = 4, 2  # så många pilar i rad som gör nytta ger en blixt, och så hårt slår den
# Avvägt med simulerade nätter: att alltid jaga sakerna ska ungefär gå jämnt ut mot pilarna det kostar.
# saker som ligger på lediga fält: skölden stoppar nästa zombie vid puben, bössan gör nästa träff större, isen fryser alla
LOOT = ("skold", "bossa", "is", "lagning")
LOOT5 = ("skold", "is")
LOOT_FIRST, LOOT_EVERY, LOOT_STAYS, FREEZE = 20.0, (28.0, 42.0), 30.0, 20.0


def schedule(seed, minutes, pace, version=2):
    """Hela nattens zombier: [(tid, sort, fälten i den ordning de provas)]."""
    rng, (first, last, _, _), length, slow = random.Random(seed), PACE[version][pace], minutes * 60, STRETCH[version][minutes]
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


def wave(seed, k, pace):
    """Runda k i det oändliga läget, som schedule men räknat från rundans början. Var femte har en jätte per fem rundor."""
    rng, gap = random.Random(f"{seed}-{k}"), max(2.0, PACE[2][pace][0] * 0.86 ** (k - 1))
    kinds = [rng.choices(("vanlig", "snabb", "stor"), (10, 1.5 * (k - 1), 1.2 * max(0, k - 2)))[0] for _ in range(4 + 2 * k)]
    for j in range(k // 5 if k % 5 == 0 else 0):
        kinds[-1 - 3 * j] = "jatte"
    out, t = [], 0.0
    for kind in kinds:
        out.append((round(t, 2), kind, rng.sample(range(1, 21), 20)))
        t += gap * rng.uniform(0.7, 1.3)
    return out


def wave4(seed, k, pace):
    """Som wave, men hellre tåligare zombier än fler på en gång."""
    rng, gap = random.Random(f"{seed}-{k}"), max(3.5, PACE[2][pace][0] * 0.91 ** (k - 1))
    kinds = [rng.choices(("vanlig", "snabb", "stor"), (10, 1.2 * (k - 1), 1.2 * max(0, k - 2)))[0] for _ in range(min(20, 5 + k))]
    for j in range(k // 5 if k % 5 == 0 else 0):
        kinds[-1 - 3 * j] = "jatte"
    out, t = [], 0.0
    for kind in kinds:
        out.append((round(t, 2), kind, rng.sample(range(1, 21), 20)))
        t += gap * rng.uniform(0.8, 1.2)
    return out


def quarter(number):
    """Vilket av de fyra belöningsfälten ett nummer hör till."""
    return QUARTERS[(SECTORS.index(number) + 2) % 20 // 5]


def tough(kind, k):
    """Träffar som behövs i runda k. Därför behöver pilarna bli starkare."""
    return KINDS[kind][0] + {"vanlig": (k - 1) // 6, "snabb": (k - 1) // 8, "stor": (k - 1) // 3, "jatte": (k - 1) // 2}[kind] + max(0, k - 10)


def place(z, t):
    """Hur långt en zombie har kommit: 0 vid dubbelringen, 1 framme vid puben."""
    if z["kind"] == "smitta":
        return 1.0
    return min(1.0, z["p"] + max(0.0, t - z["at"]) / z["walk"])  # "at" i framtiden: fryst


class Zombie(_Party):
    mode = "zombie"
    coop = True  # alla vinner eller förlorar tillsammans

    def __init__(self, names, rules=None, seed=None):
        super().__init__(names, rules)
        self.clock = 0.0  # spelade sekunder, pauser oräknade
        if len(self.rules.numbers) != 1:
            self.rules = replace(self.rules, numbers=[random.Random(seed).randrange(10**6)])
        if self.rules.night == 4:  # fanns en kväll: samma natt, men med de enklare belöningarna
            self.rules = replace(self.rules, night=5)
        r = self.rules
        v = min(r.night, 2)  # version 3 har samma tempo som 2, men med kombo och belöningar
        self.calm = r.night > 3
        self.ends = []  # när varje runda stängdes
        self.new, self.gifts, self.endless, self.limit = r.night > 1, r.night > 2, r.minutes == 0, LIMIT[v]
        self.pace, self.stretch = PACE[v][r.pace], STRETCH[v][r.minutes]
        self.plan = [] if self.endless else schedule(r.numbers[0], r.minutes, r.pace, v)
        self.waves = {}

    @property
    def length(self):
        """Tills solen går upp. I det oändliga läget gör den aldrig det."""
        return 1e9 if self.endless else self.rules.minutes * 60.0

    def _coming(self, k):
        if self.endless and k not in self.waves:
            self.waves[k] = (wave4 if self.calm else wave)(self.rules.numbers[0], k, self.rules.pace)
        return self.waves[k] if self.endless else self.plan

    def to_json(self):
        return super().to_json() | {"clock": round(self.clock, 2), "ends": self.ends}

    @classmethod
    def from_json(cls, d):
        m = super().from_json(d)
        m.clock = float(d.get("clock", 0))
        m.ends = list(d.get("ends", []))
        return m

    def end_turn(self):
        n = len(self.turns)
        super().end_turn()
        if len(self.turns) > n:
            self.ends = self.ends[: n - 1] + [round(self.clock, 2)]

    def reopen(self):
        ok = super().reopen()
        self.ends = self.ends[: len(self.turns) - 1]
        return ok

    def add(self, dart_id, name, mm=None, lean=None):
        if not super().add(dart_id, name, mm, lean):
            return False
        self.turns[-1][-1]["t"] = round(self.clock, 2)
        return True

    # --- natten

    def _init(self, s):
        s.shared = {"t": 0.0, "next": 0, "id": 0, "fields": {}, "kills": 0, "worst": 0, "bites": [], "over": None,
                    "wave": 1, "from": BREATH if self.endless else 0.0, "loot": {}, "looted": 0, "loot_at": LOOT_FIRST if self.new else 1e9,
                    "limit": self.limit, "combo": 0, "bolts": [], "picks": 0, "skills": {}, "points": {}, "round": {}, "strong": 0, "shield": 0, "loaded": 0, "frozen": 0.0, "blocks": [],
                    "i": -1, "rest": "", "rested": 0.0, "stay": False, "fx": {"n": 0}}

    def _start(self, i):
        return {"kills": 0, "saves": 0, "loot": 0}

    def _spawn(self, s, n, kind, t):
        w, (hp, slow) = s.shared, KINDS[kind]
        w["id"] += 1
        w["loot"].pop(n, None)  # trampar sönder det som låg där
        walk = self.pace[2] * slow * (max(0.45, 0.93 ** (w["wave"] - 1)) if self.endless else 1) * (1 + 0.1 * w["skills"].get("staket", 0) + 0.15 * w["round"].get("tradrunda", 0))
        if self.calm and self.endless:
            hp, walk = tough(kind, w["wave"]), self.pace[2] * slow * max(0.6, 0.96 ** (w["wave"] - 1))
        w["fields"][n] = {"id": w["id"], "kind": kind, "hp": hp, "max": hp, "p": 0.0, "at": t, "walk": walk}

    def _walkers(self, s):
        return [n for n, z in s.shared["fields"].items() if z["kind"] != "smitta"]

    def _events(self, s):
        """Allt som är på gång: (tid, ordning vid lika, fält)."""
        w = s.shared
        plan = self._coming(w["wave"])
        if w["next"] < len(plan):
            yield w["from"] + plan[w["next"]][0], 0, 0
        for n, z in w["fields"].items():
            if z["kind"] != "smitta":
                yield z["at"] + (1 - z["p"]) * z["walk"], 1, n
            elif z["next"] < self.length:  # i gryningen slutar smittan att sprida sig
                yield z["next"], 1, n
        if w["loot_at"] < self.length:
            yield w["loot_at"], 2, 0
        for n, x in w["loot"].items():
            yield x["until"], 3, n

    def _run(self, s, until):
        """Låt tiden gå. Bara det som händer räknas ut, inget däremellan."""
        w = s.shared
        if not self.new:
            until = min(until, self.length)
        while not w["over"]:
            if w["rest"]:
                return self._wait(s, until)
            at, order, n = min(self._events(s), default=(1e9, 0, 0))
            if at > until:
                break
            w["t"] = max(w["t"], at)
            (self._come, self._arrive, self._drop, self._gone)[order](s, n, at)
            self._settle(s)
        if not w["over"]:
            w["t"] = max(w["t"], until)
            self._settle(s)

    def _wait(self, s, until):
        """I andrummet står allt stilla: det som är på gång skjuts fram lika länge."""
        w, gone = s.shared, until - s.shared["t"]
        if gone <= 0:
            return
        w["t"], w["loot_at"] = until, w["loot_at"] + gone
        for z in w["fields"].values():
            z["next"] += gone
        for x in w["loot"].values():
            x["until"] += gone

    def _settle(self, s):
        """Är natten eller rundan slut?"""
        w = s.shared
        if w["over"] or self.new and self._walkers(s):
            return
        if not self.endless:
            if w["t"] >= self.length:
                w["over"] = "won"
        elif w["rest"]:
            return
        elif self.calm and w["next"] >= len(self._coming(w["wave"])):
            w.update({"wave": w["wave"] + 1, "next": 0, "from": 1e9, "picks": PICKS, "round": {}, "rest": "fetch", "rested": w["t"], "loot_at": max(w["loot_at"], w["t"] + LOOT_FIRST)})
        elif w["next"] >= len(self._coming(w["wave"])):
            w["wave"], w["next"], w["from"] = w["wave"] + 1, 0, w["t"] + REST[self.rules.night]
            w["picks"], w["round"] = PICKS if self.gifts else 0, {}
            if not self.gifts:
                w["loot_at"] = min(w["loot_at"], w["t"] + 0.5)  # något att hämta i andrummet

    def _come(self, s, n, at):
        w = s.shared
        _, kind, order = self._coming(w["wave"])[w["next"]]
        w["next"] += 1
        w["picks"] = 0  # nu är andrummet slut
        free = [k for k in order if k not in w["fields"]]
        if free:
            self._spawn(s, next((k for k in free if k not in w["loot"]), free[0]), kind, at)

    def _arrive(self, s, n, at):
        """Framme vid puben, eller smittan når en granne."""
        w = s.shared
        z, spread = w["fields"][n], self.pace[3] * self.stretch
        if z["kind"] != "smitta":
            if w["shield"]:
                w["shield"] -= 1
                w["blocks"].append([round(at, 2), n])
                z["p"], z["at"] = 0.0, at
                return
            w["id"] += 1
            hp = SICK[min(self.rules.night, 2)] - w["skills"].get("lakare", 0)
            w["fields"][n] = {"id": w["id"], "kind": "smitta", "hp": hp, "max": hp, "p": 1.0, "at": at, "walk": 0, "next": at + spread}
            w["bites"].append([round(at, 2), n])
            count = self._sick(s)
            w["worst"] = max(w["worst"], count)
            if count >= w["limit"]:
                w["over"], w["t"] = "lost", at
            return
        z["next"] += spread
        i = SECTORS.index(n)
        for k in (1, -1) if z["id"] % 2 else (-1, 1):
            near = SECTORS[(i + k) % 20]
            if near not in w["fields"]:
                self._spawn(s, near, "vanlig", at)
                break

    def _drop(self, s, n, at):
        """Något användbart dyker upp på ett ledigt fält."""
        w = s.shared
        w["looted"] += 1
        rng = random.Random(f"{self.rules.numbers[0]}-sak-{w['looted']}")
        w["loot_at"] = at + rng.uniform(*LOOT_EVERY) / (1 + w["round"].get("fyndrunda", 0))
        free = [k for k in range(1, 21) if k not in w["fields"] and k not in w["loot"]]
        if self.calm and w["loot"]:
            return  # en sak i taget
        kind = rng.choice(LOOT5 if self.calm else LOOT if self._sick(s) else LOOT[:3])
        if free:
            w["id"] += 1
            w["loot"][rng.choice(free)] = {"id": w["id"], "kind": kind, "until": at + LOOT_STAYS}

    def _gone(self, s, n, at):
        del s.shared["loot"][n]

    def _gift(self, s, name):
        """En pil i andrummet. Dubbel och trippel ger mer."""
        w, (number, ring) = s.shared, _split(name)
        w["picks"] -= 1
        if number in w["loot"]:
            self._take(s, number)  # det som låg där får ni också
        if not w["picks"]:
            w["from"] = min(w["from"], w["t"] + READY)
        if not number:
            return 0, "", 0
        if name == "BULL":
            for n in [n for n, z in w["fields"].items() if z["kind"] == "smitta"]:
                self._hurt(s, n, 99)
            w["limit"] = min(MOST_LIVES, w["limit"] + 1)
            return 0, "Extra liv, allt lagat!", 4
        kind, more = GIFTS[number], ring if number != 25 else 1
        if number != 25:
            self._hurt(s, number, ring)  # ett smittat fält räddas som vanligt
        sick = [n for n, z in w["fields"].items() if z["kind"] == "smitta"]
        if kind in SKILLS:
            level = w["skills"].get(kind, 0)
            if level < SKILLS[kind]:
                level = w["skills"][kind] = min(SKILLS[kind], level + min(2, more))
                if kind == "lakare":  # gäller även fälten som redan är smittade
                    for n in sick:
                        z = w["fields"][n]
                        z["max"] = SICK[2] - level
                        z["hp"] = min(z["hp"], z["max"])
                return 0, f"{NAMES[kind]}, nivå {level}", 4
            kind, more = "skold", 1  # redan på högsta nivån
        if kind == "liv":
            if w["limit"] < MOST_LIVES:
                w["limit"] = min(MOST_LIVES, w["limit"] + min(2, more))
                return 0, NAMES["liv"] + "!", 4
            kind, more = "skold", 1
        if kind == "lagning":
            for n in sorted(sick, key=lambda n: w["fields"][n]["next"])[:more]:
                self._hurt(s, n, 99)
            if sick:
                return 0, "Fältet lagat!", 3
            kind, more = "skold", 1
        if kind == "stark":
            w["strong"] += more
        elif kind == "bossa":
            w["loaded"] += more
        elif kind == "skold":
            w["shield"] += more
        else:
            w["round"][kind] = w["round"].get(kind, 0) + more
        return 0, NAMES[kind] + (f" ×{more}" if more > 1 else ""), 2 if kind == "stark" else 3

    def _reward(self, s, name):
        """En pil i andrummet, version 5: fyra stora fält som samlar poäng till nästa nivå, och bull som ger liv."""
        w, (number, ring) = s.shared, _split(name)
        w["picks"] -= 1
        if not w["picks"]:
            w["rest"] = "done"
        if not number:
            return 0, "", 0
        middle = name in ("25", "BULL")
        if not middle:
            kind, text = quarter(number)
            level, have = w["skills"].get(kind, 0), w["points"].get(kind, 0)
            if level < TOP:
                w["points"][kind] = min(TOP * COST, have + ring)
                w["skills"][kind] = w["points"][kind] // COST
                up = w["skills"][kind] > level
                return 0, f"{text} nivå {w['skills'][kind]}!" if up else f"{text} +{ring}", 4 if up else 3
        lives = sum([self._life(s) for _ in range(2 if name == "BULL" else 1)])  # full egenskap: ett liv i stället
        return 0, ("Två liv!" if lives > 1 else "Extra liv!") if lives else "Allt är fullt", 4 if lives else 1

    def _life(self, s):
        """Ett liv till: lagar det smittade fält som har mest bråttom, annars tål puben ett fält till."""
        w = s.shared
        sick = [n for n, z in w["fields"].items() if z["kind"] == "smitta"]
        if sick:
            self._hurt(s, min(sick, key=lambda n: w["fields"][n]["next"]), 99)
        elif w["limit"] < MOST_LIVES:
            w["limit"] += 1
        else:
            return False
        return True

    def _shot(self, s, number, ring):
        """En pil mot tavlan i version 5, med pilarnas egenskaper."""
        w, fields, i = s.shared, s.shared["fields"], SECTORS.index(number)
        level = lambda kind: w["skills"].get(kind, 0)
        beside = [SECTORS[(i + k) % 20] for k in (-1, 1)]
        z = fields.get(number)
        fx = {"n": w["fx"]["n"] + 1, "at": number, "crit": False, "splash": [], "chain": []}
        down = lambda n, much: self._hurt(s, n, much) in ("kill", "save")
        if not z:
            pushed = [self._back(s, n, SHOVE) for n in beside]
            return (0, "Knuff!", 1) if any(pushed) else (0, "", 0)
        dice = random.Random(f"{self.rules.numbers[0]}-pil-{w['fx']['n']}")  # samma tärning när natten räknas om
        fx["crit"], jump = dice.random() < CRIT * level("krit"), dice.random() < CHAIN * level("kedja")
        wide = dice.random() < SPREAD * level("spridning")  # bara en pil som träffar något kan sprida sig
        close, giant = place(z, w["t"]) >= 0.75 and z["kind"] != "smitta", z["kind"] == "jatte"
        what = self._hurt(s, number, (ring + level("skada")) * (CRIT_TIMES if fx["crit"] else 1))
        fx["splash"] = [n for n in beside if wide and n in fields]
        extra = sum([down(n, SPREAD_HIT) for n in fx["splash"]])
        if jump:
            fx["chain"] = [n for _, n in self._urgent(s) if n != number and n not in fx["splash"]][:1]
            extra += sum([down(n, CHAIN_HIT) for n in fx["chain"]])
        w["fx"] = fx
        if giant and what == "kill":
            return 0, "Jätten är nere!", 4
        if extra:
            return 0, f"{extra + (what == 'kill')} nere!", 4
        if what == "save":
            return 0, "Fältet räddat!", 3
        crit = "Kritisk! " if fx["crit"] else ""
        if what == "hurt":
            return 0, f"{crit}{z['hp']} träff{'ar' if z['hp'] > 1 else ''} kvar", 2
        return 0, crit + ("I sista stund!" if close else "Nere!"), 3 if close or crit else 2

    def _streak(self, s, useful):
        """Kombon är lagets. När inget finns att träffa går den inte sönder."""
        w = s.shared
        if not useful:
            w["combo"] = 0 if w["fields"] else w["combo"]
            return
        w["combo"] = min(COMBO, w["combo"] + 1)
        if w["combo"] < COMBO or not w["fields"]:  # en full kombo sparas tills det finns något att slå mot
            return
        w["combo"] = 0
        order = sorted(self._walkers(s), key=lambda n: (1 - place(w["fields"][n], w["t"])) * w["fields"][n]["walk"])
        order += [n for n in w["fields"] if n not in order]
        hit = order[: 1 + w["skills"].get("aska", 0)]
        for n in hit:
            self._hurt(s, n, BOLT + w["skills"].get("skada", 0))
        w["bolts"].append([round(w["t"], 2), *hit])

    def _take(self, s, n):
        w = s.shared
        kind = w["loot"].pop(n)["kind"]
        s.extra[s.current]["loot"] += 1
        sick = [k for k, z in w["fields"].items() if z["kind"] == "smitta"]
        if kind == "skold" or kind == "lagning" and not sick:  # inget att laga: plankorna blir en sköld
            w["shield"] += 1
            return 0, "Sköld på puben!", 3
        if kind == "bossa":
            w["loaded"] += 1
            return 0, "Bössan laddad!", 3
        if kind == "is":
            w["frozen"] = w["t"] + FREEZE
            for z in w["fields"].values():
                if z["kind"] == "smitta":
                    z["next"] += FREEZE
                else:
                    z["p"], z["at"] = round(place(z, w["t"]), 4), w["frozen"]
            return 0, "Alla fryser!", 3
        del w["fields"][min(sick, key=lambda k: w["fields"][k]["next"])]
        s.extra[s.current]["saves"] += 1
        return 0, "Fältet lagat!", 3

    @staticmethod
    def _sick(s):
        return sum(z["kind"] == "smitta" for z in s.shared["fields"].values())

    @staticmethod
    def _back(s, n, much):
        z = s.shared["fields"].get(n)
        if not z or z["kind"] == "smitta":
            return False
        z["p"], z["at"] = round(max(0.0, place(z, s.shared["t"]) - much), 4), max(z["at"], s.shared["t"])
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
        if s.shared["rest"]:
            return self._reward(s, name)
        if s.shared["picks"] and not self._walkers(s):
            return self._gift(s, name)
        if not number:
            return 0, "", 0
        skills, more = s.shared["skills"], s.shared["skills"].get("skada", 0) if self.calm else 0  # specialskotten följer med när pilarna blir starkare
        if name == "BULL":
            hits = [self._hurt(s, n, 2 + more) for n in list(fields)]
            down = sum(h in ("kill", "save") for h in hits)
            return (0, f"Granat! {down} nere", 4 if down > 1 else 3) if hits else (0, "", 0)
        if name == "25":
            moved = sum([self._back(s, n, HOLY) for n in list(fields)])
            return (0, "Alla backar!", 2) if moved else (0, "", 0)
        z, i = fields.get(number), SECTORS.index(number)
        if number in s.shared["loot"]:
            return self._take(s, number)
        beside = [SECTORS[(i + k) % 20] for k in (-1, 1)]
        if s.shared["loaded"] and any(n in fields for n in (number, *beside)):
            s.shared["loaded"] -= 1
            hits = [self._hurt(s, number, 3 * w + more)] + [self._hurt(s, n, 2 + more) for n in beside]
            return 0, f"Pang! {sum(h in ('kill', 'save') for h in hits)} nere", 4
        if self.calm:
            return self._shot(s, number, w)
        if not z:
            level = skills.get("splitter", 0)
            near = [self._back(s, n, SHOVE + 0.12 * level) for n in beside]
            if level == SKILLS["splitter"]:
                down = sum([self._hurt(s, n, 1) in ("kill", "save") for n in beside])
                if down:
                    return 0, f"Splitter! {down} nere", 3
            return (0, "Knuff!", 1) if any(near) else (0, "", 0)
        strong = s.shared["strong"] > 0
        s.shared["strong"] -= strong
        close, giant = place(z, t) >= 0.75, z["kind"] == "jatte"
        what = self._hurt(s, number, (3 * w if strong else w) + skills.get("tunga", 0) + s.shared["round"].get("tungrunda", 0))
        if what == "hurt":
            return 0, f"{z['hp']} träff{'ar' if z['hp'] > 1 else ''} kvar", 2
        if what == "save":
            return 0, "Fältet räddat!", 3
        return 0, "Jätten är nere!" if giant else "I sista stund!" if close else "Nere!", 4 if giant else 3 if close else 2

    def _play(self, s, turn, closed):
        s.turn, s.score, used, w = [], 0, 0, s.shared
        w["i"] += 1
        for d in turn:
            self._run(s, d.get("t", w["t"]))
            self._ready(s, used)
            counted, effect, rank = used < 3 and not w["over"] and w["rest"] != "fetch", "", 0
            if counted:
                used += 1
                gift = w["rest"] or w["picks"] and not self._walkers(s)
                _, effect, rank = self._dart(s, d["field"])
                if self.gifts and not gift:
                    self._streak(s, rank > 1)
                if self.new:
                    self._settle(s)
            s.turn.append({**d, "points": 0, "counted": counted, "effect": effect, "rank": rank})
        if turn is self.turns[-1]:
            self._run(s, self.clock)
        elif self.calm and w["i"] < len(self.ends):
            self._run(s, self.ends[w["i"]])
        self._ready(s, used)
        s.full = used >= 3 or bool(w["over"]) or w["rest"] == "fetch"
        if closed and w["rest"] == "fetch":
            w["stay"] = used < 3  # rundan tog slut mitt i: samma spelare får tre nya pilar
        elif closed and w["rest"]:
            w.update({"rest": "", "picks": 0, "from": w["t"] + START})
        p = s.players[s.current]
        p.darts += used
        p.leg_darts += used
        if w["over"]:
            s.result = "match"
            s.winner = 0 if w["over"] == "won" else None  # platsen betyder inget, laget vann

    @staticmethod
    def _ready(s, used):
        """Tog rundan slut utan pilar i tavlan får nästa kastare välja direkt."""
        if s.shared["rest"] == "fetch" and not used:
            s.shared["rest"] = "pick"

    def _advance(self, s):
        if s.shared["stay"]:
            s.shared["stay"], s.turn, s.score, s.full = False, [], 0, False
        else:
            super()._advance(s)

    # --- det som visas

    def board(self, s):
        w = s.shared
        fields = {str(n): {k: z[k] for k in ("id", "kind", "hp", "max", "p", "at", "walk")} for n, z in sorted(w["fields"].items())}
        left = len(self._coming(w["wave"])) - w["next"]
        return {"rest": w["rest"], "stay": bool(w["rest"] == "fetch" and len([d for d in s.turn if d["counted"]]) < 3), "fx": w["fx"], "length": None if self.endless else self.length, "limit": w["limit"], "combo": w["combo"] if self.gifts else None, "bolts": len(w["bolts"]), "bolt": w["bolts"][-1][1:] if w["bolts"] else [],
                "picks": 0 if self._walkers(s) else w["picks"], "skills": dict(w["skills"]), "points": dict(w["points"]), "round": dict(w["round"]), "strong": w["strong"], "sick": self._sick(s), "kills": w["kills"], "worst": w["worst"], "over": w["over"], "fields": fields,
                "hour": 0 if self.endless else min(HOURS - 1, int(HOURS * w["t"] / self.length)), "wave": w["wave"] if self.endless else None, "from": w["from"], "left": left + len(self._walkers(s)),
                "loot": {str(n): dict(x) for n, x in w["loot"].items()}, "shield": w["shield"], "loaded": w["loaded"], "frozen": w["frozen"],
                "players": [{**e, "darts": p.darts} for e, p in zip(s.extra, s.players)]}

    def _urgent(self, s):
        """(hur bråttom, nummer), värst först."""
        out = []
        for n, z in s.shared["fields"].items():
            left = (1 - place(z, s.shared["t"])) * z["walk"]
            out.append((left if z["kind"] != "smitta" else 22.0 + 3 * z["hp"], n))
        return sorted(out)

    def _aim(self, s, weak=False):
        urgent = self._urgent(s)
        if s.shared["rest"]:
            have = [s.shared["points"].get(kind, 0) for kind, _ in QUARTERS]
            return "BULL" if self._sick(s) >= s.shared["limit"] - 2 or min(have) == TOP * COST else f"S{(20, 6, 3, 11)[self._next_up(have)]}"
        if s.shared["picks"] and not self._walkers(s):
            if s.shared["limit"] < MOST_LIVES:
                return "S20"
            return next((f"S{n}" for n in (19, 18, 16, 17) if s.shared["skills"].get(GIFTS[n], 0) < SKILLS[GIFTS[n]]), "S19")
        if s.shared["loot"] and (not urgent or urgent[0][0] > 15):
            return f"S{min(s.shared['loot'])}"
        for _, n in urgent:
            return f"{'T' if s.shared['fields'][n]['hp'] > 1 and not weak else 'S'}{n}"
        return None

    @staticmethod
    def _next_up(have):
        """Den egenskap som är närmast nästa nivå, annars den lägsta."""
        open_ = [i for i, p in enumerate(have) if p < TOP * COST]
        return max(open_, key=lambda i: (have[i] % COST, -have[i]))

    def _tension(self, s):
        if s.shared["rest"]:
            return 0.0
        near = max((place(z, s.shared["t"]) for z in s.shared["fields"].values() if z["kind"] != "smitta"), default=0)
        return 0.7 * self._sick(s) / s.shared["limit"] + 0.3 * near**3 + (0.2 if s.shared["t"] > self.length - 30 else 0)

    def _stake(self, s):
        """Bara när någon står på tröskeln, annars skulle publiken stöna hela natten."""
        near = [z for z in s.shared["fields"].values() if z["kind"] != "smitta" and place(z, s.shared["t"]) >= 0.85]
        return (0.8 if self._sick(s) >= s.shared["limit"] - 2 else 0.5) if near else 0.0

    def _total(self, s):
        return "clap" if sum(d["rank"] >= 2 for d in s.turn) == 3 else ""


MODES["zombie"] = Zombie
