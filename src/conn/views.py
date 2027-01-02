"""One thing on one screen: a case or a command, as the phone shows it from a page's link.

Each view asks the owner first (Dispatch for a case, Helm for a command) and then adds what the other owners know
about it: the chain of messages on Relay that share its correlation, and Relay's last values for its entities. A
neighbor that is missing or down empties only its part, named in ``errors``. Conn adds no data of its own.
"""

from __future__ import annotations

import asyncio
import contextlib
from datetime import datetime
from typing import Any
from urllib.parse import quote

from .hierarchy import inside
from .names import names, spaces
from .neighbors import NeighborError, Neighbors
from .panels import components, cut_off, holds, marked, named, news_from, quiet_sites, real_first
from .readings import WAIT, beside, measured, readings
from .visits import at_case


def happening(kind: Any) -> str:
    """A message's kind in words: ``control.command.requested`` is a command requested, whichever piece said it."""
    return " ".join(str(kind or "").split(".")[1:]).replace("_", " ") or str(kind or "")


OUTCOME = {"accepted": "accepted", "declined": "a false alarm", "merged": "part of another case"}  # of triage


def standing(c: dict[str, Any]) -> str:
    """Where a case stands, in words, for the phone and the terminal alike."""
    if c.get("state") == "open" and c.get("triage") == "pending":
        return "waits for triage"
    return ", ".join(x for x in (str(c.get("state") or ""), OUTCOME.get(str(c.get("triage")), "")) if x)


def _line(m: dict[str, Any], steps: dict[str, str] | None = None) -> dict[str, Any]:
    """One message as a line of what happened. ``steps`` is what the case's steps are called, by task id."""
    raw = m.get("data")
    data: dict[str, Any] = raw if isinstance(raw, dict) else {}
    src = m.get("source") or {}
    what = (
        data.get("mark")
        or (data.get("text") if str(m.get("kind")).startswith("work.note.") else None)
        or data.get("decided")
        or data.get("lesson")
        or data.get("summary")
        or data.get("title")
        or data.get("decision")
        or data.get("message")
        or data.get("state")
        or data.get("reason")
        or ""
    )
    kind = str(m.get("kind"))
    step = (steps or {}).get(str(data.get("task_id"))) or data.get("step")
    if kind.startswith("work.task.") and step and not data.get("mark"):  # a mark is a sentence about the step already
        why = data.get("summary") or data.get("reason")  # its title is the case's
        what = f"{step}: {why}" if why else str(step)
    if kind in ("work.task.completed", "work.task.handed_off") and data.get("assignee"):  # someone else did it
        what = f"{what} ({data['assignee']} had it)".strip()
    if kind in ("work.alarm.shelved", "work.case.deferred"):  # why says more than the case's own title
        what = data.get("reason") or what
    if kind == "work.case.message" and data.get("message") in ("retired", "returned"):  # what the case is about left Lattice
        thing = data.get("data") or {}
        now = "was retired" if data["message"] == "retired" else "is back"
        what = f"{thing.get('name') or thing.get('entity')} {now} in Lattice"
        data = data | {"by": thing.get("by")}
    elif kind == "work.case.message" and (data.get("data") or {}).get("reason") == "retired":  # it says "cleared" otherwise
        what = "An alarm ended because what it watched was retired in Lattice"
    by = data.get("by") or data.get("person") or data.get("actor") or src.get("service")
    if kind.startswith("work.page.") and data.get("to"):  # who was told matters more than who told them
        by = "to " + ", ".join(map(str, data["to"]))
    return {
        "time": m.get("time"),
        "kind": m.get("kind"),
        "says": happening(m.get("kind")),
        "site": src.get("site"),
        "service": src.get("service"),
        "what": what,
        "by": by,
        "id": m.get("id"),
    }


# One of these arrives per alert on a case, and the case's own list of alerts says what each was: a flood is one line.
PER_ALERT = {"work.case.repeated": "alarms joined this case", "work.case.message": "messages reached this case"}


