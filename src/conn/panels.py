"""Panels: one part of the screen each, drawn from one neighbor's API. A panel type is a plug-in in the
``conn.panels`` entry-point group; a deployment picks which ones show in ``panels:``.

A panel returns rows and the columns to show. Conn adds nothing to the data: every row is the owner's own.
"""

from __future__ import annotations

import asyncio
import json
from collections import Counter
from datetime import UTC, datetime
from typing import Any, Protocol

from .aside import SetAside
from .links import links
from .names import names
from .neighbors import NeighborError, Neighbors, Partly
from .plugins import available
from .reach import on_call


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
    """Every piece Conn reads or has a link to: how it is, and where a person opens it (``url``, as ``OPS_OS_LINKS`` has
    it). ``ok`` is null for one that Conn has a link to and doesn't read."""

    name, title, needs = "health", "Pieces", None
    columns = ["piece", "ok", "site", "detail"]

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        at = links()

        async def one(name: str) -> dict[str, Any]:
            row = {"piece": name, "ok": None, "site": None, "detail": "", "url": at.get(name)}
            if name == "conn":
                return row | {"ok": True, "site": n.cfg.site}
            if not n.has(name):
                return row | {"detail": "Conn doesn't read it: add it under neighbors"}
            try:
                h = await n.health(name)
                return row | {"ok": bool(h.get("ok", True)), "site": h.get("site"), "detail": h.get("detail") or ""}
            except NeighborError as e:
                return row | {"ok": False, "detail": str(e)}

        return list(await asyncio.gather(*(one(x) for x in [*at, *(x for x in n.names() if x not in at)])))


class Alerts:
    """What is in alarm now, then what cleared lately: one row an alert, however many messages Sigint sent about it."""

    name, title, needs = "alerts", "Alerts", "relay"
    columns = ["summary", "state", "time", "ended", "site", "entities"]
    watches = ["sigint.*.alert.>"]

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        rows = alerts(await n.get("relay", "/api/messages", subject="sigint.*.alert.>", limit=500))
        cleared = sorted((r for r in rows if r["state"] == "closed"), key=lambda r: when(r["ended"]), reverse=True)
        return [r for r in rows if r["state"] == "open"] + cleared[:20]


