/* What cases teach (areed145/relay#59): the lessons of earlier ones, the look back on one that is over, and which cases are big enough
   to ask for that. Loaded before the page's own script, whose main, api, act, esc, when, toast and unfolded it uses, and processes.js,
   whose SPANS it uses. Dispatch asks and keeps the answer, and Seer remembers the lesson: nothing is kept here. */

/* What earlier cases like this one taught, the best first and the rest folded, because the answers to the case come after it. */
function learned(rows) {
  const say = x => { const [first, ...rest] = String(x.body || "").split("\n\n"); return `<p><b>${esc(first)}</b></p>${rest.map(p => `<p>${esc(p)}</p>`).join("")}
    <p class="label">${String(x.source || "").startsWith("case_") ? `<a href="#/case/${encodeURIComponent(x.source)}">${esc(x.title)}</a>` : esc(x.title)}, ${when(x.created)}: ${esc(x.why)}</p>`; };
  const [best, ...more] = rows || [];
  return !best ? "" : `<h2>Learned before</h2><div class="card seer">${say(best)}${more.length ? `<details id="lessons" ${unfolded.has("lessons") ? "open" : ""}><summary>${more.length} more</summary>${more.map(say).join("")}</details>` : ""}</div>`;
}

const factsOf = c => (c.facts || []).length ? `<ul class="facts">${c.facts.map(f => `<li>${esc(f.text)}${f.at ? ` <span class="label">${when(f.at)}</span>` : ""}</li>`).join("")}</ul>` : "";
/* The look back on a case that is over: what was written, or the form. It is open at once for a case that waits for it. */
function lookBack(c) {
  const r = c.retrospective, owed = c.retrospective_owed_by;
  if (c.state === "open" || !c.facts) return "";  // a Dispatch that keeps no retrospectives gives no facts
  const kept = r ? `<div class="card"><p><b>${esc(r.lesson)}</b><span class="label">${esc(r.by)} · ${when(r.at)}</span></p>${r.why ? `<p><span class="label">Why it happened</span>${esc(r.why)}</p>` : ""}
    ${(r.follow_ups || []).length ? `<p class="label">Left to do</p><ul class="facts">${r.follow_ups.map(f => `<li><a href="#/case/${encodeURIComponent(f.case_id)}">${esc(f.title)}</a></li>`).join("")}</ul>` : ""}${factsOf(c)}</div>` : "";
  const asks = owed ? `<div class="card"><p>This was a big case${(c.retrospective_because || []).length ? `: ${c.retrospective_because.map(esc).join(", ")}` : ""}. ${esc(owed)} is asked what to do better the next time.</p>${factsOf(c)}</div>` : "";
  if (c.copied && c.copied.reachable === false) return `${kept || owed ? `<h2>Looking back</h2>` : ""}${kept}${asks}`;  // nothing can be written until its site is back
  const box = (id, says, rows, text = "", hint = "") => `<div class="field"><label class="label" for="${id}">${says}</label><textarea id="${id}" data-typed="${id}" rows="${rows}" placeholder="${hint}">${esc(text)}</textarea></div>`;
  return `${kept || owed ? `<h2>Looking back</h2>` : ""}${kept}${asks}
    ${owed ? "" : `<div class="actions"><button class="wide" id="back-on-it">${r ? "Write it again" : "Write down what you learned"}</button></div>`}
    <div id="looking-back" ${owed ? "" : "hidden"}>${box("lesson", "What should you do or check first the next time?", 2, r ? r.lesson : "")}
      ${box("why-so", "Why did it happen, if you know?", 2, r ? r.why : "")}${box("left", "What is left to do? One on each line: each becomes a case for you", 2, "", r ? "Only what is new" : "")}
      <div class="actions"><button class="primary wide" id="send-lesson">Keep it</button>${owed ? `<button class="wide" id="no-lesson">Nothing to learn</button>` : ""}</div></div>`;
}
function wireLookBack(c) {
  const el = id => document.getElementById(id), on = (id, f) => { const b = el(id); if (b) b.onclick = f; }, folded = el("lessons");
  if (folded) folded.ontoggle = () => folded.open ? unfolded.add("lessons") : unfolded.delete("lessons");
  on("back-on-it", () => { el("looking-back").hidden = false; el("back-on-it").disabled = true; el("lesson").focus(); });
  on("send-lesson", () => {
    const lesson = el("lesson").value.trim();
    if (!lesson) return toast("Say what to do or check first the next time");
    act("write_retrospective", c.id, {lesson, why: el("why-so").value.trim(), follow_ups: el("left").value.split("\n").map(x => x.trim()).filter(Boolean)});
  });
  on("no-lesson", () => act("skip_retrospective", c.id));
}
/* The lesson that Seer drafted from a case that is over, with what each part rests on. It counts for nothing before a person says so. */
function drafted(d) {
  if (!d) return "";
  const facts = new Map((d.evidence || []).map(e => [e.key, e])), rests = d.rests_on || {};
  const part = (name, says) => !d[name] ? "" : `<p>${says ? `<span class="label">${says}</span>` : ""}${name === "next_time" ? `<b>${esc(d[name])}</b>` : esc(d[name])}</p>
    <ul class="facts">${(rests[name] || []).filter(k => facts.has(k)).map(k => `<li class="label">${esc(facts.get(k).text)}</li>`).join("")}</ul>`;
  return `<h2>Is this a lesson?</h2><div class="card seer"><p class="label">${d.case_id ? "Seer drafted it from this case." : `An agent says that it learned this${d.origin ? `, from ${esc(d.origin)}` : ""}.`} Nothing uses it until somebody accepts it.</p>
    ${part("next_time", "")}${part("happened", "What happened")}${part("why", "Why it happened")}
    <div class="actions"><button class="primary wide" id="accept-lesson">Accept</button><button class="wide" id="change-lesson">Change the words</button><button class="wide" id="decline-lesson">Decline</button></div>
    <div id="lesson-words" hidden><div class="field"><label class="label" for="lesson-title">Title</label><input id="lesson-title" data-typed="lesson-title" value="${esc(d.title)}"></div>
      <div class="field"><label class="label" for="lesson-body">What to do next time comes first</label><textarea id="lesson-body" data-typed="lesson-body" rows="6">${esc(d.body)}</textarea></div>
      <div class="actions"><button class="primary wide" id="send-words">Accept it like this</button></div></div>
    <div id="lesson-no" hidden><div class="field"><label class="label" for="lesson-why">What is wrong with it, if you like</label><textarea id="lesson-why" data-typed="lesson-why" rows="2"></textarea></div>
      <div class="actions"><button class="primary wide" id="send-no">Decline it for good</button></div></div></div>`;
}
function wireDrafted(d) {
  if (!d) return;
  const el = id => document.getElementById(id), show = (id, other) => () => { el(id).hidden = !el(id).hidden; el(other).hidden = true; };
  el("accept-lesson").onclick = () => act("accept_lesson", d.id);
  el("change-lesson").onclick = show("lesson-words", "lesson-no");
  el("decline-lesson").onclick = show("lesson-no", "lesson-words");
  el("send-words").onclick = () => {
    const title = el("lesson-title").value.trim(), body = el("lesson-body").value.trim();
    if (!title || !body) return toast("A lesson needs a title and what to do");
    act("accept_lesson", d.id, {title, body});
  };
  el("send-no").onclick = () => act("decline_lesson", d.id, {why: el("lesson-why").value.trim()});
}
/* One that an agent left has no case to be on, so it has a page. */
async function lessonView(id) {
  const here = turn, d = ((await api("/api/panels/lesson_drafts")).rows || []).find(x => x.id === id);
  if (here !== turn) return;
  main.innerHTML = d ? drafted(d) : `<p class="note">It isn't waiting any more: somebody accepted or declined it.</p><p><a href="#/">Back</a></p>`;
  wireDrafted(d);
  putTyped();
}
/* The drafts that wait, on the first page. */
const toCheck = rows => !rows.length ? "" : `<h1>Is this a lesson?</h1><p class="meta">Nothing uses ${rows.length === 1 ? "it" : "them"} until somebody accepts ${rows.length === 1 ? "it" : "them"}.</p>` + rows.slice(0, 5).map(d =>
  `<a class="case card" href="#/${d.case_id ? `case/${encodeURIComponent(d.case_id)}` : `lesson/${encodeURIComponent(d.id)}`}"><p><b>${esc(d.title)}</b></p><p class="meta"><span>${esc(d.next_time)}</span></p></a>`).join("") + (rows.length > 5 ? `<p class="meta">And ${rows.length - 5} more.</p>` : "");

