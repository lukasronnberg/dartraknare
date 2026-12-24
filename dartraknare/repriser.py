"""Repriser: sparar de senaste sekunderna av tavlan och klipper ut nedslaget när en pil upptäcks."""

import atexit
import json
import queue
import re
import threading
import time
from collections import deque
from pathlib import Path

import cv2
import numpy as np

RADIUS = 230  # mm runt bull som får vara med i bild
FPS = 30
PRE, POST = 0.6, 0.9  # sekunder före och efter nedslaget
KEEP = 60
QUALITY = 85
THUMB = 160
ID = re.compile(r"^[\w-]+$")


def find_impact(frames, now):
    """Tiden för nedslaget: början på den sista rörelsen i bufferten. `frames` = [(t, jpeg, tumme, ruta)]."""
    moving = [False]
    for a, b in zip(frames, frames[1:]):
        if a[3] != b[3]:  # tavlan har kalibrerats om
            moving.append(False)
            continue
        d = b[2].astype(np.int16) - a[2]
        d -= int(np.median(d[::4, ::4]))  # jämna ut ändrad exponering
        moving.append(np.count_nonzero(np.abs(d) > 18) > 5)
    last = next((i for i in range(len(frames) - 1, 0, -1) if moving[i]), None)
    if last is None:
        return now - 0.3
    start = last
    for i in range(last - 1, 0, -1):
        if moving[i]:
            start = i
        elif frames[start][0] - frames[i][0] > 0.15:  # stilla en stund: rörelsen började efter det
            break
    return frames[start][0]


