"""The latest readings of a thing, from Sigint, as rows beside Relay's last values. Relay has the values of a thing itself, and
the readings of a compressor or a well are on tags of their own, which Sigint finds through Lattice."""

from __future__ import annotations

import asyncio
import contextlib
import math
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
    it is in alarm, and else Relay's is the newer. Either goes by what Sigint calls it."""

    def which(x: dict[str, Any]) -> tuple[Any, str]:
        return x.get("entity"), str(x.get("role") or x.get("component")).replace("_", " ").lower()

    alarms = [x for x in more if x["quality"] == "bad"]
    shown = {which(x) for x in alarms}
    words = {which(x): {"component": x["component"], "role": x.get("role")} for x in more}  # Relay has only its code
    relay = [x | words.get(which(x), {}) for x in state if which(x) not in shown]
    shown |= {which(x) for x in relay}
    return [*alarms, *relay, *(x for x in more if which(x) not in shown)]


def _row(x: dict[str, Any]) -> dict[str, Any]:
    """A reading as :func:`conn.panels.components` has Relay's values."""
    now, unit = x["now"], str(x.get("unit") or "")
    ends = [v for lim in x.get("limits") or [] for v in (_finite(lim.get("low")), _finite(lim.get("high"))) if v is not None]
    said = number(now, min(ends, key=lambda v: abs(v - now), default=None)) if _finite(now) is not None else str(now)
    if len(words := x.get("states") or []) == 2 and now in (0, 1):  # a door is closed or open, not 0 or 1
        said, unit = str(words[int(now)]), ""
    at = datetime.fromisoformat(str(x["at"])) if x.get("at") else None
    age = max(0.0, (datetime.now(UTC) - (at if at.tzinfo else at.replace(tzinfo=UTC))).total_seconds()) if at else None
    why = {"alert": (x.get("alert") or {}).get("summary") or "an alarm is open about it", "past": "past its limit"}
    return {"entity": x.get("entity"), "name": x.get("thing"), "component": x.get("label") or x.get("role"),
            "role": x.get("role"),
            "value": said + ("" if unit in ("", "%") else " ") + unit, "quality": "bad" if x.get("stands") in why else "good",
            "why": why.get(str(x.get("stands"))), "time": x.get("at"), "age_s": age, "from": "sigint"}


def measured(case: dict[str, Any]) -> dict[str, Any] | None:
    """What was wrong when a case opened, in its alarm's own numbers as the page about it had them: ``value`` with its unit,
    ``at`` when, and the ``limit`` it was ``below`` or ``above`` ``since`` when. None for an alarm that brought no number with a
    unit: a door's 1 says little to a person."""
    data = case.get("data") or {}
    raw = data.get("reading")
    r: dict[str, Any] = raw if isinstance(raw, dict) else {}
    value, limit, unit = _finite(r.get("value")), _finite(r.get("limit")), r.get("unit")
    if value is None or not unit or not isinstance(unit, str):
        return None
    since = next((t for t in map(_time, (r.get("since"), data.get("started"), case.get("opened"))) if t), None)
    out = {"value": f"{number(value, limit)}{'' if unit == '%' else ' '}{unit}", "at": _time(r.get("at")),
           "limit": None, "side": None, "since": since}
    if limit is not None and r.get("side") in ("below", "above"):
        out |= {"limit": f"{limit:.10g}", "side": r["side"]}
    return out


def _time(v: Any) -> str | None:
    """A time as every browser reads it, or None for what is no time: any kind of message can bring one."""
    with contextlib.suppress(ValueError):
        return datetime.fromisoformat(v).isoformat() if isinstance(v, str) else None
    return None


def _finite(v: Any) -> float | None:
    if isinstance(v, bool) or not isinstance(v, int | float):
        return None
    with contextlib.suppress(OverflowError):  # a whole number too big for a float
        return float(v) if math.isfinite(v) else None
    return None


def number(v: float, beside: float | None = None) -> str:
    """A reading as a person says it, as Dispatch's pages do: 57.2 rather than 57.2000003, with more decimals when it needs them
    to stay on its own side of ``beside``, the limit it is past."""
    if v and not 1e-6 <= abs(v) < 1e12:
        return f"{v:.6g}"
    places = 1 if abs(v) >= 10 or not v else 2 - math.floor(math.log10(abs(v)))
    if beside is not None and v != beside:
        while places < 12 and (round(v, places) == beside or (round(v, places) > beside) != (v > beside)):
            places += 1
    said = f"{v:.{places}f}"
    return said.rstrip("0").rstrip(".") if "." in said else said
