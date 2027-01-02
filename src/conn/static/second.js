/* A second person before an important alarm is turned off (areed145/relay#748): what waits for one, and the tag on an alarm or a rule
   that is off or looser. Loaded before the page's own script, whose main, turn, api, act, esc, when, toast and putTyped it uses, and after
   alarms.js. Sigint keeps it for alarms, Dispatch for its rules, workflows and shelving, and Helm for its policies. Each decides who may,
   and ends it by itself. Without a list it draws nothing. */
const IT_WAITS = "It waits: somebody else has to agree";
const TAGS = {off: "Off", quiet: "Without a sound", looser: "Looser than the site has it"};
const tagOf = g => g.weakened.how ? g.weakened : {...g.weakened, how: g.on ? "quiet" : "off"};  // Dispatch doesn't say how
const sayTag = w => `${TAGS[w.how] || TAGS.looser}${w.by ? ` by ${w.by}` : ""}${(w.agreed_by || []).length ? `, agreed by ${w.agreed_by.join(" and ")}` : ""}`;
const tagLines = w => `<p class="err">${esc(sayTag(w))}</p><p class="meta">${w.at ? `<span>since ${when(w.at)}</span>` : ""}${w.until ? `<span>until ${when(w.until)}</span>` : ""}</p>${w.why ? `<p class="said">${esc(w.why)}</p>` : ""}`;
const backByItself = w => w.until ? `<p class="note">It comes back by itself then.</p>` : "";
const weakCard = g => `<div class="card"><p><b><a href="#/${g.kind === "rule" ? "rule" : "site-alarm"}/${encodeURIComponent(g.id)}">${esc(g.title)}</a></b></p>${tagLines(g.weakened)}</div>`;
const sameName = (a, b) => String(a || "").trim().toLowerCase() === String(b || "").trim().toLowerCase();
/* One that waits. Whoever asked for it can only take it back. */
function changeCard(w, i, me) {
  const mine = sameName(w.by, me), has = (w.agreed || []).some(p => sameName(p, me));
  return `<div class="card"><p><b>${esc(w.title || w.target)}</b></p>
    <p class="meta"><span>asked by ${esc(w.by)}</span>${w.until ? `<span>until ${when(w.until)}</span>` : ""}<span>needs ${w.needs === 1 ? "one more person" : `${w.needs} people`}</span></p>
    ${w.why ? `<p class="said">${esc(w.why)}</p>` : ""}${(w.does || []).length > 3 ? `<ul class="facts">${w.does.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}<p class="note">Until then nothing changes. Without a yes it lapses ${when(w.lapses)}.</p>
    <div class="actions">${mine || has ? "" : `<button class="primary" data-agree="${i}">Agree</button>`}<button data-down="${i}">${mine ? "Take it back" : "Turn it down"}</button></div>
    ${mine ? "" : `<div id="down-${i}" hidden><textarea id="why-down-${i}" data-typed="why not ${esc(w.id)}" rows="2" maxlength="500" aria-label="Why not" placeholder="Why not? ${esc(w.by)} is told"></textarea>
      <div class="actions"><button class="primary wide" data-send-down="${i}">Turn it down</button></div></div>`}</div>`;
}
function drawChanges(spot, rows, me) {
  spot.innerHTML = rows.map((w, i) => changeCard(w, i, me)).join("");
  const on = (name, f) => spot.querySelectorAll(`[data-${name}]`).forEach(b => b.onclick = () => f(+b.getAttribute(`data-${name}`)));
  const answer = (action, i, fields = {}) => act(action, rows[i].id, {owner: rows[i].owner || "sigint", ...fields});
  on("agree", i => answer("agree_change", i));
  on("down", i => { if (sameName(rows[i].by, me)) return answer("turn_down_change", i); turn++; document.getElementById("down-" + i).hidden = false; });
  on("send-down", i => { const why = document.getElementById("why-down-" + i).value.trim(); return why ? answer("turn_down_change", i, {why}) : toast("Say why"); });
}
/* A button that ends what two people agreed on. Whoever asked for it just may. For anyone else it first asks why, since the one who
   asked is told. ``x`` says ``by`` and ``agreed_by``. */
function endsIt(button, x, me, go) {
  let why = null;
  button.onclick = () => {
    if (!(x.agreed_by || []).length || sameName(x.by, me)) return go({});
    if (why) return why.value.trim() ? go({why: why.value.trim(), override: true}) : toast("Say why");
    turn++;  // a redraw still on its way must not close it
    why = Object.assign(document.createElement("textarea"), {rows: 2, maxLength: 500, placeholder: `Why now? ${x.by} is told`});
    why.setAttribute("aria-label", "Why it comes back now"); button.parentElement.before(why); why.focus();
  };
}
/* What waits and what is off now, where #second is on a page: all of it, or only what is about one thing. It is drawn after the page,
   which doesn't wait for Sigint. */
async function drawSecond(entity = "", waits = true) {
  const here = turn, v = await api("/api/second-person" + (entity ? "?entity=" + encodeURIComponent(entity) : "")).catch(e => ({errors: {conn: e.message}}));
  const spot = document.getElementById("second");
  if (here !== turn || !spot) return;
  const wait = waits && v.waiting || [], weak = v.weakened || [];
  spot.innerHTML = (wait.length ? `<h2>Changes that wait for a second person</h2><div id="changes"></div>` : "") +
    (weak.length ? `<h2>Important alarms${weak.some(g => g.kind === "rule") ? " and rules" : ""} that are off or looser</h2>${weak.map(weakCard).join("")}` : "") +
    (Object.keys(v.errors).length ? `<p class="err">Can't tell all that waits for a second person, or is off: ${Object.values(v.errors).map(esc).join(" · ")}</p>` : "");
  if (wait.length) { drawChanges(document.getElementById("changes"), wait, v.viewer); putTyped(); }
}

