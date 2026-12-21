"""Panels: one part of the screen each, drawn from one neighbor's API. A panel type is a plug-in in the
``conn.panels`` entry-point group; a deployment picks which ones show in ``panels:``.

A panel returns rows and the columns to show. Conn adds nothing to the data: every row is the owner's own.
"""

from __future__ import annotations

import asyncio
from typing import Any, Protocol

from .neighbors import NeighborError, Neighbors
from .plugins import available


class Panel(Protocol):
    name: str
    title: str
    needs: str | None
    columns: list[str]
    # Optional: Relay subject patterns whose messages change this panel's rows. A panel without it is redrawn on the
    # console's timer only.
    # watches: list[str]

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]: ...


class Health:
    name, title, needs = "health", "Pieces", None
    columns = ["piece", "ok", "site", "detail"]

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        async def one(name: str) -> dict[str, Any]:
            try:
                h = await n.get(name, "/healthz")
                return {"piece": name, "ok": bool(h.get("ok", True)), "site": h.get("site"), "detail": ""}
            except NeighborError as e:
                return {"piece": name, "ok": False, "site": None, "detail": str(e)}
        return list(await asyncio.gather(*(one(x) for x in n.names())))


class Alerts:
    name, title, needs = "alerts", "Alerts", "relay"
    columns = ["time", "site", "kind", "summary", "entities"]
    watches = ["sigint.*.alert.>"]

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        msgs = await n.get("relay", "/api/messages", subject="sigint.*.alert.>", limit=50)
        return [{"time": m.get("time"), "site": (m.get("source") or {}).get("site"), "kind": m.get("kind"),
                 "summary": (m.get("data") or {}).get("summary") or (m.get("data") or {}).get("monitor"),
                 "entities": m.get("entities", []), "id": m.get("id")} for m in reversed(msgs)]


class Work:
    name, title, needs = "work", "My work", "dispatch"
    columns = ["title", "queue", "priority", "due", "state"]
    watches = ["work.*.task.>"]

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        return list(await n.get("dispatch", "/work", **{"for": viewer}))


class Cases:
    name, title, needs = "cases", "Open cases", "dispatch"
    columns = ["title", "process", "priority", "due", "occurrences"]
    watches = ["work.*.case.>"]

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        return list(await n.get("dispatch", "/cases", state="open", limit=50))


class Triage:
    name, title, needs = "triage", "To triage", "dispatch"
    columns = ["title", "priority", "site", "opened", "due"]
    watches = ["work.*.case.>"]

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        return list(await n.get("dispatch", "/cases", state="open", triage="pending", limit=50))


class State:
    name, title, needs = "state", "Last values", "relay"
    columns = ["site", "name", "component", "value", "quality", "age_s"]
    watches = ["relay.*.source.>"]

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        return components(await n.get("relay", "/api/state"))


class Sources:
    name, title, needs = "sources", "Sources", "relay"
    columns = ["site", "source", "status", "since", "reason"]
    watches = ["relay.*.source.>"]

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        return list(await n.get("relay", "/api/sources"))


def components(entities: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Relay's last values, one row per component, as Relay judged them (quality, why, age)."""
    out = []
    for e in entities:
        for comp, v in (e.get("components") or {}).items():
            unit = ((v.get("attributes") or {}).get("unit_of_measurement")) or ""
            out.append({"site": e.get("site"), "entity": e.get("entity"), "name": (e.get("refs") or [e.get("entity")])[0],
                        "component": comp, "value": f"{v.get('value')} {unit}".strip(), "quality": v.get("quality"),
                        "why": v.get("why"), "age_s": v.get("age_s")})
    return out


class Commands:
    name, title, needs = "commands", "Waiting for approval", "helm"
    columns = ["action", "target", "requested_by", "reason", "approvals_needed"]
    watches = ["control.*.command.>"]

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        return list(await n.get("helm", "/commands", state="pending"))


class Answers:
    name, title, needs = "answers", "Seer's latest answers", "seer"
    columns = ["question", "model", "lessons", "at"]
    watches = ["agents.*.answer.>"]

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        return list(await n.get("seer", "/answers", limit=10))


BUILTIN: dict[str, type[Any]] = {
    p.name: p for p in (Health, Alerts, Triage, Work, Cases, Commands, Answers, State, Sources)}


def build_panels(names: list[str]) -> list[Panel]:
    found = BUILTIN | available("conn.panels")
    missing = [x for x in names if x not in found]
    if missing:
        raise LookupError(f"unknown panels {missing} (have: {', '.join(sorted(found))})")
    return [found[x]() for x in names]


def watches(panel: Panel, override: dict[str, list[str]]) -> list[str]:
    """The subject patterns that redraw ``panel``: the config's, else the panel's own."""
    if panel.name in override:
        return list(override[panel.name])
    return list(getattr(panel, "watches", []))


async def render(panel: Panel, n: Neighbors, viewer: str) -> dict[str, Any]:
    """One panel's rows, or why it is empty: its neighbor isn't configured, or didn't answer."""
    out: dict[str, Any] = {"name": panel.name, "title": panel.title, "columns": panel.columns, "rows": [], "error": None}
    if panel.needs and not n.has(panel.needs):
        out["error"] = f"add {panel.needs} under neighbors to see this"
        return out
    try:
        out["rows"] = await panel.rows(n, viewer)
    except NeighborError as e:
        out["error"] = str(e)
    return out
