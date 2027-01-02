"""An alarm that is being made, and how it is saved (areed145/conn#119). A draft has the same fields as on the phone, and the
tests give ``static/alarms.js`` the same drafts. The steps for saving one are only here (areed145/conn#203): the terminal calls
:func:`turn_on`, and the phone sends its draft to ``POST /api/alarms/save``, which is :func:`saved_step`.

An alarm has two owners: Sigint has the alarm, and Dispatch who hears about it. So the order in which they are asked matters, and
what to do when one says no, or says nothing, after the other said yes (docs/explanation/actions.md).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import math
import re
import unicodedata
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import quote
from weakref import WeakValueDictionary

from . import alarm_words as W
from .errors import Refused, Row, Unreachable

Call = Callable[[str, str, Row], Awaitable[Any]]  # an action, the alarm's id and its fields
Look = Callable[[str], Awaitable[Any]]  # what an address of Conn's own API gives

LIMITS = ("below", "above", "on", "off")  # what one condition of several can be
FLIPS = ("on", "off")
TRENDS = ("falling", "rising")
PLACE = ("entity", "place", "where", "site", "namespace", "tag_scheme", "role_attribute", "role", "cause", "class")
TRIAL = timedelta(days=7)
LONGEST = timedelta(days=31)  # Sigint's


class Unsaved(Unreachable):
    """It may be saved in part (``unknown``), or somebody else changed it since (``moved``)."""

    unknown = True

    def __init__(self, says: str, moved: bool = False) -> None:
        super().__init__(says)
        self.moved = moved


# -- a draft, and the alarm it says --
def number(x: Any) -> float | int | None:
    """A limit as a number, or None while there is none."""
    try:
        n = float(str(x if x is not None else "").strip())
    except ValueError:
        return None
    return None if not math.isfinite(n) else int(n) if n.is_integer() else n


def limit_of(d: Row) -> Row:
    """What a reading's limit is, as Sigint takes it."""
    kind = d.get("kind")
    out: Row = {"low" if kind in ("below", "off") else "high": 0.5 if kind in FLIPS else number(d.get("limit"))}
    if d.get("lasting") and d["lasting"] != "0min":
        out["on_delay"] = d["lasting"]
    if kind in FLIPS or d.get("holds"):
        out["holds"] = True
    elif d.get("unheld"):  # somebody said so over the API, and leaving it out means the opposite
        out["holds"] = False
    return out


def words_of(x: Row) -> Row:
    """And back: the kind, the limit and how long, for the form. On and off always hold: ``holds`` is a number's."""
    low = x.get("low") is not None
    limit = x["low"] if low else x.get("high")
    flips = x.get("holds") and limit == 0.5
    kind = ("off" if low else "on") if flips else "below" if low else "above"
    unheld = {"unheld": True} if x.get("holds") is False else {}
    return {"kind": kind, "limit": limit, "holds": bool(x.get("holds")) and not flips, **unheld,
            "lasting": x.get("on_delay") or "0min"}


def joined(d: Row) -> bool:
    return bool(d.get("more"))


def lacks_limit(d: Row) -> bool:
    kind = d.get("kind")
    return not kind or (kind not in (*FLIPS, "silent") and number(d.get("limit")) is None)


def joined_of(d: Row) -> Row:
    """Several conditions as Sigint takes them: the alarm's own reading first, which is what the alert is about."""

    def at(x: Row) -> Row:
        out = {**x["watch"], "role": x.get("role"), **({} if lacks_limit(x) else limit_of(x))}
        return out | ({"stale_after": x["stale"]} if x.get("stale") else {})

    return {d.get("join") or "all": [at(d), *({"not": at(m)} if m.get("not") else at(m) for m in d["more"])]}


