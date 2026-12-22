"""What the Docker image runs."""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]


@pytest.fixture
def answering() -> Iterator[HTTPServer]:
    """Something that answers ``/healthz`` on a port of its own, as Conn does."""

    class Healthz(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200 if self.path == "/healthz" else 404)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Healthz)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def healthy(**env: str) -> bool:
    """Run the image's own HEALTHCHECK here."""
    [line] = [x for x in (ROOT / "Dockerfile").read_text().splitlines() if x.startswith("HEALTHCHECK")]
    python, *args = shlex.split(line.partition(" CMD ")[2])
    assert python == "python"
    clean = {k: v for k, v in os.environ.items() if not k.startswith("CONN_") and "proxy" not in k.lower()}
    return subprocess.run([sys.executable, *args], env=clean | env, capture_output=True, timeout=30).returncode == 0


def test_the_health_check_asks_the_port_conn_serves_on(answering: HTTPServer, tmp_path: Path) -> None:
    """#19: it always asked 8090, so Docker called a Conn on any other port unhealthy."""
    config = tmp_path / "conn.yaml"
    config.write_text(f"http: {{port: {answering.server_port}}}\n")
    assert healthy(CONN_CONFIG=str(config))
    assert healthy(CONN_PORT=str(answering.server_port))
    config.write_text("http: {port: 1}\n")  # nothing answers there
    assert not healthy(CONN_CONFIG=str(config))