/* What is known about a thing as it stands now (areed145/relay#599): statements a person accepted, each with what it rests on. One that
   rests on something that no longer holds says so, and a person can say that it holds all the same. Seer keeps them. */
const restsOn = (rows, doubts = {}) => `<ul class="facts">${rows.map(e => `<li class="label">${esc(e.text)}${doubts[e.key] ? ` <span class="err">${esc(doubts[e.key])}</span>` : ""}</li>`).join("")}</ul>`;
const inDoubt = s => Object.keys(s.doubts || {}).length > 0;
function knownHere(page, draft) {
  const says = !page ? "" : `<h2>What is known</h2><div class="card seer" data-own="seer:known">${page.statements.map((s, i) => `<p>${esc(s.text)}</p>${inDoubt(s)
    ? `<p class="err">Look at this again: it rests on something that no longer holds.</p>${restsOn(s.evidence, s.doubts)}<div class="actions"><button class="wide" id="holds-${i}">It still holds</button></div>`
    : `<details id="known-${i}" ${unfolded.has(`known-${i}`) ? "open" : ""}><summary>What it rests on</summary>${restsOn(s.evidence)}</details>`}`).join("")}
    <p class="label">${esc(page.by)}, ${when(page.updated)}</p></div>`;
  return says + (draft ? changeKnown(draft) : "");
}
const DOES = {add: "New", change: "Changed", remove: "To take out"};
function changeKnown(d) {
  const lines = new Map(d.evidence.map(e => [e.key, e]));
  return `<h2>Is this right?</h2><div class="card seer"><p class="label">Seer drafted it. Nothing uses it until somebody accepts it.</p>
    ${d.changes.map(c => `<p><span class="label">${DOES[c.do]}</span>${c.do === "remove" ? esc(c.was) : `<b>${esc(c.text)}</b>`}</p>${c.do === "change" ? `<p class="label">Now it says: ${esc(c.was)}</p>` : ""}
      ${c.why ? `<p class="label">${esc(c.why)}</p>` : ""}${restsOn(c.evidence.filter(k => lines.has(k)).map(k => lines.get(k)))}`).join("")}
    <div class="actions"><button class="primary wide" id="accept-known">Accept</button><button class="wide" id="change-known">Change it first</button><button class="wide" id="decline-known">Decline</button></div>
    <div id="known-words" hidden><p class="label">Change the words, or empty a box to leave that one out.</p>${d.changes.map(c => `<div class="field"><label class="label" for="words-${c.key}">${DOES[c.do]}</label>
      <textarea id="words-${c.key}" data-typed="words-${c.key}" rows="3">${esc(c.text || `Take out: ${c.was}`)}</textarea></div>`).join("")}
      <div class="actions"><button class="primary wide" id="send-known">Accept it like this</button></div></div>
    <div id="known-no" hidden><div class="field"><label class="label" for="known-why">What is wrong with it, if you like</label><textarea id="known-why" data-typed="known-why" rows="2"></textarea></div>
      <div class="actions"><button class="primary wide" id="send-unknown">Decline it</button></div></div></div>`;
}
function wireKnown(page, d) {
  const el = id => document.getElementById(id), show = (id, other) => () => { el(id).hidden = !el(id).hidden; el(other).hidden = true; };
  (page ? page.statements : []).forEach((s, i) => {
    if (inDoubt(s)) el(`holds-${i}`).onclick = () => act("confirm_statement", page.entity, {statement: s.id});
    else el(`known-${i}`).ontoggle = e => e.target.open ? unfolded.add(`known-${i}`) : unfolded.delete(`known-${i}`);
  });
  if (!d) return;
  el("accept-known").onclick = () => act("accept_knowledge", d.id);
  el("change-known").onclick = show("known-words", "known-no");
  el("decline-known").onclick = show("known-no", "known-words");
  el("send-known").onclick = () => {
    const words = {}, without = [];
    for (const c of d.changes) {
      const said = el(`words-${c.key}`).value.trim();
      if (!said) without.push(c.key); else if (c.do !== "remove" && said !== c.text) words[c.key] = said;
    }
    if (without.length === d.changes.length) return toast("Nothing is left of it: decline it instead");
    act("accept_knowledge", d.id, {words, without});
  };
  el("send-unknown").onclick = () => act("decline_knowledge", d.id, {why: el("known-why").value.trim()});
}
/* The same on a case, to read: the thing's own page has the rest. */
const knownOfCase = pages => (pages || []).map(p => `<h2>Known about ${esc(p.name)}</h2><div class="card seer"><ul class="facts">${p.statements.map(s =>
  `<li>${esc(s.text)}${inDoubt(s) ? ` <span class="err">Somebody should look at this again.</span>` : ""}</li>`).join("")}</ul><p><a href="#/thing/${encodeURIComponent(p.entity)}">What it rests on</a></p></div>`).join("");
