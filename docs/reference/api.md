# HTTP API

Served by `conn serve` on port 8090. Every route except `/healthz`, `/`, `/m/` and `/static/*` needs
`Authorization: Bearer <CONN_TOKEN>` when a token is set. The OpenAPI page is at `/docs`.

| Route | Does |
|---|---|
| `GET /healthz` | `{"ok": true, "site": ...}` |
| `GET /` | The console |
| `GET /m/` | The phone's page: the triage queue at `#/`, one case at `#/case/<id>`, one command at `#/command/<id>` (where a page's link lands) |
| `GET /api/info` | Version, site, viewer, neighbors, panels, actions, and whether live updates are on |
| `GET /api/overview?viewer=` | Every panel: `[{name, title, columns, rows, error}]` |
| `GET /api/panels/{name}?viewer=` | One panel; `404` if it isn't configured |
| `GET /api/live` | Server-sent events naming the panels to draw again: `{"type": "refresh", "panels": [...], "subject": ...}`, and `{"type": "status", "live": bool, "watch": {panel: [patterns]}}` when the feed connects or drops. No rows travel here. `404` when [live updates](../explanation/live.md) are off. |
| `GET /api/case/{id}` | One case from Dispatch with what the others know about it: `{case, timeline, state, no_news, errors}`. `timeline` is Relay's chain of messages sharing the case's correlation, oldest first, with a run of per-alert messages as one line (`count`, `until`) and the first line of what Seer answered; `case.alerts` and `case.impact` are Dispatch's list of the alarms in the case and what Lattice says it affects; `state` is Relay's last values for its entities; `no_news` is `{site, since}` while the site an open case came from is quiet, else null. A neighbor that is down empties only its part and is named in `errors`. `404` if Dispatch has no such case, `502` if Dispatch doesn't answer. |
| `GET /api/command/{id}` | One command from Helm, the same way: `{command, timeline, state, errors}` |
| `POST /api/act` | `{action, target, fields, viewer}`: forward an [action](../explanation/actions.md). `404` for an unknown action, `422` for a missing target or field. An owner's refusal comes back unchanged, with its own status and message, such as Helm's `409` "the requester can't approve their own command". `502` only if the owner doesn't answer, fails, or won't take Conn's token. |

```bash
curl localhost:8090/api/overview -H "Authorization: Bearer $CONN_TOKEN"
```
