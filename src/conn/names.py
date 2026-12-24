"""What things are called: Lattice's name for an id, because a person can't decide about ``lt-be87cf9dc6``."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Iterable
from urllib.parse import quote

from .neighbors import NeighborError, Neighbors

WAIT = 1.5  # seconds for all of them: whoever wants to stop a command doesn't wait for its name


async def names(n: Neighbors, ids: Iterable[str]) -> dict[str, str]:
    """The name of each id that Lattice has one for. Empty without Lattice, or when it doesn't answer: an id still says
    which thing it is, and nobody should wait for a name to stop a command."""
    want = {i for i in ids if i}
    if not want or not n.has("lattice"):
        return {}
    out: dict[str, str] = {}
    with contextlib.suppress(NeighborError, KeyError, TypeError, TimeoutError):
        async with asyncio.timeout(WAIT):
            await _read(n, want, out)
    return out


async def _read(n: Neighbors, want: set[str], out: dict[str, str]) -> None:
    spaces = [x["name"] for x in (await n.get("lattice", "/api"))["namespaces"]]

    async def one(space: str, i: str) -> None:
        with contextlib.suppress(NeighborError, AttributeError):  # not in this namespace
            if name := (await n.get("lattice", f"/api/ns/{quote(space, safe='')}/entities/{quote(i, safe='')}")).get("name"):
                out[i] = str(name)

    await asyncio.gather(*(one(s, i) for s in spaces for i in want))
