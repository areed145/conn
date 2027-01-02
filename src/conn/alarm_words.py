"""What an alarm says in a person's words: when it goes off, who hears of it, and how far along it is (areed145/conn#119).

The owners' rows are fields: Sigint's alarms, Dispatch's rules and Relay's watches on the pieces. The phone's page has the same
words in ``static/alarms.js`` and ``static/standing.js``, and a test holds the two together, so a person reads one thing on both.
Sigint keeps a draft as it was sent, so nothing here may take a field for granted.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from typing import Any

from .errors import Row

UNREAD = "Sigint has it, but this console can't read it"
TIMES = {"0min": "At once"}
UNITS = {"s": "second", "m": "minute", "h": "hour", "d": "day"}


def bare(name: Any) -> str:
    return str(name or "").split("/")[-1]


def text(x: Any) -> str:
    return x if isinstance(x, str) else ""


def upper(s: str) -> str:
    return s[:1].upper() + s[1:]


def lower(s: str) -> str:
    return s[:1].lower() + s[1:]


def num(x: Any) -> str:
    """A number as a person typed it."""
    return str(int(x)) if isinstance(x, float) and x.is_integer() else str(x)


def lasts(s: Any) -> str:
    """A time as a person says it: ``1D`` is "1 day"."""
    if s in TIMES:
        return TIMES[s]
    m = re.fullmatch(r"(\d+)\s*(s|min|m|h|d)", str(s or ""), re.I)
    return f"{m[1]} {UNITS[m[2][0].lower()]}{'' if m[1] == '1' else 's'}" if m else str(s or "")


def role_says(role: Any) -> str:
    """ "kitchen_lights" is "Kitchen lights"."""
    return upper(str(role or "").replace("_", " "))


def wordy(name: Any) -> str:
    return role_says(str(name or "").replace("-", " "))


def name_of(name: Any, role: Any) -> str:
    """The thing, and which of its readings when its name doesn't say."""

    def words(s: Any) -> list[str]:
        return [w for w in re.split(r"[^a-z0-9]+", str(s or "").lower()) if w]

    has = words(name)
    return str(name) if all(w in has for w in words(role)) else f"{name} {role_says(role).lower()}"


# -- a reading that is on or off --
PLAIN = "-"  # in place of a tag: as every alarm said it before each had its own words
LOCKS = ("locked", "unlocked")
OPENS = ("door", "window", "garage_door", "opening", "cover")


def states_of(role: Any, tag: Any = None) -> tuple[str, ...]:
    """What it is called when it reads 1, and when it reads 0, by its class and by what kind of thing its tag names. A lock of its
    own (``lock.front``) reads 1 when it is locked, and a sensor of the class ``lock`` (``binary_sensor.front``) when it is
    unlocked. Which of them it is isn't guessed at."""
    if tag == PLAIN:
        return "on or open", "off or shut"
    said, kind = str(role or ""), str(tag or "").rpartition("/")[2].partition(".")[0]
    if kind == "lock":
        return LOCKS
    if said == "lock":
        return LOCKS[::-1] if kind == "binary_sensor" else ("on", "off")
    if said in OPENS or kind == "cover":
        return "open", "shut"
    return ("on", "off") if kind in ("switch", "light", "fan", "input_boolean") else ("on or open", "off or shut")


# -- when it goes off --
def kids_of(c: Any) -> list[Any] | None:
    """What a join joins, or None for a condition on a reading."""
    if not isinstance(c, dict):
        return []
    if "all" in c or "any" in c:
        return next((x for x in (c.get("all"), c.get("any")) if isinstance(x, list)), [])
    return None


def _for(c: Row) -> str:
    return f", for {lasts(c['on_delay'])}" if c.get("on_delay") and c["on_delay"] != "0min" else ""


