# Roadmap

Conn's work is tracked in Relay's [phase 7 milestone](https://github.com/areed145/relay/milestone/7), with the issues
labeled `conn`. The [Ops OS roadmap](https://areed145.github.io/relay/ops-os/roadmap/) has the order of every phase.

## Where things stand

| Piece | State |
|---|---|
| Neighbors: one HTTP client per piece, tokens from the environment, timeouts | Built, tested |
| Panels: health, alerts, work, cases, commands, answers and more; plug-in group `conn.panels` | Built |
| Actions on work: claim, complete with a form, triage, hand over, decide | Built |
| Looking back on a big case, and its lesson on the next one like it | Built |
| Actions on commands: ask for one, approve, reject, withdraw, pause | Built; used at the lake with real lights at both houses |
| Questions to Seer, its drafts and what it found on a case | Built; without a model, Seer only lists lessons |
| The phone's page, with alarms, processes, places and notifications | Built |
| Who is out at a place, and who is where a case is | Built; off where a site keeps no visits |
| What is coming in the next 12 hours | Built; a forecast comes in only at the synthetic sites |
| Charts, by a Grafana of Conn's own | Built; the homes' views are still in their own Grafana |
| Terminal console, in a shell and in the browser, and the web page | Built |
| HTTP API, MCP server (`overview`, `panel`), CLI (`serve`, `mcp`, `overview`, `check`) | Built |
| Live updates: Relay's tail redraws only the panels a message touches | Built |
| Sign-in with OpenID Connect | Built, off by default; on at the lake |
| Running at the houses | On at the lake house since December 22, 2026, and from anywhere behind Cloudflare Access. [Where each piece stands](https://areed145.github.io/relay/ops-os/roadmap/#where-each-piece-stands) has what is on there |

## Next steps

1. **Commands at home** ([relay#19](https://github.com/areed145/relay/issues/19)): lights at both houses are asked for and approved in Conn, and Hewie's
   thermostat can be. The kitchen lights have been switched from outside the house
   ([relay#265](https://github.com/areed145/relay/issues/265)). A lock is next.
2. **Entities** ([relay#32](https://github.com/areed145/relay/issues/32)): everything about one thing on its page, with its alerts, cases and lessons.
3. **Approvals** ([relay#23](https://github.com/areed145/relay/issues/23)): a waiting command is also a Dispatch task for the right role.
4. **Screens for the abnormal** ([relay#60](https://github.com/areed145/relay/issues/60)): an overview that shows what is off first.
5. **The other consoles from anywhere** ([relay#264](https://github.com/areed145/relay/issues/264)), one at a time.

Bugs and smaller things are in [Conn's own issues](https://github.com/areed145/conn/issues).
