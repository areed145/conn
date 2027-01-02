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

from .ahead import Ahead
from .aside import SetAside
from .links import links
from .names import names
from .neighbors import NeighborError, Neighbors, Partly
from .notes import Noted
from .plugins import available
from .reach import on_call
from .readings import measured
from .second import Changes
from .visits import Out


class Panel(Protocol):
    name: str
    title: str
    needs: str | None
    columns: list[str]
    # Optional: Relay subject patterns whose messages change this panel's rows. A panel without it is redrawn on the
    # console's timer only.
    # watches: list[str]
    # Optional: True for one whose rows are the same whichever project is shown (conn.by_project).
    # every_project: bool

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]: ...


class Health:
    """Every piece Conn reads or has a link to: how it is, and where a person opens it (``url``, as ``OPS_OS_LINKS`` has
    it). ``ok`` is null for one that Conn has a link to and doesn't read."""

    name, title, needs = "health", "Pieces", None
    columns = ["piece", "ok", "site", "detail"]
    every_project = True  # one set of pieces works all of them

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


CASES_WAIT = 1.5  # seconds: an alert shows sooner than the case it is on
PRIORITIES = ("low", "normal", "high", "urgent")
MOST_NAMED = 100  # things that one look at the alerts asks Lattice the names of


class Alerts:
    """What is in alarm now, then what cleared lately: one row an alert, however many messages Sigint sent about it. The alerts
    that one set off are under it (``knock_ons``), and each says which open or recent case it is on (``case_id``)."""

    name, title, needs = "alerts", "Alerts", "relay"
    columns = ["summary", "name", "reading", "set_off", "state", "time", "ended", "site"]
    watches = ["sigint.*.alert.>", "work.*.case.>"]

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        shown, wrong = await latest_alerts(n)
        await name_alerts(n, [*shown, *(x for r in shown for x in r["knock_ons"])])  # the causes first, when there are too many
        if wrong:  # the alerts are still worth showing
            raise Partly(f"which case an alert is on isn't known: {wrong}", shown)
        return shown


async def latest_alerts(n: Neighbors) -> tuple[list[dict[str, Any]], str | None]:
    """The rows of :class:`Alerts`, before :func:`name_alerts`, and why the case of each isn't known, when it isn't."""
    msgs, (on, wrong) = await asyncio.gather(
        n.get("relay", "/api/messages", subject="sigint.*.alert.>", limit=1000), alert_cases(n)
    )
    now: list[tuple[datetime, dict[str, Any]]] = []
    over: list[tuple[datetime, dict[str, Any]]] = []
    for r in caused(alerts(msgs)):
        still = [when(x["time"]) for x in (r, *r["knock_ons"]) if x["state"] == "open"]
        # what is new is on top, also when what set it off is old
        if still:
            now.append((max(still), r))
        else:
            over.append((max(when(x["ended"]) for x in (r, *r["knock_ons"])), r))
    latest = [sorted(x, key=lambda y: y[0], reverse=True) for x in (now, over)]
    shown = [r for _, r in latest[0] + latest[1][:20]]
    for r in [*shown, *(x for cause in shown for x in cause["knock_ons"])]:
        c = on.get(r["id"], {})
        r["case_id"] = c.get("id")
        if c.get("exercise"):
            r["summary"] = f"{EXERCISE}{r['summary']}"
    return shown, wrong


async def name_alerts(n: Neighbors, rows: list[dict[str, Any]]) -> None:
    """Say what each alert is about by its name (``name``), and what set it off (``set_off_by``). Lattice is asked for each thing
    in each namespace, so only the rows that someone will read should come here."""
    about = dict.fromkeys(i for r in rows for i in [*r["entities"][:1], r["root_entity"]] if i)
    called = await names(n, list(about)[:MOST_NAMED])
    for r in rows:
        first = r["entities"][0] if r["entities"] else ""
        asset, root = r.pop("asset"), r.pop("root_entity")
        r["name"] = called.get(first) or asset or first or None
        r["set_off_by"] = (called.get(root) or root) if r["consequence_of"] else None