def says_joined(c: Any, seen: Sequence[Row] | None = None) -> str:
    """Several conditions. ``seen`` has the name and unit of each, in order."""
    left = iter(seen or [])

    def say(c: Any, top: bool = False) -> str:
        kids = kids_of(c)
        if kids is not None and not kids:
            return "(unfinished)"
        if c.get("not"):
            return f"not ({say(c['not'])}){_for(c)}"
        if kids:
            nots = [k for i, k in enumerate(kids) if i and isinstance(k, dict) and k.get("not") and not k.get("on_delay")
                    and kids_of(k["not"]) is None] if top and c.get("all") else []  # fmt: skip
            if nots and all(any(k is n for n in nots) for k in kids[-len(nots) :]):  # "a and b, unless c or d"
                first = say({"all": kids[: -len(nots)]}, True)
                return f"{first}, unless {' or '.join(say(k['not']) for k in nots)}{_for(c)}"
            said = (" and " if c.get("all") else " or ").join(say(k) for k in kids) + _for(c)
            return said if top or len(kids) < 2 else f"({said})"
        s = next(left, None) or {}
        entity = c.get("entity")
        ident = str(entity or "").startswith("lt-") and c.get("role")
        name = bare(s.get("name") or ident or entity or c.get("place") or c.get("role") or "something")
        return f"{name} {lower(says_when({'limit': c}, s.get('unit'), None, s.get('tag'))) or '(no limit yet)'}"

    return upper(say(c, True))


def says_when(a: Row, unit: Any = "", seen: Sequence[Row] | None = None, tag: Any = None) -> str:
    """When an alarm goes off, on the reading ``tag``. Empty for a draft that hasn't come to that."""
    if a.get("conditions"):
        return says_joined(a["conditions"], seen)
    u, limit, f = f" {unit}" if unit else "", a.get("limit"), a.get("forecast")
    if a.get("silent_after"):
        return f"No reading for {lasts(a['silent_after'])}"
    if f:
        ends = [num(f[k]) for k in ("low", "high") if f.get(k) is not None]
        return f"On course to pass {' or '.join(ends)}{u} within {lasts(f.get('horizon'))}" if ends else ""
    if not limit:
        return ""
    low, high, delay = limit.get("low"), limit.get("high"), limit.get("on_delay")
    long = f" for {lasts(delay)}" if delay and delay != "0min" else ""
    if limit.get("holds") and 0.5 in (low, high):
        on, off = states_of(a.get("role") or limit.get("role"), tag)
        return upper(on if high == 0.5 else off) + long
    sides = [f"{word} {num(x)}{u}" for word, x in (("below", low), ("above", high)) if x is not None]
    return upper(" or ".join(sides)) + long


def readable(f: Callable[[], str], otherwise: str = UNREAD) -> str:
    """What it says, or that nobody can read it: one odd alarm hides no other."""
    try:
        return str(f())
    except (TypeError, ValueError, KeyError, AttributeError, IndexError):
        return otherwise


# -- the alarms people made --
def modes_of(a: Row) -> list[str]:
    """The operating modes it applies in, none for all of them."""
    got = a.get("modes")
    return [m for m in got if m and isinstance(m, str)] if isinstance(got, list) else []


def titled(g: Row) -> str:
    a = g["alarm"]
    return text(a.get("summary")) or f"Unfinished: {bare(g.get('name') or text(a.get('role')) or g['id'])}"


def says_who(rule: Row | None) -> str:
    if not rule:
        return "Whoever the site's alarms go to"
    r = rule["rule"]
    return f"{'One quiet page to' if r.get('quiet') else 'Pages'} {r.get('to')}"


def partly(g: Row) -> bool:
    """One of its things is gone from Lattice, and Sigint judges it on the rest."""
    return g.get("status") == "review" and any(c.get("true") is not None for c in g.get("conditions") or [])


def going(asset: Any, monitor: Any, now: Sequence[Row]) -> str:
    """Whether it is going off, by Sigint's open alerts. An alarm on its own has an asset for itself, and no ``monitor``
    here. Of a site that is silent, nobody knows if it still is."""
    mine = [x for x in now if asset and x["asset"] == asset and monitor in (None, x["monitor"])]
    return "" if not mine else "going off, no news" if all(x["stale"] for x in mine) else "going off"


