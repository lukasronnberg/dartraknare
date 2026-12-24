"""Spelarprofiler. En profil är bara ett namn, och varje match sparas som en egen fil med alla pilar."""

import json
from datetime import datetime
from pathlib import Path

FOLDER = Path(__file__).resolve().parent.parent / "profiler"


def key(name):
    return " ".join(str(name).split()).casefold()


class Store:
    def __init__(self, folder=FOLDER):
        self.folder = Path(folder)
        self.matches, self.drills = self._read("matcher"), self._read("ovningar")
        self.modes = self._read("lagen")  # Cricket och andra lägen: med i historiken, men inte i 501-snittet
        self.trainings = self._read("traning")  # träningspass med coachen
        try:
            self.names = json.loads((self.folder / "profiler.json").read_text())
        except (FileNotFoundError, ValueError):
            self.names = []
        self.version = 0

    def _read(self, kind):
        found = {}
        for f in sorted((self.folder / kind).glob("*.json")):
            try:
                found[f.stem] = json.loads(f.read_text())
            except ValueError:
                print(f"Kunde inte läsa {f.name}, hoppar över den.")
        return found

    def _write(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False))
        tmp.replace(path)
        self.version += 1

    def find(self, name):
        return next((n for n in self.names if key(n) == key(name)), None)

    def add(self, name):
        """Skapa profilen om den inte finns. Ger namnet som det är sparat, eller None."""
        name = " ".join(str(name).split())[:16].strip()
        if not name:
            return None
        if not self.find(name):
            self.names.append(name)
            self._write(self.folder / "profiler.json", self.names)
        return self.find(name)

    def remove(self, name, keep=False):
        """Ta bort profilen, eller bara all statistik med keep. Motståndarnas matcher finns kvar, men utan namnet."""
        if not self.find(name):
            return False
        if not keep:
            self.names = [n for n in self.names if key(n) != key(name)]
        self._write(self.folder / "profiler.json", self.names)
        for kind, found in (("matcher", self.matches), ("lagen", self.modes)):
            for i, m in list(found.items()):
                if any(key(n) == key(name) for n in m["names"]):
                    m = {**m, "names": ["" if key(n) == key(name) else n for n in m["names"]]}
                    if any(m["names"]):
                        found[i] = m
                        self._write(self.folder / kind / f"{i}.json", m)
                    else:
                        del found[i]
                        (self.folder / kind / f"{i}.json").unlink(missing_ok=True)
        for i, d in list(self.drills.items()):
            if key(d["name"]) == key(name):
                self.save_drill({**d, "darts": []})
        for i, t in list(self.trainings.items()):
            if key(t["name"]) == key(name):
                self.save_training({**t, "blocks": []})
        return True

    def save_drill(self, drill):
        path = self.folder / "ovningar" / f"{drill['id']}.json"
        if drill["darts"]:
            self.drills[drill["id"]] = json.loads(json.dumps(drill))
            self._write(path, drill)
        elif self.drills.pop(drill["id"], None):
            path.unlink(missing_ok=True)
            self.version += 1

    def save_training(self, session):
        """Spara passet. Utan en enda pil finns det inget att spara."""
        path = self.folder / "traning" / f"{session['id']}.json"
        if any(b["darts"] for b in session["blocks"]):
            self.trainings[session["id"]] = json.loads(json.dumps(session))
            self._write(path, session)
        elif self.trainings.pop(session["id"], None):
            path.unlink(missing_ok=True)
            self.version += 1

    def trainings_of(self, name):
        return [t for _, t in sorted(self.trainings.items()) if key(t["name"]) == key(name)]

    def drills_of(self, name):
        return [d for _, d in sorted(self.drills.items()) if key(d["name"]) == key(name)]

    def save(self, match_id, match, radii=None, bots=()):
        kind, found = ("lagen", self.modes) if getattr(match, "mode", None) else ("matcher", self.matches)
        old = found.get(match_id, {})
        if not any(match.turns):
            if old:  # allt ångrat
                del found[match_id]
                (self.folder / kind / f"{match_id}.json").unlink(missing_ok=True)
                self.version += 1
            return
        # Kopia, så att uträkningar aldrig läser en match som håller på att ändras.
        data = json.loads(json.dumps(match.to_json()))
        data["names"] = ["" if i in bots else n for i, n in enumerate(data["names"])]  # datorn har ingen profil
        data["bots"] = sorted(bots)
        data |= {"date": old.get("date") or datetime.now().isoformat(timespec="seconds"), "radii": list(radii) if radii else old.get("radii")}
        found[match_id] = data
        self._write(self.folder / kind / f"{match_id}.json", data)

    def of(self, name):
        return [m for _, m in sorted(self.matches.items()) if any(key(n) == key(name) for n in m["names"])]
