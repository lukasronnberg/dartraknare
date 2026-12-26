"""Dina egna låtar: ligger i mappen musik och spelas som korta snuttar vid rätt tillfälle."""

import hashlib
import json
import subprocess
from pathlib import Path

FOLDER = Path(__file__).resolve().parent.parent / "musik"
MOMENTS = {"start": "När matchen börjar", "leg": "När någon tar ett leg", "set": "När någon tar ett set",
           "match": "När någon vinner matchen", "spelare": "Spelarens egen låt vid matchvinst", "bakgrund": "Dovt i bakgrunden under matchen, tillsammans med startlåtarna",
           "zombie": "Zombienatten, medan zombierna kommer", "andrum": "Zombienatten, i lugnet mellan rundorna"}
TYPES = {".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".aac": "audio/aac", ".wav": "audio/wav", ".aiff": "audio/aiff", ".flac": "audio/flac", ".ogg": "audio/ogg"}


def ensure(folder=FOLDER):
    for name in MOMENTS:
        (folder / name).mkdir(parents=True, exist_ok=True)


def _settings(folder):
    try:
        d = json.loads((folder / "val.json").read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def songs(folder=FOLDER):
    starts, out = _settings(folder), []
    for moment in MOMENTS:
        for f in sorted((folder / moment).glob("*")):
            if f.suffix.lower() in TYPES and not f.name.startswith("."):
                path = f"{moment}/{f.name}"
                out.append({"id": hashlib.sha256(path.encode()).hexdigest()[:12], "moment": moment, "title": f.stem, "start": starts.get(path, 0), "path": path})
    return out


def find(song_id, folder=FOLDER):
    return next((folder / s["path"] for s in songs(folder) if s["id"] == song_id), None)


def set_start(song_id, seconds, folder=FOLDER):
    path = next((s["path"] for s in songs(folder) if s["id"] == song_id), None)
    if path is None or not 0 <= seconds < 3600:
        return False
    (folder / "val.json").write_text(json.dumps({**_settings(folder), path: seconds}, ensure_ascii=False, indent=1))
    return True


def open_folder(folder=FOLDER):
    ensure(folder)
    subprocess.run(["open", str(folder)], check=False)
