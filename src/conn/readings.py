"""The latest readings of a thing, from Sigint, as rows beside Relay's last values. Relay has the values of a thing itself, and
the readings of a compressor or a well are on tags of their own, which Sigint finds through Lattice."""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from .names import spaces
from .neighbors import NeighborError, Neighbors

WAIT = 2.5  # seconds for all of them: the rest of the page is worth more than the values
MOST = 8
ORDER = ["alert", "past", "moved", None]  # what stands out most, first: after a trip everything on a unit moves


async def readings(n: Neighbors, things: Iterable[str], errors: dict[str, str]) -> list[dict[str, Any]]:
    """The latest value of each reading in ``things``, those that stand out first. None without Sigint and Lattice."""
    want = list(dict.fromkeys(t for t in things if t))
    if not want or not (n.has("sigint") and n.has("lattice")):
        return []
    try:
        async with asyncio.timeout(WAIT):
            by_space: dict[str, list[str]] = {}
            for i, space in (await spaces(n, want)).items():
                by_space.setdefault(space, []).append(i)
            asks = [n.get("sigint", "/ops/things", entity=ids, namespace=space) for space, ids in by_space.items()]
            found = await asyncio.gather(*asks)
            rows = [x for got in found for t in got["things"] for x in t["readings"]]
            out = [_row(x) for x in sorted(rows, key=_order) if x.get("now") is not None]
    except TimeoutError:
        errors["sigint"] = "sigint didn't say the latest values in time"
        return []
    except NeighborError as e:
        if e.status not in (404, 409, 422):  # one that is too old, or knows no such thing
            errors["sigint"] = str(e)
        return []
    except (KeyError, TypeError, ValueError):
        return []
    return out[:MOST]


def _order(x: dict[str, Any]) -> int:
    return ORDER.index(x.get("stands")) if x.get("stands") in ORDER else len(ORDER)


def beside(state: list[dict[str, Any]], more: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Relay's last values and the readings, each value once and those in alarm first. Of one both have, Sigint's says that
    it is in alarm, and else Relay's is the newer."""

    def which(x: dict[str, Any]) -> tuple[Any, str]:
        return x.get("entity"), str(x.get("component")).replace("_", " ").lower()

    alarms = [x for x in more if x["quality"] == "bad"]
    shown = {which(x) for x in alarms}
    relay = [x for x in state if which(x) not in shown]
    shown |= {which(x) for x in relay}
    return [*alarms, *relay, *(x for x in more if which(x) not in shown)]


def _row(x: dict[str, Any]) -> dict[str, Any]:
    """A reading as :func:`conn.panels.components` has Relay's values."""
    now, unit = x["now"], str(x.get("unit") or "")
    said = f"{now:.6g}" if isinstance(now, int | float) else str(now)
    if len(words := x.get("states") or []) == 2 and now in (0, 1):  # a door is closed or open, not 0 or 1
        said, unit = str(words[int(now)]), ""
    at = datetime.fromisoformat(str(x["at"])) if x.get("at") else None
    age = max(0.0, (datetime.now(UTC) - (at if at.tzinfo else at.replace(tzinfo=UTC))).total_seconds()) if at else None
    why = {"alert": (x.get("alert") or {}).get("summary") or "an alarm is open about it", "past": "past its limit"}
    return {"entity": x.get("entity"), "name": x.get("thing"), "component": x.get("label") or x.get("role"),
            "value": said + ("" if unit in ("", "%") else " ") + unit, "quality": "bad" if x.get("stands") in why else "good",
            "why": why.get(str(x.get("stands"))), "time": x.get("at"), "age_s": age}
