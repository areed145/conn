# HTTP API

Served by `conn serve` on port 8090. When a token is set, every route except `/healthz`, `/`,
`/web`, `/m/`, `/m/sw.js`, `/terminal/*`, `/static/*`, `/api/session` and the sign-in pages needs `Authorization: Bearer <CONN_TOKEN>`. Where people
[sign in](../how-to/sign-in.md), the sign-in's cookie does too, and the token only reads. The OpenAPI page is at `/docs`.

| Route | Does |
|---|---|
| `GET /healthz` | `{"ok": true, "site": ...}` |
| `GET /` | The [terminal console](console.md), or a redirect to `/web` when it is off or not installed |
| `GET /web` | The [web page](console.md#the-web-pages) |
| `GET`, `POST /terminal/session`, `/terminal/ws` | How the console's page signs in and runs; not for other callers |
| `GET /m/` | The phone's page: the triage queue at `#/`, one case at `#/case/<id>`, one command at `#/command/<id>`, one handover at `#/handover/<id>` (where a page's link lands), `#/handover` to offer your work to the next person, `#/reach` for how to reach you (a test page lands on `#/reach/<test>`), `#/alarms` for the alarms people made, `#/alarm/<id>` for one, `#/make/<step>` to make or change one, `#/places` for where things are with their last values, `#/processes` for how cases are worked, and `#/process/<name>` to see and change one |
| `GET /m/sw.js` | The phone page's service worker, which shows [notifications](../how-to/notifications.md) and opens what a tapped one is about. When `/m/` can't be reached, it says so |
| `GET /api/session` | `{sign_in, name}`: whether people sign in to this Conn, and who is signed in here |
| `GET /login?next=` | Sign in with the provider and come back to `next`, a path on this Conn (default `/web`). `404` without `sign_in` |
| `POST /logout` | Forget the sign-in in this browser |
| `GET /api/info` | Version, site, viewer, neighbors, panels, actions, the `trends` the config starts people with, and whether live updates are on |
| `GET /api/overview?viewer=` | Every panel: `[{name, title, columns, rows, error}]` |
| `GET /api/panels/{name}?viewer=` | One panel; `404` if it isn't configured. A `health` row's `url` is as `OPS_OS_LINKS` has it: `:8096` is that port on the host you reached Conn at |
| `GET /api/live` | Server-sent events naming the panels to draw again: `{"type": "refresh", "panels": [...], "subject": ...}`, and `{"type": "status", "live": bool, "watch": {panel: [patterns]}}` when the feed connects or drops. No rows travel here. `404` when [live updates](../explanation/live.md) are off. |
| `GET /api/case/{id}` | One case from Dispatch with what the others know about it: `{case, timeline, state, no_news, investigation, lessons, queues, errors}`. `lessons` is what earlier cases taught that bears on it, from Seer, each with `why` it was picked. `investigation` is what Seer last found when it looked into the case (its `GET /investigations`), or null. `timeline` is Relay's chain of messages sharing the case's correlation, oldest first, with a run of per-alert messages as one line (`count`, `until`) and the first line of what Seer answered; `case.alerts` and `case.impact` are Dispatch's list of the alarms in the case and what Lattice says it affects; `state` is Relay's last values for its entities; `no_news` is `{site, since}` while the site an open case came from is quiet, and for any case while Dispatch can't reach the site that works it, else null. The second also has `cut_off: true`: the case can only be answered there; `queues` are the roles somebody holds now, to hand a step to. A neighbor that is down empties only its part and is named in `errors`. `404` if Dispatch has no such case, `502` if Dispatch doesn't answer. |
| `GET /api/command/{id}` | One command from Helm, the same way: `{command, name, viewer, timeline, state, errors}`. `name` is what Lattice calls its target |
| `GET /api/thing/{id}` | One thing in Lattice: `{id, name, state, actions, holds, commands, viewer, errors}`. `actions` is what Helm says can be asked of it now, each with the approvals it needs, whether the viewer's own counts and the values it takes (`params`, such as a temperature with its lowest and highest), and `commands` its latest five |
| `GET /api/commands` | Helm's commands on one page: `{waiting, holds, recent, sites, viewer, errors}`. `recent` is the latest ten that no longer wait, and `sites` can be put on hold: those Relay hears and Helm's own |
| `GET /api/handover?viewer=` | What the viewer would hand over now: `{viewer, draft, offers, people, roles, errors}`. `draft` and `offers` are Dispatch's; `people` and `roles` are who to choose from, from its rotas. If the draft can't be had, `draft` is null and `errors` says why |
| `GET /api/handovers?viewer=` | The open handovers to or from the viewer: `{viewer, offers}` |
| `GET /api/handover/{id}` | One handover from Dispatch, with who is looking: `{viewer, handover}` |
| `GET /api/retrospective-rule` | [Which cases are big](https://areed145.github.io/dispatch/explanation/cases/#retrospectives) enough to look back on, from Dispatch: the `rule`, the config file's `own`, whether it was `changed`, and its `version` |
| `GET /api/hierarchy?open=<id>&open=<id>` | Where things are: the `hierarchy` panel, `{name, title, columns, rows, error}`, with what is under each id in `open`. Without `open` the tops are open; `open=` alone closes everything. `rows` are in the order to draw them: `{place, id, name, kind, depth, open, value, quality, time, age_s, why, values, counts}`. `place` is the ids from the top down, `open` is null when nothing is inside, `values` has each of Relay's last values, and `counts` how many things inside have each quality. `quality` is Relay's `good`, `uncertain` or `bad`, `stale` for a last value past its expiry, or `none` for a thing Relay has no value for. It is null for a place with no value of its own, for a thing whose kind sends none, and for all of them without Relay. With several values it is the worst of those that haven't expired, and `time`, `age_s` and `why` go with that one. A last row under a place, with a null `id`, says how many more Lattice has. Without Relay the rows still come, and `error` says why they have no values |
| `GET /api/things?q=` | The things in Lattice that fit `q`, in every namespace Conn may read, those with it in their name first: `[{id, name, kind, namespace}]`, 40 at most. With `watch` in the [config](configuration.md) each thing is there once, and `has` names what is part of it |
| `GET /api/readings?entity=&namespace=` | What Sigint can watch about a thing: its answer to `GET /ops/readings` |
| `GET /api/trends?tag=&tag=&since=1D` | The past of up to 24 readings, to chart, with the limits of their alarms: Sigint's answer to `GET /ops/history`. `502` when Sigint can't be read or is too old to have it |
| `GET /api/story/{alert_id}?add=<tag>` | What explains an alert: the readings to draw beside it, when each moved, and what moved first. Sigint's answer to `GET /ops/events/<id>/story`. `alert_id` is Sigint's, or as the `alerts` panel has it. `404` when Sigint doesn't know the alert, `502` when it can't be read or is too old to have this |
| `GET /api/processes` | The [processes](https://areed145.github.io/dispatch/explanation/processes/#changing-one-on-a-screen) a person may change, from Dispatch, each with any draft |
| `GET /api/processes/{name}` | `process`, from Dispatch, and `roles`: every role a step can go to, with who holds it now |
| `GET /api/reach?viewer=` | How the viewer is [reached](https://areed145.github.io/relay/how-to/page-people/#let-people-choose), from Relay: their ways, how each is doing, and the channels to choose from. A signed-in person sees only their own |
| `GET /api/on-call` | Who holds each role now, from Dispatch, each with a `warning` when a page might not reach them: nothing works, no test page arrived yet, or Relay can't say; `unreached` has why, by person, for those pages are known not to reach |
| `GET /api/pace` | How often Sigint looks at its alarms: `{every}`, such as `5min`, from its `GET /ops/scheduler`. Null when it isn't looking |
| `GET /api/modes` | Each site's operating mode and the names it has: Sigint's answer to `GET /ops/modes`, or none from a Sigint without it |
| `GET /api/modes/things` | The same of each thing with a mode of its own, such as a well in workover, with its Lattice id as `entity`: Sigint's answer to `GET /ops/modes/things`, or none from a Sigint without it |
| `GET /api/hears?site=` | Who can be told about an alarm at a site (default Conn's own): `{site, triggers, roles}`, Dispatch's triggers that hear it, and every role with who holds it now |
| `GET /api/alarms` | The alarms people made one at a time: `{alarms, errors}`, from Sigint, each with its recipient `rule` from Dispatch (null when its site's process says who hears). What an owner can't say is empty, and `errors` says why |
| `GET /api/site-alarms` | What else can reach a person: `{site, rules, pieces, errors}`. `site` are the alarms a site came with, from Sigint's `GET /ops/site-alarms`, and `rules` the page rules and triggers, from Dispatch's `GET /api/standing-rules`. `pieces` are Relay's watches on the pieces of Ops OS, from its `GET /api/pieces`; empty without Relay |
| `GET /api/alarms/{id}` | One alarm a person made, with its recipient `rule`: `{alarm, rule, errors}` |
| `GET /api/alarms/{id}/rule` | The recipient `rule` under an alarm's id, from Dispatch, or null: `{rule}`. Also when Sigint has no such alarm, since a rule can be left behind |
| `POST /api/alarms/try` | `{alarm, since}`: when an alarm that isn't saved would have gone off (default the past `7D`), from Sigint. Nothing is saved or sent. It can take most of a minute on noisy readings |
| `POST /api/act` | `{action, target, fields, viewer}`: forward an [action](../explanation/actions.md). A signed-in person's action is theirs; `403` for a `viewer` who isn't them, or for the shared token where people sign in. `404` for an unknown action, `422` for a missing target or field. An owner's refusal comes back unchanged, with its own status and message, such as Helm's `409` "the requester can't approve their own command". `502` only if the owner doesn't answer, fails, or won't take Conn's token. |

```bash
curl localhost:8090/api/overview -H "Authorization: Bearer $CONN_TOKEN"
```
