/* Commands on the phone: what waits, what people have paused and what ran (#/commands), one command with whether it worked
   (#/command/<id>), and one thing with what can be asked of it (#/thing/<id>). Helm decides about all of it, and its refusals are
   shown as they are. */
const STATES = {pending: "waiting for approval", blocked: "blocked", rejected: "rejected", cancelled: "withdrawn", expired: "expired",
  running: "running", succeeded: "ran", failed: "failed"};
const PROOF = {waiting: "Checking that it worked", confirmed: "It worked", unconfirmed: "Not seen to work"};
const called = c => c.name || c.target;
const holdWords = h => `on hold by ${esc(h.by)}${h.for_work ? ", who is working on it" : ""}${h.reason ? `: ${esc(h.reason)}` : ""}`;
/* A command can wait for a hold on something else: what its thing is part of, or anything at all when Helm can't tell. So a hold
   for work always says what it is on. ``on`` is what the page is about. */
const heldName = h => h.name || h.target;
const holdScope = (h, on) => h.for_work ? `${h.target === on ? "This thing" : esc(heldName(h))} and its parts are ` : h.site ? `Everything at ${esc(h.site)} is ` : h.target ? "Everything to this thing is " : "This command is ";

/* What a hold for work on a thing stops: everything in it too, which for a site is a lot. ``n`` is how many that are, null when
   Lattice can't say. */
const andInside = n => n === 0 ? "" : n === 1 ? " or the 1 thing in it" : n ? ` or any of the ${n} things in it` : " or anything in it";
const workStops = (what, n) => `Nothing in Ops OS switches ${esc(what)}${andInside(n)} until`;
function untilDone(holds, viewer) {  // after everybody who works on it is done
  const who = [...new Set(holds.filter(h => h.for_work).map(h => h.by))], others = who.filter(w => w !== viewer);
  return others.length ? [...(who.includes(viewer) ? ["you"] : []), ...others].map(esc).join(" and ") + (who.length > 1 ? " are done" : " is done") : "you say you're done";
}
const GOES_ON = "Alarms and pages go on as before.";

const elsewhere = (h, on) => h.for_work && h.target !== on ? `<p class="note">This command's thing is part of it, or Helm can't tell whether it is. Lifting the hold frees all of ${esc(heldName(h))}.</p>` : "";

function askWhy(key, words, needed, send) {  // a button that opens a box for why, and sends it at the second tap
  const box = document.getElementById("why-" + key), text = box.querySelector("textarea");
  document.getElementById(key).onclick = () => { box.hidden = false; text.focus(); };
  box.querySelector("button").onclick = () => {
    const why = text.value.trim();
    if (needed && !why) return toast(words);
    send(why);
  };
}
const whyBox = (key, hint, button, about = key, first = "") => `<div id="why-${key}" hidden>${first}<textarea rows="2" data-typed="${esc(about)}" aria-label="${esc(hint)}" placeholder="${esc(hint)}"></textarea>
  <div class="actions"><button class="primary wide">${esc(button)}</button></div></div>`;

/* Lifting a hold. One for work is its person's to lift, once they are clear. Anyone else is asked how they know that nobody is
   at the equipment, and Helm tells whose hold it was. */
