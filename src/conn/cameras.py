"""A still from the camera nearest to what a case is about (areed145/relay#746).

The config lists the cameras that may be shown, and there are none until it does. Lattice says what each one sees, or where it
is, and where the thing is. Whoever has the camera, such as Home Assistant or a recorder, gives the picture. Conn passes it on
to the person who asked and keeps none, and no agent or model gets one from here.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any, Literal
from urllib.parse import quote

import httpx

from .names import spaces
from .neighbors import NeighborError, Neighbors
from .settings import IMAGE, Camera

log = logging.getLogger("conn.cameras")

Moment = Literal["then", "now"]
Spots = dict[str, int]  # the places a thing is in by Lattice id, each with how many steps up it is

WAIT = 5.0  # seconds to find the nearest: the page is there already, and only its picture waits
PATIENCE = 10.0  # seconds for a picture: a camera on batteries has to wake up first
BIGGEST = 10_000_000  # bytes
MOST = 3  # cameras on a case, when several are as near
THINGS = 3  # of those a case is about: a flood has dozens


class NoPicture(Exception):
    """Why there is none, for the person who asked. It never has the camera's address."""

    def __init__(self, why: str, status: int = 502) -> None:
        super().__init__(why)
        self.status = status


async def _up(n: Neighbors, space: str, i: str) -> tuple[Spots, set[str]]:
    """What a thing is in, itself first, and which of those are the top: a whole house or field says nothing of what is near."""
    at = f"/api/ns/{quote(space, safe='')}"
    there = (await n.get("lattice", f"{at}/hierarchies"))["hierarchies"]
    named = {h["name"] for h in there}
    names = [x for x in n.cfg.hierarchies if x in named] or [h["name"] for h in there if h.get("contains") is not False]
    spots, tops = {i: 0}, set()
    for got in await asyncio.gather(*(n.get("lattice", f"{at}/entities/{quote(i, safe='')}/path", hierarchy=x) for x in names)):
        for path in got["paths"]:
            if len(path) > 1:
                tops.add(path[0]["id"])
            for steps, x in enumerate(reversed(path)):
                spots[x["id"]] = min(steps, spots.get(x["id"], steps))
    return spots, tops


async def _entity(n: Neighbors, camera: Camera) -> str | None:
    """The camera's Lattice id, when it has one thing by that reference."""
    found = (await n.get("lattice", f"/api/ns/{quote(camera.namespace, safe='')}/lookup", ref=camera.entity))["entities"]
    if len(found) != 1:
        log.warning("the camera %s can't be placed: Lattice has %d things called %s", camera.name, len(found), camera.entity)
        return None
    return str(found[0])


async def _shows(n: Neighbors, camera: Camera) -> Spots:
    """What a camera shows: what Lattice says that it sees, or else whatever is where it is."""
    at = f"/api/ns/{quote(camera.namespace, safe='')}"
    if (i := await _entity(n, camera)) is None:
        return {}
    near = await n.get("lattice", f"{at}/entities/{quote(i, safe='')}/neighbors", type=camera.sees, direction="out")
    if seen := {r["to_entity"]: 0 for r in near["relations"] if r["from_entity"] == i and r["type"] == camera.sees}:
        return seen
    spots, tops = await _up(n, camera.namespace, i)
    return {x: steps for x, steps in spots.items() if x not in tops}


async def nearest(n: Neighbors, things: list[str]) -> list[Camera]:
    """The listed cameras that are nearest to any of the things: the first place up from the thing that one shows. None when
    only the whole site holds both. One that Lattice doesn't know is left out."""
    cameras = n.cfg.cameras
    if not cameras or not things or not n.has("lattice"):
        return []
    async with asyncio.timeout(WAIT):
        where = await spaces(n, things[:THINGS])
        listed = [c for c in cameras if c.namespace in where.values()]
        if not listed:
            return []

        async def shown(c: Camera) -> Spots:
            try:
                return await _shows(n, c)
            except NeighborError as e:  # one that can't be placed hides no other
                log.warning("the camera %s can't be placed: %s", c.name, e)
                return {}

        ups, shows = await asyncio.gather(
            asyncio.gather(*(_up(n, space, i) for i, space in where.items())), asyncio.gather(*(shown(c) for c in listed))
        )
    far: list[tuple[int, Camera]] = []
    for c, sees in zip(listed, shows, strict=True):
        if steps := [up[x] + sees[x] for up, _ in ups for x in up.keys() & sees.keys()]:
            far.append((min(steps), c))
    least = min((d for d, _ in far), default=0)
    return [c for d, c in far if d == least][:MOST]


