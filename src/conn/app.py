"""The consoles and their small API, served by ``conn serve`` (default port 8090): the terminal console at ``/``
(:mod:`conn.terminal`), the web pages at ``/web``, which are the map and the panels, and the phone's page at ``/m/``.

Once a token or sign-in is configured, every route that shows or does anything needs one of them; :mod:`conn.signin`
says who is looking.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import sys
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import quote

import httpx
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import RedirectResponse, Response, StreamingResponse
from pydantic import BaseModel, Field, field_validator, model_validator

from . import (
    __version__,
    ahead,
    alarm_saving,
    alarms,
    aside,
    cameras,
    cards,
    document_limits,
    documents,
    methods,
    processes,
    reach,
    second,
    site_map,
    spot,
    views,
    visits,
)
from .actions import ACTIONS, act
from .by_project import Projects
from .charts import mount_charts
from .live import Live
from .measures import MOST_DAYS, measures
from .neighbors import NeighborError, Neighbors
from .node import mount_basics
from .notes import listing as note_listing
from .panels import Hierarchy, Panel, build_panels, render
from .practice import Practice
from .second import with_changes
from .settings import Config
from .signin import Door, Looking, Viewer, mount_sign_in

log = logging.getLogger("conn")


Project = Annotated[str | None, Query(min_length=1, description="Only of this project, as GET /api/projects names it")]


class MethodIn(BaseModel):
    inputs: dict[str, Any] = Field(description="As the method's own inputs say, in GET /api/methods/{name}")


class ActIn(BaseModel):
    action: str = Field(examples=["approve_command"])
    target: str | None = Field(None, description="The task or command id the action is on")
    fields: dict[str, Any] = Field(default_factory=dict)
    viewer: str | None = None


class TryOut(BaseModel):
    """One try to save an alarm, as :func:`conn.alarm_draft.check` left it in the draft."""

    alarm: dict[str, Any]
    rule: dict[str, Any] | None = None
    open: bool = False


class DraftIn(BaseModel, extra="allow"):
    """An alarm that is being made, as the page keeps it. What an alarm says of it is Sigint's to judge."""

    id: str | None = None
    version: int | None = None
    ruleVersion: int | None = None  # noqa: N815 - the page's own name for it
    wasRule: dict[str, Any] | None = None  # noqa: N815
    until: str | None = None
    tries: list[TryOut] | None = Field(None, max_length=100)

    @field_validator("until")
    @classmethod
    def _is_a_time(cls, v: str | None) -> str | None:
        if v is not None and datetime.fromisoformat(v).tzinfo is None:
            raise ValueError("until needs its offset, such as 2026-12-24T18:00:00-06:00")
        return v  # as it was: the same text again is the same alarm again


class SaveIn(BaseModel):
    draft: DraftIn
    step: Literal["check", "send"]
    stage: Literal["draft", "trial", "on"] = "on"

    @model_validator(mode="after")
    def _is_checked(self) -> SaveIn:
        if self.step == "send" and not (self.draft.id and self.draft.tries):
            raise ValueError("a draft is sent once it is checked: it has an id and its tries then")
        return self


class PreviewIn(BaseModel):
    target: str = Field(description="The Lattice id of a thing")
    action: str = Field(examples=["climate.set_temperature"])
    params: dict[str, Any] = Field(default_factory=dict)


class PracticeIn(BaseModel):
    site: str
    role: str = Field(description="The seat to take, one of the site's in GET /api/practice")
    upset: str | None = Field(None, description="One that the seat is for. None: a surprise")
    seed: str | None = Field(None, description="Of one that was practiced before, to have the same again")


class HandIn(BaseModel):
    what: str = Field(examples=["reset"], description="One of the site's by_hand in GET /api/practice")
    thing: str = Field(examples=["W-1"])


class TryIn(BaseModel):
    alarm: dict[str, Any] = Field(description="The alarm, as Sigint's `PUT /ops/alarms/{id}` takes it")
    since: str = Field("7D", description="How far back, up to 31D")