/* The drafts that wait, on the first page. */
const toKnow = rows => !rows.length ? "" : `<h1>Is this right?</h1><p class="meta">What Seer would write down about ${rows.length === 1 ? "a thing" : "some things"}.</p>` + rows.slice(0, 5).map(d =>
  `<a class="case card" href="#/thing/${encodeURIComponent(d.entity)}"><p><b>${esc(d.name)}</b></p><p class="meta"><span>${esc(d.change)}</span></p></a>`).join("") + (rows.length > 5 ? `<p class="meta">And ${rows.length - 5} more.</p>` : "");

/* The big cases that are over and wait for this person, on the first page. */
const toLookBackOn = rows => !rows.length ? "" : `<h1>What did you learn?</h1><p class="meta">These were big, and they are over.</p>` + rows.map(c =>
  `<a class="case card" href="#/case/${encodeURIComponent(c.id)}"><p><b>${esc(c.title)}</b></p><p class="meta"><span>${esc(c.site)}</span><span>over ${when(c.closed)}</span></p></a>`).join("");

/* Which cases are big, in words, and the form that changes it. */
function bigSays(r) {
  const out = [r.priority && `at ${r.priority} priority or above${r.lasted ? ` that lasted ${SPANS[r.lasted] || r.lasted} or more` : ""}`, r.alerts && `with ${r.alerts} alerts or more`,
    r.unconfirmed && "with a command that wasn't seen to work"].filter(Boolean);
  return out.length ? `Once a case ${out.join(", or ")} is over, whoever worked it is asked what they learned. No other case asks.` : "No case asks what was learned from it.";
}
function bigForm(r) {
  const pick = (id, says, rows, now) => `<div class="field"><label class="label" for="${id}">${says}</label><select id="${id}">${(rows.some(([v]) => v === now) ? rows : [...rows, [now, now]]).map(([v, x]) => `<option value="${esc(v)}" ${v === now ? "selected" : ""}>${esc(x)}</option>`).join("")}</select></div>`;
  return `<p class="meta">Any one of these makes a case big.</p>
    ${pick("big-priority", "Its priority", [["", "Doesn't matter"], ["urgent", "Urgent"], ["high", "High or above"], ["normal", "Normal or above"], ["low", "Any"]], r.priority || "")}
    ${pick("big-lasted", "And how long it lasted", [["", "However short"], ...Object.entries(SPANS).map(([v, x]) => [v, `${x} or more`])], r.lasted || "")}
    <div class="field"><label class="label" for="big-alerts">Or how many alerts it held, 2 or more (empty: doesn't matter)</label><input id="big-alerts" inputmode="numeric" autocomplete="off" value="${esc(r.alerts || "")}"></div>
    ${pick("big-unseen", "Or a command that wasn't seen to work", [["yes", "Makes a case big"], ["", "Doesn't matter"]], r.unconfirmed ? "yes" : "")}`;
}
function bigIn(el) {
  const val = id => el(id).value.trim(), alerts = val("big-alerts"), priority = val("big-priority");
  return {priority: priority || null, lasted: priority && val("big-lasted") || null, alerts: /^\d+$/.test(alerts) ? +alerts : alerts || null, unconfirmed: val("big-unseen") === "yes"};
}
async function bigCases() {
  const here = turn, seen = await api("/api/retrospective-rule").catch(() => null), box = document.getElementById("big");  // an older Dispatch has none
  if (!seen || here !== turn || !box) return;
  box.innerHTML = `<h2>Which cases are big</h2><div class="card"><p>${esc(bigSays(seen.rule))}</p>${seen.changed ? `<p class="label">changed ${when(seen.at)} by ${esc(seen.by)}</p>` : ""}
    <div class="actions"><button class="wide" id="change-big">Change it</button>${seen.changed ? `<button class="wide" id="restore-big">Go back to the site's own</button>` : ""}</div></div>`;
  const el = id => document.getElementById(id);
  el("change-big").onclick = () => {
    turn++;  // a redraw still on its way must not wipe the form
    box.innerHTML = `<h2>Which cases are big</h2><div class="card">${bigForm(seen.rule)}<div class="actions"><button class="primary wide" id="save-big">Save</button><button class="wide" id="leave-big">Leave it as it is</button></div></div>`;
    el("save-big").onclick = () => act("change_retrospective_rule", null, {rule: bigIn(el), version: seen.version});
    el("leave-big").onclick = () => bigCases();
  };
  if (seen.changed) el("restore-big").onclick = () => act("restore_retrospective_rule", null, {version: seen.version});
}
