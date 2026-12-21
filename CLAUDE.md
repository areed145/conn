# Conn

## Guiding principle

Conn owns one screen over all of it. It owns no data of its own.

Before adding a capability, place it with the test in `docs/how-it-works/scope.md`. Panels, layout, the console,
the overview for agents, and forwarding a person's action to the piece that owns it are in scope. Storing anything,
deciding anything (who gets a task, whether a command may run, what an alert means, who an entity is) and talking to
equipment are not: Conn asks the owner, shows the owner's answer, and forwards the owner's refusal unchanged. Conn
stays domain-free: which pieces and panels a deployment shows is configuration, never code.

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