def says_stage(g: Row) -> str:
    """How far along it is, when it isn't simply on."""
    status = g.get("status")
    if g.get("stage") == "draft":
        return "draft"
    if g.get("stage") == "trial":
        if status != "active":
            return f"trial {'paused' if status == 'paused' else 'not watching'}"
        return "trial over" if g.get("over") else "on trial"
    if status == "active":
        if g.get("unsure"):
            return "can't tell"
        return f"held back ({text(g['suppressed'].get('mode'))})" if g.get("suppressed") else ""
    return "paused" if status == "paused" else "partly watching" if partly(g) else "not watching"


def says_silent(g: Row) -> list[tuple[str, Any]]:
    """The things that keep it from telling, each with when it last said something."""
    rows = [c for c in g.get("conditions") or [] if c.get("met") is None]
    return [(bare(c.get("name") or c.get("entity") or c.get("place")), c.get("at")) for c in rows]


# -- the alarms a site came with --
def shape_of(g: Row, settings: Row | None = None) -> Row:
    """A site alarm as one a person made has it."""
    said = {k: x for k, x in (settings or g["settings"]).items() if k != "summary"}
    kind = str(g.get("monitor")).split(":")[0]
    if kind == "silent":
        return {"silent_after": said.get("silent_after")}
    if kind == "conditions":
        return {"conditions": g.get("conditions")}
    return {"forecast": said} if kind == "forecast" else {"role": g.get("role"), "limit": said | {"holds": g.get("holds")}}


def says_site(g: Row, settings: Row | None = None) -> str:
    return readable(lambda: says_when(shape_of(g, settings), g.get("unit"), g.get("readings"), g.get("tag")))


def site_title(g: Row) -> str:
    """One that nobody worded is named by when it goes off too: a thing can have one for its limit and one for its silence."""
    if said := text(g["settings"].get("summary")):
        return said
    when = says_site(g)
    return f"{name_of(bare(g.get('name')), g.get('role'))}: {when if g.get('conditions') or when == UNREAD else lower(when)}"


def level_of(a: Row) -> str | None:
    """How bad it is if nobody acts: an alarm's ``consequence_level``, which was called ``severity`` (areed145/relay#403)."""
    return a.get("consequence_level") or a.get("severity")


TAGS = {"off": "Off", "quiet": "Without a sound", "looser": "Looser than the site has it"}


def rule_tag(r: Row) -> Row:
    """The tag of a rule of Dispatch's, which doesn't say how: it is off, or pages without a sound."""
    return dict(r["weakened"]) | {"how": "quiet" if r.get("on") else "off"}


def says_tag(w: Row, clock: Callable[[Any], str]) -> str:
    """The tag on an alarm that takes two people and is off or looser: who did it, who agreed, when, until when and why."""
    agreed = w.get("agreed_by") or []
    return ". ".join(x for x in (
        (TAGS.get(str(w.get("how")), TAGS["looser"])) + (f" by {w['by']}" if w.get("by") else "")
        + (f", agreed by {' and '.join(agreed)}" if agreed else ""),
        f"Since {clock(w['at'])}" + (f", until {clock(w['until'])}" if w.get("until") else "") if w.get("at") else "",
        str(w.get("why") or "")) if x)  # fmt: skip


def watching(g: Row) -> str:
    if g.get("second_person") and g.get("weakened"):
        return "off" if not g.get("on") else "looser"
    return "off" if not g.get("on") else {"paused": "paused", "review": "not watching"}.get(str(g.get("status")), "")


# -- who hears, through Dispatch's rules --
def _all(xs: Iterable[bool | None]) -> bool | None:
    got = list(xs)
    return False if False in got else None if None in got else True


def fits(pattern: str, subject: Sequence[str | None]) -> bool | None:
    """Whether a subject pattern takes a subject; None when that rests on a part nobody knows yet."""
    p = pattern.split(".")
    if len(subject) < len(p) if p[-1] == ">" else len(subject) != len(p):
        return False
    return _all(True if x in ("*", ">") else None if subject[i] is None else x == subject[i] for i, x in enumerate(p))