def more_of(c: Any, seen: list[Row] | None) -> tuple[str, list[Row]] | None:
    """The conditions of an alarm as the form has them, or None when they say more than it can show."""
    if not isinstance(c, dict):
        return None
    join = "all" if c.get("all") else "any" if c.get("any") else None
    if not join or not isinstance(c[join], list) or c.get("on_delay"):
        return None
    rows: list[Row] = []
    for i, x in enumerate(c[join]):
        if not isinstance(x, dict):
            return None
        leaf = x.get("not") or x
        s = (seen or [])[i] if i < len(seen or []) else {}
        if not isinstance(leaf, dict) or (x.get("not") and (not i or x.get("on_delay"))):
            return None
        if not leaf.get("role") or not (leaf.get("entity") or leaf.get("place")):
            return None
        none = leaf.get("low") is None and leaf.get("high") is None
        rows.append({
            "watch": {k: leaf[k] for k in ("entity", "place", "where") if k in leaf}, "role": leaf["role"],
            "name": W.bare(s.get("name") or leaf.get("entity") or leaf.get("place")), "unit": s.get("unit") or "",
            "tag": s.get("tag"), "stale": leaf.get("stale_after"), "not": bool(x.get("not")),
            **({"kind": None, "limit": "", "lasting": leaf.get("on_delay") or "0min"} if none else words_of(leaf)),
        })  # fmt: skip
    return join, rows


def alarm_of(d: Row) -> Row:
    """The draft as Sigint takes it. What an alarm already says that the form doesn't show goes back as it was."""
    was, n, kind = d.get("was"), number(d.get("limit")), d.get("kind")
    a: Row = {k: was[k] for k in PLACE if was.get(k) is not None} if was else {**d["thing"], "role": d.get("role")}
    if joined(d):
        for k in ("role", "where"):  # each condition has its own
            a.pop(k, None)
        if not a.get("entity") and not a.get("place"):
            a |= {k: d["watch"][k] for k in ("entity", "place") if d["watch"].get(k)}
        a["conditions"] = joined_of(d)
    elif was and was.get("conditions"):  # the others were taken away
        a = {k: x for k, x in a.items() if k not in ("entity", "place")} | d["watch"] | {"role": d.get("role")}
    if joined(d) or not kind:  # nobody has said which side of the limit is wrong
        pass
    elif kind == "silent":
        a["silent_after"] = d.get("lasting")
    elif kind in TRENDS:  # a draft keeps which way
        a["forecast"] = {"low" if kind == "falling" else "high": n, "horizon": d.get("lasting")}
    elif n is not None or kind in FLIPS:
        a["limit"] = limit_of(d)
    a["summary"] = (d.get("summary") or "").strip()
    a |= {k: d[k].strip() for k in ("consequence", "response") if (d.get(k) or "").strip()}
    if "severity" in d:
        a["severity"] = d["severity"]
    if d.get("within"):
        a["respond_within"] = d["within"]
    if d.get("modes"):
        a["modes"] = d["modes"]
    return a


def draft_of(got: Row, rule: Row | None) -> Row | None:
    """An alarm as a draft to change, or None when it says more than the form can show (a band, or a trend's own window)."""
    a = got["alarm"]
    limit, f, conditions = a.get("limit"), a.get("forecast"), a.get("conditions")
    d: Row = {
        "name": W.bare(got.get("name")), "site": got.get("site"), "unit": got.get("unit") or "",
        "tag": got.get("tag"), "id": got["id"],
        "version": got["version"], "stage": got.get("stage") or "on", "was": a,
        "two": bool(got.get("second_person")), "role": a.get("role"),
        "ruleVersion": rule["version"] if rule else None, "summary": a.get("summary") or "",
        "consequence": a.get("consequence") or "", "response": a.get("response") or "",
        "severity": W.level_of(a) or (None if got.get("stage") == "draft" else "major"),
        "within": a.get("respond_within") or "", "modes": W.modes_of(a),
        **(dict.fromkeys(("to", "trigger")) | {"quiet": False}),
        **({k: rule["rule"].get(k) for k in ("to", "trigger", "quiet")} if rule else {}),
    }  # fmt: skip
    if a.get("silent_after"):
        d |= {"kind": "silent", "lasting": a["silent_after"]}
    elif f:
        falls = f.get("low") is not None or ("high" not in f and "low" in f)
        way = "falling" if falls else "rising" if "high" in f else None
        limit_now = f.get("low" if falls else "high")
        d |= {"kind": way, "limit": "" if limit_now is None else limit_now, "lasting": f.get("horizon")}
    elif limit:
        d |= words_of(limit)
    if conditions:
        m = more_of(conditions, got.get("conditions"))
        if not m or len(m[1]) < 2:
            return None
        d |= {k: x for k, x in m[1][0].items() if k != "not"} | {"join": m[0], "more": m[1][1:]}
    else:
        d["watch"] = {k: a[k] for k in ("entity", "place", "where") if a.get(k) is not None}
    d["auto"] = auto_says(d)  # a text the form wrote follows a change to the limit; a person's own stays
    older = [auto_says(d | {"tag": t, "more": [m | {"tag": t} for m in d.get("more") or []]}) for t in (W.PLAIN, None)]
    if d["summary"] in [x.replace(W.name_of(d["name"], d["role"]), d["name"], 1) for x in (d["auto"], *older)] + older:
        d["auto"] = d["summary"]  # as the form wrote it before it said which reading, or that a door is open
    if d["stage"] == "draft" and d["summary"] in (d["name"], ""):
        d["auto"] = d["summary"]  # it had come no further than the name
    d["wasRule"] = rule["rule"] if rule else None
    if d["stage"] == "draft" and not conditions and (not (a.get("entity") or a.get("place")) or not a.get("role")):
        return None  # a draft that says too little to go on with
    back = alarm_of(d)
    if conditions:
        return d if _said(back["conditions"]) == _said(conditions) else None
    same = back.get("silent_after") == a.get("silent_after")
    return d if same and _said(back.get("limit")) == _said(limit) and _said(back.get("forecast")) == _said(f) else None


