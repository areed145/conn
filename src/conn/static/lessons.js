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
  return `<h2>Is this a lesson?</h2><div class="card seer"><p class="label">Seer drafted it from this case. Nothing uses it until somebody accepts it.</p>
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
/* The drafts that wait, on the first page. */
const toCheck = rows => !rows.length ? "" : `<h1>Is this a lesson?</h1><p class="meta">Seer drafted ${rows.length === 1 ? "it from a case that is" : "them from cases that are"} over.</p>` + rows.slice(0, 5).map(d =>
  `<a class="case card" href="#/case/${encodeURIComponent(d.case_id)}"><p><b>${esc(d.title)}</b></p><p class="meta"><span>${esc(d.next_time)}</span></p></a>`).join("") + (rows.length > 5 ? `<p class="meta">And ${rows.length - 5} more.</p>` : "");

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
