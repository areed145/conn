# How alarms are handled

An alarm is only as good as what happens after it. This page (`/m/#/measures`, linked from the phone's start page and from the menu on every page)
shows the last day, week or month in numbers, each beside what is good enough here.

Conn counts nothing itself. [Sigint](https://areed145.github.io/sigint/) counts the alarms, [Dispatch](https://areed145.github.io/dispatch/)
what people did about them and [Helm](https://areed145.github.io/helm/) the commands. One that is missing, down or too old to count
leaves only its own part empty.

| Part | Numbers |
|---|---|
| The alarms | How many a day, the most in 10 minutes, the time in a flood, those on for more than a day, and those that come and go |
| What people did about them | Time to accept by priority, alarms that were over before anyone accepted, time to decide, cases closed with no decision, late steps, times a phone rang, pages that reached nobody, and handovers with a note somebody wrote |
| The commands | How many were asked for, how many weren't seen to work or weren't approved in time, and the time to approve |

**A time is the middle one**, so half went faster. The note says how many it is of, and with fewer than 5 nothing says
whether it is good. An alarm that nobody has
accepted yet isn't in the middle time, so the line says how many are waiting and for how long, and it misses its target once the
first of them has waited longer than that. One that cleared before anyone accepted it is under *Over before anyone accepted*. Where
nothing happened, nothing is judged.

**A count is for the whole period**, so a target of none is harder to meet over a month than over a day. *Alarms a day* divides by
the whole period too: at a site that began last week, look at the week, not the month.

The page doesn't refresh by itself, because Sigint can take some seconds to count a busy month. Open it again for new numbers.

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