function lifts(h, viewer) {
  if (!h.for_work) return ["Lift", "Why is it safe to go on?", "Lift the hold", "Say why it is safe to go on"];
  const what = heldName(h);
  if (h.by === viewer) return [`I'm done: lift the hold on ${what}`, "Anything to add? You can leave this empty", `I'm clear of ${what} and its parts: lift the hold`, ""];
  return [`Lift the hold on ${what} for ${h.by}`, `Ask ${h.by} first. How do you know that nobody is at ${what} or its parts?`,
    `Nobody is at ${what} or its parts: lift the hold`, `Say how you know that nobody is at ${what}`];
}
/* Where a site asks two people before somebody else's hold for work comes off: who was first, and what is still needed. */
function needsTwo(h, viewer) {
  const first = h.override_asked;
  if (!h.two_to_override || h.by === viewer && !first) return "";
  if (!first) return `<p class="note">It takes two people to lift this for ${esc(h.by)}.</p>`;
  const says = `${first.by === viewer ? "You say" : esc(first.by) + " says"} nobody is there: ${esc(first.reason)}.`;
  return `<p class="err">${says} ${h.by === viewer ? "Tell them if you are." : first.by === viewer ? "It stays on until somebody else who may says so too." : "If you say so too, it comes off."}</p>`;
}
function liftBox(h, i, viewer) {
  const [button, hint, sure] = lifts(h, viewer);
  return `${needsTwo(h, viewer)}<div class="actions"><button id="lift-${i}">${esc(button)}</button></div>${whyBox("lift-" + i, hint, sure, "lift " + h.id)}`;
}
const askLift = (holds, viewer) => holds.forEach((h, i) => {
  const words = lifts(h, viewer)[3], other = h.for_work && h.by !== viewer;
  askWhy("lift-" + i, words, !!words, reason => act("lift_hold", h.id, {reason: reason || "I'm clear of it", ...(other ? {override: true} : {})}));
});

// The values an action needs, and those a command was given: whoever approves it reads them first.
const PARAMS = {temperature: "Temperature", target_temp_low: "Heat to", target_temp_high: "Cool to"};
const paramName = name => PARAMS[name] || name.replaceAll("_", " ");
const plain = x => x !== null && typeof x === "object" ? JSON.stringify(x) : String(x);
const order = name => (Object.keys(PARAMS).indexOf(name) + 1) || 99;
const given = params => Object.entries(params || {}).sort((a, b) => order(a[0]) - order(b[0])).map(([k, x]) => `${esc(paramName(k))} <b>${esc(plain(x))}</b>`).join(", ");
const wants = e => e.attributes ? given(e.attributes) : `${e.component ? esc(e.component) + " " : ""}<b>${esc(e.value)}</b>`;  // what shows that it worked
function proof(c) {
  const p = c.confirmation;
  if (!p) return c.state === "succeeded" ? `<div class="card"><p>It was sent. Helm can't see whether it worked.</p></div>` : "";
  const e = p.expected || {}, want = wants(e);
  return `<div class="card" id="proof"><p${p.state === "unconfirmed" ? ` class="err"` : ""}><b>${PROOF[p.state] || esc(p.state)}</b></p>
    <p class="note">${p.state === "waiting" ? `Looking for ${want} until ${when(p.until)}.` : p.state === "confirmed" ? `${want}, seen ${when(p.at)}.`
      : `${esc(p.why || "Nothing showed it in time.")}`}</p></div>`;
}

/* The command that a case's step asked for by itself, on the case: what it would do, and the way to say yes or no to it. */
const ON_ITS_WAY = {new: "Dispatch hasn't heard back from Helm about it yet.", pending: "It waits for a yes.", running: "It is running.", confirming: "It was sent. Checking that it worked."};
function askedFor(a) {
  if (!a) return "";
  const go = `<div class="actions"><button class="${a.state === "pending" ? "primary " : ""}wide" id="to-command">${a.state === "pending" ? "Say yes or no" : "See the command"}</button></div>`;
  return `<div class="card" id="asked"><p><span class="label">${a.state === "triage" ? "Accepting it asks for" : "This step asks for"}</span><b>${esc(a.name || a.target)}</b></p>
    <p>${esc(a.action)}${given(a.params) ? ": " + given(a.params) : ""}</p><p class="meta">${ON_ITS_WAY[a.state] || ""}</p></div>${a.id ? go : ""}`;
}