def _said(x: Any) -> Any:
    """What it says, without what is as good as not said."""
    if isinstance(x, list):
        return [_said(v) for v in x]
    if isinstance(x, dict):
        return {k: _said(v) for k, v in x.items() if v is not None and v is not False and v != "0min"}
    return {} if x is None else x


# What Seer made of a sentence: the fields it didn't say anything about, and those Seer chose or worded. The names on the left are
# the form's, on the right Seer's.
SEERS = {"kind": "kind", "limit": "limit", "lasting": "minutes", "modes": "modes", "consequence": "consequence",
         "response": "response", "severity": "severity", "within": "respond_minutes"}  # fmt: skip


def mark_of(d: Row, name: str) -> str:
    seer = d.get("seer") or {}
    if SEERS[name] in seer.get("missing", ()):
        return "not said"
    return "Seer's guess" if SEERS[name] in seer.get("guessed", ()) else ""


def settled(d: Row, name: str) -> None:
    """A mark goes once a person has set the field."""
    if d.get("seer") and name in SEERS:
        for k in ("missing", "guessed"):
            d["seer"][k] = [x for x in d["seer"][k] if x != SEERS[name]]


def typed(x: Any) -> str:
    """What a box says for it."""
    return "" if x is None else W.num(x).strip()


def seen_of(d: Row) -> list[Row]:
    return [{"name": x.get("name"), "unit": x.get("unit"), "tag": x.get("tag")} for x in (d, *(d.get("more") or []))]


def auto_says(d: Row) -> str:
    """The form's own text: the thing, and when it goes off."""
    if joined(d):
        return W.says_when(alarm_of(d), "", seen_of(d))
    return f"{W.name_of(d.get('name'), d.get('role'))}: {W.lower(W.says_when(alarm_of(d), d.get('unit'), None, d.get('tag')))}"


def reword(d: Row) -> None:
    """The form's own text follows the limit, until a person words it."""
    if d.get("name") and (d.get("summary") == d["auto"] if d.get("auto") else not d.get("summary")):
        said = W.says_when(alarm_of(d), "", seen_of(d))
        d["summary"] = d["auto"] = auto_says(d) if said else d["name"]


def quiet(d: Row) -> bool:
    """With nothing to do about it, it can't be loud."""
    return not (d.get("response") or "").strip() or bool(d.get("quiet"))


def rule_of(d: Row) -> Row:
    return {"trigger": d.get("trigger"), "to": d.get("to"), "quiet": quiet(d)}


def id_of(text: str, n: int = 1) -> str:
    """An id a person can read, from what the alarm says."""
    s = re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", text.lower())).strip("-")
    if len(s) > 40:
        s = s[:40] if s[40] == "-" else s[:40].rpartition("-")[0] or s[:40]
    s = s or "alarm"
    return f"{s}-{n}" if n > 1 else s


