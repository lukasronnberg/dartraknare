"""501-spelet: kameran räknar, webbläsaren visar.

    uv run python -m dartraknare.play
"""

import argparse
import copy
import json
import random
import re
import threading
import time
import webbrowser
from urllib.parse import parse_qs, urlsplit
from datetime import datetime
from pathlib import Path

import Foundation

from . import atmosphere, caller, dator, effects, lagen, larande, music, niva, publik, repriser, stats, traning
from .calibration import STANDARD
from .camera import open_camera
from .game import Match, Rules, checkout
from .profiles import FOLDER, Store, key
from .server import serve
from .throw_test import FIELD, Log, Session, handler_for

HERE = Path(__file__).parent
SAVED = HERE.parent / "match.json"
PAGES = {"/": ("spel.html", "text/html"), "/ljud.js": ("ljud.js", "text/javascript"), "/scen.js": ("scen.js", "text/javascript"), "/spel.css": ("spel.css", "text/css"), "/spel.js": ("spel.js", "text/javascript"), "/ovning.js": ("ovning.js", "text/javascript"), "/profil.js": ("profil.js", "text/javascript")} | {f"/{n}": (n, "text/css" if n.endswith("css") else "text/javascript") for n in ("kast3d.js", "repris.js", "repris.css", "lagen.js", "lagen.css", "partyfalt.js", "partyfalt.css", "partybanor.js", "partybanor.css", "zombie.js", "zombie.css", "traning.js", "traning.css")}
CLIPS = HERE.parent / "repriser"
FLIGHT = 0.76  # sekunder från att datorn släpper pilen tills den sitter
UNNAMED = re.compile(r"spelare \d+$")  # platshållare får ingen profil


