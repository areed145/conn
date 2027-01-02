# Console

`conn serve` serves Conn's terminal console in the browser at `/`: open `http://<host>:8090/` on a computer or a phone. The
same console opens in a shell with `conn` (see [Command line](cli.md)). It reads Conn's own HTTP API, and sends each
[action](../explanation/actions.md) to the piece that owns it.

![Cases, with the highlighted one in full](../assets/screens/terminal-cases.png)

![Home, with what needs a look, every piece and the first cases](../assets/screens/terminal-home.png)

| Tab | Shows | From the [panels](../explanation/panels.md) |
|---|---|---|
| **Home** | What needs a person, each line a link to its tab, then every piece with its health, then the first rows of the other tabs that have any. What could go off is only under **Alarms** | all of them |
| **Cases** | Every open case: your own steps first, a row each and **to claim** while nobody has it, then handovers, cases that closed before you said what you decided, big ones that are over and ask you to look back, what waits for triage, and the rest. Who is on call is at the end. A case in full says who has its steps | `work`, `handovers`, `undecided`, `retrospectives`, `triage`, `cases`, `on_call` |
| **Alerts** | What is in alarm now, then what cleared lately. The alerts that one set off are counted on its row (**set off**) and fold out under it, so a trip and the 24 alarms after it are one row. The case it is on is shown with it | `alerts` |
| **Alarms** | [Everything that can page you](#alarms) or open a case, whether it is going off or not. There when Conn reads Sigint or Dispatch | none: the pieces that own them |
| **Places** | [Where things are](#where-things-are), with their last values. **Every last value** at the end opens to what Relay has from every sensor, also those Lattice doesn't know | `hierarchy`, `state` |
| **Trends** | A panel for each [thing or reading you pick](#trends), with what each reading is now, what watches it and a chart of its past. There when Conn reads Sigint | none: it is your own |
| **Approvals** | Commands that wait for a yes, changes that wait for a second person, then what people have on hold | `commands`, `changes`, `holds` |
| **System** | Whether everything works, with what doesn't at the top: people whom pages don't or might not reach (each once, with their roles), sites, pieces and sources | `health`, `sites`, `sources` |
| **Seer's answers** | Seer's latest answers | `answers` |

A tab is there when the config has at least one of its panels. A panel from another package has a tab of its own, after these. A
column with nothing in it isn't shown.

**Home** is the front door to Ops OS: a click or tap on a piece's name goes to that piece's
own console. The links come from [`OPS_OS_LINKS`](configuration.md), and `0` lists them from any tab, here and in every
other piece's console. A hollow dot is a piece Conn has a link to and doesn't read, so it can't say whether that one is up.

The highlighted row is shown in full below its table. For a case or a step that is the whole case: what to do and why
it matters, all of its steps with who did each and what is still to come, what set off with it, the live values of what it is about, and what happened, from Relay. For a
command it is the same from Helm.

A title that begins with **Exercise:** is about a made-up project, such as a synthetic site beside a real house. Nothing in it is happening. It comes after everything real, however urgent it is.

The keys at the bottom are the ones the highlighted row takes.

| Key | Does |
|---|---|
| `1` to `9`, `[` `]` | A tab; the one before, the one after |
| `↑` `↓`, `tab` | Move; to the detail, to scroll it, and back |
| `/`, `esc` | Show only rows with these words; clear that |
| `N` | Another [project](#projects), or all of them, where the pieces work several |
| `0` | Go to another piece |
| `h` | In Places: the [next hierarchy](#where-things-are), where there are several, such as routes instead of equipment |
| `M` | [The map](#the-map), on the place of the highlighted row |
| `W` | [Charts](../how-to/charts.md) and [widgets](../how-to/show-a-widget.md), in a browser. Only where the config has them |
| `r`, `?`, `q` | Refresh, show the keys, quit |
| `a`, `x`, `m` | On a case to triage: accept it, decline it as a false alarm, or merge it into another |
| `o` | On an open case: hand off its step, whoever has it. To `queue:NAME` or `agent:NAME` it goes at once, which frees a step whose assignee is away; only who has it can offer it to a person |
| `e` | On a case that waits [until everything is back](https://areed145.github.io/dispatch/explanation/cases/#until-everything-is-back): close it now, and say why |
| `c`, `d` | On a step of yours: claim it, or complete it with what its form asks for. A step that asks what you decided lists its options: type one's number, or your own words and why |
| `v` | On a case after triage, or one that closed before you said: say [what you decided](https://areed145.github.io/dispatch/explanation/cases/#decisions) and why. The case then shows it, with what it rests on and whether it followed the playbook |
| `b`, `n` | On a big case that is over: [look back on it](https://areed145.github.io/dispatch/explanation/cases/#retrospectives), or say that there is nothing to learn. It shows what happened, and asks for the lesson, why, and what is left to do, with `;` between two |
| `g` | On Cases: say which cases are big enough to ask for that. Typing what the config file says goes back to it |
| `a`, `x`, `w` | On a handover: accept it, decline it, or withdraw your own |
| `a`, `x`, `p`, `w` | On a command: approve it, reject it and say why, pause it, or withdraw your own |
| `l` | On something on hold: lift that, and say why. For [someone else's work](#working-on-equipment), say how you know that nobody is at it |
| `a` | On Seer's answers: ask a question |
| `n` | In Alarms: make [a new alarm](#a-new-alarm) |
| `d` | In Alarms: [describe an alarm to Seer](#describe-it-to-seer), which drafts it |
| `y` | In Cases and Alerts: [why](#why-an-alarm-went-off), what moved around the alarm and what moved first |
| `→`, `←`, `enter` | On an alert that set off others: show those under it, or fold them away |
| `o` | On an alert whose case is open: go to that case, to accept or work it |
| `s` | In Cases and Alarms: [how each kind of case is worked](#workflows), and change it |
| `e`, `o`, `u`, `l`, `x` | On an [alarm](#alarms): change it, turn it off or on, go back to the original, run a trial another week, remove it |
| `a` | On a thing in Places: [ask for a command](#asking-for-a-command), when you are signed in |
| `c` | On a thing in Places: a panel about it, or one of its readings, in [Trends](#trends) |
| `→`, `←`, `enter` | On a thing in [Places](#where-things-are): open it, close it, or whichever it isn't |
| `o`, `enter` | On a piece: open its console |

Each action asks before it is sent. The owner's refusal is shown in its own words, and an owner that doesn't
answer in time is not taken for one that refused.

The console redraws a panel when Relay says it changed ([Live updates](../explanation/live.md)), and every 15 seconds.

## Projects

Where the pieces work several [projects](https://areed145.github.io/relay/ops-os/projects/), such as a home and an exercise about an
oilfield, every tab shows one of them, and the line at its top says which. `N`, or a tap on that line, lists them all with how many
cases are open in each. While you look at another, the line says so when one that is real has something open; an exercise doesn't
call, but its count is in the list. With one project there is no line and no key.

The choice is one for all of Conn. Pick a project here, on the web page, on the map, on the phone's page or in its settings
(`/m/#/settings`), and the others show it too, now and the next time. The browser keeps it, so another browser or phone has its own, and a
console in a shell keeps one in `~/.config/conn/trends.json` for each Conn. Until you pick one, and when the one you picked is gone, Conn
shows the project its own site is in. A console that is already open in another tab shows the new one once you reload it.

- **System** lists the pieces whichever project you look at, because one set of them works all.
- A row that says no site, and that its owner can't place, is in all of them. Nothing is ever in none.
- A case or a command that a link opens shows whatever project it is of. So do **Trends** and the search for a thing.
- The web page, the map and the phone's page have the project's name at the top of every page, which opens the list. An exercise's name is
  marked, so nobody takes it for home. Picking another on a page about one thing, such as a case, goes to the first page.

Conn asks each piece which projects it has (`GET /api/projects`, Sigint's `GET /ops/projects`) and keeps no list of its own. The web page, the map and the phone's page call each one by its `label` in Lattice, such as *Ocant* for the
namespace `offshore`, and by the namespace where it has none. The terminal console shows the namespace.

## Where things are

The `hierarchy` panel is Lattice's hierarchy (a house, its floors, rooms, devices and sensors, say), with Relay's last value of
each thing and how long ago it came. It is here and on the phone, at `/m/#/places`.

![Where things are, on the phone](../assets/screens/phone-places.png){ width="320" }

| It says | It means |
|---|---|
| **good**, **uncertain**, **bad** | What Relay makes of the value, with its reason. A sensor Home Assistant calls unavailable is bad, until that expires too; one whose site is quiet, or that is later than expected, is uncertain |
| **no news** | Nothing came for so long that Relay's value has expired, or all of them for a thing that measures several. The last one still shows, in gray. Many things only send a value when it changes, so a light that stayed off says this too |
| **no value yet** | Relay has none under this thing's Lattice id, though other things of its kind send them. When Relay has no values for anything here, everything at the end of a branch says it |

Lattice can have several hierarchies of the same things: what is part of what, whose route each is on, which gate it is behind. One shows at a time, and the physical
one is first. Above the places on the phone is a button for each, with what it says under them. The terminal has their names on the table's edge, and `h` goes to the next.
Where there is only one, or several projects are shown together, there is no switch.

A closed place counts what is inside, so a room says that one of its sensors is bad before you open it. A filter looks only at what is open. A thing with two parents, such as
a sensor that is part of a freezer and named for the garage, is under both and counted once. The page keeps what you opened, for each
project and hierarchy, until you close the tab.

## Everything about one thing

A thing's page on the phone (`/m/#/thing/<id>`), which a name in Places, on the map, in a case or in the search opens, is what every piece
has to show about it, as cards. Each says which piece it is from, and its rows open the case or the thing that they are about. Conn keeps none of it
and knows none of the cards: a piece that starts to offer one
[in the shape every piece uses](https://areed145.github.io/relay/reference/cards/) has it here without a change to Conn.

| Where | What is there |
| --- | --- |
| At the top | What needs a person: the open cases about it, and about what is in it |
| Then | What is known: where it is, what is in it, what it is connected to, its past cases |
| At the end | What to look up: its details, each with the source that says so, and its key in each source |

A card with nothing in it isn't there. A piece that can't answer is named at the end, and the rest of the page is as it was.

## The map

The first page on the web, at `/map`, on a computer and a phone: where the trouble is, what it affects, who is on it and what needs you. It fills
the page, and everything else lies over it. It is a real map: things have their latitude and longitude in Lattice, as a point, a line or an area,
and you can drag it, zoom it and find yourself on it.

![A made-up oilfield: the figures and the layers over the map, and what needs you beside it](../assets/screens/web-map.png)

![The same on a phone, with what needs you folded](../assets/screens/phone-map.png){ width="320" }

- **The figures** at the top count the open cases: all, **Yours**, **Urgent or high**, **Late**, **Nobody has it** and **To triage**. Tap one to leave
  only those on the map and in the list, and again for all of them. **Out there** counts who said that they are out, and goes to that list. It is
  there only where a site keeps it. A `+` after a number means that it may be more: Conn asks for the steps of the 40 most urgent cases.
- **Needs you** is beside the map, or a sheet at the bottom of a phone: your own work first, then commands that wait for a yes, the other open cases,
  alerts that no case is open for and what is on hold. Each case has its number on the map, who has its next step and by when. Point at one to
  see a ring around its place. Choose it to go there and see what it reaches.
- **A spot** is an open case beside what it is about: red for urgent or high, amber for normal, blue for low. Cases that would overlap are one spot
  with how many they are, such as `×12`, and a tap comes closer. A clock on it says that one is late.
- **A triangle** is a person who said that they are out there, by their first letter. It is red when they are late to check in.
- **A new case** is ringed for a few seconds, and stays marked as new in the list for two minutes.
- **Choose a place** to have it at the top of **Needs you**: what is open there and in what is inside it, what reaches it, and who is out there.
  A tap near it or on its name is enough: the closest thing within a finger's reach is meant. Where no thing is near, a shape of a map file, such as
  a lease, says what it is and which file it is from.
- **Layers** and **Needs you** fold away, and this browser keeps how you left them. On a phone both start folded.
- **A thing's mark** is the worst that is so there. Places too small to show what is in them are one mark until you come closer.
  Something that lies away from the place it is in always has a mark of its own.

    | Mark | It means |
    |---|---|
    | `▲` red | In alarm |
    | `△` red | An alarm that another set off |
    | `△` amber | An open case reaches it |
    | `‖` | On hold |
    | `?` | Everything there has gone without news |

- **Layers** are switched on and off under the figures: the cases, the people, each kind of thing, what depends on what, and map files that Dossier has read, such as roads or leases.
  On a phone, what depends on what shows only for the place or the case that you have chosen.
- **What moves**, such as aircraft, shows as an arrow with its name and where it has just been, for each sensor that sees some. Tap one for its
  height, speed and the rest. Two sensors that see the same one make one mark. It fades when its sensor is late, and goes when the sensor is
  silent. The [properties](#what-a-sensor-sends) are the sensor's own.
- **A background** of streets or photos is there only if [your config names one](configuration.md#map-backgrounds), because the service it
  comes from sees which area you look at.
- Keys: `1` to `9` a case, `f` all of it, `+` and `-` zoom, `l` the layers, `w` what needs you, `esc` lets go.

A thing with no place of its own, such as a gauge, counts where it is: on the nearest thing around it that has one.

### What a sensor sends

Any thing in Lattice can be a sensor: Conn draws the points in its last value in Relay, when that value's `attributes` are a GeoJSON
FeatureCollection. These properties have a meaning on the map, and the others are listed as they are:

| Property | What the map does with it |
|---|---|
| `track` | The sensor's own name for it, which tells it from the others |
| `label` | The name beside the mark |
| `address` | What two sensors that see the same one both know it by, so that it is drawn once |
| `heading_deg` | Which way the arrow points, 0 being north. Without it the mark is a dot |
| `seen_s` | How old its place is. Of two sensors the fresher one is drawn |

A name that ends in a unit is shown with it: `altitude_ft`, `speed_kt`, `climb_fpm`.

### The map in the terminal

`M` opens a simpler map on the highlighted row's place. The arrows go to the next thing that way, `tab` to the next
trouble, `1` to `9` to a case, `+` and `-` zoom, `f` shows all of it, `enter` opens the case and `o` opens the real map in a browser. What moves and map files are only on the real one.

## Alarms

![Everything that can page you, with one in full](../assets/screens/terminal-alarms.png)

Everything that can page you or open a case is in one list by name, with when it goes off and who hears. What is going off now comes
first, and the rules that say who hears come last. It doesn't matter where each
came from: made by a person, set in Sigint's assets file or a site's setup, one of Dispatch's page rules and triggers, or Relay's watch
on a piece of Ops OS. The highlighted one in full also has why it matters, what to do, and the steps of the case it opens. What is in
alarm now is under **Alerts**.

| Key | Does |
|---|---|
| `n` | Make [a new one](#a-new-alarm) |
| `e` | Change it: its limit, how long it waits, how the page is worded, who hears. What can change depends on the alarm. A door or a switch has no number to set |
| `o` | Turn it off or on. Off first says what else goes quiet with it. On an alarm on trial, it ends the trial and turns it on |
| `u` | Go back to the original. There when somebody changed it |
| `l` | On an alarm on trial: run it another week |
| `x` | On an alarm that a person made: remove it, with who hears about it |

The owner of each keeps the change, and refuses one that nobody would hear or that somebody else changed first. The form then says why
and keeps what you typed. The site's own setup is never written over.

### A new alarm

![The form for a new alarm](../assets/screens/terminal-alarm-new.png)

`n` makes an alarm. Pick what it watches by part of its name, then say when it is wrong, what that means and who hears. The page's words
fill themselves in until you type your own. Without **What to do** it is a quiet page, with no sound and no case.

`enter` tries it on the past week and shows when it would have gone off:

![The past week with the limit, and the one time it would have gone off](../assets/screens/terminal-alarm-try.png)

Nothing is saved until you choose there:

- **Turn it on.** It counts from now.
- **Quiet trial for a week.** It watches and nobody is told. `enter` lands here instead when the alarm couldn't be tried, or would go off
  more than once a day.
- **Save as a draft.** It does nothing until you finish it with `e`.
- **Change it.** Back to the form, as you left it.

### More than one condition

**Add a condition**, under when it goes off, asks for another reading and when it counts: above or below a limit, on or off, and for how
long. It can also be when that is *not* so: a warm freezer, unless its lid is open. Each one is a line in the form, and `enter` on it changes
it or leaves it out. With more than one, **It goes off when** says whether all of them have to be so or any one is enough. An alarm watches
things in one namespace, and holds up to 12 conditions.

![A freezer that is too warm, unless the door is open](../assets/screens/terminal-alarm-conditions.png)

### Describe it to Seer

`d` in Alarms, with Seer among the pieces, takes a sentence: "tell me if the front door is open for an hour while we're away". Seer turns
it into a [draft](https://areed145.github.io/seer/explanation/drafts/), which opens in the same form. That can take a minute. What you didn't
say is marked **not said**, what Seer chose or worded is marked **Seer's guess**, and a mark goes once you set the field. A condition with
something to look at says **check it**. What isn't in the alarm is at the top of the form, and again before you turn it on. If Seer didn't find what to watch, you
pick it and the rest is filled in. Seer can't turn it on. If Seer is away you keep the sentence, and `n` works without it.

![The form as Seer filled it in](../assets/screens/terminal-alarm-seer.png)

### Leaving and changing

`esc` leaves the form, and `n` goes on where you left it, the newest first, until you close the console. A saved draft stays.

`e` on an alarm that a person made opens the same form, and saving it keeps the alarm on. One made over Sigint's
API that says more than the form can show isn't changed here, because saving would lose the rest.

### Two people to turn one off

A site can list [alarms that one person can't turn off](https://areed145.github.io/sigint/explanation/ops-os/). On such an alarm,
turning it off or making it looser asks why and for how long (`4h`, `2d`; empty is the longest the site allows). Nothing changes until
somebody else agrees: the change is under **Approvals**, where `a` agrees and `x` turns it down or takes back your own.

On the phone the same is on the alarm's page and under **Commands**. While the alarm is off or looser, its page, the page of its thing,
**Shelved and put off** and the handover say who did it, who agreed, why and until when. Then it comes back by itself. To turn it on
again for somebody else, say why. An alarm that a person made can be listed too: changing it to miss more, or removing it, asks why and
waits the same way, and has no end.

[Dispatch](https://areed145.github.io/dispatch/explanation/shelving/) and [Helm](https://areed145.github.io/helm/explanation/policies/)
have lists of their own, and what waits there is in the same place under **Approvals**:

- Turning a listed rule off or making it quiet, which asks why and for how long, and sending it to others.
- Turning on other steps for a listed workflow, which asks why. A draft is anybody's.
- Shelving a listed alarm, or putting it off. Whoever asked can return it at once, and anybody else says why.
- A site's setup that loosens any of this, or a listed policy.

A change that waits says so when it is sent, and nothing is different until somebody else agrees. Where nothing is listed, none of this
shows.

## Why an alarm went off

![A freezer that warmed up, its power that had stopped before, and the garage door](../assets/screens/terminal-story.png)

`y` on an alert or a case shows what moved around its alarm, all on one time axis, and one sentence on what moved first. That is an order in
time, not a cause.

The reading in alarm is on top. Under it is what else moved: on the same thing, on what it is part of or depends on, in the same place, and
on what depends on it. A reading of another thing says why it is there, and **not watched** means that no alarm reads it. Many alike things
come as a row each, the first to move on top:

![A compressor that tripped, and the 24 wells that lost their gas](../assets/screens/terminal-story-many.png)

The numbers over the charts are the moments listed under them. Moments too close to tell apart share a mark, such as 2-4.

| Key | Does |
|---|---|
| `a` | Accept the case, when it waits for triage |
| `w` | Make [an alarm](#a-new-alarm) on a reading that moved and that nothing watches |
| `+` | Add a reading: one that Sigint looked at, or any other by name |
| `-` | Take out the one you added last |
| `r` | Ask again. While the alarm goes on it does so by itself, once a minute |
| `esc` | Back |

[Sigint](https://areed145.github.io/sigint/explanation/ops-os/#explain-an-alert) picks the readings, from what Lattice says is around the
thing. It has to be one that has a historian to read. An alarm of another site's Sigint isn't explained here.

## Asking for a command

![Setting a thermostat: Helm has looked at the value, and nothing is sent yet](../assets/screens/terminal-ask.png)

`a` on a thing in Places shows what [Helm](https://areed145.github.io/helm/) offers you there, and why it wouldn't do some of it now. Pick
one, read what will happen, and press its button. Enter in a field sends nothing. When a command takes a value, Helm first says what it
would do with yours, and other values are looked at again.

Then the screen follows the command until Helm says how it ended. Where your own approval is enough, `a` gives it there, and `x` withdraws a
command that still waits. You can leave: one that waits is in Approvals, and the thing's own screen has its last few under **Before**.

**Nothing is sent twice.** When there is no clear answer, the request may have arrived all the same, so the screen says so and points to
**Before**, where it shows if it did. After a sign-in that ran out, nothing was sent: open the console again and ask there.

### Working on equipment

The same screen has the holds on a thing, and three more keys:

| Key | Does |
|---|---|
| `w` | **I'm working on it**: nothing in Ops OS switches the thing or anything in it until you say you're done. It says how many things that are. Alarms go on |
| `p` | Pause it: no command to it runs until someone lifts that |
| `l` | Lift a hold, your own first: with more than one, Approvals has each. Your own work needs no reason. For someone else's, ask them, then say how you know that nobody is at it |

Where a site asks [two people](https://areed145.github.io/helm/explanation/commands/#holds-for-work-on-equipment) before somebody else's hold for work
comes off, the first `l` leaves it on and says so. The hold then shows who was first and why, and another person's `l` lifts it.

Starting equipment again after it tripped or was shut down takes more, where the site's policy says so. The form then has a box for each thing
to be sure of, such as that everybody is clear, and asks why it stopped. Whoever approves it with `a` gets the same boxes. Nothing is sent before all are ticked.

It is not a lock: a switch on the wall still works, so isolate the equipment first. Helm decides who may lift a hold, and its answer shows as
it is. When there is no clear answer, look at what the screen says is on hold before you try again.

Only a person who [signed in](../how-to/sign-in.md) is offered this. A console with the shared token isn't, nor is one that runs with
`--read-only` or `--no-approvals`.

## Workflows

![A workflow with a new step in its draft](../assets/screens/terminal-workflows.png)

`s` in Cases or Alarms shows how each kind of case is worked: what opens it, then each step with who has it, how long they have and what
happens when time runs out. In Cases it opens at the kind that the highlighted case is of. `enter` on a workflow goes to its steps, and
`tab` goes back.

| Key | Does |
|---|---|
| `e` or `enter` | Change the step: what is to be done, who does it, how long they have, and who gets it after that |
| `a` | Add a step after this one |
| `<`, `>` | Move the step earlier or later |
| `x` | Take the step out |
| `o` | Turn the draft on, after a question that lists what it changes |
| `u` | Drop the draft. Without one, go back to the site's own steps |
| `r` | Ask Dispatch again |
| `esc` | Back to the console |

Every change goes into a draft that Dispatch keeps, so nothing follows it until you turn it on. Steps that the draft changes are marked
**new**, **changed** or **moved**. Under the steps is what Dispatch says of the draft: what keeps it from being turned on, and what to
think about first, such as a role that nobody holds. Cases that are open keep the steps they have.

If someone else saves in between, the form keeps what you typed and says so, and saving again adds yours to theirs. Seer's draft from a
sentence is on the [phone's page](#how-cases-are-worked-on-the-phone).

A step that is worked [at the same time as others](https://areed145.github.io/dispatch/explanation/processes/#several-teams-at-once) says so, with the
part it is in. A step added between two of those joins the part of the one before it. The parts themselves are set in the site's own file.

## Trends

![Five things with their readings, what watches each and a chart of the one that matters](../assets/screens/terminal-trends.png)

Each panel is about a thing you picked: a freezer, a room, a well. It lists the thing's readings and those of what is in it, each
with its value now and how it is watched, above a chart of the last day. A panel can also be one reading.

| Mark | It says |
|---|---|
| Red dot | An alert is open about it, or it is past its limit |
| Yellow diamond | It moved: it isn't as it was for most of the day. Sigint judges that as it does when it [explains an alarm](#why-an-alarm-went-off) |
| Green dot | An alarm or a detector watches it, and it is fine |
| Hollow dot | Nothing watches it, or what does isn't on in the mode the site is in now |

What has an alert or is past its limit comes first, then what moved, then what is watched, and the first is charted. When another
reading gets an alert or passes its limit, the panel charts that one at the next look. The last line says how many of the readings are
watched, or the alert about the one that is charted.

| Key | Does |
|---|---|
| `a` | Add a panel: type part of a thing's name, pick it, then all of it or one of its readings. `c` on a thing in Places does the same for that thing |
| `space` | Chart the thing's next reading |
| `p` | Pin the reading that is charted, or let go of it. A panel with pins shows only those, and one you go to with `enter` in the large view until you go to another. It says so when another of the thing's readings needs a look |
| `x` | Remove the panel |
| `<`, `>` | Move the panel one place earlier or later |
| `t` | The last hour, day or week, for all of them |
| `enter` | One panel over the whole screen. A thing's has all of its readings: go through them to see the past and the alarms of each, `p` pins, `enter` charts it in the panel, and `w` makes an alarm on one that nothing watches |
| Arrows, `tab` | Go to another panel |

**What you see**

- **How it is watched** is beside each reading where there is room: "above 15" is its limit, "silence" is an alarm for when it stops
  reporting, "trend" is one that goes by where it is heading, and "part of an alarm" is one of several conditions.
- **A room** has the readings of the devices in it. A house has those of its rooms, but not of the devices in them.
- **A faint dotted line** in a chart is a stretch with no readings, at the last value before it. A door or a switch only says
  something when it changes, so it is drawn as it was left.
- **"since 14:10"** under a panel is when its last reading came, if that is a while ago for the time the chart shows.
- **"alarm above 15 °F"** is an alarm that goes off by that value alone. **"warns before it is above"** is one that goes by where the
  trend is heading, and **"part of an alarm"** is one of several conditions, so being past those isn't shown as red. **"not in
  away"** means that alarm doesn't apply in the mode the site is in now. Paused alarms and ones on trial have no line.
- **A limit far from the readings** is only in words, because its line would flatten the chart.
- The charts are read again each minute, and by `r`.

**Your panels are kept** in your browser, for each browser apart, or in `~/.config/conn/trends.json` when you open the console
with `conn` in a shell. Conn's server doesn't have them. The [config](configuration.md) can say which ones a person starts with who
hasn't arranged any. There can be 24.

A Sigint without `GET /ops/things` can't say what watches a reading or what is in a room. The panels then have the thing's own
readings and their charts, and the last line of the screen says to update it.

![Trends on a phone](../assets/screens/terminal-trends-phone.png){ width="320" }

## In the browser

- **Addresses.** Each tab has its own (`/#cases`, `/#system`), for bookmarks and links. A reload comes back to it. A panel's name
  works too: `/#triage` opens Cases.
- **Times** are in the browser's time zone.
- **On a phone,** tap a tab, a row or a key in the footer, and swipe to scroll. The bar at the bottom has the keys a phone
  lacks. `?fontsize=11` in the address fits more on the screen.
- **Sign-in.** When Conn has a `CONN_TOKEN`, the page asks for it once and stays signed in for 30 days.
- **Open to anyone.** `http.console_sign_in: false` skips that, for a network where everyone may look, and so does
  having no token at all. Such a console only shows things. With `http.console_act: true` whoever opens it can also
  accept, decline, merge, claim, complete, hand off, answer handovers and ask, all as Conn's `viewer`. It never offers to approve,
  reject, pause or lift: for those use the web page, the phone's page, or `conn` in a shell.
- **Where people [sign in](../how-to/sign-in.md) with a provider,** the page goes through that sign-in in place of the token, and the
  console reads and acts as that person, approvals too. When the sign-in runs out, an hour with Pocket ID, the page goes back through
  the provider and opens the same tab again; what was typed and not sent is lost. With `http.console_sign_in: false` it stays open to
  anyone and only shows things, and it needs a `CONN_TOKEN` to read with; without one `/` goes to the web page.
- **Behind a proxy,** pass WebSockets and the `Host` header on. See [Open Conn from outside](../how-to/outside.md).

![The console on a phone](../assets/screens/terminal-phone.png){ width="320" }

`http.consoles` limits how many can be open at once, and `http.console: false` turns the served console off (see
[Configuration](configuration.md)).

## The web pages

`/web` goes to [the map](#the-map), or to the panels where Conn reads no Lattice, since nothing says where things are there. The panels are at `/panels`, all on one page. The phone's page is at `/m/`: the triage queue, your work, and one case or
command from a page's link. Both list the pieces with their health and a link to each.

The header of each has Conn's pages, **Map**, **Work**, which is the panels, **Alarms**, **Places** and **Terminal**, and the views of its [Grafana](../how-to/charts.md), where it has one. The views and the
map have the same. The terminal fills its page and has no header: the browser's back button leaves it.

Where the config names [widgets](../how-to/show-a-widget.md), the web page shows them after its panels, and the phone under **Widgets**.

Under the triage queue, **Your work** lists the steps you have, what is escalated or most urgent first, so a case you
accepted stays there until it is closed, also while no step of it is yours, as while Seer has the one before. **For
anyone with your role** lists the steps nobody has taken yet. **Open cases** has every open case, whoever has it.

When several teams work a case at once, its page lists each team's step, with who has it and until when. The buttons are for your own step, and a tap
on another moves them there. **I'm on it** takes a step that nobody has yet. The terminal lists the same steps, yours first.

On the phone, a step that asks what you decided has a button for each of its options, and room for something else. **Say what you
decided** is on any case you work, and cases that closed before you said are listed above the triage queue.

A big case that is over is listed there too. Its page shows what happened, and asks for the lesson, why it happened and what is left to
do. Any other case that has ended has **Write down what you learned**. The next case like it has the lesson at the top, under **Learned
before**. Which cases are big is under **How cases are worked**, and you can change it there.

A lesson that an agent says it learned waits for a person too. It is listed on the first page once the panel `lesson_drafts` is on, and opens on a page of
its own.

The page of a thing has [what is known about it](https://areed145.github.io/seer/explanation/knowledge/) and what each statement rests on. A change that Seer
drafted is there to accept, reword or decline, and is listed above the triage queue once the panel `knowledge_drafts` is on.

![A step that asks what you decided](../assets/screens/phone-decision.png){ width="320" }

### Limits in documents, on the phone

A drawing or a list of settings says what a reading should stay above or below, such as where a tank trips. When Dossier has read some,
the phone's **Alarms** page links to them and says how many aren't as Sigint has them (`/m/#/document-limits`). A tap shows what the document says and
where, what Sigint has, and the two answers: take it, which changes Sigint's alarm or drafts one where it has none, or leave Sigint's as it is,
with why. [Sigint keeps the answer](https://areed145.github.io/sigint/explanation/ops-os/#limits-that-documents-give), and asks again when the
document gives another value. This is on the phone's page only.

### The nearest camera, on the phone

Where the config lists [cameras](../how-to/show-a-camera.md), a case's page has **Nearest camera** under its buttons. It shows the picture from when the alarm went off,
where something recorded it. **See it now** gets one from now, only while the case is open, and **Live video** or a tap on the picture opens the camera's own page. A camera that
doesn't answer says so, and the rest of the page waits for none. This is on the phone's page only.

The page of a camera itself has the same button under **What it sees**, where its `page` is `true` in the config.

### What documents say, on the phone

The page of a thing has **In documents** where Dossier has read any that name it, such as its work orders, its procedure and the equipment list,
each in the document's own words. The last rows of a table come first. A drawing has **See it there**, which opens its page with the thing
marked (`/m/#/paper/<version>/<page>/<thing>`), and **Show the whole page** shows where that is on the sheet. A case's page has the same about the
first thing it is about, folded. Conn keeps none of it, and a name that Dossier isn't sure of is settled there. This is on the phone's page only.

### Alarms on the phone

**Alarms**, in the list at the foot of the phone's first page (`/m/#/alarms`), lists everything that can page you or open a case, by
name, with when it goes off and who hears. **Going off now** is on top. It can come a few seconds after the rest, since
Sigint has to look, and the page says so while it asks or when it can't be known. The alarms come next, and it doesn't matter where each came
from: made on this page, or set in Sigint's assets file or a site's setup. **Who is told** is last: Dispatch's page rules and triggers,
each of which tells someone when it hears something. "Door opened" is one of those, and so is what turns Sigint's alarms into cases.

The same alarm on four things or more, such as a limit on every well's casing pressure, is one card that opens to each of them. **Find an
alarm** looks in the names, what they watch, when they go off and who hears, and shows each by itself.

The pieces of Ops OS are in it too: "Sigint stopped" goes off when Sigint hasn't worked for two minutes. Relay
[watches them](https://areed145.github.io/relay/how-to/operate/#when-a-piece-stops). For most, Dispatch opens a case. Relay pages
by itself for what no case can be opened about, such as Dispatch.

![Everything that can page you](../assets/screens/phone-alarms.png){ width="320" }

Tap one to change it: turn it off or on, move a limit, wait longer, word the page differently or send it to someone else. What
can change depends on the alarm. A door or a switch has no number to set, and a trigger can only be on or off. **Turn it off** asks once
more, and says what else goes quiet with it. **Go back to the original** takes your change away. The site's own setup is
never written over, so sending it again keeps your change. The owner of each keeps the change, and refuses one that nobody would hear
or that somebody else changed first.

![An alarm that somebody changed](../assets/screens/phone-site-alarm.png){ width="320" }

What reaches you some other way isn't here, such as a notification that Home Assistant sends by itself.

**New alarm** asks for:

1. **What.** A thing, by name, then one of its readings if it has several, then when it's wrong: below or above a limit, falling or rising toward one,
   on or off too long, or silent. A door is worded open or shut, and a lock locked or unlocked, for a lock of its own (`lock.front`) and
   for a sensor on one (`binary_sensor.front`), which read the other way round. In the list, a draft on a
   lock says on or off until it is opened to be finished. A lamp, a switch or a door that said nothing yet
   is taken for on or off, and anything with a unit for a number; a link below changes it. The form says how much later than your time a
   page can come, which is how often Sigint looks.
2. **What it means.** What the page says, why it matters, what to do, how bad it is and how long there is. With nothing to do,
   it can only be a quiet page.
3. **Who hears.** A loud page, which opens a case, or a quiet one, to a role that somebody holds.

With Seer among the pieces, the first step also has **Describe it**: "tell me if the front door is open for an hour while we're
away". Seer turns that into a [draft](https://areed145.github.io/seer/explanation/drafts/), which opens in the same form. What you
didn't say is marked **not said**, what Seer chose or worded is marked **Seer's guess**, and a mark goes once you set the field.
What isn't in the alarm is listed at the top, and again before you turn it on. The marks last while the form is open. Seer can't turn the draft on: you go through the steps and do that. If Seer didn't find
what to watch, you pick it and the rest is filled in. If Seer is away the page says so, and the form works without it.

![The form as Seer filled it in](../assets/screens/phone-alarm-seer.png){ width="320" }

Then it says how often the alarm would have gone off in the past week, and when. Nothing is saved until you
choose what to do with it:

- **Turn it on.**
- **Run a quiet trial for a week.** It runs on live readings and nobody is told. Its page lists when it would have gone off, and
  there you turn it on, run it another week, change it or remove it. It never turns itself on, even once the week is over.
- **Save as a draft**, also from each step before. Sigint keeps it as far as it came, and it does nothing until you finish it.
  While it is a draft, **Watch something else** changes what it is about.

When one reading isn't enough, **Add a condition** joins another to it: "front door open for 10 minutes, and below 32 °F outside,
unless the heat tape is on". The alarm goes off when all of them are so, or any. Each has its own time. The try draws every
reading, and the alarm's page shows each condition as Sigint last saw it. A number counts for 2 hours after it was read, and a door or a switch
until it says otherwise. A sensor that has been silent for longer neither sets the alarm off nor clears it, and the page says so.

![An alarm with more than one condition](../assets/screens/phone-alarm-conditions.png){ width="320" }

An alarm that is on can't go back to a draft or a trial, because it would fall silent unseen. Until you save it, a half-made alarm
stays in the browser tab.

![Trying an alarm on the past week](../assets/screens/phone-alarm-try.png){ width="320" }

![An alarm on trial](../assets/screens/phone-alarm-trial.png){ width="320" }

**Only in these modes** makes an alarm for some of the site's operating modes, such as motion inside while it is away. The names are the
site's own, and are there once Relay has said which mode it is in; with none picked the alarm always counts. A thing
with modes of its own, such as a well that is producing or in workover, has them listed apart, and so has anything that is part of it:
the form says whose they are. In any other mode what it
finds is kept and nobody is told, and the alarm's page says it is held back. What still goes on when the mode changes is told then.

![An alarm for one operating mode](../assets/screens/phone-alarm-modes.png){ width="320" }

An alarm made over Sigint's API that says more than the form can show, such as a band with two limits or conditions within conditions, is listed and can be removed
but not changed here. It needs `lattice`, `sigint` and `dispatch` under `neighbors:`
(see [An alarm has two owners](../explanation/actions.md#an-alarm-has-two-owners)).

### Who is out, on the phone

Where a site [keeps it](https://areed145.github.io/dispatch/explanation/visits/), **Who is out** (`/m/#/out`) lists who said that they are at a place, until when,
and when they check in next. There you say that you are all right, that you have left, or that somebody else is going out, by name. Whoever hears from
somebody else, such as on the radio, says so for them. A case says who said that they are where it is, and a step to find somebody has the same two buttons.
The list has every project's, whichever you look at, with the real ones first. Nobody is looked for: an empty list means that nobody said so, not that nobody is there.

![Who is out, on the phone](../assets/screens/phone-who-is-out.png){ width="320" }

### The next 12 hours, on the phone

**The next 12 hours** (`/m/#/ahead`) puts what is coming on one strip and in one list: a weather warning, the next change of shift, a shelved alarm that comes back, a
repair that is due, who checks in and until when they are out, and your own reminders. What is on already comes first. Each row opens where you can do something about
it, such as the case. The first page has the most pressing of them beside the way there: a missed check-in, then a severe warning.

Conn only puts them in order. A forecast is there when Relay [takes one in](https://areed145.github.io/relay/explanation/bridges/#weather-warnings), and Dispatch
knows the rest. The page says when no forecast comes in, when the last one may be out of date, and what couldn't be read, so an empty list isn't
taken for a quiet night.

![The next 12 hours, on the phone](../assets/screens/phone-next-12-hours.png){ width="320" }

### Run a method, on the phone

With Seer among the pieces, **Run a method** (`/m/#/methods`) lists the
[calculations](https://areed145.github.io/seer/explanation/methods/) that the chosen project is offered, such as whether the deicing
fluid lasts. Pick one, find each reading by the name of its thing, and say from when to read it. The page shows from when to when
there are readings, and the last one, before you run anything. What you leave empty under **More you can say** is Seer's own default.

The answer is a sentence, then its range, how it was worked out and what that assumes, and the readings it used. When there is too
little to go on, it says what is missing instead. No model is asked, and nothing is changed or kept: the form stays in this browser
tab only. Conn reads the readings with your own access, so nobody gets an answer from readings they may not see.

![A method's answer, on the phone](../assets/screens/phone-method.png){ width="320" }

### Practice, on the phone

Where a made-up site's simulator is in the config, **Practice** (`/m/#/practice`) lets you [take a seat there](../how-to/practice.md),
answer what goes wrong, and see how it went beside the answer key.

![How a practice went, on the phone](../assets/screens/phone-practice.png){ width="320" }

### How cases are worked, on the phone

`/m/#/measures`, **How alarms are handled** on the phone, shows [how the last day, week or month went](../explanation/measures.md).

`/m/#/processes` lists the processes a person may change, and each is drawn from top to bottom: who has each step, for how long, and
what happens when time runs out. Tap a step to change it, or **+** to add one. Changes go into a
[draft](https://areed145.github.io/dispatch/explanation/processes/#changing-one-on-a-screen) in Dispatch, which no case follows until
you turn it on.

With Seer among the pieces, **Describe a change** is under the picture: "after the first step, have ops check the house within 30
minutes". Seer turns that into the [draft](https://areed145.github.io/seer/explanation/drafts/#how-cases-are-worked), and the picture
shows what is new or changed. What you didn't say is marked **not said**, what Seer chose is marked **Seer's guess**, and what no step can say is listed at the top. A step's marks go once you save it,
and all of them when the page is reloaded. Another sentence adds to Seer's draft. Once you change the draft yourself it is yours, and Seer leaves it alone
until you turn it on or drop it. Seer can't turn one on. Whoever may use this screen can have Seer write a draft; turning it on takes the same right as
changing a step by hand.

![Two sentences as a draft of the steps](../assets/screens/phone-process-seer.png){ width="320" }
