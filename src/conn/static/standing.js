/* The alarms a site came with (Sigint's site alarms), and the notes and cases that Dispatch's page rules and triggers make of
   events (its standing rules): what each says, and a person's change to it (areed145/conn#71). Loaded after alarms.js, whose
   words and fields it uses. A change is laid over the site's own by its owner, and taking it back is one tap. */
const wordy = name => roleSays(String(name || "").replace(/-/g, " "));

/* A site alarm as alarms.js reads one. */
function shapeOf(g, s = g.settings) {
  const kind = String(g.monitor).split(":")[0], {summary, ...set} = s;
  return kind === "silent" ? {silent_after: set.silent_after} : kind === "forecast" ? {forecast: set}
    : kind === "conditions" ? {conditions: g.conditions} : {role: g.role, limit: {...set, holds: g.holds}};
}
const saysSite = (g, s) => readable(() => saysWhen(shapeOf(g, s), g.unit, g.readings, g.tag), UNREAD);
const unworded = (g, says = saysSite(g)) => g.conditions || says === UNREAD ? says : says.replace(/^./, c => c.toLowerCase());  // conditions start with a name
/* One that no alarm record words is named by when it goes off too: a thing can have one for its limit and one for its silence. */
const siteTitle = g => text(g.settings.summary) || `${nameOf({name: bare(g.name), role: g.role})}: ${unworded(g)}`;

/* Which rules an alert of this alarm starts, as far as the alarm's own fields tell: true, false, or null when a rule asks for
   something that only the alert itself will say. Dispatch decides it when one comes. */
const all3 = xs => xs.includes(false) ? false : xs.includes(null) ? null : true;
function fitsSubject(pattern, subject) {
  const p = pattern.split("."), many = p[p.length - 1] === ">";
  if (many ? subject.length < p.length : subject.length !== p.length) return false;
  return all3(p.map((x, i) => x === "*" || x === ">" ? true : subject[i] == null ? null : x === subject[i]));
}
function hears(g, r) {
  const said = {kind: "sigint.alert.opened", service: "sigint"};
  for (const k of ["class", "record", "asset", "monitor", "priority", "entity", "cause", "consequence", "response"]) if (k in g) said["data." + k] = g[k];
  if (g.site) said.site = g.site;
  const fits = when => all3(Object.entries(when).map(([k, want]) => k in said ? [].concat(want).includes(said[k]) : null));
  const each = r.match.map((m, i) => all3([fitsSubject(m, ["sigint", g.site || null, "alert", "opened"]), fits(r.when[i] || {})]));
  return each.includes(true) ? true : each.includes(null) ? null : false;
}
/* What a trigger starts for an alarm: the alarm's own process, or the one for every alarm without its own. */
const startsFor = (g, r) => g && r.alarms && Object.hasOwn(r.alarms, g.record) ? r.alarms[g.record] : r;
const areaRoles = r => [...new Set((r.areas || []).map(a => text(a.to)))].join(", ");
const saysHearing = (r, g) => r.kind === "trigger" ? `Opens a case for ${startsFor(g, r).person || startsFor(g, r).to || "whoever its process says"}${areaRoles(r) ? `, or whoever has the area it is in (${areaRoles(r)})` : ""}` : `${r.quiet ? "One quiet page to" : "Pages"} ${r.to || "whoever has the case"}`;
function saysHeard(g, v) {
  if (v.errors.dispatch) return "";
  const sure = v.rules.filter(r => hears(g, r)), maybe = v.rules.filter(r => r.on && hears(g, r) === null), on = sure.filter(r => r.on);
  const may = maybe.length ? `It may reach people through ${maybe.map(r => wordy(r.name)).join(", ")} too` : "";
  if (on.length) return [...on.map(r => saysHearing(r, g)), may].filter(Boolean).join(". ");
  return may ? may.replace(" too", "") : sure.length ? "Nobody: what tells people about it is off" : "Kept, and nobody is told";
}
const chips = (...said) => said.filter(Boolean).map(x => `<span class="chip normal">${esc(x)}</span>`).join("");
const card = (to, title, meta, ...said) => `<a class="case card" href="#/${to}"><p><b>${esc(title)}</b></p><p class="meta">${meta.filter(Boolean).map(x => `<span>${esc(x)}</span>`).join("")}${chips(...said)}</p></a>`;
const watching = g => !g.on ? "off" : g.status === "paused" ? "paused" : g.status === "review" ? "not watching" : "";

