"""Kasttest: känner igen pilar live och mäter hur ofta det blir rätt.

    uv run python -m dartraknare.throw_test

Varje kast sparas i throws/ med bild före och efter, gissning och eventuell rättning.
"""

import argparse
import json
import re
import threading
import time
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler
from pathlib import Path

import cv2
import numpy as np

from .calibration import calibrate, points_for
from .camera import open_camera
from .server import serve
from .tracker import Tracker

THROWS = Path(__file__).resolve().parent.parent / "throws"
PAGE = (Path(__file__).parent / "throw_test.html").read_bytes()
FIELD = re.compile(r"^(?:MISS|25|BULL|[SDT](?:[1-9]|1\d|20))$")
GOAL = 300
VERSION = 3  # höj när igenkänningen ändras, så börjar statistiken om


class Log:
    """Alla kast som sparats. Varje kast är en json-fil, så inget går förlorat om programmet stängs."""

    def __init__(self, folder=THROWS, source="test"):
        self.folder, self.source, self.net = Path(folder), source, None  # net = vilken version av nätet som läser av
        self.throws = [json.loads(f.read_text()) for f in sorted(self.folder.glob("*.json"))]

    def _write(self, t):
        (self.folder / f"{t['id']}.json").write_text(json.dumps(t, ensure_ascii=False, indent=1))

    def add(self, dart, before, after, cal, box, turn):
        self.folder.mkdir(parents=True, exist_ok=True)
        t = {
            "id": datetime.now().strftime("%Y%m%d-%H%M%S-%f"),
            "version": VERSION,
            "net": self.net,
            "source": self.source,  # test eller spel
            "turn": turn,
            "guess": dart.field if dart else None,
            "truth": None,  # None = inte rättad
            "status": "ok",  # ok, false (ingen pil), missed (pilen upptäcktes inte)
        }
        if dart:
            t |= {"mm": dart.mm, "px": dart.px, "tail": dart.tail, "margin": dart.margin, "spread": dart.spread, "sure": dart.sure, "lean": dart.lean}
        if before is not None:
            for name, img in (("before", before), ("after", after)):
                cv2.imwrite(str(self.folder / f"{t['id']}-{name}.jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 95])
            t |= {"to_image": cal.to_image.tolist(), "radii": list(cal.radii), "size": list(cal.size), "box": [int(v) for v in box]}
        self._write(t)
        self.throws.append(t)
        return t

    def correct(self, throw_id, field):
        t = next((t for t in self.throws if t["id"] == throw_id), None)
        if t is None:
            return False
        if field == "FALSE":
            t["status"], t["truth"] = "false", None
        else:
            t["truth"] = field
            if t["guess"] is not None:
                t["status"] = "ok"
        self._write(t)
        return True

    def stats(self):
        """Falska och missade pilar räknas som fel."""
        throws = [t for t in self.throws if t.get("version", 1) == VERSION and t.get("source", "test") == self.source]
        total = len(throws)
        right = sum(t["status"] == "ok" and t["truth"] in (None, t["guess"]) for t in throws)
        return {
            "total": total,
            "right": right,
            "false": sum(t["status"] == "false" for t in throws),
            "missed": sum(t["status"] == "missed" for t in throws),
            "goal": GOAL,
        }


class Session:
    def __init__(self, camera="", log=None):
        self.lock = threading.Condition()
        self.camera = camera
        self.log = log or Log()
        self.cal = self.tracker = None
        self.turn_id = datetime.now().strftime("%Y%m%d-%H%M%S")
        self.current = []  # kast i rundan som visas
        self.done = False  # rundan är slut men visas tills nästa pil
        self.want_calibration = True
        self.rotation = 0
        self.message = ""
        self.jpeg = None
        self.updated = 0.0
        self.tries = 0

    def process(self, frame):
        """Behandla en bild. Anropas bara från kameratråden."""
        with self.lock:
            if self.want_calibration:
                self._calibrate(frame)
            event = self.tracker.update(frame) if self.tracker else None
            if self.tracker and self.tracker.impact:
                self._impact()
            if event:
                self._handle(event)
            view = self._draw(frame)
        jpeg = cv2.imencode(".jpg", view, [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tobytes()
        with self.lock:
            self.jpeg, self.updated = jpeg, time.monotonic()
            self.lock.notify_all()

    def _impact(self):
        """Något rörde sig hastigt vid tavlan. Spelet låter publiken reagera."""

    def _calibrate(self, frame):
        self.tries += 1
        if self.tries % 10 != 1:
            return
        cal = calibrate(frame)
        if cal is None:
            self.message = "Hittar inte tavlan. Den ska vara tom, helt i bild och upplyst."
            return
        self.cal = cal.rotated(self.rotation) if self.rotation else cal
        self.tracker = Tracker(self.cal, frame)
        self.want_calibration, self.message, self.tries = False, "", 0
        self.current, self.done = [], False

    def _handle(self, event):
        kind, dart, before, after = event
        if kind == "cleared":
            self.done = True
            return
        if self.done or not self.current:
            self.current, self.done = [], False
            self.turn_id = datetime.now().strftime("%Y%m%d-%H%M%S")
        t = self.log.add(dart, before, after, self.cal, self.tracker.box, self.turn_id)
        if kind == "unknown":
            # Något sitter kvar men ingen pil syns i tavlan. Oftast en pil i väggen.
            t["guess"], t["margin"] = "MISS", 0.0
            self.log._write(t)
        self.current.append(t)

    def add_missed(self):
        with self.lock:
            if self.done:
                self.current, self.done = [], False
            t = self.log.add(None, None, None, None, None, self.turn_id)
            t["status"] = "missed"
            self.log._write(t)
            self.current.append(t)
            return t["id"]

    def _draw(self, frame):
        s = min(1.0, 1280 / frame.shape[1])
        out = cv2.resize(frame, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else frame.copy()
        if self.cal is None:
            return out
        pt = lambda p: tuple(int(v * s * 16) for v in p)
        t = np.linspace(0, 2 * np.pi, 120)
        for r in self.cal.radii:
            ring = self.cal.image_points(np.stack([r * np.sin(t), -r * np.cos(t)], axis=1)) * s * 16
            cv2.polylines(out, [ring.astype(np.int32)], True, (0, 220, 255), 1, cv2.LINE_AA, 4)
        top = self.cal.image_points([[0, -205]])[0] * s
        cv2.putText(out, "20", (int(top[0]) - 18, int(top[1]) + 8), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 0), 5, cv2.LINE_AA)
        cv2.putText(out, "20", (int(top[0]) - 18, int(top[1]) + 8), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 220, 255), 2, cv2.LINE_AA)
        if not self.done:
            for th in self.current:
                if "px" in th and th["status"] != "false":
                    cv2.line(out, pt(th["px"]), pt(th["tail"]), (255, 0, 255), 1, cv2.LINE_AA, 4)
                    cv2.circle(out, pt(th["px"]), 6 * 16, (255, 0, 255), 2, cv2.LINE_AA, 4)
        return out

    def state(self):
        with self.lock:
            darts = []
            for t in self.current:
                value = t["truth"] or t["guess"]
                darts.append({
                    "id": t["id"], "field": value, "guess": t["guess"], "status": t["status"],
                    "points": points_for(value) if value and t["status"] != "false" else 0,
                    "corrected": t["truth"] is not None and t["truth"] != t["guess"],
                    "close": (t.get("margin", 9) < 1.5 or t.get("spread", 0) > 4 or t.get("sure", 1) < 0.75) and t["truth"] is None,
                })
            return {
                "camera": self.camera, "darts": darts, "sum": sum(d["points"] for d in darts), "done": self.done,
                "status": self.tracker.status if self.tracker else "calibrating", "message": self.message,
                "calibrated": self.cal is not None and not self.want_calibration,
                "error_mm": round(self.cal.error_mm, 2) if self.cal else None,
                "stalled": time.monotonic() - self.updated > 2, "stats": self.log.stats(),
            }

    def command(self, path, body):
        if path == "/correct":
            field = body.get("field", "")
            if field != "FALSE" and not FIELD.match(field):
                return None
            with self.lock:
                return {} if self.log.correct(body.get("id"), field) else None
        if path == "/missed":
            return {"id": self.add_missed()}
        if path == "/calibrate":
            with self.lock:
                self.want_calibration, self.tries = True, 0
            return {}
        if path == "/rotate":
            with self.lock:
                if self.cal is None:
                    return None
                # Två fält i taget, för färgerna avgör vartannat fält.
                self.rotation = (self.rotation + 2) % 20
                self.cal = self.cal.rotated(2)
                self.tracker.cal = self.cal
            return {}
        return None


def handler_for(session):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, body, ctype="application/json", code=200):
            try:
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_GET(self):
            if self.path == "/":
                self._send(PAGE, "text/html; charset=utf-8")
            elif self.path == "/state":
                self._send(json.dumps(session.state()).encode())
            elif self.path.startswith("/frame.jpg"):
                with session.lock:
                    seen = session.updated
                    fresh = session.lock.wait_for(lambda: session.updated != seen, 1)
                    jpeg = session.jpeg
                self._send(jpeg if fresh else b"", "image/jpeg", 200 if fresh else 503)
            else:
                self._send(b"{}", code=404)

        def do_POST(self):
            # Egen rubrik krävs, så att andra webbsidor inte kan skicka kommandon.
            if self.headers.get("X-Dart") != "1":
                return self._send(b"{}", code=403)
            try:
                body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 10_000)) or b"{}")
            except ValueError:
                return self._send(b"{}", code=400)
            result = session.command(self.path, body if isinstance(body, dict) else {})
            self._send(json.dumps(result or {}).encode(), code=400 if result is None else 200)

    return Handler


