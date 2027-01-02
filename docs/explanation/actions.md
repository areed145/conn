# Actions

An action is one call on the owner's own API. Conn forwards who is asking (the viewer) and returns the owner's
answer. If the owner refuses (a requester approving their own command, a task already claimed), the refusal comes
back unchanged, with the owner's own status and message.

Where people [sign in](../how-to/sign-in.md), the viewer is whoever signed in. An owner marked `sign_in` gets the action with
that person's own sign-in and checks it itself, so it doesn't have to take Conn's word for who is asking.

| Action | Goes to | Body sent |
|---|---|---|
| `accept_case` | Dispatch `POST /cases/{id}/accept` | `{"person": viewer}`: triage says it is real, and the viewer takes it |
| `decline_case` | Dispatch `POST /cases/{id}/decline` | `{"by": viewer, "reason": fields.reason}`: a false alarm, which Dispatch tells Sigint |
| `merge_case` | Dispatch `POST /cases/{id}/merge` | `{"by": viewer, "into": fields.into}`: part of another case |
| `close_anyway` | Dispatch `PATCH /cases/{id}` | `{"actor": viewer, "close": "closed", "close_anyway": fields.reason}`: close a case [before everything it took down is back](https://areed145.github.io/dispatch/explanation/cases/#until-everything-is-back) |
| `shelve_case` | Dispatch `POST /cases/{id}/shelve` | `{"by": viewer, "until": fields.until, "reason": fields.reason}`: [shelve](https://areed145.github.io/dispatch/explanation/shelving/) the case's alarms for a while |
| `defer_case` | Dispatch `POST /cases/{id}/defer` | `{"by": viewer, "due": fields.due, "reason": fields.reason, "limits": fields.limits}`: [put its repair off](https://areed145.github.io/dispatch/explanation/shelving/#deferring-a-repair), or change that |
| `resume_case` | Dispatch `POST /cases/{id}/resume` | `{"person": viewer}`: take a shelved or deferred case up again now. `fields.why` and `fields.override` go along, for what somebody else asked for and two people agreed on |
| `shelve_alarm` | Dispatch `POST /shelved` | `{"alarm": target, "by": viewer, "until": ..., "reason": ..., "entity": ..., "site": ..., "title": ...}`, from the same `fields`: shelve one alarm by its name |
| `start_visit` | Dispatch `POST /visits` | `{"by": viewer, "place": target, "until": ..., "person": ..., "site": ..., "every": ..., "note": ...}`, from the same `fields`: somebody [is out at a place](https://areed145.github.io/dispatch/explanation/visits/), the viewer unless `person` says who |
| `check_in` | Dispatch `POST /visits/{id}/check-in` | `{"by": viewer, "until": fields.until}`: they were heard from |
| `end_visit` | Dispatch `POST /visits/{id}/end` | `{"by": viewer}`: they are out of there |
| `end_on_call` | Dispatch `DELETE /api/on-call/overrides/{id}?by=viewer` | Nothing: take an override of a rota away. The made-up crew takes a seat back with it after a [practice](../how-to/practice.md) |
| `return_alarm` | Dispatch `POST /shelved/{id}/return` | `{"person": viewer}`: return it to service now. `fields.why` and `fields.override` as above |
| `write_note` | Dispatch `POST /notes`, or `POST /cases/{id}/notes` with a target | `{"by": viewer, "text": fields.text, "remind": fields.remind}`, and `entity` and `entity_name` for a thing that has no case: keep a [note](https://areed145.github.io/dispatch/explanation/cases/#notes-and-reminders), with a reminder if you like |
| `remind_note` | Dispatch `POST /notes/{id}/remind` | `{"by": viewer, "remind": fields.remind}`: be reminded of it again |
| `finish_note` | Dispatch `POST /notes/{id}/done` | `{"person": viewer}`: nobody needs it any more |
| `decide_case` | Dispatch `POST /cases/{id}/decisions` | `{"by": viewer, "decided": ..., "why": ..., "options": ..., "evidence": ...}`, from the same `fields`: [what the viewer decided](https://areed145.github.io/dispatch/explanation/cases/#decisions), also on a case that has closed |
| `write_retrospective` | Dispatch `POST /cases/{id}/retrospective` | `{"by": viewer, "lesson": ..., "why": ..., "follow_ups": [...]}`, from the same `fields`: [what the viewer learned](https://areed145.github.io/dispatch/explanation/cases/#retrospectives) from a case that is over |
| `skip_retrospective` | Dispatch `POST /cases/{id}/retrospective/skip` | `{"by": viewer, "reason": fields.reason}`: there is nothing to learn from it |
| `accept_lesson` | Seer `POST /drafts/lessons/{id}/accept` | `{"by": viewer, "title": fields.title, "body": fields.body}`: what [Seer drafted from a case](https://areed145.github.io/seer/explanation/lessons/#drafted-from-a-closed-case) is a lesson, in these words when they are given |
| `decline_lesson` | Seer `POST /drafts/lessons/{id}/decline` | `{"by": viewer, "why": fields.why}`: it isn't, and that case is never drafted from again |
| `accept_knowledge` | Seer `POST /drafts/knowledge/{id}/accept` | `{"by": viewer, "words": fields.words, "without": fields.without}`: what Seer drafted about a thing is [known](https://areed145.github.io/seer/explanation/knowledge/). `words` is the viewer's own text for a change by its key, and `without` the keys to leave out |
| `decline_knowledge` | Seer `POST /drafts/knowledge/{id}/decline` | `{"by": viewer, "why": fields.why}`: it isn't, and what is known stays as it is |
| `confirm_statement` | Seer `POST /knowledge/{id}/statements/{statement}/confirm` | `{"by": viewer}`: the statement `fields.statement` about the thing `target` still holds, on the viewer's word |
| `change_retrospective_rule`, `restore_retrospective_rule` | Dispatch `PUT`, `DELETE /api/retrospective-rule` | `fields.rule`, which cases are big, with `fields.version` as the query |
| `claim_task` | Dispatch `POST /tasks/{id}/claim` | `{"person": viewer}` |
| `complete_task` | Dispatch `POST /tasks/{id}/complete` | `{"by": viewer, "result": fields.result, "decision": fields.decision, "stay_closed": fields.stay_closed, "close_anyway": fields.close_anyway}`. `decision` is `{"decided", "why"}`, for a step that asks for one. `stay_closed` is why the case this ends is to stay closed though its alarm is still on, and `close_anyway` why it closes though something isn't back: without it such a case stays open until that is |
| `handoff_task` | Dispatch `POST /tasks/{id}/handoff` | `{"by": viewer, "person" \| "queue" \| "agent": ..., "note": fields.note}`: a queue or an agent has it at once, whoever had it; a person has to accept it |
| `offer_handover` | Dispatch `POST /handovers` | `{"by": viewer, "person" \| "role": ..., "note": fields.note, "scope": fields.scope}`: the viewer's open work, to the next person |
| `accept_handover` | Dispatch `POST /handovers/{id}/accept` | `{"person": viewer}` |
| `decline_handover` | Dispatch `POST /handovers/{id}/decline` | `{"by": viewer, "reason": fields.reason}` |
| `withdraw_handover` | Dispatch `POST /handovers/{id}/withdraw` | `{"person": viewer}` |
| `request_command` | Helm `POST /commands` | `{"target": target, "action": fields.action, "params": fields.params, "requested_by": viewer, "reason": fields.reason}`: Helm decides whether it runs, waits for approval or is blocked. `fields.case_id` says which case it is for, and adds `"case_id"` and that case's `"correlation"`, read from Dispatch, so Dispatch knows the command as part of the case. `fields.key` goes along, so that asking again after an answer that was lost makes no second one. `fields.checked`, a list of ids, does too: what the viewer checked before they [start equipment again](https://areed145.github.io/helm/explanation/commands/#starting-equipment-again). A case that Dispatch doesn't know is refused, and nothing is sent |
| `approve_command` | Helm `POST /commands/{id}/approve` | `{"by": viewer, "note": fields.note}`, and `fields.checked` as for `request_command`: whoever approves a restart says for themselves what they checked |
| `reject_command` | Helm `POST /commands/{id}/reject` | `{"by": viewer, "note": fields.note}`: `note` says why, and is needed |
| `cancel_command` | Helm `POST /commands/{id}/cancel` | `{"by": viewer, "note": fields.note}`: its owner takes it back |
| `hold` | Helm `POST /holds` | `{"command_id" \| "target" \| "site": target, "by": viewer, "reason": fields.reason}`: `fields.on` says what it stops: `command` (the default), `thing` (every command to that Lattice id) or `site`. `fields.for_work` with `thing` adds `"for_work": true`: the viewer is [working on it](https://areed145.github.io/helm/explanation/commands/#holds-for-work-on-equipment), so its parts are held too and it is theirs to lift. With a Helm too old for that, the answer is a 422 that says what is held. Anyone may |
| `lift_hold` | Helm `POST /holds/{id}/lift` | `{"by": viewer, "reason": fields.reason}`: `reason` is needed, and Helm lets only an approver. A hold for work is lifted by whoever placed it. An approver lifts someone else's with `fields.override: true`, which goes along. Where a site asks two people for that, the first gets the hold back with `override_asked` and it stays on |
| `save_alarm` | Sigint `PUT /ops/alarms/{id}` | `fields.alarm`, with `fields.version` (the one it changes), `fields.dry_run` and, for one that takes two people to weaken, `fields.why` in the query |
| `remove_alarm` | Sigint `DELETE /ops/alarms/{id}` | `fields.version` in the query, and `fields.why` for one that takes two people |
| `save_recipient` | Dispatch `PUT /api/recipients/{id}` | `fields.rule`, with `fields.version`, `fields.dry_run` and `by=viewer` in the query, and `fields.why` for one that takes two people |
| `remove_recipient` | Dispatch `DELETE /api/recipients/{id}` | `fields.version` and `by=viewer` in the query, and `fields.why` for one that takes two people |
| `change_alarm` | Sigint `PUT /ops/site-alarms/{id}` | `fields.change`: what a person changes about an alarm the site came with (`{"on", "low", "high", "on_delay", "silent_after", "horizon", "summary"}`), with `fields.version`, `fields.dry_run` and `by=viewer` in the query |
| `restore_alarm` | Sigint `DELETE /ops/site-alarms/{id}` | `fields.version` and `by=viewer` in the query: it is as the site has it. For an alarm that takes two people and that somebody else turned off, `fields.override` and `fields.why` go along |
| `agree_change`, `turn_down_change` | The one in `fields.owner`: Sigint `POST /ops/waiting-changes/{id}/agree`, `.../turn-down` (the default), or Dispatch or Helm `POST /waiting-changes/{id}/...` | `{"by": viewer, "why": fields.why}`: want a [change that weakens something important](https://areed145.github.io/sigint/explanation/ops-os/) too, or say no to it. Its owner makes it once two people want it, and refuses whoever asked. Turning down somebody else's needs `why` |
| `answer_limit` | Sigint `POST /ops/document-limits/{id}/answer` | `fields.take`, `fields.value` (the one the viewer saw), `fields.alarm` and `fields.why`, with `by=viewer` in the query: take a [document's limit](https://areed145.github.io/sigint/explanation/ops-os/#limits-that-documents-give), or turn it down |
| `change_rule` | Dispatch `PUT /api/standing-rules/{id}` | `fields.change`: what a person changes about a page rule or trigger (`{"on", "to", "quiet", "title", "message"}`), with `fields.version`, `fields.dry_run` and `by=viewer` in the query. One that [takes two people](../reference/console.md#two-people-to-turn-one-off) needs `fields.why` too, `fields.until` for how long and, when somebody else turned it off, `fields.override`. They can be in `fields.change` as well |
| `restore_rule` | Dispatch `DELETE /api/standing-rules/{id}` | `fields.version` and `by=viewer` in the query, and `fields.why` for one that takes two people, with `fields.override` when somebody else turned it off |
| `change_piece` | Relay `PUT /api/pieces/{id}` | `fields.change`: what a person changes about a watch on a piece of Ops OS (`{"on", "after_s"}`), with `fields.version`, `fields.dry_run` and `by=viewer` in the query |
| `restore_piece` | Relay `DELETE /api/pieces/{id}` | `fields.version` and `by=viewer` in the query |
| `draft_process` | Seer `POST /drafts/process` | `{"process": target, "text": fields.text}`: a sentence as a [draft change to a process](https://areed145.github.io/seer/explanation/drafts/#how-cases-are-worked), which Seer keeps in Dispatch and can't turn on |
| `save_process` | Dispatch `PUT /api/processes/{target}` | `fields.process` (`{"steps": [...], "stage": "draft" \| "on"}`), with `fields.version`, `fields.dry_run` and `by=viewer` in the query. One that [takes two people](../reference/console.md#two-people-to-turn-one-off) needs `fields.why` too |
| `restore_process` | Dispatch `DELETE /api/processes/{target}` | `fields.version`, `fields.draft` (drop only the draft) and `by=viewer` in the query, and `fields.why` for one that takes two people |
| `save_reach` | Relay `PUT /api/reach/{viewer}` | `fields.reach` (`{"ways": [...]}`), with `fields.version` and `by=viewer` in the query |
| `clear_reach` | Relay `DELETE /api/reach/{viewer}` | `fields.version` and `by=viewer` in the query |
| `test_reach` | Relay `POST /api/reach/{viewer}/test` | `{"by": viewer, "channel": fields.channel, "address": fields.address}`: a test page, one way |
| `confirm_reach` | Relay `POST /api/reach/{viewer}/arrived` | `{"by": viewer, "test": fields.test}`: the viewer says it arrived |
| `ask` | Seer `POST /ask` | `{"question": fields.question, "entities": fields.entities, "case_id": fields.case_id, "asked_by": viewer}`: with a `case_id`, the answer is on that case |
| `draft_alarm` | Seer `POST /drafts/alarm` | `{"text": fields.text}`: a sentence as a [draft alarm](https://areed145.github.io/seer/explanation/drafts/), which Seer keeps in Sigint and can't turn on |

The list is an allowlist in `src/conn/actions.py`. There is deliberately no action that writes to equipment or edits
another piece's data directly: a change to equipment is a Helm command, and Helm decides.

The four on how a person is reached are always on the viewer, whatever `target` says: nobody changes another person's.

## An alarm has two owners

An alarm a person makes on the phone is two things under one id: the alarm, in Sigint, and who hears about it, a recipient
rule in Dispatch. Each has its own action, and Conn sends them in this order, for the phone and the terminal alike
(`src/conn/alarm_draft.py`):

1. **Both are checked** (`dry_run`), so a refusal comes before anything has changed. If another alarm has the id, Conn
   tries the next one (`front-door-open-2`).
2. **Who hears is saved first**, so the alarm is never on with the wrong people told.
3. **Then the alarm.** If Sigint refuses it after all, Conn puts who hears back as it was. If Sigint doesn't answer, the
   alarm may be on, so who hears stays and Conn says to save it again, which changes nothing that was saved.

Conn keeps no half-made alarm, so the phone's page holds the draft and sends it along to `POST /api/alarms/save`, in two steps: `check`
is the first of the three above, and `send` the other two. The try is in the page's draft before anything is sent. So when Conn's own answer
is lost, or the page is reloaded, the next save first finds out from the owners what came of the last one.
The steps for one alarm wait for each other, also when Conn is still at one whose page has gone. That holds within one Conn process.

A draft and a trial are saved the same way, with `stage` in the alarm. Sigint sends nothing for either, so who would hear waits in
Dispatch until the alarm is on. A draft that names nobody yet has no recipient rule.

Taking one away asks Dispatch first whether the person may, then takes the alarm away, then who hears. Dispatch checks who may set things up (`may: [setup]`), so Conn's caller there needs that
right, or the person does where Dispatch checks sign-ins. Sigint asks the same once it
[knows who is calling](https://areed145.github.io/sigint/how-to/sign-in/); until then, anyone who can act in Conn can change an alarm there.

A change names the version it changes. When someone else changed it first, the owner refuses with a `409`.

```bash
curl -X POST localhost:8090/api/act -H "Authorization: Bearer $CONN_TOKEN" -H "Content-Type: application/json" \
  -d '{"action": "approve_command", "target": "cmd_01J...", "fields": {"note": "Plumber is here"}}'
```