def collapse(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The chain with each run of one per-alert kind as its first line, saying how many there were and until when."""
    out: list[dict[str, Any]] = []
    for x in lines:
        last = out[-1] if out else None
        if last and x["kind"] == last["kind"] and x["kind"] in PER_ALERT:
            count = last.get("count", 1) + 1
            out[-1] = last | {"count": count, "until": x["time"], "what": f"{count} {PER_ALERT[x['kind']]}"}
        else:
            out.append(x)
    return out


async def answers(n: Neighbors, case_id: str, errors: dict[str, str]) -> dict[str, str]:
    """The first line of each answer Seer gave on a case, by the answer's id."""
    if not n.has("seer"):
        return {}
    try:
        got = await n.get("seer", "/answers", case_id=case_id, limit=50)
    except NeighborError as e:
        errors["seer"] = str(e)
        return {}
    return {a["id"]: next((line.strip() for line in str(a.get("text") or "").splitlines() if line.strip()), "") for a in got}


async def investigation(n: Neighbors, case_id: str, errors: dict[str, str]) -> dict[str, Any] | None:
    """What Seer last found when it looked into a case. None when it hasn't, or is too old to."""
    if not n.has("seer"):
        return None
    try:
        got = await n.get("seer", "/investigations", case_id=case_id, limit=1)
    except NeighborError as e:
        if e.status != 404:
            errors["seer"] = str(e)
        return None
    return dict(got[0]) if got else None


async def lessons(n: Neighbors, case_id: str, errors: dict[str, str]) -> list[dict[str, Any]]:
    """What earlier cases taught that bears on this one, from Seer. None when it is too old to say, or doesn't read cases."""
    if not n.has("seer"):
        return []
    try:
        return list(await n.get("seer", f"/cases/{case_id}/lessons"))
    except NeighborError as e:
        if e.status not in (404, 422):
            errors["seer"] = str(e)
        return []


async def options(n: Neighbors, c: dict[str, Any], errors: dict[str, str]) -> dict[str, Any] | None:
    """What each option at the case's open step is expected to cost, from Seer. None when the step has no estimates, or
    Seer is too old to compare them: then the estimates stand alone."""
    asks = any((t.get("decision") or {}).get("estimates") for t in c.get("tasks") or [])
    if not asks or not n.has("seer"):
        return None
    unsafe = {o for t in c.get("tasks") or [] for o in t.get("unsafe") or {}}
    try:
        got = dict(await n.get("seer", f"/cases/{c['id']}/options"))
        priced = {o["name"] for o in got["options"] if not o.get("unsafe")}
        return None if unsafe & priced else got  # a Seer too old to know that, or an alarm that came between the two reads
    except NeighborError as e:
        if e.status != 404:
            errors["seer"] = str(e)
        return None


async def lesson_draft(n: Neighbors, c: dict[str, Any], errors: dict[str, str]) -> dict[str, Any] | None:
    """The lesson Seer drafted from a case that is over, while it waits for a person. None from a Seer too old to draft any."""
    if c.get("state") == "open" or not n.has("seer"):
        return None
    try:
        got = await n.get("seer", "/drafts/lessons", case_id=c["id"], limit=1)
    except NeighborError as e:
        if e.status != 404:
            errors["seer"] = str(e)
        return None
    return dict(got[0]) if got else None


async def known(n: Neighbors, entities: list[str], errors: dict[str, str]) -> list[dict[str, Any]]:
    """What is known about each thing, from Seer: the pages that have something on them. None from a Seer too old to keep any."""

    async def page(entity: str) -> dict[str, Any] | None:
        try:
            return dict(await n.get("seer", f"/knowledge/{quote(entity, safe='')}"))
        except NeighborError as e:
            if e.status != 404:
                errors["seer"] = str(e)
            return None

    pages = await asyncio.gather(*(page(e) for e in entities)) if n.has("seer") else []
    return [p for p in pages if p and p["statements"]]


async def knowledge_draft(n: Neighbors, entity: str, errors: dict[str, str]) -> dict[str, Any] | None:
    """How Seer would change what is known about a thing, while that waits for a person."""
    if not n.has("seer"):
        return None
    try:
        got = await n.get("seer", "/drafts/knowledge", entity=entity, limit=1)
    except NeighborError as e:
        if e.status != 404:
            errors["seer"] = str(e)
        return None
    return dict(got[0]) if got else None


async def chain(
    n: Neighbors, correlation: str | None, errors: dict[str, str], said: dict[str, str] | None = None,
    steps: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Every message on Relay in this chain (an alert, its case, its page, its triage, its commands), oldest first.
    ``said`` is what each of Seer's answers says, because the message only carries the question,
    and ``steps`` what the case's steps are called, because not every message about one names it."""
    if not correlation or not n.has("relay"):
        return []
    try:
        msgs = await n.get("relay", "/api/messages", subject=">", correlation=correlation, limit=200)
    except NeighborError as e:
        errors["relay"] = str(e)
        return []
    lines = []
    for m in msgs:
        line, raw = _line(m, steps), m.get("data")
        if said and isinstance(raw, dict) and raw.get("answer_id") in said:
            line["what"] = said[raw["answer_id"]]
        lines.append(line)
    return collapse(lines)


async def live(n: Neighbors, entities: list[str], errors: dict[str, str]) -> list[dict[str, Any]]:
    """Relay's last values for the entities, as Relay judged them."""
    if not entities or not n.has("relay"):
        return []

    async def one(e: str) -> list[dict[str, Any]]:
        try:
            return list(await n.get("relay", f"/api/state/{quote(e, safe='')}"))
        except NeighborError as err:
            if " 404" not in str(err):
                errors["relay"] = str(err)
            return []

    found = await asyncio.gather(*(one(e) for e in entities))
    return components([x for rows in found for x in rows])


ON_ITS_WAY = {"new", "pending", "running", "confirming"}


def open_steps(c: dict[str, Any]) -> list[dict[str, Any]]:
    """The steps a case is at now: several while teams work it side by side (areed145/relay#579)."""
    return [t for t in c.get("tasks") or [] if t.get("state") in ("ready", "claimed")]


async def yours(n: Neighbors, c: dict[str, Any], viewer: str) -> list[str]:
    """Which of several open steps are ``viewer``'s: those they have, then those for a role of theirs. Dispatch says which.
    With one step there is nothing to choose."""
    now_open = open_steps(c)
    if len(now_open) < 2 or not viewer:
        return []
    try:
        work = {t["id"]: t for t in await n.get("dispatch", "/work", **{"for": viewer})}
    except NeighborError:  # they can still pick one
        return []
    return sorted((t["id"] for t in now_open if t["id"] in work), key=lambda i: work[i].get("assignee") != viewer)


def _asked(c: dict[str, Any]) -> dict[str, Any] | None:
    """The command that the open step of a case asked Helm for, while nobody knows yet what comes of it. While the case is in
    triage it is the one that accepting asks for, and its state is ``triage``: that step's own, or the next one's."""
    now_open = open_steps(c)
    if not now_open:
        return None
    waits = (t for t in now_open if (t.get("command") or {}).get("state") in ON_ITS_WAY)  # one of several teams' can be the one
    task = next(waits, now_open[0])
    k, state = task.get("command") or {}, None
    if c.get("triage") == "pending":
        steps = c.get("steps") or []
        at = next((i for i, s in enumerate(steps) if s.get("name") == task.get("step")), None)
        following = steps[at + 1].get("command") if at is not None and at + 1 < len(steps) else None
        k, state = k or following or {}, "triage"
        k = k | {"target": k.get("target") or next(iter(c.get("entities") or []), None)} if k else k
    if not k or (state is None and k.get("state") not in ON_ITS_WAY):
        return None
    return {"task_id": task.get("id")} | {f: k.get(f) for f in ("id", "state", "action", "params", "target")} | (
        {"state": state} if state else {}
    )


def takers(on_call: list[dict[str, Any]], viewer: str) -> list[str]:
    """Who ``viewer`` could give work to, as Dispatch names them: whoever is on call now, then whoever is next."""
    return list(dict.fromkeys(p for when in ("people", "next") for r in on_call for p in r.get(when) or [] if p != viewer))


async def case(n: Neighbors, case_id: str, viewer: str = "") -> dict[str, Any]:
    """A case from Dispatch (with the alerts it holds and what it affects), where it stands in words
    (``says``), its chain, what Seer said about it, the ``reading``
    it opened on, the live values of what it is about, what Seer found when it looked
    into it (``investigation``), what is ``known`` about
    the first things it is about, what earlier cases taught (``lessons``), what each option would cost where a person decides
    (``options``), the ``queues`` somebody holds and the ``people``
    besides ``viewer`` who are on call or next, for handing a step on,
    which of several open steps are ``yours``,
    where there is a Helm the ``things`` it is about, by name, each with the
    ``actions`` Helm offers on it (the first three), the command its step ``asked`` Helm for
    while nobody knows what comes of it, who said that they are there (``visits``), the lesson that Seer
    drafted from it once it is over and that nobody has accepted or
    declined yet (``lesson_draft``), the ``others`` it can be part of while it waits for triage, and, while its site is
    quiet, which site that is and when it was last heard (``no_news``). That says ``cut_off`` too when the site works the case
    and Dispatch can't reach it, so nothing here can answer it."""
    c = marked(await n.get("dispatch", f"/cases/{case_id}"))
    errors: dict[str, str] = {}

    async def told() -> list[dict[str, Any]]:
        steps = {str(t.get("id")): str(t.get("title") or t.get("step") or "") for t in c.get("tasks") or []}
        return await chain(n, c.get("correlation"), errors, await answers(n, case_id, errors), steps)

    async def held() -> tuple[list[str], list[str] | None]:
        try:
            on_call = await n.get("dispatch", "/api/on-call")
        except NeighborError:  # they are only suggestions
            return [], None
        return [r["role"] for r in on_call if r.get("people")], takers(on_call, viewer)

    async def rest() -> list[dict[str, Any]] | None:  # null: nobody can say
        try:
            return await others(n, c)
        except NeighborError as e:
            errors["dispatch"] = str(e)
            return None

    about = c.get("entities") or [] if n.has("helm") else []  # to ask for a command on them
    asked = _asked(c)
    (
        timeline, state, (quiet, own), (on, could, there), (looked, drafted, pages), (learned, called, costs, may)
    ) = await asyncio.gather(
        told(), live(n, c.get("entities") or [], errors), asyncio.gather(quiet_sites(n), yours(n, c, viewer)),
        asyncio.gather(held(), rest(), at_case(n, case_id, errors)),
        asyncio.gather(investigation(n, case_id, errors), lesson_draft(n, c, errors),
                       known(n, (c.get("entities") or [])[:3], errors)),  # a flood has dozens
        asyncio.gather(lessons(n, case_id, errors), names(n, [*about, *([asked["target"]] if asked else [])]),
                       options(n, c, errors),
                       offered(n, about[:3] if c.get("state") == "open" else [], viewer)),
    )
    (roles, people), site = on, news_from(c)
    no_news = None
    if cut_off(c):  # a closed one too: what was decided or learned can't be written there either
        no_news = {"site": c["copied"].get("site"), "since": c["copied"].get("heard"), "cut_off": True}
    elif site in quiet and c.get("state") == "open":
        no_news = {"site": site, "since": quiet[site]}
    return {"case": c, "says": standing(c), "reading": measured(c), "timeline": timeline, "state": state,
            "visits": there, "no_news": no_news, "investigation": looked, "known": pages, "lessons": learned,
            "lesson_draft": drafted, "options": costs, "yours": own,
            "queues": roles, "people": people, "others": could,
            "things": [{"id": i, "name": called.get(i), "actions": may.get(i, [])} for i in about],
            "asked": asked and asked | {"name": called.get(asked["target"])}, "errors": errors}


async def offered(n: Neighbors, things: list[str], viewer: str) -> dict[str, list[dict[str, Any]]]:
    """What Helm lets ``viewer`` ask of each thing, so that a case can name the commands. When Helm doesn't say soon enough, the
    page still leads to the thing."""

    async def of(i: str) -> list[dict[str, Any]]:
        try:
            async with asyncio.timeout(WAIT):
                return list(await n.get("helm", "/actions", target=i, **({"by": viewer} if viewer else {})))
        except (NeighborError, TimeoutError, TypeError):
            return []

    return dict(zip(things, await asyncio.gather(*map(of, things)), strict=True))


async def latest(n: Neighbors, entities: list[str]) -> dict[str, Any]:
    """Relay's last values for the things, and the latest readings of the first three from Sigint: a case can be about a whole
    site. Asked for apart from the case: Sigint reads its historian for them, and nobody waits for that to accept an alarm."""
    errors: dict[str, str] = {}
    state, more = await asyncio.gather(live(n, entities, errors), readings(n, entities[:3], errors))
    return {"state": beside(state, more), "errors": errors}


async def others(n: Neighbors, c: dict[str, Any]) -> list[dict[str, Any]]:
    """The other open cases a case that waits for triage can be part of, those that opened nearest to it in time first. One that
    another site works can only be part of a case there."""
    if c.get("state") != "open" or c.get("triage") != "pending" or cut_off(c):
        return []

    def works(x: dict[str, Any]) -> Any:
        return (x.get("copied") or {}).get("site")

    def far(x: dict[str, Any]) -> float:
        try:
            return abs((datetime.fromisoformat(str(x["opened"])) - datetime.fromisoformat(str(c["opened"]))).total_seconds())
        except (KeyError, TypeError, ValueError):
            return float("inf")

    rows = await n.get("dispatch", "/cases", state="open", limit=1000)
    can = [x for x in rows if x["id"] != c["id"] and works(x) == works(c)]
    return [{k: marked(x).get(k) for k in ("id", "title", "opened")} for x in sorted(can, key=far)]


async def offers(n: Neighbors, viewer: str) -> dict[str, Any]:
    """The open handovers to or from ``viewer``."""
    return {"viewer": viewer, "offers": await n.get("dispatch", "/handovers", state="offered", **{"for": viewer})}


async def handover(n: Neighbors, viewer: str) -> dict[str, Any]:
    """What ``viewer`` would hand over now, as Dispatch drafts it, what is already on offer to or from them, and who
    holds each role, to choose the next person from. The draft waits on Helm too, so it can fail on its own, and then the
    offers still show."""
    errors: dict[str, str] = {}

    async def drafted() -> Any:
        try:
            return await n.get("dispatch", "/handovers/draft", **{"for": viewer})
        except NeighborError as e:
            errors["dispatch"] = str(e)
            return None

    draft, open_now, on_call = await asyncio.gather(
        drafted(),
        offers(n, viewer),
        n.get("dispatch", "/api/on-call"),
    )
    roles = [r["role"] for r in on_call]
    return {**open_now, "draft": draft, "people": takers(on_call, viewer), "roles": roles, "errors": errors}


async def thing(n: Neighbors, target: str, viewer: str, case: str | None = None) -> dict[str, Any]:
    """One thing: its name, its live values, what a person can ask of it now as Helm answers that, what holds it, its latest
    commands, how many things are ``inside`` it, what is ``known`` about it, and how Seer would change that
    (``knowledge_draft``)."""
    errors: dict[str, str] = {}

    async def helm(path: str, **query: Any) -> list[dict[str, Any]]:
        try:
            return list(await n.get("helm", path, **query)) if n.has("helm") else []
        except NeighborError as e:
            if e.status != 404:  # an older Helm has no such list
                errors["helm"] = str(e)
            return []

    asks = {"target": target} | ({"by": viewer} if viewer else {}) | ({"case_id": case} if case else {})
    called, state, actions, last, held, (pages, change, within) = await asyncio.gather(
        names(n, [target]), live(n, [target], errors), helm("/actions", **asks),
        helm("/commands", target=target, limit=5), helm("/holds"),
        asyncio.gather(known(n, [target], errors), knowledge_draft(n, target, errors), inside(n, target)),
    )  # fmt: skip
    if work := [h["target"] for h in held if h.get("for_work")]:  # it can be on something this is part of: say what in words
        words = {i: name for i, name in (called | await names(n, work)).items() if name}

        def said(reason: Any) -> str:
            for i, name in words.items():
                reason = str(reason).replace(i, name)
            return str(reason)

        actions = [a | {"reasons": [said(r) for r in a.get("reasons") or []]} for a in actions]
    return {"id": target, "name": called.get(target), "state": state, "actions": actions, "commands": last, "inside": within,
            "known": pages[0] if pages else None, "knowledge_draft": change,
            "holds": [h | {"name": called.get(target)} for h in held if h.get("target") == target], "errors": errors}


def _held(c: dict[str, Any], called: dict[str, str]) -> dict[str, Any]:
    """A command with what each hold on it is on, by name: it can be on something else than the command's own thing."""
    return c | {"holds": [h | {"name": called.get(h.get("target") or "")} for h in c["holds"]]} if c.get("holds") else c


async def commands(n: Neighbors) -> dict[str, Any]:
    """What waits for approval, what people have on hold, the latest commands that no longer wait, and the sites that can be
    put on hold: those Relay hears and Helm's own, or none with a Helm that has no holds yet."""
    errors: dict[str, str] = {}

    async def sites() -> set[str]:
        out: set[str] = set()
        for piece, path in (("helm", "/healthz"), ("relay", "/api/sites")):
            try:
                got = await n.get(piece, path) if n.has(piece) else []
                out |= {str(s["site"]) for s in (got if isinstance(got, list) else [got]) if s.get("site")}
            except NeighborError as e:
                errors[piece] = str(e)
        return out

    waiting, last, held, at = await asyncio.gather(
        n.get("helm", "/commands", state="pending"), n.get("helm", "/commands", limit=30), holds(n), sites()
    )
    recent = [c for c in last if c.get("state") != "pending"][:10]
    called = await names(n, (x.get("target") for c in [*waiting, *recent] for x in (c, *(c.get("holds") or []))))
    waiting, recent = (
        [_held(c, called) | {"name": named(c, called)} for c in some] for some in (real_first(waiting), recent)
    )
    return {"waiting": waiting, "holds": held or [], "recent": recent,
            "sites": [] if held is None else sorted(at), "errors": errors}


async def command(n: Neighbors, command_id: str, viewer: str = "") -> dict[str, Any]:
    """A command from Helm, with what its target is called, its chain, the live values of its target and the ``case`` it was asked
    for. While it waits that has the latest readings of its target too, and Helm says why ``viewer`` couldn't approve or reject
    it (``refuses``), unless it is too old to."""
    path = f"/commands/{command_id}"
    try:
        c = await n.get("helm", path, by=viewer or None)
    except NeighborError as e:
        if not viewer or e.status != 403:
            raise
        c = await n.get("helm", path)  # the token is someone's own, so Helm answers for them alone
    errors: dict[str, str] = {}
    target = [c["target"]] if c.get("target") else []

    async def asked_for() -> dict[str, Any] | None:
        if not c.get("case_id"):
            return None
        title = None
        if n.has("dispatch"):
            try:
                title = marked(await n.get("dispatch", f"/cases/{c['case_id']}")).get("title")
            except NeighborError as e:
                errors["dispatch"] = str(e)
        return {"id": c["case_id"], "title": title}

    async def latest() -> list[dict[str, Any]]:
        return await readings(n, target, errors) if c.get("state") == "pending" else []

    timeline, state, called, case_of, more = await asyncio.gather(
        chain(n, c.get("correlation"), errors), live(n, target, errors),
        names(n, [*target, *(h.get("target") for h in c.get("holds") or [])]), asked_for(), latest(),
    )
    name = named(c, called)
    return {"command": _held(c, called), "name": name, "timeline": timeline, "state": beside(state, more), "case": case_of,
            "errors": errors}


async def space_of(n: Neighbors, entity: str) -> str | None:
    """The namespace that Lattice has a thing in. None for a reference such as ``element=...``, which can be in several, and when
    Lattice can't say."""
    if "=" in entity or not n.has("lattice"):
        return None
    with contextlib.suppress(NeighborError, LookupError, TypeError):
        return (await spaces(n, [entity])).get(entity)
    return None


async def trend_things(n: Neighbors, entities: list[str], namespace: str | None) -> Any:
    """What Trends shows of some things, as Sigint has it."""
    where = {"namespace": namespace} if namespace else {}
    try:
        return await n.call("sigint", "GET", "/ops/things", params={"entity": entities, **where}, timeout=18)
    except NeighborError as e:
        if e.status != 404 or e.detail != "Not Found":
            raise

    async def one(entity: str) -> dict[str, Any]:
        try:
            got = await n.get("sigint", "/ops/readings", entity=entity, namespace=namespace)
        except NeighborError as e:
            if e.status is None:
                raise
            return {"entity": None, "name": None, "kind": None, "readings": [], "note": e.detail}
        name = str(got.get("name") or "").rpartition("/")[2]
        blank: dict[str, Any] = {"watched": None, "limits": [], "alert": None, "moved": None, "stands": None, "states": None}
        rows = [{"tag": r["tag"], "role": r["role"], "label": str(r["role"]).replace("_", " "), "unit": r.get("unit"),
                 "entity": got.get("entity"), "thing": name, "now": r.get("now"), "at": r.get("at")} | blank
                for r in got.get("readings") or [] if r.get("tag")]  # fmt: skip
        return {"entity": got.get("entity"), "name": name, "kind": None, "readings": rows, "note": got.get("note")}

    old = "this Sigint is too old to say what is in a room and what watches a reading: update it"
    return {"at": None, "note": old, "things": await asyncio.gather(*(one(e) for e in entities))}