async def alert_cases(n: Neighbors) -> tuple[dict[str, dict[str, Any]], str | None]:
    """The case that each alert is on, by the alert's id as :func:`alerts` has it: every open one, and the latest that closed.
    Also why Dispatch can't say, when it can't."""
    if not n.has("dispatch"):
        return {}, None
    try:
        async with asyncio.timeout(CASES_WAIT):
            newest, opened = await asyncio.gather(
                n.get("dispatch", "/cases", limit=200), n.get("dispatch", "/cases", state="open", limit=1000)
            )
    except TimeoutError:
        return {}, "dispatch didn't say in time"
    except NeighborError as e:
        return {}, str(e)
    # an open one says it last, and of two that closed the later: Sigint can open an alert again
    on = {f"{said_by(c)}/{a}": c for c in [*reversed(newest), *opened] for a in (c.get("data") or {}).get("_alerts") or {}}
    return on, None


def caused(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The alerts that nothing set off, each with those it did as its ``knock_ons`` and how many they are (``set_off``), which
    also says when one of them is worse than itself. One whose cause isn't among the rows stands by itself."""

    def worst(x: dict[str, Any]) -> int:
        return PRIORITIES.index(x["priority"]) if x["priority"] in PRIORITIES and x["state"] == "open" else -1

    known = {r["id"]: r for r in rows}
    heads, under = [], {i: [] for i in known}  # type: ignore[var-annotated]
    for r in rows:
        cause = f"{r['id'].removesuffix(r['alert_id'])}{r['consequence_of']}"  # of the same Sigint
        if r["consequence_of"] and cause != r["id"] and cause in known and not known[cause]["consequence_of"]:
            under[cause].append(r)
        else:
            heads.append(r)
    for r in heads:
        r["knock_ons"] = under[r["id"]]
        still = sum(x["state"] == "open" for x in r["knock_ons"])
        many, most = len(r["knock_ons"]), max(map(worst, r["knock_ons"]), default=-1)
        says = f"{many} more" + (f", {still} open" if still < many else "")
        if most > worst(r) and most >= PRIORITIES.index("high"):
            says += f", {sum(worst(x) == most for x in r['knock_ons'])} {PRIORITIES[most]}"
        r["set_off"] = says if many else None
    return heads


def alerts(msgs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Sigint's alerts from its messages: the latest to open comes first. They are read by when each was sent, because a site
    that was cut off is heard late. Only an opening has the alert's own title, so an alert whose opening isn't among the
    messages goes by its monitor. A test of Sigint's sinks opens an alert that nothing closes, and isn't one."""
    got: dict[str, dict[str, Any]] = {}
    for m in sorted(msgs, key=lambda m: when(m.get("time"))):
        d = m.get("data") or {}
        if d.get("monitor") == "test" and str(d.get("alert_id")).startswith("test-"):
            continue
        source = (m.get("source") or {}).get("site")
        alert_id = str(d.get("alert_id") or m.get("id"))
        key = f"{source}/{alert_id}"  # each Sigint has ids of its own
        was = got.pop(key, {})
        kind = str(m.get("kind"))
        ends = kind.endswith(".closed")
        closed = ends or (was.get("state") == "closed" and not kind.endswith(".opened"))  # news of a cleared one is just news
        began = d.get("started") or (None if ends else m.get("time"))
        opened = began if kind.endswith(".opened") else was.get("time") or began
        got[key] = {
            "id": key,
            "alert_id": alert_id,
            "summary": d.get("summary") or was.get("summary") or d.get("monitor"),
            "state": "closed" if closed else "open",
            "time": opened,
            "ended": d.get("ended") or (m.get("time") if ends else was.get("ended")) if closed else None,
            "priority": d.get("priority") or was.get("priority"),
            "site": d.get("site") or was.get("site") or source,  # one Sigint can watch several sites (relay#453)
            "entities": m.get("entities") or was.get("entities") or [],
            "asset": d.get("asset") or was.get("asset"),
            "reading": past(measured({"data": d}) or {}) or was.get("reading"),
            # what set it off can change while it is open, and a closing doesn't say it
            **{k: was.get(k) if ends else d.get(k) for k in ("consequence_of", "root_entity")},
            **{k: d.get(k) or was.get(k) for k in ("cause", "consequence", "response")},
        }
    return sorted(got.values(), key=lambda r: when(r["time"] or r["ended"]), reverse=True)


def past(r: dict[str, Any]) -> str | None:
    """A reading beside its limit, such as ``0 rpm, below 300``."""
    return (r["value"] + (f", {r['side']} {r['limit']}" if r["side"] else "")) if r else None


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
    aside after. Two units can't be compared, so what counts is the unit that most of them have. What isn't real comes after
    everything that is, however urgent (relay#455)."""
    units = Counter(r["loss"]["unit"] for r in rows if r.get("loss"))
    unit = units.most_common(1)[0][0] if units else None

    def key(r: dict[str, Any]) -> tuple[bool, bool, bool, int, float]:
        loss, step = r.get("loss") or {}, "case_id" in r
        rank = RANK.get(r.get("priority") or "", RANK["normal"])
        cost = -loss["value"] if unit and loss.get("unit") == unit else 0.0
        return r.get("exercise") is True, step and r.get("aside") is not None, not (step and r.get("escalated")), rank, cost

    return sorted(rows, key=key)


class Work:
    name, title, needs = "work", "My work", "dispatch"
    columns = ["case", "title", "queue", "priority", "loss", "due", "state", "offered", "mark"]
    watches = ["work.*.task.>", "work.*.handover.>", *SITE_CHANGES]

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        tasks, cases = await asyncio.gather(n.get("dispatch", "/work", **{"for": viewer}), known_cases(n))
        about = [t | {"case": (c := cases.get(t.get("case_id"), {})).get("title"), **{k: c.get(k) for k in ("loss", "exercise")}}
                 for t in tasks]
        return [t | ({"offered": offered(t["offer"])} if t.get("offer") else {})
                | ({"no_news_since": t["copied"].get("heard")} if cut_off(t) else {}) for t in costliest_first(about)]


async def known_cases(n: Neighbors) -> dict[Any, dict[str, Any]]:
    """Each open case by its id, for what its steps don't say: a step such as "Accept or decline" reads the same for every
    one. Empty when Dispatch can't say, because the steps are still worth showing."""
    try:
        return {c["id"]: marked(c) for c in await n.get("dispatch", "/cases", state="open", limit=1000)}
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


EXERCISE = "Exercise: "  # as Dispatch begins the page about one


def marked(case: dict[str, Any]) -> dict[str, Any]:
    """A case as Conn shows it. Its ``site`` is the one it is about, where Dispatch says the one that works it (relay#453). The
    title of one about a project that isn't real says so first, as its page does, so that nobody takes it for a real one
    (relay#455)."""
    if (site := case_site(case)) != case.get("site"):
        case = case | {"site": site}
    return case | {"title": f"{EXERCISE}{case.get('title')}"} if case.get("exercise") else case


def case_site(case: dict[str, Any]) -> str | None:
    """The site a case is about: the one that the event that opened it names, or else where that came from."""
    return ((case.get("data") or {}).get("_source") or {}).get("about_site") or said_by(case)


def news_from(case: dict[str, Any]) -> str | None:
    """The site that news about a case comes from: the one it is about, but Relay itself says when a site is quiet or back."""
    source = (case.get("data") or {}).get("_source") or {}
    return said_by(case) if source.get("service") == "relay" else case_site(case)


def said_by(case: dict[str, Any]) -> str | None:
    """The site whose piece opened a case, which isn't always where Dispatch runs, nor the one that the case is about."""
    return ((case.get("data") or {}).get("_source") or {}).get("site") or case.get("site")


def cut_off(row: dict[str, Any]) -> bool:
    """Whether a case or a step is another site's, and Dispatch can't reach that site now. Dispatch refuses every answer to
    it until it can, so none is offered."""
    return (row.get("copied") or {}).get("reachable") is False


async def open_cases(n: Neighbors, **query: Any) -> list[dict[str, Any]]:
    """Dispatch's open cases, the most urgent and then the costliest first. As many as it gives at once: a short list would
    drop the oldest (relay#341). One about a site that has gone quiet, or that Dispatch can't reach, also says there has been
    no news since."""
    cases, quiet = await asyncio.gather(n.get("dispatch", "/cases", state="open", limit=1000, **query), quiet_sites(n))
    cases = [marked(c) for c in costliest_first(cases)]
    return [c | {"no_news_since": c["copied"].get("heard")} if cut_off(c)
            else c | {"no_news_since": quiet[site]} if (site := news_from(c)) in quiet else c for c in cases]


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
        return [marked(c) for c in rows if c.get("decision_owed_by") == viewer]  # an older Dispatch gives every case


class Retrospectives:
    """Big cases that are over and that Dispatch asks the viewer to look back on. They are closed, so no other panel has them."""

    name, title, needs = "retrospectives", "Over, to look back on", "dispatch"
    columns = ["title", "process", "priority", "closed"]
    watches = ["work.*.case.>", "work.*.retrospective.>", *SITE_CHANGES]

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        rows = await n.get("dispatch", "/cases", retrospective_owed_by=viewer, limit=1000)
        return [marked(c) for c in rows if c.get("retrospective_owed_by") == viewer]  # an older Dispatch gives every case


class LessonDrafts:
    """What Seer drafted from cases that are over. Any person can say whether one is a lesson, on the case it is from."""

    name, title, needs = "lesson_drafts", "Lessons to check", "seer"
    columns = ["title", "next_time", "at"]
    watches = ["agents.*.lesson.>"]

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        return list(await n.get("seer", "/drafts/lessons", limit=100))


class KnowledgeDrafts:
    """What Seer would change in what is known about a thing. Any person can say whether it is right, on the thing's page."""

    name, title, needs = "knowledge_drafts", "What is known, to check", "seer"
    columns = ["name", "change", "at"]
    watches = ["agents.*.knowledge.>"]

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        return [d | {"change": "; ".join(c["text"] or f"take out: {c['was']}" for c in d["changes"])}
                for d in await n.get("seer", "/drafts/knowledge", limit=100)]  # fmt: skip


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
            if v.get("quality") == "bad" or v.get("value") is None:  # "unavailable" has no unit
                unit = ""
            said = "no value" if v.get("value") is None else v["value"]  # not "yet": a failed transmitter had one
            out.append({"site": e.get("site"), "entity": e.get("entity"), "name": (e.get("refs") or [e.get("entity")])[0],
                        "component": comp, "value": f"{said} {unit}".strip(), "quality": v.get("quality"),
                        "why": v.get("why"), "time": v.get("time"), "age_s": v.get("age_s")})
    return out


class Hierarchy:
    """Where things are, each with its last value. ``opened`` is what a person has open; without it, the tops are. ``hierarchy``
    is the one they picked of a namespace's several, and ``choices`` those there are, once the rows are read."""

    name, title = "hierarchy", "Where things are"
    needs: str | None = "lattice"
    columns = ["name", "value", "quality", "age_s"]
    watches = ["lattice.*.entity.>", "relay.*.source.>", *SITE_CHANGES]

    def __init__(self, opened: set[str] | None = None, hierarchy: str | None = None) -> None:
        self.opened, self.hierarchy = opened, hierarchy
        self.choices: list[dict[str, Any]] | None = None

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        from .hierarchy import rows  # it draws its values as the panels here do

        self.choices = []
        return await rows(n, self.opened, self.hierarchy, self.choices)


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
        return [c | {"name": named(c, called) or c.get("target"), "on_hold": held(c), "with": given(c)}
                for c in real_first(found)]


def named(of: dict[str, Any], called: dict[str, str]) -> str | None:
    """What Lattice calls the thing that a command or a hold is on. One that isn't real says so first, as :func:`marked` has it,
    by its id when it has no name."""
    name = called.get(of.get("target") or "")
    return f"{EXERCISE}{name or of.get('target')}" if of.get("exercise") else name


def real_first(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The rows in the order they came in, those of an exercise after the real ones."""
    return sorted(rows, key=lambda r: r.get("exercise") is True)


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

    return [h | {"what": f"{EXERCISE if h.get('exercise') else ''}{what(h)}"}
            | ({"name": named(h, called) or h["target"]} if h.get("target") else {}) for h in found]


class Answers:
    name, title, needs = "answers", "Seer's latest answers", "seer"
    columns = ["question", "model", "lessons", "at"]
    watches = ["agents.*.answer.>"]

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        return list(await n.get("seer", "/answers", limit=10))


BUILTIN: dict[str, type[Any]] = {
    p.name: p for p in (Health, Alerts, Triage, Work, Handovers, OnCall, Cases, Undecided, Retrospectives,
                      SetAside, Ahead, Out, Noted, Commands, Changes, Holds, Answers, LessonDrafts, KnowledgeDrafts, State,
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
    if n.only and not getattr(panel, "every_project", False):
        out["rows"] = n.only.of(out["rows"])
    if isinstance(panel, Hierarchy):
        out["hierarchies"] = panel.choices or []
    return out
