"""Saving an alarm for a page, by the same steps as the terminal's (:mod:`conn.alarm_draft`, areed145/conn#203). The page keeps
its own draft and sends it along; Conn keeps nothing of it.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any
from urllib.parse import unquote

from . import alarm_draft, alarms
from .actions import act
from .errors import Refused, Unreachable
from .neighbors import NeighborError, Neighbors


def in_words(detail: Any) -> str:
    """An owner's refusal for a person: what a request got wrong is a list, a line each."""
    if isinstance(detail, list):
        return "; ".join(str(x.get("msg") if isinstance(x, dict) else x).removeprefix("Value error, ") for x in detail)
    return str(detail)


def unreadable(draft: dict[str, Any]) -> str | None:
    """Why no alarm can be made of what a page sent, or None when one can."""
    d = deepcopy(draft)
    try:
        alarm_draft.reword(d)
        alarm_draft.alarm_of(d)
        alarm_draft.rule_of(d)
    except (LookupError, TypeError, ValueError, AttributeError) as e:
        return f"this isn't a draft of an alarm: {type(e).__name__}: {e}"
    return None


async def save(n: Neighbors, viewer: str, draft: dict[str, Any], step: str, stage: str) -> dict[str, Any]:
    """One step of saving the alarm a page is making."""

    async def asked(load: Any) -> Any:
        try:
            return await load
        except NeighborError as e:
            no = (Refused if e.status else Unreachable)(str(e) if e.status is None else in_words(e.detail))
            no.status = e.status
            raise no from e

    async def call(action: str, alarm_id: str, fields: dict[str, Any]) -> Any:
        return await asked(act(n, action, viewer, alarm_id, fields))

    async def look(path: str) -> Any:
        """What an address of Conn's own API gives, without asking it over HTTP: an alarm, or the rule under its id."""
        alarm_id, _, rule = path.removeprefix("/api/alarms/").partition("/")
        return await asked((alarms.rule_of if rule else alarms.one)(n, unquote(alarm_id)))

    return await alarm_draft.saved_step(draft, step, stage, call, look)
