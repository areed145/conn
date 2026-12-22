"""How people are reached (areed145/relay#223): Relay keeps each person's ways, Dispatch knows who is on call, and this puts the
two together. Conn keeps neither.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from .neighbors import NeighborError, Neighbors

PATIENCE = 30.0  # seconds: Relay waits up to 20 for a channel to take a test page


async def mine(n: Neighbors, viewer: str) -> dict[str, Any]:
    """The viewer's own ways to be reached, how each is doing, and the channels to choose from, from Relay."""
    got: dict[str, Any] = await n.call("relay", "GET", f"/api/reach/{quote(viewer, safe='')}", timeout=PATIENCE)
    return got


async def unreachable(n: Neighbors, roles: list[dict[str, Any]]) -> dict[str, str]:
    """Why a page wouldn't reach each person on call now, for those it wouldn't. Empty when Relay can't say: a Relay that is down
    shows in the ``health`` panel, and one that delivers no pages isn't asked to reach anyone."""
    people = sorted({p for r in roles for p in r.get("people") or []})
    if not people or not n.has("relay"):
        return {}
    try:
        got = await n.get("relay", "/api/reach", person=people)
    except NeighborError:
        return {}
    return {r["person"]: r["problem"] for r in got if r.get("problem")}


async def on_call(n: Neighbors) -> list[dict[str, Any]]:
    """Who holds each role now, from Dispatch, with a ``warning`` when a page to them wouldn't arrive."""
    roles = list(await n.get("dispatch", "/api/on-call"))
    why = await unreachable(n, roles)
    return [r | {"warning": "; ".join(f"{p}: {why[p]}" for p in r.get("people") or [] if p in why) or None} for r in roles]
