"""What is coming in the next hours (areed145/relay#581), on one strip: what somebody outside says is coming, such as a weather
office, the next change of shift, what comes back by itself or is due, who checks in, and the viewer's own reminders.

Each piece says its own part and Conn only puts them in order: Relay has what sources outside sent (a last value with
``periods``), Dispatch the rest. Nothing is worked out or kept here. What couldn't be read is said, because a strip with
nothing on it would read as a quiet night.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from .aside import listing as set_aside
from .neighbors import NeighborError, Neighbors, Partly
from .notes import listing as noted
from .visits import listing as visiting

HOURS, MOST_HOURS = 12, 72
Row = dict[str, Any]
Part = Callable[[Neighbors, str, datetime], Awaitable[list[Row]]]


def _at(said: Any) -> datetime | None:
    from .panels import when

    at = when(said)
    return at if at.year > 1 else None


def _row(kind: str, at: datetime, what: str, **more: Any) -> Row:
    row = {"kind": kind, "at": at.isoformat(), "until": None, "what": what, "about": None, "site": None, "severity": None}
    return row | {"late": False, "exercise": False, "case_id": None} | more


async def _exercises(n: Neighbors) -> set[str]:
    """The sites that aren't real. Empty when Relay can't say, as from one that is too old."""
    if not n.has("relay"):
        return set()
    try:
        return {s["site"] for s in await n.get("relay", "/api/sites") if s.get("exercise")}
    except NeighborError:
        return set()


async def outlooks(n: Neighbors) -> list[Row]:
    """What each source outside said last: its ``periods``, when it said so (``time``) and whether that can still be relied on
    (``quality``, ``why``), as Relay has it. One that has expired is here too, without its periods."""
    if not n.has("relay"):
        return []
    out = []
    for e in await n.get("relay", "/api/state"):
        if n.only and not n.only.has(e):
            continue
        for part, old in (("components", False), ("stale", True)):
            for component, v in (e.get(part) or {}).items():
                periods = (v.get("attributes") or {}).get("periods")
                if isinstance(periods, list):
                    out.append({
                        "name": (e.get("refs") or [e["entity"]])[0].removesuffix(f".{component}"), "site": e.get("site"),
                        "entity": e["entity"], "time": v.get("time"),
                        "quality": "bad" if old else v.get("quality"), "periods": [] if old else periods,
                        "why": "it has said nothing for too long" if old else v.get("why"),
                    })  # fmt: skip
    return out


def expected(sources: list[Row], now: datetime) -> list[Row]:
    out = []
    for s in sources:
        for p in s["periods"]:
            starts, ends = _at(p.get("from")), _at(p.get("until"))
            if starts and ends and ends > now:
                same = {"site": s["site"], "severity": p.get("severity"), "about": p.get("says")}
                out.append(_row("outlook", starts, str(p.get("what")), until=ends.isoformat(), id=p.get("id"), **same))
    return out


async def _shifts(n: Neighbors, viewer: str, now: datetime) -> list[Row]:
    """The next change of each role, those at one moment together."""
    at: dict[datetime, list[str]] = {}
    for r in await n.get("dispatch", "/api/on-call"):
        if (t := _at(r.get("until"))) and t > now:
            at.setdefault(t, []).append(f"{r['role']}: {', '.join(r.get('next') or []) or 'nobody'}")
    return [_row("shift", t, "Change of shift", about="; ".join(who)) for t, who in at.items()]


async def _back(n: Neighbors, viewer: str, now: datetime) -> list[Row]:
    got = await set_aside(n)
    out = [_row("shelved", t, f"Alarm comes back: {s['title']}", site=s.get("site"), case_id=s.get("case_id"),
                about=f"Shelved by {s['by']}: {s['reason']}" + (". It is still on, so it rings then" if s.get("on") else ""))
           for s in got["shelved"] or [] if not s.get("deferral_id") and (t := _at(s["until"]))]  # fmt: skip
    return out + [_row("repair", t, f"Repair due: {d['title']}", site=d.get("site"), case_id=d["case_id"],
                       about=f"Put off by {d['by']}: {d['reason']}")
                  for d in got["deferrals"] or [] if (t := _at(d["due"]))]  # fmt: skip


async def _check_ins(n: Neighbors, viewer: str, now: datetime) -> list[Row]:
    out = []
    for v in (await visiting(n))["visits"] or []:
        same = {"site": v["site"], "exercise": bool(v.get("exercise")), "case_id": v.get("case_id")}
        due, until = _at(v.get("missed") or v["due"]), _at(v["until"])
        if due:
            late = bool(v.get("late") or due <= now)
            what = f"{v['person']} was to check in" if late else f"{v['person']} checks in"
            out.append(_row("visit", due, what, about=f"At {v['place_name']}", late=late, **same))
        if until and until != due and until > now:
            out.append(_row("visit", until, f"{v['person']} means to be out of there", about=f"At {v['place_name']}", **same))
    return out


async def _reminders(n: Neighbors, viewer: str, now: datetime) -> list[Row]:
    return [_row("note", t, x["text"], about=x.get("case_title") or x.get("entity_name"), case_id=x.get("case_id"))
            for x in await noted(n, viewer) or [] if not x.get("reminded") and (t := _at(x.get("remind")))]  # fmt: skip


PARTS: tuple[tuple[str, Part], ...] = (
    ("who is on call next", _shifts),
    ("what is shelved or put off", _back),
    ("who is out", _check_ins),
    ("your reminders", _reminders),
)


async def listing(n: Neighbors, viewer: str, hours: int = HOURS, now: datetime | None = None) -> Row:
    """``rows``, what is on already first and then in order, up to ``until``; the ``outlooks`` they rest on, none where nobody
    outside says what is coming; and ``errors``: which parts couldn't be read, and why."""
    now = now or datetime.now(UTC)
    until, errors = now + timedelta(hours=hours), dict[str, str]()

    async def read(what: str, part: Awaitable[list[Row]]) -> list[Row]:
        try:
            return await part
        except NeighborError as e:
            errors[what] = str(e)
            return []

    asked = [read(what, part(n, viewer, now)) for what, part in PARTS] if n.has("dispatch") else []
    (sources, *others), made_up = await asyncio.gather(
        asyncio.gather(read("what is expected", outlooks(n)), *asked), _exercises(n)
    )
    rows = expected(sources, now) + [r for part in others for r in part if r["late"] or _soon(r, now)]
    rows = [r for r in rows if datetime.fromisoformat(r["at"]) <= until]
    rows = [r | {"exercise": r["exercise"] or r["site"] in made_up} for r in rows]
    rows.sort(key=lambda r: max(now, datetime.fromisoformat(r["at"])))
    said = [{k: v for k, v in s.items() if k != "periods"} for s in sources]
    return {"now": now.isoformat(), "until": until.isoformat(), "hours": hours, "rows": rows, "outlooks": said, "errors": errors}


def _soon(r: Row, now: datetime) -> bool:
    return datetime.fromisoformat(r["at"]) > now


def doubts(got: Row) -> list[str]:
    """What a person has to know before they take an empty strip for a quiet night."""
    out = [f"{what} can't be read: {why}" for what, why in got["errors"].items()]
    return out + [f"{s['name']} at {s['site']} may be out of date: {s['why'] or s['quality']}"
                  for s in got["outlooks"] if s["quality"] != "good"]  # fmt: skip


class Ahead:
    """What is coming in the next 12 hours, the soonest first."""

    name, title = "ahead", "The next 12 hours"
    needs: str | None = None
    columns = ["at", "what", "about", "until", "site"]
    watches = ["outlook.*.report.>", "work.*.rota.>", "work.*.alarm.>", "work.*.visit.>", "work.*.note.>", "work.*.case.>"]

    async def rows(self, n: Neighbors, viewer: str) -> list[Row]:
        from .panels import EXERCISE

        got = await listing(n, viewer)
        rows = [r | {"what": f"{EXERCISE if r['exercise'] else ''}{r['what']}"} for r in got["rows"]]
        if said := doubts(got):
            raise Partly("; ".join(said), rows)
        return rows
