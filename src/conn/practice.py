"""Practice (areed145/relay#745): a person asks for an upset at a made-up site, takes a seat in its crew, and sees how it went.

The site's simulator makes the upset, keeps it and scores it, and Dispatch keeps who is on call. Conn keeps nothing of it and
decides one thing only: that the seat is at an exercise, so that nothing of a practice can reach a real site or its people.

1. The simulator holds the upset. Nothing goes wrong yet.
2. The person goes on call for the role in Dispatch, with their own sign-in, which is what makes their phone ring for it.
3. The simulator is told, and only then does it go on. When a step fails, the ones before it are undone.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any
from urllib.parse import quote

import httpx

from .by_project import Projects
from .neighbors import REFUSALS, NeighborError, Neighbors
from .reach import doubts
from .settings import Config, PracticeSite

log = logging.getLogger("conn.practice")
Row = dict[str, Any]


def _refused(status: int, why: str) -> NeighborError:
    return NeighborError(why, status, why)


class Practice:
    """The simulators that this Conn may ask, by the site each plays."""

    def __init__(self, cfg: Config, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.sites: dict[str, PracticeSite] = {}
        for name, site in cfg.practice.items():
            if site.ready:
                self.sites[name] = site
            else:
                log.warning("nobody can practice at %s: %s isn't set where Conn runs", name, site.unset)
        self._http = {
            name: httpx.AsyncClient(
                base_url=site.url, timeout=site.timeout, transport=transport, headers={"Authorization": f"Bearer {site.token}"}
            )
            for name, site in self.sites.items()
        }

    async def close(self) -> None:
        await asyncio.gather(*(h.aclose() for h in self._http.values()))

    async def _ask(self, site: str, method: str, path: str, **kw: Any) -> Row:
        if site not in self._http:
            raise _refused(404, f"Nobody can practice at {site}")
        try:
            r = await self._http[site].request(method, path, **kw)
        except httpx.HTTPError as e:
            raise NeighborError(f"The simulator of {site} doesn't answer: {type(e).__name__}") from e
        if r.is_success:
            got: Row = r.json()
            return got
        try:
            detail = r.json()["detail"]
        except (ValueError, KeyError, TypeError):
            detail = r.text[:200]
        if r.status_code == 404 and detail == "Not Found":
            raise NeighborError(f"The simulator of {site} is too old to practice with, or has no token for it")
        raise NeighborError(f"The simulator of {site}: {detail}", r.status_code if r.status_code in REFUSALS else None, detail)

    async def _exercises(self, n: Neighbors, projects: Projects) -> dict[str, Row]:
        """The sites here that the pieces say are of an exercise, each with its project. No other is ever asked for an upset."""
        return {s: p for p in await projects.listed(n) if p["exercise"] and not p["own"] for s in p["sites"] if s in self.sites}

    async def listing(self, n: Neighbors, projects: Projects, person: str) -> Row:
        """What can be practiced at each site, what the person is in now and how their last ones went, and why a page might not
        reach them."""

        async def one(site: str, project: Row) -> Row:
            name = {"site": site, "label": project["label"]}
            try:
                return name | await self._ask(site, "GET", "/practice", params={"person": person}) | name
            except NeighborError as e:
                return name | {"error": str(e)}

        found, (why, _) = await asyncio.gather(self._exercises(n, projects), doubts(n, {person}))
        sites = await asyncio.gather(*(one(s, p) for s, p in sorted(found.items())))
        return {"viewer": person, "doubt": why.get(person), "sites": sites}

    async def start(self, n: Neighbors, projects: Projects, person: str, asked: Row) -> Row:
        site, role = asked["site"], asked["role"]
        project = (await self._exercises(n, projects)).get(site)
        if project is None:
            raise _refused(403, f"{site} isn't an exercise's site, so nobody can practice there")
        await self._made_up(n, projects, project["name"], role)
        await self._seated_once(n, projects, person)
        wants = {k: asked[k] for k in ("role", "upset", "seed") if asked.get(k)}
        held = await self._ask(site, "POST", "/practice", json={"person": person} | wants)
        seat = held["now"]
        override: str | None = None
        going: Row = {}
        try:
            if seat["role"] != role:
                raise NeighborError(f"The simulator of {site} gave another seat than {role}")
            going = {"role": role, "person": person, "by": person, "ends": seat["until"]}
            override = (await n.post("dispatch", "/api/on-call/overrides", going))["id"]
            return await self._ask(site, "POST", "/practice/begin", json={"person": person, "override": override})
        except BaseException:
            await asyncio.shield(self._undo(n, site, person, override, going))
            raise

    async def _made_up(self, n: Neighbors, projects: Projects, project: str, role: str) -> None:
        """Whoever takes a seat is on call for its role, so it has to be one that only the exercise has."""
        real = [p["name"] for p in await projects.listed(n) if not p["exercise"]]
        roles = await asyncio.gather(*(n.get("dispatch", "/api/on-call", project=p) for p in (project, *real)))
        theirs, *others = [{r["role"] for r in rows} for rows in roles]
        if role not in theirs or any(role in x for x in others):
            raise _refused(403, f"{role} isn't a role of {project} alone, so nobody can take it to practice")

    async def _seated_once(self, n: Neighbors, projects: Projects, person: str) -> None:
        """One seat at a time: nobody can answer two."""
        sites = await self._exercises(n, projects)
        asks = (self._ask(s, "GET", "/practice", params={"person": person}) for s in sites)
        for project, got in zip(sites.values(), await asyncio.gather(*asks, return_exceptions=True), strict=True):
            if isinstance(got, dict) and got.get("now"):  # one that doesn't answer can't be told from one that is off
                raise _refused(409, f"You have a seat at {project['label']} already. Leave it first, or see it to its end")

    async def _unheard(self, n: Neighbors, going: Row) -> str | None:
        """The override that Dispatch made although its answer never came."""
        for o in await n.get("dispatch", "/api/on-call/overrides"):
            same = (o["role"], o["person"], o["by"]) == (going["role"], going["person"], going["by"])
            if same and datetime.fromisoformat(o["ends"]) == datetime.fromisoformat(going["ends"]):
                return str(o["id"])
        return None

    async def _undo(self, n: Neighbors, site: str, person: str, override: str | None, going: Row) -> None:
        if going and not override:
            try:
                override = await self._unheard(n, going)
            except NeighborError as e:
                log.warning("couldn't see whether %s is on call at %s: %s", person, site, e)
        for undo in (self._off_call(n, override, person), self._ask(site, "POST", "/practice/leave", json={"person": person})):
            try:
                await undo
            except NeighborError as e:  # the simulator drops what nobody begins, and a seat ends at the time that was said
                log.warning("couldn't undo a practice at %s: %s", site, e)

    async def _off_call(self, n: Neighbors, override: str | None, person: str) -> None:
        if not override:
            return
        try:
            await n.call("dispatch", "DELETE", f"/api/on-call/overrides/{quote(override, safe='')}", params={"by": person})
        except NeighborError as e:
            if e.status != 404:  # it is over already
                raise

    async def hand(self, site: str, person: str, what: str, thing: str) -> Row:
        return await self._ask(site, "POST", "/practice/hand", json={"person": person, "what": what, "thing": thing})

    async def leave(self, n: Neighbors, site: str, person: str) -> Row:
        """Off call first, so that nothing rings them any more, whatever becomes of the rest."""
        now = (await self._ask(site, "GET", "/practice", params={"person": person}))["now"]
        if now:
            await self._off_call(n, now["override"], person)
        return await self._ask(site, "POST", "/practice/leave", json={"person": person})