/* What its page says, with a gap for each thing that the event fills in. */
const saysTitle = r => { const x = text(r.title).replace(/\{[^{}]*\}/g, "…"); return /[^…\s]/.test(x) ? `“${x}”` : ""; };
/* Relay's watches on the pieces of Ops OS. It pages by itself (``to``) for what no case can be opened about, and for the rest
   one of Dispatch's triggers does. */
const WAITS = {30: "30 seconds", 60: "1 minute", 120: "2 minutes", 300: "5 minutes", 600: "10 minutes", 900: "15 minutes", 1800: "30 minutes", 3600: "1 hour"};
const waits = s => WAITS[s] || (s < 60 ? `${+s} seconds` : s < 5400 ? `${+(s / 60).toFixed(1)} minutes` : `${+(s / 3600).toFixed(1)} hours`);
const saysPiece = (p, s = p) => `${/^Nothing is heard/.test(p.title) ? "Silent" : "Not working"} for ${waits(s.after_s)}`;
function saysPieceHeard(p, v) {
  if (!p.on) return "";
  if (p.to) return `Relay at ${p.site} pages ${p.to.join(", ")} itself`;
  if (v.errors.dispatch) return "";
  const through = v.rules.filter(r => r.match.some(m => fitsSubject(m, ["relay", p.site, "piece", "stopped"])));
  const on = through.filter(r => r.on);
  return on.length ? on.map(r => saysHearing(r)).join(". ") : through.length ? "Nobody: what tells people about it is off" : "Nobody: Dispatch has no trigger for it";
}

/* Every one that there is, as a row: its name, what to show under it, how it stands, and what a search looks in. ``same`` is the same
   for one kind of alarm on many things: what it says without the thing's name. When it doesn't name it, it can differ in a number, and its settings have to be the same. */
function rowsOf(v) {
  const row = (to, title, meta, state, more = {}) => {
    const states = [more.now, state].filter(Boolean);  // one that is only partly watched can go off too
    return {title, meta: meta.filter(Boolean), states, on: !!more.now, html: card(to, title, meta, ...states), ...more};
  };
  const now = v.now || [], whole = s => new RegExp(`(^|[^\\p{L}\\p{N}])${s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?![\\p{L}\\p{N}])`, "gu");
  const made = v.alarms.map(a => row("alarm/" + encodeURIComponent(a.id), titled(a), [readable(() => saysWhen(a.alarm, a.unit, a.conditions, a.tag), UNREAD),
    v.errors.dispatch || a.stage === "draft" ? "" : saysWho(a.rule)], saysStage(a), {thing: bare(a.name), now: going(a.asset, null, now)}));
  const site = v.site.map(g => {
    const title = siteTitle(g), thing = bare(g.name), cut = thing ? title.replace(whole(thing), "$1") : title, named = cut !== title;
    const {summary, ...set} = g.settings, says = (named ? cut : title.replace(/\d+/g, "")).replace(/\s+/g, " ").replace(/^[\s:,·-]+|[\s:,·-]+$/g, "");
    return row("site-alarm/" + encodeURIComponent(g.id), title, [text(g.settings.summary) && saysSite(g), g.on ? saysHeard(g, v) : ""], g.second_person && g.weakened ? watching(g) || "looser" : watching(g), {thing: thing || title, says, now: going(g.asset, g.monitor, now), same: [g.monitor, says, named ? "" : JSON.stringify(set)].join("\n")});
  });
  const rules = v.rules.map(r => row("rule/" + encodeURIComponent(r.id), wordy(r.name), [saysTitle(r), saysHearing(r)], r.on ? "" : "off", {rule: true}));
  const pieces = (v.pieces || []).map(p => row("piece/" + encodeURIComponent(p.id), p.title, [saysPiece(p), saysPieceHeard(p, v)], p.on ? "" : "off", {now: p.on && p.status === "stopped" ? "stopped now" : ""}));
  return [...made, ...site, ...rules, ...pieces].sort((a, b) => a.title.localeCompare(b.title, undefined, {numeric: true}));
}
/* The rows by name: those going off, the others, and apart from both the rules that say who hears. Where an alarm came from makes no
   difference to a person looking for the one that went off. The same alarm on many things is one card that opens. */
