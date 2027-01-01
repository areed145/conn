/* Practice (areed145/relay#745): take a seat at a made-up site, work what goes wrong there, and see how it went beside the answer key.
   Loaded before the page's own script, whose main, api, esc, when and toast it uses. The site's simulator keeps all of it. What is
   picked stays over a redraw in `seats`, by site. */
const SURPRISE = "", seats = {};
let practicing = false;  // a start or a step is on its way, so the page's timer waits
let openResult = null;  // the one a person opened stays open
const practiceAt = (site, what) => `/api/practice/${encodeURIComponent(site)}/${what}`;
const choiceRow = (value, text, chosen) => `<option value="${esc(value)}"${value === chosen ? " selected" : ""}>${esc(text)}</option>`;

function seatForm(s) {
  const p = seats[s.site] ||= {role: s.seats[0].role, upset: SURPRISE};
  const seat = s.seats.find(x => x.role === p.role) || s.seats[0];
  return `<label class="label" for="seat-${esc(s.site)}">Your seat</label><select id="seat-${esc(s.site)}" data-seat="${esc(s.site)}">${s.seats.map(x => choiceRow(x.role, x.name, seat.role)).join("")}</select>
    <label class="label" for="upset-${esc(s.site)}">What goes wrong</label><select id="upset-${esc(s.site)}" data-upset="${esc(s.site)}">${choiceRow(SURPRISE, "Surprise me", p.upset)}${seat.upsets.map(u => choiceRow(u.name, u.title, p.upset)).join("")}</select>
    <div class="actions"><button class="primary wide" data-start="${esc(s.site)}">Take the seat</button></div>`;
}
function siteCard(s, seated) {
  const body = s.error ? `<p class="err">${esc(s.error)}</p>` : s.busy ? `<p class="meta">${esc(s.busy)}.</p>` : seated ? `<p class="meta">You are in a seat already.</p>` : seatForm(s);
  return `<div class="card"><p><b>${esc(s.label)}</b></p>${body}</div>`;
}
/* While it is on: nothing here says what is wrong. The cases do, as they would on any day. */
function seatCard(s) {
  const n = s.now, near = [...new Set(n.cases.flatMap(c => c.things))];
  const cases = n.cases.map(c => `<a class="case card" href="#/case/${encodeURIComponent(c.id)}"><b>${esc(c.title)}</b><span class="label">${c.state === "open" ? "open" : "closed"}</span></a>`).join("");
  const wait = n.surprise ? "Something goes wrong within 20 minutes. Your phone is paged when it is found" : "It goes wrong a few minutes after you took the seat. Your phone is paged when it is found";
  const names = [...near.map(t => ({id: t, name: "in your case"})), ...s.things.filter(t => !near.includes(t.id))];
  return `<h2>You are in a seat</h2><div class="card" id="seat"><p class="top"><b>${esc(n.seat)} at ${esc(s.label)}</b><span class="chip normal">exercise</span></p>
      <p class="meta"><span>${n.title ? esc(n.title) : "A surprise"}</span><span>since ${when(n.asked)}</span></p>
      <p>${n.left ? "You left the seat. The crew goes on with it, and how it went shows here once it is over." : n.cases.length ? "Answer your cases as you would on any day. How it went shows here once all is well." : wait + "."}</p></div>
    ${cases}
    ${n.left ? "" : `<div class="card"><p><b>Something you do on site</b></p><p class="meta">Nobody can see what you do by hand, so say it here. Commands are asked for from the case, as always.</p>
      <label class="label" for="by-hand">What</label><select id="by-hand">${s.by_hand.map(h => choiceRow(h.name, h.title, (seats.hand || {}).what)).join("")}</select>
      <label class="label" for="hand-thing">At what</label><input id="hand-thing" list="hand-things" data-typed="by hand at" autocapitalize="characters" autocomplete="off" placeholder="${esc(near[0] || (s.things.length ? "Such as " + s.things[0].id : ""))}">
      <datalist id="hand-things">${names.map(t => `<option value="${esc(t.id)}">${esc(t.name)}</option>`).join("")}</datalist>
      <div class="actions"><button class="wide" data-did="${esc(s.site)}">I did it</button></div>
      ${n.did.map(d => `<p class="meta"><span>${esc(d.what)}, ${esc(d.thing)}</span><span>${when(d.at)}</span></p>`).join("")}</div>
    <div class="actions"><button class="wide" data-leave="${esc(s.site)}">Leave the seat</button></div>`}`;
}
const went = ok => ok === null ? `<span class="label">nobody can tell</span>` : ok ? `<span class="q-good">✓</span>` : `<span class="q-bad">✗</span>`;
function resultCard(s, d) {
  const missed = d.steps.filter(x => x.done === false).length, crew = d.steps.filter(x => x.crew).length;
  return `<details class="card many" data-result="${esc(d.id)}"${openResult === d.id ? " open" : ""}><summary><b>${esc(d.title)}</b><span class="meta"><span>${esc(s.label)}</span><span>${when(d.at)}</span><span class="${d.passed ? "q-good" : "q-bad"}">${d.left ? "left early" : d.passed ? "all as it should be" : `${d.checks.filter(c => !c.ok).length} of ${d.checks.length} not as it should be`}</span></span></summary>
    <p>${esc(d.says)}. Your seat was ${esc(d.seat.toLowerCase())}.</p>
    <h2>Beside the answer key</h2>${d.checks.map(c => `<div class="val"><span>${went(c.ok)} ${esc(c.name)}<span class="label">${esc(c.said)}</span></span>${c.key ? `<span class="measured"><span class="label">answer key</span>${esc(c.key)}</span>` : ""}</div>`).join("")}
    ${d.steps.length ? `<h2>What the crew is taught to do</h2><p class="meta">${missed ? `${missed} ${missed === 1 ? "step was" : "steps were"} missed.` : "No step was missed."}${crew ? ` The crew did ${crew} of them, not you.` : ""} Another way can be right too: what counts is above.</p>${d.steps.map(x => `<div class="val"><span>${esc(x.what)}${x.by ? `<span class="label">for ${esc(x.by.toLowerCase())}</span>` : ""}</span>${x.crew ? '<span class="label">the crew did it</span>' : went(x.done)}</div>`).join("")}` : ""}
    <h2>What you did</h2>${d.yours.length ? `<ol class="timeline">${d.yours.map(y => `<li>${esc(y.what)}<span class="label">${when(y.at)}</span></li>`).join("")}</ol>` : `<p class="meta">Nothing that anybody saw.</p>`}
    ${d.cases.map(c => `<p><a href="#/case/${encodeURIComponent(c.id)}">${esc(c.title)}</a></p>`).join("")}
    <div class="actions"><button class="wide" data-again="${esc(d.id)}">Start the same one again</button></div></details>`;
}
async function practiceView() {
  const here = turn, v = await api("/api/practice");
  if (here !== turn) return;
  const seated = v.sites.filter(s => s.now), others = v.sites.filter(s => !s.now), done = v.sites.flatMap(s => (s.done || []).map(d => [s, d])).sort((a, b) => a[1].at < b[1].at ? 1 : -1);
  main.innerHTML = `<h1>Practice</h1><p class="meta">Something goes wrong at a made-up site, and you answer it. You are on call there until it is over, and your phone is paged for it as an exercise. Nothing real can change.</p>
    ${v.doubt ? `<div class="card"><p class="err">A page to you might not arrive: ${esc(v.doubt)}.</p><p><a href="#/reach">Change or test how you are reached</a></p></div>` : ""}
    ${seated.map(seatCard).join("")}
    ${others.length ? `<h2>${seated.length ? "Other sites" : "Take a seat"}</h2>${others.map(s => siteCard(s, seated.length)).join("")}` : v.sites.length ? "" : `<p class="note">There is no made-up site here to practice at.</p>`}
    ${done.length ? `<h2>How it went</h2>${done.map(([s, d]) => resultCard(s, d)).join("")}` : ""}`;
  const each = (name, on, f) => main.querySelectorAll(`[data-${name}]`).forEach(b => b[on] = () => f(b.dataset[name], b));
  const sends = async (path, body, said) => {
    const buttons = [...main.querySelectorAll("button")];
    buttons.forEach(b => b.disabled = true);
    practicing = true; turn++;
    try { await api(path, {method: "POST", body: JSON.stringify(body)}); toast(said); }
    catch (e) { toast(e.message, 8000); buttons.forEach(b => b.disabled = false); return false; }
    finally { practicing = false; }
    if (location.hash === "#/practice") await route();
    return true;
  };
  const TAKEN = "You are on call there. Keep your phone near";
  each("seat", "onchange", (site, b) => { seats[site] = {role: b.value, upset: SURPRISE}; route(); });
  each("upset", "onchange", (site, b) => { seats[site].upset = b.value; });
  each("start", "onclick", site => sends("/api/practice", {site, role: seats[site].role, upset: seats[site].upset || null}, TAKEN));
  each("again", "onclick", id => {
    const d = done.map(x => x[1]).find(x => x.id === id);
    sends("/api/practice", {site: done.find(x => x[1].id === id)[0].site, role: d.role, upset: d.name, seed: d.seed}, TAKEN);
  });
  each("leave", "onclick", site => confirm("Leave the seat? The crew goes on with what is open.") && sends(practiceAt(site, "leave"), {}, "You are off call there"));
  each("result", "ontoggle", (id, b) => { if (b.open) openResult = id; else if (openResult === id) openResult = null; });
  const what = document.getElementById("by-hand");
  if (what) what.onchange = () => { seats.hand = {what: what.value}; };
  each("did", "onclick", async site => {
    const input = document.getElementById("hand-thing"), thing = input.value.trim() || aboutNow(v, site);
    if (!thing) return toast("Say at what");
    if (await sends(practiceAt(site, "hand"), {what: what.value, thing}, "Done")) { keepTyped(location.hash, {}); if (input.isConnected) input.value = ""; else route(); }
  });
  putTyped();
}
/* What the first case is about, which the field shows until something else is typed. */
const aboutNow = (v, site) => (v.sites.find(s => s.site === site).now.cases[0] || {things: []}).things[0];
