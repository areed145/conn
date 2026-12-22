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
    "handoff_task": ("dispatch", "/tasks/{id}/handoff"),
    "offer_handover": ("dispatch", "/handovers"),
    "accept_handover": ("dispatch", "/handovers/{id}/accept"),
    "decline_handover": ("dispatch", "/handovers/{id}/decline"),
    "withdraw_handover": ("dispatch", "/handovers/{id}/withdraw"),
    "approve_command": ("helm", "/commands/{id}/approve"),
    "reject_command": ("helm", "/commands/{id}/reject"),
    "ask": ("seer", "/ask"),
}


def body(action: str, viewer: str, fields: dict[str, Any]) -> dict[str, Any]:
    if action in ("accept_case", "accept_handover", "withdraw_handover"):
        return {"person": viewer}
    if action in ("decline_case", "decline_handover"):
        return {"by": viewer, "reason": str(fields.get("reason", ""))}
    if action == "merge_case":
        if not fields.get("into"):
            raise ValueError("merge_case needs fields.into: the case this one is part of")
        return {"by": viewer, "into": str(fields["into"])}
    if action == "claim_task":
        return {"person": viewer}
    if action == "complete_task":
        return {"by": viewer, "result": fields.get("result", {})}
    if action == "handoff_task":
        to = {k: str(fields[k]) for k in ("person", "queue", "agent") if fields.get(k)}
        if len(to) != 1:
            raise ValueError("handoff_task needs one of fields.person, fields.queue or fields.agent")
        return {"by": viewer, "note": str(fields.get("note", ""))} | to
    if action == "offer_handover":
        to = {k: str(fields[k]) for k in ("person", "role") if fields.get(k)}
        if len(to) != 1:
            raise ValueError("offer_handover needs one of fields.person or fields.role")
        return {"by": viewer, "note": fields.get("note") or {}} | to | ({"scope": fields["scope"]} if fields.get("scope") else {})
    if action in ("approve_command", "reject_command"):
        return {"by": viewer, "note": fields.get("note", "")}
    if not fields.get("question"):
        raise ValueError("ask needs fields.question")
    return {"question": fields["question"], "entities": fields.get("entities", []), "asked_by": viewer,
            "case_id": fields.get("case_id")}


async def act(n: Neighbors, action: str, viewer: str, target: str | None, fields: dict[str, Any]) -> Any:
    if action not in ACTIONS:
        raise LookupError(f"no action {action!r} (have: {', '.join(ACTIONS)})")
    neighbor, path = ACTIONS[action]
    if "{id}" in path:
        if not target:
            raise ValueError(f"{action} needs a target id")
        path = path.format(id=target)
    return await n.post(neighbor, path, body(action, viewer, fields))
