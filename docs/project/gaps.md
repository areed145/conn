# Gaps

What Conn doesn't cover yet, and the questions still open. Gaps that span pieces are on the
[Ops OS gaps](https://areed145.github.io/relay/ops-os/gaps/) page.

## Not covered yet

- **Who is looking.** There is no sign-in: `viewer` is a config value, so one Conn serves one person, and Helm and
  Dispatch take the approver or claimer from the request body. They should take it from a verified token instead
  ([relay#35](https://github.com/areed145/relay/issues/35)).
- **Entities.** Nothing on the screen reads Lattice yet, so there is no way to see everything about one entity
  ([relay#32](https://github.com/areed145/relay/issues/32)).
- **Forms.** A task whose step has a form can't be completed from the screen, and a command can't be requested from
  it ([relay#33](https://github.com/areed145/relay/issues/33)).
- **Not running anywhere.** Conn has been tested against fakes and against real Dispatch, Helm and Seer on one
  machine, not at the houses ([relay#34](https://github.com/areed145/relay/issues/34)).
- **Watching the pieces.** Relay tells a person when one stops, and Conn lists and changes those watches. One that runs but
  falls behind raises nothing yet ([relay#293](https://github.com/areed145/relay/issues/293)).

## Open questions

- One Conn per site, or one at the hub that reads every site's pieces?
- Should Conn ever cache, for a site whose link is down, or always show "didn't answer"?
- Which Fuzer console views are worth carrying over for the oil and gas operations center?