/* On an alarm's or a rule's own page: its tag, what waits, and the fields that its owner needs to weaken it. */
const HOURS_OFF = [1, 4, 8, 12, 24, 72, 168];
const hoursOf = x => { const m = /^(\d+(?:\.\d+)?)\s*(min|h|d)/i.exec(String(x || "")); return m ? m[1] * {m: 1 / 60, h: 1, d: 24}[m[2][0].toLowerCase()] : 24; };
function secondFields(g) {
  if (!g.second_person) return "";
  const most = hoursOf(g.longest);
  return `<div class="card"><p><b>It takes two people to turn this off or make it looser</b></p>${g.weakened ? tagLines(tagOf(g)) + backByItself(g.weakened) : ""}
    <label class="label" for="why-weaker">Why${g.weakened ? ", or why you turn it on again for somebody else" : ""}</label><textarea id="why-weaker" data-typed="why weaker" rows="2" maxlength="500" placeholder="Such as: the detector is being calibrated"></textarea>
    <label class="label" for="weaker-for">For how long</label><select id="weaker-for"><option value="">${esc(lasts(g.longest))}, the longest</option>${HOURS_OFF.filter(h => h < most).map(h => `<option value="${h}">${h === 1 ? "1 hour" : h < 48 ? `${h} hours` : `${h / 24} days`}</option>`).join("")}</select></div>
    <div id="changes"></div>`;
}
/* What goes along with a change. ``back`` is one that turns it on again. */
function secondSaid(g, me, back = false) {
  if (!g.second_person) return {};
  const why = document.getElementById("why-weaker").value.trim(), hours = document.getElementById("weaker-for").value;
  if (back) return g.weakened && !sameName(g.weakened.by, me) ? {why, override: true} : why ? {why} : {};
  const theirs = g.weakened && !sameName(g.weakened.by, me);  // a stricter one takes theirs back
  return {...(why ? {why} : {}), ...(theirs ? {override: true} : {}), ...(hours ? {until: new Date(Date.now() + hours * 3600e3).toISOString()} : {})};
}
