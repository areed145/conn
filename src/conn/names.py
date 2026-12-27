"""What things are called: Lattice's name for an id, because a person can't decide about ``lt-be87cf9dc6``."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Iterable
from typing import Any
from urllib.parse import quote

from .neighbors import NeighborError, Neighbors

WAIT = 1.5  # seconds for all of them: whoever wants to stop a command doesn't wait for its name


async def names(n: Neighbors, ids: Iterable[str]) -> dict[str, str]:
    """The name of each id that Lattice has one for. Empty without Lattice, or when it doesn't answer: an id still says
    which thing it is, and nobody should wait for a name to stop a command."""
    want = {i for i in ids if i}
    if not want or not n.has("lattice"):
        return {}
    found: dict[str, tuple[str, Any]] = {}
    with contextlib.suppress(NeighborError, KeyError, TypeError, TimeoutError):
        async with asyncio.timeout(WAIT):
            await _read(n, want, found)
    return {i: str(name) for i, (_, name) in found.items() if name}


async def spaces(n: Neighbors, ids: Iterable[str]) -> dict[str, str]:
    """The namespace in Lattice that each id is in, for a piece that has to be told."""
    found: dict[str, tuple[str, Any]] = {}
    await _read(n, set(ids), found)
    return {i: space for i, (space, _) in found.items()}


async def _read(n: Neighbors, want: set[str], out: dict[str, tuple[str, Any]]) -> None:
    """Fill ``out`` with the namespace and the name of each id Lattice has."""
    names = [x["name"] for x in (await n.get("lattice", "/api"))["namespaces"]]

    async def one(space: str, i: str) -> None:
        with contextlib.suppress(NeighborError, AttributeError):  # not in this namespace
            name = (await n.get("lattice", f"/api/ns/{quote(space, safe='')}/entities/{quote(i, safe='')}")).get("name")
            out[i] = (str(space), name)

    await asyncio.gather(*(one(s, i) for s in names for i in want))