class Game(Session):
    def __init__(self, camera="", log=None, saved=SAVED, profiles=None, learning=None):
        super().__init__(camera, log or Log(source="spel"))
        self.saved = saved
        # Tester sparar matchen i en egen mapp, och då ska profilerna hamna där också.
        self.profiles = Store(profiles or (FOLDER if saved == SAVED or not saved else saved.parent / "profiler"))
        self.match_id, self.figures = self._new_id(), {}
        self.recorder = repriser.Recorder(CLIPS if saved == SAVED else self.profiles.folder / "repriser")
        self.bots, self.bot, self.rng = {}, None, random.Random()  # spelarens plats -> nivå, och datorns pågående kast
        self.polled = self.busy = 0.0  # när sidan senast hördes av, och när den senast visade något som datorn ska vänta på
        self.highlights = []
        self.paused, self.ticked = True, None  # zombieläget går på klockan; en sparad match väntar tills någon fortsätter
        self.drill = self.drill_figures = None  # pågående siktövning
        self.training, self.before = None, {}  # pågående träningspass, och allas nivå när matchen eller passet började
        self.learning, self.touched = learning, -1e9  # lärande i bakgrunden, och när någon senast kastade eller klickade
        if learning:
            self.log.net = learning.load()
        self.camera_error = ""
        self.events = []
        self.seq = int(time.time() * 10)
        self.called = {}  # rundans nummer -> det som ropats ut
        self.match, self.missed, self.burned = None, None, {}
        if saved and saved.exists():
            try:
                data = json.loads(saved.read_text())
                self.match = lagen.load(data)
                self.bots = {int(i): v for i, v in data.get("bots", {}).items() if v in dator.LEVELS}
                self.match_id = data.get("id") or self.match_id
                self._mute()
            except (ValueError, KeyError, TypeError):
                self.match = None

    @staticmethod
    def _new_id():
        return datetime.now().strftime("%Y%m%d-%H%M%S-%f")

    # --- profiler

    def profile_list(self):
        return [self._figure(("kort", key(n)), lambda n=n: stats.summary(self.profiles, n) | {"level": self._level(n)["level"]}) for n in list(self.profiles.names)]

    def profile(self, name):
        name = self.profiles.find(name)
        return self._figure(("allt", key(name)), lambda: stats.profile(self.profiles, name) | {
            "level": self._level(name), "badges": niva.badges(self.profiles, name), "skills": traning.skills(self.profiles, name)}) if name else None

    def _level(self, name):
        return self._figure(("niva", key(name)), lambda: niva.level(self.profiles, name))

    def _figure(self, k, make):
        """Räkna om bara när något har sparats sedan sist."""
        version = self.profiles.version
        if self.figures.get(k, (None,))[0] != version:
            self.figures[k] = version, make()
        return self.figures[k][1]

    # --- träning med coachen

    def training_info(self, name):
        """Det startdialogen visar innan passet börjar."""
        with self.lock:
            name = self.profiles.find(name) or name
            passes = self.profiles.trainings_of(name)
            kind = traning.Training.new(self.profiles, name, "prov", "", None, self._sees()).data["kind"]
            return {"level": self._level(name), "skills": traning.skills(self.profiles, name), "kind": kind, "last": passes[-1]["date"] if passes else None}

    def _sees(self):
        return self.cal is not None and time.monotonic() - self.updated < 2

    def _training_save(self):
        self.profiles.save_training(self.training.data)

    def _training_add(self, dart_id, field, mm=None, lean=None):
        hit = self.training.add(dart_id, field, mm, lean, list(self.cal.radii) if self.cal else None)
        if hit is None:
            return False
        self._training_save()
        self._emit("train", id=dart_id, field=field, **hit)
        return True

    def _training_start(self, name, focus):
        now = datetime.now()
        self.before = {key(name): self._level(name)}
        self.training = traning.Training.new(self.profiles, name, self._new_id(), now.isoformat(timespec="seconds"), focus, self._sees())
        self.current, self.done = [], True
        self._emit("train-phase", phase="intro")

    def _training_command(self, path, body):
        t = self.training
        if path == "/train-end":
            self._training_save()
            self.training = None
            return {}
        if path == "/dart":
            field = str(body.get("field", ""))
            return {} if FIELD.match(field) and self._training_add("m" + self._new_id(), field) else None
        if path == "/correct":
            dart_id, field = str(body.get("id", "")), str(body.get("field", ""))
            if field != "FALSE" and not FIELD.match(field) or not t.correct(dart_id, field):
                return None
            self.log.correct(dart_id, field)
            self._emit("corrected", id=dart_id)
        elif path == "/undo":
            if not t.undo():
                return None
            self._emit("undo")
        elif path in ("/train-go", "/train-skip"):
            if not (t.go() if path == "/train-go" else t.skip()):
                return None
            self._emit("train-phase", phase=t.data["phase"])
        else:
            return None
        self._training_save()
        return {}

    def _training_event(self, event):
        t = self.training
        if event[0] == "cleared":
            super()._handle(event)
            t.close_round()
            self._training_save()
        elif t.data["phase"] != "kast":
            self.done = True  # pilar mellan övningarna räknas inte
        else:
            super()._handle(event)
            d = self.current[-1]
            self._training_add(d["id"], d["guess"], d.get("mm"), d.get("lean"))

    def _training_state(self):
        t, name = self.training, self.training.data["name"]
        out = t.view() | {"level": self._level(name), "xp": None}
        if out["phase"] == "klart":
            out["xp"] = self._figure(("pass", t.data["id"]), lambda: niva.training_xp(t.data)) | {"from": self.before[key(name)], "to": out["level"]}
        return out

    def _match_xp(self):
        """Vad matchen gav varje spelare med profil, när den är slut."""
        saved = (self.profiles.modes if self.mode else self.profiles.matches).get(self.match_id)
        if not saved:
            return []
        people = [n for i, n in enumerate(self.match.names) if i not in self.bots and self.profiles.find(n)]
        return [{"name": n, "from": self.before.get(key(n)), "to": self._level(n), **self._figure(("match", self.match_id, key(n)), lambda n=n: niva.match_xp(saved, n))} for n in people]

    # --- siktövning

    def _drill_changed(self, closed=False):
        self.drill["closed"] = closed  # rundan är utplockad, så nästa pil börjar en ny
        self.profiles.save_drill({k: v for k, v in self.drill.items() if k != "closed"})
        result = stats.drill_result(self.drill)
        before = [stats.drill_result(d) for d in self.profiles.drills_of(self.drill["name"]) if d["id"] != self.drill["id"] and d["target"] == self.drill["target"] and len(d["darts"]) == d["count"]]
        self.drill_figures = {**result, "before": [{k: b[k] for k in ("date", "n", "hit", "same", "half", "bias")} for b in before[-5:]]}

    def _drill_add(self, dart_id, field, mm=None, lean=None):
        d = self.drill
        if len(d["darts"]) >= d["count"]:
            return False
        if self.cal:
            d["radii"] = list(self.cal.radii)
        d["darts"].append({"id": dart_id, "field": field, "mm": mm, "lean": lean})
        self._drill_changed()
        row = 0
        for x in reversed(d["darts"]):
            if x["field"] != d["target"]:
                break
            row += 1
        self._emit("drill", id=dart_id, field=field, hit=field == d["target"], row=min(row, 3), done=len(d["darts"]) == d["count"])
        return True

    def _drill_command(self, path, body):
        d = self.drill
        if path == "/drill-end":
            self.drill = None
            return {}
        if path == "/drill-again":
            self._drill_start(d["name"], d["target"], d["count"])
            return {}
        if path == "/dart":
            field = str(body.get("field", ""))
            return {} if FIELD.match(field) and self._drill_add("m" + self._new_id(), field) else None
        if path == "/correct":
            dart_id, field = str(body.get("id", "")), str(body.get("field", ""))
            dart = next((x for x in d["darts"] if x["id"] == dart_id), None)
            if dart is None or (field != "FALSE" and not FIELD.match(field)):
                return None
            if field == "FALSE":
                d["darts"].remove(dart)
            elif field != dart["field"]:
                dart.update(field=field, mm=None)
            self.log.correct(dart_id, field)
            self._emit("corrected", id=dart_id)
            self._drill_changed(d["closed"])
            return {}
        if path == "/undo" and d["darts"]:
            d["darts"].pop()
            self._emit("undo")
            self._drill_changed()
            return {}
        return None

    def _drill_start(self, name, target, count):
        self.drill = {"id": self._new_id(), "date": datetime.now().isoformat(timespec="seconds"), "name": name, "target": target, "count": count, "radii": None, "darts": []}
        self.current, self.done = [], True
        self._drill_changed()

    def _drill_event(self, event):
        if event[0] == "cleared":
            missing = -len(self.drill["darts"]) % 3
            super()._handle(event)
            if self.drill["closed"] or not self.drill["darts"]:
                return
            for _ in range(missing):  # en pil som aldrig fastnade räknas som miss
                self.drill["darts"].append({"id": "x" + self._new_id(), "field": "MISS", "mm": None, "lean": None})
            self._drill_changed(closed=True)
        elif len(self.drill["darts"]) < self.drill["count"]:
            super()._handle(event)
            t = self.current[-1]
            self._drill_add(t["id"], t["guess"], t.get("mm"), t.get("lean"))

    # --- händelser till webbläsaren

    def _emit(self, kind, **data):
        self.seq += 1
        self.events = self.events[-40:] + [{"seq": self.seq, "kind": kind, **data}]

    def _state_at(self, i):
        m = copy.copy(self.match)
        m.turns, m.finished = self.match.turns[: i + 1], self.match.finished and i == len(self.match.turns) - 1
        return m.state()

    def _mute(self):
        """Räkna allt som redan hänt som utropat."""
        last = len(self.match.turns) - 1
        for i in range(max(0, last - 1), last + 1):
            s = self._state_at(i)
            if s.full or i < last:
                self.called[i] = [s.score, s.result]

    def _streak(self, i):
        """Hur många rundor i rad på minst 100 spelaren har, till och med runda i."""
        player, streak = self._state_at(i).current, 0
        for j in range(i, -1, -1):
            s = self._state_at(j)
            if s.current != player:
                continue
            if s.score < 100:
                break
            streak += 1
        return streak

    def _announce(self, closing=False, landed=False):
        """Ropa ut rundor som blivit klara, eller vars summa ändrats."""
        last = len(self.match.turns) - 1
        for i in range(last if self.coop else max(0, last - 1), last + 1):
            s = self._state_at(i)
            if not (s.full or i < last or closing):
                self.called.pop(i, None)
                continue
            call = [s.score, s.result]
            if self.called.get(i) != call:
                p = s.players[s.current]
                if self.coop and s.result:
                    b = s.shared
                    crowd = ("" if landed else "win_match") if b["over"] == "won" else "cheer_big" if self.match.endless and b["wave"] > 4 else "groan_big"
                elif self.mode:
                    # Avgörs matchen när rundan stängs har ingen pil fått segerjublet
                    crowd = self._polite(s.current, "win_match") if closing and s.result else self._polite(s.current, lagen.on_total(self.match, s))
                else:
                    crowd = atmosphere.on_total(s, self.match.rules, self.missed, not landed)
                self._highlight(i, s)
                self._emit("total", mode=self.mode, lost=self.coop and s.result is not None and s.winner is None, bot=s.current in self.bots, score=s.score, result=s.result, player=s.current, name=(s.players[s.winner] if self.mode and s.winner is not None else p).name, darts=len(s.turn),
                           corrected=i in self.called, left=p.left, leg_darts=p.leg_darts,
                           crowd=crowd)
                self.called[i] = call

    def _save(self, profile=True):
        if self.saved and self.match:
            tmp = self.saved.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.match.to_json() | {"id": self.match_id, "bots": self.bots}, ensure_ascii=False))
            tmp.replace(self.saved)
        if self.match and profile:
            self.profiles.save(self.match_id, self.match, self.cal.radii if self.cal else None, self.bots)

    # --- höjdpunkter

    def _highlight(self, i, s):
        """Rundor värda en repris: vinster, 180 och stora rundor. En rättad runda ersätter den gamla."""
        self.highlights = [h for h in self.highlights if h["turn"] != i]
        if self.coop:
            return
        p, darts = s.players[s.current], [d for d in s.turn if d["counted"]]
        big = 80 if self.match.rules.beginner else 120
        if not darts or s.result == "bust" or not (s.result or not self.mode and s.score >= big):
            return
        won = s.result is not None
        value = (3 if s.result == "match" else 2 if won else 0) * 100 + s.score
        self.highlights.append({
            "turn": i, "kind": s.result or "score", "score": s.score, "player": s.current, "name": p.name, "value": value,
            "darts": [{k: d.get(k) for k in ("id", "field", "mm", "lean")} for d in (darts[-1:] if won and (self.mode or s.score < big) else darts)],
        })

    def highlight_list(self):
        """Kvällens höjdpunkter i den ordning de hände, högst fem."""
        with self.lock:
            best = sorted(sorted(self.highlights, key=lambda h: -h["value"])[:5], key=lambda h: h["turn"])
            return [{**h, "clips": {d["id"]: c for d in h["darts"] if (c := self.recorder.clip_info(d["id"]))}} for h in best]

    # --- datorn

    def _bot_turn(self, s=None):
        return bool(self.bots) and self.match is not None and not self.match.finished and (s or self.match.state()).current in self.bots

    # --- igenkänningen lär sig

    def learn(self, now):
        """Anropas var annan sekund: håll träningen undan medan någon spelar, starta den när det är dags och ta nytt nät i bruk."""
        if not self.learning:
            return
        with self.lock:
            active = self.training or self.drill or self.match and not self.match.finished
            playing = bool(active) and now - self.touched < 180
            total = len(larande.usable(self.log))
        if playing:
            self.learning.play()
            return
        if self.learning.due(total):
            self.learning.start()
        elif self.learning.active != self.log.net:
            with self.lock:
                self.log.net = self.learning.load()

    def learning_info(self):
        if not self.learning:
            return None
        s, total = self.learning.status(), len(larande.usable(self.log))
        running = self.learning.running()
        return {"running": running, "paused": running and self.learning.playing(), "phase": s.get("phase") if running else None, "auto": s.get("auto", True),
                "pending": self.learning.pending(total), "every": larande.EVERY, "total": total, "error": s.get("error"), "active": self.learning.active,
                "runs": [{k: r.get(k) for k in ("date", "darts", "fixed", "won", "lost", "p", "of", "old", "new", "passed")} for r in (s.get("runs") or [])[-5:]][::-1]}

    def _learn_command(self, path, body):
        if not self.learning:
            return None
        if path == "/learn-now":
            return {} if not self.learning.running() and self.learning.start() else None
        if path == "/learn-back":
            if self.learning.running() or not self.learning.back():
                return None
            self.log.net = self.learning.load()
            return {}
        self.learning.write(auto=bool(body.get("on")))
        return {}

    def tick(self, now):
        """Datorns kast, ett steg i taget. Anropas ofta från en egen tråd."""
        with self.lock:
            self._night(now)
            if self.drill or self.training or not self._bot_turn() or self.coop and self.paused:
                self.bot = None
                return
            turn = len(self.match.turns)
            if not self.bot or self.bot["turn"] != turn:
                self.bot = {"turn": turn, "at": now + 2.0, "step": "end" if self.match.state().full else "aim"}
            b = self.bot
            if b["step"] != "fly" and (now - self.polled > 2 or now - self.busy < 0.5):
                b["at"] = max(b["at"], now + 0.8)  # ingen tittar, eller en repris visas
            if now < b["at"]:
                return
            if b["step"] == "aim":
                s = self.match.state()
                d = b["dart"] = dator.throw(self.match, s, self.bots[s.current], self.cal.radii if self.cal else STANDARD, self.rng) | {"id": "b" + self._new_id()}
                self._emit("throw", player=s.current, **{k: d[k] for k in ("id", "field", "mm", "lean", "aim")})
                b.update(step="fly", at=now + FLIGHT)
            elif b["step"] == "fly":
                d = b.pop("dart")
                self._add(d["id"], d["field"], d["mm"], d["lean"])
                s = self.match.state()
                b.update(step="end", at=now + (5.5 if s.result in ("leg", "set") else 3.4)) if s.full else b.update(step="aim", at=now + self.rng.uniform(1.0, 1.7))
            else:
                self._end_turn()

    def _night(self, now):
        """Klockan i zombieläget. Den står stilla när ingen tittar, när en ruta är öppen och när en pil rättas."""
        gone, self.ticked = now - (self.ticked if self.ticked is not None else now), now
        if not self.coop or self.match.finished or self.paused or self.drill or self.training or now - self.polled > 2 or now - self.busy < 0.5:
            return
        if time.monotonic() - self.updated < 2 and (self.cal is None or self.want_calibration):
            return  # kameran kan inte läsa pilar än
        was = self.match.clock
        self.match.clock += min(0.5, gone)
        s = self.match.state()
        if s.shared["rest"]:  # mellan rundorna står natten stilla
            self.match.clock = max(was, s.shared["rested"])
        for at, n in s.shared["bites"]:
            if was < at <= self.match.clock:
                self._emit("infected", field=n, sick=self.match.board(s)["sick"])
        if s.result:
            self._end_turn()
        elif int(self.match.clock) // 5 != int(was) // 5:
            self._save(profile=False)

    # --- spelet

    @property
    def coop(self):
        return getattr(self.match, "coop", False)

    @property
    def mode(self):
        return getattr(self.match, "mode", None)

    def process(self, frame):
        super().process(frame)
        if self.match and not self.match.finished:
            self.recorder.push(frame, time.monotonic(), self.cal)

    def _add(self, dart_id, field, mm=None, lean=None):
        before = self.match.state()
        if not self.match.add(dart_id, field, mm, lean):
            return False
        after = self.match.state()
        if self.mode:
            who = before.current
            self._emit("hit", id=dart_id, field=field, points=after.turn[-1]["points"], effect=after.turn[-1]["effect"], player=who,
                       bot=who in self.bots, crowd=self._polite(who, lagen.on_hit(self.match, before, after)), row=lagen.row(self.match, after), burned=0)
            self._announce(landed=True)
            self._save()
            return True
        rules, radii = self.match.rules, self.cal.radii if self.cal else STANDARD
        self.missed = atmosphere.missed(before, after, rules, mm, radii)
        streak = self._streak(len(self.match.turns) - 1) if after.full and after.score >= 100 else 0
        crowd = atmosphere.on_hit(before, after, rules, mm, radii, streak)
        who = before.current  # hur många chanser spelaren bränt i legget: ju fler, desto större jubel när det lossnar
        self.burned[who] = self.burned.get(who, 0) + (self.missed in ("groan", "groan_big"))
        self._emit("hit", id=dart_id, field=field, points=after.turn[-1]["points"], player=who, bot=who in self.bots, crowd=self._polite(who, crowd), row=atmosphere.in_a_row(after, rules), burned=self.burned[who])
        self._announce(landed=True)
        self._save()
        return True

    def _polite(self, who, crowd):
        """Publiken håller på människorna och firar inte datorns vinster."""
        if self.coop:
            return crowd  # datorn är med i laget
        if self.mode and who in self.bots and len(self.bots) < len(self.match.names):
            crowd = publik.about_bot(crowd)
        return "clap" if who in self.bots and len(self.bots) < len(self.match.names) and str(crowd).startswith("win") else crowd

    def _end_turn(self):
        if self.match.finished:
            return
        if self.mode and self._closes():
            self._announce(closing=True)
            self._save()
            return
        self._announce(closing=True)
        before = self.match.state()
        self.match.end_turn()
        if self.coop and before.shared["rest"]:
            self.paused = False  # i mellanrundan finns ingen Fortsätt-knapp: den som plockar ut pilarna är tillbaka
        if not self.match.finished:
            self._emit_turn(new_leg=before.result in ("leg", "set"))
        self._save()

    def _closes(self):
        """Partylägen kan avgöras först när rundan stängs, till exempel efter sista rundan i Erövra."""
        self.match.finished = True
        self.match.finished = self.match.state().result == "match"
        return self.match.finished

    def _emit_turn(self, new_leg=False):
        s = self.match.state()
        p = s.players[s.current]
        can = not self.mode and p.opened and checkout(p.left, 3, self.match.rules.double_out)
        if new_leg:
            self.burned = {}
        self._emit("turn", mode=self.mode, bot=s.current in self.bots, burned=self.burned.get(s.current, 0), player=s.current, name=p.name, left=p.left, require=bool(can), hot=bool(self.mode and s.current not in self.bots and lagen.stake(self.match, s) >= 0.8), new_leg=new_leg, leg=s.leg, set=s.set)

    def _impact(self):
        """Något träffade tavlan just nu. Pilen är inte avläst än, men publiken hinner reagera."""
        if self.match and not self.match.finished and not self._bot_turn() and not self.match.state().full:
            self._emit("impact")

    def _handle(self, event):
        kind, self.touched = event[0], time.monotonic()
        if self.training:
            return self._training_event(event)
        if self.drill:
            return self._drill_event(event)
        if self.match is None or self.match.finished:
            return
        if self._bot_turn():  # datorn kastar, så det som händer vid tavlan räknas inte
            self.done = True
            return
        if kind == "cleared":
            super()._handle(event)
            if self.match.turns[-1]:
                self._end_turn()
        elif not self.match.state().full:
            super()._handle(event)
            t = self.current[-1]
            self.recorder.mark(t["id"], time.monotonic())
            self._add(t["id"], t["guess"], t.get("mm"), t.get("lean"))

    def start(self, match, bots=None):
        self.bots = bots or {}
        match.names = [n if i in self.bots or UNNAMED.match(key(n)) else self.profiles.add(n) or n for i, n in enumerate(match.names)]
        self.before = {key(n): self._level(n) for i, n in enumerate(match.names) if i not in self.bots}
        self.match, self.match_id, self.drill, self.training = match, self._new_id(), None, None
        self.called, self.bot, self.highlights = {}, None, []
        self.current, self.done, self.paused = [], True, False
        self._emit("start")
        self._emit_turn(new_leg=True)
        self._save()

    def command(self, path, body):
        with self.lock:
            return self._command(path, body)

    def _command(self, path, body):
        if path in ("/learn-now", "/learn-back", "/learn-auto"):
            return self._learn_command(path, body)
        self.touched = time.monotonic()
        if path in ("/calibrate", "/rotate"):
            return super().command(path, body)
        if path == "/start":
            names = [str(n).strip()[:16] for n in body.get("names", []) if str(n).strip()]
            r, levels = body.get("rules", {}), body.get("bots") or []
            if not isinstance(r, dict) or not isinstance(levels, list):
                return None
            bots = {i: v for i, v in enumerate(levels[: len(names)]) if v in dator.LEVELS} if len(names) == len(body.get("names", [])) else {}
            if body.get("mode") in lagen.MODES:
                match = lagen.make(body["mode"], names, r)
                if match is None:
                    return None
                self.start(match, bots)
                return {}
            try:
                rules = Rules(int(r["start"]), int(r["legs"]), int(r["sets"]), bool(r["double_in"]), bool(r["double_out"]), bool(r.get("beginner")))
            except (KeyError, TypeError, ValueError):
                return None
            if not 1 <= len(names) <= 8 or rules.start not in (301, 501, 701) or not (1 <= rules.legs <= 11 and 1 <= rules.sets <= 9):
                return None
            self.start(Match(names, rules), bots)
            return {}
        if path == "/profile-new":
            return {} if self.profiles.add(body.get("name", "")) else None
        if path in ("/profile-delete", "/profile-reset"):
            name = str(body.get("name", ""))
            if self.match and any(key(n) == key(name) for n in self.match.names) or self.drill and key(self.drill["name"]) == key(name) or self.training and key(self.training.data["name"]) == key(name):
                return None
            return {} if self.profiles.remove(name, keep=path == "/profile-reset") else None
        if path == "/drill":
            target, count = str(body.get("target", "")), body.get("count")
            if self.match or self.training or target not in stats.AIMS or target[0] == "S" or count not in (15, 30, 60):
                return None
            name = self.profiles.add(body.get("name", ""))
            if not name:
                return None
            self._drill_start(name, target, count)
            return {}
        if path == "/train":
            focus = body.get("focus") or None
            if self.match or self.drill or focus not in (None, "precision", "trippel", "dubbel", "bull", "avslut"):
                return None
            name = self.profiles.add(body.get("name", ""))
            if not name:
                return None
            self._training_start(name, focus)
            return {}
        if path == "/forget":
            ok = caller.forget(str(body.get("key", "")))
            return {} if ok else None
        if path == "/music-folder":
            music.open_folder()
            return {}
        if path == "/music-start":
            try:
                ok = music.set_start(str(body.get("id", "")), float(body.get("start")))
            except (TypeError, ValueError):
                ok = False
            return {} if ok else None
        if self.training:
            return self._training_command(path, body)
        if self.drill:
            return self._drill_command(path, body)
        if self.match is None:
            return None
        if path == "/end":
            self.match, self.called, self.bots, self.bot = None, {}, {}, None
            if self.saved:
                self.saved.unlink(missing_ok=True)
            return {}
        if path == "/rematch":
            names, n = self.match.names, len(self.match.names)
            names, bots = names[1:] + names[:1], {(i - 1) % n: v for i, v in self.bots.items()}
            again = lagen.make(self.mode, names, vars(self.match.rules)) if self.mode else Match(names, self.match.rules)
            if again is None:
                return None
            self.start(again, bots)
            return {}
        if path == "/dart":
            field = str(body.get("field", ""))
            if not FIELD.match(field) or self._bot_turn():
                return None
            return {} if self._add("m" + datetime.now().strftime("%Y%m%d-%H%M%S-%f"), field) else None
        if path == "/correct":
            dart_id, field = str(body.get("id", "")), str(body.get("field", ""))
            if field != "FALSE" and not FIELD.match(field):
                return None
            ok = self.match.remove(dart_id) if field == "FALSE" else self.match.correct(dart_id, field)
            if not ok:
                return None
            self.log.correct(dart_id, field)
            if self.match.finished and self.match.state().result != "match":
                self.match.finished = False
                self.match.turns.append([])
            self._emit("corrected", id=dart_id)
            self._announce()
            self._save()
            return {}
        if path == "/pause":
            if not self.coop or self.match.finished:
                return None
            self.paused = not self.paused
            return {}
        if path == "/next":
            if self._bot_turn() and not self.match.state().full:
                return None
            self._end_turn()
            return {}
        if path == "/undo":
            if self.match.turns[-1] and not self.match.finished:
                self.match.turns[-1].pop()
            elif not self.match.reopen():
                return None
            # Mot datorn går ångra tillbaka till din egen senaste runda.
            while len(self.bots) < len(self.match.names) and self._bot_turn():
                if self.match.turns[-1]:
                    self.match.turns[-1].clear()
                elif not self.match.reopen():
                    break
            self.bot = None
            self.highlights = [h for h in self.highlights if h["turn"] < len(self.match.turns) - 1]
            self._emit("undo")
            self._announce()
            self._save()
            return {}
        return None

    @staticmethod
    def _unsure(t):
        return t.get("margin", 9) < 1.5 or t.get("spread", 0) > 4 or t.get("sure", 1) < 0.75

    def _mode_state(self, unsure):
        m, s = self.match, self.match.state()
        out = {
            "mode": m.mode, "rules": m.to_json()["rules"], "current": s.current, "starter": s.starter, "leg": s.leg, "set": s.set,
            "turn": [{**d, "unsure": d["id"] in unsure} for d in s.turn], "score": s.score, "result": s.result, "full": s.full,
            "finished": m.finished, "winner": s.winner, "board": m.board(s), "aim": None if s.full else lagen.aim(m, s),
            "can_undo": len(m.turns) > 1 or bool(m.turns[-1]), "tension": 0 if m.finished else lagen.tension(m, s), "swell": 0,
            "players": [{"name": q.name, "bot": self.bots.get(i), "darts": q.darts, "left": q.left} for i, q in enumerate(s.players)],
        }
        if self.coop:
            out["clock"] = {"t": round(m.clock, 2), "paused": self.paused}
        out["swell"] = 0 if m.finished else max(lagen.stake(m, s), out["tension"] - 0.5 if not s.full else 0)
        return out

    def state(self, busy=False):
        with self.lock:
            self.polled = time.monotonic()
            self.busy = self.polled if busy else self.busy
            out = {
                "seq": self.seq, "events": self.events, "match": None, "drill": None, "training": None,
                "camera": {
                    "name": self.camera, "error": self.camera_error, "message": self.message,
                    "live": time.monotonic() - self.updated < 2, "ready": self.cal is not None and not self.want_calibration,
                    "status": self.tracker.status if self.tracker else "calibrating",
                },
            }
            if self.cal:
                out["radii"] = list(self.cal.radii)
            if self.training:
                out["training"] = self._training_state()
            elif self.drill:
                d, n = self.drill, len(self.drill["darts"])
                show = 0 if d["closed"] and n < d["count"] else (n - 1) % 3 + 1 if n else 0
                out["drill"] = {"name": d["name"], "turn": [{**x, "counted": True} for x in d["darts"][n - show :]], "done": n >= d["count"], **self.drill_figures}
            elif self.mode:
                out["match"] = self._mode_state({t["id"] for t in self.current if t["truth"] is None and self._unsure(t)})
            elif self.match:
                m, s = self.match, self.match.state()
                p = s.players[s.current]
                unsure = {t["id"] for t in self.current if t["truth"] is None and self._unsure(t)}
                used = sum(d["counted"] for d in s.turn)
                opened = p.opened or bool(m.rules.double_in is False)
                route = None if s.full or not opened else checkout(p.left, 3 - used, m.rules.double_out)
                out["match"] = {
                    "rules": m.to_json()["rules"], "current": s.current, "starter": s.starter, "leg": s.leg, "set": s.set,
                    "turn": [{**d, "unsure": d["id"] in unsure} for d in s.turn], "score": s.score, "result": s.result,
                    "full": s.full, "finished": m.finished, "winner": s.winner, "route": route, "tension": 0 if m.finished else atmosphere.tension(s, m.rules), "swell": 0 if m.finished else atmosphere.swell(s, m.rules),
                    "can_undo": len(m.turns) > 1 or bool(m.turns[-1]),
                    "players": [{
                        "name": q.name, "bot": self.bots.get(i), "left": q.left, "legs": q.legs, "sets": q.sets, "opened": q.opened, "last": q.last,
                        "avg": round(3 * q.points / q.darts, 1) if q.darts else None,
                        "s180": q.s180, "s140": q.s140, "s100": q.s100, "best_out": q.best_out,
                    } for i, q in enumerate(s.players)],
                }
            if out["match"] and out["match"]["finished"]:
                out["match"]["xp"] = self._match_xp()
            return out