class Conn:
    """What a running console holds: its neighbors, its panels and the live feed that says when to redraw them.
    Nothing else."""

    def __init__(self, cfg: Config, neighbors: Neighbors | None = None, practice: Practice | None = None) -> None:
        self.cfg = cfg
        self.neighbors = neighbors or Neighbors(cfg)
        self.panels: list[Panel] = build_panels(with_changes(cfg.panels, self.neighbors))
        self.live = Live(cfg.live, self.neighbors, self.panels)
        self.projects = Projects()
        self.practice = practice or Practice(cfg)

    async def asking(self, token: str | None = None, project: str | None = None) -> Neighbors:
        """The neighbors as whoever is looking asks them, about one project or all."""
        return await self.projects.only(self.neighbors.as_person(token), project)

    async def overview(
        self, viewer: str | None = None, token: str | None = None, project: str | None = None
    ) -> list[dict[str, Any]]:
        """Every panel for ``viewer``; ``token`` is the sign-in of whoever is looking, if they signed in."""
        who, n = viewer or self.cfg.viewer, await self.asking(token, project)
        return list(await asyncio.gather(*(render(p, n, who) for p in self.panels)))

    async def panel(
        self, name: str, viewer: str | None = None, token: str | None = None, project: str | None = None
    ) -> dict[str, Any]:
        p = next((p for p in self.panels if p.name == name), None)
        if p is None:
            raise LookupError(f"no panel {name!r}")
        return await render(p, await self.asking(token, project), viewer or self.cfg.viewer)


def _serve_terminal(app: FastAPI, cfg: Config, door: Door) -> bool:
    """Serve the terminal console at ``/``, reading this Conn over its own API. False when it can't be."""
    if not cfg.http.console:
        return False
    signed_in = bool(cfg.sign_in and cfg.http.console_sign_in)  # each person's console reads and acts with their own sign-in
    if cfg.sign_in and not signed_in and not cfg.http.token:  # it would read with the token, and there is none
        return False
    try:
        from .tabs import JOINED, TRENDS
        from .terminal import People, Person, mount
        from .tui import HOME
    except ImportError as e:
        log.warning("the terminal console needs the tui extra (%s); serving the web pages only", e)
        return False
    host = {"0.0.0.0": "127.0.0.1", "::": "::1"}.get(cfg.http.host, cfg.http.host)
    command = [sys.executable, "-m", "conn", "--url", f"http://{f'[{host}]' if ':' in host else host}:{cfg.http.port}"]

    async def who(cookies: Mapping[str, str]) -> Person | None:
        known = await door.signed_in(cookies)
        return Person(known[0], {"CONN_TOKEN": known[1]}, known[2]) if known else None

    if not signed_in and (not cfg.http.console_sign_in or not cfg.http.token):
        # Nobody has said who they are, so it shows things only; and an approved command changes equipment, whatever is set.
        command.append("--no-approvals" if cfg.http.console_act else "--read-only")
    mount(app, piece="conn", command=command, env={"CONN_TOKEN": cfg.http.token} if cfg.http.token and not signed_in else {},
          token=cfg.http.token, sign_in=cfg.http.console_sign_in, people=People(who) if signed_in else None,
          limit=cfg.http.consoles, tabs=[HOME, TRENDS, *JOINED, *cfg.panels, *(f"{p}-panel" for p in cfg.panels)])
    return True


