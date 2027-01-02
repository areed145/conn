# Panels

A panel answers one question from one neighbor's API. It returns rows and the columns to show; Conn adds nothing to
the data, so every row is the owner's own.

| Panel | Asks | Shows |
|---|---|---|
| `health` | every neighbor's `/healthz`, JSON or a plain `ok` | Which pieces are up and well, why not (`detail`), their site, and where to open each (`url`, from `OPS_OS_LINKS`). A piece with a link that isn't a neighbor has `ok` null: Conn doesn't ask it |
| `alerts` | Relay `GET /api/messages?subject=sigint.*.alert.>` | One row an alert that nothing else set off: what is in alarm now (`open`), those with the newest open alert first, then the last 20 that cleared (`closed`) and when they `ended`. Those it set off, by Sigint's `consequence_of`, are rows in its `knock_ons`, and `set_off` says how many, and when some are worse than their cause. It stays with what is in alarm until all of them have cleared. Each has the `name` of the thing from Lattice, the `reading` it was sent with beside its limit, and the `case_id` Dispatch has it on. It reads the last 1,000 messages; one that opened before those shows only once Sigint says something about it again, and one whose cause isn't among them is a row that says what it was `set_off_by` |
| `triage` | Dispatch `GET /cases?state=open&triage=pending` | Alarm cases waiting for someone to accept, decline or merge them, in the order of `cases`, with **Accept**, **Decline** and **Open** (the phone's case page). `no news since` as in `cases`, and a case whose site can't be reached has only **Open** |
| `work` | Dispatch `GET /work?for=<viewer>`, `GET /cases?state=open` | Tasks waiting on the viewer, with the `case` each belongs to, in the order of `cases` after those that are late, and **Claim** and **Done**. `offered` says a step is on its way to someone who hasn't accepted it; claiming one offered to the viewer accepts it. `mark` is something Dispatch put on the step, such as a command that wasn't approved in time. A step at a site that can't be reached says that instead of its buttons |
| `handovers` | Dispatch `GET /handovers?state=offered&for=<viewer>` | [Handovers](https://areed145.github.io/dispatch/explanation/handover/) the viewer offered, or that are offered to them, with **Open** (the phone's handover page) |
| `on_call` | Dispatch `GET /api/on-call` | Who holds each role now, until when, and who is next. `warning` names whoever a page might not reach, as Relay (`GET /api/reach`) knows it: nothing works, no test page arrived yet, or Relay can't say |
| `cases` | Dispatch `GET /cases?state=open` | Open cases. The most urgent come first, and of one priority those that are [losing](#which-case-comes-first) the most. While the site a case came from is quiet (Relay `GET /api/sites`), `no news since` says when it was last heard. A case that another site's Dispatch works says so too while Dispatch can't reach that site (`copied.reachable`). Nothing here can answer it until then, so only **Open** is offered |
| `aside` | Dispatch `GET /shelved`, `GET /deferrals` | [What is shelved or put off](https://areed145.github.io/dispatch/explanation/shelving/), the first to come back first, with **Open** (the phone's list). Not shown by default: add it under `panels` |
| `ahead` | Relay `GET /api/state`; Dispatch `GET /api/on-call`, `GET /shelved`, `GET /deferrals`, `GET /visits`, `GET /notes?for=` | [What is coming in the next 12 hours](../reference/console.md#the-next-12-hours-on-the-phone), what is on already first, with **Open** (the phone's page). Its error says what couldn't be read, and which forecast may be out of date. Not shown by default: add it under `panels` |
| `notes` | Dispatch `GET /notes?for=` | Your [notes and reminders](https://areed145.github.io/dispatch/explanation/cases/#notes-and-reminders) that aren't done, the next to remind you first. Empty with a Dispatch that keeps none |
| `visits` | Dispatch `GET /visits` | [Who said that they are out at a place](https://areed145.github.io/dispatch/explanation/visits/), whose check-in is due first before the others, those of an exercise last. `check_in` says that one is late or missed. **Open** is the phone's list. Not shown by default: add it under `panels` |
| `undecided` | Dispatch `GET /cases?decision_owed_by=<viewer>` | Cases that closed by themselves, because the alarm cleared, before the viewer said [what they decided](https://areed145.github.io/dispatch/explanation/cases/#decisions). Not shown by default: add it under `panels` |
| `retrospectives` | Dispatch `GET /cases?retrospective_owed_by=<viewer>` | Big cases that are over, which ask the viewer [what they learned](https://areed145.github.io/dispatch/explanation/cases/#retrospectives). Not shown by default: add it under `panels` |
| `commands` | Helm `GET /commands?state=pending` | Commands waiting for approval, with **Approve**, **Reject**, **Pause** and **Withdraw** for your own. `with` is the values it would send, such as a temperature, `name` is what Lattice calls the target, and `on hold` says who paused it |
| `changes` | Sigint `GET /ops/waiting-changes`, Dispatch and Helm `GET /waiting-changes` | Changes to an [alarm, a rule, a workflow or a setup that take two people](../reference/console.md#two-people-to-turn-one-off), with **Agree** and **Turn down**. It comes with `commands` by itself where Conn reads one of the three, and the web page shows it only while something waits |
| `holds` | Helm `GET /holds` | [What people have on hold](https://areed145.github.io/helm/explanation/holds/): one command, everything to one thing or everything at a site, with **Lift**. Not shown by default: add it under `panels` |
| `state` | Relay `GET /api/state` | Last values, one row per component, with the quality and age Relay judged |
| `hierarchy` | Lattice `GET /api/ns/<ns>/hierarchies/<name>/tree`, Relay `GET /api/state` | Where things are, opened a level at a time, each with its [last value](../reference/console.md#where-things-are) and how old it is, and how many values a closed place holds |
| `sources` | Relay `GET /api/sources` | Which sources are online, since when, and why one went offline |
| `sites` | Relay `GET /api/sites` | Which sites the hub hears, since when, and when a quiet one was last heard |
| `answers` | Seer `GET /answers` | Seer's latest answers and the lessons they cite |
| `lesson_drafts` | Seer `GET /drafts/lessons` | [Lessons Seer drafted](https://areed145.github.io/seer/explanation/lessons/#drafted-from-a-closed-case) from cases that are over, for anyone to **Check** on the case's page. Not shown by default: add it under `panels` |
| `knowledge_drafts` | Seer `GET /drafts/knowledge` | What Seer would change in [what is known](https://areed145.github.io/seer/explanation/knowledge/) about a thing, for anyone to **Check** on the thing's page. Not shown by default: add it under `panels` |

Choose which show with `panels:` in the config. The web page shows them in that order. The
[terminal console](../reference/console.md) joins them into tabs, so it asks for fewer places to look.

## Which case comes first

Open cases are listed by priority, and so are the steps that wait on you, after those that are late. Of those with one priority, the one that is losing the most comes first, and the rest are newest first.
What a case is losing is Dispatch's `loss`: the sum over its open alerts of what their [alarm records in
Sigint](https://areed145.github.io/sigint/explanation/ops-os/#what-is-lost-while-it-stands) say, in the site's own unit, such as 1,230 bbl/d. It
goes down as wells come back.

It never moves a case past a more urgent one, so production doesn't outrank safety. Without a loss on any alarm record nothing is shown.
Two units can't be compared: on a screen over several sites, only cases in the unit that most of them have are ordered by it.

## When a piece is down

Every panel is drawn at once and on its own. A panel whose neighbor isn't configured says so (`add helm under
neighbors to see this`); one whose neighbor doesn't answer, or answers something that isn't JSON, shows the error. `hierarchy` reads two: without Relay
it still shows the things, and says why they have no values. The other panels are unaffected, and the
`health` panel shows the piece as down.

## Adding a panel

A panel type is a plug-in under the `conn.panels` entry-point group. See [Add a panel](../how-to/add-a-panel.md).
