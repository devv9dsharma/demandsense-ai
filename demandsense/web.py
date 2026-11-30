"""Serve the local dashboard and its immutable evaluation result on loopback."""

from functools import partial
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

ASSETS = Path(__file__).resolve().parent.parent / "dashboard"
ROUTES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
}


class Dashboard(BaseHTTPRequestHandler):
    def __init__(self, *args, run: Path, **kwargs):
        self.run = run
        super().__init__(*args, **kwargs)

    def do_GET(self):
        self.send_resource(include_body=True)

    def do_HEAD(self):
        self.send_resource(include_body=False)

    def send_resource(self, include_body: bool):
        route = urlsplit(self.path).path
        if route == "/api/run":
            path, media_type = self.run, "application/json"
        elif route in ROUTES:
            filename, media_type = ROUTES[route]
            path = ASSETS / filename
        else:
            self.send_error(404)
            return
        try:
            content = path.read_bytes()
        except OSError:
            self.send_error(503, "Dashboard resource is unavailable")
            return
        self.send_response(200)
        self.send_header("Content-Type", media_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if include_body:
            try:
                self.wfile.write(content)
            except (BrokenPipeError, ConnectionResetError):
                pass


def open_server(output: Path, port: int) -> HTTPServer:
    if not 0 <= port <= 65535:
        raise ValueError("port must be 0–65535")
    pointer = output / "latest.json"
    if not pointer.is_file():
        raise ValueError(f"no run at {output}. Run make reproduce using the same WORK path")
    latest = json.loads(pointer.read_text())
    run_id = latest.get("run_id") if isinstance(latest, dict) else None
    if not isinstance(run_id, str) or not re.fullmatch(r"[a-f0-9]{24}", run_id):
        raise ValueError("invalid run ID in latest.json")
    run = output / run_id / "dashboard.json"
    if not run.is_file():
        raise ValueError("run is missing dashboard.json")
    return HTTPServer(("127.0.0.1", port), partial(Dashboard, run=run))


def serve(output: Path, port: int) -> None:
    with open_server(output, port) as server:
        print(f"DemandSense AI · http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
