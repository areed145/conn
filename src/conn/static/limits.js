/* The limits that documents give, such as a trip setting on a drawing, beside Sigint's own (areed145/conn#272). #/document-limits
   lists them, and #/document-limits/<id> has the two answers: take it, or leave Sigint's as it is. Sigint does what is said and
   keeps it. Loaded before the page's own script, whose main, turn, api, act, esc, when and putTyped it uses, and after alarms.js. */
const LIMIT_ASKS = ["differs", "missing"];
const LIMIT_SAYS = {differs: "to answer", missing: "to answer", drafted: "a draft to finish", turned_down: "turned down", same: "the same"};
const limitValue = (x, unit) => `${+x}${unit ? " " + unit : ""}`;
const limitThing = r => bare(r.entity_name || r.entity);
const limitTitle = r => `${limitThing(r)}: ${r.reading} ${r.way === "low" ? "below" : "above"} ${limitValue(r.value, r.unit)}`;
const ownInUse = r => r.own.filter(o => o.stage !== "draft");
const ownPage = o => `#/${o.site_alarm ? "site-alarm" : "alarm"}/${encodeURIComponent(o.alarm)}`;
const OWN_STAGE = {off: ", which is off", trial: ", on trial", draft: ", a draft"};
const ownSays = r => ownInUse(r).length ? `Sigint has ${ownInUse(r).map(o => limitValue(o.value, o.unit || r.unit) + (OWN_STAGE[o.stage] || "")).join(" and ")}` : "Sigint has none";

const limitCard = r => `<a class="case card" href="#/document-limits/${encodeURIComponent(r.id)}"><p><b>${esc(limitTitle(r))}</b></p><p class="meta"><span>${esc(ownSays(r))}</span><span>${esc(r.cite)}</span>${LIMIT_ASKS.includes(r.state) ? "" : chips(LIMIT_SAYS[r.state])}</p></a>`;

async function documentLimitsView() {
  const mine = turn, v = await api("/api/document-limits");
  if (mine !== turn) return;
  const rows = v.items || [], ask = rows.filter(r => LIMIT_ASKS.includes(r.state)), rest = rows.filter(r => !LIMIT_ASKS.includes(r.state));
  main.innerHTML = `<h1>Limits in documents</h1><p class="meta">What drawings and other documents say a reading should stay above or below. None of them sets an alarm by itself.</p>
    ${v.items ? "" : `<p class="note">Sigint here has none to show: it is too old, or doesn't know where Dossier is.</p>`}
    ${ask.length ? `<h2>Not as Sigint has it</h2>${ask.map(limitCard).join("")}` : v.items ? `<p class="note">None waits for an answer.</p>` : ""}
    ${rest.length ? `<h2>The others</h2>${rest.map(limitCard).join("")}` : ""}<p class="note"><a href="#/alarms">All alarms</a></p>`;
}

/* The ways to take it: one for each alarm that Sigint has on that side, or a draft where it has none. A limit in another unit can't be. */
function limitAnswers(r) {
  if (r.state === "same") return "";
  const has = ownInUse(r).map((o, i) => `<button class="wide" data-own="${i}">Change ${esc(limitValue(o.value, o.unit))} to ${esc(limitValue(r.value, r.unit))}</button>`).join("");
  const take = r.note || r.state === "drafted" ? "" : has || `<button class="wide" id="take-limit">Draft an alarm at ${esc(limitValue(r.value, r.unit))}</button>`;
  return `<label class="label" for="why-limit">Why (kept with the answer)</label><textarea id="why-limit" data-typed="${esc("why about " + r.id)}" rows="2" maxlength="500" placeholder="Such as: the control system trips there, and we want to know sooner"></textarea>
    <div class="actions">${take}${r.state === "turned_down" ? "" : `<button class="wide" id="leave-limit">${ownInUse(r).length ? "Leave Sigint's as it is" : "No alarm needed"}</button>`}</div>
    ${take && !has ? `<p class="note">A draft watches nothing until somebody says what to do about it and turns it on.</p>` : ""}`;
}
function limitAnswer(a, r) {
  if (!a) return "";
  const old = a.value !== r.value ? `, when it said ${limitValue(a.value, a.unit)}` : "";
  return `${a.take ? "Taken" : "Turned down"}${a.by ? " by " + a.by : ""} ${when(a.at)}${old}${a.why ? `: ${a.why}` : ""}`;
}
async function documentLimitView(id) {
  const mine = turn, v = await api("/api/document-limits"), r = (v.items || []).find(x => x.id === id);
  if (mine !== turn) return;
  if (!r) { main.innerHTML = `<p class="err">No document says this any more.</p><p><a href="#/document-limits">All limits in documents</a></p>`; return; }
  const facts = [["The document says", `${r.called ? r.called + ", " : ""}${r.way === "low" ? "low" : "high"}, ${limitValue(r.value, r.unit)}`], ["Where", r.cite], ["Answer", limitAnswer(r.answer, r)]].filter(([, x]) => x);
  main.innerHTML = `<h1>${esc(limitTitle(r))}</h1><p class="meta">${chips(LIMIT_SAYS[r.state])}</p>
    <div class="card">${facts.map(([k, x]) => `<p class="said"><span class="label">${k}</span>${esc(x)}</p>`).join("")}
      <p class="said"><span class="label">Sigint has</span>${r.own.length ? r.own.map(o => `<a href="${ownPage(o)}">${esc(limitValue(o.value, o.unit))}</a>${OWN_STAGE[o.stage] || ""}`).join("<br>") : "None"}</p></div>
    ${r.note ? `<p class="note">${esc(r.note)}. So it can't be taken from here.</p>` : ""}${limitAnswers(r)}<p class="note"><a href="#/document-limits">All limits in documents</a></p>`;
  const say = (take, alarm) => () => act("answer_limit", r.id, {take, value: r.value, why: document.getElementById("why-limit").value.trim(), ...(alarm ? {alarm} : {})});
  const on = (sel, f) => { const b = document.getElementById(sel); if (b) b.onclick = f; }, has = ownInUse(r);
  main.querySelectorAll("[data-own]").forEach(b => b.onclick = say(true, has[+b.dataset.own].alarm));
  on("take-limit", say(true));
  on("leave-limit", say(false));
  putTyped();
}

/* On the Alarms page: how many wait. The page doesn't wait for it, and says nothing when there is nothing to say. */
async function sayLimits() {
  const at = document.getElementById("papers"), v = await api("/api/document-limits").catch(() => null);
  const n = (v && v.items || []).filter(r => LIMIT_ASKS.includes(r.state)).length;
  if (!at || !at.isConnected || !v || !v.items || !v.items.length) return;
  at.hidden = false;
  at.innerHTML = `<a href="#/document-limits">${n ? `${n} limit${n === 1 ? "" : "s"} in documents ${n === 1 ? "isn't" : "aren't"} as Sigint has ${n === 1 ? "it" : "them"}` : "Limits in documents"}</a>`;
}
