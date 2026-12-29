# Gaps

What Conn doesn't cover yet, and the questions still open. Gaps that span pieces are on the
[Ops OS gaps](https://areed145.github.io/relay/ops-os/gaps/) page.

## Not covered yet

- **Sign-in is off by default.** Conn can sign people in and ask Helm and Dispatch as them, and at the lake it does so for Helm. Where it
  isn't on, `viewer` is a config value and one Conn serves one person ([relay#35](https://github.com/areed145/relay/issues/35)).
- **Entities.** A thing's page has its last value, what Helm lets a person ask of it and its latest commands. It doesn't
  have its cases, alerts and lessons yet ([relay#32](https://github.com/areed145/relay/issues/32)).
- **Commands from outside the house.** The Conn at the lake opens from anywhere and is linked to Helm, behind Cloudflare Access and a
  person's own sign-in. Not on record yet: a test from outside that shows Helm refusing everyone else, that no browser holds Helm's shared token,
  and that every agent and service has a token of its own, which can't approve ([relay#265](https://github.com/areed145/relay/issues/265)).
- **Watching the pieces.** Relay tells a person when one stops, and Conn lists and changes those watches. One that runs but
  falls behind raises nothing yet ([relay#293](https://github.com/areed145/relay/issues/293)).

## Open questions

- One Conn per site, or one at the hub that reads every site's pieces?
- Should Conn ever cache, for a site whose link is down, or always show "didn't answer"?
- Which Fuzer console views are worth carrying over for the oil and gas operations center?
