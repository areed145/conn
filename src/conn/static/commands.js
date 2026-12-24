/* Commands on the phone: what waits, what people have paused and what ran (#/commands), and one command (#/command/<id>), with
   Approve, Reject, Pause and Lift, and whether it worked. Helm decides about all of it, and its refusals are shown as they are. */
const STATES = {pending: "waiting for approval", blocked: "blocked", rejected: "rejected", cancelled: "withdrawn", expired: "expired",
  running: "running", succeeded: "ran", failed: "failed"};
const PROOF = {waiting: "Checking that it worked", confirmed: "It worked", unconfirmed: "Not seen to work"};
const called = c => esc(c.name || c.target);
const holdWords = h => `on hold by ${esc(h.by)}${h.reason ? `: ${esc(h.reason)}` : ""}`;
const holdScope = h => h.site ? `Everything at ${esc(h.site)} is ` : h.target ? "Everything to this thing is " : "This command is ";

function askWhy(key, words, needed, send) {  // a button that opens a box for why, and sends it at the second tap
  const box = document.getElementById("why-" + key), text = box.querySelector("textarea");
  document.getElementById(key).onclick = () => { box.hidden = false; text.focus(); };
  box.querySelector("button").onclick = () => {
    const why = text.value.trim();
    if (needed && !why) return toast(words);
    send(why);
  };
}
const whyBox = (key, hint, button, about = key) => `<div id="why-${key}" hidden><textarea rows="2" data-typed="${esc(about)}" aria-label="${esc(hint)}" placeholder="${esc(hint)}"></textarea>
  <div class="actions"><button class="primary wide">${esc(button)}</button></div></div>`;

function proof(c) {
  const p = c.confirmation;
  if (!p) return c.state === "succeeded" ? `<div class="card"><p>It was sent. Helm can't see whether it worked.</p></div>` : "";
  const e = p.expected || {}, want = `${esc(e.component || "value")} ${esc(e.value)}`;
  return `<div class="card" id="proof"><p${p.state === "unconfirmed" ? ` class="err"` : ""}><b>${PROOF[p.state] || esc(p.state)}</b></p>
    <p class="note">${p.state === "waiting" ? `Looking for ${want} until ${when(p.until)}.` : p.state === "confirmed" ? `${want}, seen ${when(p.at)}.`
      : `${esc(p.why || `Looked for ${e.component || "value"} ${e.value}.`)}`}</p></div>`;
}