class Recorder:
    url_prefix = "/klipp/"

    def __init__(self, folder, seconds=4.0, size=480):
        # 4 s: trackern kan dröja cirka två sekunder (60 stilla bilder) innan pilen godkänns.
        self.folder, self.seconds, self.size = Path(folder), seconds, size
        self._frames = deque(maxlen=int(seconds * 60))
        self._cond = threading.Condition()
        self._jobs = queue.Queue()
        self._info = {}
        self._cal = self._geometry = None
        self._thread = None
        self._closing = False

    def _box(self, cal, shape):
        """Rutan runt tavlan och utbildens storlek. Räknas om när kalibreringen byts."""
        if cal is not self._cal or self._geometry is None or self._geometry[0] != shape:
            t = np.linspace(0, 2 * np.pi, 72)
            p = cal.image_points(np.stack([RADIUS * np.sin(t), -RADIUS * np.cos(t)], axis=1))
            h, w = shape
            x0, y0 = np.clip(np.floor(p.min(0)), 0, (w, h)).astype(int)
            x1, y1 = np.clip(np.ceil(p.max(0)), 0, (w, h)).astype(int)
            box = None
            if x1 - x0 >= 32 and y1 - y0 >= 32:
                s = min(1.0, self.size / max(x1 - x0, y1 - y0))
                out = tuple(max(2, int(v * s) // 2 * 2) for v in (x1 - x0, y1 - y0))  # H.264 kräver jämna mått
                box = (int(x0), int(y0), int(x1), int(y1), *out)
            self._cal, self._geometry = cal, (shape, box)
        return self._geometry[1]

    def push(self, frame, now, cal):
        """Lägg en kamerabild i ringbufferten. Får aldrig störa kameratråden."""
        try:
            if cal is None or frame is None or self._closing:
                return
            box = self._box(cal, frame.shape[:2])
            if box is None:
                return
            x0, y0, x1, y1, w, h = box
            small = cv2.resize(frame[y0:y1, x0:x1], (w, h), interpolation=cv2.INTER_LINEAR)
            thumb = cv2.cvtColor(cv2.resize(small, (THUMB, THUMB), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
            jpeg = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, QUALITY])[1]
            with self._cond:
                self._frames.append((now, jpeg, thumb, box))
                while now - self._frames[0][0] > self.seconds:
                    self._frames.popleft()
                self._cond.notify_all()
        except Exception as e:  # repriser är en bonus, spelet går före
            print("Repris:", e, flush=True)

    def mark(self, dart_id, now):
        """En pil har upptäckts. Återvänder direkt, klippet skrivs i egen tråd."""
        dart_id = str(dart_id)
        if self._closing or not ID.match(dart_id):
            return
        with self._cond:
            frames = list(self._frames)
        if not frames:
            return
        if self._thread is None:
            self._thread = threading.Thread(target=self._work, name="repriser", daemon=True)
            self._thread.start()
            atexit.register(self.close)
        self._jobs.put((dart_id, now, frames))

    def find(self, dart_id):
        if not ID.match(str(dart_id)):
            return None
        path = self.folder / f"{dart_id}.mp4"
        return path if path.is_file() else None

    def clip_info(self, dart_id):
        if self.find(dart_id) is None:
            return None
        info = self._info.get(str(dart_id))
        if info is None:  # klipp från en tidigare körning
            try:
                info = json.loads((self.folder / f"{dart_id}.json").read_text())
            except (OSError, ValueError):
                return None
        return {"url": f"{self.url_prefix}{dart_id}.mp4", **info}

    def close(self, timeout=5):
        """Skriv klart väntande klipp och stoppa tråden."""
        if self._closing:
            return
        self._closing = True
        with self._cond:
            self._cond.notify_all()
        if self._thread:
            self._jobs.put(None)
            self._thread.join(timeout)
        atexit.unregister(self.close)

    def _work(self):
        while (job := self._jobs.get()) is not None:
            try:
                self._clip(*job)
            except Exception as e:
                print("Repris:", e, flush=True)

    def _clip(self, dart_id, now, frames):
        impact = find_impact(frames, now)
        end, seen = impact + POST, frames[-1][0]
        deadline = time.monotonic() + max(0.0, end - now) + 0.5  # kameran kan ha stannat
        with self._cond:
            while not self._closing and time.monotonic() < deadline and not (self._frames and self._frames[-1][0] >= end):
                self._cond.wait(0.1)
            frames += [f for f in self._frames if f[0] > seen]
        box = min(frames, key=lambda f: abs(f[0] - impact))[3]
        frames = [f for f in frames if f[3] == box and f[0] <= end + 1 / FPS]
        start = max(impact - PRE, frames[0][0])
        count = int(round((min(end, frames[-1][0]) - start) * FPS)) + 1
        self.folder.mkdir(parents=True, exist_ok=True)
        tmp = self.folder / f"{dart_id}.tmp.mp4"
        out = cv2.VideoWriter(str(tmp), cv2.VideoWriter_fourcc(*"avc1"), FPS, box[4:])
        try:
            if not out.isOpened():
                raise RuntimeError("Kan inte skriva H.264")
            i, shown, image = 0, -1, None
            for k in range(max(1, count)):  # jämn bildtakt ur ojämna tidsstämplar
                while i + 1 < len(frames) and frames[i + 1][0] <= start + k / FPS + 1e-6:
                    i += 1
                if i != shown:
                    shown, image = i, cv2.imdecode(frames[i][1], cv2.IMREAD_COLOR)
                out.write(image)
        finally:
            out.release()
        info = {"fps": FPS, "impact": round(max(0.0, impact - start), 3)}
        self._info[dart_id] = info
        (self.folder / f"{dart_id}.json").write_text(json.dumps(info))
        tmp.replace(self.folder / f"{dart_id}.mp4")
        self._prune()

    def _prune(self):
        clips = sorted((p for p in self.folder.glob("*.mp4") if not p.name.endswith(".tmp.mp4")), key=lambda p: p.stat().st_mtime_ns)
        for path in clips[:-KEEP]:
            self._info.pop(path.stem, None)
            path.unlink(missing_ok=True)
            path.with_suffix(".json").unlink(missing_ok=True)
