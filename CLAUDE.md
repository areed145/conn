# Conn

## Guiding principle

Conn owns one screen over all of it. It owns no data of its own.

Before adding a capability, place it with the test in `docs/how-it-works/scope.md`. Panels, layout, the console,
the overview for agents, and forwarding a person's action to the piece that owns it are in scope. Storing anything,
deciding anything (who gets a task, whether a command may run, what an alert means, who an entity is) and talking to
equipment are not: Conn asks the owner, shows the owner's answer, and forwards the owner's refusal unchanged. Conn
stays domain-free: which pieces and panels a deployment shows is configuration, never code.

## Ops OS

Conn is one of the seven pieces of Ops OS: Lattice (identity), Relay (messages), Sigint (behavior), Dispatch (work),
Helm (control), Seer (reasoning and lessons) and Conn (one screen). The pieces talk over HTTP, MCP and Relay, never by
importing each other's code. Lattice ids are the only keys they share.

The architecture, with the subjects each piece publishes and what is built or planned, is
https://areed145.github.io/relay/ops-os/ (source: `docs/ops-os.md` in the relay repo).
Keep it current when a link between pieces changes.

How every piece is built (repo layout, stack, APIs, messages, data, UI, security, observability, testing and
releases) is https://areed145.github.io/relay/conventions/ (source: `docs/conventions.md` in the relay repo). Follow
it in new code, fix a gap when you touch it, and change the page before changing a convention. Relay's
`tools/check_conventions.py` reports what each repo is missing.

Conn reads each piece's HTTP API, Relay's included, and draws a panel per question. It forwards a person's claim and
complete to Dispatch, approve and reject to Helm, and questions to Seer. It has no database and no Relay connection of
its own.

Keep the "Part of Ops OS" section in `README.md` and `docs/index.md` the same in all seven repos, apart from which row
is this one.

## Conventions

- Conn has no database and no Relay connection. It reads each piece's HTTP API (Relay's included) with the tokens
  in its config, given as `${ENV_VAR}` so secrets stay out of files.
- A missing or failing neighbor empties only its own panels; the rest of the screen keeps working.
- Actions are an allowlist in `src/conn/actions.py`, each one call on the owner's own API. Never add an action that
  goes around an owner (no direct writes to equipment, no editing another piece's data).
- Panel types are plug-ins under the `conn.panels` entry-point group.
- Python 3.11+, fully typed (`mypy` strict), `ruff` clean, American English in code, docs and UI text.
- Docs are MkDocs Material (`mkdocs build --strict` must pass), in the shared areed145 style. The console
  (`src/conn/static/console.html`) follows the same tokens.
- Tests: `pytest -q`. They need no other piece running: `tests/conftest.py` fakes the neighbors with an httpx
  `MockTransport`.
