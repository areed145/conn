"""Holds in the terminal (areed145/conn#161): saying that one is at work on a thing, pausing it, and lifting either, in the
words the phone has for them. Helm decides who may, and what it refuses is shown as it says it."""

from __future__ import annotations

from .console import Row, on_hold
from .forms import Ask

SAFE = "It is not a lock: a switch on the wall still works, so isolate it first."


def scope(h: Row) -> str:
    if h.get("for_work"):
        return "This thing and its parts are"
    if h.get("site"):
        return f"Everything at {h['site']} is"
    return "Everything to this thing is" if h.get("target") else "This command is"


def first(holds: list[Row], viewer: str) -> Row | None:
    """The hold to lift: the person's own, or else the first."""
    return next((h for h in holds if h.get("by") == viewer), holds[0] if holds else None)


def work(name: str) -> Ask:
    about = f"{name}\nNothing in Ops OS switches it or its parts until you say you're done, or someone lifts it for you. {SAFE}"
    return Ask("Are you working on it?", about, "Hold it and its parts", [("reason", "what you are doing, if you like", False)])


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
    return Ask(f"Is nobody at it? Ask {h.get('by')} first.", about, "Lift the hold",
               [("reason", "how you know that nobody is at it", True)])  # fmt: skip


def lifted(h: Row, viewer: str, got: Row) -> Row:
    """What Helm needs to lift it. For someone else's work it has to be said that this is meant."""
    if not h.get("for_work"):
        return got
    return {"reason": "I'm clear of it"} | got | ({} if h.get("by") == viewer else {"override": True})