/* What whoever says yes to a waiting command goes by: how long there is, whose yes it takes, and what Helm checked. */
function deciding(c) {
  const by = (c.approvals || []).map(a => esc(a.by)), need = c.approvals_needed || 0, from = (c.approvers || []).map(esc).join(" or ");
  const k = c.checks, stops = k ? k.stops || [] : [];
  const rows = [
    c.expires ? `<p><span class="label">Runs out</span>${when(c.expires)}</p>` : "",
    need ? `<p><span class="label">Needs</span>${need} approval${need > 1 ? "s" : ""}${from ? ` from ${from}` : ""}${by.length ? `, has ${by.join(" and ")}'s` : ""}</p>` : "",
    k && ((k.looks_at || []).length || !stops.length) ? `<p><span class="label">Helm checked</span>${(k.looks_at || []).map(esc).join("; ") || "that a policy allows it"}</p>` : "",
    stops.map(s => `<p class="err">${esc(s)}</p>`).join(""),
    k && !stops.length && !(c.holds || []).length ? `<p class="note">Nothing stops it now. Helm checks again before it runs.</p>` : ""].join("");
  return rows && `<div class="card">${rows}</div>`;
}

/* Bringing equipment back after a trip, a shutdown or work on it (Helm's `restart`): who asks says why it stopped, and everybody
   who wants it says for themselves that what Helm can't see is so. Helm looks at the holds itself. */
const tickBoxes = (r, key) => `<div class="ticks" id="ticks-${key}">${r.checks.map((k, i) => `<label class="tick"><input type="checkbox" data-check="${esc(k.id)}" id="tick-${key}-${i}"><span>${esc(k.says)}</span></label>`).join("")}</div>`;
function ticked(r, key) {  // those that were, or null and what is still to be said
  const on = [...document.querySelectorAll(`#ticks-${key} input`)].filter(b => b.checked).map(b => b.dataset.check);
  const left = r.checks.filter(k => !on.includes(k.id));
  if (left.length) toast(`First be sure: ${left[0].says}`);
  return left.length ? null : on;
}
const PEOPLE = ["", "somebody else who may", "two people who may"];
const restartWords = r => `<p><b>This starts it again</b></p><p class="note">${esc(upperFirst(r.because))}. So it takes a yes from ${PEOPLE[r.people] || `${r.people} people who may`}, and nobody may be working on it.</p>`;

