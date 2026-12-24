"""Träningsövningarna: ren data och rena funktioner.

En övning spelas upp pil för pil med `Run`, så att en rättad eller ångrad pil slår igenom överallt.
"""

import math
import random

from .calibration import STANDARD, points_for, score_at
from .game import checkout, is_double
from .stats import centre

SKILLS = {"precision": "Precision", "trippel": "Tripplar", "dubbel": "Dubblar", "bull": "Bull", "avslut": "Avslut"}


def _ex(title, skill, count, unit, *how):
    return {"title": title, "skill": skill, "count": count, "unit": unit, "how": list(how)}


EXERCISES = {
    "kalibrering": _ex("Kalibreringskast", "precision", 30, "pilar", "Kasta precis som vanligt", "Sikta på det markerade fältet", "Inget kan bli fel här"),
    "linje": _ex("Raka linjen", "precision", 15, "träffar", "Sikta på trippel 20", "Allt i 20:an räknas", "Håll samma linje hela vägen ut"),
    "hojd": _ex("Jämn höjd", "precision", 15, "träffar", "Sikta på den markerade trippeln", "Allt i samma siffra räknas", "Släpp i samma ögonblick varje gång"),
    "grupp": _ex("Tät grupp", "precision", 15, "grupper", "Sikta mitt i yttre 20:an", "Få alla tre pilar nära varandra", "Samma takt på alla tre"),
    "trippel": _ex("Trippeljakten", "trippel", 15, "poäng", "Byt trippel efter varje runda", "Rätt siffra ger 1 poäng", "Trippeln ger 3 poäng"),
    "bull": _ex("Bullrundan", "bull", 15, "poäng", "Sikta mitt i tavlan", "25 ger 1 poäng, bull ger 2"),
    "dubbel": _ex("Dubblarna", "dubbel", 15, "poäng", "Målet byts vid träff eller efter tre pilar", "Dubbeln ger 3 poäng", "Rätt siffra innanför ger 1 poäng"),
    "klockan": _ex("Runt tavlan", "precision", 15, "siffror", "Börja på 1 och gå uppåt", "Hela siffran räknas", "Vidare vid träff"),
    "utgang": _ex("Utgången", "avslut", 15, "poäng", "Tre pilar på att gå ut, dubbel ut", "Utgång ger 3 poäng", "Rätt siffra utan bust ger 1 poäng"),
}

# Spridning (σ per axel, mm) på steg 1–10
SIGMA = (50.0, 42.0, 36.0, 30.5, 26.0, 22.4, 19.2, 16.4, 14.0, 12.0)

# Mål per steg 1–10, uppmätta med simulering så att en spelare på steget klarar dem ungefär 6 gånger av 10
GOALS = {
    "linje": (3, 4, 5, 6, 7, 8, 9, 10, 12, 13),
    "hojd": (3, 4, 5, 6, 7, 8, 9, 10, 12, 13),
    "grupp": (2,) * 10,
    "trippel": (4, 5, 6, 7, 9, 10, 12, 14, 16, 19),
    "bull": (1, 1, 2, 2, 3, 4, 5, 7, 9, 11),
    "dubbel": (3, 4, 5, 6, 7, 9, 11, 12, 14, 16),
    "klockan": (3, 4, 5, 7, 8, 9, 11, 12, 13, 14),
    "utgang": (2, 3, 4, 4, 5, 6, 6, 6, 6, 7),
}
# Tät grupp: så här nära (mm) måste alla tre sitta
LIMITS = (100, 84, 72, 61, 52, 45, 38, 33, 28, 24)
# Utgången: möjliga poäng att gå ut från
POOLS = (
    (32, 40, 24, 16), (32, 40, 36, 24), (32, 40, 36, 20), (32, 40, 36, 41), (40, 32, 45, 50),
    (40, 36, 52, 57), (41, 52, 61, 68), (57, 61, 70, 76), (61, 70, 81, 90), (70, 81, 96, 100),
)
DOUBLE_ORDER = (20, 16, 8, 10, 4, 12)
TREBLES = (20, 19, 18)


def position(d, radii=STANDARD):
    """Var pilen sitter, eller None. Har fältet rättats gäller fältets mitt."""
    field, mm = d["field"], d.get("mm")
    if mm and score_at(mm[0], mm[1], radii) == field:
        return float(mm[0]), float(mm[1])
    if field == "MISS" or d["id"][:1] in ("m", "x"):
        return None
    if field == "25":
        return 0.0, -(radii[0] + radii[1]) / 2
    x, y = centre(field, radii)
    return float(x), float(y)


def name_of(field):
    if field in ("BULL", "25"):
        return "bull" if field == "BULL" else "25"
    return {"S": "", "D": "dubbel ", "T": "trippel "}[field[0]] + field[1:]


