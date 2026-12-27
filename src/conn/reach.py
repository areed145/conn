"""How people are reached (areed145/relay#223): Relay keeps each person's ways, Dispatch knows who is on call, and this puts the
two together. Conn keeps neither.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from .neighbors import NeighborError, Neighbors

PATIENCE = 30.0  # seconds: Relay waits up to 20 for a channel to take a test page

ASIDE = 2.0  # seconds: who is on call shows without waiting longer than this for whether they can be reached


async def mine(n: Neighbors, viewer: str) -> dict[str, Any]:
    """The viewer's own ways to be reached, how each is doing, and the channels to choose from, from Relay."""
    got: dict[str, Any] = await n.call("relay", "GET", f"/api/reach/{quote(viewer, safe='')}", timeout=PATIENCE)
    return got


async def doubts(n: Neighbors, people: set[str]) -> tuple[dict[str, str], dict[str, str]]:
    """Why a page might not reach each of these people, for those nobody knows it would, and of those, the ones it is known not
    to reach. A Relay that delivers no pages isn't asked to reach anyone, so it leaves no doubt; one that doesn't answer leaves
    it about everyone."""
    if not people or not n.has("relay"):
        return {}, {}
    try:
        got = await n.call("relay", "GET", "/api/reach", params={"person": sorted(people)}, timeout=ASIDE)
    except NeighborError as e:
        return {} if e.status == 404 else dict.fromkeys(people, "Relay can't say if pages arrive"), {}
    why = {r["person"]: r.get("problem") or "no test page has arrived yet" for r in got if r.get("reached") != "confirmed"}
    return why, {r["person"]: why[r["person"]] for r in got if r.get("reached") in ("failing", "none")}


async def on_call(n: Neighbors) -> list[dict[str, Any]]:
    """Who holds each role now, from Dispatch, with a ``warning`` when a page to them might not arrive, in
    ``doubts`` why, by person, and in ``unreached`` the same for those it is known not to reach."""
    roles = list(await n.get("dispatch", "/api/on-call"))
    why, lost = await doubts(n, {p for r in roles for p in r.get("people") or []})
    return [
        r
        | {
            "warning": "; ".join(f"{p}: {why[p]}" for p in r.get("people") or [] if p in why) or None,
            "doubts": {p: why[p] for p in r.get("people") or [] if p in why},
            "unreached": {p: lost[p] for p in r.get("people") or [] if p in lost},
        }
        for r in roles
    ]
