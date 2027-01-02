/* How cases are worked (areed145/relay#224): a process drawn from top to bottom, with a short form for each step. Loaded before the
   page's own script, whose main, api, esc, when and toast it uses, and alarms.js, whose send, field, options and idOf it uses.
   Every change goes into Dispatch's draft, which does nothing until a person turns it on; nothing is kept here. */
const SPANS = {"5m": "5 minutes", "10m": "10 minutes", "15m": "15 minutes", "30m": "30 minutes", "1h": "1 hour", "2h": "2 hours", "4h": "4 hours",
  "8h": "8 hours", "12h": "12 hours", "1d": "1 day", "2d": "2 days", "3d": "3 days", "7d": "7 days"};
const spoken = s => String(s || "").replace(/[-_]+/g, " ").replace(/^./, c => c.toUpperCase());
const titleOf = s => s.title || spoken(s.name);
const draftSteps = p => (p.draft || p).steps;
const processLink = (name, more = "") => `#/process/${encodeURIComponent(name)}${more}`;
/* What the triggers that start it say of a step: whether a person accepts the case there, and whether the alarm gives its time. */
const accepted = p => p.started_by.some(t => t.triage);
const timed = (p, s) => p.started_by.some(t => t.timed && (!t.timed.length || (s && t.timed.includes(s.name))));

function whoSays(p, s, i) {
  if (s.role) return s.role;
  if (s.person) return s.person;
  if (s.agent) return `${spoken(s.agent)}, an agent`;
  return i && accepted(p) ? "Whoever accepted the case" : "Whoever the case goes to";
}
/* A step in one form, whatever order Dispatch or the site's file has its fields in, to tell whether two are the same. */
const flat = x => JSON.stringify(x, (k, y) => y && typeof y === "object" && !Array.isArray(y) ? Object.fromEntries(Object.entries(y).filter(([, z]) => z != null && z !== "").sort()) : y);
const timeSays = (p, s) => timed(p, s) ? "the alarm's own time" : s.sla ? SPANS[s.sla] || s.sla : "no time limit";
function lateSays(p, s) {
  if (!s.sla && !timed(p, s)) return "";
  return s.escalate_to ? `Not done in time: goes to ${s.escalate_to}` : "Not done in time: its priority goes up";
}
/* What Seer said of the drafts it made while this page is open, by process: the sentences, what no step can say, and for each step
   what the person didn't say and what Seer chose. A step's marks go once a person saves it. ``version`` is the draft they are about:
   another one that isn't an agent's is somebody else's work. */
const seers = Object.create(null);
/* A sentence for Seer that was typed and hasn't become a draft, by process. It is in this tab's storage, so a sign-in on the way
   doesn't lose it. */
const unsent = Object.assign(Object.create(null), (() => { try { return JSON.parse(sessionStorage.getItem("unsent")); } catch (e) { return null; } })());
function setUnsent(name, text) {
  if (text) unsent[name] = text; else delete unsent[name];
  try { sessionStorage.setItem("unsent", JSON.stringify(unsent)); } catch (e) {}
}
const ASKED = {who: "Who does it", minutes: "How long", late: "When time runs out", place: "Where it goes"};
const SAID_IN = {who: ["role", "person", "agent"], minutes: ["sla"], late: ["escalate_to"], place: []};
function seerOf(name, s) {
  const m = s && seers[name] && seers[name].steps[s.name];
  return m && m.was === flat(s) ? m : {missing: [], guessed: []};
}
const stepMark = (m, k) => m.missing.includes(k) ? ` <span class="chip normal">not said</span>` : m.guessed.includes(k) ? ` <span class="chip">Seer's guess</span>` : "";
const byWhom = by => by === "agent:seer" ? "Seer" : by.replace(/^agent:/, "");
function noteSeer(name, v) {
  const had = seers[name] || {text: [], left_out: [], steps: {}}, steps = Object.assign(Object.create(null), had.steps);
  for (const s of v.steps) {
    const told = v.changes.filter(c => c.step === s.name && ["add", "change"].includes(c.do)), old = steps[s.name] || {missing: [], guessed: []};
    if (old.was && v.changes.some(c => c.step === s.name && c.do === "move")) old.missing = old.missing.filter(k => k !== "place");
    if (told.length) {  // what this sentence says nothing about stays marked
      const was = old.was ? JSON.parse(old.was) : {}, now = JSON.parse(flat(s)), still = k => SAID_IN[k].every(f => was[f] === now[f]);
      const missing = [...new Set([...told.flatMap(c => c.missing), ...old.missing.filter(still)])];
      steps[s.name] = {was: flat(s), missing, guessed: [...new Set([...told.flatMap(c => c.guessed), ...old.guessed.filter(still)])].filter(k => !missing.includes(k))};
    }
    else if (old.was !== flat(s)) delete steps[s.name];
  }
  seers[name] = {text: [...had.text, v.text], left_out: [...had.left_out, v.left_out].filter(Boolean), steps, version: v.version, lost: had.lost};
}
function savedOver(name, step, version, from) {
  if (!seers[name]) return;
  if (seers[name].version !== from) { delete seers[name]; return; }  // somebody else changed it in between
  delete seers[name].steps[step]; seers[name].version = version;
}
const seerSays = name => !seers[name] ? "" : `<div class="card"><p><b>Seer made these changes.</b> Check each step before you turn it on.</p>
  ${seers[name].text.map(t => `<p class="meta">“${esc(t)}”</p>`).join("")}${seers[name].left_out.length ? `<p class="err">Not in the steps: ${esc(seers[name].left_out.join("; "))}</p>` : ""}${seers[name].lost ? `<p class="err">Seer's answer was lost on the way, so what you didn't say and what Seer guessed isn't all marked. Look at every step.</p>` : ""}</div>`;

