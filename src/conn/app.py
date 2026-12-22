"""The console and its small API, served by ``conn serve`` (default port 8090).

Every route except ``/healthz`` and ``/`` needs ``Authorization: Bearer <CONN_TOKEN>`` when a token is set.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from . import __version__, views
from .actions import ACTIONS, act
from .live import Live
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
    """What a running console holds: its neighbors, its panels and the live feed that says when to redraw them.
    Nothing else."""

    def __init__(self, cfg: Config, neighbors: Neighbors | None = None) -> None:
        self.cfg = cfg
        self.neighbors = neighbors or Neighbors(cfg)
        self.panels: list[Panel] = build_panels(cfg.panels)
        self.live = Live(cfg.live, self.neighbors, self.panels)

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
            await c.live.stop()
            await c.neighbors.close()

    app = FastAPI(title="Conn", version=__version__, lifespan=lifespan,
                  description="One screen over Lattice, Relay, Sigint, Dispatch, Helm and Seer.")
    app.state.conn = c
    g = guard(cfg.http.token)
    mount_basics(app, lambda: {"ok": True, "site": cfg.site})

    @app.get("/api/info", dependencies=g)
    async def info() -> dict[str, Any]:
        return {"version": __version__, "site": cfg.site, "viewer": cfg.viewer, "neighbors": c.neighbors.names(),
                "panels": [p.name for p in c.panels], "actions": sorted(ACTIONS), "live": c.live.enabled}

    @app.get("/api/live", dependencies=g)
    async def live(request: Request) -> StreamingResponse:
        """Server-sent events telling the console which panels to draw again, from Relay's tail. Each event is
        ``{"type": "refresh", "panels": [...], "subject": ...}`` or ``{"type": "status", "live": bool, "watch": {...}}``.
        No rows travel here: the console reads them from ``/api/panels/{name}``."""
        if not c.live.enabled:
            raise HTTPException(404, "live updates are off: add relay under neighbors, or set live.enabled")

        async def events() -> AsyncIterator[str]:
            feed = c.live.follow()
            nxt: asyncio.Task[dict[str, Any]] | None = None
            try:
                yield ": connected\n\n"
                while not await request.is_disconnected():
                    nxt = nxt or asyncio.ensure_future(anext(feed))
                    done, _ = await asyncio.wait({nxt}, timeout=15)
                    if not done:
                        yield ": keepalive\n\n"
                        continue
                    event, nxt = nxt.result(), None
                    yield f"data: {json.dumps(event)}\n\n"
            finally:
                if nxt:
                    nxt.cancel()
                    with contextlib.suppress(asyncio.CancelledError, StopAsyncIteration):
                        await nxt
                await feed.aclose()

        return StreamingResponse(events(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/api/overview", dependencies=g)
    async def overview(viewer: str | None = None) -> list[dict[str, Any]]:
        return await c.overview(viewer)

    @app.get("/api/panels/{name}", dependencies=g)
    async def panel(name: str, viewer: str | None = None) -> dict[str, Any]:
        try:
            return await c.panel(name, viewer)
        except LookupError as e:
            raise HTTPException(404, str(e)) from e

    async def one(load: Any) -> dict[str, Any]:
        try:
            out: dict[str, Any] = await load
            return out
        except NeighborError as e:
            raise HTTPException(404 if e.status == 404 else 502, str(e)) from e

    @app.get("/api/case/{case_id}", dependencies=g)
    async def case(case_id: str) -> dict[str, Any]:
        """One case from Dispatch, with its chain of messages on Relay and the live values of its entities."""
        return await one(views.case(c.neighbors, case_id))

    @app.get("/api/command/{command_id}", dependencies=g)
    async def command(command_id: str) -> dict[str, Any]:
        """One command from Helm, with its chain of messages on Relay and the live values of its target."""
        return await one(views.command(c.neighbors, command_id))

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
            raise HTTPException(e.status or 502, str(e) if e.status is None else e.detail) from e

    return app
