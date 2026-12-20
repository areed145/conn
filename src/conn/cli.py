"""``conn``: run the console or its MCP server, or print the overview in a terminal."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

from . import __version__
from .settings import Config, load_config


def _serve(cfg: Config, a: argparse.Namespace) -> None:
    import uvicorn

    from .app import create_app

    uvicorn.run(create_app(cfg), host=a.host or cfg.http.host, port=a.port or cfg.http.port, log_level="info")


def _mcp(cfg: Config, a: argparse.Namespace) -> None:
    from .app import Conn
    from .mcp_server import build_server

    build_server(Conn(cfg)).run()


def _overview(cfg: Config, a: argparse.Namespace) -> None:
    from .app import Conn

    async def go() -> None:
        c = Conn(cfg)
        try:
            for p in await c.overview(a.viewer):
                print(f"\n{p['title']}  ({len(p['rows'])})" + (f"  - {p['error']}" if p["error"] else ""))
                for r in p["rows"][:10]:
                    print("  " + "  ".join(str(r.get(col, ""))[:40] for col in p["columns"]))
        finally:
            await c.neighbors.close()

    asyncio.run(go())


def _check(cfg: Config, a: argparse.Namespace) -> None:
    from .panels import build_panels

    print(json.dumps({"site": cfg.site, "viewer": cfg.viewer, "neighbors": {k: v.url for k, v in cfg.neighbors.items()},
                      "panels": [p.name for p in build_panels(cfg.panels)]}, indent=2))


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="conn", description="Conn: one screen over all of it.")
    p.add_argument("--version", action="version", version=f"conn {__version__}")
    p.add_argument("-c", "--config", help="YAML config (default $CONN_CONFIG)")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="run the console")
    s.add_argument("--host")
    s.add_argument("--port", type=int)
    sub.add_parser("mcp", help="run the MCP server (stdio)")
    o = sub.add_parser("overview", help="print every panel in the terminal")
    o.add_argument("--viewer")
    sub.add_parser("check", help="load the config and list neighbors and panels")
    a = p.parse_args(argv)
    try:
        cfg = load_config(a.config)
    except Exception as e:
        sys.exit(f"conn: {e}")
    {"serve": _serve, "mcp": _mcp, "overview": _overview, "check": _check}[a.cmd](cfg, a)
