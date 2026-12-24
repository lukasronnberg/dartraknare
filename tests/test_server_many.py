import threading
import urllib.request
from http.server import BaseHTTPRequestHandler

from dartraknare.server import serve


def test_many_files_at_once():
    """Sidan hämtar ett tjugotal filer samtidigt. Nekas en av dem startar spelet inte."""

    class Ok(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *a):
            pass

    server = serve(0, Ok, lambda: None)
    assert server.request_queue_size >= 64
    port, got, gate = server.server_address[1], [], threading.Barrier(60)

    def get():
        gate.wait()
        got.append(urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5).read())

    threads = [threading.Thread(target=get) for _ in range(60)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    server.shutdown()
    assert got == [b"ok"] * 60
