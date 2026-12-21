# Changelog

All notable changes to Conn. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and
versions follow [Semantic Versioning](https://semver.org/).

## Unreleased

### Added

- Conn on the phone (Ops OS #61): `/m/` shows the triage queue, and `/m/#/case/<id>` (where a page's link lands)
  shows one case with what to do, its live values and its chain on Relay, with Accept, False alarm and Part of
  another. `/m/#/command/<id>` does the same for a command waiting for approval.
- `GET /api/case/{id}` and `GET /api/command/{id}`: one case or command from its owner, with Relay's chain of messages
  sharing its correlation and the last values of its entities.
- Triage actions `accept_case`, `decline_case` and `merge_case`, forwarded to Dispatch (#84).
- Panels `triage` (cases waiting for triage), `state` (Relay's last values) and `sources` (source liveness) (#44, #45).
- A home deploy for the lake NUC on port 8110 (`deploy/`) (#34).
