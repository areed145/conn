# How alarms are handled

An alarm is only as good as what happens after it. This page of the phone (`/m/#/measures`) and the `measures` panel of the web page
show the last day, week or month in numbers, each beside what is good enough here.

Conn counts nothing itself. [Sigint](https://areed145.github.io/sigint/) counts the alarms, [Dispatch](https://areed145.github.io/dispatch/)
what people did about them and [Helm](https://areed145.github.io/helm/) the commands. One that is missing, down or too old to count
leaves only its own part empty.

| Part | Numbers |
|---|---|
| The alarms | How many a day, the most in 10 minutes, the time in a flood, those on for more than a day, and those that come and go |
| What people did about them | Time to accept by priority, alarms that were over before anyone accepted, time to decide, cases closed with no decision, late steps, times a phone rang, pages that reached nobody, and handovers with a note somebody wrote |
| The commands | How many were asked for, how many weren't seen to work or weren't approved in time, and the time to approve |

**A time is the middle one**, so half went faster. The note says how many it is of, and with fewer than 5 nothing says
whether it is good. What hasn't
happened yet has no time: an alarm nobody accepted isn't in the time to accept, so read that beside *Over before anyone accepted*.

## Targets

The targets come from the site's alarm philosophy, and are configuration. These are the defaults:

```yaml
measures:
  alarms_per_day: 10
  most_in_10min: 10       # more is a flood, as ISA-18.2 has it
  in_flood_pct: 1
  standing: 0             # on for more than a day
  repeating: 0            # went off 3 times or more within a day
  accept_within: {urgent: 5m, high: 15m, normal: 2h, low: 1d}
  undecided: 0
  steps_late: 0
  unrouted: 0             # pages that reached nobody
  handover_notes: true
  unconfirmed: 0          # commands not seen to work
  expired: 0              # commands nobody approved in time
```

`null` takes a target away: the number still shows, and nothing says whether it is good. `accept_within` replaces the whole list, so a
priority that you leave out has no target.