async function commandView(id) {
  const here = turn, v = await api("/api/command/" + encodeURIComponent(id));
  if (here !== turn) return;
  const c = v.command, holds = c.holds || [], waits = c.state === "pending", mine = waits && c.owner === v.viewer;
  main.innerHTML = `<h1>${esc(v.name || c.target)}</h1>
    <p class="meta"><span class="chip">${esc(STATES[c.state] || c.state)}</span><span>${esc(c.action)}</span>${c.acts_on ? `<span>acts on ${esc(c.acts_on)}</span>` : ""}<span>asked by ${esc(c.requested_by)}${c.owner && c.owner !== c.requested_by ? `, now ${esc(c.owner)}'s` : ""}</span></p>
    ${proof(c)}
    ${(c.reasons || []).length && !waits ? `<div class="card">${c.reasons.map(r => `<p class="err">${esc(r)}</p>`).join("")}</div>` : ""}
    ${c.error ? `<p class="err">${esc(c.error)}</p>` : ""}
    ${holds.map((h, i) => `<div class="card"><p class="err">${holdScope(h)}${holdWords(h)}</p>
      <div class="actions"><button id="lift-${i}">Lift</button></div>${whyBox("lift-" + i, "Why is it safe to go on?", "Lift the hold", "lift " + h.id)}</div>`).join("")}
    ${c.reason ? `<div class="card"><p><span class="label">Why</span>${esc(c.reason)}</p></div>` : ""}
    ${waits ? `<div class="actions">${holds.length ? "" : `<button class="primary" id="approve">Approve</button>`}${mine ? `<button id="withdraw">Withdraw</button>` : `<button id="reject">Reject</button>`}
      ${c.holds ? `<button id="pause">Pause</button>` : ""}</div>
      ${mine ? "" : whyBox("reject", "Why shouldn't it run?", "Reject it")}${whyBox("pause", "Why? You can leave this empty", "Pause this command")}` : ""}
    ${values(v.state)}${timeline(v.timeline)}${errors(v.errors)}
    <p class="note">${esc(c.target)}</p>`;
  holds.forEach((h, i) => askWhy("lift-" + i, "Say why it is safe to go on", true, reason => act("lift_hold", h.id, {reason})));
  if (waits) {
    const yes = document.getElementById("approve");
    if (yes) yes.onclick = () => act("approve_command", c.id);
    if (mine) document.getElementById("withdraw").onclick = () => act("cancel_command", c.id);
    else askWhy("reject", "Say why it shouldn't run", true, note => act("reject_command", c.id, {note}));
    if (document.getElementById("pause")) askWhy("pause", "", false, reason => act("hold", c.id, {on: "command", reason}));
  }
  putTyped();
  if (c.state === "running" || (c.confirmation || {}).state === "waiting")
    setTimeout(() => { if (here === turn && !document.hidden && !typing()) route(); }, 2000);
}

async function commandsView() {
  const here = turn, v = await api("/api/commands");
  if (here !== turn) return;
  const row = c => `<a class="case card" href="#/command/${encodeURIComponent(c.id)}"><p><b>${called(c)}</b></p>
    <p class="meta"><span class="chip">${esc((c.confirmation || {}).state === "unconfirmed" ? "not seen to work" : STATES[c.state] || c.state)}</span><span>${esc(c.action)}</span><span>${esc(c.requested_by)}</span><span>${when(c.created)}</span></p>
    ${(c.holds || []).map(h => `<p class="err">${holdScope(h)}${holdWords(h)}</p>`).join("")}</a>`;
  const free = v.sites;  // also one on hold: each person's hold is their own
  main.innerHTML = `<h1>Commands</h1>
    ${v.holds.length ? `<h2>On hold</h2>` + v.holds.map((h, i) => `<div class="card"><p><b>${esc(h.what)}</b></p>
      <p class="meta"><span>${holdWords(h)}</span><span>${when(h.at)}</span></p>
      <div class="actions"><button id="lift-${i}">Lift</button></div>${whyBox("lift-" + i, "Why is it safe to go on?", "Lift the hold", "lift " + h.id)}</div>`).join("") : ""}
    <h2>Waiting for approval</h2>${v.waiting.map(row).join("") || `<p class="note">Nothing is waiting.</p>`}
    ${free.length ? `<h2>Stop everything</h2>${free.map((s, i) => `<div class="actions"><button class="wide" id="site-${i}">Pause everything at ${esc(s)}</button></div>
      ${whyBox("site-" + i, "Why? You can leave this empty", "Pause it", "pause " + s)}`).join("")}<p class="note">No command to anything there runs until an approver lifts it.</p>` : ""}
    ${v.recent.length ? `<h2>Before</h2>${v.recent.map(row).join("")}` : ""}
    ${errors(v.errors)}`;
  v.holds.forEach((h, i) => askWhy("lift-" + i, "Say why it is safe to go on", true, reason => act("lift_hold", h.id, {reason})));
  free.forEach((s, i) => askWhy("site-" + i, "", false, reason => act("hold", s, {on: "site", reason})));
  putTyped();
}

let hasHelm = null;  // whether this Conn reads one, asked once
async function commandsLink() {  // on the first page, only where there is a Helm
  try { hasHelm ??= (await api("/api/info")).neighbors.includes("helm"); } catch (e) { return; }
  const go = document.querySelector("main .pieces.go");
  if (hasHelm && go && !go.querySelector(`[href="#/commands"]`))
    go.children[1].insertAdjacentHTML("afterend", `<a href="#/commands"><span>Commands</span><span class="label">›</span></a>`);
}
