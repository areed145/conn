/* Making an alarm on the phone (areed145/relay#200): what to watch and when it's wrong, what it means, who hears, then what it
   would have done last week. Loaded before the page's own script, whose main, api, esc, when and toast it uses.
   The alarm being made is in this browser tab until it is saved: as a draft that does nothing, on trial, where nobody is told, or
   on. Sigint has the alarm in each, and Dispatch who hears about it (areed145/relay#221). */
const STEPS = ["thing", "what", "also", "cond", "means", "who", "try"];
const LIMITS = ["below", "above", "on", "off"];  // what one condition of several can be
const WRONG = {below: "Below", above: "Above", falling: "Falling toward", rising: "Rising toward", silent: "Silent"};
/* What a reading is called when it reads 1, and when it reads 0. A lock of its own (lock.front) reads 1 when it is locked, and a
   sensor of the class lock (binary_sensor.front) when it is unlocked. Which of them it is isn't guessed at. */
const PLAIN = "-";  // in place of a tag: as every alarm said it before each had its own words
const LOCKS = ["locked", "unlocked"];
const OPENS = ["door", "window", "garage_door", "opening", "cover"];
function statesOf(role, tag) {
  if (tag === PLAIN) return ["on or open", "off or shut"];
  const kind = String(tag || "").split("/").pop().split(".")[0];
  if (kind === "lock") return ["locked", "unlocked"];
  if (role === "lock") return kind === "binary_sensor" ? ["unlocked", "locked"] : ["on", "off"];
  if (OPENS.includes(role) || kind === "cover") return ["open", "shut"];
  return ["switch", "light", "fan", "input_boolean"].includes(kind) ? ["on", "off"] : ["on or open", "off or shut"];
}
const upperFirst = s => s.replace(/^./, c => c.toUpperCase());
/* What the reading is when it is wrong, in its own words. */
const kindSays = (d, k, long = " too long") => k === "on" || k === "off" ? upperFirst(statesOf(d.role, d.tag)[k === "on" ? 0 : 1]) + long : WRONG[k];
const TIMES = {"0min": "At once", "5min": "5 minutes", "10min": "10 minutes", "15min": "15 minutes", "30min": "30 minutes", "1h": "1 hour",
  "2h": "2 hours", "4h": "4 hours", "6h": "6 hours", "8h": "8 hours", "12h": "12 hours", "1D": "1 day", "2D": "2 days", "3D": "3 days"};
const PLACE = ["entity", "place", "where", "site", "namespace", "tag_scheme", "role_attribute", "role", "cause", "class"];

let draft = null, turn = 0, saving = false;  // turn: which drawing of the form is the newest, so a late answer draws nothing
const keep = () => { try { sessionStorage.setItem("alarm-draft", JSON.stringify(draft)); } catch (e) {} };
function load() { if (!draft) try { draft = JSON.parse(sessionStorage.getItem("alarm-draft")); } catch (e) {} return draft; }
const bare = s => String(s || "").split("/").slice(-1)[0];
const TRIAL = 7;  // days
const LONGEST = 31;  // days, Sigint's
const WEEK = from => new Date(Math.min(Math.max(Date.now(), +new Date(from || 0)) + TRIAL * 864e5, Date.now() + LONGEST * 864e5 - 6e4)).toISOString();
/* A time as a person says it. A site's own files can hold others than the form offers, such as 2min or 1d. */
function lasts(s) {
  const m = /^(\d+)\s*(s|min|m|h|d)$/i.exec(s || "");
  return TIMES[s] || (m ? `${m[1]} ${{s: "second", m: "minute", h: "hour", d: "day"}[m[2][0].toLowerCase()]}${m[1] === "1" ? "" : "s"}` : s || "");
}

/* What a reading's limit is, as Sigint takes it. */
function limitOf(d) {
  const flips = d.kind === "on" || d.kind === "off", l = {[d.kind === "below" || d.kind === "off" ? "low" : "high"]: flips ? 0.5 : +d.limit};
  if (d.lasting && d.lasting !== "0min") l.on_delay = d.lasting;
  if (flips || d.holds) l.holds = true;
  else if (d.unheld) l.holds = false;  // somebody said so over the API, and leaving it out means the opposite
  return l;
}
/* And back: the kind, the limit and how long, for the form. On and off always hold, so holds is only what a number says. */
function wordsOf(l) {
  const low = l.low != null, flips = l.holds && (low ? l.low : l.high) === 0.5;
  return {kind: flips ? low ? "off" : "on" : low ? "below" : "above", limit: low ? l.low : l.high, holds: !flips && !!l.holds, ...(l.holds === false ? {unheld: true} : {}), lasting: l.on_delay || "0min"};
}
/* From a number to on or off, or back: what it was on the other side is there again. "Above" must not come back as "below". */
function flipped(x, first) { if (x.kind !== "silent") [x.kind, x.other] = [x.other || first, x.kind]; }
const joined = d => (d.more || []).length > 0;
const lacksLimit = d => !d.kind || !["on", "off", "silent"].includes(d.kind) && (String(d.limit ?? "").trim() === "" || !isFinite(+d.limit));
/* Several conditions as Sigint takes them: the alarm's own reading first, which is what the alert is about. One that a draft
   hasn't come to the limit of keeps its thing and its role, and Sigint says what is missing. */
