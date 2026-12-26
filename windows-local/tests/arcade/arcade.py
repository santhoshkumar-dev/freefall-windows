"""The game hall of the tests: small games that need quick eyes and hands, on pages of our own. They are served on this PC only, and tell what happened in them.

python -B tests/arcade/arcade.py            opens the hall at http://127.0.0.1:8177 for whoever wants to play
"""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PAGE = Path(__file__).with_name("index.html")
GAMES = ("reaction", "aim", "sequence", "numbers", "visual", "chimp", "verbal", "shapes", "vault")


class Hall(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port=0):
        self.notes = []  # what the games told: {game, kind, when, ...}
        super().__init__(("127.0.0.1", port), Door)
        threading.Thread(target=self.serve_forever, kwargs=dict(poll_interval=0.2), daemon=True).start()

    def url(self, game="", **more):
        return f"http://127.0.0.1:{self.server_port}/{game}" + (
            "?" + "&".join(f"{k}={v}" for k, v in more.items()) if more else ""
        )

    def last(self, game, kind):
        return next((one for one in reversed(self.notes) if one["game"] == game and one["kind"] == kind), None)


class Door(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def answer(self, data=b"", kind="text/plain"):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.answer(PAGE.read_bytes() if self.path != "/favicon.ico" else b"", "text/html; charset=utf-8")

    def do_POST(self):
        said = json.loads(self.rfile.read(min(100_000, int(self.headers.get("Content-Length") or 0))) or "{}")
        self.server.notes.append(dict(said, when=time.monotonic()))
        self.answer()


if __name__ == "__main__":
    hall = Hall(8177)
    print(hall.url())
    while True:
        time.sleep(1)