async def at_case(n: Neighbors, case_id: str) -> tuple[dict[str, Any], list[Camera]]:
    """The case, as Dispatch has it for whoever asks, and the cameras nearest to what it is about."""
    if not n.cfg.cameras:
        return {}, []
    c = await n.get("dispatch", f"/cases/{quote(case_id, safe='')}")
    try:
        return c, await nearest(n, list(c.get("entities") or []))
    except TimeoutError as e:
        raise NeighborError("lattice didn't say in time which camera is nearest") from e


async def listing(n: Neighbors, case_id: str) -> dict[str, Any]:
    """The cameras to show on a case: each one's ``name``, whether it has a picture from ``then``, and where it is ``live``.
    ``at`` is when the alarm went off, and ``now`` whether a picture from now can be asked for: only while the case is open."""
    c, found = await at_case(n, case_id)
    cameras = [{"name": x.name, "then": bool(x.then and c.get("opened")), "live": x.live} for x in found]
    return {"cameras": cameras, "at": c.get("opened"), "now": c.get("state") == "open"}


async def still(
    n: Neighbors, case_id: str, name: str, moment: Moment, transport: httpx.AsyncBaseTransport | None = None
) -> tuple[bytes, str]:
    """One picture and its type. Only from a camera that the case shows, so this is no way to look around a site."""
    c, found = await at_case(n, case_id)
    camera = next((x for x in found if x.name == name), None)
    if camera is None:
        raise NoPicture("This case shows no such camera", 404)
    if moment == "now" and c.get("state") != "open":
        raise NoPicture("This case is closed, so it shows no picture from now", 409)
    url = camera.still
    if moment == "then":
        if not camera.then or not c.get("opened"):
            raise NoPicture(f"{name} keeps no pictures from before", 404)
        url = camera.then.replace("{time}", str(int(datetime.fromisoformat(c["opened"]).timestamp())))
    return await _fetch(camera, url, moment, transport)


async def _at_thing(n: Neighbors, thing: str) -> list[Camera]:
    """The listed cameras that are this thing, of those that say their own page may show them."""
    if not (cameras := [c for c in n.cfg.cameras if c.page]) or not n.has("lattice"):
        return []
    try:
        async with asyncio.timeout(WAIT):
            where = await spaces(n, [thing])
            listed = [c for c in cameras if c.namespace == where.get(thing)]
            ids = await asyncio.gather(*(_entity(n, c) for c in listed))
    except TimeoutError as e:
        raise NeighborError("lattice didn't say in time which camera this is") from e
    return [c for c, i in zip(listed, ids, strict=True) if i == thing]


async def of_thing(n: Neighbors, thing: str) -> dict[str, Any]:
    """As :func:`listing`, for a camera's own page: no alarm went off, so there is only a picture from now."""
    found = await _at_thing(n, thing)
    return {"cameras": [{"name": x.name, "then": False, "live": x.live} for x in found], "at": None, "now": bool(found)}


async def still_of_thing(
    n: Neighbors, thing: str, name: str, transport: httpx.AsyncBaseTransport | None = None
) -> tuple[bytes, str]:
    """A camera's picture from now, for its own page."""
    camera = next((x for x in await _at_thing(n, thing) if x.name == name), None)
    if camera is None:
        raise NoPicture("This page shows no such camera", 404)
    return await _fetch(camera, camera.still, "now", transport)


async def _fetch(camera: Camera, url: str, moment: Moment, transport: httpx.AsyncBaseTransport | None) -> tuple[bytes, str]:
    headers = {"Authorization": f"Bearer {camera.token}"} if camera.token else {}
    try:
        async with (
            asyncio.timeout(PATIENCE),
            httpx.AsyncClient(timeout=PATIENCE, transport=transport) as client,
            client.stream("GET", url, headers=headers) as r,
        ):
            if r.status_code == 404 and moment == "then":
                raise NoPicture(f"{camera.name} has no picture from then", 404)
            if r.status_code != 200:
                raise NoPicture(f"{camera.name} gave no picture: it answered {r.status_code}")
            kind = r.headers.get("content-type", "").partition(";")[0].strip().lower()
            if kind not in IMAGE:
                raise NoPicture(f"{camera.name} answered with something that isn't a picture")
            picture = b""
            async for part in r.aiter_bytes():
                picture += part
                if len(picture) > BIGGEST:
                    raise NoPicture(f"{camera.name}'s picture is too big to show")
            return picture, kind
    except (httpx.HTTPError, httpx.InvalidURL, TimeoutError) as e:
        raise NoPicture(f"{camera.name} didn't answer") from e
