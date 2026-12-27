"""``conn``: open the terminal console, serve the consoles or the MCP server, or print the overview."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys

from . import __version__
from .settings import Config, load_config


def _console(cfg: Config, a: argparse.Namespace) -> None:
    try:
        from .console import Server
        from .tui import ConnConsole
    except ImportError as e:
        sys.exit(f"conn: the console needs the tui extra: pip install 'conn-console[tui]' ({e})")
    url = a.url or os.environ.get("CONN_URL") or f"http://127.0.0.1:{cfg.http.port}"
    app = ConnConsole(Server(url, cfg.http.token, a.viewer), tab=a.tab, approvals=not a.no_approvals, read_only=a.read_only,
                      splash=not a.no_splash and "NO_COLOR" not in os.environ)
    app.run()
    sys.exit(app.return_code or 0)


def _serve(cfg: Config, a: argparse.Namespace) -> None:
    import uvicorn

    from .app import create_app

    cfg.http.host, cfg.http.port = a.host or cfg.http.host, a.port or cfg.http.port  # the served console reads them
    uvicorn.run(create_app(cfg), host=cfg.http.host, port=cfg.http.port, log_level="info")


def _mcp(cfg: Config, a: argparse.Namespace) -> None:
    from .app import Conn
    from .mcp_server import build_server

    build_server(Conn(cfg)).run()


def _overview(cfg: Config, a: argparse.Namespace) -> None:
    from .app import Conn
    from .console import says_loss

    async def go() -> None:
        c = Conn(cfg)
        try:
            for p in await c.overview(a.viewer):
                print(f"\n{p['title']}  ({len(p['rows'])})" + (f"  - {p['error']}" if p["error"] else ""))
                for r in p["rows"][:10]:
                    said = r | ({"loss": says_loss(r["loss"])} if r.get("loss") else {})
                    print("  " + "  ".join(str(said.get(col, ""))[:40] for col in p["columns"]))
        finally:
            await c.neighbors.close()

    asyncio.run(go())


def _check(cfg: Config, a: argparse.Namespace) -> None:
    from .panels import build_panels

    print(json.dumps({"site": cfg.site, "viewer": cfg.viewer, "neighbors": {k: v.url for k, v in cfg.neighbors.items()},
                      "panels": [p.name for p in build_panels(cfg.panels)]}, indent=2))


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="conn", description="Conn: one screen over all of it. "
                                "With no command, opens the terminal console on a running Conn.")
    p.add_argument("--version", action="version", version=f"conn {__version__}")
    p.add_argument("-c", "--config", help="YAML config (default $CONN_CONFIG)")
    c = p.add_argument_group("console (the default)")
    c.add_argument("--url", help="the Conn to open (default $CONN_URL, else this machine's)")
    c.add_argument("--viewer", help="whose work to show and who is acting (default: that Conn's own viewer)")
    c.add_argument(
        "--tab", default="home", help="the tab to open on, such as cases or system; a panel's name opens the tab that has it"
    )
    c.add_argument("--read-only", action="store_true", help="only show things: offer no actions")
    c.add_argument("--no-approvals", action="store_true", help="don't offer to approve, reject or pause commands, or lift a hold")
    c.add_argument("--no-splash", action="store_true", help="skip the banner")
    sub = p.add_subparsers(dest="cmd")
    s = sub.add_parser("serve", help="serve the terminal console, the web pages and the API")
    s.add_argument("--host")
    s.add_argument("--port", type=int)
    sub.add_parser("mcp", help="run the MCP server (stdio)")
    o = sub.add_parser("overview", help="print every panel in the terminal")
    o.add_argument("--viewer", default=argparse.SUPPRESS)
    sub.add_parser("check", help="load the config and list neighbors and panels")
    a = p.parse_args(argv)
    try:
        cfg = load_config(a.config)
    except Exception as e:
        sys.exit(f"conn: {e}")
    {None: _console, "serve": _serve, "mcp": _mcp, "overview": _overview, "check": _check}[a.cmd](cfg, a)
