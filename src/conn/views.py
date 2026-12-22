"""One thing on one screen: a case or a command, as the phone shows it from a page's link.

Each view asks the owner first (Dispatch for a case, Helm for a command) and then adds what the other owners know
about it: the chain of messages on Relay that share its correlation, and Relay's last values for its entities. A
neighbor that is missing or down empties only its part, named in ``errors``. Conn adds no data of its own.
"""

from __future__ import annotations

import asyncio
from typing import Any

from .neighbors import NeighborError, Neighbors
from .panels import case_site, components, quiet_sites


def _line(m: dict[str, Any]) -> dict[str, Any]:
    raw = m.get("data")
    data: dict[str, Any] = raw if isinstance(raw, dict) else {}
    src = m.get("source") or {}
    what = (
        data.get("summary")
        or data.get("title")
        or data.get("decision")
        or data.get("message")
        or data.get("state")
        or data.get("reason")
        or ""
    )
    by = data.get("by") or data.get("person") or data.get("actor") or src.get("service")
    return {
        "time": m.get("time"),
        "kind": m.get("kind"),
        "site": src.get("site"),
        "service": src.get("service"),
        "what": what,
        "by": by,
        "id": m.get("id"),
    }


async def chain(n: Neighbors, correlation: str | None, errors: dict[str, str]) -> list[dict[str, Any]]:
    """Every message on Relay in this chain (an alert, its case, its page, its triage, its commands), oldest first."""
    if not correlation or not n.has("relay"):
        return []
    try:
        msgs = await n.get("relay", "/api/messages", subject=">", correlation=correlation, limit=200)
    except NeighborError as e:
        errors["relay"] = str(e)
        return []
    return [_line(m) for m in msgs]


async def live(n: Neighbors, entities: list[str], errors: dict[str, str]) -> list[dict[str, Any]]:
    """Relay's last values for the entities, as Relay judged them."""
    if not entities or not n.has("relay"):
        return []

    async def one(e: str) -> list[dict[str, Any]]:
        try:
            return list(await n.get("relay", f"/api/state/{e}"))
        except NeighborError as err:
            if " 404" not in str(err):
                errors["relay"] = str(err)
            return []

    found = await asyncio.gather(*(one(e) for e in entities))
    return components([x for rows in found for x in rows])


async def case(n: Neighbors, case_id: str) -> dict[str, Any]:
    """A case from Dispatch, with its chain, the live values of what it is about, and, while its site is quiet, which
    site that is and when it was last heard (``no_news``)."""
    c = await n.get("dispatch", f"/cases/{case_id}")
    errors: dict[str, str] = {}
    timeline, state, quiet = await asyncio.gather(
        chain(n, c.get("correlation"), errors), live(n, c.get("entities") or [], errors), quiet_sites(n)
    )
    site = case_site(c)
    no_news = {"site": site, "since": quiet[site]} if site in quiet and c.get("state") == "open" else None
    return {"case": c, "timeline": timeline, "state": state, "no_news": no_news, "errors": errors}


async def command(n: Neighbors, command_id: str) -> dict[str, Any]:
    """A command from Helm, with its chain and the live values of its target."""
    c = await n.get("helm", f"/commands/{command_id}")
    errors: dict[str, str] = {}
    target = [c["target"]] if c.get("target") else []
    timeline, state = await asyncio.gather(chain(n, c.get("correlation"), errors), live(n, target, errors))
    return {"command": c, "timeline": timeline, "state": state, "errors": errors}
