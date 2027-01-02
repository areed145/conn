"""Holds in the terminal (areed145/conn#161): saying that one is at work on a thing, pausing it, and lifting either, in the
words the phone has for them. Helm decides who may, and what it refuses is shown as it says it."""

from __future__ import annotations

from .console import Row, asked_to_lift, on_hold
from .forms import Ask

SAFE = "It is not a lock: a switch on the wall still works, so isolate it first."


GOES_ON = "Alarms and pages go on as before."


def stops(name: str, inside: int | None) -> str:
    """What a hold for work on a thing stops: everything in it too, which for a site is a lot. ``inside`` is how many that
    are, None when Lattice can't say."""
    more = {0: "", 1: " or the 1 thing in it", None: " or anything in it"}.get(inside, f" or any of the {inside} things in it")
    return f"Nothing in Ops OS switches {name}{more} until"


def until(holds: list[Row], viewer: str) -> str:
    """When what holds for work stop can be switched again: after everybody who works on it is done."""
    who = dict.fromkeys(str(h.get("by")) for h in holds if h.get("for_work"))
    others = [w for w in who if w != viewer]
    if not others:
        return "you say you're done"
    return " and ".join([*(["you"] if viewer in who else []), *others]) + (" are done" if len(who) > 1 else " is done")


def scope(h: Row) -> str:
    if h.get("for_work"):
        return "This thing and its parts are"
    if h.get("site"):
        return f"Everything at {h['site']} is"
    return "Everything to this thing is" if h.get("target") else "This command is"


def first(holds: list[Row], viewer: str) -> Row | None:
    """The hold to lift: the person's own, or else the first."""
    return next((h for h in holds if h.get("by") == viewer), holds[0] if holds else None)


def work(name: str, inside: int | None = None) -> Ask:
    about = (f"This is for when your hands are on it. {stops(name, inside)} you say you're done, or someone lifts it for you. "
             f"{GOES_ON}\n"
             f"It is not for remembering something, such as a part to order: write a note for that (.).\n{SAFE}")
    does = "Hold it and its parts" if inside is None else "Hold it"
    does += f" and the {inside} thing{'s' * (inside != 1)} in it" if inside else ""
    return Ask("Are you working on it?", about, does, [("reason", "what you are doing, if you like", False)])


def pause(name: str) -> Ask:
    about = f"{name}\nNo command to it runs until someone lifts that."
    return Ask("Let nothing switch it?", about, "Pause it", [("reason", "why, if you like", False)])


def lift(h: Row, viewer: str, name: str) -> Ask:
    about = f"{name}\n{scope(h)} {on_hold(h)}"
    if not h.get("for_work"):
        return Ask("Lift this hold? A command still needs its approvals.", about, "lift",
                   [("reason", "why it is safe to go on", True)])  # fmt: skip
    if h.get("by") == viewer:
        return Ask("Are you clear of it?", about, "Lift the hold", [("reason", "anything to add, if you like", False)])
    if h.get("two_to_override"):
        first = h.get("override_asked") or {}
        if first.get("by") == viewer:
            about += "\nYou said so already. It stays on until somebody else who may lifts it too."
        elif first:
            about += f"\n{asked_to_lift(h)}. If you say so too, it comes off."
        else:
            about += "\nIt takes two people. It stays on until somebody else who may says so too."
    return Ask(f"Is nobody at it? Ask {h.get('by')} first.", about, "Lift the hold",
               [("reason", "how you know that nobody is at it", True)])  # fmt: skip


def still_on(action: str, got: object) -> bool:
    """Whether Helm kept a hold on that someone lifted: it waits for a second person."""
    return action == "lift_hold" and isinstance(got, dict) and bool(got.get("override_asked")) and not got.get("lifted_at")


def lifted(h: Row, viewer: str, got: Row) -> Row:
    """What Helm needs to lift it. For someone else's work it has to be said that this is meant."""
    if not h.get("for_work"):
        return got
    return {"reason": "I'm clear of it"} | got | ({} if h.get("by") == viewer else {"override": True})
