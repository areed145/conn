# Project status and next steps

Conn is the last phase of the [operating system build plan](https://claude.ai/artifact/LqL3gajSVf3hPoSThjQ4cm): one
screen over Lattice, Relay, Sigint, Dispatch, Helm and Seer, replacing the operator side of Fuzer's console. This
page is the handover.

## Where things stand

| Piece | State |
|---|---|
| Neighbors: one HTTP client per piece, tokens from the environment, timeouts | Built, tested |
| Panels: health, alerts, work, cases, commands, answers; plug-in group `conn.panels` | Built; tested against fakes, and against real Dispatch, Helm and Seer |
| Actions: claim, complete, approve, reject, ask | Built; same |
| Console: panel grid, keys, row detail, action buttons, light and dark | Built, a first cut |
| HTTP API, MCP server (`overview`, `panel`), CLI (`serve`, `mcp`, `overview`, `check`) | Built |
| Sign-in shared across the pieces | Not started |
| Live updates (Relay's tail) instead of a 30-second refresh | Not started |
| Running at the houses | Not started |

## Decisions already made

- **Guiding sentence:** Conn owns one screen over all of it; it owns no data of its own.
- **No store, no bus.** Conn reads HTTP APIs only, Relay's included, so it can run anywhere that can reach them.
- **Every neighbor is optional,** and one that is down empties only its own panels.
- **Actions are an allowlist of owner API calls.** The owner decides; its refusal is shown, not second-guessed.
- **Agents get the same overview** over HTTP and MCP, read-only; they act through each piece's own MCP server.

## Next steps

1. **Sign-in:** one identity across the pieces (the viewer is a config value today). This decides whose work shows
   and who approves, so Helm and Dispatch should take it from a verified token rather than the request body.
2. **Live updates:** follow Relay's `/api/tail` (server-sent events) for `sigint.*.alert.>`, `work.*` and
   `control.*`, and refresh only the panels a message touches.
3. **Entities:** a Lattice panel (search, recently changed) and entity chips that open everything about one entity
   across the pieces: its alerts, cases, commands and lessons.
4. **Forms:** complete a task with its Dispatch form, and request a Helm command with a preview of what policy will
   say, from the screen.
5. **Run at home:** Conn on the lake NUC beside the other pieces, then one at the hub that shows every site.

## Open questions

- One Conn per site, or one at the hub that reads every site's pieces?
- Should Conn ever cache, for a site whose link is down, or always show "didn't answer"?
- Which Fuzer console views are worth carrying over for the oil and gas operations center?
