"""How cases are worked, drawn on a screen (areed145/relay#224): the processes a person may change, and who can be given a step.

Dispatch keeps each process, its drafts and its rules. Conn draws what it answers and forwards a change to it whole.
"""

from __future__ import annotations

import asyncio
from typing import Any
from urllib.parse import quote

from .neighbors import NeighborError, Neighbors


async def listing(n: Neighbors) -> list[dict[str, Any]]:
    """The processes a site was set up with. The built-in ones can't be changed, so they aren't listed."""
    return [p for p in await n.get("dispatch", "/api/processes") if p.get("can_change")]


async def one(n: Neighbors, name: str) -> dict[str, Any]:
    """One process, with every role a step can go to and who holds it now."""
    errors: dict[str, str] = {}

    async def roles() -> Any:
        try:
            return await n.get("dispatch", "/api/on-call")
        except NeighborError as e:
            errors["dispatch"] = str(e)
            return []

    process, held = await asyncio.gather(n.get("dispatch", f"/api/processes/{quote(name, safe='')}"), roles())
    return {"process": process, "roles": held, "errors": errors}
