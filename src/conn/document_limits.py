"""The limits that documents give, such as a trip setting on a drawing, beside Sigint's own (#272).

Dossier reads them, Sigint compares them and keeps what a person says, and Conn shows the list and forwards the answer. A
document never sets an alarm by itself.
"""

from __future__ import annotations

from typing import Any

from .neighbors import NeighborError, Neighbors


async def listing(n: Neighbors) -> dict[str, Any]:
    """Each limit in ``items`` with its ``state``. Null from a Sigint that is too old to have them, or that doesn't know where
    Dossier is: neither is wrong, and there is nothing to answer."""
    try:
        got: dict[str, Any] = await n.get("sigint", "/ops/document-limits")
        return got
    except NeighborError as e:
        if e.status in (404, 409):
            return {"items": None, "total": 0, "states": {}}
        raise