function joinedOf(d) {
  const at = x => ({...x.watch, role: x.role, ...(lacksLimit(x) ? {} : limitOf(x)), ...(x.stale ? {stale_after: x.stale} : {})});
  return {[d.join || "all"]: [at(d), ...d.more.map(m => m.not ? {not: at(m)} : at(m))]};
}
/* What a join joins, or null for a condition on a reading. Sigint keeps a draft as it was sent, so it can be anything. */
const kidsOf = c => c && typeof c === "object" && !Array.isArray(c) ? "all" in c || "any" in c ? [c.all, c.any].find(Array.isArray) || [] : null : [];
/* The conditions of an alarm as the form has them, or null when they say more than it can show. */
function moreOf(c, seen) {
  const join = c && c.all ? "all" : c && c.any ? "any" : null;
  if (!join || !Array.isArray(c[join]) || c.on_delay) return null;
  const rows = [];
  for (const [i, x] of c[join].entries()) {
    if (!x || typeof x !== "object") return null;
    const leaf = x.not || x, s = (seen || [])[i] || {}, {entity, place, where, role, stale_after} = leaf;
    if (x.not && (!i || x.on_delay) || !role || !(entity || place)) return null;
    const limit = leaf.low == null && leaf.high == null ? {kind: null, limit: "", lasting: leaf.on_delay || "0min"} : wordsOf(leaf);
    rows.push({watch: JSON.parse(JSON.stringify({entity, place, where})), role, name: bare(s.name || entity || place), unit: s.unit || "", tag: s.tag, stale: stale_after, not: !!x.not, ...limit});
  }
  return {join, rows};
}
/* The draft as Sigint takes it. What an alarm already says that this form doesn't show goes back as it was. */
function alarmOf(d) {
  const n = +d.limit, a = {}, blank = String(d.limit ?? "").trim() === "";  // a draft may not have come to its limit yet
  for (const k of PLACE) if (d.was && d.was[k] != null) a[k] = d.was[k];
  if (!d.was) Object.assign(a, d.thing, {role: d.role});
  if (joined(d)) {
    delete a.role; delete a.where;  // each condition has its own
    if (!a.entity && !a.place) for (const k of ["entity", "place"]) if (d.watch[k]) a[k] = d.watch[k];
    a.conditions = joinedOf(d);
  } else if (d.was && d.was.conditions) { delete a.entity; delete a.place; Object.assign(a, d.watch, {role: d.role}); }  // the others were taken away
  if (joined(d)) ;
  else if (d.kind === "silent") a.silent_after = d.lasting;
  else if (!d.kind) ;  // nobody has said which side of the limit is wrong
  else if (d.kind === "falling" || d.kind === "rising") a.forecast = {[d.kind === "falling" ? "low" : "high"]: blank ? null : n, horizon: d.lasting};  // a draft keeps which way
  else if (blank && !["on", "off"].includes(d.kind)) ;
  else a.limit = limitOf(d);
  a.summary = (d.summary || "").trim();
  for (const k of ["consequence", "response"]) if ((d[k] || "").trim()) a[k] = d[k].trim();
  a.severity = d.severity;
  if (d.within) a.respond_within = d.within;
  if ((d.modes || []).length) a.modes = d.modes;
  return a;
}
/* Whose mode holds an alarm back: the site's, or that of one thing, such as a well in workover. */
const saysHeld = g => `${text(g.suppressed.of) || text(g.site)} is in mode ${text(g.suppressed.mode)}`;
/* The area that sent a case to who has it, or why it went where its process says. */
const saysArea = a => { const place = text(a.name) || text(a.id); return text(a.why) ? `${place ? `${place}, but it` : "It"} went where its process says: ${text(a.why)}` : `${place}, which ${text(a.role)} has`; };
/* How bad it is if nobody acts: consequence_level, which was called severity (areed145/relay#403). */
const levelOf = a => a.consequence_level || a.severity;
/* The operating modes it applies in, none for all of them. */
const modesOf = a => Array.isArray(a.modes) ? a.modes.filter(m => m && typeof m === "string") : [];
/* An alarm as a draft to change, or null when it says more than this form can show (a band, or a trend's own window). */
function draftOf(got, rule) {
  const a = got.alarm, l = a.limit, f = a.forecast;
  const d = {name: bare(got.name), site: got.site, unit: got.unit || "", tag: got.tag, id: got.id, version: got.version, stage: got.stage || "on", was: a, role: a.role, ruleVersion: rule ? rule.version : null,
    summary: a.summary || "", consequence: a.consequence || "", response: a.response || "", severity: levelOf(a) || (got.stage === "draft" ? null : "major"), within: a.respond_within || "", modes: modesOf(a),
    to: rule ? rule.rule.to : null, trigger: rule ? rule.rule.trigger : null, quiet: rule ? rule.rule.quiet : false};
  if (a.silent_after) Object.assign(d, {kind: "silent", lasting: a.silent_after});
  else if (f) Object.assign(d, f.low != null || !("high" in f) && "low" in f ? {kind: "falling", limit: f.low ?? ""} : {kind: "high" in f ? "rising" : null, limit: f.high ?? ""}, {lasting: f.horizon});
  else if (l) Object.assign(d, wordsOf(l));
  const m = a.conditions ? moreOf(a.conditions, got.conditions) : null;
  if (a.conditions) {
    if (!m || m.rows.length < 2) return null;
    const {not, ...first} = m.rows[0];
    Object.assign(d, first, {join: m.join, more: m.rows.slice(1)});
  } else d.watch = Object.fromEntries(["entity", "place", "where"].filter(k => a[k] != null).map(k => [k, a[k]]));
  d.auto = autoSays(d);  // a text the form wrote follows a change to the limit; a person's own stays
  const older = [PLAIN, null].map(tag => autoSays({...d, tag, more: (d.more || []).map(m => ({...m, tag}))}));
  if ([...older, ...[d.auto, ...older].map(x => x.replace(nameOf(d), () => d.name))].includes(d.summary)) d.auto = d.summary;  // as the form wrote it before it said which reading, or that a door is open
  if (d.stage === "draft" && [d.name, ""].includes(d.summary)) d.auto = d.summary;  // it had come no further than the name
  Object.assign(d, {first: {kind: d.kind, lasting: d.lasting}, wasRule: rule ? rule.rule : null});
  const same = (x, y) => JSON.stringify(x, Object.keys(x || {}).sort()) === JSON.stringify(y, Object.keys(y || {}).sort());
  if (d.stage === "draft" && !m && (!(a.entity || a.place) || !a.role)) return null;  // a draft that says too little to go on with
  const deep = x => Array.isArray(x) ? x.map(deep) : x && typeof x === "object" ? Object.fromEntries(Object.keys(x).filter(k => x[k] != null && x[k] !== false && x[k] !== "0min").sort().map(k => [k, deep(x[k])])) : x;
  const back = alarmOf(d);
  if (m) return JSON.stringify(deep(back.conditions)) === JSON.stringify(deep(a.conditions)) ? d : null;
  const full = x => Object.fromEntries(Object.entries(x || {}).filter(([, v]) => v != null && v !== false));
  return back.silent_after === a.silent_after && same(full(back.limit), full(l)) && same(full(back.forecast), full(f)) ? d : null;
}
const seenOf = d => [d, ...(d.more || [])].map(x => ({name: x.name, unit: x.unit, tag: x.tag}));
/* A role as a person reads it: "kitchen_lights" is "Kitchen lights". */
const roleSays = role => String(role || "").replace(/_/g, " ").replace(/^./, c => c.toUpperCase());
/* The thing, and which of its readings when its name doesn't say. */
function nameOf(d) {
  const words = s => String(s || "").toLowerCase().split(/[^a-z0-9]+/).filter(Boolean), has = words(d.name);
  return words(d.role).every(w => has.includes(w)) ? d.name : `${d.name} ${roleSays(d.role).toLowerCase()}`;
}
const autoSays = d => joined(d) ? saysWhen(alarmOf(d), "", seenOf(d)) : `${nameOf(d)}: ${saysWhen(alarmOf(d), d.unit, null, d.tag).replace(/^./, c => c.toLowerCase())}`;
/* The form's own text follows the limit, until a person words it. */
function reword(d) { if (d.name && (d.auto ? d.summary === d.auto : !d.summary)) d.summary = d.auto = saysWhen(alarmOf(d)) ? autoSays(d) : d.name; }
const quiet = d => !(d.response || "").trim() || !!d.quiet;  // with nothing to do about it, it can't be loud
const ruleOf = d => ({trigger: d.trigger, to: d.to, quiet: quiet(d)});
/* An id a person can read, from what the alarm says. */
function idOf(text, n = 1) {
  const s = text.toLowerCase().normalize("NFKD").replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").replace(/^(.{0,40})(-.*)?$/, "$1").slice(0, 40) || "alarm";
  return n > 1 ? `${s}-${n}` : s;
}
/* Several conditions in words. ``seen`` has the name and unit of each, in order. */
function saysJoined(c, seen) {
  let i = 0;
  const lower = s => s.replace(/^./, x => x.toLowerCase()), long = c => c.on_delay && c.on_delay !== "0min" ? `, for ${lasts(c.on_delay)}` : "";
  const say = (c, top) => {
    const kids = kidsOf(c);
    if (kids && !kids.length) return "(unfinished)";
    if (c.not) { const x = say(c.not); return `not (${x})${long(c)}`; }
    const nots = top && c.all ? kids.filter((k, n) => n && k && k.not && !k.on_delay && !kidsOf(k.not)) : [];
    if (nots.length && kids.slice(-nots.length).every(k => nots.includes(k)))  // "a and b, unless c or d"
      return `${say({...c, on_delay: null, all: kids.slice(0, -nots.length)}, true)}, unless ${nots.map(k => say(k.not)).join(" or ")}${long(c)}`;
    if (kids) { const x = kids.map(k => say(k)).join(c.all ? " and " : " or ") + long(c); return top || kids.length < 2 ? x : `(${x})`; }
    const s = (seen || [])[i++] || {};
    return `${bare(s.name || (/^lt-/.test(c.entity) && c.role) || c.entity || c.place || c.role || "something")} ${lower(saysWhen({limit: c}, s.unit, null, s.tag)) || "(no limit yet)"}`;
  };
  return say(c, true).replace(/^./, x => x.toUpperCase());
}
/* When it goes off, in words. */
function saysWhen(a, unit = "", seen = null, tag = null) {
  if (a.conditions) return saysJoined(a.conditions, seen);
  const u = unit ? " " + unit : "", l = a.limit, f = a.forecast;
  if (a.silent_after) return `No reading for ${lasts(a.silent_after)}`;
  if (f && f.low == null && f.high == null) return "";  // a draft that hasn't come to its limit
  if (f) return `On course to pass ${[f.low, f.high].filter(x => x != null).join(" or ")}${u} within ${lasts(f.horizon)}`;
  if (!l) return "";
  const long = l.on_delay && l.on_delay !== "0min" ? ` for ${lasts(l.on_delay)}` : "";
  if (l.holds && (l.high === 0.5 || l.low === 0.5)) return upperFirst(statesOf(a.role || l.role, tag)[l.high === 0.5 ? 0 : 1]) + long;
  return [l.low != null ? `below ${l.low}${u}` : "", l.high != null ? `above ${l.high}${u}` : ""].filter(Boolean).join(" or ").replace(/^./, c => c.toUpperCase()) + long;
}
function saysWho(rule) {
  return rule ? `${rule.rule.quiet ? "One quiet page to" : "Pages"} ${rule.rule.to}` : "Whoever the site's alarms go to";
}

/* One of its things is gone from Lattice, and Sigint judges it on the rest. */
const partly = g => g.status === "review" && (g.conditions || []).some(c => c.true != null);
/* Whether it is going off, by Sigint's open alerts (`now`). An alarm on its own has an asset for itself, and no monitor here. Of a
   site that is silent, nobody knows if it still is. */
function going(asset, monitor, now) {
  const mine = now.filter(x => asset && x.asset === asset && [null, x.monitor].includes(monitor));
  return !mine.length ? "" : mine.every(x => x.stale) ? "going off, no news" : "going off";
}
/* How far along it is, when it isn't simply on. */
function saysStage(g) {
  if (g.stage === "draft") return "draft";
  if (g.stage === "trial") return g.status !== "active" ? `trial ${g.status === "paused" ? "paused" : "not watching"}` : g.over ? "trial over" : "on trial";
  return g.status === "active" ? g.unsure ? "can't tell" : g.suppressed ? `held back (${text(g.suppressed.mode)})` : "" : g.status === "paused" ? "paused" : partly(g) ? "partly watching" : "not watching";
}
/* Sigint keeps a draft as it was sent, so a text may be anything. */
const text = x => typeof x === "string" ? x : "";
const titled = g => text(g.alarm.summary) || `Unfinished: ${bare(g.name || text(g.alarm.role) || g.id)}`;

const UNREAD = "Sigint has it, but this page can't read it";
function readable(f, otherwise) { try { return String(f()); } catch (e) { return otherwise; } }