/* Which alarms open its cases: the only ones it is for, or any without steps of its own. */
function opensIt(p) {
  if (!p.started_by.length) return "Someone starts the case";
  const only = p.started_by.every(t => t.alarms) ? p.started_by.flatMap(t => t.alarms) : [];
  return only.length ? `The alarm ${only.map(a => `“${spoken(a)}”`).join(" or ")} opens the case` : "An alarm or event opens the case";
}

/* Where a case goes when Helm doesn't do what a step asked for. */
function notDone(p, k) {
  const to = draftSteps(p).find(s => s.name === k.otherwise);
  return `Refused, or not seen to work: ${k.otherwise ? `goes to ${to ? titleOf(to) : k.otherwise}` : "a person does it by hand"}`;
}
/* The branch of a new step at a place: that of the step before it, when it stands among teams that work side by side. Without one it
   would part them. */
const branchAt = (steps, at) => at > 0 && at < steps.length && steps[at].branch ? steps[at - 1].branch || "" : "";
function stepCard(p, s, i, fresh) {
  const late = lateSays(p, s), m = seerOf(p.name, s), marks = Object.keys(ASKED).filter(k => stepMark(m, k));
  return `<a class="case card step" href="${processLink(p.name, "/" + i)}"><p class="top"><b>${i + 1} · ${esc(titleOf(s))}</b>${fresh ? `<span class="chip normal">${fresh}</span>` : ""}</p>
    <p class="meta"><span>${esc(whoSays(p, s, i))}</span><span>${esc(timeSays(p, s))}</span>${s.branch ? `<span>at the same time as others, in “${esc(spoken(s.branch))}”</span>` : ""}${s.form ? "<span>fills in a form</span>" : ""}${s.decision ? "<span>says what they decided</span>" : ""}${s.command ? `<span>asks Helm for ${esc(s.command.action)}</span>` : ""}</p>
    ${late ? `<p class="late">${esc(late)}</p>` : ""}${s.command ? `<p class="late">${esc(notDone(p, s.command))}</p>` : ""}${marks.map(k => `<p class="meta"><span>${ASKED[k]}</span>${stepMark(m, k)}</p>`).join("")}</a>`;
}

async function processList() {
  const here = turn, rows = await api("/api/processes");
  if (here !== turn) return;
  main.innerHTML = `<h1>How cases are worked</h1><p class="meta">The steps each kind of case goes through, and who has them.</p>` +
    (rows.length ? rows.map(p => `<a class="case card" href="${processLink(p.name)}"><p class="top"><b>${esc(spoken(p.name))}</b>${p.draft ? `<span class="chip normal">has a draft</span>` : ""}</p>
      ${p.description ? `<p>${esc(p.description)}</p>` : ""}<p class="meta"><span>${p.steps.map(s => esc(titleOf(s))).join(" → ")}</span></p></a>`).join("")
      : `<p class="note">This site was set up without any.</p>`) + `<div id="big"></div>`;
  bigCases();
}

