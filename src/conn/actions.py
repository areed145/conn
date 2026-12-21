"""Actions: the few things a person can do from the console. Each is a call on the owner's own API, so Dispatch
still decides about tasks and Helm still decides about commands. Conn only forwards who is asking."""

from __future__ import annotations

from typing import Any

from .neighbors import Neighbors

# action -> (neighbor, path template); body() builds what the owner's API expects
ACTIONS: dict[str, tuple[str, str]] = {
    "accept_case": ("dispatch", "/cases/{id}/accept"),
    "decline_case": ("dispatch", "/cases/{id}/decline"),
    "merge_case": ("dispatch", "/cases/{id}/merge"),
    "claim_task": ("dispatch", "/tasks/{id}/claim"),
    "complete_task": ("dispatch", "/tasks/{id}/complete"),
    "approve_command": ("helm", "/commands/{id}/approve"),
    "reject_command": ("helm", "/commands/{id}/reject"),
    "ask": ("seer", "/ask"),
}


def body(action: str, viewer: str, fields: dict[str, Any]) -> dict[str, Any]:
    if action == "accept_case":
        return {"person": viewer}
    if action == "decline_case":
        return {"by": viewer, "reason": str(fields.get("reason", ""))}
    if action == "merge_case":
        if not fields.get("into"):
            raise ValueError("merge_case needs fields.into: the case this one is part of")
        return {"by": viewer, "into": str(fields["into"])}
    if action == "claim_task":
        return {"person": viewer}
    if action == "complete_task":
        return {"by": viewer, "result": fields.get("result", {})}
    if action in ("approve_command", "reject_command"):
        return {"by": viewer, "note": fields.get("note", "")}
    if not fields.get("question"):
        raise ValueError("ask needs fields.question")
    return {"question": fields["question"], "entities": fields.get("entities", []), "asked_by": viewer}


async def act(n: Neighbors, action: str, viewer: str, target: str | None, fields: dict[str, Any]) -> Any:
    if action not in ACTIONS:
        raise LookupError(f"no action {action!r} (have: {', '.join(ACTIONS)})")
    neighbor, path = ACTIONS[action]
    if "{id}" in path:
        if not target:
            raise ValueError(f"{action} needs a target id")
        path = path.format(id=target)
    return await n.post(neighbor, path, body(action, viewer, fields))