/* What is going off now. Sigint can take seconds over it, so what it said in the past minute stands while it is asked again. */
let heard = {at: 0, now: null};
const lastGoing = () => Date.now() - heard.at < 60000 ? heard.now : null;
async function askGoing() {
  const got = await api("/api/going-off").catch(e => ({error: e.message}));
  heard = {at: Date.now(), now: got.error ? null : got.going_off};
  return got.error ? `What is going off now isn't known: ${got.error}` : "";
}
async function alarmList() {
  const again = !!document.getElementById("list"), v = await everything();
  const busy = again && document.getElementById("find");
  if (!v || busy && (busy.value || busy === document.activeElement)) return;  // they started to search while it was read
  const at = again ? scrollY : 0, opened = () => [...document.querySelectorAll("#list details[open] b")].map(b => b.textContent);
  const were = opened(), asks = v.site.length || v.alarms.length;
  main.innerHTML = `<h1>Alarms</h1><p class="meta">Everything that can page you or open a case. Tap one to change it.</p>
    <div class="actions"><button class="primary wide" id="new">New alarm</button></div>${errors(v.errors)}
    <input type="search" id="find" placeholder="Find an alarm" aria-label="Find an alarm" autocomplete="off"><p class="note" id="unknown">${asks && !lastGoing() ? "Asking what is going off now…" : ""}</p><div id="list"></div>`;
  document.getElementById("new").onclick = () => { draft = {kind: null, severity: "major", summary: "", consequence: "", response: "", within: "2h", quiet: false}; keep(); location.hash = "#/make/thing"; };
  let rows = [];
  const find = document.getElementById("find"), unknown = document.getElementById("unknown");
  find.oninput = () => { document.getElementById("list").innerHTML = cards(rows, find.value) || (Object.keys(v.errors).length ? "" : `<p class="note">${rows.length ? "None has these words." : "None yet."}</p>`); };
  const draw = open => {  // a person reading down it keeps their place
    rows = rowsOf({...v, now: lastGoing() || []});
    find.oninput();
    document.querySelectorAll("#list details").forEach(d => { d.open = open.includes(d.querySelector("b").textContent); });
  };
  draw(were);
  if (again) scrollTo(0, at);
  if (!asks) return;
  const why = await askGoing();
  if (!find.isConnected) return;
  unknown.className = why ? "err" : "note";
  unknown.textContent = why;
  draw(opened());
}
/* Says on an alarm's own page that it is going off, once Sigint has said so. */
async function sayGoing(asset, monitor) {
  const at = document.getElementById("going"), say = why => { at.innerHTML = why ? `<span class="err">${esc(why)}</span>` : chips(going(asset, monitor, lastGoing() || [])); };
  if (!at) return;
  say("");
  const why = await askGoing();
  if (at.isConnected) say(why);
}

/* Sigint doesn't look a draft's thing up until it is on, so ask what it is. */
async function nameDraft(g, errors) {
  const a = g.alarm;
  let read = null;
  if (a.entity) try { read = await readings(a.entity, a.namespace); } catch (e) { errors.sigint = e.message; }
  const one = read && read.readings.find(r => r.role === a.role) || {};
  if (read) Object.assign(g, {name: read.name, site: read.site, unit: one.unit, tag: one.tag});
  if (a.conditions && !g.conditions) g.conditions = await namesOf(a);
}

async function alarmView(id) {
  const mine = turn, v = await api("/api/alarms/" + encodeURIComponent(id)), g = v.alarm, a = g.alarm, trial = g.stage === "trial", unfinished = g.stage === "draft";
  if (unfinished) await nameDraft(g, v.errors);
  if (mine !== turn) return;  // the person has moved on
  let change = null;  // stays so without its site, when the wrong people could be offered
  if (!v.errors.sigint) try { change = draftOf(g, v.rule); } catch (e) {}  // a draft that makes no sense can still be removed
  const facts = [["Goes off when", readable(() => saysWhen(a, g.unit, g.conditions, g.tag), UNREAD)], ["Only in mode", modesOf(a).join(", ")], ["Watches", a.conditions ? "" : [bare(g.name) || text(a.entity) || text(a.place), text(a.role)].filter(Boolean).join(" · ")], ["Why it matters", a.consequence], ["What to do", a.response],
    ["Time to act", lasts(a.respond_within)], [trial ? "Would hear" : "Who hears", v.errors.dispatch || (unfinished && !v.rule) ? "" : saysWho(v.rule)]].filter(([, x]) => text(x));
  main.innerHTML = `<h1>${esc(titled(g))}</h1><p class="meta">${unfinished ? "" : priority(g)}<span id="going"></span><span>changed ${when(g.at)}${g.by ? " by " + esc(g.by) : ""}</span></p>
    ${unfinished ? `<div class="card"><p><b>A draft${/^agent:/.test(g.by || "") ? `, made by ${esc(g.by === "agent:seer" ? "Seer" : g.by.slice(6))}` : ""}.</b> It isn't watching anything.</p></div>` : trial ? trialCard(g) : ""}
    ${g.status === "active" && g.unsure ? `<div class="card"><p class="err">It can't tell whether to go off. ${saysSilent(g)}</p></div>` : ""}
    ${g.status === "active" && g.suppressed ? `<div class="card"><p><b>Held back.</b> ${esc(saysHeld(g))} since ${when(g.suppressed.since)}, so nothing new is told. What it finds is kept, and an alert somebody was told of still says when it ends.</p></div>` : ""}
    ${g.status === "active" && !g.unsure && !g.suppressed && modesOf(a).length && g.note ? `<div class="card"><p class="err">${esc(g.note)}</p></div>` : ""}
    ${g.status === "active" || unfinished ? "" : `<div class="card"><p class="err">${g.status === "paused" ? "Paused" : partly(g) ? "Only partly watching" : "Not watching"}${g.note ? ": " + esc(g.note) : ""}</p></div>`}
    <div class="card">${facts.map(([k, x]) => `<p class="said"><span class="label">${k}</span>${esc(x)}</p>`).join("")}</div>${unfinished ? "" : nowCard(g)}${errors(v.errors)}
    ${change || v.errors.sigint ? "" : `<p class="note">${unfinished ? "This form can't finish it" : "It says more than this form can show"}, so change it through Sigint's API.</p>`}
    ${v.errors.dispatch ? "" : `<div class="actions">${trial ? `<button class="primary wide" id="live">Turn it on</button><button class="wide" id="longer">Run the trial another week</button>` : ""}
      ${change ? `<button class="${trial ? "" : "primary "}wide" id="change">${unfinished ? "Finish it" : "Change it"}</button>` : ""}<button class="wide" id="remove">Remove it</button></div>`}<div id="shelf"></div>
    <p class="note"><a href="#/alarms">All alarms</a></p>`;
  if (g.stage !== "draft" && !trial && !v.errors.sigint) sayGoing(g.asset, null);
  const on = (sel, f) => { const b = document.getElementById(sel); if (b) b.onclick = f; };
  on("change", () => { draft = change; keep(); location.hash = "#/make/what"; });
  const decide = (alarm, said) => async e => {
    e.target.disabled = true;
    try {
      if (v.rule && !alarm.stage) await send("save_recipient", id, {rule: v.rule.rule, version: v.rule.version, dry_run: true});  // it still reaches someone
      const got = await send("save_alarm", id, {alarm, version: g.version});
      toast(got.status && got.status !== "active" ? "Saved, but it isn't watching yet" : said);
    } catch (err) { toast(err.message); }
    if (location.hash === "#/alarm/" + encodeURIComponent(id)) route();
  };
  if (!unfinished && !trial) drawShelf({alarm: id, title: titled(g), site: g.site, about: a.conditions ? null : a.entity});
  const {stage, trial_until, ...asOn} = a;
  on("live", decide(asOn, "It's on"));
  on("longer", decide({...a, trial_until: WEEK(trial_until)}, "The trial goes on"));
  let sure = false;
  on("remove", async e => {
    if (!sure) { sure = true; e.target.textContent = unfinished ? "Remove the draft" : trial ? "Remove it, and what it listed" : "Remove it: nobody is told any more"; return; }
    e.target.disabled = true;
    try { await takeAway(id, g, v.rule); toast("Removed"); location.hash = "#/alarms"; } catch (err) { toast(err.message); route(); }
  });
}

/* The names of the things a draft's conditions are about: Sigint looks them up only once it is on. */
async function namesOf(a) {
  const leaf = c => { const kids = kidsOf(c); return kids ? kids.flatMap(leaf) : c.not ? leaf(c.not) : [c]; };
  return Promise.all(leaf(a.conditions).map(async c => {
    if (!c.entity) return {name: c.place};
    try { const r = await readings(c.entity, a.namespace), {unit, tag} = r.readings.find(x => x.role === c.role) || {}; return {name: r.name, unit, tag}; } catch (e) { return {name: c.entity}; }
  }));
}
/* Each condition as Sigint last saw it. */
const saysValue = c => c.value == null ? "nothing read yet" : (c.holds && [c.low, c.high].includes(0.5) ? statesOf(c.role, c.tag)[c.value ? 0 : 1] : `${+c.value.toFixed(2)}${c.unit ? " " + c.unit : ""}`);
function nowCard(g) {
  if (!(g.conditions || []).some(c => "met" in c)) return "";
  return `<div class="card"><p><b>Its conditions now</b></p>${g.conditions.map(c => `<p class="said"><span class="label">${esc(bare(c.name || c.entity || c.place))} · ${esc(c.role)}</span>
    ${c.met == null ? "Silent" : c.not && g.alarm.conditions.all ? c.met ? "Doesn't stop it" : "Stops it" : c.met ? "Met" : "Not met"}: ${esc(saysValue(c))}${c.at ? `, read ${when(c.at)}` : ""}</p>`).join("")}</div>`;
}
const saysSilent = g => (g.conditions || []).filter(c => c.met == null).map(c => `${esc(bare(c.name || c.entity || c.place))} is silent${c.at ? ` since ${when(c.at)}` : ""}.`).join(" ");

/* A trial so far: when it would have gone off, while nobody was told. */
function trialCard(g) {
  const t = g.times || [], n = t.length;
  return `<div class="card"><p><b>${g.over ? "The trial is over." : `On trial until ${when(g.alarm.trial_until)}.`}</b> Nobody is told${g.over ? ", and it stays quiet until you decide" : ""}.</p>
    <p>${n ? `It would have gone off ${["", "once", "twice"][n] || n + " times"} so far.` : g.status === "active" ? "It wouldn't have gone off so far." : "It isn't watching, so it finds nothing."}</p></div>${timesCard(t)}`;
}
/* The latest times it went off or would have, newest first. */
function timesCard(times) {
  const n = times.length, last = [...times].sort((a, b) => new Date(b.start) - new Date(a.start)).slice(0, 10);
  return n ? `<div class="card alerts">${last.map(t => `<div><span>${when(t.start)}</span><span class="label">${t.end ? "until " + when(t.end) : "still going on"}</span></div>`).join("")}${n > 10 ? `<div><span class="label">and ${n - 10} before that</span></div>` : ""}</div>` : "";
}

/* Dispatch is asked whether this person may, while nothing has changed. Then the alarm goes before who hears about it, so it is
   never on without them. */
async function takeAway(id, alarm, rule, call = send) {
  if (rule) try { await call("save_recipient", id, {rule: rule.rule, version: rule.version, dry_run: true}); }
    catch (e) { if (e.status !== 422) throw e; }  // a rule that reaches nobody any more can still go
  await call("remove_alarm", id, {version: alarm.version});
  if (rule) await call("remove_recipient", id, {version: rule.version});
}

const readings = (entity, space) => api(`/api/readings?entity=${encodeURIComponent(entity)}` + (space ? `&namespace=${encodeURIComponent(space)}` : ""));
const send = (action, target, fields) => api("/api/act", {method: "POST", body: JSON.stringify({action, target, fields})});
const options = (map, now, first) => (first ? `<option value="">${first}</option>` : "") + [...new Set([...Object.keys(map), ...(now ? [now] : [])])]
  .map(k => `<option value="${esc(k)}" ${k === now ? "selected" : ""}>${esc(map[k] || lasts(k))}</option>`).join("");
const only = (...keys) => Object.fromEntries(keys.map(k => [k, TIMES[k]]));
/* Sigint looks every so often, so a page can come that much after the time a person sets. */
async function showPace(newest) {
  let every = null;
  try { every = (await api("/api/pace")).every; } catch (e) {}  // the alarm can be made without
  const box = document.getElementById("pace");
  if (every && box && newest()) { box.textContent = saysPace(every); box.hidden = false; }
}
const saysPace = every => { const t = lasts(every); return `The page can come up to ${t} later than this, because readings are checked every ${t}.`; };
/* Which modes an alarm applies in, of those its thing or its site has: none pressed is all of them. Sigint goes by the mode of one
   of the two, the one that has all the names, so names of both at once would hold nothing back. A sensor without a mode goes by the
   nearest thing it is part of that has one, such as its well, and whose says its name. */
async function ownModes(d, ask) {
  const of = (joined(d) ? [d.was, d.watch, d.thing] : [d.watch, d.thing, d.was]).filter(x => x && (x.entity || x.place));
  const ids = [...new Set(of.map(x => x.entity || x.place))], space = of.map(x => x.namespace).find(Boolean);
  for (const id of ids) {
    const near = (await ask(id, space).catch(() => [])).find(m => (m.modes || []).length);
    if (near) return {...near, whose: ids.includes(near.entity) ? null : near.name};
  }
  return null;
}
function pressed(on, m, lists) {
  if (on.includes(m)) return on.filter(x => x !== m);
  const same = lists.filter(l => l.includes(m));
  return [...on.filter(x => same.some(l => l.includes(x))), m];
}
async function showModes(d, newest) {
  const [site, own] = await Promise.all([  // the alarm can be made without
    api("/api/modes").then(v => v.find(m => m.site === d.site) || null).catch(() => null),
    ownModes(d, (id, space) => api(`/api/modes/things?entity=${encodeURIComponent(id)}` + (space ? `&namespace=${encodeURIComponent(space)}` : "")))]);
  const box = document.getElementById("modes");
  const show = () => {
    box.innerHTML = modeField(d, site, own);
    box.querySelectorAll("[data-mode]").forEach(b => b.onclick = () => {
      settled(d, "modes"); d.modes = pressed(d.modes || [], b.dataset.mode, [own, site].filter(Boolean).map(x => x.modes)); keep(); show();
    });
  };
  if (box && newest()) show();
}
function modeField(d, site, own) {
  const whose = own && own.whose ? bare(own.whose) : "", on = d.modes || [], mine = own ? own.modes : [], rest = [...new Set([...(site ? site.modes : []), ...on.filter(m => !mine.includes(m))])];
  const group = names => `<div class="picks" role="group">${names.map(m => `<button type="button" data-mode="${esc(m)}" aria-pressed="${on.includes(m)}">${esc(m)}</button>`).join("")}</div>`;
  const now = (whose, x) => x && x.mode ? ` ${esc(whose)} is in mode ${esc(x.mode)} now.` : "";
  if (!mine.length && !rest.length) return "";
  return field("Only in these modes" + mark(d, "modes"), `${mine.length ? `<p class="label">${whose ? `Of ${esc(whose)}` : "Its own"}</p>${group(mine)}` : ""}${mine.length && rest.length ? `<p class="label">Of the whole site</p>` : ""}${rest.length ? group(rest) : ""}
    <p class="note">${on.length ? "In any other mode what it finds is kept, and nobody is told." : "None picked, so it always counts."}${mine.length && rest.length ? ` Pick ${whose ? `${esc(whose)}'s` : "its own"} or the site's, not both.` : ""}${now(whose || "It", own)}${site ? now(site.site, site) : ""}</p>`);
}
const picks = (name, map, now, more = "") => `<div class="picks ${more}" role="group">` + Object.entries(map).map(([k, x]) =>
  `<button type="button" data-set="${name}" data-to="${esc(k)}" aria-pressed="${k === String(now)}">${x}</button>`).join("") + `</div>`;