# -- saving it --
def refused(e: Unreachable) -> bool:
    return e.status is not None and 400 <= e.status < 500


def no_answer(who: str) -> Unsaved:
    return Unsaved(f"{who} didn't answer, so this may be saved only in part. Save it again: that does no harm if it was.")


def alarm_at(alarm_id: str) -> str:
    return "/api/alarms/" + quote(alarm_id, safe="")


def _same_rule(a: Row | None, b: Row | None) -> bool:
    return all(a.get(k) == b.get(k) for k in ("trigger", "to", "quiet")) if a and b else (not a) == (not b)


async def _left_rule(alarm_id: str, look: Look) -> bool:
    """Whether Dispatch still says who hears about an alarm of that name. Not known, when it can't be asked."""
    try:
        return bool((await look(alarm_at(alarm_id) + "/rule"))["rule"])
    except Unreachable:
        return False


async def turn_on(d: Row, call: Call, look: Look, stage: str = "on") -> Row:
    """Save the draft as a ``draft``, on ``trial`` or ``on``. Gives its ``id``, what Sigint ``saved``, and why who hears was
    ``lost``, for a draft that Dispatch wouldn't take it for.

    Both owners check it first, then Dispatch is told who hears, then Sigint starts watching: it is never on with the wrong people
    told. A refusal puts who hears back, also what an earlier try changed. No answer isn't a refusal: the alarm may be on, so who
    hears stays as it should be then, and the next save first finds out what came of it.

    It is two steps, :func:`check` and :func:`send`, for the phone: its own copy of the draft has the try in it before anything is
    sent, so it knows of one whose answer never reached it."""
    while True:
        lost = await check(d, call, look, stage)
        if (saved := await send(d, call, look)) is not None:
            return {"id": d["id"], "lost": lost, "saved": saved}


async def check(d: Row, call: Call, look: Look, stage: str = "on") -> str:
    """Find out what came of earlier tries, and have both owners check this one. The draft then has it as the last of its
    ``tries``, under the ``id`` it gets. Gives why who hears was lost."""
    if d.get("tries"):
        await _settle(d, call, look)
    reword(d)
    alarm, v, w, half = alarm_of(d), d.get("version"), d.get("ruleVersion"), stage == "draft"
    rule = None if half and not (d.get("to") and d.get("trigger")) else rule_of(d)
    if stage != "on":
        alarm["stage"] = stage
    if half and not alarm["summary"]:  # its text was cleared: a list still has to call it something
        alarm["summary"] = d.get("name") or ""
    if half and rule:  # it has nothing to do yet, which doesn't mean it is to be quiet
        rule["quiet"] = bool(d.get("quiet"))
    if stage == "trial":
        now = datetime.now(UTC)
        if not d.get("until") or datetime.fromisoformat(d["until"]) <= now + TRIAL - timedelta(days=1):
            d["until"] = (now + TRIAL).isoformat()  # the same for a retry
        alarm["trial_until"] = d["until"]
    lost = ""
    n = 0
    while True:
        n += 1
        alarm_id = str(d.get("id") or id_of(alarm["summary"] or d.get("name") or "", n))
        try:
            if rule:
                try:
                    said = await call("save_recipient", alarm_id, {"rule": rule, "version": w, "dry_run": True}) or {}
                    if half and any("two people" in str(x) for x in said.get("warnings") or []):  # not worth a second person yet
                        rule, lost = None, "that takes two people, so say it when you turn it on"
                except Unreachable as e:
                    if not half or e.status not in (403, 422):
                        raise
                    rule, lost = None, str(e)
            await call("save_alarm", alarm_id, {"alarm": alarm, "version": v, "dry_run": True})
            if d.get("id") or rule or n >= 20 or not await _left_rule(alarm_id, look):
                break  # else it would be told to whoever an alarm that is gone was told to
        except Unreachable as e:
            if not d.get("id") and e.status == 409 and n < 20:  # another alarm has that id
                continue
            if d.get("tries") and refused(e):
                await _said_no(d, e, v, call, look)
                return await check(d, call, look, stage)
            raise
    d |= {"id": alarm_id, "tries": [*(d.get("tries") or []), {"alarm": alarm, "rule": rule, "open": False}]}
    return lost


