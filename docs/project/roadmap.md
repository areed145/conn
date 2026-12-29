# Roadmap

Conn's work is tracked in Relay's [phase 7 milestone](https://github.com/areed145/relay/milestone/7), with the issues
labeled `conn`. The [Ops OS roadmap](https://areed145.github.io/relay/ops-os/roadmap/) has the order of every phase.

## Where things stand

| Piece | State |
|---|---|
| Neighbors: one HTTP client per piece, tokens from the environment, timeouts | Built, tested |
| Panels: health, alerts, work, cases, commands, answers and more; plug-in group `conn.panels` | Built; those of Relay, Sigint, Dispatch and Lattice are on at the lake house |
| Actions on work: claim, complete with a form, triage, hand over, decide | Built; on at the lake, except saying what was decided |
| Looking back on a big case, and its lesson on the next one like it | Built; not installed at the lake |
| Actions on commands: ask for one, approve, reject, withdraw, pause | Built; tested against a pretend house, not installed |
| Questions to Seer, its drafts and what it found on a case | Built; Seer at the lake has no model, so there it only lists lessons, and its version is from before it looked into cases |
| The phone's page, with alarms, processes, places and notifications | Built; on at the lake |
| Who is out at a place, and who is where a case is | Built; for the synthetic sites, and off at the houses |
| Terminal console, in a shell and in the browser, and the web page | Built |
| HTTP API, MCP server (`overview`, `panel`), CLI (`serve`, `mcp`, `overview`, `check`) | Built |
| Live updates: Relay's tail redraws only the panels a message touches | Built |
| Sign-in with OpenID Connect | Built, off by default |
| Running at the houses | On at the lake house since December 22, 2026, and from anywhere behind Cloudflare Access |

## Next steps

1. **Commands at home** ([relay#19](https://github.com/areed145/relay/issues/19)): Helm's first real device at the lake, the kitchen lights, asked for from Conn on the
   house's network. From outside the house, [relay#265](https://github.com/areed145/relay/issues/265) comes first.
2. **Entities** ([relay#32](https://github.com/areed145/relay/issues/32)): everything about one thing on its page, with its alerts, cases and lessons.
3. **Approvals** ([relay#23](https://github.com/areed145/relay/issues/23)): a waiting command is also a Dispatch task for the right role.
4. **Screens for the abnormal** ([relay#60](https://github.com/areed145/relay/issues/60)): an overview that shows what is off first.
5. **The other consoles from anywhere** ([relay#264](https://github.com/areed145/relay/issues/264)), one at a time.

Bugs and smaller things are in [Conn's own issues](https://github.com/areed145/conn/issues).