/* What Seer made of a sentence (areed145/relay#226): the fields it didn't say anything about, and those Seer chose or worded.
   A mark goes once a person has set the field. The names on the left are the form's, on the right Seer's. */
const SEERS = {kind: "kind", limit: "limit", lasting: "minutes", modes: "modes", consequence: "consequence", response: "response", severity: "severity", within: "respond_minutes"};
const mark = (d, k) => !d.seer ? "" : d.seer.missing.includes(SEERS[k]) ? ` <span class="chip normal" data-mark="${k}">not said</span>` : d.seer.guessed.includes(SEERS[k]) ? ` <span class="chip" data-mark="${k}">Seer's guess</span>` : "";
function settled(d, k) {
  if (!d.seer || !SEERS[k]) return;
  for (const l of ["missing", "guessed"]) d.seer[l] = d.seer[l].filter(x => x !== SEERS[k]);
  document.querySelectorAll(`[data-mark="${k}"]`).forEach(x => x.remove());
}
const leftOut = d => d.seer && d.seer.left_out ? `<p class="err">Not in the alarm: ${esc(d.seer.left_out)}</p>` : "";
const seerCard = d => !d.seer ? "" : `<div class="card"><p><b>Seer filled this in.</b> Check each field before you turn it on.</p><p class="meta">“${esc(d.seer.text)}”</p>${leftOut(d)}</div>`;
/* Seer's draft as the form has it. The conditions are Seer's own rows: an alarm in Sigint can't say "above" before it has a limit.
   One without a reading isn't kept anywhere yet, and starts at the first step. */
async function fromSeer(v) {
  const a = v.alarm, rows = v.conditions || [], [c = {}, ...more] = rows, r = c.reading;
  const own = x => ({missing: x.missing || [], guessed: x.guessed || []}), all = ["reading", "kind", "limit", "minutes"];
  const rest = l => (l || []).filter(x => !all.includes(x)).map(x => x === "consequence_level" ? "severity" : x);  // those of the conditions are with each
  const d = {summary: a.summary || "", consequence: a.consequence || "", response: a.response || "", severity: levelOf(a) || null, within: a.respond_within || "",
    modes: modesOf(a), quiet: false, to: null, trigger: null, ...rowOf(c), join: a.conditions && a.conditions.any ? "any" : "all", more: more.map(x => ({...rowOf(x), not: !!x.not, seer: own(x)})),
    seer: {text: v.text, left_out: v.left_out || "", missing: [...own(c).missing, ...rest(v.missing)], guessed: [...own(c).guessed, ...rest(v.guessed)]}};
  d.first = {kind: d.kind, lasting: d.lasting};
  if (!v.id) return d;
  const got = (await api("/api/alarms/" + encodeURIComponent(v.id))).alarm;
  let read = {};
  try { read = await readings(r.entity, r.namespace); } catch (e) {}  // only its site, for the modes and who can hear
  return Object.assign(d, {id: v.id, version: got.version, stage: "draft", site: read.site, thing: {entity: r.entity, namespace: r.namespace, tag_scheme: r.tag_scheme, role_attribute: r.role_attribute}});
}
function rowOf(c) {
  const r = c.reading, needs = ["silent", "falling", "rising"].includes(c.kind);  // these can't be at once
  return {kind: c.kind || null, limit: c.limit ?? "", lasting: c.lasting || (needs ? "6h" : "0min"), ...(r ? {watch: {entity: r.entity}, role: r.role, name: bare(r.name), tag: r.tag, unit: r.unit || "", steps: isSwitch(r)} : {})};
}
const field = (label, html) => `<div class="field"><span class="label">${label}</span>${html}</div>`;

