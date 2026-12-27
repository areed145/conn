/* Living with a known fault (areed145/relay#54, areed145/relay#68): shelving an alarm for a while, putting a repair off to a date, and
   the list of both (#/aside). Loaded before the page's own script, whose main, api, act, esc, when, toast and putTyped it uses.
   Dispatch keeps all of it, brings it back by itself, and refuses what a site doesn't allow in its own words. */
const SHELVE_FOR = {1: "1 hour", 4: "4 hours", 8: "8 hours", 24: "24 hours"}, HOUR_MS = 3600e3;
const MORNING = "08:00";  // on the day a repair is due
const localDay = t => new Date(t - new Date(t).getTimezoneOffset() * 60e3).toISOString().slice(0, 10);
const eachLine = text => text.split("\n").map(x => x.trim()).filter(Boolean);

const limitList = rows => (rows || []).length ? `<p class="label">Until then</p><ul class="facts">${rows.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : "";
/* Why nobody is paged about a case now. An older Dispatch says nothing of it. */
function asideCard(c, away) {
  const a = c.state === "open" && c.aside;
  if (!a) return "";
  return `<div class="card" id="aside"><p><b>${a.kind === "deferred" ? "Repair put off" : "Shelved"} until ${when(a.until)}</b></p>
    <p class="said">${esc(a.reason)}<span class="label">${esc(a.by)} · ${when(a.since)}</span></p>${limitList(a.limits)}
    <p class="note">Nobody is paged about it until then. Then it comes back by itself. <a href="#/aside">All that is set aside</a></p>
    ${away ? "" : `<div class="actions"><button class="wide" id="resume">Take it up again now</button></div>`}</div>`;
}
const forHow = key => `<div class="picks" id="for-${key}">${Object.entries(SHELVE_FOR).map(([h, x]) => `<button type="button" data-hours="${h}" aria-pressed="false">${x}</button>`).join("")}</div>`;
const shelveForm = (key, about) => `<div id="${key}" hidden>${forHow(key)}
  <textarea id="why-${key}" data-typed="${esc(about)}" rows="2" maxlength="500" aria-label="Why it is shelved" placeholder="Why doesn't anybody need to hear of it?"></textarea>
  <div class="actions"><button class="primary wide" id="send-${key}">Shelve it</button></div></div>`;
/* The two ways to set an open case aside. A repair is put off only once somebody accepted that the fault is real. */
function asideForms(c, away) {
  if (c.state !== "open" || away || !("aside" in c)) return "";
  const a = c.aside, off = a && a.kind === "deferred", first = localDay(Date.now() + 24 * HOUR_MS), was = off ? a : {};
  return `<div class="actions">${off ? "" : `<button id="shelve"${c.triage === "pending" ? ` class="wide"` : ""}>${a ? "Shelve it for longer" : "Shelve its alarm"}</button>`}
      ${c.triage === "pending" ? "" : `<button id="defer"${off ? ` class="wide"` : ""}>${off ? "Change the date or the limits" : "Put the repair off"}</button>`}</div>
    ${off ? "" : shelveForm("shelving", "why shelved")}
    <div id="deferring" hidden><label class="label" for="due">Due on</label><input type="date" id="due" data-typed="due" min="${first}" value="${was.until ? localDay(Date.parse(was.until)) : ""}">
      <label class="label" for="why-deferring">Why it can't be done now</label><textarea id="why-deferring" data-typed="why deferred" rows="2" maxlength="500" placeholder="Such as: the part comes next week">${esc(was.reason)}</textarea>
      <label class="label" for="limits">What must or mustn't be done until then, one a line</label><textarea id="limits" data-typed="limits" rows="3" placeholder="Such as: check the room by hand every day">${esc((was.limits || []).join("\n"))}</textarea>
      <p class="note">Its alarm is out of service until ${MORNING} that day. Then its steps are late, and say so.</p>
      <div class="actions"><button class="primary wide" id="send-deferring">Put it off</button></div></div>`;
}
/* A form's times and reason. ``go`` gets both, once a person gave both. */
function wireShelve(key, go) {
  const box = document.getElementById(key), choices = box.querySelectorAll("[data-hours]"), why = document.getElementById("why-" + key);
  choices.forEach(b => b.onclick = () => choices.forEach(x => x.setAttribute("aria-pressed", x === b)));
  document.getElementById("send-" + key).onclick = () => {
    const chosen = box.querySelector('[aria-pressed="true"]');
    if (!chosen) return toast("Say for how long");
    if (!why.value.trim()) return toast("Say why");
    go(new Date(Date.now() + chosen.dataset.hours * HOUR_MS).toISOString(), why.value.trim());
  };
}
function wireAside(c) {
  const on = (id, f) => { const b = document.getElementById(id); if (b) b.onclick = f; };
  const open = (one, other) => () => { turn++;  // a redraw still on its way must not close it
    document.getElementById(one).hidden = false; const x = document.getElementById(other); if (x) x.hidden = true;
    document.getElementById(one).scrollIntoView({block: "nearest"}); };
  on("resume", () => act("resume_case", c.id));
  on("shelve", open("shelving", "deferring")); on("defer", open("deferring", "shelving"));
  if (document.getElementById("shelving")) wireShelve("shelving", (until, reason) => act("shelve_case", c.id, {until, reason}));
  on("send-deferring", () => {
    const val = id => document.getElementById(id).value.trim(), due = val("due") && new Date(val("due") + "T" + MORNING);
    if (!due || isNaN(due)) return toast("Say on which day it is due");
    if (!val("why-deferring")) return toast("Say why it can't be done now");
    act("defer_case", c.id, {due: due.toISOString(), reason: val("why-deferring"), limits: eachLine(val("limits"))});
  });
}

const wentOff = s => !s.times ? "It hasn't gone off since" : `Went off ${s.times === 1 ? "once" : s.times + " times"} since${s.on ? ", and is still on" : ""}`;
const toCase = (id, words) => id ? `<a href="#/case/${encodeURIComponent(id)}">${esc(words)}</a>` : esc(words);
function shelvedCard(s, i) {
  return `<div class="card"><p><b>${toCase(s.case_id, s.title)}</b></p>
    <p class="meta"><span>until ${when(s.until)}</span>${s.site ? `<span>${esc(s.site)}</span>` : ""}</p>
    <p class="said">${esc(s.reason)}<span class="label">${esc(s.by)} · ${when(s.at)}</span></p><p class="note">${wentOff(s)}.</p>
    <div class="actions"><button class="wide" data-return="${i}">Return it to service now</button></div></div>`;
}
function deferredCard(d) {
  return `<div class="card"><p><b>${toCase(d.case_id, d.title)}</b></p>
    <p class="meta"><span>due ${when(d.due)}</span>${d.site ? `<span>${esc(d.site)}</span>` : ""}</p>
    <p class="said">${esc(d.reason)}<span class="label">${esc(d.by)} · ${when(d.at)}</span></p>${limitList(d.limits)}
    ${(d.still_ring || []).length ? `<p class="note">Still rings: ${d.still_ring.map(esc).join(", ")}</p>` : ""}</div>`;
}
async function asideView() {
  const here = turn, v = await api("/api/aside");
  if (here !== turn) return;
  const shelved = (v.shelved || []).filter(s => !s.deferral_id), put = v.deferrals || [];
  main.innerHTML = `<h1>Shelved and put off</h1><p class="meta">Nobody is paged about these. Each comes back by itself.</p>
    ${v.shelved === null ? `<p class="err">This Dispatch is too old to set anything aside. Update it first.</p>` : ""}
    ${put.length ? `<h2>Repairs put off</h2>${put.map(deferredCard).join("")}` : ""}${shelved.length ? `<h2>Alarms shelved</h2>${shelved.map(shelvedCard).join("")}` : ""}
    ${v.shelved && !put.length && !shelved.length ? `<p class="note">Nothing is. Every alarm can ring.</p>` : ""}`;
  main.querySelectorAll("[data-return]").forEach(b => b.onclick = () => act("return_alarm", shelved[+b.dataset.return].id));
}

/* On an alarm's own page: shelve it, or see that it is and return it. ``x`` has the name Dispatch knows it by (``alarm``), the thing it
   is about and its site when they are known, and its ``title``. Drawn after the page, which doesn't wait for Dispatch. */
const covers = (s, x) => s.alarm === x.alarm && (s.entity == null || !x.entity || s.entity === x.entity) && (s.site == null || !x.site || s.site === x.site);
async function drawShelf(x) {
  const here = turn, spot = document.getElementById("shelf"), v = await api("/api/aside").catch(() => ({shelved: null}));
  if (here !== turn || !spot || !spot.isConnected || !v.shelved) return;  // moved on, or a Dispatch that can't
  const now = v.shelved.filter(s => covers(s, x)), mine = now.filter(s => !s.deferral_id);
  spot.innerHTML = now.map(s => `<div class="card"><p><b>${s.deferral_id ? "Out of service" : "Shelved"} until ${when(s.until)}</b></p>
      <p class="said">${esc(s.reason)}<span class="label">${esc(s.by)} · ${when(s.at)}</span></p><p class="note">${wentOff(s)}.${s.deferral_id ? ` Its ${toCase(s.case_id, "repair is put off")}.` : ""}</p>
      ${s.deferral_id ? "" : `<div class="actions"><button class="wide" data-return="${mine.indexOf(s)}">Return it to service now</button></div>`}</div>`).join("") +
    (now.length ? "" : `<div class="actions"><button class="wide" id="shelve">Shelve it for a while</button></div>${shelveForm("shelving", "why shelved")}`);
  spot.querySelectorAll("[data-return]").forEach(b => b.onclick = () => act("return_alarm", mine[+b.dataset.return].id));
  if (now.length) return;
  document.getElementById("shelve").onclick = () => { turn++; document.getElementById("shelving").hidden = false; };
  wireShelve("shelving", (until, reason) => act("shelve_alarm", x.alarm, {until, reason, title: x.title, entity: x.entity, site: x.site}));
  putTyped();
}