def create_app(cfg: Config, conn: Conn | None = None, *, transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    c = conn or Conn(cfg)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            await c.live.stop()
            await c.neighbors.close()
            await c.practice.close()

    app = FastAPI(title="Conn", version=__version__, lifespan=lifespan,
                  description="One screen over Lattice, Relay, Sigint, Dispatch, Helm and Seer.")
    app.state.conn = c
    door = app.state.door = Door(cfg, transport)
    mount_sign_in(app, door)
    views_of = mount_charts(app, cfg.grafana, door, transport) if cfg.grafana else None
    commit = os.environ.get("CONN_COMMIT", "")  # set when the image is built (Dockerfile)
    placed = "lattice" in cfg.neighbors  # the map is the first page, where something says where things are
    told = {"ok": True, "site": cfg.site} | ({"commit": commit} if commit else {})
    mount_basics(app, lambda: told, "/map" if placed else "/panels")
    terminal = _serve_terminal(app, cfg, door)
    if not terminal:

        @app.get("/", include_in_schema=False)
        async def console() -> RedirectResponse:
            return RedirectResponse("web")

    @app.get("/api/info")
    async def info(who: Looking) -> dict[str, Any]:
        return {"version": __version__, "site": cfg.site, "viewer": who.name or cfg.viewer,
                "person": who.name, "neighbors": c.neighbors.names(), "panels": [p.name for p in c.panels],
                "actions": sorted(ACTIONS), "live": c.live.enabled, "trends": [t.model_dump() for t in cfg.trends],
                "widgets": [w.model_dump() for w in cfg.widgets], "practice": bool(c.practice.sites),
                "charts": "/charts/" if cfg.grafana else None}

    @app.get("/api/live")
    async def live(who: Looking, request: Request) -> StreamingResponse:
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

    @app.get("/api/menu", response_class=Response)
    async def menu(who: Looking) -> Response:
        """The deployment's own menu of sites, a script for the pages' headers (``menu`` in the config). It can hold private
        addresses, so only someone who is let in gets it, and nothing on the way keeps it. ``204`` without one."""
        try:
            script = Path(cfg.menu).read_bytes() if cfg.menu else b""
        except OSError as e:
            log.warning("the menu of sites can't be read: %s", e)
            script = b""
        return Response(script or None, 200 if script else 204, {"Cache-Control": "private, no-store"}, "text/javascript")

    @app.get("/api/pages")
    async def pages(who: Looking) -> list[dict[str, Any]]:
        """What the header of every page leads to: Conn's own pages, then the views of its Grafana, a group for each of their
        folders. Each has a ``title`` and a ``url``; a group of several has them in ``pages``."""
        own = ({"Map": "/map"} if placed else {}) | {"Work": "/panels", "Alarms": "/m/#/alarms", "Places": "/m/#/places"}
        if terminal:
            own["Terminal"] = "/"
        listed = await views_of.listed() if views_of else []
        return [*({"title": title, "url": url} for title, url in own.items()), *listed]

    @app.get("/api/projects")
    async def projects(who: Looking) -> list[dict[str, Any]]:
        """The projects that the pieces work, this node's own first: each a namespace in Lattice (``name``) with its ``sites``,
        whether it is an ``exercise``, and how many cases are ``open`` there and ``urgent``. Empty when no piece here can say."""
        return await c.projects.listed(c.neighbors.as_person(who.token))

    @app.get("/api/overview")
    async def overview(who: Looking, viewer: str | None = None, project: Project = None) -> list[dict[str, Any]]:
        return await c.overview(viewer or who.name, who.token, project)

    @app.get("/api/panels/{name}")
    async def panel(who: Looking, name: str, viewer: str | None = None, project: Project = None) -> dict[str, Any]:
        try:
            return await c.panel(name, viewer or who.name, who.token, project)
        except LookupError as e:
            raise HTTPException(404, str(e)) from e

    async def one(load: Any) -> dict[str, Any]:
        try:
            out: dict[str, Any] = await load
            return out
        except NeighborError as e:
            raise HTTPException(404 if e.status == 404 else 502, str(e)) from e

    async def asked(load: Any) -> Any:
        """As :func:`one`, with an owner's refusal passed on as it is, for a person to put right."""
        try:
            return await load
        except NeighborError as e:
            raise HTTPException(e.status or 502, str(e) if e.status is None else e.detail) from e

    def acting(who: Viewer, viewer: str | None = None) -> str:
        """Whose action it is, or a refusal when nobody can say."""
        if cfg.sign_in and who.name is None:
            raise HTTPException(403, "the shared token may only read once sign-in is on: sign in to act")
        if who.name and viewer not in (None, who.name):
            raise HTTPException(403, f"you are signed in as {who.name}, so you can't act as {viewer}")
        return who.name or viewer or cfg.viewer

    @app.get("/api/case/{case_id}")
    async def case(who: Looking, case_id: str, viewer: str | None = None) -> dict[str, Any]:
        """One case from Dispatch, with its chain of messages on Relay and the live values of its entities."""
        me = who.name or viewer or cfg.viewer
        return await one(views.case(c.neighbors.as_person(who.token), case_id, me)) | {"viewer": me, "cameras": bool(cfg.cameras)}

    def may_look(who: Viewer) -> None:
        if cfg.cameras and cfg.sign_in and who.name is None:
            raise HTTPException(403, "the shared token can't see a camera once sign-in is on: sign in to look")

    @app.get("/api/case/{case_id}/cameras")
    async def case_cameras(who: Looking, case_id: str) -> dict[str, Any]:
        """The cameras nearest to what a case is about, of those the config lists. Apart from the case, which waits for none."""
        may_look(who)
        return await one(cameras.listing(c.neighbors.as_person(who.token), case_id))

    @app.get("/api/case/{case_id}/cameras/{name}/{moment}")
    async def case_still(who: Looking, case_id: str, name: str, moment: cameras.Moment) -> Response:
        """A still from one of them, from ``then``, when the alarm went off, or ``now``. Nobody on the way may keep it."""
        may_look(who)
        return await picture(cameras.still(c.neighbors.as_person(who.token), case_id, name, moment, transport))

    async def picture(load: Any) -> Response:
        try:
            got, kind = await asked(load)
        except cameras.NoPicture as e:
            raise HTTPException(e.status, str(e)) from e
        headers = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}
        return Response(got, media_type=kind, headers=headers)

    @app.get("/api/thing/{target}")
    async def thing(who: Looking, target: str, case: str | None = None) -> dict[str, Any]:
        """One thing in Lattice: its values, what can be asked of it (from a ``case``, if there is one), and its latest commands"""
        viewer = who.name or ("" if cfg.sign_in else cfg.viewer)  # where people sign in, nobody is looking until they do
        looks = any(x.page for x in cfg.cameras)
        got = await one(views.thing(c.neighbors.as_person(who.token), target, viewer, case))
        return got | {"viewer": viewer, "cameras": looks}

    @app.get("/api/cards")
    async def things_cards(who: Looking, entity: str) -> dict[str, Any]:
        """What every piece has to show about one thing, as cards in one shape, what needs a person first."""
        return await cards.about(c.neighbors.as_person(who.token), entity)

    @app.get("/api/thing/{target}/cameras")
    async def thing_cameras(who: Looking, target: str) -> dict[str, Any]:
        """The camera that this thing is, where the config says that its own ``page`` may show it. Empty for anything else."""
        may_look(who)
        return await one(cameras.of_thing(c.neighbors.as_person(who.token), target))

    @app.get("/api/thing/{target}/cameras/{name}/now")
    async def thing_still(who: Looking, target: str, name: str) -> Response:
        """Its picture from now. Nobody on the way may keep it."""
        may_look(who)
        return await picture(cameras.still_of_thing(c.neighbors.as_person(who.token), target, name, transport))

    @app.get("/api/thing/{target}/spot")
    async def where_on_the_map(who: Looking, target: str) -> dict[str, Any]:
        """Where a thing is: a small drawing of what is around it, from the shapes that Lattice has."""
        return await one(spot.spot(c.neighbors.as_person(who.token), target))

    @app.get("/api/thing/{target}/documents")
    async def about_thing(who: Looking, target: str) -> dict[str, Any]:
        """What documents and records say about one thing, by document, from Dossier. ``documents`` is null without one."""
        return await one(documents.about(c.neighbors.as_person(who.token), target))

    @app.get("/api/document-page/{version}/{number}")
    async def document_page(who: Looking, version: str, number: int) -> Response:
        """One page of a drawing or a PDF, as a picture, from Dossier."""
        png = await asked(documents.page(c.neighbors.as_person(who.token), version, number))
        return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})

    @app.get("/api/commands")
    async def commands(who: Looking, project: Project = None) -> dict[str, Any]:
        """The commands that wait, the holds, the latest that ran or didn't, and the sites that can be put on hold."""
        return await one(views.commands(await c.asking(who.token, project))) | {"viewer": who.name or cfg.viewer}

    @app.get("/api/latest")
    async def latest(who: Looking, entity: list[str] = Query(max_length=100)) -> dict[str, Any]:  # noqa: B008
        """The latest values of what a case is about, from Relay and Sigint. It can take a few seconds."""
        return await views.latest(c.neighbors.as_person(who.token), entity)

    @app.get("/api/command/{command_id}")
    async def command(who: Looking, command_id: str, viewer: str | None = None) -> dict[str, Any]:
        """One command from Helm, with its chain of messages on Relay, the case it was asked for and, while it waits, the live
        values of its target and what Helm would say to the viewer's yes."""
        me = who.name or viewer or cfg.viewer  # whom an action would be from
        by = "" if cfg.sign_in and not (who.name or viewer) else me  # where people sign in, nobody is looking until they do
        return await one(views.command(c.neighbors.as_person(who.token), command_id, by)) | {"viewer": me}

    @app.post("/api/preview")
    async def preview(who: Looking, body: PreviewIn) -> dict[str, Any]:
        """What Helm would say of a command, and what would show that it worked. Nothing is asked for."""
        if cfg.sign_in and who.name is None:  # it goes in Helm's audit log, so it says who looked
            raise HTTPException(403, "the shared token may only read once sign-in is on: sign in to ask what Helm would do")
        asked_for = body.model_dump() | {"requested_by": who.name or cfg.viewer}
        got = await asked(c.neighbors.as_person(who.token).post("helm", "/commands/preview", asked_for))
        return {k: v for k, v in got.items() if k not in ("would", "adapter")}  # they name addresses inside the house

    @app.get("/api/handover")
    async def draft(who: Looking, viewer: str | None = None) -> dict[str, Any]:
        """What the viewer would hand over now, and the handovers on offer to or from them, from Dispatch."""
        return await one(views.handover(c.neighbors.as_person(who.token), viewer or who.name or cfg.viewer))

    @app.get("/api/handovers")
    async def offers(who: Looking, viewer: str | None = None, project: Project = None) -> dict[str, Any]:
        """The open handovers to or from the viewer, from Dispatch."""
        return await one(views.offers(await c.asking(who.token, project), viewer or who.name or cfg.viewer))

    @app.get("/api/notes")
    async def notes(who: Looking, viewer: str | None = None, entity: str | None = None) -> dict[str, Any]:
        """The viewer's notes that aren't done, or everyone's about the thing ``entity``, with when each reminds, from Dispatch.
        ``notes`` is null when that is too old to keep any."""
        name = viewer or who.name or cfg.viewer
        return {"viewer": name, "notes": await one(note_listing(c.neighbors.as_person(who.token), name, entity))}

    @app.get("/api/handover/{handover_id}")
    async def handover(who: Looking, handover_id: str) -> dict[str, Any]:
        """One handover from Dispatch, with who is looking at it."""
        h = await one(c.neighbors.as_person(who.token).get("dispatch", f"/handovers/{handover_id}"))
        return {"viewer": who.name or cfg.viewer, "handover": h}

    @app.get("/api/document-limits")
    async def in_documents(who: Looking, project: Project = None) -> dict[str, Any]:
        """The limits that documents give, each beside Sigint's own, from Sigint. ``items`` is null when that has none to show."""
        return await one(document_limits.listing(await c.asking(who.token, project)))

    @app.get("/api/aside")
    async def set_aside(who: Looking, project: Project = None) -> dict[str, Any]:
        """The shelved alarms and the repairs put off, from Dispatch. Each is null when that is too old to say."""
        return {"site": cfg.site, "viewer": who.name or cfg.viewer} | await one(aside.listing(await c.asking(who.token, project)))

    @app.get("/api/second-person")
    async def second_person(who: Looking, entity: str | None = None, project: Project = None) -> dict[str, Any]:
        """The changes that wait for a second person, from Sigint, Dispatch and Helm, and the alarms and rules that take two
        people and are off or looser now: all, or those about the thing ``entity``. The latter is null when Sigint can't say."""
        return {"viewer": who.name or cfg.viewer} | await second.listing(await c.asking(who.token, project), entity)

    @app.get("/api/ahead")
    async def coming(
        who: Looking,
        viewer: str | None = None,
        project: Project = None,
        hours: int = Query(ahead.HOURS, ge=1, le=ahead.MOST_HOURS),
    ) -> dict[str, Any]:
        """What is coming in the next ``hours``, what is on already first: what a source outside such as a weather office expects,
        from Relay, and from Dispatch the next change of shift, what stops being shelved, the repairs due, the check-ins and the
        viewer's reminders. ``errors`` says which of these couldn't be read."""
        name = viewer or who.name or cfg.viewer
        return {"viewer": name} | await ahead.listing(await c.asking(who.token, project), name, hours)

    @app.get("/api/visits")
    async def out(who: Looking, project: Project = None) -> dict[str, Any]:
        """Who said that they are out at a place, and the sites that keep that, from Dispatch. Each is null when that is too old
        to say."""
        project = None if who.made_up else project  # Dispatch gives them only their own, and nobody else's list is read as them
        return {"viewer": who.name or cfg.viewer} | await one(visits.listing(await c.asking(who.token, project)))

    @app.get("/api/visits/places")
    async def visit_places(who: Looking, q: str, site: str) -> Any:
        """The things in Lattice that fit ``q`` in the project of ``site``, to pick where somebody is going."""
        return await asked(visits.places(c.neighbors.as_person(who.token), c.projects, q, site))

    @app.get("/api/reach")
    async def ways(who: Looking, viewer: str | None = None) -> Any:
        """How the viewer is reached, how each way is doing, and the channels they can choose from, from Relay."""
        me = viewer or who.name or cfg.viewer
        if cfg.sign_in and who.name is None:  # the shared token doesn't say whose it is
            raise HTTPException(403, "sign in to see how you are reached: the shared token can't")
        if who.name and me != who.name:  # an address is its person's to see
            raise HTTPException(403, f"you are signed in as {who.name}, so you can't see how {me} is reached")
        return await asked(reach.mine(c.neighbors.as_person(who.token), me))

    @app.get("/api/on-call")
    async def on_call(who: Looking, project: Project = None) -> Any:
        """Who holds each role now, from Dispatch, with a ``warning`` when a page might not reach them."""
        return await asked(reach.on_call(await c.asking(who.token, project)))

    @app.get("/api/measures")
    async def handled(who: Looking, days: int = Query(7, ge=1, le=MOST_DAYS)) -> dict[str, Any]:
        """How well the last ``days`` of alarms were handled, from Sigint, Dispatch and Helm, each number beside its target."""
        return await measures(c.neighbors.as_person(who.token), days)

    @app.get("/api/hierarchy")
    async def hierarchy(who: Looking, open: list[str] | None = Query(None), hierarchy: str | None = None,  # noqa: B008
                        project: Project = None) -> dict[str, Any]:  # fmt: skip
        """Where things are, from Lattice, each with its last value, from Relay: the tops, and what is under each id in
        ``open``. Without it the tops are open; ``open=`` alone closes everything. A panel, as ``/api/panels/{name}`` has it, with
        the ``hierarchies`` to pick from: ``hierarchy`` is the one to show."""
        opened = None if open is None else {x for x in open if x}
        return await render(Hierarchy(opened, hierarchy), await c.asking(who.token, project), who.name or cfg.viewer)

    @app.get("/api/map")
    async def on_the_map(who: Looking, project: Project = None) -> dict[str, Any]:
        """Where things are, as GeoJSON, with what is wrong, what it reaches and what is being done about it. ``errors`` says
        which pieces couldn't add their part."""
        return await one(site_map.site_map(await c.asking(who.token, project)))

    @app.get("/api/map/moving")
    async def what_moves(who: Looking, project: Project = None) -> dict[str, Any]:
        """What each sensor sees now, such as aircraft, for the map: small enough to ask for every few seconds."""
        return await one(site_map.moving(await c.asking(who.token, project)))

    @app.get("/api/map/layers/{layer_id:path}")
    async def map_layer(who: Looking, layer_id: str) -> dict[str, Any]:
        """What a map file holds that isn't a thing, such as roads, as GeoJSON from Dossier."""
        return await one(site_map.layer(c.neighbors.as_person(who.token), layer_id))

    @app.get("/api/things")
    async def things(who: Looking, q: str, project: Project = None) -> Any:
        """The things in Lattice that fit ``q``, to pick what an alarm watches or a view charts. Those of ``project`` come first,
        and without words only those of it that send numbers are listed."""
        return await asked(alarms.things(await c.asking(who.token, project), q))

    @app.get("/api/readings")
    async def readings(who: Looking, entity: str, namespace: str | None = None) -> Any:
        """What Sigint can watch about a thing: each reading, its unit and what it is now."""
        return await asked(alarms.readings(c.neighbors.as_person(who.token), entity, namespace))

    @app.get("/api/methods")
    async def calculations(who: Looking, project: Project = None) -> Any:
        """The methods that Seer can run, or those that a project is offered."""
        return await asked(methods.listing(await c.asking(who.token, project)))

    @app.get("/api/methods/{name}")
    async def calculation(who: Looking, name: str) -> Any:
        """One of Seer's methods: the practice it follows, when it holds, its inputs as a JSON Schema, and an example."""
        return await asked(methods.one(c.neighbors.as_person(who.token), name))

    @app.post("/api/methods/{name}")
    async def calculate(who: Looking, name: str, body: MethodIn, project: Project = None) -> Any:
        """Run one of Seer's methods. Each reading that ``inputs`` names as ``{"tag", "since"}`` is read from Sigint as whoever
        asks, and handed to Seer. Nothing is kept or changed, and no model is asked."""
        return await asked(methods.run(await c.asking(who.token, project), name, body.inputs))

    @app.get("/api/trends")
    async def past(who: Looking, tag: list[str] = Query(), since: str = "1D", until: str | None = None) -> Any:  # noqa: B008
        """The past of some tags to chart, each with its last reading and the limits its alarms have, from Sigint. ``until``
        ends it, for a time that is over."""
        n = c.neighbors.as_person(who.token)
        try:
            asked_for = {"tag": tag, "since": since} | ({"until": until} if until else {})
            return await n.call("sigint", "GET", "/ops/history", params=asked_for, timeout=18)  # the console waits 20
        except NeighborError as e:
            if e.status == 404:
                raise HTTPException(502, "this Sigint is too old to show the past of a reading: update it") from e
            raise HTTPException(e.status or 502, str(e) if e.status is None else e.detail) from e

    @app.get("/api/trends/things")
    async def trend_things(who: Looking, entity: list[str] = Query(max_length=24), namespace: str | None = None) -> Any:  # noqa: B008
        """Things in Lattice with the readings of what is in them, how each is watched and which stands out, from Sigint. One that
        is too old to say gives their readings alone, with ``watched`` null. Without a ``namespace`` they are looked for where
        Lattice has the first of them, and the answer says which ``namespace`` that was."""
        n = c.neighbors.as_person(who.token)
        try:
            space = namespace or await views.space_of(n, entity[0])
            return {**await views.trend_things(n, entity, space), "namespace": space}
        except NeighborError as e:
            raise HTTPException(e.status or 502, str(e) if e.status is None else e.detail) from e

    @app.get("/api/story/{alert_id:path}")
    async def story(who: Looking, alert_id: str, add: list[str] | None = Query(None)) -> Any:  # noqa: B008
        """What explains an alert, from Sigint: the readings to draw beside it, when each moved, and what moved first.
        ``alert_id`` is Sigint's, or as the Alerts panel has it, with its site in front. ``add`` are tags to draw too."""
        n, at = c.neighbors.as_person(who.token), quote(alert_id.rpartition("/")[2], safe="")
        try:
            return await n.call("sigint", "GET", f"/ops/events/{at}/story", params={"add": add} if add else None, timeout=18)
        except NeighborError as e:
            if e.status == 404 and e.detail == "Not Found":  # the route, not the alert
                raise HTTPException(502, "this Sigint is too old to explain an alarm: update it") from e
            if e.status == 404:
                raise HTTPException(404, "Sigint here doesn't know this alarm: it is too old, or not this Sigint's") from e
            raise HTTPException(e.status or 502, str(e) if e.status is None else e.detail) from e

    @app.get("/api/pace")
    async def pace(who: Looking) -> Any:
        """How often Sigint looks at its alarms, so a screen can say how late one can be."""
        return await asked(alarms.pace(c.neighbors.as_person(who.token)))

    @app.get("/api/hears")
    async def hears(who: Looking, site: str | None = None) -> Any:
        """Who can be told about an alarm at a site: Dispatch's triggers that hear it, and the roles somebody holds."""
        return await asked(alarms.hears(c.neighbors.as_person(who.token), site or cfg.site))

    @app.get("/api/modes")
    async def site_modes(who: Looking) -> Any:
        """Each site's operating mode, since when, and the names it has, from Sigint: the modes an alarm can apply in."""
        return await asked(alarms.modes(c.neighbors.as_person(who.token)))

    @app.get("/api/modes/things")
    async def thing_modes(who: Looking, entity: str | None = None, namespace: str | None = None) -> Any:
        """The same of each thing with a mode of its own, such as a well in workover, by its Lattice id (``entity``). With
        ``entity``, only of the one whose modes an alarm on that would go by: its own, or the nearest it is part of."""
        return await asked(alarms.thing_modes(c.neighbors.as_person(who.token), entity, namespace))

    @app.get("/api/alarms")
    async def made(who: Looking, project: Project = None) -> Any:
        """The alarms people made one at a time, from Sigint, each with who hears about it, from Dispatch."""
        return await asked(alarms.listing(await c.asking(who.token, project)))

    @app.get("/api/site-alarms")
    async def came_with(who: Looking, project: Project = None) -> Any:
        """What else can reach a person: the alarms a site came with, from Sigint, Dispatch's page rules and triggers, and
        Relay's watches on the pieces."""
        got: dict[str, Any] = await asked(alarms.came_with(await c.asking(who.token, project)))
        return {"viewer": who.name or cfg.viewer} | got

    @app.get("/api/going-off")
    async def going_off(who: Looking) -> Any:
        """Which alarms are going off now, from Sigint's open alerts. It can take a few seconds."""
        return await alarms.going_off(c.neighbors.as_person(who.token))

    @app.post("/api/alarms/try")
    async def attempt(who: Looking, body: TryIn) -> Any:
        """When an alarm that isn't saved would have gone off, from Sigint. Nothing is saved or sent."""
        return await asked(alarms.attempt(c.neighbors.as_person(who.token), body.alarm, body.since))

    @app.post("/api/alarms/save")
    async def save(who: Looking, body: SaveIn) -> dict[str, Any]:
        """One step of saving an alarm that a page is making: ``check`` it with Sigint and Dispatch, then ``send`` it. The page
        keeps the draft. What it is to hold from now on comes back, whatever became of the step."""
        viewer, draft = acting(who), body.draft.model_dump()
        if why := alarm_saving.unreadable(draft):  # said before anything is sent, so a 422 means that nothing was
            raise HTTPException(422, why)
        return await alarm_saving.save(c.neighbors.as_person(who.token), viewer, draft, body.step, body.stage)

    @app.get("/api/alarms/{alarm_id}")
    async def alarm(who: Looking, alarm_id: str) -> Any:
        """One alarm from Sigint, with who hears about it, from Dispatch."""
        return {"viewer": who.name or cfg.viewer} | await asked(alarms.one(c.neighbors.as_person(who.token), alarm_id))

    @app.get("/api/alarms/{alarm_id}/rule")
    async def rule_of(who: Looking, alarm_id: str) -> Any:
        """The recipient rule under an alarm's id, from Dispatch, also when Sigint has no such alarm."""
        return await asked(alarms.rule_of(c.neighbors.as_person(who.token), alarm_id))

    @app.get("/api/processes")
    async def worked(who: Looking, project: Project = None) -> Any:
        """How each kind of case is worked: the processes a person may change, from Dispatch, each with any draft."""
        return await asked(processes.listing(await c.asking(who.token, project)))

    @app.get("/api/processes/{name:path}")
    async def process(who: Looking, name: str) -> Any:
        """One process from Dispatch, with its draft, and every role a step can go to with who holds it now."""
        return await asked(processes.one(c.neighbors.as_person(who.token), name))

    @app.get("/api/retrospective-rule")
    async def retrospective_rule(who: Looking) -> Any:
        """Which cases are big enough to look back on once they are over, and what the config file says, from Dispatch."""
        return await asked(c.neighbors.as_person(who.token).get("dispatch", "/api/retrospective-rule"))

    def practicing(who: Viewer, viewer: str | None) -> str:
        """Who practices: a real person, as themselves. The made-up crew's upsets are the simulator's to choose."""
        if who.made_up:
            raise HTTPException(403, f"{who.name} is made up for an exercise, and practice is for people")
        if who.name is None:
            raise HTTPException(403, "practice rings your own phone, so sign in to say who you are")
        return acting(who, viewer)

    @app.get("/api/practice")
    async def practice(who: Looking, viewer: str | None = None) -> dict[str, Any]:
        """The made-up sites where the viewer can practice, each with its seats and their upsets, the one the viewer is in now,
        and how their last ones went beside the answer key. ``doubt`` is why a page might not reach them."""
        return await c.practice.listing(c.neighbors.as_person(who.token), c.projects, practicing(who, viewer))

    @app.post("/api/practice", status_code=201)
    async def begin_practice(who: Looking, body: PracticeIn, viewer: str | None = None) -> Any:
        """Take a seat at a made-up site: the viewer goes on call there, and something goes wrong a few minutes later."""
        me, n = practicing(who, viewer), c.neighbors.as_person(who.token)
        return await asked(c.practice.start(n, c.projects, me, body.model_dump()))

    @app.post("/api/practice/{site}/hand")
    async def by_hand(who: Looking, site: str, body: HandIn, viewer: str | None = None) -> Any:
        """What the viewer does on site in their practice, such as resetting a pump's overload."""
        return await asked(c.practice.hand(site, practicing(who, viewer), body.what, body.thing))

    @app.post("/api/practice/{site}/leave")
    async def leave_practice(who: Looking, site: str, viewer: str | None = None) -> Any:
        """Give the seat back: the viewer is off call there at once, and the made-up crew goes on with what is open."""
        return await asked(c.practice.leave(c.neighbors.as_person(who.token), site, practicing(who, viewer)))

    @app.post("/api/act")
    async def do(who: Looking, body: ActIn) -> Any:
        """Forward one action to the piece that owns it. Its answer, or its refusal, comes back unchanged.
        Once people sign in, an action needs a signed-in person, and is theirs whatever ``viewer`` says."""
        viewer = acting(who, body.viewer)
        try:
            return await act(c.neighbors.as_person(who.token), body.action, viewer, body.target, body.fields)
        except LookupError as e:
            raise HTTPException(404, str(e)) from e
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        except NeighborError as e:
            raise HTTPException(e.status or 502, str(e) if e.status is None else e.detail) from e

    return app
