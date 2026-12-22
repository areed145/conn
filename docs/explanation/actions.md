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
| `claim_task` | Dispatch `POST /tasks/{id}/claim` | `{"person": viewer}` |
| `complete_task` | Dispatch `POST /tasks/{id}/complete` | `{"by": viewer, "result": fields.result}` |
| `approve_command` | Helm `POST /commands/{id}/approve` | `{"by": viewer, "note": fields.note}` |
| `reject_command` | Helm `POST /commands/{id}/reject` | `{"by": viewer, "note": fields.note}` |
| `ask` | Seer `POST /ask` | `{"question": fields.question, "entities": fields.entities, "asked_by": viewer}` |

The list is an allowlist in `src/conn/actions.py`. There is deliberately no action that writes to equipment or edits
another piece's data directly: a change to equipment is a Helm command, and Helm decides.

```bash
curl -X POST localhost:8090/api/act -H "Authorization: Bearer $CONN_TOKEN" -H "Content-Type: application/json" \
  -d '{"action": "approve_command", "target": "cmd_01J...", "fields": {"note": "Plumber is here"}}'
```
