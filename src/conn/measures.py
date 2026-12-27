"""How well alarms are handled (areed145/relay#64), one line a number: what Sigint counts about the alarms, Dispatch about
what people did with them and Helm about the commands, each beside the target this deployment has for it.

The numbers are their owners'. Conn only words them and says whether each meets its target, which is configuration: a site's
alarm philosophy says what is good enough there.
"""

from __future__ import annotations

import asyncio
from typing import Any

from .neighbors import NeighborError, Neighbors
from .settings import MeasuresConfig, seconds

MOST_DAYS = 90
PATIENCE = 18  # seconds: counting a month of a busy site takes Sigint a while
FEW = 5  # a middle value of fewer than this says little
SOURCES = {"sigint": "/ops/measures", "dispatch": "/api/measures", "helm": "/api/measures"}
TITLES = {"sigint": "The alarms", "dispatch": "What people did about them", "helm": "The commands"}


def span(s: float) -> str:
    """How long, in words a person reads at a glance: ``40 s``, ``12 min``, ``3.5 h``, ``2 days``."""
    if s < 90:
        return f"{s:.0f} s"
    if s < 5400:
        return f"{s / 60:.0f} min"
    if s < 172800:
        return f"{s / 3600:.1f}".removesuffix(".0") + " h"
    return f"{s / 86400:.1f}".removesuffix(".0") + " days"


def row(name: str, value: Any, *, target: str = "", ok: bool | None = None, note: str = "") -> dict[str, Any]:
    """``ok`` is null for a number with no target, and for one there is nothing to say about yet."""
    return {"measure": name, "value": str(value), "target": target, "ok": ok, "note": note}


def most(name: str, value: float, limit: float | None, note: str = "", unit: str = "", of: int = 1) -> dict[str, Any]:
    """A number that is better the lower it is. ``of`` is how many there were: with none, it is neither good nor bad."""
    shown = f"{value:g}{unit}"
    if limit is None:
        return row(name, shown, note=note)
    target = "none" if limit == 0 else f"{limit:g}{unit} or {'less' if unit else 'fewer'}"
    return row(name, shown, target=target, ok=value <= limit if of or value else None, note=note)


def took(name: str, t: dict[str, Any], within: str | None = None, waiting: int = 0,
         longest: float | None = None) -> dict[str, Any]:
    """The middle time of however many there were, which the note says. Too few of them neither meet a target nor miss it. One of
    the ``waiting`` that has waited ``longest``, more than the target, misses it: it isn't in the middle time yet."""
    target = f"within {span(seconds(within))}" if within else ""
    still = f"{waiting} not accepted yet, the first for {span(longest or 0)}" if waiting else ""
    late = False if within and waiting and (longest or 0) > seconds(within) else None
    if not t["count"]:
        return row(name, "none yet", target=target, ok=late, note=still)
    note = f"the middle of {t['count']}, the longest {span(t['longest_s'])}" if t["count"] > 1 else "only one"
    enough = t["count"] >= FEW
    if within and not enough:
        note += ": too few to go by"
    ok = t["median_s"] <= seconds(within) if within and enough else None
    said = "; ".join(x for x in (note, still) if x)
    return row(name, span(t["median_s"]), target=target, ok=ok if late is None else late, note=said)


def alarms(m: dict[str, Any], want: MeasuresConfig) -> list[dict[str, Any]]:
    kinds = ", ".join(f"{n} {p}" for p, n in reversed(m["by_priority"].items()) if n)
    said = f"{m['alarms']} in all" + (f": {kinds}" if kinds else "")
    n, again = m["alarms"], [r for r in m["most_frequent"] if r["repeating"]]
    out = [
        most("Alarms a day", round(m["per_day"], 1), want.alarms_per_day, said, of=n),
        most("Most in 10 minutes", m["most_in_10min"], want.most_in_10min, of=n),
        most("Time in a flood of alarms", round(m["in_flood_pct"], 2), want.in_flood_pct, unit=" %", of=n),
        most("On for more than a day", m["standing"], want.standing, _named(m["longest_standing"], m["standing"]), of=n),
        most("Coming and going", m["repeating"], want.repeating, _named(again, m["repeating"]), of=n),
    ]
    if m["held"]:
        out.append(row("Held back by the site's mode", m["held"]))
    return out


def _named(rows: list[dict[str, Any]], of: int) -> str:
    """The first three of ``of``: an owner lists only some of them."""
    names = [r["summary"] or f"{r['name']} {r['monitor']}" for r in rows[:3]]
    return ", ".join(dict.fromkeys(names)) + (f" and {of - len(names)} more" if names and of > len(names) else "")


def people(m: dict[str, Any], want: MeasuresConfig) -> list[dict[str, Any]]:
    a, pages, h = m["alarms"], m["pages"], m["handovers"]
    top = pages["busiest"]
    out = [took(f"Time to accept, {p} priority", of["accepted"], want.accept_within.get(p), of["waiting"],
                of["waiting_longest_s"]) for p, of in m["by_priority"].items()]
    if a["opened"]:
        out.append(row("Over before anyone accepted", f"{a['passed']} of {a['opened']}", note="such as when the alarm cleared"))
    out += [
        took("Time to decide", m["decided"]),
        most("Closed with no decision", m["undecided"], want.undecided, of=m["cases"]),
        most("Steps that ran late", m["steps_late"], want.steps_late, f"of {m['steps']}" if m["steps"] else "", of=m["steps"]),
        row("Times a phone rang", pages["rings"], note=f"{top['person']} heard the most: {top['rings']}" if top else ""),
        most("Pages that reached nobody", pages["unrouted"], want.unrouted, of=pages["rings"]),
    ]
    if h["offered"]:
        short = h["offered"] - h["written"]
        out.append(row("Handovers with a note", f"{h['written']} of {h['offered']}", target="all" if want.handover_notes else "",
                       ok=short == 0 if want.handover_notes else None))
    return out


def commands(m: dict[str, Any], want: MeasuresConfig) -> list[dict[str, Any]]:
    seen, states = m["seen"], m["states"]
    known = seen["confirmed"] + seen["unconfirmed"]
    note = f"of {known} that Helm could check" if known else ""
    return [
        row("Commands asked for", m["commands"], note=", ".join(f"{n} {s}" for s, n in states.items() if n)),
        most("Not seen to work", seen["unconfirmed"], want.unconfirmed, note, of=known),
        most("Nobody approved in time", states.get("expired", 0), want.expired, of=m["commands"]),
        took("Time to approve", m["approved"]),
    ]


WORDS = {"sigint": alarms, "dispatch": people, "helm": commands}


async def measures(n: Neighbors, days: int = 7) -> dict[str, Any]:
    """Each owner's part, in the order things happen. One that is missing, too old or down empties only its own."""

    async def part(owner: str) -> dict[str, Any]:
        out: dict[str, Any] = {"owner": owner, "title": TITLES[owner], "rows": [], "error": None}
        try:
            got = await n.call(owner, "GET", SOURCES[owner], params={"days": days}, timeout=PATIENCE)
            out["rows"] = WORDS[owner](got, n.cfg.measures)
        except NeighborError as e:
            out["error"] = f"{owner} is too old to count this" if e.status == 404 else str(e)
        except (AttributeError, KeyError, TypeError, ValueError) as e:
            out["error"] = f"{owner} counts this in a way Conn doesn't know ({type(e).__name__})"
        return out

    return {"days": days, "parts": list(await asyncio.gather(*(part(o) for o in SOURCES)))}