def game_handler(game):
    base = handler_for(game)

    class Handler(base):
        def do_GET(self):
            path = self.path.split("?")[0]
            if path in PAGES:
                name, ctype = PAGES[path]
                self._send((HERE / name).read_bytes(), f"{ctype}; charset=utf-8")
            elif path == "/state":
                self._send(json.dumps(game.state(busy="busy=1" in self.path)).encode())
            elif path == "/levels":
                self._send(json.dumps(dator.LEVELS).encode())
            elif path == "/highlights":
                self._send(json.dumps(game.highlight_list()).encode())
            elif path.startswith("/klipp/"):
                self._clip(game.recorder.find(path[7:].removesuffix(".mp4")))
            elif path == "/profiles":
                self._send(json.dumps(game.profile_list()).encode())
            elif path == "/profile":
                found = game.profile(parse_qs(urlsplit(self.path).query).get("name", [""])[0])
                self._send(json.dumps(found).encode(), code=200 if found else 404)
            elif path == "/training-info":
                self._send(json.dumps(game.training_info(parse_qs(urlsplit(self.path).query).get("name", [""])[0][:16])).encode())
            elif path == "/learning":
                self._send(json.dumps(game.learning_info()).encode())
            elif path == "/calls":
                self._send(json.dumps(caller.catalogue()).encode())
            elif path == "/crowd":
                self._send(json.dumps(caller.crowd_sounds()).encode())
            elif path == "/scenljud":
                self._send(json.dumps(caller.variants(caller.STAGE)).encode())
            elif path == "/music":
                self._send(json.dumps({"moments": music.MOMENTS, "songs": music.songs()}).encode())
            elif path.startswith("/music/"):
                f = music.find(path[7:])
                self._send(f.read_bytes(), music.TYPES[f.suffix.lower()]) if f else self._send(b"", code=404)
            elif path.startswith("/sound/"):
                f, _ = caller.find(path[7:]) if path[7:].replace("_", "").isalnum() else (None, None)
                self._send(f.read_bytes(), caller.TYPES[f.suffix]) if f else self._send(b"", code=404)
            else:
                super().do_GET()

        def _clip(self, f):
            """Safari kräver att videor kan hämtas i delar."""
            if not f:
                return self._send(b"", code=404)
            data = f.read_bytes()
            part = re.match(r"bytes=(\d+)-(\d*)$", self.headers.get("Range", ""))
            if not part or int(part[1]) >= len(data):
                return self._send(data, "video/mp4")
            a, b = int(part[1]), min(int(part[2] or len(data)), len(data) - 1)
            try:
                self.send_response(206)
                for k, v in (("Content-Type", "video/mp4"), ("Content-Range", f"bytes {a}-{b}/{len(data)}"), ("Content-Length", b - a + 1), ("Accept-Ranges", "bytes")):
                    self.send_header(k, str(v))
                self.end_headers()
                self.wfile.write(data[a : b + 1])
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_POST(self):
            if not self.path.startswith("/record/"):
                return super().do_POST()
            size = int(self.headers.get("Content-Length") or 0)
            if self.headers.get("X-Dart") != "1" or not 0 < size < 3_000_000:
                return self._send(b"{}", code=403)
            ok = caller.record(self.path[8:], self.rfile.read(size), self.headers.get("Content-Type", ""))
            self._send(b"{}", code=200 if ok else 400)

    return Handler