async def send(d: Row, call: Call, look: Look) -> Row | None:
    """Send the last try that :func:`check` left in the draft. Gives what Sigint said, or None when an earlier try had arrived
    after all, so that it has to be checked again."""
    one, v, w = d["tries"][-1], d.get("version"), d.get("ruleVersion")
    hears: Row = {}
    why = {"why": d["why"]} if d.get("why") else {}  # for an alarm that takes two people to weaken
    if one["rule"]:
        try:
            hears = said = await call("save_recipient", d["id"], {"rule": one["rule"], "version": w} | why) or {}
        except Unreachable as e:
            if refused(e):
                await _said_no(d, e, v, call, look)
                return None
            raise no_answer("Dispatch") from e
        d["ruleVersion"] = said.get("version") or w
    one["open"] = True
    try:
        saved = await call("save_alarm", d["id"], {"alarm": one["alarm"], "version": v} | why) or {}
    except Unreachable as e:
        if not refused(e):
            raise no_answer("Sigint") from e
        one["open"] = False
        await _said_no(d, e, v, call, look, ". Who hears about it still waits for somebody else" if hears.get("asked") else "")
        return None
    if saved.get("asked"):  # it waits for a second person, so the alarm that is on still goes to who heard about it
        one["open"], new = False, bool(one["rule"]) and not _same_rule(one["rule"], d.get("wasRule"))
        left = await _put_back(d, call, look)
        says = ". So does who hears about it" if hears.get("asked") else (
            ". Who hears stays as it was: change that once it is agreed" if new and not left else left)  # fmt: skip
        return dict(saved) | {"waits": f"It waits: somebody else has to agree{says}"}
    d["tries"] = None
    if hears.get("asked"):
        return dict(saved) | {"waits": "It's saved. Who hears about it stays as it was until somebody else agrees"}
    return dict(saved)


async def _said_no(d: Row, e: Unreachable, version: Any, call: Call, look: Look, also: str = "") -> None:
    """An owner refused it, for a draft that was at ``version``. Puts who hears back and tells the refusal, unless it came because
    an earlier try arrived after all: then it can be checked again."""
    left = await _put_back(d, call, look)
    if e.status == 409 and d.get("version") != version:
        return
    if left := left + also:
        both = Refused(f"{e}{left}")
        both.status = e.status
        raise both
    raise e


async def _settle(d: Row, call: Call, look: Look) -> Row | None:
    """What came of the tries so far: the versions that are there now, and as ``wasRule`` who hears about the alarm that is there.
    ``open`` is a try that Sigint didn't answer, which can still arrive. Checking it again waits for one that Sigint is at, and
    changes nothing if that one is there. A version that moved is this form's only if it holds what the form sent. Gives the rule
    that is there."""
    landed: Row | None = None
    alarm_id = str(d["id"])

    async def ask(path: str, who: str) -> Any:
        try:
            return await look(path)
        except Unreachable as e:
            if refused(e):
                raise
            raise no_answer(who) from e

    def moved() -> Unsaved:
        if d.get("version") is None and not landed:  # theirs has that name: this one gets another
            d.update({"id": None, "tries": None, "ruleVersion": None})
        return Unsaved("Someone else changed this alarm since. Look at it in the list, also at who hears, before you save again",
                       moved=True)  # fmt: skip

    async def there() -> Any:
        try:
            return (await ask(alarm_at(alarm_id), "Sigint"))["alarm"]["version"]
        except Unreachable as e:
            if e.status == 404:
                return None
            raise

    async def check(t: Row) -> Row | None:
        try:
            got = await call("save_alarm", alarm_id, {"alarm": t["alarm"], "version": d.get("version"), "dry_run": True})
        except Unreachable as e:
            if refused(e):
                return None
            raise no_answer("Sigint") from e
        return got or {}

    for t in [t for t in d["tries"] if t["open"]][::-1]:
        same = await check(t)
        if same is not None:
            if not same.get("changed"):
                landed = t
            break
    version = await there() if landed else None
    if landed:
        same = await check(landed)
        if same is None or same.get("changed"):  # changed before its version was read
            raise moved()
    elif await there() != d.get("version"):
        raise moved()
    now = (await ask(alarm_at(alarm_id) + "/rule", "Dispatch"))["rule"]
    rules, was = [t["rule"] for t in d["tries"] if t["rule"]], d.get("wasRule")
    at = now["version"] if now else None
    if at != d.get("ruleVersion"):
        if now:
            ours = any(r and _same_rule(r, now["rule"]) for r in (d.get("back") and was, *rules)) or (not was and not rules)
        else:
            ours = not was
        if not ours:
            raise moved()
    if landed:
        d.update({"version": version, "wasRule": landed["rule"] or (now["rule"] if now else None)})
        for t in d["tries"]:  # no other one can arrive: each was for the version before
            t["open"] = False
    if at != d.get("ruleVersion"):
        d["back"] = False  # it came, or can't any more
    d["ruleVersion"] = at
    return dict(now) if now else None


