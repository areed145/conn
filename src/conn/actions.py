"""Actions: the few things a person can do from the console. Each is a call on the owner's own API, so Dispatch
still decides about tasks and Helm still decides about commands. Conn only forwards who is asking."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from .alarms import PATIENCE
from .neighbors import REFUSALS, NeighborError, Neighbors
from .reach import PATIENCE as REACH_PATIENCE

DRAFTING = 150.0  # seconds: Seer asks its model twice, and a local one is slow

# action -> (neighbor, path template); body() builds what the owner's API expects
ACTIONS: dict[str, tuple[str, str]] = {
    "accept_case": ("dispatch", "/cases/{id}/accept"),
    "decline_case": ("dispatch", "/cases/{id}/decline"),
    "merge_case": ("dispatch", "/cases/{id}/merge"),
    "close_anyway": ("dispatch", "/cases/{id}"),
    "shelve_case": ("dispatch", "/cases/{id}/shelve"),
    "defer_case": ("dispatch", "/cases/{id}/defer"),
    "resume_case": ("dispatch", "/cases/{id}/resume"),
    "shelve_alarm": ("dispatch", "/shelved"),
    "return_alarm": ("dispatch", "/shelved/{id}/return"),
    "write_note": ("dispatch", "/notes"),  # on the shift or a thing, or with a target on that case
    "remind_note": ("dispatch", "/notes/{id}/remind"),
    "finish_note": ("dispatch", "/notes/{id}/done"),
    "start_visit": ("dispatch", "/visits"),
    "check_in": ("dispatch", "/visits/{id}/check-in"),
    "end_visit": ("dispatch", "/visits/{id}/end"),
    "decide_case": ("dispatch", "/cases/{id}/decisions"),
    "write_retrospective": ("dispatch", "/cases/{id}/retrospective"),
    "skip_retrospective": ("dispatch", "/cases/{id}/retrospective/skip"),
    "change_retrospective_rule": ("dispatch", "/api/retrospective-rule"),
    "restore_retrospective_rule": ("dispatch", "/api/retrospective-rule"),
    "claim_task": ("dispatch", "/tasks/{id}/claim"),
    "complete_task": ("dispatch", "/tasks/{id}/complete"),
    "handoff_task": ("dispatch", "/tasks/{id}/handoff"),
    "offer_handover": ("dispatch", "/handovers"),
    "accept_handover": ("dispatch", "/handovers/{id}/accept"),
    "decline_handover": ("dispatch", "/handovers/{id}/decline"),
    "withdraw_handover": ("dispatch", "/handovers/{id}/withdraw"),
    "request_command": ("helm", "/commands"),
    "approve_command": ("helm", "/commands/{id}/approve"),
    "reject_command": ("helm", "/commands/{id}/reject"),
    "cancel_command": ("helm", "/commands/{id}/cancel"),
    "hold": ("helm", "/holds"),
    "lift_hold": ("helm", "/holds/{id}/lift"),
    "ask": ("seer", "/ask"),
    "draft_alarm": ("seer", "/drafts/alarm"),
    "draft_process": ("seer", "/drafts/process"),
    "accept_lesson": ("seer", "/drafts/lessons/{id}/accept"),
    "decline_lesson": ("seer", "/drafts/lessons/{id}/decline"),
    "accept_knowledge": ("seer", "/drafts/knowledge/{id}/accept"),
    "decline_knowledge": ("seer", "/drafts/knowledge/{id}/decline"),
    "confirm_statement": ("seer", "/knowledge/{id}/statements/{statement}/confirm"),
    "save_alarm": ("sigint", "/ops/alarms/{id}"),
    "remove_alarm": ("sigint", "/ops/alarms/{id}"),
    "save_recipient": ("dispatch", "/api/recipients/{id}"),
    "remove_recipient": ("dispatch", "/api/recipients/{id}"),
    "change_alarm": ("sigint", "/ops/site-alarms/{id}"),
    "restore_alarm": ("sigint", "/ops/site-alarms/{id}"),
    "agree_change": ("sigint", "/ops/waiting-changes/{id}/agree"),
    "turn_down_change": ("sigint", "/ops/waiting-changes/{id}/turn-down"),
    "answer_limit": ("sigint", "/ops/document-limits/{id}/answer"),
    "change_rule": ("dispatch", "/api/standing-rules/{id}"),
    "restore_rule": ("dispatch", "/api/standing-rules/{id}"),
    "change_piece": ("relay", "/api/pieces/{id}"),
    "restore_piece": ("relay", "/api/pieces/{id}"),
    "save_process": ("dispatch", "/api/processes/{id}"),
    "restore_process": ("dispatch", "/api/processes/{id}"),
    "end_on_call": ("dispatch", "/api/on-call/overrides/{id}"),
    "save_reach": ("relay", "/api/reach/{id}"),
    "clear_reach": ("relay", "/api/reach/{id}"),
    "test_reach": ("relay", "/api/reach/{id}/test"),
    "confirm_reach": ("relay", "/api/reach/{id}/arrived"),
}
# The changes that wait for a second person.
CHANGES = {"sigint": "/ops/waiting-changes", "dispatch": "/waiting-changes", "helm": "/waiting-changes"}
# What one person may not be able to do alone. The owner needs why, and for a while until when. ``override`` ends what
# somebody else asked for, who is told.
TWO = ("change_rule", "restore_rule", "restore_alarm", "save_alarm", "remove_alarm", "save_recipient", "remove_recipient",
       "save_process", "restore_process", "resume_case", "return_alarm")  # fmt: skip
OWN = ("save_reach", "clear_reach", "test_reach", "confirm_reach")  # on the viewer, whatever the target: nobody changes another's
# What an owner keeps under an id is put there or taken away; everything else is a POST. Both name the version they change.
METHODS = {"save_alarm": "PUT", "remove_alarm": "DELETE", "save_recipient": "PUT", "remove_recipient": "DELETE",
           "save_process": "PUT", "restore_process": "DELETE", "save_reach": "PUT", "clear_reach": "DELETE",
           "change_alarm": "PUT", "restore_alarm": "DELETE", "change_rule": "PUT", "restore_rule": "DELETE",
           "change_piece": "PUT", "restore_piece": "DELETE",
           "change_retrospective_rule": "PUT", "restore_retrospective_rule": "DELETE"}
# Dispatch passes an answer about another site's case on to that site, and waits 10 seconds for it. Giving up sooner would lose
# what it says then: that the answer may or may not have been done. The terminal console waits 20.
PASSED_ON = 16.0
# What a hold is on, and Helm's name for it.
HOLDS = {"command": "command_id", "thing": "target", "site": "site"}
# The field that has what to keep.
KEPT = {"save_alarm": "alarm", "save_recipient": "rule", "save_process": "process", "save_reach": "reach",
        "change_alarm": "change", "change_rule": "change", "change_piece": "change",
        "change_retrospective_rule": "rule"}
BESIDE = ("why", "until", "override")


def checked(fields: dict[str, Any]) -> dict[str, Any]:
    """The checks the viewer says they made before equipment is started again, by id. Only Helm knows whether those are all."""
    if fields.get("checked") is None:
        return {}
    if not isinstance(ids := fields["checked"], list) or not all(isinstance(i, str) for i in ids):
        raise ValueError("fields.checked is a list of the checks that were made, by id")
    return {"checked": ids}


def body(action: str, viewer: str, fields: dict[str, Any]) -> dict[str, Any]:
    if action in ("accept_case", "accept_handover", "withdraw_handover", "resume_case", "return_alarm",
                  "finish_note"):
        return {"person": viewer} | (_two(fields) if action in TWO else {})
    if action in ("decline_case", "decline_handover", "skip_retrospective"):
        return {"by": viewer, "reason": str(fields.get("reason", ""))}
    if action in ("shelve_case", "shelve_alarm", "defer_case"):
        end = "due" if action == "defer_case" else "until"
        if missing := [x for x in (end, "reason") if not str(fields.get(x) or "").strip()]:
            raise ValueError(f"{action} needs fields.{' and fields.'.join(missing)}")
        more = {"defer_case": ("limits",), "shelve_alarm": ("entity", "site", "title", "entity_name", "put_off")}.get(action, ())
        return {"by": viewer, end: fields[end], "reason": str(fields["reason"])} | {k: fields[k] for k in more if fields.get(k)}
    if action == "close_anyway":
        if not str(fields.get("reason") or "").strip():
            raise ValueError("close_anyway needs fields.reason: why the case closes before everything is back")
        return {"actor": viewer, "close": "closed", "close_anyway": str(fields["reason"])}
    if action == "write_note":
        if not str(fields.get("text") or "").strip():
            raise ValueError("write_note needs fields.text: what the viewer noticed")
        about = {k: fields[k] for k in ("entity", "entity_name") if fields.get(k)}  # a thing that has no case
        return {"by": viewer, "text": str(fields["text"]), "remind": fields.get("remind") or None} | about
    if action == "remind_note":
        return {"by": viewer, "remind": fields.get("remind") or None}
    if action == "start_visit":
        if not fields.get("until"):
            raise ValueError("start_visit needs fields.until: when they mean to be out")
        return {"by": viewer} | {k: fields[k] for k in ("until", "person", "site", "every", "note") if fields.get(k)}
    if action == "check_in":
        return {"by": viewer} | ({"until": fields["until"]} if fields.get("until") else {})
    if action == "end_visit":
        return {"by": viewer}
    if action in ("agree_change", "turn_down_change"):  # its owner says who may, and when a no needs its reason
        return {"by": viewer, "why": str(fields.get("why") or "")}
    if action == "merge_case":
        if not fields.get("into"):
            raise ValueError("merge_case needs fields.into: the case this one is part of")
        return {"by": viewer, "into": str(fields["into"])}
    if action == "claim_task":
        return {"person": viewer}
    if action == "complete_task":
        made = {"decision": fields["decision"]} if fields.get("decision") else {}
        made |= {"stay_closed": str(fields["stay_closed"])} if fields.get("stay_closed") else {}
        made |= {"close_anyway": str(fields["close_anyway"])} if fields.get("close_anyway") else {}
        return {"by": viewer, "result": fields.get("result", {})} | made
    if action == "decide_case":
        if not str(fields.get("decided") or "").strip():
            raise ValueError("decide_case needs fields.decided: what was decided")
        return {"by": viewer} | {k: fields[k] for k in ("decided", "why", "options", "evidence") if fields.get(k)}
    if action == "write_retrospective":
        if not str(fields.get("lesson") or "").strip():
            raise ValueError("write_retrospective needs fields.lesson: what to do or check first the next time")
        return {"by": viewer} | {k: fields[k] for k in ("lesson", "why", "follow_ups") if fields.get(k)}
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
    if action == "reject_command" and not str(fields.get("note") or "").strip():
        raise ValueError("reject_command needs fields.note: why it shouldn't run")
    if action in ("approve_command", "reject_command", "cancel_command"):
        return {"by": viewer, "note": fields.get("note", "")} | (checked(fields) if action == "approve_command" else {})
    if action == "lift_hold":
        if not str(fields.get("reason") or "").strip():
            raise ValueError("lift_hold needs fields.reason: why it is safe to go on")
        return {"by": viewer, "reason": str(fields["reason"])} | ({"override": True} if fields.get("override") is True else {})
    if action == "test_reach":
        if not fields.get("channel") or not fields.get("address"):
            raise ValueError("test_reach needs fields.channel and fields.address: one of the viewer's ways")
        return {"by": viewer, "channel": str(fields["channel"]), "address": str(fields["address"])}
    if action == "confirm_reach":
        if not fields.get("test"):
            raise ValueError("confirm_reach needs fields.test: the test page's id")
        return {"by": viewer, "test": str(fields["test"])}
    if action == "answer_limit":
        if not isinstance(fields.get("take"), bool) or fields.get("value") is None:
            raise ValueError("answer_limit needs fields.take, true or false, and fields.value: the limit that the viewer saw")
        return {k: fields[k] for k in ("take", "value", "alarm", "why") if fields.get(k) is not None}
    if action == "draft_alarm":
        if not str(fields.get("text") or "").strip():
            raise ValueError("draft_alarm needs fields.text: what the alarm is for")
        return {"text": str(fields["text"])}
    if action == "draft_process":
        if not str(fields.get("text") or "").strip():
            raise ValueError("draft_process needs fields.text: what should change")
        return {"text": str(fields["text"])}
    if action == "accept_lesson":
        return {"by": viewer} | {k: str(fields[k]) for k in ("title", "body") if str(fields.get(k) or "").strip()}
    if action == "accept_knowledge":
        return {"by": viewer} | {k: fields[k] for k in ("words", "without") if fields.get(k)}
    if action == "confirm_statement":
        return {"by": viewer}
    if action in ("decline_lesson", "decline_knowledge"):
        return {"by": viewer, "why": str(fields.get("why") or "")}
    if not fields.get("question"):
        raise ValueError("ask needs fields.question")
    return {
        "question": fields["question"],
        "entities": fields.get("entities", []),
        "asked_by": viewer,
        "case_id": fields.get("case_id"),
    }


def _two(given: dict[str, Any]) -> dict[str, Any]:
    """What goes along with something that can take two people. An owner that has no list of those takes no notice."""
    out: dict[str, Any] = {k: str(given[k]) for k in ("why", "until") if given.get(k)}
    return out | ({"override": True} if given.get("override") is True else {})


async def of_case(n: Neighbors, case_id: Any) -> dict[str, str]:
    """What ties a command to the case it was asked for: the case, and the correlation its other messages carry. A case that
    Dispatch doesn't know is refused. When Dispatch doesn't answer, the command still names its case."""
    if not case_id:
        return {}
    said = {"case_id": str(case_id)}
    try:
        case = await n.get("dispatch", f"/cases/{quote(str(case_id), safe='')}")
    except NeighborError as e:
        if e.status in REFUSALS:
            raise
        return said
    return said | ({"correlation": str(case["correlation"])} if case.get("correlation") else {})


async def act(n: Neighbors, action: str, viewer: str, target: str | None, fields: dict[str, Any]) -> Any:
    if action not in ACTIONS:
        raise LookupError(f"no action {action!r} (have: {', '.join(ACTIONS)})")
    neighbor, path = ACTIONS[action]
    if action in ("agree_change", "turn_down_change"):  # each owner decides about its own
        neighbor = str(fields.get("owner") or neighbor)
        if neighbor not in CHANGES:
            raise ValueError(f"fields.owner is {', '.join(CHANGES)}: whose change it is")
        path = path.replace(CHANGES["sigint"], CHANGES[neighbor])
    if action in OWN:
        target = viewer
    if "{id}" in path:
        if not target:
            raise ValueError(f"{action} needs a target id")
        if action == "confirm_statement" and not fields.get("statement"):
            raise ValueError("confirm_statement needs fields.statement: the id of the one that still holds")
        path = path.format(id=quote(target, safe=""), statement=quote(str(fields.get("statement") or ""), safe=""))
    if action == "end_on_call":
        return await n.call(neighbor, "DELETE", path, params={"by": viewer})
    if action in METHODS:
        query = {k: fields[k] for k in ("version", "dry_run", "draft") if fields.get(k) is not None}
        query["by"] = viewer
        kept = KEPT.get(action)
        if kept and not isinstance(fields.get(kept), dict):
            raise ValueError(f"{action} needs fields.{kept}")
        if action == "change_rule":  # a form sends these with the change, as it does for an alarm
            change = dict(fields["change"])
            fields = fields | {k: change.pop(k) for k in BESIDE if k in change} | {"change": change}
        if action in TWO:
            query |= _two(fields)
        if not kept and "version" not in query:
            raise ValueError(f"{action} needs fields.version: the one to take away")
        more: dict[str, Any] = {"json": fields[kept]} if kept else {}
        if neighbor == "sigint":  # giving up before it answers would leave a person not knowing whether the alarm is on
            more["timeout"] = PATIENCE
        return await n.call(neighbor, METHODS[action], path, params=query, **more)
    if action in ("agree_change", "turn_down_change"):  # the change is made then, so it can take as long as one
        return await n.call(neighbor, "POST", path, json=body(action, viewer, fields), timeout=PATIENCE)
    if action == "answer_limit":  # it reads Dossier, and may save an alarm
        sent = body(action, viewer, fields)
        return await n.call(neighbor, "POST", path, params={"by": viewer}, json=sent, timeout=PATIENCE)
    if action == "test_reach":
        return await n.call(neighbor, "POST", path, json=body(action, viewer, fields), timeout=REACH_PATIENCE)
    if action == "draft_alarm":
        return await n.call(neighbor, "POST", path, json=body(action, viewer, fields), timeout=DRAFTING)
    if action == "shelve_alarm":
        if not target:
            raise ValueError("shelve_alarm needs a target: the alarm's name")
        return await n.post(neighbor, path, {"alarm": target} | body(action, viewer, fields))
    if action == "start_visit":
        if not target:
            raise ValueError("start_visit needs a target: the place, by its id in Lattice")
        return await n.post(neighbor, path, {"place": target} | body(action, viewer, fields))
    if action == "request_command":
        if not target or not fields.get("action"):
            raise ValueError("request_command needs a target, the Lattice id of a thing, and fields.action: what to do to it")
        if not isinstance(params := fields.get("params") or {}, dict):
            raise ValueError("fields.params is a map of names to values")
        return await n.post(neighbor, path, {"target": target, "action": str(fields["action"]), "params": params,
                                             "requested_by": viewer, "reason": str(fields.get("reason") or "")}
                            | ({"key": str(fields["key"])} if fields.get("key") else {}) | checked(fields)
                            | await of_case(n, fields.get("case_id")))
    if action == "hold":
        scope = HOLDS.get(str(fields.get("on") or "command"))
        if scope is None or not target:
            raise ValueError("hold needs a target, and fields.on: command, thing or site")
        if not (for_work := fields.get("for_work") is True):
            return await n.post(neighbor, path, {scope: target, "by": viewer, "reason": str(fields.get("reason") or "")})
        if scope != "target":
            raise ValueError("a hold for work is on a thing: fields.on is thing")
        placed = await n.post(neighbor, path, {scope: target, "for_work": for_work, "by": viewer,
                                               "reason": str(fields.get("reason") or "")})
        if not (isinstance(placed, dict) and placed.get("for_work")):  # an older Helm leaves out what it doesn't know
            raise ValueError("This Helm is too old to hold the parts of a thing. It paused this thing alone, so its parts can "
                             "still run, and someone else can lift it")
        return placed
    if action == "draft_process":
        if not target:
            raise ValueError("draft_process needs a target: the process's name")
        sent = {"process": target} | body(action, viewer, fields)
        return await n.call(neighbor, "POST", path, json=sent, timeout=DRAFTING)
    if action == "write_note" and target:
        path = f"/cases/{quote(target, safe='')}/notes"
    if action == "close_anyway":  # a change to the case, so not a POST; it names no version
        return await n.call(neighbor, "PATCH", path, json=body(action, viewer, fields), timeout=PASSED_ON)
    if neighbor == "dispatch" and path.startswith(("/cases/", "/tasks/", "/shelved/", "/notes/")):
        return await n.call(neighbor, "POST", path, json=body(action, viewer, fields), timeout=PASSED_ON)
    return await n.post(neighbor, path, body(action, viewer, fields))