/* The picture. With a draft it shows the draft, and marks what turning it on would change. */
async function processView(name) {
  const here = turn, [v, seer] = await Promise.all([api("/api/processes/" + encodeURIComponent(name)), hasSeer()]), p = v.process, d = p.draft, steps = draftSteps(p);
  if (here !== turn) return;
  if (!d || (seers[name] && seers[name].version !== p.version && !d.by.startsWith("agent:"))) delete seers[name];
  const describes = seer && (!d || d.by.startsWith("agent:"));  // a draft a person made is theirs, and Seer leaves it alone
  const was = new Map(p.steps.map(s => [s.name, flat(s)])), now = new Set(steps.map(s => s.name));
  const before = (rows, s, both) => rows.slice(0, rows.findIndex(x => x.name === s.name)).map(x => x.name).filter(n => both.has(n)).sort().join("\n");
  const fresh = s => !d ? "" : !was.has(s.name) ? "new" : was.get(s.name) !== flat(s) ? "changed" : before(p.steps, s, now) !== before(steps, s, was) ? "moved" : "";
  const gone = d ? p.steps.filter(s => !steps.some(x => x.name === s.name)) : [];
  const add = i => `<div class="flow"><a class="add" href="${processLink(name, "/new/" + i)}" aria-label="Add a step ${i ? "after " + esc(titleOf(steps[i - 1])) : "first"}">+</a></div>`;
  const moved = (d || p.changed || {}).site_moved_on;
  main.innerHTML = `<h1>${esc(spoken(p.name))}</h1><p class="meta">${d ? `<span class="chip normal">draft</span><span>${when(d.at)} by ${esc(byWhom(d.by))}</span>`
      : p.changed ? `<span>changed ${when(p.changed.at)} by ${esc(p.changed.by)}</span>` : ""}</p>
    ${p.description ? `<p>${esc(p.description)}</p>` : ""}
    ${d ? `<div class="card"><p><b>Nothing follows this yet.</b> Turn it on and the next case does. Cases that are open keep the steps they have.</p></div>${seerSays(name)}` : ""}
    ${moved ? `<div class="card"><p class="err">The site's setup has brought other steps since. These go before them.</p></div>` : ""}
    <div class="end">${esc(opensIt(p))}</div>
    ${add(0)}${steps.map((s, i) => stepCard(p, s, i, fresh(s)) + add(i + 1)).join("")}
    <div class="end">The case closes</div>
    ${p.close_on.includes("cleared") ? `<p class="note">It also closes by itself when what opened it clears.</p>` : ""}
    ${gone.length ? `<div class="card"><p><span class="label">Taken out</span>${gone.map(s => esc(titleOf(s))).join(", ")}</p></div>` : ""}
    ${d && d.problems.length ? `<div class="card"><p class="err"><b>It can't be turned on yet.</b><br>${d.problems.map(esc).join("<br>")}</p></div>` : ""}
    ${d && d.warnings.length ? `<div class="card"><p class="err">${d.warnings.map(esc).join("<br>")}</p></div>` : ""}
    ${p.second_person && (d || p.changed) ? field("Why", `<textarea id="why-steps" data-typed="why other steps" rows="2" maxlength="500"></textarea>`) + `<p class="note">It takes two people to change these steps. Until somebody else agrees they stay as they are.</p>` : ""}
    <div class="actions">${d ? `<button class="primary wide" id="turn-on" ${d.problems.length ? "disabled" : ""}>Turn it on</button><button class="wide" id="drop">Drop the draft</button>`
      : p.changed ? `<button class="wide" id="restore">Go back to the site's own steps</button>` : ""}</div>${errors(v.errors)}
    ${describes ? field(d ? "Describe another change" : "Describe a change", `<textarea id="said" rows="3" maxlength="2000" placeholder="After the first step, have ops check the house within 30 minutes">${esc(unsent[name] || "")}</textarea>
      <div class="actions"><button class="wide" id="describe">Draft it with Seer</button></div><p class="err" id="away" hidden></p>`) : ""}
    <p class="note"><a href="#/processes">How other cases are worked</a></p>`;
  const on = (id, f) => { const b = document.getElementById(id); if (b) b.onclick = f; };
  const send_ = async (b, action, fields, said) => {
    const box = document.getElementById("why-steps"), why = box ? box.value.trim() : "";
    if (box && !fields.draft && !why) return toast("Say why: whoever agrees has to know");
    b.disabled = true;
    try { const got = await send(action, name, {...fields, version: p.version, ...(why ? {why} : {})}); toast(got && got.asked ? IT_WAITS : said); } catch (e) { toast(e.message); }
    if (location.hash === processLink(name)) route();
  };
  const sure = (words, f) => { let asked = false; return e => { if (asked) return f(e.target); asked = true; e.target.textContent = words; }; };
  on("describe", () => describeSteps(name, p.version));
  if (describes) document.getElementById("said").oninput = e => setUnsent(name, e.target.value);
  on("turn-on", e => send_(e.target, "save_process", {process: {steps, stage: "on"}}, "It's on. The next case follows it"));
  on("drop", sure("Drop it: what was changed is lost", b => send_(b, "restore_process", {draft: true}, "Dropped")));
  on("restore", sure("Go back, from the next case on", b => send_(b, "restore_process", {}, "The next case follows the site's own steps")));
}

async function describeSteps(name, version) {
  const by = id => document.getElementById(id), button = by("describe"), away = by("away"), text = by("said").value.trim(), here = turn;
  if (!text) return toast("Say what should change");
  const others = [...main.querySelectorAll("#turn-on, #drop, #restore")].filter(b => !b.disabled);  // they would change it under Seer
  button.disabled = by("said").disabled = true; others.forEach(b => b.disabled = true);
  button.textContent = "Seer is drafting it. This can take a minute"; away.hidden = true;
  let v = null, why = "";
  try { v = await send("draft_process", name, {text}); }
  catch (e) {
    why = `Seer couldn't draft it: ${e.message}`;
    if (!e.status || e.status >= 500) {  // the answer was lost, and Seer may have kept a draft all the same
      let p = null;
      try { p = (await api("/api/processes/" + encodeURIComponent(name))).process; } catch (err) {}
      if (p && p.draft && p.version !== version && p.draft.by.startsWith("agent:")) {
        noteSeer(name, {text, steps: [], changes: [], version: p.version, left_out: ""}); seers[name].lost = true;
        if ((unsent[name] || "").trim() === text) setUnsent(name, "");
        if (location.hash === processLink(name)) route(); else toast(`Seer's draft is in “${spoken(name)}”`);
        return;
      }
      if (!/answered 503/.test(e.message)) why += ". If a draft turns up here later, check every step of it";
    }
  }
  if (v && v.saved) {
    noteSeer(name, v);
    if ((unsent[name] || "").trim() === text) setUnsent(name, "");
    if (location.hash === processLink(name)) route(); else toast(`Seer's draft is in “${spoken(name)}”`);
    return;
  }
  if (here !== turn) return toast(why || "Seer found nothing to change" + (v.left_out ? `. No step can say: ${v.left_out}` : ""));
  away.textContent = (v ? `Seer found nothing to change.${v.left_out ? ` No step can say: ${v.left_out}` : ""}` : why).replace(/\.?$/, ".") + " You can change the steps yourself."; away.hidden = false;
  button.disabled = by("said").disabled = false; others.forEach(b => b.disabled = false); button.textContent = "Draft it with Seer";
}