async def _put_back(d: Row, call: Call, look: Look) -> str:
    """After a refusal: who hears is again who heard about the alarm that is there. When that can't be known, it is left alone.
    Gives what to say about that."""
    if not d.get("tries"):
        return ""
    asked, why = "", {"why": d["why"]} if d.get("why") else {}
    try:
        now = await _settle(d, call, look)
        was = d.get("wasRule")
        if not _same_rule(now and now["rule"], was):
            d["back"] = True  # until its answer comes, what was there before can be this form's doing
            if was:
                got = await call("save_recipient", d["id"], {"rule": was, "version": d["ruleVersion"]} | why)
                d["ruleVersion"] = got.get("version") or d["ruleVersion"]
            else:
                got = await call("remove_recipient", d["id"], {"version": d["ruleVersion"]} | why)
                d["ruleVersion"] = d["ruleVersion"] if (got or {}).get("asked") else None
            d["back"] = False
            if (got or {}).get("asked"):  # it went to more people, and now takes two to go back
                asked = ". Who hears about it goes back once somebody else agrees"
        if not any(t["open"] for t in d["tries"]):
            d["tries"] = None
            if d.get("version") is None:  # nothing is left of them
                d["id"] = None
    except Unreachable as x:
        if getattr(x, "moved", False):
            return f". {x}"
        return ". Who hears about it couldn't be put back: check it before you leave"
    return asked


KEEPS = ("id", "version", "ruleVersion", "wasRule", "tries", "back", "until")  # of a draft, what saving it changes


_AT: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()  # by alarm id, while a step is at it


async def saved_step(d: Row, step: str, stage: str, call: Call, look: Look) -> Row:
    """One of the two steps for a page that keeps its own draft: Conn keeps none. Gives what the draft is to hold from now on, as
    ``draft``, whatever became of the step, and with it the outcome: of ``check`` why who hears was ``lost``, of ``send`` the
    ``id`` and what Sigint ``saved``, or that it is to be checked ``again``. ``error`` says why it wasn't done.

    One alarm's steps wait for each other. A page that lost Conn's answer can save again while Conn is still at the last one, and
    what that one puts back would be what the new one had just checked. A draft without an id has nothing to put back yet."""
    async with _AT.setdefault(str(d["id"]), asyncio.Lock()) if d.get("id") else contextlib.nullcontext():
        return await _step(d, step, stage, call, look)


async def _step(d: Row, step: str, stage: str, call: Call, look: Look) -> Row:
    got: Row = {}
    try:
        if step == "check":
            got["lost"] = await check(d, call, look, stage)
        elif (saved := await send(d, call, look)) is None:
            got["again"] = True
        else:
            got |= {"id": d["id"], "saved": saved}
    except Unreachable as e:
        got["error"] = {"message": str(e), "status": e.status, "unknown": getattr(e, "unknown", False),
                        "moved": getattr(e, "moved", False)}  # fmt: skip
    return got | {"draft": {k: d.get(k) for k in KEEPS}}


def dumps(d: Row) -> str:
    """The draft as one line, to keep."""
    return json.dumps(d, separators=(",", ":"))