def run(cap, session, port, seconds=None, browser=True):
    quit_ = threading.Event()
    try:
        server = serve(port, handler_for(session), quit_.set)
    except SystemExit:
        cap.release()
        raise
    url = f"http://localhost:{port}"
    print(f"Kasttest för {session.camera}: {url}  (Ctrl+C avslutar)", flush=True)
    if browser:
        webbrowser.open(url)
    start = last_ok = time.monotonic()
    try:
        while not quit_.is_set() and (seconds is None or time.monotonic() - start < seconds):
            ok, frame = cap.read()
            now = time.monotonic()
            if ok and frame.mean() >= 5:  # hoppa över svarta bilder
                last_ok = now
                session.process(frame)
            elif not ok:
                if now - last_ok > 60:
                    raise SystemExit("Ingen bild från kameran på en minut. Lås iPhonen och starta om.")
                time.sleep(0.05)
    except KeyboardInterrupt:
        pass
    finally:
        cap.release()
        server.shutdown()
        server.server_close()
        s = session.log.stats()
        print(f"Resultat: {s['right']} av {s['total']} rätt")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--camera", default="iphone", help="del av kamerans namn")
    p.add_argument("--port", type=int, default=8501)
    p.add_argument("--no-browser", action="store_true")
    a = p.parse_args()
    cap, name = open_camera(a.camera)
    run(cap, Session(name), a.port, browser=not a.no_browser)


if __name__ == "__main__":
    main()