const MANY = 4, MOST = 100;  // things that make it many, and cards that one search shows
function cards(rows, find = "") {
  const words = find.toLowerCase().split(/\s+/).filter(Boolean);
  const got = rows.filter(r => { const said = [r.title, r.thing, ...r.states, ...r.meta].join(" ").toLowerCase(); return words.every(w => said.includes(w)); });
  const part = (name, some, note = "") => some.length ? `<h2>${name} (${some.length})</h2>${note}${words.length ? some.slice(0, MOST).map(r => r.html).join("") + (some.length > MOST ? `<p class="note">and ${some.length - MOST} more: say more of its name</p>` : "") : byKind(some)}` : "";
  return part("Going off now", got.filter(r => r.on)) + part("Alarms", got.filter(r => !r.on && !r.rule))
    + part("Who is told", got.filter(r => r.rule), `<p class="note">Each of these tells someone when it hears something, such as one of the alarms above.</p>`);
}
function byKind(rows) {
  const kinds = new Map();
  for (const r of rows) if (r.same) kinds.set(r.same, [...(kinds.get(r.same) || []), r]);
  const seen = new Set();
  return rows.map(r => {
    const all = r.same ? kinds.get(r.same) : [];
    if (all.length < MANY) return r.html;
    if (seen.has(r.same)) return "";
    seen.add(r.same);
    const one = i => { const said = new Set(all.map(x => x.meta[i] || "")); return said.size === 1 ? [...said][0] : ""; };
    const states = new Map();
    for (const s of all.flatMap(x => x.states)) states.set(s, (states.get(s) || 0) + 1);
    const meta = [`${all.length} things: ${all.slice(0, 3).map(x => x.thing).join(", ")}${all.length > 3 ? "…" : ""}`, one(0), one(1)].filter(Boolean);
    return `<details class="card many"><summary><b>${esc(all.every(x => x.title === r.title) ? r.title : upperFirst(r.says || r.title))}</b><span class="meta">${meta.map(x => `<span>${esc(x)}</span>`).join("")}${chips(...[...states].map(([s, n]) => n === all.length ? s : `${n} ${s}`))}</span></summary>${all.map(x => x.html).join("")}</details>`;
  }).join("");
}

/* The times to pick from, with the one in use as its owner writes it: 1d takes the place of 1D. */
const timesWith = (times, now) => ({...Object.fromEntries(Object.entries(times).map(([k, x]) => [x === lasts(now) ? now : k, x])), [now]: lasts(now)});

/* What to send: what was changed before and is in use, with what the form says now and didn't when it was drawn. What no longer
   fits isn't in use, and the form doesn't show it, so it goes. The owner leaves out what is as the site has it. */
function changeOf(row, now, seen) {
  const used = row.settings || row, out = Object.fromEntries(Object.entries(row.change || {}).filter(([k, x]) => x != null && k !== "on" && String(used[k]) === String(x)));
  for (const k in now) if (String(now[k]) !== String(seen[k])) out[k] = now[k];
  return out;
}
/* The buttons under a form. ``what`` is the action's name: alarm or rule. */
function wire(what, row, read, also = () => ({})) {  // ``also`` is what goes along, for an alarm that takes two people
  const seen = read();  // as the page has it: a field may show a text a little differently than it was sent
  const on = (id, f) => { const b = document.getElementById(id); if (b) b.onclick = f; }, here = location.hash;
  const go = async (button, action, fields, said) => {
    button.disabled = true;
    try {
      const got = await send(action, row.id, {version: row.version, ...fields});
      toast(got.asked ? IT_WAITS : got.pending ? `Saved. It counts ${what === "piece" ? "once that site has heard" : "from Sigint's next look"}` : said);
      if (location.hash === here) route();
    } catch (e) { toast(e.message); button.disabled = false; }
  };
  const formed = turnedOn => { const now = read(); return {change: {...changeOf(row, now, seen), on: turnedOn, ...also(turnedOn && !row.on)}}; };
  const tried = f => e => { try { f(e); } catch (err) { toast(err.message); } };
  on("save-change", tried(e => go(e.target, "change_" + what, formed(row.on), "Saved")));
  on("turn-on", tried(e => go(e.target, "change_" + what, formed(true), "It's on")));
  on("restore", e => go(e.target, "restore_" + what, also(true), "It's back to the original"));
  let sure = false;
  on("turn-off", async e => {
    const b = e.target;
    let off;
    try { off = formed(false); } catch (err) { return toast(err.message); }
    if (sure) return go(b, "change_" + what, off, "It's off");
    b.disabled = true;
    try {
      const mind = (await send("change_" + what, row.id, {version: row.version, ...off, dry_run: true})).warnings || [];
      if (!b.isConnected) return;  // the person has moved on
      document.getElementById("mind").innerHTML = mind.map(x => `<p class="err">${esc(x.replace(/^./, c => c.toUpperCase()))}.</p>`).join("");
      sure = true; b.textContent = row.second_person ? "Ask to turn it off" : "Turn it off: nobody is told any more";
    } catch (err) { toast(err.message); }
    b.disabled = false;
  });
}
const buttons = (row, form) => `<div id="mind"></div><div class="actions">${form ? `<button class="${row.on ? "primary " : ""}wide" id="save-change">Save the change</button>` : ""}
  <button class="${row.on ? "" : "primary "}wide" id="${row.on ? "turn-off" : "turn-on"}">${row.on ? "Turn it off" : "Turn it on"}</button>
  ${row.change || row.unread ? `<button class="wide" id="restore">Go back to the original</button>` : ""}</div><p class="note"><a href="#/alarms">All alarms</a></p>`;
