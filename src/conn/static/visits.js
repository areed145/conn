/* Who is out at a place, as people said it (areed145/relay#577): the list with checking in and going out (#/out), and who is where a case
   is. Loaded before the page's own script, whose main, api, act, esc, when, toast and putTyped it uses. Dispatch keeps the visits, reminds
   whoever is due and opens a case for a check-in that was missed. Nobody is looked for: this is only what people said. */
const OUT_FOR = {1: "1 hour", 2: "2 hours", 4: "4 hours", 8: "8 hours"}, AN_HOUR = 3600e3;
const SAME_PERSON = (a, b) => !!a && !!b && a.toLowerCase() === b.toLowerCase();
const everySays = s => !s ? "" : s % 3600 === 0 ? (s === 3600 ? "every hour" : `every ${s / 3600} hours`) : `every ${Math.round(s / 60)} minutes`;
/* A visit's own buttons. Somebody else may have heard them on the radio, and says so in their place. */
function outActions(v, viewer) {
  const mine = SAME_PERSON(v.person, viewer);
  return `<div class="actions"><button class="primary${mine ? " wide" : ""}" data-heard="${esc(v.id)}">${mine ? "I'm all right" : "I heard from them"}</button>
    <button${mine ? ` class="wide"` : ""} data-out="${esc(v.id)}">${mine ? "I'm out of there" : "They are out"}</button></div>`;
}
function dueSays(v) {
  if (v.missed) return `<p class="err">Was to check in ${when(v.missed)}, and nobody has heard from them since ${when(v.heard)}.</p>`;
  if (v.late) return `<p class="err">Check-in was due ${when(v.due)}. Last heard ${when(v.heard)}.</p>`;
  return `<p class="note">Checks in by ${when(v.due)}. Last heard ${when(v.heard)}${SAME_PERSON(v.heard_by, v.person) ? "" : `, by ${esc(v.heard_by)}`}.</p>`;
}
function outCard(v, viewer) {
  return `<div class="card"><p><b>${v.exercise ? "Exercise: " : ""}${esc(v.person)}</b> at ${esc(v.place_name)}</p>
    <p class="meta"><span>until ${when(v.until)}</span><span>${esc(v.site)}</span>${v.case_id ? `<a href="#/case/${encodeURIComponent(v.case_id)}">The case about it</a>` : ""}</p>
    ${v.note ? `<p class="said">${esc(v.note)}</p>` : ""}${dueSays(v)}
    ${v.can_be_reminded === false && !v.missed ? `<p class="note">Nobody can remind them: nothing here says how to reach them.</p>` : ""}${outActions(v, viewer)}</div>`;
}
/* On a case: who said that they are there. An empty list never reads as if nobody is. */
function whoIsThere(t, c, viewer) {
  if (!t) return "";
  const rows = t.visits || [], ask = c.state === "open";
  if (!ask && !rows.length) return "";
  const where = v => v.because === "affected" ? `at ${esc(v.place_name)}, which this affects` : `at ${esc(v.place_name)}`;
  return `<div class="card" id="there"><p><b>${rows.length ? `${rows.length} ${rows.length === 1 ? "person" : "people"} said they are there` : "Nobody has said they are there"}</b></p>
    ${rows.map(v => `<p>${esc(v.person)}<span class="label">${where(v)}, until ${when(v.until)}</span></p>${dueSays(v)}${ask && v.case_id === c.id ? outActions(v, viewer) : ""}`).join("")}
    ${t.unsure ? `<p class="err">There may be others: ${esc(t.unsure)}.</p>` : `<p class="note">There can be others who didn't say so.</p>`}
    <p class="note"><a href="#/out">Everybody who is out</a></p></div>`;
}
/* The same in a line, over the case while it is answered. */
const thereLine = t => t && ((t.visits || []).length ? `<p class="err">There now, by what they said: ${t.visits.map(v => esc(v.person)).join(", ")}</p>`
  : t.unsure ? `<p class="err">Somebody may be there: ${esc(t.unsure)}.</p>` : "") || "";
function wireOut(box = main) {
  box.querySelectorAll("[data-heard]").forEach(b => b.onclick = () => act("check_in", b.dataset.heard));
  box.querySelectorAll("[data-out]").forEach(b => b.onclick = () => act("end_visit", b.dataset.out));
}
function goingForm(sites) {
  return `<div class="actions"><button class="wide" id="going">Somebody is going out</button></div>
    <div id="going-out" hidden><label class="label" for="who-goes">Who</label><input id="who-goes" data-typed="who goes" autocapitalize="off" autocomplete="off" placeholder="You, unless you name somebody else">
      ${sites.length > 1 ? `<label class="label" for="at-site">Site</label><select id="at-site">${sites.map(s => `<option>${esc(s.site)}</option>`).join("")}</select>` : ""}
      <label class="label" for="to-place">Where</label><input id="to-place" type="search" autocomplete="off" placeholder="Such as a building, a room or a pad"><div id="found-places"></div>
      <p class="label">For how long</p><div class="picks" id="out-for">${Object.entries(OUT_FOR).map(([h, x]) => `<button type="button" data-hours="${h}" aria-pressed="false">${x}</button>`).join("")}</div>
      <label class="label" for="out-note">What for, if you like</label><input id="out-note" data-typed="out for" maxlength="500" autocomplete="off">
      <p class="note" id="checks-in"></p>
      <div class="actions"><button class="primary wide" id="send-going">Going out</button></div></div>`;
}
function wireGoing(sites) {
  const by = id => document.getElementById(id), site = () => by("at-site") ? by("at-site").value : sites[0].site;
  let place = null, search = 0, wait;
  const rule = () => { const s = sites.find(x => x.site === site()), often = s && s.every ? String(s.every) : "";
    by("checks-in").textContent = often ? `They check in at least every ${often}, and are asked to when it is time. If nobody hears from them, somebody is sent for.` : "They say when they are out. If nobody hears from them by then, somebody is sent for."; };
  const show = async () => {
    const mine = ++search, text = by("to-place").value.trim(), found = by("found-places");
    if (text.length < 2) { found.innerHTML = ""; return; }
    let rows;
    try { rows = await api(`/api/visits/places?site=${encodeURIComponent(site())}&q=${encodeURIComponent(text)}`); }
    catch (e) { if (mine === search && found.isConnected) found.innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
    if (mine !== search || !found.isConnected) return;  // an older search that came back late
    found.innerHTML = rows.length ? rows.map((r, i) => `<button type="button" class="pick" data-i="${i}">${esc(r.name)}<span class="label">${esc(r.kind)}</span></button>`).join("") : `<p class="note">Nothing in Lattice is called that.</p>`;
    found.querySelectorAll("[data-i]").forEach(b => b.onclick = () => { place = rows[+b.dataset.i]; by("to-place").value = place.name; found.innerHTML = ""; });
  };
  by("going").onclick = () => { turn++; by("going-out").hidden = false; by("going").parentElement.hidden = true; };  // a redraw on its way must not close it
  by("to-place").oninput = () => { place = null; search++; clearTimeout(wait); wait = setTimeout(show, 250); };
  if (by("at-site")) by("at-site").onchange = () => { place = null; by("to-place").value = ""; by("found-places").innerHTML = ""; search++; rule(); };
  const choices = by("out-for").querySelectorAll("[data-hours]");
  choices.forEach(b => b.onclick = () => choices.forEach(x => x.setAttribute("aria-pressed", x === b)));
  by("send-going").onclick = () => {
    const chosen = by("out-for").querySelector('[aria-pressed="true"]'), person = by("who-goes").value.trim(), note = by("out-note").value.trim();
    if (!place) return toast("Pick the place from the list");
    if (!chosen) return toast("Say for how long");
    act("start_visit", place.id, {site: site(), until: new Date(Date.now() + chosen.dataset.hours * AN_HOUR).toISOString(), ...(person ? {person} : {}), ...(note ? {note} : {})});
  };
  rule(); putTyped();
  if (!by("going-out").hidden) by("going").parentElement.hidden = true;
}
async function outView() {
  const here = turn, v = await api("/api/visits");
  if (here !== turn) return;
  const rows = v.visits || [], sites = v.sites || [];
  main.innerHTML = `<h1>Who is out</h1>${v.sites === null ? `<p class="err">This Dispatch is too old to keep who is out. Update it first.</p>`
    : !sites.length && !rows.length ? `<p class="note">No site here keeps who is out. It is off until a site's setup turns it on.</p>`
    : `<p class="meta">Only what people said. Somebody can be out there and not on this list.</p>${rows.length ? rows.map(x => outCard(x, v.viewer)).join("") : `<p class="note">Nobody has said that they are out.</p>`}${sites.length ? goingForm(sites) : ""}`}`;
  wireOut();
  if (sites.length) wireGoing(sites);
}
/* On the first page, only where a site keeps visits, or somebody is still out. */
async function outLink() {
  const v = await api("/api/visits").catch(() => ({})), go = document.querySelector("main .pieces.go"), out = (v.visits || []).length;
  if (!((v.sites || []).length || out) || !go || go.querySelector(`[href="#/out"]`)) return;
  const late = v.visits.filter(x => x.late).length;
  go.querySelector(`[href="#/places"]`).insertAdjacentHTML("afterend", `<a href="#/out"><span>Who is out</span><span class="label">${late ? `<span class="no">${late} not heard from</span> ` : out ? out + " " : ""}›</span></a>`);
}