/* One step's form: `at` is its place in the draft, or "new" with the place it goes to. */
async function stepView(name, at, place) {
  const here = turn, v = await api("/api/processes/" + encodeURIComponent(name));
  if (here !== turn) return;
  let p = v.process, steps = draftSteps(p);
  const making = at === "new";
  let i = making ? Math.min(+place || 0, steps.length) : +at;
  const s = making ? {} : steps[i];
  if (!s) { location.hash = processLink(name); return; }
  const m = seerOf(name, making ? null : s);
  const holders = Object.fromEntries(v.roles.map(r => [r.role, r.people])), roles = [...new Set([...v.roles.map(r => r.role), s.role, s.escalate_to].filter(Boolean))];
  const people = [...new Set([...v.roles.flatMap(r => r.people), s.person].filter(Boolean))].sort();
  const agents = [...new Set([...p.steps, ...steps].map(x => x.agent).filter(Boolean))];
  const roleSays = r => r + ((holders[r] || []).length ? ` (${holders[r].join(", ")} now)` : "");
  const pick = (value, says, now) => `<option value="${esc(value)}" ${value === now ? "selected" : ""}>${esc(says)}</option>`;
  const who = s.role ? "role:" + s.role : s.person ? "person:" + s.person : s.agent ? "agent:" + s.agent : "";
  const group = (label, rows) => rows.length ? `<optgroup label="${label}">${rows.join("")}</optgroup>` : "";
  main.innerHTML = `<h1>${making ? "A new step" : `Step ${i + 1}`}</h1>
    <p class="meta">${esc(spoken(p.name))}${making && i ? ` · after ${esc(titleOf(steps[i - 1]))}` : ""}</p>
    ${field("What is to be done", `<input id="title" maxlength="200" value="${esc(making ? "" : titleOf(s))}" placeholder="Check the house">`)}
    ${field("Who does it" + stepMark(m, "who"), `<select id="who">${pick("", whoSays(p, {}, i), who)}${group("Whoever holds the role", roles.map(r => pick("role:" + r, roleSays(r), who)))}
      ${group("One person", people.map(x => pick("person:" + x, x, who)))}${group("An agent", agents.map(a => pick("agent:" + a, spoken(a), who)))}</select>`)}
    ${field("How long they have" + stepMark(m, "minutes"), `<select id="sla">${options(SPANS, s.sla, "No time limit")}</select>${timed(p, s) ? `<span class="label">An alarm that says its own time to respond goes before this.</span>` : ""}`)}
    ${field("When time runs out" + stepMark(m, "late"), `<select id="late">${pick("", "It stays with them, more urgent", s.escalate_to || "")}${group("It goes to", roles.map(r => pick(r, roleSays(r), s.escalate_to)))}</select>`)}
    ${s.form ? `<p class="note">They also fill in a form. That stays as it is.</p>` : ""}${errors(v.errors)}
    <div class="actions"><button class="primary wide" id="save-step">${making ? "Add it to the draft" : "Save to the draft"}</button>
      ${making ? "" : `<button id="up" ${i ? "" : "disabled"}>Move up</button><button id="down" ${i < steps.length - 1 ? "" : "disabled"}>Move down</button>
      <button class="wide" id="take-out" ${steps.length > 1 ? "" : "disabled"}>Take this step out</button>`}</div>
    <p class="note"><a href="${processLink(name)}">Back to the picture</a></p>`;
  const el = id => document.getElementById(id), form = location.hash;
  const filled = () => {
    const title = el("title").value.trim(), [kind, ...rest] = el("who").value.split(":"), out = {...s};
    if (!title) { toast("Say what is to be done"); return null; }
    for (const k of ["role", "person", "agent", "sla", "escalate_to"]) delete out[k];
    if (making || title !== titleOf(s)) out.title = title;
    if (kind) out[kind] = rest.join(":");
    if (el("sla").value) out.sla = el("sla").value;
    if (el("late").value) out.escalate_to = el("late").value;
    if (making && branchAt(steps, i)) out.branch = branchAt(steps, i);
    if (making) {  // a name of its own, which no step here has had
      const taken = [...p.steps, ...steps, ...((p.changed || {}).site_steps || [])].map(x => x.name);
      let n = 1; while (taken.includes(idOf(title, n))) n++;
      out.name = idOf(title, n);
    }
    return out;
  };
  const save = async (next, said) => {
    main.querySelectorAll("button").forEach(b => b.disabled = true);
    try { const kept = await send("save_process", name, {process: {steps: next, stage: "draft"}, version: p.version}); savedOver(name, s.name, kept.version, p.version); toast(said); }
    catch (e) {
      if (location.hash !== form) return toast(e.message);
      if (e.status !== 409) toast(e.message);
      else try {  // someone else saved: what was typed stays, on top of theirs
        const after = making && i ? steps[i - 1].name : "", got = await api("/api/processes/" + encodeURIComponent(name));
        if (location.hash !== form) return;
        p = got.process; steps = draftSteps(p);
        const theirs = steps.findIndex(x => x.name === (making ? after : s.name));
        i = !making ? theirs : theirs < 0 ? Math.min(i, steps.length) : theirs + 1;
        if (i < 0) { toast("Someone took this step out just now"); location.hash = processLink(name); return; }
        toast(making || flat(steps[i]) === flat(s) ? "Someone changed it just now. Save again to add yours to theirs" : "Someone changed this step just now. Save again to put yours in place of theirs");
      } catch (err) { if (location.hash !== form) return; toast(err.message); }
      main.querySelectorAll("button").forEach(b => b.disabled = false); bounds();
      return;
    }
    if (location.hash === form) location.hash = processLink(name);
  };
  const bounds = () => { if (making) return; el("up").disabled = !i; el("down").disabled = i === steps.length - 1; el("take-out").disabled = steps.length === 1; };
  const others = () => steps.filter((_, n) => making || n !== i);
  const put = (n, said) => { const step = filled(); if (step) save([...others().slice(0, n), step, ...others().slice(n)], said); };
  el("save-step").onclick = () => put(i, making ? "Added to the draft" : "Saved to the draft");
  if (making) return;
  el("up").onclick = () => put(i - 1, "Moved, in the draft");
  el("down").onclick = () => put(i + 1, "Moved, in the draft");
  el("take-out").onclick = () => save(others(), "Taken out, in the draft");
}