def alerts(msgs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Sigint's alerts from its messages: the latest to open comes first. They are read by when each was sent, because a site
    that was cut off is heard late. Only an opening has the alert's own title, so an alert whose opening isn't among the
    messages goes by its monitor. A test of Sigint's sinks opens an alert that nothing closes, and isn't one."""
    got: dict[str, dict[str, Any]] = {}
    for m in sorted(msgs, key=lambda m: when(m.get("time"))):
        d = m.get("data") or {}
        if d.get("monitor") == "test" and str(d.get("alert_id")).startswith("test-"):
            continue
        site = (m.get("source") or {}).get("site")
        key = f"{site}/{d.get('alert_id') or m.get('id')}"  # each site has a Sigint of its own
        was = got.pop(key, {})
        kind = str(m.get("kind"))
        ends = kind.endswith(".closed")
        closed = ends or (was.get("state") == "closed" and not kind.endswith(".opened"))  # news of a cleared one is just news
        began = d.get("started") or (None if ends else m.get("time"))
        opened = began if kind.endswith(".opened") else was.get("time") or began
        got[key] = {
            "id": key,
            "summary": d.get("summary") or was.get("summary") or d.get("monitor"),
            "state": "closed" if closed else "open",
            "time": opened,
            "ended": d.get("ended") or (m.get("time") if ends else was.get("ended")) if closed else None,
            "priority": d.get("priority") or was.get("priority"),
            "site": site,
            "entities": m.get("entities") or was.get("entities") or [],
        }
    return sorted(got.values(), key=lambda r: when(r["time"] or r["ended"]), reverse=True)


def when(at: Any) -> datetime:
    """A time in any of the ways the pieces write one, to put in order; the earliest there is when it isn't one."""
    try:
        t = datetime.fromisoformat(str(at))
    except ValueError:
        return datetime.min.replace(tzinfo=UTC)
    return t if t.tzinfo else t.replace(tzinfo=UTC)


# A site going quiet or coming back, but not its heartbeats, which would redraw a panel every few seconds.
SITE_CHANGES = ["relay.*.site.quiet", "relay.*.site.back"]


RANK = {"urgent": 0, "high": 1, "normal": 2, "low": 3}


def costliest_first(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Cases, or a person's steps, by priority, and those of one priority by what their case is losing now (relay#350); the
    rest stays in the order it came in. As Dispatch has it, a step that is late comes before all of them, and one that is set
    aside after. Two units can't be compared, so what counts is the unit that most of them have."""
    units = Counter(r["loss"]["unit"] for r in rows if r.get("loss"))
    unit = units.most_common(1)[0][0] if units else None

    def key(r: dict[str, Any]) -> tuple[bool, bool, int, float]:
        loss, step = r.get("loss") or {}, "case_id" in r
        rank = RANK.get(r.get("priority") or "", RANK["normal"])
        cost = -loss["value"] if unit and loss.get("unit") == unit else 0.0
        return step and r.get("aside") is not None, not (step and r.get("escalated")), rank, cost

    return sorted(rows, key=key)


class Work:
    name, title, needs = "work", "My work", "dispatch"
    columns = ["case", "title", "queue", "priority", "loss", "due", "state", "offered", "mark"]
    watches = ["work.*.task.>", "work.*.handover.>", *SITE_CHANGES]

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        tasks, cases = await asyncio.gather(n.get("dispatch", "/work", **{"for": viewer}), known_cases(n))
        about = [t | {"case": (c := cases.get(t.get("case_id"), {})).get("title"), "loss": c.get("loss")} for t in tasks]
        return [t | ({"offered": offered(t["offer"])} if t.get("offer") else {})
                | ({"no_news_since": t["copied"].get("heard")} if cut_off(t) else {}) for t in costliest_first(about)]


async def known_cases(n: Neighbors) -> dict[Any, dict[str, Any]]:
    """Each open case by its id, for what its steps don't say: a step such as "Accept or decline" reads the same for every
    one. Empty when Dispatch can't say, because the steps are still worth showing."""
    try:
        return {c["id"]: c for c in await n.get("dispatch", "/cases", state="open", limit=1000)}
    except NeighborError:
        return {}


def offered(o: dict[str, Any]) -> str:
    """Who hands work to whom, in words."""
    return f"by {o.get('by')} to {o.get('person') or 'whoever is ' + str(o.get('role'))}"


class Handovers:
    """Work on its way from one person to another: what the viewer offered, and what is offered to them."""

    name, title, needs = "handovers", "Handovers", "dispatch"
    columns = ["offered", "summary", "due", "escalated"]
    watches = ["work.*.handover.>"]

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        return [h | {"offered": offered(h), "summary": (h.get("note") or {}).get("summary")}
                for h in await n.get("dispatch", "/handovers", state="offered", **{"for": viewer})]


class OnCall:
    """Who holds each role now, and who is next: Dispatch's rotas. A ``warning`` says when a page might not reach whoever
    holds it."""

    name, title, needs = "on_call", "On call", "dispatch"
    columns = ["role", "people", "warning", "until", "next"]
    watches = ["work.*.rota.>"]

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        return await on_call(n)


async def quiet_sites(n: Neighbors) -> dict[str, str | None]:
    """The sites Relay's hub has stopped hearing, and when each was last heard. Empty when Relay can't say: the
    ``health`` panel shows a Relay that is down, and the cases themselves are still worth showing."""
    if not n.has("relay"):
        return {}
    try:
        sites = await n.get("relay", "/api/sites")
    except NeighborError:
        return {}
    return {s["site"]: s.get("last_seen") for s in sites if s.get("status") == "quiet"}


def case_site(case: dict[str, Any]) -> str | None:
    """The site a case is about: where the event that opened it came from, which isn't always where Dispatch runs."""
    source = (case.get("data") or {}).get("_source") or {}
    return source.get("site") or case.get("site")


def cut_off(row: dict[str, Any]) -> bool:
    """Whether a case or a step is another site's, and Dispatch can't reach that site now. Dispatch refuses every answer to
    it until it can, so none is offered."""
    return (row.get("copied") or {}).get("reachable") is False


async def open_cases(n: Neighbors, **query: Any) -> list[dict[str, Any]]:
    """Dispatch's open cases, the most urgent and then the costliest first. As many as it gives at once: a short list would
    drop the oldest (relay#341). One about a site that has gone quiet, or that Dispatch can't reach, also says there has been
    no news since."""
    cases, quiet = await asyncio.gather(n.get("dispatch", "/cases", state="open", limit=1000, **query), quiet_sites(n))
    cases = costliest_first(cases)
    return [c | {"no_news_since": c["copied"].get("heard")} if cut_off(c)
            else c | {"no_news_since": quiet[site]} if (site := case_site(c)) in quiet else c for c in cases]


class Cases:
    name, title, needs = "cases", "Open cases", "dispatch"
    columns = ["title", "process", "priority", "loss", "due", "occurrences", "no_news_since"]
    watches = ["work.*.case.>", *SITE_CHANGES]

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        return await open_cases(n)


class Undecided:
    """Cases whose alarm cleared before the viewer said what they decided. They are closed, so no other panel has them."""

    name, title, needs = "undecided", "Closed before you decided", "dispatch"
    columns = ["title", "process", "priority", "closed"]
    watches = ["work.*.case.>", "work.*.decision.>", *SITE_CHANGES]

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        rows = await n.get("dispatch", "/cases", decision_owed_by=viewer, limit=1000)
        return [c for c in rows if c.get("decision_owed_by") == viewer]  # an older Dispatch gives every case


class Retrospectives:
    """Big cases that are over and that Dispatch asks the viewer to look back on. They are closed, so no other panel has them."""

    name, title, needs = "retrospectives", "Over, to look back on", "dispatch"
    columns = ["title", "process", "priority", "closed"]
    watches = ["work.*.case.>", "work.*.retrospective.>", *SITE_CHANGES]

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        rows = await n.get("dispatch", "/cases", retrospective_owed_by=viewer, limit=1000)
        return [c for c in rows if c.get("retrospective_owed_by") == viewer]  # an older Dispatch gives every case


class Triage:
    name, title, needs = "triage", "To triage", "dispatch"
    columns = ["title", "priority", "loss", "site", "opened", "due", "no_news_since"]
    watches = ["work.*.case.>", *SITE_CHANGES]

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        return await open_cases(n, triage="pending")


class State:
    name, title, needs = "state", "Last values", "relay"
    columns = ["site", "name", "component", "value", "quality", "age_s"]
    watches = ["relay.*.source.>", *SITE_CHANGES]

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        return components(await n.get("relay", "/api/state"))


class Sources:
    name, title, needs = "sources", "Sources", "relay"
    columns = ["site", "source", "status", "since", "reason"]
    watches = ["relay.*.source.>"]

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        return list(await n.get("relay", "/api/sources"))


class Sites:
    name, title, needs = "sites", "Sites", "relay"
    columns = ["site", "status", "since", "last_seen", "reason"]
    watches = SITE_CHANGES

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        return list(await n.get("relay", "/api/sites"))


def components(entities: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Relay's last values, one row per component, as Relay judged them (quality, why, age)."""
    out = []
    for e in entities:
        for comp, v in (e.get("components") or {}).items():
            unit = ((v.get("attributes") or {}).get("unit_of_measurement")) or ""
            if v.get("quality") == "bad":  # "unavailable" has no unit
                unit = ""
            out.append({"site": e.get("site"), "entity": e.get("entity"), "name": (e.get("refs") or [e.get("entity")])[0],
                        "component": comp, "value": f"{v.get('value')} {unit}".strip(), "quality": v.get("quality"),
                        "why": v.get("why"), "time": v.get("time"), "age_s": v.get("age_s")})
    return out


class Hierarchy:
    """Where things are, each with its last value. ``opened`` is what a person has open; without it, the tops are."""

    name, title = "hierarchy", "Where things are"
    needs: str | None = "lattice"
    columns = ["name", "value", "quality", "age_s"]
    watches = ["lattice.*.entity.>", "relay.*.source.>", *SITE_CHANGES]

    def __init__(self, opened: set[str] | None = None) -> None:
        self.opened = opened

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        from .hierarchy import rows  # it draws its values as the panels here do

        return await rows(n, self.opened)


def given(command: dict[str, Any]) -> str | None:
    """The values a command would send, such as ``temperature 72``: whoever approves it says yes to them."""
    said = [f"{k} {v if isinstance(v, str | int | float) else json.dumps(v)}" for k, v in (command.get("params") or {}).items()]
    return ", ".join(said) or None


class Commands:
    name, title, needs = "commands", "Waiting for approval", "helm"
    columns = ["action", "with", "name", "acts_on", "requested_by", "reason", "on_hold", "approvals_needed"]
    watches = ["control.*.command.>", "control.*.hold.>"]

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        found = await n.get("helm", "/commands", state="pending")
        called = await names(n, (c.get("target") for c in found))
        return [c | {"name": called.get(c.get("target"), c.get("target")), "on_hold": held(c), "with": given(c)} for c in found]


def held(command: dict[str, Any]) -> str | None:
    """Who has a waiting command on hold, in words. An older Helm has no holds."""
    return "by " + " and ".join(dict.fromkeys(str(h.get("by")) for h in command["holds"])) if command.get("holds") else None


class Holds:
    """What people have stopped: one command, everything to one thing, or everything at a site. Nothing on hold runs."""

    name, title, needs = "holds", "On hold", "helm"
    columns = ["what", "by", "reason", "at"]
    watches = ["control.*.hold.>", "control.*.command.>"]

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        return await holds(n) or []


async def holds(n: Neighbors) -> list[dict[str, Any]] | None:
    """Helm's holds, each with ``what`` it is on in words. None from a Helm that has no holds yet."""
    try:
        found = await n.get("helm", "/holds")
    except NeighborError as e:
        if e.status == 404:
            return None
        raise
    waiting = {c["id"]: c for c in await n.get("helm", "/commands", state="pending")} if found else {}
    called = await names(n, [h.get("target") or "" for h in found] + [c.get("target") or "" for c in waiting.values()])

    def what(h: dict[str, Any]) -> str:
        if h.get("site"):
            return f"everything at {h['site']}"
        if h.get("target"):
            return str(called.get(h["target"], h["target"])) + (" and its parts, for work" if h.get("for_work") else "")
        c = waiting.get(h.get("command_id") or "")
        return f"{called.get(c['target'], c['target'])}: {c['action']}" if c else str(h.get("command_id"))

    return [h | {"what": what(h), **({"name": called.get(h["target"], h["target"])} if h.get("target") else {})} for h in found]


class Answers:
    name, title, needs = "answers", "Seer's latest answers", "seer"
    columns = ["question", "model", "lessons", "at"]
    watches = ["agents.*.answer.>"]

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        return list(await n.get("seer", "/answers", limit=10))


BUILTIN: dict[str, type[Any]] = {
    p.name: p for p in (Health, Alerts, Triage, Work, Handovers, OnCall, Cases, Undecided, Retrospectives,
                      SetAside, Commands, Holds, Answers, State,
                        Hierarchy, Sources, Sites)}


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
    except Partly as e:
        out["rows"], out["error"] = e.rows, str(e)
    except NeighborError as e:
        out["error"] = str(e)
    return out