async function makeAlarm(step) {
  const d = load(), mine = ++turn, newest = () => mine === turn;
  if (saving) { main.innerHTML = `<p class="note">Saving the alarm…</p>`; return; }
  if (!d || !STEPS.includes(step)) { location.hash = "#/alarms"; return; }
  if (step !== "thing" && !d.was && !d.role) { location.hash = "#/make/thing"; return; }
  if (step === "thing" && d.was && d.stage !== "draft") { location.hash = "#/make/what"; return; }  // what it watches is what makes it this alarm
  if (step === "cond" && !condOf(d)) { location.hash = "#/make/what"; return; }
  if (step === "cond") { sayCond(d); return; }
  try { await {thing: pickThing, also: pickThing, what: sayWhat, means: sayMeans, who: sayWho, try: tryIt}[step](d, newest); } catch (e) { if (newest()) throw e; }
  if (!newest()) return;
  main.querySelectorAll("[data-set]").forEach(b => b.onclick = () => {
    const v = b.dataset.to; settled(d, b.dataset.set); d[b.dataset.set] = b.dataset.set === "quiet" ? v === "true" : v; keep(); makeAlarm(step); });
  const later = document.getElementById("later");
  if (later) later.onclick = () => save(d, "draft", newest);
  main.querySelectorAll("[data-keep]").forEach(x => x.oninput = () => { d[x.dataset.keep] = x.value; settled(d, x.dataset.keep); keep(); });
}
/* One that is on can't go back to a draft: it would fall silent, and nobody would see why. */
const canWait = d => !d.was || d.stage === "draft";
const later = d => canWait(d) ? `<button class="wide" id="later">Save as a draft</button>` : "";
const head = (d, n, name) => `<div class="top"><h1>${d.was ? d.stage === "draft" ? "Finish alarm" : "Change alarm" : "New alarm"}</h1><span class="meta">${n} of 3 · ${name}</span></div>`;
function next(to, missing) {
  document.getElementById("next").onclick = () => { const m = missing && missing(); if (m) return toast(m); location.hash = "#/make/" + to; };
}

