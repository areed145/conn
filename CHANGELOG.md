# Changelog

All notable changes to Conn. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and
versions follow [Semantic Versioning](https://semver.org/).

## Unreleased

### Added

- Starting equipment again after it tripped or was shut down (areed145/relay#866), where a site's policy in Helm asks for it: whoever asks says why it stopped, and they
  and whoever approves each tick what they checked, such as that everybody is clear. On the phone, where the web page sends you too, and in the terminal. Somebody
  else's hold for work says when it takes two people to lift, who was first and why. It takes a Helm with the same change, and without such a policy nothing shows.
- On a thing's page a long list that nothing is wrong on, such as open work orders, comes after the readings (#365).
- A piece that doesn't answer in time is asked again after five seconds, and its last cards stand in for up to ten minutes with their time (#364).
  A page that wasn't in front catches up as soon as a person comes back to it.
- A closed case has charts too (#355), of the time it was open. So you can look back at what happened. It takes a Sigint with areed145/sigint#228.
- Alarms that take two people to turn off (areed145/relay#748), where a site lists them in Sigint: a change that weakens one asks why and for how long, and waits beside
  the commands that wait for approval until somebody else agrees, on the phone, the web page, the map and in the terminal. While one is off or looser, its page, its
  thing's, **Shelved and put off** and the handover say who, why and until when. `GET /api/second-person`, the panel `changes` and the actions `agree_change` and
  `turn_down_change` are new. Without such a list nothing shows.
- The same for what Dispatch and Helm list (areed145/relay#748): a rule turned off or made quiet, other recipients, new steps of a listed workflow, a listed alarm shelved or
  put off, and a site's setup. All that waits is one list, and an answer goes to the piece whose change it is (`fields.owner`). A change that waits says so, and no
  longer reads as done. Somebody else who returns what two people agreed on says why.
- A hierarchy that isn't about what contains what, such as flow, counts each thing's own readings in Places (#344), and names leave out a site that all of them are at.
- A chart on a thing's or a case's page that can't be drawn gives way to one line that says why, and comes back once it can (#337). Build the image in `deploy/grafana` again:
  until then it stays an empty chart with a red mark.
- A thing's page on the phone has a small drawing of where it is, with what is around it by name (#347). A tap on a shape opens that thing. A
  thing without a place of its own, such as a sensor, is at the nearest thing it is in. `GET /api/thing/{id}/spot` is new.
- A card that its piece is still reading fills in by itself on a thing's page (#358): a card can have `again`, the seconds after which to ask once more.
- A thing's page no longer repeats, as a list of documents, what Dossier's own cards already say, such as spare parts and work orders (#347).
- A switch between hierarchies in Places (#330), where Lattice has several for a project, such as equipment, routes and access: on the phone by their labels, with what each
  says, and in the terminal with `h`. One shows at a time, first the one Lattice calls physical (areed145/lattice#160). They used to be one under the other, with the same field at the top of
  each. What is open is kept for each project and hierarchy. `GET /api/hierarchy` takes `hierarchy` and answers with `hierarchies`.
  How many things a hold stops too goes by the physical one where a project has several, and the nearest camera leaves out one that says `contains: false`, such as flow.
- A thing's page shows everything the pieces have on it, as cards (areed145/relay#32): its open cases first, then where it is, what is in it, its connections and past
  cases, and its details with the source of each. Each card comes from the piece that owns it, and a new one needs no change here. `GET /api/cards` is new. It
  needs a Lattice and a Dispatch that have cards; without them the page is as before. The page no longer marks Places as the one that is open.
- A part of a thing's page that Conn draws of its own gives way to the card that says the same (#351): its values to Sigint's readings, its past commands to Helm's and what
  documents say to Dossier's. Where a person does something on Conn's own, such as lifting a hold, the card is left out. Pieces are told the `namespace` too.
- Practice says what to expect (#332): by when it starts, by when the first page comes, and that a quiet phone is normal until then. Each upset in the list shows how long its
  first page can take. It needs simulators with areed145/relay#825; with older ones the page is as before.
- `deploy/conn.lake.yaml` lists the three cameras that look outside (areed145/relay#746), for the stills on a case. They stay off until `CAMERAS_URL` and `CAMERAS_TOKEN` are set for Conn.
- A still from the nearest camera on a case's page (areed145/relay#746): one from when the alarm went off, where a recorder has it, and one from now when a person asks. A tap goes to
  the live video. `cameras` in the config lists those that may show, and Lattice says which is nearest. Conn keeps no picture. `GET /api/case/{id}/cameras` and
  `GET /api/case/{id}/cameras/{name}/{then|now}` are new. Without any camera listed nothing changes.
- A camera's own page on the phone can show its picture from now (#326), where the config says `page: true` for it. Without that, a camera shows on cases only.
  `GET /api/thing/{id}/cameras` and `GET /api/thing/{id}/cameras/{name}/now` are new.
- Practice (#319, areed145/relay#745), `#/practice` on the phone: take a seat at a made-up site, with an upset of your choice or a surprise, and answer it as on any day. Your own
  phone is paged for it, marked as an exercise. At the end you see what you did beside the answer key, and can start the same one again. `practice` in the config names the
  sites' simulators; without it nothing changes. `GET` and `POST /api/practice`, `POST /api/practice/{site}/hand` and `/leave` are new, and so is the action `end_on_call`.
- Charts beside the work (#315): a thing's page and an open case's have up to three charts of the last day from Conn's own Grafana, for any project and with
  nothing to set up. A reading in alarm has one to itself, with its limits. Build the image in `deploy/grafana` again: until then there are none.
- Conn's terminal console shows a project's label too, in the line and the list of the project picker (areed145/relay#798).
- A project goes by what people call it (#309): the web page, the map, the phone's page and the settings show its `label` in Lattice. `GET /api/projects` has it, and
  the namespace stays what Conn asks and keeps.
- The map is the first page on the web (areed145/relay#731), laid out as Tower in Fuzer. The main figures are over it, and a tap on one leaves only those cases.
  **Needs you** beside it has the viewer's own work first, commands that wait for a yes, and the place that is chosen. Cases that lie together are one spot with
  their number, late ones have a clock, people who said they are out are on it, and a new case is ringed. Both panels fold, and the browser keeps that.
  `GET /api/map` has `waiting`, `visits` and each case's `next_known`. `/web` goes to the map, and the panels are at `/panels`. Without a Lattice `/web` goes there.
- What documents say about a thing (#303): its page on the phone lists its work orders, procedures and other records as Dossier has read them, and opens a drawing
  with the thing marked. A case's page has the same about what it is about. `GET /api/thing/{id}/documents` and `GET /api/document-page/{version}/{page}` are new.
  Without a Dossier nothing changes.
- One header over Conn's pages and the views of its Grafana (areed145/relay#728), on the web page, the map, the phone page and the views, which have it in place of
  Grafana's menus. Each folder of views is a group in it, and `GET /api/pages` lists them. Views are light or dark as Conn is. The image in `deploy/grafana` changed.
- Charts (areed145/relay#729): a Grafana of Conn's own, at `/charts/` of Conn's address. `deploy/grafana` is its image, with Conn as what it reads from and a view,
  **Readings**, of any thing in Lattice. Whoever is let in to Conn can look, with no other sign-in, and sees what Conn would show them. A site's own views are files.
  `grafana.url` in the config or `CONN_GRAFANA` turns it on. Without it nothing changes.
- Widgets (areed145/relay#757): pages of other services, such as one chart of a Grafana, in frames on the web page and on the phone (`#/widgets`). `widgets` in the
  config names them, and `GET /api/info` has them. In the terminal `W` opens one in a browser. Without any nothing changes.
- One menu at the right of the header of the web page and the phone page (#294), with the map, how alarms are handled, the settings, Conn's docs and code, the
  theme, who is signed in with **Sign out**, whether the page is live, and the commit that runs. It replaces the separate buttons and the links above the web
  page's panels. `docker build --build-arg COMMIT=...` names the commit, and `GET /healthz` then has it.
- A menu of the deployment's own sites at the left of the header of the web page, the map and the phone page (#290). `menu` in the config, or
  `CONN_MENU`, names the script that has it, and `GET /api/menu` gives it only to someone who is let in. Without it nothing changes.
- Several teams on one case (areed145/relay#579). A case page lists each team's open step, with who has it and until when, and its buttons are for the viewer's own.
  On the phone a tap on another step moves the buttons there, and **I'm on it** takes one that nobody has. A case's steps, and how a kind of case is worked, show
  what happens at the same time. `GET /api/case/{id}` has `yours`, and `asked` is the command of whichever open step waits for one. It needs a Dispatch whose steps
  have a `branch`; with an older one nothing changes.
- What is coming in the next 12 hours (areed145/relay#581), on the phone (`#/ahead`) as a strip and a list: a weather warning, the next change of shift, a shelved
  alarm that comes back, a repair that is due, check-ins and your own reminders. `GET /api/ahead` is new, and so is the panel `ahead`, which isn't shown by default.
  A forecast needs a Relay with a source for one; without it the page says that none comes in.
- An option that isn't safe now shows why in place of its price (areed145/relay#671), and is never marked as the one that costs least. The risk of any other option
  comes before its costs. It needs a Dispatch whose tasks have `unsafe`; with a Seer that doesn't know that, nothing has a total while an option is unsafe.
- A caller can be for exercises only (#282): `exercises: [site, ...]` on an entry of `http.callers`. Conn takes what they do to Dispatch and Helm with
  their own token, whether or not those are marked `sign_in: true`, and nothing to any other piece. They read only who is out (`GET /api/visits`).
  Add them to `http.callers` of Dispatch and Helm first.
- "I know, later" from wherever a person sees a problem (areed145/relay#580). **Write a note** is on a case, on a thing's page, on an alarm's page and, for the
  shift, under **Notes and reminders** (`#/notes`), each with a reminder if you like: in 20 minutes, tomorrow, or on any day. In the terminal it is one key, `.`, on
  the highlighted case or alarm, or on the shift. An alarm's page also has **Put it off until a day**, for one that has no case, and the alarms a site came
  with can be shelved from their page too. The panel is `notes`, the actions `write_note`, `remind_note` and `finish_note`, and `GET /api/notes` is new. It
  needs a Dispatch that keeps notes. The lake's file has the panel (areed145/relay#666).
- A case says how much of what it took down is back, and names the rest (areed145/relay#578): "18 of 23 back", on the phone and in the terminal console. A step
  whose end would close it says so first. A person can close it without waiting, and says why (`close_anyway`, `e` in the terminal). It needs a Dispatch
  that asks Sigint (`back_for`).
- What each way to respond would cost, side by side, where a person decides (areed145/relay#635): the total, what it is made of, the range, how long until it is over,
  how often it works, what it needs, and how all that was worked out. A tap on one picks it, and the numbers are kept with the decision. On the phone's case page and
  in the terminal console. `GET /api/case/{id}` has `options`. It needs a Dispatch whose steps have `estimates`, and a Seer that compares them for the totals.
- Run one of Seer's methods from the phone (areed145/seer#78), such as whether the deicing fluid lasts: **Run a method** (`#/methods`) lists those that the
  project is offered. A person picks the readings and from when, and reads the answer with its range and what it assumes. Conn reads the readings with the
  person's own access and hands them to Seer, so Seer needs no Sigint token for it. No model is asked and nothing is kept. `GET /api/methods`,
  `GET /api/methods/{name}` and `POST /api/methods/{name}` are new.
- Who is out at a place (areed145/relay#577), where a site keeps it. On the phone, **Who is out** (`#/out`) lists who said so and until when, and there
  somebody says that they go out, are all right, or are out of there. A case says who said that they are there, on the phone and in the terminal, and that
  there may be others when Dispatch can't be sure. The panel is `visits`, the actions `start_visit`, `check_in` and `end_visit`, and `GET /api/visits` and
  `GET /api/visits/places` are new. `GET /api/case/{id}` has `visits`. It needs a Dispatch that keeps visits, and shows nothing without one.
- The limits that drawings and other documents give show on the phone beside Sigint's own (#272), linked from the Alarms page. A person takes one or turns it
  down there. `GET /api/document-limits` and the action `answer_limit`. It needs a Sigint that has `GET /ops/document-limits`.
- One project for all of Conn (#265): what a person picks on the phone's page, the web page, the map or in the terminal console shows on all of
  them, and stays. It is in the new settings page (`/m/#/settings`), and the project's name at the top of every page is a shortcut to it.
  An exercise is marked there. Until a person picks one, Conn shows its own site's project, as before.
- A lesson that an agent left for a person to accept (areed145/seer#70) has a page of its own on the phone, `#/lesson/<id>`, since it has no case to be on.
- A map background can be spread over several hosts (`hosts`), and when one doesn't load the map shows the next one in the list (#262).
- What is known about a thing, from Seer, shows on the thing's page with what each statement rests on, and on its cases (areed145/relay#599). A change that Seer
  drafted can be accepted, reworded, accepted in part or declined there, and a statement in doubt can be said to hold. The panel `knowledge_drafts` lists what
  waits, also on the phone's first page. The actions are `accept_knowledge`, `decline_knowledge` and `confirm_statement`. `GET /api/thing/{id}` has `known` and
  `knowledge_draft`, and `GET /api/case/{id}` has `known`. It needs a Seer that drafts them (`draft_knowledge`).
- A lesson that Seer drafted from a case that is over shows on the case's page, each part with its evidence, to accept, reword or decline (areed145/relay#28).
  The panel `lesson_drafts` lists those that wait, also on the phone's first page. The actions are `accept_lesson` and `decline_lesson`, and
  `GET /api/case/{id}` has `lesson_draft`. It needs a Seer that drafts them (`draft_lessons`).
- The lake's config shows the satellite photo under the homes (#259).
- What moves shows on the map (#254): any sensor whose last value in Relay has a GeoJSON FeatureCollection, such as an ADS-B receiver or a radar, with an arrow,
  a name and a short trail for each. Two that see the same one make one mark. `GET /api/map/moving`.
- A map of a site at `/map`, on a computer and a phone (#251, areed145/relay#531): things at their latitude and longitude, from Lattice, with
  the open cases by number, what each reaches, who has it, and what is on hold or gone quiet. Map files that Dossier has read show as layers.
  `M` opens a simpler one in the terminal console. `GET /api/map` and `GET /api/map/layers/{id}`. It needs a Lattice that has `GET /api/ns/<ns>/map`.
  A background from an outside service, which sees the area looked at, shows only for the projects that `map.backgrounds` names, and none by default.
  A layer of a map file has Dossier's `bounds` (#255).
- Before a step closes a case, Conn says which of its alarms are still on and that they open a case again if they last (#249,
  areed145/dispatch#153): on the phone, and in the terminal and web consoles. A person can shelve the alarm instead, or close the case for good with a reason.
  A closed case says what came of it. It needs a Dispatch that says so (`still_on` on the task).
- One project at a time (areed145/relay#456). Where the pieces work several, `N` in the terminal console picks one, or all of them, from a line
  at the top of each tab, and the web page and the phone have the same line. Conn opens on the project of its own site, and says when another
  that is real has something open. `GET /api/projects` and the MCP tool `list_projects` list them, and the overview, each panel and the lists
  take `project=`. A panel of your own can set `every_project`.
- People with a token of their own in place of a sign-in (areed145/relay#492): `http.callers`, each with a `name` and a `token`. Their
  actions are theirs and nobody else's, and go to an owner that checks sign-ins with that token. So the made-up people of an exercise can
  work in a Conn that asks real ones to sign in.
- A case about a project that isn't real begins with "Exercise:" wherever Conn shows it, as its page does (#240, areed145/relay#455): the
  phone, the terminal and web consoles and the overview for agents, and so do its steps' case and its alerts. It needs a Dispatch that says so
  (`exercise` on the case).
- A made-up command or hold begins with "Exercise:" too (#243), where people approve them and in full. Cases, steps and commands about something
  real are listed before every made-up one, however urgent. It needs a Helm that says which are (`exercise`, areed145/helm#95).
- A case says when a thing it is about was retired in Lattice, by whom and why (areed145/relay#381), on the phone and in the terminal
  console. It needs a Dispatch that says so (`retired` on the case).
- **Alarms** on the phone works for a field with hundreds of wells (#202): the same alarm on many things is one card that opens, and **Find an
  alarm** searches them all. What is going off now is on top, and Dispatch's rules that say who hears are apart from the alarms. The
  terminal console has them in that order too, and shows a rule's text with "(action)" in place of `{data[action]}`.
- **Alerts** puts what went wrong first, with the alerts it set off folded under it (#200): one trip of a compressor and the 24 alarms after
  it are one row, also on Home. A row names the thing, has its reading beside its limit, and leads to its case: `o` in the terminal
  console, **Case** in the web console. In `GET /api/panels/alerts` those alerts are now in their cause's `knock_ons`, no longer rows.
- Open cases, those to triage and your own steps are listed by priority, and those of one priority by what they are losing now
  (areed145/relay#350), on the phone, the web page and the terminal. Cases were newest first, and steps of one priority went by when they
  are due. A case shows its `loss`, such as "losing 1,230 bbl/d". It needs a Sigint and a Dispatch that count it; without them only the
  order by priority is new.
- A case page lists an alarm that two systems raise, such as Sigint and a field's control system, once under *Set off with it*, and its second
  alert under *Seen a second way* (areed145/relay#347). It needs a Dispatch that says `joined: same`; an older one says nothing new.
- A case says how bad it was, in the words of the page about it (#199): "0 rpm at 17:00, below 300 since 14:50", on the phone, in what a
  tapped notification opens and in the terminal console. **Now** has the latest readings of what an open case is about, from Sigint.
- **Shelve its alarm** and **Put the repair off** on a case on the phone (areed145/relay#54, areed145/relay#68). Shelving takes a time and
  a reason, and putting off a day, a reason and the limits that hold until then. The case says until when, why and by whom, and can be
  taken up again. An alarm a person made can be shelved on its own page too, when it is about something at Conn's own site. **Shelved and
  put off** (`#/aside`, and the `aside` panel) lists all of it, and a handover shows it to the next person. It needs a Dispatch with `GET
  /shelved`.
- **How alarms are handled**, on the phone at `/m/#/measures`: what Sigint, Dispatch and Helm count about the last day, week or month, each
  number beside its target (#187). The targets are `measures` in the config. `GET /api/measures` has the same, and the
  web page links to it. It needs a Sigint, a Dispatch and a Helm that count these.
- The page of a command that waits says what whoever approves it goes by (#201): when it runs out, how many approvals it needs and from
  whom, what Helm checked and whether anything stops it now, the latest readings of the equipment, and the title of the case. Someone
  Helm would refuse is told why, without an Approve button. What was checked and the refusal need Helm with areed145/helm#73.
- The phone's first page lists **Your work**, the steps you have and when each is due, and leads to all **Open cases** (#198). A case you
  accepted was nowhere on it.
- A case whose step asked Helm for a command by itself shows what it asks for, and one tap goes to say yes or no (areed145/relay#225). Doing it by
  hand is still there, second. The terminal console says it too, and **How cases are worked** shows which steps ask for a command, and
  where the case goes when it isn't done. `GET /api/case/{id}` has `asked`. It needs a Dispatch with such steps.
- **Part of another** lists the other open cases to pick from, those that opened nearest in time first, on the phone and in the terminal
  (#77). It asked for the other case's id.
- An alarm on a place, such as a room, offers the place's own modes when it is changed (#177).
- An alarm on a sensor offers the modes of what the sensor is part of, such as its well's *producing* and *workover*, and says whose
  they are, on the phone and in the terminal (#149). It needs a Sigint with `GET /ops/modes/things?entity=`.
- An alarm on a lock says **locked** and **unlocked**, one on a door **open** and **shut**, and one on a switch or a lamp **on** and
  **off** (#61), on the phone and in the terminal console. Which state of a lock is which goes by its tag, since a `lock.` and a
  `binary_sensor.` on one read the other way round. For alarms that are saved already it needs a Sigint that names their `tag`; with an
  older one a lock says on and off there.
- Alarms with several conditions, and Seer's draft of one, in the terminal console (#140). The form adds, changes and leaves out conditions,
  joined by all or any. `d` in Alarms describes an alarm to Seer, and the draft opens in the form with what you didn't say and what Seer
  guessed marked.
- A case on the phone links to what you can ask of the things it is about, where there is a Helm. A command asked for there says which case
  it is for (#127), so Dispatch counts it in the case, and its own page links back. `request_command` takes `fields.case_id`, and
  `GET /api/case/{id}` has `things`.
- **I'm working on it**, pause and lift in the terminal console (#161): `w`, `p` and `l` on a thing's screen (`a` in Places), as the phone has
  them. Lifting someone else's work asks how you know that nobody is at it, in Approvals too, where Helm always refused it before.
- A panel in **Trends** can be about a thing (#137): a freezer, a room or a well, with each of its readings, what watches it, and a chart
  of the one that matters most now. What has an alert, is past its limit or moved comes first, and is charted at the next look. `space`
  charts another reading, `p` pins one, `enter` shows them all, and `w` there makes an alarm on one that nothing watches. In the config,
  `trends` takes an `entity`. New route `GET /api/trends/things`. It needs a Sigint with `GET /ops/things`; with an older one the panels
  have the thing's own readings, without what watches them.
- Hold equipment while you work on it (#151): **I'm working on it** on a thing's page of the phone stops every command to it and its parts
  until you say you're done. Everyone sees who is. Someone who may approve can lift it for them, after saying how they know that
  nobody is at it. The actions `hold` and `lift_hold` take `for_work` and `override`. It needs a Helm with holds for work; an older one
  pauses the thing alone, and Conn says so.
- Who has an alarm's area, and whose mode holds it back (#144), in the terminal console and on the phone. An alarm says which roles hear
  by where it is, a case says which area sent it to who has it or why none did, and one held back by a well's workover names the well.
  The alarm form offers a thing's own modes apart from its site's, from the new route `GET /api/modes/things`. A site with neither looks as it did.
- A case that another site works says when that site can't be reached, and since when (areed145/relay#356): on the phone, in the overview
  and in the terminal console. It can only be answered, or looked back on, at that site then, so there are no buttons for that, nor on its
  notification. When the site goes away in between, Dispatch's own words say that nothing was changed. `no_news` in
  `GET /api/case/{id}` has `cut_off`. It needs a Dispatch with `sites`; without one nothing changes.
- **Alarms** in the terminal console (#119): everything that can page you or open a case, by name, with when it goes off, who hears and
  the steps of the case it opens. `e` moves a limit or changes who hears, `o` turns one off or on and first says what else goes quiet,
  `u` goes back to the original, and `l`, `o` and `x` end or extend a trial.
- Asking for a command in the terminal console (#121): `a` on a thing in Places shows what Helm offers a person who signed in, says what will
  happen before anything is sent, and follows the command until Helm says how it ended. `POST /api/preview` asks Helm what it would do,
  and `GET /api/info` has the `person` who signed in.
- What explains an alarm, in the terminal console (#147): `y` on an alert or a case draws the reading in alarm over the same stretch of time
  as what else moved near it, says which moved first, and numbers the moments. `a` accepts the case, `w` starts an alarm on a reading
  that nothing watches, and `+` adds a reading. It needs a Sigint with `GET /ops/events/<id>/story`.
- How cases are worked, in the terminal console (#120): `s` in Cases or Alarms shows each workflow with its steps. Add, change, move or
  take out a step in a draft, see what Dispatch says of it, then turn it on or drop it. Seer's draft is still on the phone's page.
- A new alarm from the terminal console (#119): `n` in Alarms asks what it watches, when it is wrong and who hears, and shows what it
  would have done in the past week before anything is saved. `e` changes one that a person made. Several conditions, and Seer's draft,
  are still on the phone's page.
- Looking back on a big case once it is over (areed145/relay#59), and its lesson on the next case like it. In the terminal console `b`
  shows what happened and asks what you learned, `n` says there is nothing to learn, and `g` says which cases are big. The phone has the
  same on the case's page, above the triage queue and under **How cases are worked**. A case shows under **Learned before** what earlier
  ones taught, and `GET /api/case/{id}` has it as `lessons`. New panel `retrospectives`, to add under `panels`; new actions
  `write_retrospective`, `skip_retrospective`, `change_retrospective_rule` and `restore_retrospective_rule`; new route
  `GET /api/retrospective-rule`. It needs a Dispatch with `/retrospectives` and a Seer with `/cases/{id}/lessons`; with older ones
  nothing changes.
- Asking for a temperature (#123). Where Helm says an action needs values, a thing's page on the phone says what each is now and asks for the new
  one, within the lowest and highest Helm gave. A command shows the values it was given on every screen, also in the question before it is
  approved. It needs a Helm whose `/actions` has `params` (areed145/helm#51); with an older one nothing changes.
- A case in the terminal console lists its steps (#118): who did each and when, the one it is on, and what is still to come.
- **Trends** in the terminal console (#117): a panel for each reading you pick, with its value now, a chart of the last hour, day or week,
  and its alarm limits. `a` adds one, `x` removes it, `<` and `>` move it, `enter` shows it large, and `c` in Places charts a thing
  there. Your browser keeps the panels, or a file of your own in a shell. New route `GET /api/trends` and config key `trends`. It needs a
  Sigint with `/ops/history`.
- Saying what you decided on a case, and why (areed145/relay#52): `v` in the terminal console, and buttons for a step's options on the
  phone. A case shows its decisions, what each rests on and whether it followed the playbook. The new `undecided` panel, a line on Home
  and the top of the phone's page list cases that closed before you said. New action `decide_case`, and `complete_task` takes a
  `decision`. Add `undecided` under `panels`. It needs a Dispatch with `/decisions`.
- A case shows what Seer found when it looked into it, on the phone and in the terminal console (areed145/relay#67): what could have
  caused it, whether the evidence supports it or rules it out, the facts behind each with links, and what couldn't be looked at. It is labeled
  as advice. `GET /api/case/{id}` has it as `investigation`. It needs a Seer with `investigate`; without one nothing changes.
- Withdrawing your own waiting command (#96): **Withdraw** on the phone and the web page, `w` in the terminal console. New action
  `cancel_command`. `GET /api/command/{id}` says who is looking, as `viewer`.
- Asking for a command (areed145/relay#33). On the phone, a thing under **Where things are** opens a page with its last value and what
  Helm lets a person ask of it. Before it is sent, the page says whether it runs at once or waits for someone, and what Helm will look
  for. Where Helm's policy says your own approval is enough, one tap asks and approves, and both are on the record. New action
  `request_command` and route `GET /api/thing/{id}`. It needs a Helm with `/actions`.
- Pausing (areed145/relay#69): anyone can put a waiting command, a thing or a whole site on hold, and someone who may approve lifts it
  and says why. New actions `hold` and `lift_hold`, a `holds` panel, **Pause** in every console, and a **Commands** page on the phone
  with what waits, what is on hold, what ran and **Pause everything** at a site. New route `GET /api/commands`. It needs a Helm with
  `/holds`; with an older one nothing is on hold.
- A command is shown by the name Lattice has for its thing, on every screen, with the id in the details (#90). Without Lattice it is
  the id, as before.
- A command says whether it worked, where Helm looks for that: checking, seen, or not seen and why.

### Changed

- The lake's config names no hierarchy any more (#363), so Places at the homes has the network beside the location, which stays first.
- A case's page on the phone has what to do first (#343): the reading, the response, the buttons, and the commands that Helm offers on what the case is
  about, by name, such as **Relight: NCS-DH**. The values now and the steps come next, then the camera and the charts. Who said they are there stays at
  the top when somebody did.
- A value has a color only when something says that it is wrong, so a burner that is off isn't green. A case in no area doesn't mention areas, a site goes
  by its project's label where that has one site, and a reading goes by the name that Sigint has for it. `GET /api/case/{id}` has the `actions` of each of `things`.
- A map background can name `projects: ["*"]`, so that every project has the same ones, a new one too. The map's switch has only the backgrounds that the config names:
  **Plain** is gone (#338).
- The header of the web page and the phone page is 64 pixels high, with a larger logo and name (#292). On a narrow phone the web page's header stays on one
  row: it leaves out the site's name, how often it polls and the link to areed145's projects.
- The roadmap page leaves what runs at the lake to Relay's roadmap, which keeps it for every piece (areed145/relay#653).
- What checks a person's sign-in is now `id_token.py`, the same file in every piece, copied from Relay's developer kit (areed145/relay#416).
  Who gets in, and what they may do, is as before.
- The steps for saving an alarm are in Conn once (#203). The phone had a copy of the terminal's in its own script, 130 lines that had to be
  changed together. It now sends its draft to `POST /api/alarms/save`, in two steps, and also finds out what came of a save when Conn's own
  answer was lost. What a person sees is the same.
- The review check on a pull request fails when nothing was reviewed, warns when it was only skimmed and prints how the review ended,
  and the drills job runs every drill in Relay's `drill/` (areed145/relay#406, areed145/relay#419).
- The alarm form reads an alarm's `consequence_level`, Sigint's new name for its `severity`, and the old one too (#172).
- What a decision says about the steps it came under is labeled *steps*, in the terminal console and on the phone, where it said *playbook* (#154).
- Where people sign in with a provider, the terminal console opens with that sign-in and acts as the person (#134). Before, it asked for the
  `CONN_TOKEN` and only showed things, or wasn't there without one. A screen that nobody signs in at needs
  `http.console_sign_in: false` now.
- The project pages say what is built and what is on at the lake house (areed145/relay#290, areed145/relay#336, areed145/relay#31, #176).
- The terminal console has a tab for each question instead of one for each panel: Home, Cases, Alerts, Places, Approvals and System, and
  Seer's answers when that panel is on. Cases lists what is open in one place, with yours first, and System puts what doesn't work at the top. The
  footer has only the keys the highlighted row takes, a line under **Needs a look** opens its tab, and empty columns are gone. A
  panel's name still works for `--tab` and in addresses. The panels, the API and the web page are as they were (#104).
- Rejecting a command asks why on every screen, and isn't sent without it. The phone's page rejected at the first tap and sent no
  reason (#79).
- The alarm form on the phone is easier (#63). With `watch` in the config, a search lists each thing once with what it has, so a device
  and its entities are no longer separate rows, and rooms are left out. A lamp or switch that said nothing yet offers **On or open** at once.
  A thing with one reading goes straight on. The form says how much later a page can come than the time you set (new route `/api/pace`).
  An alarm's own text names the reading when the thing's name doesn't, and the alarms are the first link under the triage queue.

### Fixed

- Leaving a page while a chart loads no longer writes an error to the log (#367).
- Places has its switch wherever Lattice has several hierarchies and the config names none (#361). A Lattice that gives the physical hierarchy to a call without a name
  (areed145/lattice#165) was taken to have no other.
- The map keeps its background where the service has no closer tiles, such as photos of the open sea, and stretches the last ones. A few that were missing used to turn
  the background off in every project until the page was opened again. Now it counts as failed only when nothing of it loads, for that project (#353).
- The map draws a shape of a map file only once where the shape is a thing in Lattice, such as a lease (#341).
- The map folds a thing into the place it is in only where the two would meet. Stations and pads that Lattice had in their lease gate were all drawn as the gate, at any
  zoom, and so was an alarm there (#334). The terminal's map does the same.
- On a phone, a tap near a thing on the map or on its name opens that thing, not the lease under it. A shape of a map file goes by its own name and says which file it is from,
  instead of "Not a thing in Lattice", and the dashed lines show only for what is chosen (#335).
- A case about a thing in another project than its site's, such as a made-up field's on a home's own node, has its charts (#337). `GET /api/trends/things` without a
  `namespace` looks where Lattice has the thing, and says which one that was.
- **Readings** leaves out the chart of a unit with nothing in the period that is shown (#324). Build the image in `deploy/grafana` again.
- A sensor in alarm because it stopped has a chart of its last readings on its thing's page, or a line that says when it was last heard (#322). Readings that
  changed in the last day are drawn before flat lines, and Charts opens on one, where Sigint says which did (areed145/sigint#212). Build the image in
  `deploy/grafana` again.
- Charts opens on a thing with something to draw (#317): one in alarm, or else one that an alarm watches, and not on the shortest name. `GET /api/things`
  without words has what an alarm watches first.
- **Places** shows every site's (#313). A namespace with nothing in the config's `hierarchies` shows its own, where the homes' names left the others empty. What a
  hold for work on a thing stops is counted so too. On a phone a long project name gives way to the menu beside it.
- **Readings** in Conn's Grafana opens on a thing that sends numbers in the project that is shown, where it opened on the shortest name in any project (#305). It asks
  for a thing's readings once, and not again for each chart. `GET /api/things` takes `project`, and lists its things first.
- What the lake showed on the first page (#307). A search finds things at a site that has nothing of the kinds in `watch`, where the homes' kinds hid all of a
  field's and an airport's. On a narrow screen every figure over the map shows, and a long list of layers starts folded and scrolls. A view in Conn's Grafana that
  is left open signs in again by itself, as Conn's pages do. An open map hears of changes again after Conn restarts.
- `GET /api/map` asks Relay only for the values of the project that is shown, and Lattice only for the names that it shows (#307).
- A change to what the charts read from reaches browsers once the image in `deploy/grafana` is built again (#302). They kept the old file for up to four hours.
- The view **Readings** opens on the first thing. It was empty until somebody typed in **Thing** (#299).
- **I'm working on it** says what it stops before the tap (#275): the thing and everything in it, how many that are, and that alarms go on, and
  that it isn't for remembering something. The hold says the same on the thing's page, and its button that it lifts the hold.
  Somebody held a whole site to note that a sensor needs batteries. `GET /api/thing/{id}` has `inside`.
- An update reaches every browser at once (#269): the pages' scripts and styles have an address that changes with what is in them, since a proxy such as Cloudflare can tell browsers to
  keep a file for hours.
- The map's project switch (#266). What the last project had goes off the map at once, a slow answer isn't thrown away because the next was asked for, a project with no places no longer
  shows the last area, and a low screen with its layers open still shows the whole site.
- A case and an alert say the site they are about (areed145/relay#453). One Sigint can watch several sites, and the airport's case said "lake",
  where Dispatch runs. The alerts panel's `site` is the one the alert names, and an alert's `id` still begins with whose Sigint raised it.
  That a site went quiet is still news from the Relay that noticed, so its case doesn't say "no news" of itself (#245).
- The automatic review of a pull request waits for the agents it starts, and no longer ends with nothing reviewed (areed145/relay#427).
- The terminal's details read as words (#208). A site or a source says "every 20 s, quiet after 2 missed" where it had "interval s 20.0" and
  "grace 2", an answer of Seer's names the lessons it recalled and why where it had JSON, and a reading with nothing in it says "no value",
  not "None".
- "A page might not arrive" names each person once with their roles (#207). On the phone your own comes first, with a link to put it right, and
  the others' are folded; it had a row for each role. In the terminal they are on Home and System, and no longer in the table of cases.
- "Hand it to someone" offers the people to pick from, on the phone and in the terminal: who is on call, then who is next (#205). It was an
  empty field that refused a name Dispatch doesn't know. A handover's "To" has them in that order too, and both say when there is nobody. A
  step that somebody else has can only go to a queue, so there the phone no longer offers it.
- "What happened" on the phone is in the terminal's words, "alert opened" where it said `sigint.alert.opened`, and a case says "waits for triage"
  or "open, accepted", there and in the terminal, where it said "open · pending" (#204).
- Home in the terminal counts one new case once (#206). It said "1 case waits for triage" and "1 task for you" about the same step.
- A case that affects more things than Lattice lists says "500 or more", on the phone and in the terminal (areed145/relay#349). It said 500,
  as if that were the count. It needs a Dispatch that gives `impact_truncated`.
- The terminal no longer ends in an error now and then as it closes (#215, #222). A tab change or an answer that was still on its way
  looked for a screen that had gone.
- When Conn refuses its config, the error names the setting and no longer repeats its value, which can be a token (#210).
- Conn doesn't start when the config file it was given isn't there (areed145/relay#422). It ran on its defaults, without the token the
  file asks for. The image names `/etc/conn/conn.yaml`: to run it without a file, set `CONN_CONFIG` to nothing.
- A step whose command cleared the alarm, and so closed the case, says sent, and done once Helm has seen it work. It said not done, on
  the phone and in the terminal (#213). It needs a Dispatch with areed145/dispatch#124: with an older one it can stay at sent.
- With sign-in on, only a person themselves can see how they are reached (#192). The shared token could read anybody's addresses with
  `?viewer=`.
- Signing out holds for the whole browser (#190). A console or page open in another tab went to sign in again by itself, and a provider
  that still knew the person let them straight back in. Now it takes a tap on **Sign in**, and the provider is asked to see who it is.
- A command that waits because somebody works on other equipment says which, on the phone and in the terminal, and so do the
  question and the button that lift the hold (#188). The phone called it *This thing and its parts*, so a person could have checked the
  wrong thing and freed what somebody was still working on.
- An alarm that is switched between a number and on or off, or to another kind, and back keeps the time it had, on the phone and
  in the terminal. One that is made a number no longer keeps a setting nobody sees (#52).
- Changing an alarm whose limit says `"holds": false` keeps that (#70). It was left out, and Sigint takes a limit without it as true, so
  the alarm counted its delay another way than before.
- An alarm on several conditions says in the terminal how long a number counts after it was read, as it does on the phone (#180). A
  limit on its own counts until the next reading, so adding a condition changed that without a word.
- What happened on a case names the step each line is about (#38). Two steps that ended with their case read as the same line, such
  as "cleared" twice. With a newer Dispatch it also says who had a step that someone else finished or handed off.
- A case's steps in the terminal name who finished each one, not who took it first, and a case somebody declined or merged says so
  instead of *not done* (#174).
- *Closed before you decided* and *Over, to look back on* list every case that waits for you, not the newest 50 (#175).
- A sign-in can wait an hour for its passkey, not ten minutes, and one that fails leads back to the case that was opened (#167). Before,
  **Sign in** went to the terminal console, and the case was lost.
- Conn no longer says now and then that a busy piece did not answer (#162). It lets an idle connection go before the piece does,
  so a question can't go out just as the piece hangs up.
- Closing the terminal console just as it reads a tab again no longer ends with an error.
- Conn won't start with a secret such as `"p-${NAME}"` or `"${NAME:-}"` (areed145/relay#231). A variable has to be the whole
  value: with anything around it, the text in the file was taken as the secret.
- `c` on a thing in Places doesn't jump back to Places now and then (#137): the focus let go of the tab only after it was hidden.
- **Accept** on a notification that didn't go through, such as after the sign-in ran out, opened the case without a word. The case says it
  now, over its answers (#131).
- A reload of the terminal console in the browser comes back to its tab again, not to Home, also after a new sign-in (#134).
- After a sign-in ran out, a tap went through the provider and back to the same page without being sent, and nothing said so. The phone and
  the web page say it now, and to do it once more (#130).
- `c` in Places goes to the chart it adds in Trends, also when there were others (#136). Now and then another one had the focus.
- On the phone, an alarm's limit can be moved when its sensor only sends changes, such as "Kitchen is below 60 °F" (#135). The page
  left the number out, as if it were a door.
- The `cases` and `triage` panels show every open case, up to 1,000. They stopped at the newest 50, so on a busy day the oldest waited
  unseen (areed145/relay#341).
- A line on the terminal console's Home clears a filter left on the tab it opens, which could hide the rows it is about (#108).
- The terminal console's Home says when Conn has a link to a piece but doesn't read it. It showed only what the piece
  is for. What happened to a case or a command is in words, such as "command requested", instead of a message's kind (#106).
- My work names the case each step belongs to (`case`), also on a phone. Every alarm's step read the same (#89).
- The Alerts panel has one row an alert, the open ones first, each with its own title. It had a row for each message, and a
  cleared alert went by its monitor. `kind` is gone from its rows; `state`, `ended` and `priority` are new (#88).
- Home says in red when pages don't reach someone on call, and why, with or without the On call panel (#87). It said nothing needed
  them. `GET /api/on-call` has `unreached`, by person.
- Turning notifications on again on a device replaces its old entry under **How to reach me**, also when the first try couldn't be
  saved or the browser had dropped it by itself (#68).
- On the phone, what you type for an answer stays until the answer went through: the reason for a false alarm, a declined handover or
  a rejected command, the other case's id, a note to hand a step on, and a sentence for Seer on a process. A sign-in on the way keeps it too (#67).
- When Conn can't be reached, the phone's page says so and offers to try again, instead of the browser's own error (#76). This holds
  for a device that has Conn on its Home Screen or has notifications on, once it has opened this version.
- Saving an alarm on the phone that gets no answer can be saved again, also after changing it: the form reads what is there now (#40).
  When Sigint then refuses it, who hears goes back to what it was before the first try. The alarm's own page shows the change once it is
  saved, an alarm started while another is being saved stays, a draft that names nobody no longer takes the name of an alarm whose
  recipient rule was left behind (new route `/api/alarms/{id}/rule`), and a draft keeps **Falling toward** or **Rising toward** before it
  has a limit.
- Two alarms of one thing that no alarm record words had the same name in the **Alarms** list. Each says when it goes off now, and a time
  such as `1d` from a site's own files reads as "1 day" (#81).
- On the phone, a list, a handover or a command that loads slowly is no longer drawn over the case opened since (#34).
- Saving an alarm on the phone called the function that turns notifications on, so nothing was saved (#72).

### Added

- **Alarms** on the phone also lists what Relay watches: whether each piece of Ops OS still works, and at a second house whether
  the first is still heard (areed145/relay#37). Each can be turned off, or told to wait longer. New actions `change_piece` and
  `restore_piece`, and `pieces` in `GET /api/site-alarms`. It needs a Relay with `/api/pieces`, and says so when it is older.
- An alarm's page on the phone lists the steps it starts and what they are for, with a way to change them, and a case shows all of its
  steps and which one it is at (#84). **How cases are worked** says which alarm opens each kind of case. Needs a Dispatch with
  areed145/dispatch#72; with an older one the pages are as they were.
- Tapping a notification about a case nobody answered yet brings up what to do and the choices over it: accept, false alarm or part of
  another (#65). Browsers that show buttons on notifications, which an iPhone doesn't, have **Accept** and **False alarm** there.
- **Alarms** on the phone lists everything that can page a person or open a case, not only the alarms people made: the alarms
  a site came with, from Sigint, and the page rules and triggers of Dispatch, such as a note that a door opened (#71). They are
  in one list by name, wherever each came from (#74). Each can be turned off, given other limits, times, words or people, and put
  back to the original. New actions `change_alarm`,
  `restore_alarm`, `change_rule` and `restore_rule`, and a new route, `GET /api/site-alarms`. It needs a Sigint
  with `/ops/site-alarms` and a Dispatch with `/api/standing-rules`, and says so when one is older.
- The phone's page can be added to the Home Screen and [get notifications itself](docs/how-to/notifications.md) (#59). Under **How to reach
  me**, a person turns them on for the device in their hand, and tapping one opens its case. It needs a Relay with the `webpush` channel
  (areed145/relay#262) and an `https` address.
- **How to reach me** asks again before it removes the only way a page was seen to arrive on (#58).
- When a sign-in in front of Conn runs out, the phone's page goes through it and back to where it was (#59).
- How to [open Conn from outside](docs/how-to/outside.md), behind a proxy that signs people in, and the lake's settings for
  `conn.kk6gpv.net` (areed145/relay#263). Its links to the other pieces are full addresses now, since a bare port leads nowhere
  from there: change `OPS_OS_LINKS` in `lake.env` to match. The lake's
  compose file has a Cloudflare Tunnel for Conn alone, off until started with `--profile tunnel`. The phone's page says when the others need a VPN.
- `hierarchies` in the config names the Lattice hierarchies that **Where things are** shows, so a network of what connects to what
  stays out of it (#56). The lake's config names `location`.
- **Where things are** (areed145/conn#54), a new panel `hierarchy` and a page on the phone at `/m/#/places`: Lattice's hierarchy opened a
  level at a time, with each thing's last value from Relay and when it came. A thing with no value yet or that has gone without news
  says so, and a closed place counts those inside. New route `/api/hierarchy`. Add `hierarchy` to `panels:` to have it in the consoles.
- **Describe a change**, under the picture of how a kind of case is worked (areed145/dispatch#66). Seer turns a sentence such as "after
  the first step, have ops check the house within 30 minutes" into a draft that shows in the picture, with what wasn't said and what
  Seer guessed marked, for a person to check and turn on. New action `draft_process`. Needs a Seer with `POST /drafts/process` and a
  Dispatch that lets an agent keep a draft.
- **Describe it**, on the first step of a new alarm on the phone (areed145/relay#226). Seer turns a sentence into a draft that opens
  in the form, with what wasn't said and what Seer guessed marked, for a person to check and turn on. New action `draft_alarm`. Needs a
  Seer with `POST /drafts/alarm`; without one the form is as it was. A draft can also be pointed at something else to watch.
- An alarm made on the phone can apply in some operating modes only, such as motion while the house is away
  (areed145/relay#48). **Only in these modes** shows the names the site has, once Relay has said its mode. The alarm's page says when
  it is held back. New route `/api/modes`. Needs a Sigint whose alarms take `modes`.
- An alarm made on the phone can have several conditions, such as "front door open, and below 32 °F outside, unless the heat tape
  is on" (areed145/relay#197). **Add a condition** picks another thing and reading. The try draws each reading, and the alarm's
  page shows each condition as Sigint last saw it, and says when a silent sensor keeps it from being judged. Needs a Sigint whose
  alarms take `conditions`.
- **How cases are worked**, on the phone's page (areed145/relay#224). A process is drawn from top to bottom. Tapping a step opens
  a short form: what is to be done, who does it, how long they have, and who gets it when time runs out. Steps can be added,
  moved and taken out. Each change goes into a draft that Dispatch keeps, with what is wrong with it, until a person turns it
  on for the next case. New routes `/api/processes` and `/api/processes/{name}`, and actions `save_process` and
  `restore_process`. Needs a Dispatch with `PUT /api/processes/{name}`.
- **How to reach me**, on the phone's page (areed145/relay#223). A person picks the channels that reach them and when each is used, sends
  a test page through each, and opening it says it arrived. Relay keeps it, and only that person's. The first page and the
  `on_call` panel warn when a role is held by someone no page would reach, or whose
  test page never arrived. New routes `/api/reach` and `/api/on-call`, and actions `save_reach`,
  `clear_reach`, `test_reach` and `confirm_reach`. Needs a Relay with `/api/reach`; with an older one there are no warnings.
- An alarm's page says who changed it last. Conn tells Sigint who is asking, as it does Dispatch (areed145/relay#222).
- The alarm form can save a draft at any step, or run a quiet trial for a week: the alarm runs and nobody is told, and its page
  lists when it would have gone off. From there a person turns it on, runs it longer or removes it (areed145/relay#221).
- **Alarms on the phone** (areed145/relay#200). Under *Alarms you made* on `/m/`, a person picks a thing from Lattice and one of its readings, says when it's wrong, what it means and who hears, and sees how often it would have gone off in the past week before turning it on. They change and remove it there too. Sigint keeps the alarm and Dispatch keeps who hears; Conn keeps neither. New routes `/api/things`, `/api/readings`, `/api/hears`, `/api/alarms` and `/api/alarms/try`, and actions `save_alarm`, `remove_alarm`, `save_recipient` and `remove_recipient`.

### Fixed

- A step with a form can be finished on the phone (#46). **Done** sent nothing, so Dispatch refused a step whose form asks for a
  note. It now opens the form, and keeps what was typed when Dispatch says it doesn't fit.
- The lake's config gives Conn Sigint's key (`SIGINT_API_KEY` in `lake.env`), so the alarm form works there. When a piece answers
  401, Conn says what to set: the variable that is empty, the token that is missing, or the one that is wrong
  (areed145/relay#200).
- A draft alarm saved with its text cleared is listed by the name of its thing, not as "Unfinished: temperature" (#40).
- An empty `CONN_TOKEN`, such as a blank line in an env file, no longer turns off the `http.token` in the config file and leaves the API open (areed145/relay#220). With no token in the file, Conn runs open as before. `${NAME}` in `http.token` reads the environment, and Conn won't start if it isn't set, where the text itself was the token.
- The phone's pages say "normal priority" where a yellow "normal" under an alarm's title read as if all was well. Only a high or urgent priority has a color (#35).
- **Cancel** on the web page's note prompt sends nothing. It approved or rejected the command anyway (#30).
- Docker's health check asks the port Conn is configured to serve on, from `conn.yaml` or `CONN_PORT`. It always asked 8090, so Conn at the lake, on 8110, showed as unhealthy while it was well (#19).
- A piece whose answer isn't JSON empties only its own panel, where `GET /api/overview` was a 500 and the console showed nothing. The `health` panel reads Lattice's plain-text `ok` as healthy (#13).
- The `health` panel says why a piece that answers isn't well, from the `detail` of its `/healthz`, such as Dispatch's events its check refused (areed145/dispatch#24).
- An owner's refusal comes back unchanged: Helm's `409` "the requester can't approve their own command" is Conn's `409` with the same words, not a `502` that reads as Conn being broken (areed145/relay#103).
- VS Code picks this folder's own `.venv`: the dev kit no longer sets `python.defaultInterpreterPath` to `${workspaceFolder}/...`, which reported an invalid interpreter in the multi-root workspace, and the dev container writes `/workspaces/ops-os.code-workspace` (areed145/relay#133).

### Added

- Conn is the front door (#32): Home, the web page and the phone's page list every piece with its health and a link to its
  own console. `OPS_OS_LINKS` says where a person opens each (areed145/relay#193), and the `health` panel's rows have it as
  `url`. A piece with a link that Conn doesn't read is listed as not checked (`ok` is null). `o` opens the highlighted
  piece on that panel's tab, and `0` lists them from any tab.
- A waiting command shows what it acts on, such as `lock.front_door`, wherever it can be approved: the commands panel, the
  terminal console and its question, and the phone's page (#28). Helm finds it from the target (areed145/helm#23).
- A step whose assignee is away can go back in a queue from its case (#25): **Put it in a queue** on the phone's page, and
  `o` on an open case in the terminal console, which also hands a step to an agent or a person.
- A handover screen (areed145/relay#50). `/m/#/handover` drafts what you have open (cases, steps and commands waiting for
  approval) with a note to edit, and offers it to the next person; `/m/#/handover/<id>` shows it to them with the note in
  view, to accept or decline. A `handovers` panel, a hand-off button on the phone's case page, and the actions
  `handoff_task`, `offer_handover`, `accept_handover`, `decline_handover` and `withdraw_handover`.
- `ask` takes a `case_id`, so Seer's answer is on the case (areed145/relay#50).
- People can sign in with OpenID Connect, such as Pocket ID (`sign_in`, off by default). Every action is then the signed-in person's, and an owner marked `sign_in: true` is asked with that person's own sign-in. `GET /api/session` says who is signed in (areed145/relay#35).
- A step says what its holder should know (areed145/relay#113): Dispatch's `mark`, such as a command that wasn't
  approved in time, shows on the phone's case page and in the `work` panel. The case's timeline says who each page
  went to.
- An `on_call` panel: who holds each role now, until when, and who is next, from Dispatch's rotas (areed145/relay#49).
- The case page shows a cascade (areed145/relay#103): the alarms set off with the case's own in one block, each with
  its state, what the case affects, one timeline line for a run of joined alarms instead of a blank one each, and the
  first line of what Seer answered.
- A site that goes quiet shows: a `sites` panel, and `no news since` on the open cases that came from that site, in the console and on the phone (areed145/relay#110).
- The shared developer kit's work tracking: bug and gap issue forms, a pull request template that links its issue, a Triage workflow that keeps the `needs triage` label honest, a Drills workflow that runs the five drills in `relay/drill/` against each change, and a shorter "Working here" section in `CLAUDE.md`.
- Conn on the phone (Ops OS #61): `/m/` shows the triage queue, and `/m/#/case/<id>` (where a page's link lands)
  shows one case with what to do, its live values and its chain on Relay, with Accept, False alarm and Part of
  another. `/m/#/command/<id>` does the same for a command waiting for approval.
- `GET /api/case/{id}` and `GET /api/command/{id}`: one case or command from its owner, with Relay's chain of messages
  sharing its correlation and the last values of its entities.
- Triage actions `accept_case`, `decline_case` and `merge_case`, forwarded to Dispatch (#84).
- Panels `triage` (cases waiting for triage), `state` (Relay's last values) and `sources` (source liveness) (#44, #45).
- A home deploy for the lake NUC on port 8110 (`deploy/`) (#34).
- A terminal console: `conn` with no command, and in the browser at `/` with textual-serve, on a computer or a phone. It has a Home that says what needs a person, a tab per panel, one case or command in full, and the same actions as the web page. The web page moves to `/web`; `/m/` stays. `http.console`, `http.console_sign_in`, `http.console_act` and `http.consoles` set how it is served. Opened without a sign-in, as at the lake, it only shows things (#22).
