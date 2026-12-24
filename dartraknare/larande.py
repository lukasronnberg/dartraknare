"""Igenkänningen lär sig av kasten: facit ur spelade pilar, versioner av nätet och när det är dags att träna.

Träningen körs av training/forbattra.py i en egen process. Den här modulen kräver inte torch.
"""

import json
import math
import os
import shutil
import subprocess
import time
import zlib
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

from . import tip_net
from .darts import find_in_crop, locate_axes
from .replay import load, truth, usable

ROOT = Path(__file__).resolve().parent.parent
FOLDER = ROOT / "natverk"
EVERY = 300  # nya avlästa pilar mellan träningarna
LEVEL = 0.05  # största tillåtna risk att vinsten bara är tur (95 % säkerhet)
FOLDS = 4
MARGIN = 0.7  # mm till närmaste tråd för att en orättad pil ska räknas som säker
CORRECTED, CONFIDENT, HAND = 3.0, 0.5, 1.0  # hur ofta en rättad, en säker och en handmärkt pil övas på


def fold_of(turn):
    """Hela rundan hamnar i samma del, och alltid i samma, så att versioner går att jämföra."""
    return zlib.crc32(str(turn).encode()) % FOLDS


# --- facit


def label(t, nets=None):
    """Var spetsen sitter i ett spelat kast: (spets, riktning, vikt), eller None om det inte går att veta."""
    before, after, cal, offset = load(t)
    if before is None or after is None:
        return None
    want = truth(t)
    if t["truth"] in (None, t["guess"]):
        d = find_in_crop(before, after, cal, offset, nets)
        if d is None or d.field != want or d.sure < 0.8 or d.spread > 3 or d.margin < MARGIN:
            return None
        return list(d.px), list(d.axis), CONFIDENT
    # Rättad av spelaren: den troligaste punkten längs pilen som faktiskt ligger i det rätta fältet.
    best = None
    grid = np.arange(tip_net.WIDTH) + tip_net.U0
    for start, d, _ in locate_axes(before, after, cal, offset)[1]:
        p = tip_net.chances(before, after, start, d, nets)
        px = start + d * grid[:, None] + offset
        inside = np.array([cal.score(mm) == want for mm in cal.board_points(px)])
        q = p * inside
        if q.max() > 1e-3 and (best is None or q.max() > best[0]):
            best = float(q.max()), px[q.argmax()], d
    if best is None:
        return None  # rättningen stämmer inte med någon pil i bilden, till exempel en feltryckning
    return np.round(best[1], 1).tolist(), np.round(best[2], 4).tolist(), CORRECTED


def verdict(t, nets=None):
    """Vad ett nät säger om ett kast: rätt fält eller inte."""
    d = find_in_crop(*load(t), nets=nets)
    return (d.field if d else "MISS") == truth(t)


def better(old, new):
    """Slår det nya nätet det som används i dag, på kast som inget av dem tränat på? `old`/`new`: id -> rätt eller fel.

    Ensidigt exakt teckentest (McNemar) på kasten där näten är oense: hur ofta skulle ren slump ge minst så här många vinster?
    Orättade pilar har dagens nät som facit, så provet är hellre för strängt än för snällt.
    """
    ids = old.keys() & new.keys()
    won, lost = sum(new[i] and not old[i] for i in ids), sum(old[i] and not new[i] for i in ids)
    n = won + lost
    p = sum(math.comb(n, k) for k in range(won, n + 1)) / 2**n
    return {"won": won, "lost": lost, "p": round(p, 4), "of": len(ids), "old": sum(old[i] for i in ids), "new": sum(new[i] for i in ids),
            "passed": p < LEVEL}


# --- versioner


class Learning:
    """Läget på disk i natverk/. Används av både spelet och träningsprocessen."""

    def __init__(self, folder=FOLDER):
        self.folder = Path(folder)
        self.process = None

    def _path(self, name):
        return self.folder / name

    def status(self):
        try:
            s = json.loads(self._path("status.json").read_text())
            return s if isinstance(s, dict) else {}
        except (OSError, ValueError):
            return {}

    def write(self, **values):
        self.folder.mkdir(parents=True, exist_ok=True)
        tmp = self._path(f"status.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(self.status() | values, ensure_ascii=False, indent=1))
        os.replace(tmp, self._path("status.json"))

    @property
    def active(self):
        v = self.status().get("active")
        return v if v and self._path(v).joinpath("nat.npz").exists() else None

    def load(self):
        """Ta det valda nätet i bruk. Ger versionens namn, eller None för det medföljande."""
        v = self.active
        try:
            tip_net.use(self._path(v) / "nat.npz" if v else None)
        except Exception:  # en trasig fil får aldrig stoppa spelet
            tip_net.use(None)
            return None
        return v

    def back(self):
        """Gå tillbaka till versionen före. Falskt om det redan är den första."""
        s = self.status()
        if not self.active:
            return False
        before = (s.get("history") or [None])
        self.write(active=before[-1], history=before[:-1])
        return True

    # --- träningsprocessen

    def running(self):
        """Sant medan en träning pågår, även om spelet har startats om sedan dess."""
        if self.process is not None and self.process.poll() is not None:
            self.process = None
        try:
            os.kill(int(self._path("process").read_text()), 0)
            return time.time() - self._path("process").stat().st_mtime < 60  # träningen rör filen hela tiden
        except (OSError, ValueError):
            return self.process is not None

    def play(self):
        """Spelet säger till att någon kastar. Träningen väntar då."""
        if self.folder.exists():
            self._path("spelar").touch()

    def playing(self):
        try:
            return time.time() - self._path("spelar").stat().st_mtime < 10
        except OSError:
            return False

    def pending(self, total):
        return max(0, total - self.status().get("at", 0))

    def due(self, total):
        s = self.status()
        failed = s.get("failed") or 0
        return s.get("auto", True) and self.pending(total) >= EVERY and not self.running() and time.time() - failed > 6 * 3600

    def start(self):
        """Starta träningen i bakgrunden, med lägsta prioritet. Den lever vidare om spelet stängs."""
        uv = shutil.which("uv") or next((str(p) for p in (Path.home() / ".local/bin/uv", Path("/opt/homebrew/bin/uv")) if p.exists()), None)
        if not uv:
            self.write(failed=time.time(), error="Hittar inte uv.")
            return False
        self.folder.mkdir(parents=True, exist_ok=True)
        with self._path("logg.txt").open("w") as log:
            self.process = subprocess.Popen(["nice", "-n", "15", uv, "run", "--with", "torch==2.16.0", "python", "training/forbattra.py"], cwd=ROOT,
                                            stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        return True


def now():
    return datetime.now().isoformat(timespec="seconds")
