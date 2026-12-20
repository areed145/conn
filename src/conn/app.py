"""The console and its small API, served by ``conn serve`` (default port 8090).

Every route except ``/healthz`` and ``/`` needs ``Authorization: Bearer <CONN_TOKEN>`` when a token is set.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from . import __version__
from .actions import ACTIONS, act
from .neighbors import NeighborError, Neighbors
from .node import guard, mount_basics
from .panels import Panel, build_panels, render
from .settings import Config


class ActIn(BaseModel):
    action: str = Field(examples=["approve_command"])
    target: str | None = Field(None, description="The task or command id the action is on")
    fields: dict[str, Any] = Field(default_factory=dict)
    viewer: str | None = None


class Conn:
    """What a running console holds: its neighbors and panels. Nothing else."""

    def __init__(self, cfg: Config, neighbors: Neighbors | None = None) -> None:
        self.cfg = cfg
        self.neighbors = neighbors or Neighbors(cfg)
        self.panels: list[Panel] = build_panels(cfg.panels)

    async def overview(self, viewer: str | None = None) -> list[dict[str, Any]]:
        who = viewer or self.cfg.viewer
        return list(await asyncio.gather(*(render(p, self.neighbors, who) for p in self.panels)))

    async def panel(self, name: str, viewer: str | None = None) -> dict[str, Any]:
        p = next((p for p in self.panels if p.name == name), None)
        if p is None:
            raise LookupError(f"no panel {name!r}")
        return await render(p, self.neighbors, viewer or self.cfg.viewer)


def create_app(cfg: Config, conn: Conn | None = None) -> FastAPI:
    c = conn or Conn(cfg)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            await c.neighbors.close()

    app = FastAPI(title="Conn", version=__version__, lifespan=lifespan,
                  description="One screen over Lattice, Relay, Sigint, Dispatch, Helm and Seer.")
    app.state.conn = c
    g = guard(cfg.http.token)
    mount_basics(app, lambda: {"ok": True, "site": cfg.site})

    @app.get("/api/info", dependencies=g)
    async def info() -> dict[str, Any]:
        return {"version": __version__, "site": cfg.site, "viewer": cfg.viewer, "neighbors": c.neighbors.names(),
                "panels": [p.name for p in c.panels], "actions": sorted(ACTIONS)}

    @app.get("/api/overview", dependencies=g)
    async def overview(viewer: str | None = None) -> list[dict[str, Any]]:
        return await c.overview(viewer)

    @app.get("/api/panels/{name}", dependencies=g)
    async def panel(name: str, viewer: str | None = None) -> dict[str, Any]:
        try:
            return await c.panel(name, viewer)
        except LookupError as e:
            raise HTTPException(404, str(e)) from e

    @app.post("/api/act", dependencies=g)
    async def do(body: ActIn) -> Any:
        """Forward one action to the piece that owns it. Its answer, or its refusal, comes back unchanged."""
        try:
            return await act(c.neighbors, body.action, body.viewer or cfg.viewer, body.target, body.fields)
        except LookupError as e:
            raise HTTPException(404, str(e)) from e
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        except NeighborError as e:
            raise HTTPException(502, str(e)) from e

    return app