class Run:
    """Ett block spelat så här långt. `aim` och `left` gäller nästa pil."""

    def __init__(self, exercise, stage, seed, radii=STANDARD):
        self.ex, self.stage, self.seed, self.radii = exercise, stage, seed, radii
        self.n = self.score = self.row = 0
        self.step = self.tries = 0  # dubblarna och klockan: vilket mål och hur många pilar på det
        self.group = []  # rundans lägen
        self.left = self.start = None
        self.over = self.near = False  # utgången: rundan avgjord, rätt siffra träffad
        self._next()

    def _next(self):
        if self.n % 3 == 0:
            self.group, self.over, self.near = [], False, False
            if self.ex == "utgang":
                self.start = self.left = random.Random(self.seed * 101 + self.n).choice(POOLS[self.stage - 1])
        ex = self.ex
        if ex == "kalibrering":
            self.aim = "T20" if self.n < 12 else "BULL" if self.n < 21 else "D16"
        elif ex in ("linje", "grupp"):
            self.aim = "T20" if ex == "linje" else "S20"
        elif ex == "hojd":
            self.aim = "T6" if self.seed % 2 else "T11"
        elif ex == "trippel":
            self.aim = f"T{TREBLES[(self.n // 3 + self.seed) % 3]}"
        elif ex == "bull":
            self.aim = "BULL"
        elif ex == "dubbel":
            self.aim = f"D{DOUBLE_ORDER[(self.step + self.seed) % len(DOUBLE_ORDER)]}"
        elif ex == "klockan":
            self.aim = f"S{self.step % 20 + 1}"
        else:
            left = self.left if not self.over else self.start
            route = left > 0 and (checkout(left, 3 - self.n % 3, True) or checkout(left, 3, True))
            self.aim = route[0] if route else "S20"

    def add(self, d):
        """Räkna en pil. Ger {"aim", "hit", "points", "text"}."""
        field, aim, ex, nr = d["field"], self.aim, self.ex, self.n % 3
        same = field[0] in "SDT" and field[1:] == aim[1:]
        hit, points, text = False, 0, "Miss"
        if ex == "kalibrering":
            hit = field == aim or aim == "BULL" and field == "25"
            text = "Träff" if hit else "Kast räknat"
        elif ex in ("linje", "hojd"):
            hit, points = same, int(same)
            text = "Träff" if same else "Utanför siffran"
        elif ex == "klockan":
            hit, points = same, int(same)
            text = "Vidare" if same else "Kvar"
            self.step += same
        elif ex == "trippel":
            points = 3 if field == aim else int(same)
            hit, text = points > 0, "3 poäng" if points == 3 else "1 poäng" if points else "Miss"
        elif ex == "bull":
            points = {"BULL": 2, "25": 1}.get(field, 0)
            hit, text = points > 0, f"{points} poäng" if points else "Miss"
        elif ex == "dubbel":
            points = 3 if field == aim else int(same)
            hit, text = points > 0, f"{points} poäng" if points else "Miss"
            self.tries += 1
            if field == aim or self.tries == 3:
                self.step, self.tries = self.step + 1, 0
        elif ex == "grupp":
            p, limit = position(d, self.radii), LIMITS[self.stage - 1]
            hit = p is not None and all(q is not None and math.dist(p, q) <= limit for q in self.group)
            self.group.append(p)
            text = "Nära" if hit else "För långt ifrån"
            if nr == 2:
                wide = None if None in self.group else max(math.dist(a, b) for a in self.group for b in self.group)
                points = int(wide is not None and wide <= limit)
                hit = bool(points)
                text = "Ingen mätning" if wide is None else f"{wide:.0f} mm grupp"
        else:  # utgang
            if self.over:
                text = "Räknas inte"
            else:
                rest = self.left - points_for(field)
                self.near |= same
                if rest == 0 and is_double(field):
                    hit, points, text, self.left, self.over = True, 3, "Utgång", 0, True
                elif rest < 2:
                    text, self.left, self.over, self.near = "Bust", self.start, True, False
                else:
                    hit, text, self.left = field == aim, f"{rest} kvar", rest
                if nr == 2 and not self.over and self.near:
                    points = 1
        self.n += 1
        self.score += points
        self.row = self.row + 1 if hit else 0
        self._next()
        return {"aim": aim, "hit": bool(hit), "points": points, "text": text}


def play(exercise, stage, seed, darts, radii=STANDARD):
    """Spela upp pilarna. Ger (Run, ett resultat per pil)."""
    run = Run(exercise, stage, seed, radii)
    return run, [run.add(d) for d in darts]


def goal_of(exercise, stage):
    return None if exercise == "kalibrering" else GOALS[exercise][stage - 1]


def goal_text(exercise, stage, goal):
    count = EXERCISES[exercise]["count"]
    if exercise == "kalibrering":
        return f"Kasta {count} pilar som vanligt"
    if exercise == "grupp":
        return f"{goal} av {count // 3} rundor med alla pilar inom {LIMITS[stage - 1]} mm"
    if exercise == "klockan":
        return f"Kom förbi {goal} siffror på {count} pilar"
    if exercise in ("linje", "hojd"):
        return f"Sätt {goal} av {count} pilar i siffran"
    return f"Samla {goal} poäng på {count} pilar"


def simulate(exercise, stage, sigma, seed, rng, radii=STANDARD):
    """Poängen för en spelare med given spridning, som siktar där övningen säger."""
    run = Run(exercise, stage, seed, radii)
    centres = {}
    for i in range(EXERCISES[exercise]["count"]):
        if run.aim not in centres:
            centres[run.aim] = tuple(map(float, centre(run.aim, radii)))
        ax, ay = centres[run.aim]
        x, y = ax + rng.gauss(0, sigma), ay + rng.gauss(0, sigma)
        run.add({"id": str(i), "field": score_at(x, y, radii), "mm": [x, y]})
    return run.score
