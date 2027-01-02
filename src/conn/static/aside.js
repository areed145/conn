/* Living with a known fault (areed145/relay#54, areed145/relay#68): shelving an alarm for a while, putting a repair off to a date, and
   the list of both (#/aside). Loaded before the page's own script, whose main, api, act, esc, when, toast and putTyped it uses.
   Dispatch keeps all of it, brings it back by itself, and refuses what a site doesn't allow in its own words. */
const SHELVE_FOR = {1: "1 hour", 4: "4 hours", 8: "8 hours", 24: "24 hours"}, HOUR_MS = 3600e3;
const MORNING = "08:00";  // on the day a repair is due
const localDay = t => new Date(t - new Date(t).getTimezoneOffset() * 60e3).toISOString().slice(0, 10);
const eachLine = text => text.split("\n").map(x => x.trim()).filter(Boolean);

const byTwo = x => esc(x.by) + ((x.agreed_by || []).length ? `, agreed by ${x.agreed_by.map(esc).join(" and ")}` : "");  // an alarm that takes two people
const limitList = rows => (rows || []).length ? `<p class="label">Until then</p><ul class="facts">${rows.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : "";
const stillRing = d => d && (d.still_ring || []).length ? `<p class="note">Still rings when it goes off again: ${d.still_ring.map(esc).join(", ")}</p>` : "";
/* Why nobody is paged about a case now, and its repair that is put off when another alarm makes it ring all the same. An older Dispatch
   says nothing of either. */
function asideCard(c, away) {
  const d = c.state === "open" && c.deferral, a = c.state === "open" && c.aside || d && {...d, kind: "deferred", since: d.at, until: d.due};
  if (!a) return "";
  const note = c.aside ? `Nobody is paged about it until then${stillRing(d) ? ", except as below" : ""}. Then it comes back by itself.`
    : "Another alarm is on in this case, and nobody set that one aside. So it rings.";
  return `<div class="card" id="aside"><p><b>${a.kind === "deferred" ? "Repair put off" : "Shelved"} until ${when(a.until)}</b></p>
    <p class="said">${esc(a.reason)}<span class="label">${byTwo(a)} · ${when(a.since)}</span></p>${limitList(a.limits)}
    <p class="note">${note}</p>${stillRing(d)}<p class="note"><a href="#/aside">All that is set aside</a></p>
    ${away ? "" : `<div class="actions"><button class="wide" id="resume">Take it up again now</button></div>`}</div>`;
}
const forHow = key => `<div class="picks" id="for-${key}">${Object.entries(SHELVE_FOR).map(([h, x]) => `<button type="button" data-hours="${h}" aria-pressed="false">${x}</button>`).join("")}</div>`;
const shelveForm = (key, about) => `<div id="${key}" hidden>${forHow(key)}
  <textarea id="why-${key}" data-typed="${esc(about)}" rows="2" maxlength="500" aria-label="Why it is shelved" placeholder="Why doesn't anybody need to hear of it?"></textarea>
  <div class="actions"><button class="primary wide" id="send-${key}">Shelve it</button></div></div>`;
/* The two ways to set an open case aside. A repair is put off only once somebody accepted that the fault is real. */
function asideForms(c, away) {
  if (c.state !== "open" || away || !("aside" in c)) return "";
  const a = c.aside, off = c.deferral || a && a.kind === "deferred" && {...a, due: a.until}, first = localDay(Date.now() + 24 * HOUR_MS), was = off || {};
  return `<div class="actions">${off ? "" : `<button id="shelve"${c.triage === "pending" ? ` class="wide"` : ""}>${a ? "Shelve it for longer" : "Shelve its alarm"}</button>`}
      ${c.triage === "pending" ? "" : `<button id="defer"${off ? ` class="wide"` : ""}>${off ? "Change the date or the limits" : "Put the repair off"}</button>`}</div>
    ${off ? "" : shelveForm("shelving", "why shelved")}
    <div id="deferring" hidden><label class="label" for="due">Due on</label><input type="date" id="due" data-typed="due" min="${first}" value="${was.due ? localDay(Date.parse(was.due)) : ""}" data-was="${esc(was.due)}">
      <label class="label" for="why-deferring">Why it can't be done now</label><textarea id="why-deferring" data-typed="why deferred" rows="2" maxlength="500" placeholder="Such as: the part comes next week">${esc(was.reason)}</textarea>
      <label class="label" for="limits">What must or mustn't be done until then, one a line</label><textarea id="limits" data-typed="limits" rows="3" placeholder="Such as: check the room by hand every day">${esc((was.limits || []).join("\n"))}</textarea>
      <p class="note">Its alarm is out of service until that day${was.due ? "" : ` at ${MORNING}`}. Then its steps are late, and say so.</p>
      <div class="actions"><button class="primary wide" id="send-deferring">Put it off</button></div></div>`;
}
const stillOnFor = s => { const [n, unit] = s >= 7200 || s === 3600 ? [+(s / 3600).toFixed(1), "hour"] : [Math.max(1, Math.round(s / 60)), "minute"];
  return `${n} ${unit}${n === 1 ? "" : "s"}`; };
/* What finishing this step leaves on, since that closes the case (areed145/dispatch#153): said first, with what else a person can do. An
   older Dispatch says nothing of it. */
function stillOnForm(left) {
  if (!left) return "";
  return `<div class="card" id="still-on"><p class="err">Still on: ${left.alarms.map(a => esc(a.title)).join(", ")}</p>
    <p class="note">This closes the case. ${left.again_after_s ? `If it is still on ${stillOnFor(left.again_after_s)} from now, a new case opens and rings.` : "Nobody hears of it again."}</p>
    <div class="actions"><button class="wide" id="shelve-instead">Shelve its alarm instead</button></div>
    ${left.may_stay_closed && left.again_after_s ? `<label class="label" for="stays">Or close it for good: why does nobody need to hear of it?</label><textarea id="stays" data-typed="stays closed" rows="2" maxlength="500" placeholder="Leave empty to hear of it again"></textarea>` : ""}</div>`;
}
/* A case isn't over until what it took down is back (areed145/relay#578). An older Dispatch says nothing of it. */
const someOf = (names, shown = 3) => names.slice(0, shown).map(esc).join(", ") + (names.length > shown ? ` and ${names.length - shown} more` : "");
const BACK_SHOWN = 6;
function backCard(c, away) {
  const r = c.state === "open" && c.recovery;
  if (!r || !(r.of || r.waiting || r.trouble)) return "";
  const missing = r.missing || [], one = m => `<li>${esc(m.name || m.id)}<span class="label">${m.state === "silent" ? "silent" : "down"} since ${when(m.since)}</span></li>`;
  const list = rows => `<ul class="facts">${rows.map(one).join("")}</ul>`, more = missing.slice(BACK_SHOWN);
  const then = r.trouble ? `Can't tell now what is back: ${esc(r.trouble)}` : r.closes ? `It closes by itself ${when(r.closes)}, if everything stays back.`
    : missing.length && r.waiting ? "It stays open until they are back." : "";
  return `<div class="card" id="back">${r.of ? `<p><b>${r.back} of ${r.of} back</b></p>` : ""}${missing.length ? `<p class="label">Not yet</p>${list(missing.slice(0, BACK_SHOWN))}` : ""}
    ${more.length ? `<details><summary>${more.length} more</summary>${list(more)}</details>` : ""}${then ? `<p class="note">${then}</p>` : ""}
    ${missing.length && !away ? `<div class="actions"><button class="wide" id="anyway">Close it without them</button></div><div id="closing" hidden>
      <textarea id="why-anyway" data-typed="why closed anyway" rows="2" maxlength="500" aria-label="Why it closes now" placeholder="Why doesn't it need to wait for them?"></textarea>
      <div class="actions"><button class="primary wide" id="send-anyway">Close the case</button></div></div>` : ""}</div>`;
}
/* On the last step: its end leaves the case open for these, unless a person says why not. */
const notBackForm = names => !(names || []).length ? "" : `<div class="card" id="not-back"><p class="err">Not back yet: ${someOf(names)}</p>
    <p class="note">The case stays open until they are, and then closes by itself.</p>
    <label class="label" for="anyway-done">Or close it now: why doesn't it need to wait?</label><textarea id="anyway-done" data-typed="closes anyway" rows="2" maxlength="500" placeholder="Leave empty to wait for them"></textarea></div>`;