def run(game, port, open_cap, browser=True, seconds=None):
    quit_ = threading.Event()
    server = serve(port, game_handler(game), quit_.set)
    url = f"http://localhost:{port}"
    print(f"Spelet: {url}  (Ctrl+C avslutar)", flush=True)
    if browser:
        webbrowser.open(url)
    def bots():
        while not quit_.wait(0.05):
            game.tick(time.monotonic())

    def learn():
        while not quit_.wait(2):
            game.learn(time.monotonic())

    threading.Thread(target=bots, daemon=True).start()
    threading.Thread(target=learn, daemon=True).start()
    start, cap = time.monotonic(), None
    going = lambda: not quit_.is_set() and (seconds is None or time.monotonic() - start < seconds)
    try:
        while going():
            if cap is None:
                try:
                    if open_cap is None:
                        raise SystemExit("Kameran är avstängd. Klicka på tavlan för att registrera pilar.")
                    cap, game.camera = open_cap()
                    game.camera_error, last_ok = "", time.monotonic()
                except SystemExit as e:
                    game.camera_error = str(e)
                    # Låter macOS upptäcka en iPhone som ansluts under tiden.
                    Foundation.NSRunLoop.currentRunLoop().runUntilDate_(Foundation.NSDate.dateWithTimeIntervalSinceNow_(0.5))
                    quit_.wait(5 if open_cap else 0.5)
                    continue
            ok, frame = cap.read()
            if ok and frame.mean() >= 5:
                last_ok = time.monotonic()
                game.process(frame)
            elif not ok:
                if time.monotonic() - last_ok > 20:
                    cap.release()
                    cap, game.camera_error = None, "Tappade kontakten med kameran. Försöker igen."
                time.sleep(0.05)
    except KeyboardInterrupt:
        pass
    finally:
        quit_.set()
        if cap:
            cap.release()
        server.shutdown()
        server.server_close()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--camera", default="iphone", help="del av kamerans namn")
    p.add_argument("--no-camera", action="store_true", help="registrera pilar för hand")
    p.add_argument("--port", type=int, default=8501)
    p.add_argument("--no-browser", action="store_true")
    a = p.parse_args()
    effects.ensure()
    music.ensure()
    caller.make_mac_in_background()
    run(Game(learning=larande.Learning()), a.port, None if a.no_camera else lambda: open_camera(a.camera), browser=not a.no_browser)


if __name__ == "__main__":
    main()