const saidCard = facts => `<div class="card">${facts.filter(([, x]) => text(x)).map(([k, x]) => `<p class="said"><span class="label">${k}</span>${esc(x)}</p>`).join("")}</div>`;
const changedBy = row => row.change ? `<span>changed ${when(row.at)}${row.by ? " by " + esc(row.by) : ""}</span>` : "";
const input = (id, value, more = "") => `<input id="set-${id}" value="${esc(value)}" ${more}>`;

/* An alarm of Sigint's and a rule of Dispatch's show nothing of Relay's, so its troubles don't belong there. */
const butRelay = ({relay, ...rest}) => errors(rest);
async function everything() {
  const mine = turn, [made, came] = await Promise.all([api("/api/alarms"), api("/api/site-alarms")]);
  return mine === turn ? {...made, ...came, errors: {...made.errors, ...came.errors}} : null;  // else the person has moved on
}
const gone = (what, v, owner) => { main.innerHTML = `<p class="err">${v.errors[owner] ? `${esc(what)} can't be read: ${esc(v.errors[owner])}` : `${esc(what)} isn't there any more.`}</p><p><a href="#/alarms">All alarms</a></p>`; };

/* The steps of the case that an alarm opens, and the way to change them. */
function stepsFor(g, v, processes) {
  const names = [...new Set(v.rules.filter(r => r.kind === "trigger" && r.on && hears(g, r)).map(r => startsFor(g, r).process))];
  return processes.filter(p => names.includes(p.name)).map(p => `<h2>Steps when it goes off</h2><div class="card">
    ${p.description ? `<p><span class="label">Aim</span>${esc(p.description)}</p>` : ""}<ol class="steps">${p.steps.map(s => `<li>${esc(titleOf(s))}</li>`).join("")}</ol>
    <p><a href="${processLink(p.name)}">Change the steps</a></p></div>`).join("");
}

/* Its limits that are a number. A door or a switch is open or not, which Sigint has as 0.5 on a reading that ``holds``. */
const numbersOf = g => ["low", "high"].filter(k => k in g.settings && !(g.holds && g.settings[k] === 0.5));