async function commandView(id) {
  const here = turn, v = await api("/api/command/" + encodeURIComponent(id));
  if (here !== turn) return;
  const c = v.command, holds = c.holds || [], waits = c.state === "pending", mine = waits && c.owner === v.viewer;
  const no = c.refuses || {}, may = !holds.length && !no.approve, reject = !mine && !no.reject;  // in Helm's words, from one that says so
  main.innerHTML = `<h1><a href="#/thing/${encodeURIComponent(c.target)}">${esc(v.name || c.target)}</a></h1>
    <p class="meta"><span class="chip">${esc(STATES[c.state] || c.state)}</span><span>${esc(c.action)}</span>${c.acts_on ? `<span>acts on ${esc(c.acts_on)}</span>` : ""}<span>asked by ${esc(c.requested_by)}${c.owner && c.owner !== c.requested_by ? `, now ${esc(c.owner)}'s` : ""}</span></p>
    ${given(c.params) ? `<div class="card"><p id="given">${given(c.params)}</p></div>` : ""}
    ${proof(c)}
    ${(c.reasons || []).length && !waits ? `<div class="card">${c.reasons.map(r => `<p class="err">${esc(r)}</p>`).join("")}</div>` : ""}
    ${c.error ? `<p class="err">${esc(c.error)}</p>` : ""}
    ${holds.map((h, i) => `<div class="card"><p class="err">${holdScope(h, c.target)}${holdWords(h)}</p>${elsewhere(h, c.target)}
      ${liftBox(h, i, v.viewer)}</div>`).join("")}
    ${c.reason ? `<div class="card"><p><span class="label">Why</span>${esc(c.reason)}</p></div>` : ""}
    ${c.case_id ? `<p class="note">Asked for ${caseLink(c.case_id, esc((v.case || {}).title || "a case"))}.</p>` : ""}
    ${waits ? deciding(c) : ""}
    ${waits && c.restart ? `<div class="card" id="restart">${restartWords(c.restart)}${may ? `<p class="label">Before you say yes</p>${tickBoxes(c.restart, "yes")}` : ""}</div>` : ""}
    ${waits && no.approve ? `<p class="note" id="refused">You can't approve this: ${esc(no.approve)}.</p>` : ""}
    ${waits ? `<div class="actions">${may ? `<button class="primary" id="approve">Approve</button>` : ""}${mine ? `<button id="withdraw">Withdraw</button>` : reject ? `<button id="reject">Reject</button>` : ""}
      ${c.holds ? `<button id="pause">Pause</button>` : ""}</div>
      ${!reject ? "" : whyBox("reject", "Why shouldn't it run?", "Reject it")}${whyBox("pause", "Why? You can leave this empty", "Pause this command")}` : ""}
    ${values(v.state)}${timeline(v.timeline)}${errors(v.errors)}
    <p class="note">${esc(c.target)}</p>`;
  askLift(holds, v.viewer);
  if (waits) {
    const yes = document.getElementById("approve");
    if (yes) yes.onclick = () => {
      const checked = c.restart ? ticked(c.restart, "yes") : [];
      if (checked) act("approve_command", c.id, c.restart ? {checked} : undefined);
    };
    if (mine) document.getElementById("withdraw").onclick = () => act("cancel_command", c.id);
    if (reject) askWhy("reject", "Say why it shouldn't run", true, note => act("reject_command", c.id, {note}));
    if (document.getElementById("pause")) askWhy("pause", "", false, reason => act("hold", c.id, {on: "command", reason}));
  }
  putTyped();
  if (c.state === "running" || (c.confirmation || {}).state === "waiting")
    setTimeout(() => { if (here === turn && !document.hidden && !typing()) route(); }, 2000);
}

const commandRow = (c, title) => `<a class="case card" href="#/command/${encodeURIComponent(c.id)}"><p><b>${esc(title)}</b></p>
  <p class="meta"><span class="chip">${esc((c.confirmation || {}).state === "unconfirmed" ? "not seen to work" : STATES[c.state] || c.state)}</span><span>${esc(c.action)}</span>${given(c.params) ? `<span>${given(c.params)}</span>` : ""}<span>${esc(c.requested_by)}</span><span>${when(c.created)}</span></p>
  ${(c.holds || []).map(h => `<p class="err">${holdScope(h, c.target)}${holdWords(h)}</p>`).join("")}</a>`;

async function commandsView() {
  const here = turn, v = await api("/api/commands");
  if (here !== turn) return;
  const free = v.sites;  // also one on hold: each person's hold is their own
  main.innerHTML = `<h1>Commands</h1>
    ${v.holds.length ? `<h2>On hold</h2>` + v.holds.map((h, i) => `<div class="card"><p><b>${esc(h.what)}</b></p>
      <p class="meta"><span>${holdWords(h)}</span><span>${when(h.at)}</span></p>
      ${liftBox(h, i, v.viewer)}</div>`).join("") : ""}
    <h2>Waiting for approval</h2>${v.waiting.map(c => commandRow(c, called(c))).join("") || `<p class="note">Nothing is waiting.</p>`}<div id="second"></div>
    ${free.length ? `<h2>Stop everything</h2>${free.map((s, i) => `<div class="actions"><button class="wide" id="site-${i}">Pause everything at ${esc(s)}</button></div>
      ${whyBox("site-" + i, "Why? You can leave this empty", "Pause it", "pause " + s)}`).join("")}<p class="note">No command to anything there runs until an approver lifts it.</p>` : ""}
    ${v.recent.length ? `<h2>Before</h2>${v.recent.map(c => commandRow(c, called(c))).join("")}` : ""}
    ${errors(v.errors)}`;
  askLift(v.holds, v.viewer);
  drawSecond();
  free.forEach((s, i) => askWhy("site-" + i, "", false, reason => act("hold", s, {on: "site", reason})));
  putTyped();
}

const SAYS = {set_temperature: "Set the temperature", turn_on: "Turn on", turn_off: "Turn off", lock: "Lock", unlock: "Unlock", open_cover: "Open", close_cover: "Close", open_valve: "Open", close_valve: "Close"};
const verbOf = action => { const x = String(action).split(".").pop(); return SAYS[x] || x.replaceAll("_", " ").replace(/^./, c => c.toUpperCase()); };
// Your own yes is enough when Helm says so for you and this thing. Helm checks it again when you give it.
const alone = a => a.own_approval && a.approvals_needed === 1 && !a.restart;
const takes = a => alone(a) ? "It runs when you tap, as asked for and approved by you." : !a.approvals_needed ? "It runs at once."
  : `It waits for ${a.approvals_needed === 1 ? "someone else's approval" : `${a.approvals_needed} approvals`}.`;

const withUnit = (x, p) => `${plain(x)}${p.unit ? ` ${p.unit}` : ""}`;
function paramHint(p) {  // what it is now, and what it may be
  const from = p.min ?? null, to = p.max ?? null;
  return [p.now ?? null, from, to].every(x => x === null) ? "" : [p.now != null ? `now ${withUnit(p.now, p)}` : "",
    from !== null && to !== null ? `from ${plain(from)} to ${withUnit(to, p)}` : from !== null ? `at least ${withUnit(from, p)}`
      : to !== null ? `at most ${withUnit(to, p)}` : ""].filter(Boolean).join(", ");
}
const paramField = (p, i) => `<label class="param" for="param-${i}">${esc(paramName(p.name))}<span class="label">${esc(paramHint(p))}</span></label>` + (p.allowed
  ? `<select id="param-${i}">${p.allowed.map((x, k) => `<option value="${k}"${x === p.now ? " selected" : ""}>${esc(plain(x))}</option>`).join("")}</select>`
  : `<input id="param-${i}" type="number" inputmode="decimal" step="any" value="${esc(p.now ?? "")}">`);
/* What was put in, as Helm takes it, or why it can't be sent. Helm checks it again. */
function paramValue(p, said) {
  if (p.allowed) return p.allowed[+said];
  const x = String(said).trim() === "" ? NaN : Number(said);
  if (!Number.isFinite(x)) throw new Error(`${paramName(p.name)}: put in a number`);
  if (p.min != null && x < p.min || p.max != null && x > p.max) throw new Error(`${paramName(p.name)}: ${paramHint({...p, now: null})}`);
  return x;
}

function refusals(actions) {  // why some can't be asked for now, each reason once
  const why = new Map();
  for (const a of actions) if (!a.allowed) for (const r of a.reasons) why.set(r, [...new Set([...(why.get(r) || []), verbOf(a.action)])]);
  return [...why].map(([r, verbs]) => `${verbs.join(", ")}: ${r}`);
}

/* From a case to what can be asked of the things it is about. What is asked for there says which case it is for. */
const caseLink = (id, words) => `<a href="#/case/${encodeURIComponent(id)}">${words}</a>`;
const askAt = (id, caseId, action = "") => "#/thing/" + [id, caseId, action].filter(Boolean).map(encodeURIComponent).join("/");
function toAsk(things, caseId, asked) {  // `asked` is the command its step asks for, which has a button of its own
  if (!(things || []).length) return "";
  const name = t => bare(t.name || t.id), here = t => (t.actions || []).filter(a => !(asked && asked.target === t.id && asked.action === a.action));
  const commands = things.flatMap(t => here(t).map(a => `<button class="wide" data-ask="${esc(askAt(t.id, caseId, a.action))}"${a.allowed ? "" : " disabled"}>${esc(verbOf(a.action))}: ${esc(name(t))}</button>`));
  const no = things.flatMap(t => refusals(here(t)).map(r => `<p class="err">${things.length > 1 ? `${esc(name(t))}: ` : ""}${esc(r)}</p>`));
  return `<h2>${commands.length ? "What can be done from here" : "What it is about"}</h2>${commands.length ? `<div class="actions" id="commands">${commands.join("")}</div>` : ""}${no.join("")}
    <div class="card">${things.map(t => `<p><a href="${esc(askAt(t.id, caseId))}">Everything about ${esc(name(t))}</a></p>`).join("")}</div>`;
}

async function thingView(id, forCase = "", noting = false, asking = "") {  // one thing: its last value, what can be asked of it, and what was
  const here = turn, v = await api("/api/thing/" + encodeURIComponent(id) + (forCase ? "?case=" + encodeURIComponent(forCase) : ""));
  const works = await helmHere() && !v.errors.helm && !v.holds.some(h => h.for_work && h.by === v.viewer);
  if (here !== turn) return;
  main.innerHTML = `<h1>${esc(v.name || v.id)}</h1>${forCase ? `<p class="note">What you ask for here is for the case. ${caseLink(forCase, "Back to it")}</p>` : ""}${cardsPlace("act")}<div data-until="sigint:readings">${values(v.state)}</div>${cardsPlace("list")}<div id="cameras"></div>
    ${v.holds.map((h, i) => `<div class="card" data-own="helm:holds"><p class="err">${holdScope(h, v.id)}${holdWords(h)}</p>
      ${h.for_work ? `<p class="note">${workStops(v.name || v.id, v.inside)} ${untilDone(v.holds, v.viewer)}. ${GOES_ON}</p>` : ""}
      ${liftBox(h, i, v.viewer)}</div>`).join("")}
    ${v.actions.length || works ? ownedCard("Ask for", "helm", `${v.actions.length ? `<div class="actions">${v.actions.map((a, i) => `<button id="do-${i}"${a.allowed ? "" : " disabled"}>${esc(verbOf(a.action))}</button>`).join("")}</div>
      ${refusals(v.actions).map(r => `<p class="err">${esc(r)}</p>`).join("")}
      <div id="sure" hidden class="card"></div>` : `<p class="note">There is nothing to ask of it here.</p>`}
    ${v.holds.length || !v.actions.length ? "" : `<div class="actions"><button id="pause">Pause it</button></div>${whyBox("pause", "Why? You can leave this empty", "Let nothing switch it")}`}
    ${works ? `<div class="actions"><button id="work">I'm working on it</button></div>${whyBox("work", "What are you doing? You can leave this empty", v.inside ? `Hold it and the ${v.inside === 1 ? "1 thing" : `${v.inside} things`} in it` : v.inside === 0 ? "Hold it" : "Hold it and its parts",
      "work", `<p class="note">This is for when your hands are on it. ${workStops(v.name || v.id, v.inside)} you say you're done, or someone lifts it for you. ${GOES_ON}
      It is not for remembering something, such as a part to order. For that, <a href="#/thing/${encodeURIComponent(v.id)}/note">write a note instead</a>.</p><p class="note">It is not a lock: a switch on the wall still works, so isolate it first.</p>`)}` : ""}`) : ""}
    <div id="second"></div>${chartsPlace(v.id)}<div id="notes-of"></div>${knownHere(v.known, v.knowledge_draft)}${cardsPlace("know")}${spotPlace(v.id)}
    <div data-until="helm:past helm:waiting helm:running">${v.commands.length ? `<h2>Before</h2>${v.commands.map(c => commandRow(c, verbOf(c.action))).join("")}` : ""}</div>
    <div id="papers-of" data-until="dossier:documents dossier:*"></div>${cardsPlace("reference")}${errors(v.errors)}<p class="note">${esc(v.id)}</p>`;
  v.actions.forEach((a, i) => document.getElementById("do-" + i).onclick = () => {
    const box = document.getElementById("sure");
    const r = a.restart, hint = r ? "Why did it stop, and what was done about it?" : "Why? You can leave this empty";
    box.innerHTML = `<p><b>${esc(verbOf(a.action))}: ${esc(v.name || v.id)}</b></p>${r ? restartWords(r) + tickBoxes(r, "ask") : ""}${r && !a.expected ? "" : `<p class="note">${r ? "" : takes(a)}${a.expected ? ` Helm then looks for ${wants(a.expected)}.` : ""}</p>`}
      ${(a.params || []).map(paramField).join("")}
      ${r ? `<textarea id="for" rows="3" aria-label="${hint}" placeholder="${hint}"></textarea>` : `<input id="for" aria-label="Why" placeholder="${hint}">`}
      <div class="actions"><button class="primary" id="yes">${esc(alone(a) || !a.approvals_needed ? verbOf(a.action) : "Ask for it")}</button><button id="no">Don't</button></div>`;
    box.hidden = false;
    box.scrollIntoView({block: "nearest"});
    document.getElementById("no").onclick = () => {
      box.hidden = true; box.innerHTML = "";
      if (asking) history.replaceState(null, "", askAt(v.id, forCase));  // a redraw doesn't open it again
    };
    document.getElementById("yes").onclick = () => {
      const params = {};
      try { (a.params || []).forEach((p, i) => params[p.name] = paramValue(p, document.getElementById("param-" + i).value)); }
      catch (e) { return toast(e.message); }
      const why = document.getElementById("for").value.trim(), checked = r ? ticked(r, "ask") : [];
      if (!checked) return;
      if (r && !why) return toast("Say why it stopped and what was done: whoever agrees has to know");
      ask(v.id, a, why, params, forCase, checked);
    };
  });
  const picked = v.actions.findIndex(a => a.action === asking && a.allowed);  // on the case's page: read it here, and then ask
  if (picked >= 0) document.getElementById("do-" + picked).click();
  askLift(v.holds, v.viewer); wireKnown(v.known, v.knowledge_draft);
  if (document.getElementById("pause")) askWhy("pause", "", false, reason => act("hold", v.id, {on: "thing", reason}));
  if (works) askWhy("work", "", false, reason => act("hold", v.id, {on: "thing", for_work: true, reason}));
  putTyped();
  drawCards(v.id);
  if (v.cameras) drawCameras(v.id, "thing");
  drawSecond(v.id);
  drawNotes(v.id, v.name, noting);
  drawPapers(v.id);
  drawSpot(v.id);
  drawCharts(v.id);
}
// Asked for, and approved too where your own yes is enough: only if the page said so before the tap, and Helm still says it. Then its
// page, with the proof.
async function ask(target, a, reason, params = {}, forCase = "", checked = []) {
  const buttons = [...document.querySelectorAll(".actions button")].filter(b => !b.disabled);
  buttons.forEach(b => b.disabled = true);
  acting = true; turn++;  // as in act: no redraw until it is answered
  try {
    const send = (action, target, fields) => api("/api/act", {method: "POST", body: JSON.stringify({action, target, fields})});
    let c;
    try { c = await send("request_command", target, {action: a.action, reason, params, ...(a.restart ? {checked, key: a.key ??= `phone ${Date.now()} ${Math.random()}`} : {}), ...(forCase ? {case_id: forCase} : {})}); }
    catch (e) {
      toast(e.message);
      return a.restart ? buttons.forEach(b => b.disabled = false) : route();  // why it stopped is long to type again, and its key asks for no second one
    }
    try { if (alone(a) && c.state === "pending" && alone(c)) await send("approve_command", c.id, {}); }
    catch (e) { toast(e.message); }  // it waits, and its page says so
    location.hash = "#/command/" + encodeURIComponent(c.id);
  } finally { acting = false; }
}

let hasHelm = null;  // whether this Conn reads one, asked once
async function helmHere() {
  try { hasHelm ??= (await api("/api/info")).neighbors.includes("helm"); } catch (e) {}
  return !!hasHelm;
}
async function commandsLink() {  // on the first page, only where there is a Helm
  await helmHere();
  const go = document.querySelector("main .pieces.go");
  if (hasHelm && go && !go.querySelector(`[href="#/commands"]`))
    go.querySelector(`[href="#/places"]`).insertAdjacentHTML("afterend", `<a href="#/commands"><span>Commands</span><span class="label">›</span></a>`);
}
