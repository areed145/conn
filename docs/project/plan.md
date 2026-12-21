# Plan

## Goal

Conn owns one screen over all of it, and no data of its own. The person on shift sees the alert, the case waiting on
them and the command waiting for approval in one place, and acts on each through the piece that owns it.

**Done when** the person on shift handles an alert, its case and a command from Conn at home
([phase 7](https://github.com/areed145/relay/milestone/7) of the Ops OS roadmap).

## Decisions already made

- **Guiding sentence:** Conn owns one screen over all of it; it owns no data of its own. See
  [Principle and scope](../explanation/scope.md).
- **No store, no bus.** Conn reads HTTP APIs only, Relay's included, so it can run anywhere that can reach them.
- **Every neighbor is optional,** and one that is down empties only its own panels.
- **Actions are an allowlist of owner API calls.** The owner decides; its refusal is shown, not second-guessed.
- **Agents get the same overview** over HTTP and MCP, read-only; they act through each piece's own MCP server.
- **Separate repo, contracts not imports.** Conn imports nothing from the other pieces. Lattice ids are the only
  shared keys.
