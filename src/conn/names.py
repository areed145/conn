"""What things are called: Lattice's name for an id, because a person can't decide about ``lt-be87cf9dc6``."""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from typing import Any
from urllib.parse import quote

from .neighbors import NeighborError, Neighbors


async def names(n: Neighbors, ids: Iterable[str]) -> dict[str, str]:
    """The name of each id that Lattice has one for. Empty without Lattice, or when it doesn't answer: an id still says
    which thing it is, and nobody should wait for a name to stop a command."""
    want = {i for i in ids if i}
    if not want or not n.has("lattice"):
        return {}
    try:
        spaces = [x["name"] for x in (await n.get("lattice", "/api"))["namespaces"]]
    except (NeighborError, KeyError, TypeError):
        return {}

    async def one(space: str, i: str) -> tuple[str, Any]:
        try:
            return i, (await n.get("lattice", f"/api/ns/{quote(space, safe='')}/entities/{quote(i, safe='')}")).get("name")
        except (NeighborError, AttributeError):  # not in this namespace
            return i, None

    return {i: str(name) for i, name in await asyncio.gather(*(one(s, i) for s in spaces for i in want)) if name}
