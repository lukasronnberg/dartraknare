"""Kameratest: livebild från iPhone med mätvärden i webbläsaren.

    uv run python -m dartraknare.camera_test
"""

import argparse
import json
import threading
import time
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler
from pathlib import Path

import cv2
import numpy as np

from .board import R_DOUBLE_OUT, find_board, judge, measure
from .camera import open_camera
from .server import serve

CAPTURES = Path(__file__).resolve().parent.parent / "captures"
PAGE = (Path(__file__).parent / "camera_test.html").read_bytes()


class State:
    def __init__(self):
        self.lock = threading.Condition()
        self.frame = None
        self.jpeg = None
        self.report = {"found": False}
        self.updated = 0.0


def draw(img, board):
    out = img.copy()
    t = max(2, img.shape[1] // 700)
    cv2.polylines(out, [np.round(board.points(R_DOUBLE_OUT)).astype(np.int32)], True, (0, 220, 255), t, cv2.LINE_AA)
    return out


def handler_for(state):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, body, ctype, code=200):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/":
                self._send(PAGE, "text/html; charset=utf-8")
            elif self.path == "/report":
                with state.lock:
                    body = json.dumps(state.report | {"stalled": time.monotonic() - state.updated > 2}).encode()
                self._send(body, "application/json")
            elif self.path.startswith("/frame.jpg"):
                # En bild per anrop. Webbläsaren hämtar nästa själv och kan därför försöka igen vid fel.
                with state.lock:
                    seen = state.jpeg
                    state.lock.wait_for(lambda: state.jpeg is not seen, 1)
                    jpeg, fresh = state.jpeg, state.jpeg is not seen
                self._send(jpeg if fresh else b"", "image/jpeg", 200 if fresh else 503)
            else:
                self._send(b"", "text/plain", 404)

        def do_POST(self):
            # Kräver egen rubrik så att andra webbsidor inte kan spara bilder.
            if self.path != "/save" or self.headers.get("X-Dart") != "1":
                return self._send(b"", "text/plain", 404)
            with state.lock:
                frame, report = state.frame, state.report
            if frame is None:
                return self._send(b"{}", "application/json", 503)
            CAPTURES.mkdir(exist_ok=True)
            name = datetime.now().strftime("%Y%m%d-%H%M%S-%f")[:-3]
            cv2.imwrite(str(CAPTURES / f"{name}.png"), frame)
            (CAPTURES / f"{name}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
            self._send(json.dumps({"name": f"{name}.png"}).encode(), "application/json")

    return Handler


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--camera", default="iphone", help="del av kamerans namn")
    p.add_argument("--port", type=int, default=8501)
    p.add_argument("--seconds", type=float, help="avsluta efter så här lång tid")
    p.add_argument("--no-browser", action="store_true")
    a = p.parse_args()

    cap, camera = open_camera(a.camera)
    state = State()
    quit_ = threading.Event()
    try:
        server = serve(a.port, handler_for(state), quit_.set)
    except SystemExit:
        cap.release()
        raise
    url = f"http://localhost:{a.port}"
    print(f"Kameratest för {camera}: {url}  (Ctrl+C avslutar)", flush=True)
    if not a.no_browser:
        webbrowser.open(url)

    start = tick = time.monotonic()
    frames, fps, centres, last_ok = 0, 0.0, [], start
    try:
        while not quit_.is_set() and (a.seconds is None or time.monotonic() - start < a.seconds):
            ok, img = cap.read()
            now = time.monotonic()
            if not ok:
                if now - last_ok > 10:
                    raise SystemExit("Ingen bild från kameran på 10 sekunder. Lås iPhonen och försök igen.")
                time.sleep(0.05)
                continue
            last_ok = now
            frames += 1
            if now - tick >= 1:
                fps, frames, tick = frames / (now - tick), 0, now
            board = find_board(img)
            report = {"found": board is not None, "camera": camera, "size": f"{img.shape[1]}×{img.shape[0]}", "fps": round(fps, 1), "black": float(img.mean()) < 5}
            view = img
            if board:
                view = draw(img, board)
                centres = [c for c in centres if now - c[0] < 2] + [(now, board.cx, board.cy)]
                pos = np.array(centres)[:, 1:]
                report["measure"] = measure(img, board)
                report["measure"]["shake_mm"] = round(float(np.hypot(*pos.std(axis=0)) / board.px_per_mm), 2)
                report["rows"] = judge(report["measure"])
            view = cv2.resize(view, None, fx=(s := min(1, 1280 / img.shape[1])), fy=s, interpolation=cv2.INTER_AREA)
            jpeg = cv2.imencode(".jpg", view, [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tobytes()
            with state.lock:
                state.frame, state.jpeg, state.report, state.updated = img, jpeg, report, time.monotonic()
                state.lock.notify_all()
    except KeyboardInterrupt:
        pass
    finally:
        cap.release()
        server.shutdown()
        server.server_close()
        print("Sista mätningen:", json.dumps(state.report, ensure_ascii=False))


if __name__ == "__main__":
    main()