def hears(g: Row, r: Row) -> bool | None:
    """Whether an alert of this alarm starts a rule. None when the rule asks for what only the alert itself will say."""
    keys = ("class", "record", "asset", "monitor", "priority", "entity", "cause", "consequence", "response")
    said = {"kind": "sigint.alert.opened", "service": "sigint"} | {f"data.{k}": g[k] for k in keys if k in g}
    if g.get("site"):
        said["site"] = g["site"]

    def wants(when: Row) -> bool | None:
        return _all(said[k] in (x if isinstance(x, list) else [x]) if k in said else None for k, x in when.items())

    whens = r.get("when") or []
    subject = ["sigint", g.get("site") or None, "alert", "opened"]
    each = [_all((fits(m, subject), wants((whens[i] if i < len(whens) else None) or {}))) for i, m in enumerate(r["match"])]
    return True if True in each else None if None in each else False


def starts_for(r: Row, g: Row | None = None) -> Row:
    """What a trigger starts for an alarm: the alarm's own process, or the one for every alarm without its own."""
    own: Row | None = (r.get("alarms") or {}).get(g.get("record")) if g else None
    return own or r


def says_hearing(r: Row, g: Row | None = None) -> str:
    if r.get("kind") == "trigger":
        s = starts_for(r, g)
        to = f"Opens a case for {s.get('person') or s.get('to') or 'whoever its process says'}"
        roles = list(dict.fromkeys(str(a.get("to")) for a in r.get("areas") or []))
        return f"{to}, or whoever has the area it is in ({', '.join(roles)})" if roles else to
    return f"{'One quiet page to' if r.get('quiet') else 'Pages'} {r.get('to') or 'whoever has the case'}"


def says_heard(g: Row, rules: list[Row]) -> str:
    """Who hears of a site's alarm."""
    sure = [r for r in rules if hears(g, r)]
    maybe = [r for r in rules if r.get("on") and hears(g, r) is None]
    on = [r for r in sure if r.get("on")]
    may = f"It may reach people through {', '.join(wordy(r['name']) for r in maybe)}" if maybe else ""
    if on:
        return ". ".join([says_hearing(r, g) for r in on] + ([f"{may} too"] if may else []))
    return may or ("Nobody: what tells people about it is off" if sure else "Kept, and nobody is told")


def says_held(g: Row) -> str:
    """Whose mode holds an alarm back: the site's, or that of one thing, such as a well in workover."""
    held = g["suppressed"]
    return f"{text(held.get('of')) or text(g.get('site'))} is in mode {text(held.get('mode'))}"


def says_title(r: Row) -> str:
    """What a rule's page says, with a gap for each thing that the event fills in."""
    said = re.sub(r"\{[^{}]*\}", "…", text(r.get("title")))
    return f"“{said}”" if re.search(r"[^…\s]", said) else ""


def filled(template: Any) -> str:
    """A text of a rule with the name of each thing that the event fills in: "(action) on (target)"."""
    return re.sub(r"\{[^{}]*?(\w+)\W*\}", lambda m: f"({wordy(m[1]).lower()})", text(template))


def says_fields(when: Row) -> str:
    """The fields an event must have."""
    return ", ".join(
        f"{k.removeprefix('data.')} is {' or '.join(map(str, x if isinstance(x, list) else [x]))}" for k, x in when.items()
    )


# -- Relay's watches on the pieces --
def waits(s: float) -> str:
    n, unit = (s, "second") if s < 60 else (s / 60, "minute") if s < 3600 or s % 3600 and s < 5400 else (s / 3600, "hour")
    said = num(round(n, 1))
    return f"{said} {unit}{'' if said == '1' else 's'}"


def says_piece(p: Row, settings: Row | None = None) -> str:
    silent = str(p.get("title")).startswith("Nothing is heard")
    return f"{'Silent' if silent else 'Not working'} for {waits((settings or p)['after_s'])}"


def says_piece_heard(p: Row, rules: list[Row]) -> str:
    """Relay pages by itself for what no case can be opened about, and one of Dispatch's triggers does the rest."""
    if p.get("to"):
        return f"Relay at {p['site']} pages {', '.join(p['to'])} itself"
    through = [r for r in rules if any(fits(m, ["relay", p.get("site"), "piece", "stopped"]) for m in r["match"])]
    if on := [r for r in through if r.get("on")]:
        return ". ".join(says_hearing(r) for r in on)
    return "Nobody: what tells people about it is off" if through else "Nobody: Dispatch has no trigger for it"
