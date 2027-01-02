/* A second person before an important alarm is turned off (areed145/relay#748): what waits for one, and the tag on an alarm that is
   off or looser. Loaded before the page's own script, whose main, turn, api, act, esc, when, toast and putTyped it uses, and after
   alarms.js. Sigint keeps all of it, decides who may, and brings the alarm back by itself. Without a list of alarms it draws nothing. */
const sayTag = w => `${w.how === "off" ? "Off" : "Looser than the site has it"}${w.by ? ` by ${w.by}` : ""}${(w.agreed_by || []).length ? `, agreed by ${w.agreed_by.join(" and ")}` : ""}`;
const tagLines = w => `<p class="err">${esc(sayTag(w))}</p><p class="meta">${w.at ? `<span>since ${when(w.at)}</span>` : ""}${w.until ? `<span>until ${when(w.until)}</span>` : ""}</p>${w.why ? `<p class="said">${esc(w.why)}</p>` : ""}`;
const backByItself = w => w.until ? `<p class="note">It comes back by itself then.</p>` : "";
const weakCard = g => `<div class="card"><p><b><a href="#/site-alarm/${encodeURIComponent(g.id)}">${esc(g.title)}</a></b></p>${tagLines(g.weakened)}</div>`;
const sameName = (a, b) => String(a || "").trim().toLowerCase() === String(b || "").trim().toLowerCase();
/* One that waits. Whoever asked for it can only take it back. */
function changeCard(w, i, me) {
  const mine = sameName(w.by, me), has = (w.agreed || []).some(p => sameName(p, me));
  return `<div class="card"><p><b>${esc(w.title || w.target)}</b></p>
    <p class="meta"><span>asked by ${esc(w.by)}</span>${w.until ? `<span>until ${when(w.until)}</span>` : ""}<span>needs ${w.needs === 1 ? "one more person" : `${w.needs} people`}</span></p>
    ${w.why ? `<p class="said">${esc(w.why)}</p>` : ""}<p class="note">Until then nothing changes. Without a yes it lapses ${when(w.lapses)}.</p>
    <div class="actions">${mine || has ? "" : `<button class="primary" data-agree="${i}">Agree</button>`}<button data-down="${i}">${mine ? "Take it back" : "Turn it down"}</button></div>
    ${mine ? "" : `<div id="down-${i}" hidden><textarea id="why-down-${i}" data-typed="why not ${esc(w.id)}" rows="2" maxlength="500" aria-label="Why not" placeholder="Why not? ${esc(w.by)} is told"></textarea>
      <div class="actions"><button class="primary wide" data-send-down="${i}">Turn it down</button></div></div>`}</div>`;
}
function drawChanges(spot, rows, me) {
  spot.innerHTML = rows.map((w, i) => changeCard(w, i, me)).join("");
  const on = (name, f) => spot.querySelectorAll(`[data-${name}]`).forEach(b => b.onclick = () => f(+b.getAttribute(`data-${name}`)));
  on("agree", i => act("agree_change", rows[i].id));
  on("down", i => { if (sameName(rows[i].by, me)) return act("turn_down_change", rows[i].id); turn++; document.getElementById("down-" + i).hidden = false; });
  on("send-down", i => { const why = document.getElementById("why-down-" + i).value.trim(); return why ? act("turn_down_change", rows[i].id, {why}) : toast("Say why"); });
}
/* What waits and what is off now, where #second is on a page: all of it, or only what is about one thing. It is drawn after the page,
   which doesn't wait for Sigint. */
async function drawSecond(entity = "", waits = true) {
  const here = turn, v = await api("/api/second-person" + (entity ? "?entity=" + encodeURIComponent(entity) : "")).catch(e => ({errors: {sigint: e.message}}));
  const spot = document.getElementById("second");
  if (here !== turn || !spot) return;
  const wait = waits && v.waiting || [], weak = v.weakened || [];
  spot.innerHTML = (wait.length ? `<h2>Alarm changes that wait for a second person</h2><div id="changes"></div>` : "") +
    (weak.length ? `<h2>Important alarms that are off or looser</h2>${weak.map(weakCard).join("")}` : "") +
    (v.errors.sigint ? `<p class="err">Can't tell which important alarms are off: ${esc(v.errors.sigint)}</p>` : "");
  if (wait.length) { drawChanges(document.getElementById("changes"), wait, v.viewer); putTyped(); }
}

/* On the alarm's own page: its tag, what waits, and the fields that Sigint needs to weaken it. */
const HOURS_OFF = [1, 4, 8, 12, 24, 72, 168];
const hoursOf = x => { const m = /^(\d+(?:\.\d+)?)\s*(min|h|d)/i.exec(String(x || "")); return m ? m[1] * {m: 1 / 60, h: 1, d: 24}[m[2][0].toLowerCase()] : 24; };
function secondFields(g) {
  if (!g.second_person) return "";
  const most = hoursOf(g.longest);
  return `<div class="card"><p><b>It takes two people to turn this off or make it looser</b></p>${g.weakened ? tagLines(g.weakened) + backByItself(g.weakened) : ""}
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