async function siteAlarmView(id) {
  const mine = turn, [v, processes] = await Promise.all([everything(), api("/api/processes").catch(() => [])]);  // without them the alarm still shows
  if (!v || mine !== turn) return;
  const g = v.site.find(x => x.id === id);
  if (!g) return gone("This alarm", v, "sigint");
  const s = g.settings, shown = [], fields = [], has = k => k in s && k !== "summary";
  const add = (k, label, html) => { shown.push(k); fields.push(field(label, html)); };
  const unit = g.unit ? ` (${esc(g.unit)})` : "", number = `type="number" step="any" inputmode="text"`;
  for (const k of numbersOf(g)) add(k, `Goes off ${k === "low" ? "below" : "above"}` + unit, input(k, s[k], number));
  const choose = (k, times, now) => `<select id="set-${k}">${options(timesWith(times, now), now)}</select>`;
  if (/^(limits|forecast):/.test(g.monitor)) { s.on_delay = s.on_delay || "0min"; add("on_delay", "Once it has been so for", choose("on_delay", TIMES, s.on_delay)); }
  const {"0min": _, ...some} = TIMES;
  if (has("silent_after")) add("silent_after", "No reading for", choose("silent_after", some, s.silent_after));
  if (has("horizon")) add("horizon", "Looks ahead", choose("horizon", some, s.horizon));
  add("summary", "What the page says", input("summary", s.summary || "", `maxlength="200"`) + (shown.includes("low") || shown.includes("high") ? `<p class="note">If it names a limit that you change, change it here too.</p>` : ""));
  main.innerHTML = `<h1>${esc(siteTitle(g))}</h1><p class="meta">${priority(g)}<span id="going"></span>${chips(watching(g))}${changedBy(g)}</p>
    ${g.note ? `<div class="card"><p class="err">${esc(g.note)}</p></div>` : ""}${g.pending ? `<div class="card"><p>The change counts from Sigint's next look.</p></div>` : ""}
    ${saidCard([["Goes off when", saysSite(g)], ["The original", g.change ? [saysSite(g, g.own), text(g.own.summary) && `“${g.own.summary}”`].filter(Boolean).join("\n") : ""], ["Watches", [bare(g.name), g.role].filter(Boolean).join(" · ")], ["Only in mode", (g.modes || []).join(", ")], ["Why it matters", g.consequence],
      ["What to do", g.response], ["Who hears", g.on ? saysHeard(g, v) : "Nobody: it is off"], ["Comes from", g.from ? `${g.from}'s setup` : "Sigint's assets file"]])}
    ${g.on && !v.errors.dispatch ? heardLinks(v.rules.filter(r => hears(g, r))) + stepsFor(g, v, processes) : ""}<div id="shelf"></div><div id="notes-of"></div>${butRelay(v.errors)}${fields.join("")}${secondFields(g)}${buttons(g, true)}`;
  if (g.second_person && g.waiting) drawChanges(document.getElementById("changes"), [{title: "This change waits", ...g.waiting}], v.viewer);
  sayGoing(g.asset, g.monitor);
  if (g.on && g.record) drawShelf({alarm: g.record, title: siteTitle(g), site: g.site, about: g.entity, thing: bare(g.name), shared: true});  // one without a record has no name to shelve it by
  if (g.entity) drawNotes(g.entity, bare(g.name));
  wire("alarm", g, () => {
    const now = {};
    for (const k of shown) {
      const x = document.getElementById("set-" + k).value.trim();
      if ((k === "low" || k === "high") && (x === "" || !isFinite(+x))) throw new Error("Give the limit as a number.");
      now[k] = k === "low" || k === "high" ? +x : x;
    }
    return now;
  }, back => secondSaid(g, v.viewer, back));
}
const heardLinks = rules => rules.length ? `<p class="note">Told through ${rules.map(r => `<a href="#/rule/${encodeURIComponent(r.id)}">${esc(wordy(r.name))}</a>`).join(", ")}</p>` : "";

/* The fields an event must have, as a person can read them. */
const saysFields = when => Object.entries(when).map(([k, x]) => `${k.replace(/^data\./, "")} is ${[].concat(x).join(" or ")}`).join("\n");

async function ruleView(id) {
  const mine = turn, [v, processes] = await Promise.all([everything(), api("/api/processes").catch(() => [])]);
  if (!v || mine !== turn) return;
  const r = v.rules.find(x => x.id === id);
  if (!r) return gone("This", v, "dispatch");
  const can = k => r.can.includes(k), shown = [], fields = [];
  let roles = [];
  if (can("to")) try { roles = (await api("/api/hears" + (r.site ? "?site=" + encodeURIComponent(r.site) : ""))).roles; } catch (e) { v.errors.dispatch = e.message; }
  if (mine !== turn) return;  // the person has moved on
  if (can("to")) {
    const held = Object.fromEntries(roles.map(x => [x.role, x.people.length ? `${x.role}, now ${x.people.join(", ")}` : `${x.role}, nobody at this hour`]));
    shown.push("to");
    fields.push(field("Who hears", `<select id="set-to">${options(held, r.to, r.to ? "" : "Whoever has the case")}</select>`));
  }
  if (can("quiet")) { shown.push("quiet"); fields.push(field("How", `<select id="set-quiet"><option value="false" ${r.quiet ? "" : "selected"}>With a sound</option><option value="true" ${r.quiet ? "selected" : ""}>Without a sound</option></select>`)); }
  if (can("title")) { shown.push("title"); fields.push(field("What the page says", input("title", r.title))); }
  if (can("message")) { shown.push("message"); fields.push(field("Under it", `<textarea id="set-message" rows="2">\n${esc(r.message)}</textarea>` + `<p class="note">What is in { } is filled in from the event.</p>`)); }
  const heard = r.on ? v.site.filter(g => g.on && hears(g, r)) : [];
  main.innerHTML = `<h1>${esc(wordy(r.name))}</h1><p class="meta">${chips(r.on ? "" : "off")}${changedBy(r)}</p>
    ${r.note ? `<div class="card"><p class="err">${esc(r.note.replace(/^./, c => c.toUpperCase()))}</p></div>` : ""}
    ${saidCard([["What it does", r.on ? saysHearing(r) : "Nothing: it is off"], ["When it hears", r.match.map((m, i) => [m, saysFields(r.when[i] || {})].filter(Boolean).join("\n")).join("\nor ")], ["How the case is worked", r.process ? wordy(r.process) : ""], ["With steps of their own", Object.keys(r.alarms || {}).map(wordy).join(", ")],
      ["The original", r.change ? [saysHearing({...r, ...r.own}), text(r.own.title) && `“${r.own.title}”`].filter(Boolean).join("\n") : ""], ["Comes from", r.site ? `${r.site}'s setup` : "Dispatch's config file"]])}
    ${processes.some(p => p.name === r.process) ? `<p class="note"><a href="${processLink(r.process)}">See or change the steps</a></p>` : ""}
    ${heard.length ? `<p class="note">${r.kind === "trigger" ? "At least " : ""}${heard.length} alarm${heard.length === 1 ? " tells" : "s tell"} people through this.</p>` : ""}
    ${butRelay(v.errors)}${fields.join("")}${r.can.length ? secondFields(r) : ""}${r.can.length ? buttons(r, fields.length > 0) : `<p class="note">A plug-in decides what this hears, so it can't be changed here.</p>`}`;
  wire("rule", r, () => {
    const now = {};
    for (const k of shown) { const x = document.getElementById("set-" + k).value; now[k] = k === "quiet" ? x === "true" : k === "message" ? x : x.trim(); }
    if ("title" in now && !now.title && r.title) throw new Error("Say what the page says.");
    if ("to" in now && !now.to) delete now.to;
    return now;
  }, back => secondSaid(r, v.viewer, back));
}

async function pieceView(id) {
  const v = await everything();
  if (!v) return;
  const p = (v.pieces || []).find(x => x.id === id);
  if (!p) return gone("This", v, "relay");
  const now = p.status === "up" ? "It works" : p.status === "stopped" || p.problem ? `${(p.problem || "no answer").replace(/^./, c => c.toUpperCase())}, since ${when(p.since)}` : "Not known yet";
  main.innerHTML = `<h1>${esc(p.title)}</h1><p class="meta">${chips(p.on ? "" : "off")}${changedBy(p)}</p>
    ${p.untold ? `<div class="card"><p class="err">${esc(p.untold.replace(/^./, c => c.toUpperCase()))}</p></div>` : ""}${p.pending ? `<div class="card"><p>The change counts once ${esc(p.site)} has heard of it.</p></div>` : ""}
    ${saidCard([["Now", now], ["Goes off when", saysPiece(p)], ["The original", p.change ? saysPiece(p, p.own) : ""], ["Why it matters", p.means.replace(/^./, c => c.toUpperCase())],
      ["Who hears", p.on ? saysPieceHeard(p, v) : "Nobody: it is off"], ["Comes from", `Relay's config file at ${p.site}`]])}
    ${errors(v.errors)}${field("Once it has been so for", `<select id="set-after_s">${options({...WAITS, [p.after_s]: waits(p.after_s)}, String(p.after_s))}</select>`)}${buttons(p, true)}`;
  wire("piece", p, () => ({after_s: +document.getElementById("set-after_s").value}));
}
