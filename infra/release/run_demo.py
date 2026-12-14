#!/usr/bin/env python3
"""Serve the packaged synthetic SmartCampus prototype on a loopback address."""

from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().with_name("offline")
DEMO_ROUTE = re.compile(r"/(?:legacy|privacy|signin|auth/callback|demo(?:/course/[\w-]+)?|app(?:/[\w/-]+)?)/?")


class DemoHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=ROOT, **kwargs)

    def send_head(self):
        path = urlsplit(self.path).path
        if path == "/" or DEMO_ROUTE.fullmatch(path):
            self.path = "/index.html"
        elif not re.fullmatch(r"/(?:assets/)?[\w.-]+\.(?:html|css|js|svg)", path):
            self.send_error(404)
            return None
        return super().send_head()


def main():
    if not (ROOT / "index.html").is_file():
        raise SystemExit("Extract the complete exam ZIP before running this command.")
    with ThreadingHTTPServer(("127.0.0.1", 0), DemoHandler) as server:
        print(f"Open http://127.0.0.1:{server.server_port}/ in your browser.", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
