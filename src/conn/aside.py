"""What people have set aside (areed145/relay#54, areed145/relay#68): the shelved alarms and the repairs put off.

Dispatch keeps both and brings each back by itself. Conn lists what it answers and forwards a person's change.
"""

from __future__ import annotations

import asyncio
from typing import Any

from .neighbors import NeighborError, Neighbors


async def listing(n: Neighbors) -> dict[str, Any]:
    """Both lists. Null from a Dispatch that is too old to have them."""

    async def ask(path: str) -> list[dict[str, Any]] | None:
        try:
            return list(await n.get("dispatch", path))
        except NeighborError as e:
            if e.status == 404:
                return None
            raise

    shelved, deferrals = await asyncio.gather(ask("/shelved"), ask("/deferrals"))
    return {"shelved": shelved, "deferrals": deferrals}


class SetAside:
    """What is shelved or put off now, the first to come back first."""

    name, title, needs = "aside", "Shelved and put off", "dispatch"
    columns = ["title", "what", "until", "by", "reason", "limits"]
    watches = ["work.*.alarm.>", "work.*.case.>"]

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        got = await listing(n)
        put_off = [d | {"what": "repair put off", "until": d["due"]} for d in got["deferrals"] or []]
        shelved = [s | {"what": "shelved"} for s in got["shelved"] or [] if not s.get("deferral_id")]
        return sorted([*put_off, *shelved], key=lambda r: str(r["until"]))