/* 1. The thing, from Lattice, then which of its readings, from Sigint. */
async function pickThing(d, newest) {
  const at = location.hash, also = at === "#/make/also";
  const seer = !also && !d.was && !d.seer && await hasSeer();
  if (!newest()) return;
  main.innerHTML = `${head(d, 1, "What")}${d.seer && !also && !d.was && !d.id ? `<div class="card"><p><b>Seer didn't find what to watch.</b> Pick it here. What else you said is filled in.</p><p class="meta">“${esc(d.seer.text)}”</p></div>` : ""}
    ${seer ? field("Describe it", `<textarea data-keep="said" id="said" rows="3" maxlength="2000" placeholder="Tell me if the front door is open for ten minutes while we're away">${esc(d.said || "")}</textarea>
      <div class="actions"><button class="wide" id="describe">Draft it with Seer</button></div><p class="err" id="away" hidden></p>`) + `<p class="note">Or fill it in yourself:</p>` : ""}
    ${field(also ? "What else has to be so" : "What to watch", `<input id="q" type="search" autocomplete="off" placeholder="Front door, freezer, utility room" value="${esc(d.q || "")}">`)}<div id="found"></div>`;
  const q = document.getElementById("q"), found = document.getElementById("found");
  let search = 0, wait;
  const show = async () => {
    const mine = ++search, text = q.value.trim();
    d.q = text; keep();
    if (text.length < 2) { found.innerHTML = ""; return; }
    let rows;
    try { rows = await api("/api/things?q=" + encodeURIComponent(text)); } catch (e) { if (mine === search) found.innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
    if (mine !== search) return;  // an older search that came back late
    found.innerHTML = rows.length ? rows.map((r, i) => `<button class="pick" data-i="${i}">${esc(bare(r.name))}<span class="label">${esc(aboutOf(r))}</span></button>`).join("") : `<p class="note">Nothing in Lattice is called that.</p>`;
    found.querySelectorAll("[data-i]").forEach(b => b.onclick = () => readingsOf(d, rows[+b.dataset.i], found, () => mine === search && newest() && location.hash === at));  // not once the person has gone on, or gone and come back
  };
  q.oninput = () => { clearTimeout(wait); wait = setTimeout(show, 250); };
  if (seer) document.getElementById("describe").onclick = () => describe(d, newest);
  if (q.value) await show(); else if (!seer) q.focus();
}
/* A search's row under its name: the house or area its name begins with, then what it has. Without that, its kind. */
const aboutOf = r => [r.name.includes("/") ? r.name.split("/").slice(0, -1).join("/") : "", r.has ? r.has.slice(0, 3).join(", ") + (r.has.length > 3 ? ` and ${r.has.length - 3} more` : "") : r.kind].filter(Boolean).join(" · ");
const hasSeer = async () => { try { return (await api("/api/info")).neighbors.includes("seer"); } catch (e) { return false; } };
/* A sentence to Seer, and what it made of it into the form. The form works the same without it. */
async function describe(d, newest) {
  const by = id => document.getElementById(id), button = by("describe"), text = (d.said || "").trim();
  if (!text) return toast("Say what the alarm is for");
  button.disabled = true; button.textContent = "Seer is drafting it. This can take a minute"; by("away").hidden = true;
  let made = null, why = "", id = null;
  try { const v = await send("draft_alarm", null, {text}); id = v.id; made = await fromSeer(v); } catch (e) { why = e.message; }
  if (!newest()) { if (id) toast("Seer's draft is in the list of alarms"); return; }  // the person went on without it
  if (made) { draft = made; keep(); if (id) location.hash = "#/make/what"; else makeAlarm("thing"); return; }
  if (id) { draft = null; sessionStorage.removeItem("alarm-draft"); location.hash = "#/alarm/" + encodeURIComponent(id); return; }
  button.disabled = false; button.textContent = "Draft it with Seer";
  by("away").textContent = `Seer couldn't draft it: ${why}. You can fill it in yourself.`; by("away").hidden = false;
}
async function readingsOf(d, thing, found, current) {
  found.innerHTML = `<p class="note">Reading ${esc(bare(thing.name))}…</p>`;
  let whole;
  try { whole = await readings(thing.id, thing.namespace); }
  catch (e) { if (current()) found.innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
  if (!current()) return;
  const now = r => r.now == null ? "nothing read lately" : `${r.steps ? statesOf(r.role, r.tag)[r.now ? 0 : 1] : (+r.now.toFixed(2)) + (r.unit ? " " + r.unit : "")} now`;
  const v = whole;
  v.readings.sort((a, b) => (a.now == null) - (b.now == null));  // what has said something first
  const heard = v.readings.filter(r => r.now != null).length;
  found.innerHTML = `<h2>${esc(bare(v.name))}</h2>` + (v.note ? `<p class="err">${esc(v.note)}</p>` : "") + (v.readings.length ? v.readings.map((r, i) => (i && i === heard ? `<details><summary>${v.readings.length - heard} more that said nothing yet</summary>` : "") +
    `<button class="pick" data-i="${i}">${esc(roleSays(r.role))}<span class="label">${esc(now(r))} · ${esc(r.tag)}</span></button>`).join("") + (heard && heard < v.readings.length ? "</details>" : "")
    : `<p class="note">It has no readings of its own. Pick a sensor or device instead.</p>`);
  let taps = 0;
  const pick = async one => {
    const mine = ++taps, still = () => mine === taps && current();
    let v, r;  // from here on the picked reading as a thing of its own: a role of the whole can go to another sensor when one is added or gone
    try { v = await readings(`${whole.tag_scheme}=${one.tag}`, whole.namespace); r = v.readings.find(x => x.tag === one.tag); } catch (e) { if (still()) toast(e.message); return; }
    if (!still()) return;
    if (!r) return toast("Sigint can't watch that one by itself");
    const watch = {entity: v.entity}, flips = isSwitch(r, v.note);
    if (location.hash === "#/make/also") {
      const space = d.was ? d.was.namespace : d.thing.namespace;
      if (space && v.namespace !== space) return toast(`${bare(v.name)} is in another namespace, and one alarm can only watch things in one`);
      d.adding = {watch, name: bare(v.name), role: r.role, tag: r.tag, unit: r.unit || "", now: now(r), kind: flips ? "on" : "below", limit: "", lasting: "0min", not: false};
      d.on = -1; keep(); location.hash = "#/make/cond"; return;
    }
    const more = d.more || [], old = d.was || d.thing || {};  // the others stay when a draft is to watch something else
    if (more.length && old.namespace && v.namespace !== old.namespace) return toast(`${bare(v.name)} is in another namespace, and one alarm can only watch things in one`);
    const goesOn = (d.id || d.seer) && d.kind && (d.kind === "silent" || ["on", "off"].includes(d.kind) === flips && !(flips && LOCKS.includes(statesOf(r.role, r.tag)[0])));  // which way round a lock reads differs
    const sort = goesOn ? d.kind : null;  // what doesn't fit this reading is for the person to say again
    const lasting = goesOn || !["silent", "falling", "rising"].includes(d.kind) ? d.lasting : "0min";  // how far ahead isn't how long
    if (d.seer && lasting !== d.lasting) d.seer.missing.push("minutes");
    const said = d.id || d.seer ? {kind: sort, limit: goesOn ? d.limit : "", lasting, first: {kind: sort, lasting}} : {first: null};
    if (d.seer && !d.id && String(d.limit ?? "") !== "") d.seer.guessed.push("limit");  // Seer didn't know the unit
    Object.assign(d, {was: null, sort: null, times: null, flip: false, other: null, unheld: false, holds: false, watch, more, thing: {entity: v.entity, namespace: v.namespace, tag_scheme: v.tag_scheme, role_attribute: v.role_attribute}, name: bare(v.name), site: v.site,
      role: r.role, tag: r.tag, unit: r.unit || "", steps: flips, now: now(r), kind: flips ? "on" : "below", lasting: "10min", limit: "", to: null, trigger: null}, said);
    keep(); location.hash = "#/make/what";
  };
  found.querySelectorAll("[data-i]").forEach(b => b.onclick = () => pick(v.readings[+b.dataset.i]));
  if (v.readings.length === 1 && !v.note) pick(v.readings[0]);  // nothing to choose
}

/* Whether a reading is on or off. Before the first one came nobody knows, and then one without a unit most likely is.
   With a ``note`` the historian couldn't be read, which says nothing about the reading. */
const isSwitch = (r, note) => r.steps ?? (!r.unit && !note);
/* The condition being worded: one of the alarm's, or a new one, which isn't in the alarm until a person is done with it. */
const condOf = d => d.on < 0 ? d.adding : (d.more || [])[d.on];
/* One more condition: what it is, and how long it has to have been so. */
function sayCond(d) {
  const m = condOf(d), flips = m.kind === "on" || m.kind === "off", how = only("0min", "5min", "10min", "15min", "30min", "1h", "2h", "6h", "12h", "1D");
  main.innerHTML = `${head(d, 1, "What")}
    ${field("What else has to be so", `<div class="card"><p><b>${esc(m.name)}</b>${nameOf(m) === m.name ? "" : ` · ${esc(roleSays(m.role))}`}</p>${m.now ? `<p class="meta">${esc(m.now)}</p>` : ""}</div>`)}
    ${field("How it counts", picks("not", {false: "When it is", true: d.join === "any" ? "When it isn't" : "Unless it is"}, !!m.not))}
    ${field(mark(m, "kind"), picks("kind", Object.fromEntries((flips ? ["on", "off"] : ["below", "above"]).map(k => [k, kindSays(m, k, "")])), m.kind))}
    <div class="two">${flips ? "" : field(`Limit${m.unit ? ` (${esc(m.unit)})` : ""}${mark(m, "limit")}`, `<input id="limit" type="number" step="any" inputmode="decimal" value="${esc(m.limit ?? "")}">`)}
    ${field("For at least" + mark(m, "lasting"), `<select id="lasting">${options(how, m.lasting)}</select>`)}</div>
    <p class="note"><a href="#" id="flip">${flips ? "It's a number, not on or off" : "It's on or off, not a number"}</a></p>
    <div class="actions"><button class="primary wide" id="next">Done</button><button class="wide" id="drop">Leave it out</button></div>`;
  const by = id => document.getElementById(id);
  main.querySelectorAll("[data-set]").forEach(b => b.onclick = () => { settled(m, b.dataset.set); m[b.dataset.set] = b.dataset.set === "not" ? b.dataset.to === "true" : b.dataset.to; keep(); sayCond(d); });
  if (by("limit")) by("limit").oninput = e => { m.limit = e.target.value; settled(m, "limit"); keep(); };
  by("lasting").onchange = e => { m.lasting = e.target.value; settled(m, "lasting"); keep(); };
  by("flip").onclick = e => { e.preventDefault(); flipped(m, flips ? null : "on"); keep(); sayCond(d); };
  by("drop").onclick = () => { if (d.on < 0) d.adding = null; else d.more.splice(d.on, 1); keep(); location.hash = "#/make/what"; };
  by("next").onclick = () => { if (!m.kind) return toast("When does it count?"); if (lacksLimit(m)) return toast("What is the limit?"); if (d.on < 0) { d.more = [...(d.more || []), m]; d.on = d.more.length - 1; d.adding = null; keep(); } location.hash = "#/make/what"; };
}

/* The rest of 1: when it's wrong. */
async function sayWhat(d, newest) {
  const flips = (d.was || (d.seer && d.first && d.first.kind && d.first.kind !== "silent") ? ["on", "off"].includes(d.first.kind) : !!d.steps) !== !!d.flip;
  const more = d.more || [], all = flips ? ["on", "off", "silent"] : ["below", "above", "falling", "rising", "silent"];
  const kinds = more.length ? all.filter(k => LIMITS.includes(k)) : all;  // a trend or a silence is an alarm of its own
  if (!kinds.includes(d.kind)) d.kind = d.id || d.seer ? null : kinds[0];  // of an alarm that is there, a person says which
  const trend = d.kind === "falling" || d.kind === "rising", number = trend || d.kind === "below" || d.kind === "above";
  const how = d.kind === "silent" ? only("30min", "1h", "2h", "6h", "12h", "1D", "2D") : trend ? only("1h", "2h", "4h", "6h", "12h", "1D", "2D", "3D")
    : only("0min", "5min", "10min", "15min", "30min", "1h", "2h", "6h", "12h", "1D");
  const sort = k => k === "silent" ? k : ["falling", "rising"].includes(k) ? "trend" : "limit";
  if (d.sort && d.sort !== sort(d.kind)) {  // each has its own time, there again when a person comes back to it
    d.times = {...d.times, [d.sort]: d.lasting};
    d.lasting = d.times[sort(d.kind)] || d.lasting;
  }
  d.sort = sort(d.kind);
  const asItWas = d.first && d.first.lasting && sort(d.kind) === sort(d.first.kind) && d.lasting === d.first.lasting;  // a time of its own, made elsewhere
  if (!how[d.lasting] && !asItWas) d.lasting = d.kind === "silent" || trend ? "6h" : "10min";
  keep();
  main.innerHTML = `${head(d, 1, "What")}${seerCard(d)}
    ${field("What to watch", `<div class="card"><p><b>${esc(d.name || d.was.entity || d.was.place)}</b>${nameOf(d) === d.name ? "" : ` · ${esc(roleSays(d.role))}`}</p>${d.now ? `<p class="meta">${esc(d.now)}</p>` : ""}</div>${canWait(d) ? `<p class="note"><a href="#/make/thing">Watch something else</a></p>` : ""}`)}
    ${field("It's wrong when it is" + mark(d, "kind"), picks("kind", Object.fromEntries(kinds.map(k => [k, kindSays(d, k)])), d.kind))}
    <div class="two">${number ? field(`Limit${d.unit ? ` (${esc(d.unit)})` : ""}${mark(d, "limit")}`, `<input data-keep="limit" id="limit" type="number" step="any" inputmode="decimal" value="${esc(d.limit ?? "")}">`) : ""}
    ${field((trend ? "Within" : "For at least") + mark(d, "lasting"), `<select data-keep="lasting">${options(how, d.lasting)}</select>`)}</div>
    <p class="note" id="pace" hidden></p>
    <p class="note"><a href="#" id="flip">${flips ? "It's a number, not on or off" : "It's on or off, not a number"}</a></p>
    ${more.map((m, i) => `<button class="pick" data-more="${i}">${d.join === "any" ? m.not ? "Or not" : "Or" : m.not ? "Unless" : "And"} ${esc(saysJoined({all: [joinedOf({...d, more: [{...m, not: false}]})[d.join || "all"][1]]}, [m]))}<span class="label">${esc(m.role)} · tap to change</span>${m.seer && [...m.seer.missing, ...m.seer.guessed].length ? `<span class="chip normal">check it</span>` : ""}</button>`).join("")}
    ${more.length ? field("It goes off when", picks("join", {all: "All of these are so", any: "Any of these is so"}, d.join || "all")) : ""}
    ${more.length && [d, ...more].some(x => x.kind === "below" || x.kind === "above") ? `<p class="note">A number counts for ${[d, ...more].some(x => x.stale) ? "a while" : lasts("2h")} after it was read. A sensor that has been silent for longer neither sets the alarm off nor clears it.</p>` : ""}
    ${LIMITS.includes(d.kind) && d.watch && more.length < 11 ? `<div class="actions"><button class="wide" id="also">Add a condition<span class="label">such as only when it's freezing outside</span></button></div>` : ""}
    <div id="modes"></div>
    <div class="actions"><button class="primary wide" id="next">Next</button>${later(d)}</div>`;
  if (!trend) showPace(newest);  // how far ahead to look isn't how long to wait
  showModes(d, newest);  // the rest of the form doesn't wait for them
  main.querySelectorAll("[data-more]").forEach(b => b.onclick = () => { d.on = +b.dataset.more; keep(); location.hash = "#/make/cond"; });
  const also = document.getElementById("also");
  if (also) also.onclick = () => { d.q = ""; keep(); location.hash = "#/make/also"; };
  document.getElementById("flip").onclick = e => { e.preventDefault(); d.flip = !d.flip; flipped(d, null); keep(); makeAlarm("what"); };
  next("means", () => !d.kind || more.some(m => !m.kind) ? "When is it wrong?" : number && lacksLimit(d) ? "What is the limit?" : more.some(lacksLimit) ? "One of the conditions has no limit yet" : "");
}

/* 2. What it means: with nothing to do about it, it can only be a quiet page. */
async function sayMeans(d) {
  reword(d); keep();
  const area = (k, hint) => `<textarea data-keep="${k}" rows="2" placeholder="${hint}">${esc(d[k])}</textarea>`;
  main.innerHTML = `${head(d, 2, "What it means")}${seerCard(d)}
    ${field("What the page says", `<input data-keep="summary" value="${esc(d.summary)}">`)}
    ${field("Why it matters" + mark(d, "consequence"), area("consequence", "The food spoils"))}
    ${field("What to do" + mark(d, "response"), area("response", "Check the door is shut and it has power"))}
    ${field("How bad if nobody acts" + mark(d, "severity"), picks("severity", {minor: "Minor", major: "Major", severe: "Severe"}, d.severity, "three"))}
    ${field("Time to act" + mark(d, "within"), `<select data-keep="within">${options(only("15min", "30min", "1h", "2h", "4h", "8h", "1D", "2D"), d.within, "No hurry")}</select>`)}
    <p class="note">How urgent it is comes from how bad it is and how long there is. With nothing to do, it can only be a quiet page.</p>
    <div class="actions"><button class="primary wide" id="next">Next</button>${later(d)}</div>`;
  next("who", () => !d.summary.trim() ? "What should the page say?" : d.severity ? "" : "How bad is it if nobody acts?");
}

/* 3. Who hears, from the roles in Dispatch. What an alarm already says stays unless a person picks something else. */
async function sayWho(d, newest) {
  const act = !!d.response.trim(), v = await api("/api/hears" + (d.site ? "?site=" + encodeURIComponent(d.site) : ""));
  if (!newest()) return;
  const triggers = d.trigger && !v.triggers.some(t => t.name === d.trigger) ? [...v.triggers, {name: d.trigger, process: "As it is now", when: {}}] : v.triggers;
  const t = triggers.find(x => x.name === d.trigger) || triggers.find(x => JSON.stringify(x.when).includes('"alarm"')) || triggers[0];
  if (!t) { main.innerHTML = `${head(d, 3, "Who hears")}<p class="err">Nothing in Dispatch listens to alarms at ${esc(v.site)}, so nobody would hear. Set the site up first.</p>`; return; }
  d.trigger = t.name;
  const held = v.roles.filter(r => r.people.length || r.role === d.to || r.role === t.to);
  if (!d.to && held.some(r => r.role === t.to)) d.to = t.to;
  if (d.to && !held.some(r => r.role === d.to)) held.push({role: d.to, people: []});
  keep();
  main.innerHTML = `${head(d, 3, "Who hears")}
    ${field("How", act ? picks("quiet", {false: `Loud page<span class="label">opens a case</span>`, true: `Quiet page<span class="label">no sound, no case</span>`}, quiet(d))
      : `<div class="card"><p>One quiet page, without a sound or a case.</p><p class="label">To page out loud, <a href="#/make/means">say what to do about it</a>.</p></div>`)}
    ${triggers.length > 1 && (!quiet(d) || triggers !== v.triggers) ? field("Workflow", picks("trigger", Object.fromEntries(triggers.map(x => [x.name, esc(x.process) + `<span class="label">${esc(x.name)}</span>`])), d.trigger)) : ""}
    ${field("Who", held.length ? held.map(r => `<button class="pick" data-set="to" data-to="${esc(r.role)}" aria-pressed="${r.role === d.to}">${esc(r.role)}<span class="label">${r.people.length ? "now " + esc(r.people.join(", ")) : "nobody at this hour"}</span></button>`).join("")
      : `<p class="err">Nobody holds a role in Dispatch now.</p>`)}
    <div class="actions"><button class="primary wide" id="next">Try it on the past week</button>${later(d)}</div>`;
  next("try", () => d.to ? "" : "Who should hear?");
}

/* Then what it would have done. Nothing is saved until it is turned on. */
async function tryIt(d, newest) {
  if (!d.to || !d.trigger) { location.hash = "#/make/who"; return; }
  const a = alarmOf(d), rule = ruleOf(d);
  main.innerHTML = `<h1>${esc(a.summary)}</h1><p class="note">Trying it on the past week…</p>`;
  let v = null, why = "";
  try { v = await api("/api/alarms/try", {method: "POST", again: true, body: JSON.stringify({alarm: a, since: "7D"})}); } catch (e) { why = e.message; }
  if (!newest()) return;
  let mind = [];  // what Dispatch would say about who hears, while it can still be changed
  try { mind = (await send("save_recipient", d.id || idOf(a.summary), {rule, version: d.ruleVersion, dry_run: true})).warnings || []; }
  catch (e) { if (e.status !== 409) mind = [e.message]; }
  if (!newest()) return;
  const n = v ? v.times.length : 0, all = v ? v.conditions ? v.conditions.map(c => c.readings) : [v.readings] : [];
  const r = v && {...v.readings, count: all.reduce((k, x) => k + x.count, 0), first: all.map(x => x.first).filter(Boolean).sort()[0]};
  const days = r && r.first ? Math.min(7, Math.ceil((new Date(v.until) - new Date(r.first)) / 864e5)) : 0;
  main.innerHTML = `<h1>${esc(a.summary)}</h1><p class="meta">${v ? priority(v) : ""}<span>${esc(saysWhen(a, d.unit || (r && r.unit) || "", seenOf(d), d.tag))}</span><span>${esc(saysWho({rule}))}</span></p>
    ${v ? `<h1>${!r.count && !n ? "There is nothing to try it on" : n ? `It would have gone off ${["", "once", "twice"][n] || n + " times"} this week` : "It wouldn't have gone off this week"}</h1>
      ${n > 7 ? `<p class="err">That is more than once a day. People stop looking at an alarm like that.</p>` : ""}${v.conditions ? v.conditions.map((c, i) => `<p class="label">${esc(bare(c.name || c.entity))} · ${esc(c.role)}</p>${plot({...v, readings: c.readings}, {limit: c}, i)}`).join("") : plot(v, a)}
      ${timesCard(v.times)}
      <p class="note">Nothing was sent. ${r.count ? days < 7 ? `There were readings for only the last ${days === 1 ? "day" : days + " days"}.` : "" : "No reading came in the past week."}${(d.modes || []).length ? ` This counts every mode; it will only go off in ${esc(d.modes.join(" or "))}.` : ""}</p>`
      : `<p class="err">It couldn't be tried: ${esc(why)}</p>`}
    ${leftOut(d)}<p class="err" id="unsure" hidden></p>${mind.map(x => `<p class="err">${esc(x)}</p>`).join("")}
    <div class="actions"><button class="primary wide" id="on">${d.was && d.stage === "on" ? "Save the change" : "Turn it on"}</button>
      ${d.was && d.stage === "on" ? "" : `<button class="wide" id="trial">Run a quiet trial for a week<span class="label">it runs for real, and nobody is told</span></button>`}${later(d)}<button class="wide" id="back">Change it</button></div>`;
  if (v && v.conditions) v.conditions.forEach((c, i) => hover({...v, readings: c.readings}, c.readings, i)); else hover(v, r);
  document.getElementById("back").onclick = () => { location.hash = "#/make/what"; };
  document.getElementById("on").onclick = () => save(d, "on", newest);
  const trial = document.getElementById("trial");
  if (trial) trial.onclick = () => save(d, "trial", newest);
}
/* Save the alarm as a draft, on trial or on, then show it. */
async function save(d, stage, newest) {
  if (saving) return;
  saving = true;
  main.querySelectorAll(".actions button").forEach(b => b.disabled = true);
  let to = null;
  const other = () => draft && draft !== d;  // one that was started meanwhile
  try {
    const {id, saved, lost} = await turnOn(d, send, stage);
    toast(stage === "draft" ? lost ? `Draft saved, but not who hears: ${lost}` : "Draft saved" : saved.status && saved.status !== "active" ? "Saved, but it isn't watching yet"
      : stage === "trial" ? "On trial: nobody is told" : d.was && d.stage === "on" ? "Saved" : "It's on");
    to = "#/alarm/" + encodeURIComponent(id);
  } catch (e) {
    keep();
    const said = document.getElementById("unsure");
    if (other()) toast(`${(d.summary || d.name || "").trim()}: ${e.message}`);
    else if (e.unknown && said) { said.textContent = e.message; said.hidden = false; } else toast(e.message);
  }
  saving = false;
  if (to && !other()) { draft = null; sessionStorage.removeItem("alarm-draft"); }
  if (location.hash.startsWith("#/alarm")) return route();  // it may show the alarm as it was, or the list without it
  if (!location.hash.startsWith("#/make")) return;  // the person has moved on, and may be writing there
  if (other()) return route();
  if (to && location.hash !== to) location.hash = to; else if (to || !newest()) route();
  else main.querySelectorAll(".actions button").forEach(b => b.disabled = false);
}
/* Both owners check it first, then Dispatch is told who hears, then Sigint starts watching: it is never on with the wrong people
   told. A refusal puts who hears back, also what an earlier try changed. No answer isn't a refusal: the alarm may be on, so who
   hears stays as it should be then, and the next save first finds out what came of it. A draft and a trial keep who would hear
   too: nothing is sent for either, so the rule waits until the alarm is on. */
async function turnOn(d, call = send, stage = "on", look = (...x) => api(...x)) {
  if (d.tries) await settle(d, call, look);
  reword(d);
  const alarm = alarmOf(d), v = d.version ?? null, w = d.ruleVersion ?? null, half = stage === "draft";
  let rule = half && !(d.to && d.trigger) ? null : ruleOf(d);
  if (stage !== "on") alarm.stage = stage;
  if (half && !alarm.summary) alarm.summary = d.name || "";  // its text was cleared: a list still has to call it something
  if (half && rule) rule.quiet = !!d.quiet;  // it has nothing to do yet, which doesn't mean it is to be quiet
  let lost = "";
  if (stage === "trial") alarm.trial_until = d.until = new Date(d.until || 0) > Date.now() + (TRIAL - 1) * 864e5 ? d.until : WEEK();  // the same for a retry
  const no = async e => {
    await putBack(d, e, call, look);
    if (e.status === 409 && (d.version ?? null) !== v) return turnOn(d, call, stage, look);  // an earlier try arrived after all
    throw e;
  };
  let id = d.id;
  for (let n = 1; ; n++) {
    if (!d.id) id = idOf(alarm.summary || d.name || "", n);
    try {
      if (rule) try { await call("save_recipient", id, {rule, version: w, dry_run: true}); } catch (e) { if (half && [403, 422].includes(e.status)) { rule = null; lost = e.message; } else throw e; }
      await call("save_alarm", id, {alarm, version: v, dry_run: true});
      if (d.id || rule || n >= 20 || !await leftRule(id, look)) break;  // it would be told to whoever an alarm that is gone was told to
    } catch (e) {
      if (!d.id && e.status === 409 && n < 20) continue;  // another alarm has that id
      if (d.tries && refused(e)) return no(e);
      throw e;
    }
  }
  const one = {alarm, rule, open: false}, note = () => { if (draft === d) keep(); };
  Object.assign(d, {id, tries: [...(d.tries || []), one]}); note();  // before anything is sent, so a reload knows of it too
  if (rule) try { d.ruleVersion = (await call("save_recipient", id, {rule, version: w})).version ?? w; } catch (e) { if (refused(e)) return no(e); throw noAnswer("Dispatch"); }
  one.open = true; note();
  try {
    const saved = await call("save_alarm", id, {alarm, version: v}) || {};
    d.tries = null;
    return {id, lost, saved};
  } catch (e) {
    if (!refused(e)) throw noAnswer("Sigint");
    one.open = false;
    return no(e);
  }
}
const refused = e => e.status >= 400 && e.status < 500;
const noAnswer = who => Object.assign(new Error(`${who} didn't answer, so this may be saved only in part. Save it again: that does no harm if it was.`), {unknown: true});
const alarmAt = id => "/api/alarms/" + encodeURIComponent(id);
/* Whether Dispatch still says who hears about an alarm of that name. Not known, when it can't be asked: a draft is kept anyway. */
const leftRule = async (id, look) => { try { return !!(await look(alarmAt(id) + "/rule", {stay: true})).rule; } catch (e) { return false; } };
const sameRule = (a, b) => a && b ? ["trigger", "to", "quiet"].every(k => a[k] === b[k]) : !a === !b;

/* What came of the tries so far: the versions that are there now, and as ``wasRule`` who hears about the alarm that is there.
   ``open`` is a try that Sigint didn't answer, which can still arrive. Checking it again waits for one that Sigint is at, and
   changes nothing if that one is there. A version that moved is this form's only if it holds what the form sent. Returns the
   rule that is there. */
async function settle(d, call, look) {
  const ask = (path, who) => look(path, {stay: true}).catch(e => { throw refused(e) ? e : noAnswer(who); });
  let landed = null;
  const moved = () => {
    if (d.version == null && !landed) Object.assign(d, {id: null, tries: null, ruleVersion: null});  // theirs has that name: this one gets another
    return Object.assign(new Error("Someone else changed this alarm since. Look at it under Alarms, also at who hears, before you save it again"), {unknown: true, moved: true});
  };
  const open = d.tries.filter(t => t.open).reverse();
  const there = () => ask(alarmAt(d.id), "Sigint").then(v => v.alarm.version, e => { if (e.status === 404) return null; throw e; });
  const check = async t => {
    try { return await call("save_alarm", d.id, {alarm: t.alarm, version: d.version ?? null, dry_run: true}); }
    catch (e) { if (refused(e)) return null; throw noAnswer("Sigint"); }
  };
  for (const t of open) {
    const same = await check(t);
    if (same && !same.changed) landed = t;
    if (same) break;
  }
  const version = landed && await there();
  if (landed) { const same = await check(landed); if (!same || same.changed) throw moved(); }  // changed before its version was read
  if (!landed && await there() !== (d.version ?? null)) throw moved();
  const now = (await ask(alarmAt(d.id) + "/rule", "Dispatch")).rule, rules = d.tries.map(t => t.rule).filter(Boolean);
  if ((now ? now.version : null) !== (d.ruleVersion ?? null)) {
    const ours = now ? [d.back && d.wasRule, ...rules].some(r => r && sameRule(r, now.rule)) || !d.wasRule && !rules.length : !d.wasRule;
    if (!ours) throw moved();
  }
  if (landed) {
    d.version = version; d.wasRule = landed.rule || (now ? now.rule : null);
    d.tries.forEach(t => { t.open = false; });  // no other one can arrive: each was for the version before
  }
  if ((now ? now.version : null) !== (d.ruleVersion ?? null)) d.back = false;  // it came, or can't any more
  d.ruleVersion = now ? now.version : null;
  return now;
}
/* After a refusal: who hears is again who heard about the alarm that is there. When that can't be known, it is left alone. */
async function putBack(d, e, call, look) {
  if (!d.tries) return;
  try {
    const now = await settle(d, call, look), was = d.wasRule;
    if (!sameRule(now && now.rule, was)) {
      d.back = true;  // until its answer comes, what was there before can be this form's doing
      if (draft === d) keep();
      if (was) d.ruleVersion = (await call("save_recipient", d.id, {rule: was, version: d.ruleVersion})).version;
      else { await call("remove_recipient", d.id, {version: d.ruleVersion}); d.ruleVersion = null; }
      d.back = false;
    }
    if (!d.tries.some(t => t.open)) { d.tries = null; if (d.version == null) d.id = null; }  // nothing is left of them
  } catch (x) { e.message += x.moved ? `. ${x.message}` : ". Who hears about it couldn't be put back: check it before you leave"; }
}

/* The week's readings as one line, with the stretches it would have been going off behind it. */
const W = 360, H = 180, FOOT = 22;
function scale(v, limits) {
  const pts = v.readings.drawn, t0 = +new Date(v.since), t1 = +new Date(v.until), ys = [...pts.flatMap(p => [p[1], p[2]]), ...limits];
  let lo = Math.min(...ys), hi = Math.max(...ys); const pad = (hi - lo) * 0.1 || 1; lo -= pad; hi += pad;
  return {x: t => Math.max(0, Math.min(W, (+new Date(t) - t0) / (t1 - t0) * W)), y: n => (hi - n) / (hi - lo) * (H - FOOT), t0, t1};
}
function plot(v, a, i = 0) {
  const pts = v.readings.drawn; if (!pts.length) return "";
  const l = a.limit || a.forecast || {}, limits = [l.low, l.high].filter(x => x != null && !(l.holds && x === 0.5)), s = scale(v, limits), f = n => n.toFixed(1);
  const line = pts.map((p, i) => `${i ? "L" : "M"}${f(s.x(p[0]))},${f(s.y(p[1]))}${p[2] !== p[1] ? `L${f(s.x(p[0]))},${f(s.y(p[2]))}` : ""}`).join("");
  const bands = v.times.map(t => { const x = s.x(t.start), w = Math.max(3, s.x(t.end || v.until) - x); return `<rect x="${f(Math.min(x, W - w))}" width="${f(w)}" y="0" height="${H - FOOT}" fill="var(--no)" opacity=".28"/>`; }).join("");
  const days = []; for (const d = new Date(s.t0); +d < s.t1; d.setDate(d.getDate() + 1)) { d.setHours(12, 0, 0, 0); if (s.x(d) > 14 && s.x(d) < W - 14) days.push(`<text x="${f(s.x(d))}" y="${H - 6}" text-anchor="middle">${d.toLocaleDateString([], {weekday: "short"})}</text>`); }
  return `<div class="plot" id="plot${i}"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="The past week's readings, and when it would have gone off">${bands}
    <path d="${line}" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linejoin="round"/>
    ${limits.map(n => `<line x1="0" x2="${W}" y1="${f(s.y(n))}" y2="${f(s.y(n))}" stroke="var(--warn)" stroke-dasharray="6 5"/><text x="4" y="${f(s.y(n) > 24 ? s.y(n) - 6 : s.y(n) + 16)}">${esc(n)}${v.readings.unit ? " " + esc(v.readings.unit) : ""}</text>`).join("")}
    ${days.join("")}<line class="cross" y1="0" y2="${H - FOOT}" stroke="var(--muted)" visibility="hidden"/></svg><span class="tip" hidden></span></div>`;
}
function hover(v, r, i = 0) {
  const box = document.getElementById("plot" + i); if (!box) return;
  const tip = box.querySelector(".tip"), cross = box.querySelector(".cross"), s = scale(v, []), pts = r.drawn;
  const at = e => {
    const b = box.getBoundingClientRect(), x = (e.clientX - b.left) / b.width * W, p = pts.reduce((m, q) => Math.abs(s.x(q[0]) - x) < Math.abs(s.x(m[0]) - x) ? q : m);
    const n = k => +k.toFixed(2), px = s.x(p[0]);
    cross.setAttribute("x1", px); cross.setAttribute("x2", px); cross.setAttribute("visibility", "visible"); tip.hidden = false;
    tip.textContent = `${when(p[0])} · ${p[1] === p[2] ? n(p[1]) : `${n(p[1])} to ${n(p[2])}`}${r.unit ? " " + r.unit : ""}`;
    tip.style.left = Math.max(0, Math.min(b.width - tip.offsetWidth, px / W * b.width - tip.offsetWidth / 2)) + "px";
  };
  box.onpointermove = at; box.onpointerdown = at;
  box.onpointerleave = () => { tip.hidden = true; cross.setAttribute("visibility", "hidden"); };
}
