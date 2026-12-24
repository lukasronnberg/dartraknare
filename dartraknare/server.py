"""Startar den lokala webbservern och tar över från ett tidigare fönster som glömts öppet."""

import errno
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer


def serve(port, handler, on_quit):
    """Startar servern i en egen tråd. `on_quit` anropas när en nyare start vill ta över."""

    class Handler(handler):
        def do_POST(self):
            if self.path == "/quit" and self.headers.get("X-Dart") == "1":
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()
                on_quit()
            else:
                super().do_POST()

    server = _bind(port, Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


class Server(ThreadingHTTPServer):
    request_queue_size = 128  # sidan hämtar många filer på en gång, och standardvärdet 5 nekar några av dem


def _bind(port, handler):
    asked = False
    for _ in range(40):
        try:
            return Server(("127.0.0.1", port), handler)
        except OSError as e:
            if e.errno != errno.EADDRINUSE:
                raise
        if not asked:
            asked = True
            if not _ask_to_quit(port):
                break
            print("Stänger det tidigare fönstret ...", flush=True)
        time.sleep(0.25)
    raise SystemExit(
        f"Ett annat program använder redan port {port}, troligen ett kasttest eller kameratest som är igång.\n"
        "Gå till dess Terminal-fönster, tryck Ctrl+C och starta sedan om."
    )


def _ask_to_quit(port):
    request = urllib.request.Request(f"http://127.0.0.1:{port}/quit", b"", {"X-Dart": "1"})
    try:
        with urllib.request.urlopen(request, timeout=3) as r:
            return r.status == 200
    except (urllib.error.URLError, OSError):
        return False