/* How a case hangs together with one that was closed while its alarm was still on. */
function closedWithItOn(c) {
  const link = (id, words) => `<a href="#/case/${encodeURIComponent(id)}">${words}</a>`, stays = c.stay_closed, says = [
    c.again_of && `Its alarm was still on after ${link(c.again_of, "an earlier case")} was closed.`,
    c.again_as ? `Its alarm was still on, so ${link(c.again_as, "a new case")} opened.` : c.opens_again && `Closed with its alarm on. If it still is, a case opens again ${when(c.opens_again)}.`,
    stays && `${esc(stays.by)} closed it for good with its alarm on: ${esc(stays.reason)}`,
    c.close_anyway && `${esc(c.close_anyway.by)} closed it before ${someOf(c.close_anyway.missing.map(m => m.name || m.id))} ${c.close_anyway.missing.length === 1 ? "was" : "were"} back: ${esc(c.close_anyway.reason)}`].filter(Boolean);
  return says.length ? `<div class="card" id="closed-on">${says.map(x => `<p>${x}</p>`).join("")}</div>` : "";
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
function wireAside(c, me) {
  const on = (id, f) => { const b = document.getElementById(id); if (b) b.onclick = f; };
  const open = (one, other) => () => { turn++;  // a redraw still on its way must not close it
    document.getElementById(one).hidden = false; const x = document.getElementById(other); if (x) x.hidden = true;
    document.getElementById(one).scrollIntoView({block: "nearest"}); };
  const a = c.aside;
  const back = document.getElementById("resume");
  if (back) endsIt(back, a || c.deferral || {}, me, also => a && a.kind === "shelved" && !a.case_id ? act("return_alarm", a.id, also) : act("resume_case", c.id, also));  // shelved on its own page
  on("shelve", open("shelving", "deferring")); on("defer", open("deferring", "shelving"));
  on("anyway", open("closing"));
  on("send-anyway", () => { const why = document.getElementById("why-anyway").value.trim(); return why ? act("close_anyway", c.id, {reason: why}) : toast("Say why"); });
  const instead = document.getElementById("shelve-instead"), shelve = document.getElementById("shelve");
  if (instead && !shelve) instead.parentElement.remove();  // its repair is put off already
  on("shelve-instead", () => shelve.click());
  if (document.getElementById("shelving")) wireShelve("shelving", (until, reason) => act("shelve_case", c.id, {until, reason}));
  on("send-deferring", () => {
    const val = id => document.getElementById(id).value.trim(), had = Date.parse(document.getElementById("due").dataset.was);
    const due = val("due") && (had && localDay(had) === val("due") ? new Date(had) : new Date(val("due") + "T" + MORNING));  // the same day keeps its time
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
    <p class="said">${esc(s.reason)}<span class="label">${byTwo(s)} · ${when(s.at)}</span></p><p class="note">${wentOff(s)}.</p>
    <div class="actions"><button class="wide" data-return="${i}">Return it to service now</button></div></div>`;
}
function deferredCard(d) {
  return `<div class="card"><p><b>${toCase(d.case_id, d.title)}</b></p>
    <p class="meta"><span>due ${when(d.due)}</span>${d.site ? `<span>${esc(d.site)}</span>` : ""}</p>
    <p class="said">${esc(d.reason)}<span class="label">${byTwo(d)} · ${when(d.at)}</span></p>${limitList(d.limits)}
    ${stillRing(d)}</div>`;
}
async function asideView() {
  const here = turn, v = await api("/api/aside");
  if (here !== turn) return;
  const shelved = (v.shelved || []).filter(s => !s.deferral_id), put = v.deferrals || [];
  main.innerHTML = `<h1>Shelved and put off</h1>${put.length || shelved.length ? `<p class="meta">Nobody is paged about these, unless one says that it still rings. Each comes back by itself.</p>` : ""}
    ${v.shelved === null ? `<p class="err">This Dispatch is too old to set anything aside. Update it first.</p>` : ""}
    ${put.length ? `<h2>Repairs put off</h2>${put.map(deferredCard).join("")}` : ""}${shelved.length ? `<h2>Alarms shelved</h2>${shelved.map(shelvedCard).join("")}` : ""}
    ${v.shelved && !put.length && !shelved.length ? `<p class="note">Nothing is. Every alarm can ring.</p>` : ""}<div id="second"></div>`;
  drawSecond("", false);
  main.querySelectorAll("[data-return]").forEach(b => { const s = shelved[+b.dataset.return]; endsIt(b, s, v.viewer, also => act("return_alarm", s.id, also)); });
}

/* On an alarm's own page: shelve it, or see that it is and return it. ``x`` has the name Dispatch knows it by (``alarm``), the site its thing is
   at, its ``title``, and the thing it watches when that is one (``about``), and whether the name is that of the same alarm on other things too (``shared``). It is drawn after the page, which doesn't wait for Dispatch. */
const covers = (s, x) => s.alarm === x.alarm && (s.entity == null || !x.about || s.entity === x.about);
/* What is shelved for one thing or at another site only, on an alarm that may be about more. ``home`` is Conn's own site. */
const partOnly = (s, x, home) => s.entity != null && s.entity !== x.about || s.site != null && s.site !== home;
/* "Batteries are ordered, tell me on Friday", of an alarm that has no case. */
const putOffForm = () => `<div id="putting-off" hidden><label class="label" for="off-until">Until</label><input type="date" id="off-until" data-typed="put off until" min="${localDay(Date.now() + 24 * HOUR_MS)}">
  <textarea id="why-off" data-typed="why put off" rows="2" maxlength="500" aria-label="Why it can wait" placeholder="Why can it wait? Such as: batteries are ordered"></textarea>
  <p class="note">Nobody hears of this alarm until ${MORNING} that day. Then you are reminded. It stops nothing else.</p>
  <div class="actions"><button class="primary wide" id="send-off">Put it off</button></div></div>`;
async function drawShelf(x) {
  const here = turn, spot = document.getElementById("shelf"), v = await api("/api/aside").catch(e => ({error: e.message}));
  if (here !== turn || !spot || !spot.isConnected) return;  // moved on
  if (v.error) return void (spot.innerHTML = `<p class="err">Can't tell whether it is shelved: ${esc(v.error)}</p>`);
  if (!v.shelved) return;  // a Dispatch that can't
  const now = v.shelved.filter(s => covers(s, x)), mine = now.filter(s => !s.deferral_id), part = s => partOnly(s, x, v.site), whole = now.some(s => !part(s));
  // which Dispatch works an alarm about a thing at another site is that site's to know: only its case says so
  const far = x.site && v.site && x.site !== v.site;
  spot.innerHTML = now.map(s => `<div class="card"><p><b>${s.deferral_id ? "Out of service" : "Shelved"} until ${when(s.until)}${s.site ? " at " + esc(s.site) : ""}${part(s) ? ", for one of its cases only" : ""}</b></p>
      <p class="said">${esc(s.reason)}<span class="label">${byTwo(s)} · ${when(s.at)}</span></p><p class="note">${wentOff(s)}.${s.case_id ? ` It is about ${toCase(s.case_id, "this case")}.` : ""}${part(s) ? " It still rings for anything else." : ""}</p>
      ${s.deferral_id ? "" : `<div class="actions"><button class="wide" data-return="${mine.indexOf(s)}">Return it to service now</button></div>`}</div>`).join("") +
    (whole ? "" : far ? `<p class="note">To shelve it, open one of its cases: it is about ${esc(x.site)}.</p>` : `<div class="actions"><button class="${x.about ? "" : "wide"}" id="shelve">Shelve it for a while</button>${x.about ? `<button id="put-off">Put it off until a day</button>` : ""}</div>${shelveForm("shelving", "why shelved")}${x.about ? putOffForm() : ""}`);
  spot.querySelectorAll("[data-return]").forEach(b => { const s = mine[+b.dataset.return]; endsIt(b, s, v.viewer, also => act("return_alarm", s.id, also)); });
  if (whole || far) return;
  const open = (one, other) => () => { turn++; document.getElementById(one).hidden = false; const o = document.getElementById(other); if (o) o.hidden = true; };
  const only = x.shared ? {entity: x.about, ...(x.site ? {site: x.site} : {})} : {};
  document.getElementById("shelve").onclick = open("shelving", "putting-off");
  wireShelve("shelving", (until, reason) => act("shelve_alarm", x.alarm, {until, reason, title: x.title, ...only}));
  if (x.about) {
    document.getElementById("put-off").onclick = open("putting-off", "shelving");
    document.getElementById("send-off").onclick = () => {
      const day = document.getElementById("off-until").value, reason = document.getElementById("why-off").value.trim();
      if (!day) return toast("Say until which day");
      if (!reason) return toast("Say why it can wait");
      act("shelve_alarm", x.alarm, {until: new Date(day + "T" + MORNING).toISOString(), reason, title: x.title, ...only, entity: x.about, put_off: true, ...(x.thing ? {entity_name: x.thing} : {})});
    };
  }
  putTyped();
}
