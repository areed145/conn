/* The alarms a site came with (Sigint's site alarms), and the notes and cases that Dispatch's page rules and triggers make of
   events (its standing rules): what each says, and a person's change to it (areed145/conn#71). Loaded after alarms.js, whose
   words and fields it uses. A change is laid over the site's own by its owner, and taking it back is one tap. */
const wordy = name => roleSays(String(name || "").replace(/-/g, " "));

/* A site alarm as alarms.js reads one. */
function shapeOf(g, s = g.settings) {
  const kind = String(g.monitor).split(":")[0], {summary, ...set} = s;
  return kind === "silent" ? {silent_after: set.silent_after} : kind === "forecast" ? {forecast: set}
    : kind === "conditions" ? {conditions: g.conditions} : {limit: {...set, holds: g.holds}};
}
const saysSite = (g, s) => readable(() => saysWhen(shapeOf(g, s), g.unit), "Sigint has it, but this page can't read it");
const siteTitle = g => text(g.settings.summary) || [bare(g.name), g.role && roleSays(g.role).toLowerCase()].filter(Boolean).join(" ");

/* Which rules an alert of this alarm starts, as far as its own fields tell. Dispatch decides it when one comes. */
const fitsOne = (pattern, subject) => {
  const p = pattern.split("."), s = subject.split(".");
  return p.every((x, i) => x === ">" ? s.length > i : x === "*" ? s[i] !== undefined : x === s[i]) && (p[p.length - 1] === ">" || p.length === s.length);
};
function hearing(g, rules) {
  const said = {"data.class": g.class, "data.record": g.record, "data.asset": g.asset, "data.monitor": g.monitor, "data.priority": g.priority, site: g.site};
  const fits = when => Object.entries(when).every(([k, want]) => k in said && (Array.isArray(want) ? want.includes(said[k]) : want === said[k]));
  return rules.filter(r => r.match.some((m, i) => fitsOne(m, `sigint.${g.site || "site"}.alert.opened`) && fits(r.when[i] || {})));
}
const saysHearing = r => r.kind === "trigger" ? `Opens a case for ${r.person || r.to || "whoever its process says"}` : `${r.quiet ? "One quiet page to" : "Pages"} ${r.to || "whoever has the case"}`;
function saysHeard(g, v) {
  if (v.errors.dispatch) return "";
  const all = hearing(g, v.rules), on = all.filter(r => r.on);
  return on.length ? on.map(saysHearing).join(". ") : all.length ? "Nobody: what tells people about it is off" : "Kept, and nobody is told";
}
const chips = (...said) => said.filter(Boolean).map(x => `<span class="chip normal">${esc(x)}</span>`).join("");
const card = (to, title, meta, ...said) => `<a class="case card" href="#/${to}"><p><b>${esc(title)}</b></p><p class="meta">${meta.filter(Boolean).map(x => `<span>${esc(x)}</span>`).join("")}${chips(...said)}</p></a>`;
const watching = g => !g.on ? "off" : g.status === "paused" ? "paused" : g.status === "review" ? "not watching" : "";

function siteList(v) {
  const rows = [...v.site].sort((a, b) => siteTitle(a).localeCompare(siteTitle(b)));
  if (!rows.length) return v.errors.sigint ? "" : `<h2>Alarms the site came with</h2><p class="note">None.</p>`;
  return `<h2>Alarms the site came with</h2>` + rows.map(g => card("site-alarm/" + encodeURIComponent(g.id), siteTitle(g), [saysSite(g), g.on ? saysHeard(g, v) : ""], watching(g), g.on && g.change ? "changed" : "")).join("");
}
/* What its page says, with a gap for each thing that the event fills in. */
const saysTitle = r => { const x = text(r.title).replace(/\{[^{}]*\}/g, "…"); return /[^…\s]/.test(x) ? `“${x}”` : ""; };
function ruleList(v) {
  if (!v.rules.length) return "";
  return `<h2>Other notes and cases</h2><p class="meta">What people are told about anything that happens, not only alarms.</p>` +
    v.rules.map(r => card("rule/" + encodeURIComponent(r.id), wordy(r.name), [saysTitle(r), saysHearing(r)], r.on ? "" : "off", r.on && r.change ? "changed" : "")).join("");
}

/* What to send: what was changed before, with what the form says now. The owner leaves out what is as the site has it. */
function changeOf(row, now, seen) {
  const out = Object.fromEntries(Object.entries(row.change || {}).filter(([k, x]) => x != null && k !== "on"));
  for (const k in seen) if (String(now[k]) !== String(seen[k])) out[k] = now[k];
  return out;
}
/* The buttons under a form. ``what`` is the action's name: alarm or rule. */
function wire(what, row, seen, read) {
  const on = (id, f) => { const b = document.getElementById(id); if (b) b.onclick = f; }, here = location.hash;
  const go = async (button, action, fields, said) => {
    button.disabled = true;
    try {
      const got = await send(action, row.id, {version: row.version, ...fields});
      toast(got.pending ? "Saved. It counts from Sigint's next look" : said);
      if (location.hash === here) route();
    } catch (e) { toast(e.message); button.disabled = false; }
  };
  const formed = turnedOn => { const now = read(); return {change: {...changeOf(row, now, seen), on: turnedOn}}; };
  const tried = f => e => { try { f(e); } catch (err) { toast(err.message); } };
  on("save-change", tried(e => go(e.target, "change_" + what, formed(row.on), "Saved")));
  on("turn-on", tried(e => go(e.target, "change_" + what, {change: {...changeOf(row, seen, seen), on: true}}, "It's on")));
  on("restore", e => go(e.target, "restore_" + what, {}, "It's as the site has it"));
  let sure = false;
  on("turn-off", async e => {
    const b = e.target, off = {change: {...changeOf(row, seen, seen), on: false}};
    if (sure) return go(b, "change_" + what, off, "It's off");
    b.disabled = true;
    try {
      const mind = (await send("change_" + what, row.id, {version: row.version, ...off, dry_run: true})).warnings || [];
      const box = document.getElementById("mind");
      if (box) box.innerHTML = mind.map(x => `<p class="err">${esc(x.replace(/^./, c => c.toUpperCase()))}.</p>`).join("");
      sure = true; b.textContent = "Turn it off: nobody is told any more";
    } catch (err) { toast(err.message); }
    b.disabled = false;
  });
}
const buttons = (row, form) => `<div id="mind"></div><div class="actions">${form ? `<button class="${row.on ? "primary " : ""}wide" id="save-change">Save the change</button>` : ""}
  <button class="${row.on ? "" : "primary "}wide" id="${row.on ? "turn-off" : "turn-on"}">${row.on ? "Turn it off" : "Turn it on"}</button>
  ${row.change ? `<button class="wide" id="restore">Put it back as the site has it</button>` : ""}</div><p class="note"><a href="#/alarms">All alarms</a></p>`;
const saidCard = facts => `<div class="card">${facts.filter(([, x]) => text(x)).map(([k, x]) => `<p class="said"><span class="label">${k}</span>${esc(x)}</p>`).join("")}</div>`;
const changedBy = row => row.change ? `<span>changed ${when(row.at)}${row.by ? " by " + esc(row.by) : ""}</span>` : "";
const input = (id, value, more = "") => `<input id="set-${id}" value="${esc(value)}" ${more}>`;

async function everything() {
  const mine = turn, v = await api("/api/alarms");
  return mine === turn ? v : null;  // else the person has moved on
}
const gone = (what, v, owner) => { main.innerHTML = `<p class="err">${v.errors[owner] ? `${esc(what)} can't be read: ${esc(v.errors[owner])}` : `${esc(what)} isn't there any more.`}</p><p><a href="#/alarms">All alarms</a></p>`; };

async function siteAlarmView(id) {
  const v = await everything();
  if (!v) return;
  const g = v.site.find(x => x.id === id);
  if (!g) return gone("This alarm", v, "sigint");
  const s = g.settings, seen = {}, fields = [], has = k => k in s && k !== "summary";
  const add = (k, label, html) => { seen[k] = s[k]; fields.push(field(label, html)); };
  const unit = g.unit ? ` (${esc(g.unit)})` : "", number = `type="number" step="any" inputmode="text"`;
  if (!g.holds) {  // a door or a switch is open or not: there is no number to set
    if (has("low")) add("low", "Goes off below" + unit, input("low", s.low, number));
    if (has("high")) add("high", "Goes off above" + unit, input("high", s.high, number));
  }
  const choose = (k, times, now) => `<select id="set-${k}">${options(times, now)}</select>`;
  if (/^(limits|forecast):/.test(g.monitor)) { s.on_delay = s.on_delay || "0min"; add("on_delay", "Once it has been so for", choose("on_delay", TIMES, s.on_delay)); }
  const {"0min": _, ...some} = TIMES;
  if (has("silent_after")) add("silent_after", "No reading for", choose("silent_after", some, s.silent_after));
  if (has("horizon")) add("horizon", "Looks ahead", choose("horizon", some, s.horizon));
  add("summary", "What the page says", input("summary", s.summary || "", `maxlength="200"`) + (seen.low != null || seen.high != null ? `<p class="note">If it names a limit that you change, change it here too.</p>` : ""));
  main.innerHTML = `<h1>${esc(siteTitle(g))}</h1><p class="meta">${priority(g)}${chips(watching(g))}${changedBy(g)}</p>
    ${g.note ? `<div class="card"><p class="err">${esc(g.note)}</p></div>` : ""}${g.pending ? `<div class="card"><p>The change counts from Sigint's next look.</p></div>` : ""}
    ${saidCard([["Goes off when", saysSite(g)], ["As the site has it", g.change ? [saysSite(g, g.own), text(g.own.summary) && `“${g.own.summary}”`].filter(Boolean).join("\n") : ""], ["Watches", [bare(g.name), g.role].filter(Boolean).join(" · ")], ["Only in mode", (g.modes || []).join(", ")], ["Why it matters", g.consequence],
      ["What to do", g.response], ["Who hears", g.on ? saysHeard(g, v) : "Nobody: it is off"], ["Comes from", g.from ? `${g.from}'s setup` : "Sigint's assets file"]])}
    ${g.on && !v.errors.dispatch ? heardLinks(hearing(g, v.rules)) : ""}${errors(v.errors)}${fields.join("")}${buttons(g, true)}`;
  wire("alarm", g, seen, () => {
    const now = {};
    for (const k in seen) {
      const x = document.getElementById("set-" + k).value.trim();
      if ((k === "low" || k === "high") && (x === "" || !isFinite(+x))) throw new Error("Give the limit as a number.");
      now[k] = k === "low" || k === "high" ? +x : x;
    }
    return now;
  });
}
const heardLinks = rules => rules.length ? `<p class="note">Told through ${rules.map(r => `<a href="#/rule/${encodeURIComponent(r.id)}">${esc(wordy(r.name))}</a>`).join(", ")}</p>` : "";

/* The fields an event must have, as a person can read them. */
const saysFields = when => Object.entries(when).map(([k, x]) => `${k.replace(/^data\./, "")} is ${[].concat(x).join(" or ")}`).join("\n");

async function ruleView(id) {
  const v = await everything();
  if (!v) return;
  const r = v.rules.find(x => x.id === id);
  if (!r) return gone("This", v, "dispatch");
  const can = k => r.can.includes(k), seen = {}, fields = [];
  let roles = [];
  if (can("to")) try { roles = (await api("/api/hears" + (r.site ? "?site=" + encodeURIComponent(r.site) : ""))).roles; } catch (e) { v.errors.dispatch = e.message; }
  if (location.hash !== "#/rule/" + encodeURIComponent(id)) return;
  if (can("to")) {
    const held = Object.fromEntries(roles.map(x => [x.role, x.people.length ? `${x.role}, now ${x.people.join(", ")}` : `${x.role}, nobody at this hour`]));
    seen.to = r.to || "";
    fields.push(field("Who hears", `<select id="set-to">${options(held, r.to, r.to ? "" : "Whoever has the case")}</select>`));
  }
  if (can("quiet")) { seen.quiet = String(r.quiet); fields.push(field("How", `<select id="set-quiet"><option value="false" ${r.quiet ? "" : "selected"}>With a sound</option><option value="true" ${r.quiet ? "selected" : ""}>Without a sound</option></select>`)); }
  if (can("title")) { seen.title = r.title; fields.push(field("What the page says", input("title", r.title))); }
  if (can("message")) { seen.message = r.message; fields.push(field("Under it", input("message", r.message) + `<p class="note">What is in { } is filled in from the event.</p>`)); }
  const heard = v.site.filter(g => hearing(g, [r]).length);
  main.innerHTML = `<h1>${esc(wordy(r.name))}</h1><p class="meta">${chips(r.on ? "" : "off")}${changedBy(r)}</p>
    ${r.note ? `<div class="card"><p class="err">${esc(r.note.replace(/^./, c => c.toUpperCase()))}</p></div>` : ""}
    ${saidCard([["What it does", r.on ? saysHearing(r) : "Nothing: it is off"], ["When it hears", r.match.map((m, i) => [m, saysFields(r.when[i] || {})].filter(Boolean).join("\n")).join("\nor ")], ["How the case is worked", r.process ? wordy(r.process) : ""],
      ["As the site has it", r.change ? [saysHearing({...r, ...r.own}), text(r.own.title) && `“${r.own.title}”`].filter(Boolean).join("\n") : ""], ["Comes from", r.site ? `${r.site}'s setup` : "Dispatch's config file"]])}
    ${heard.length ? `<p class="note">${heard.length} of the alarms the site came with ${heard.length === 1 ? "tells" : "tell"} people through this${r.kind === "trigger" ? ", and so do the ones you made that open a case" : ""}.</p>` : ""}
    ${errors(v.errors)}${fields.join("")}${r.can.length ? buttons(r, fields.length > 0) : `<p class="note">A plug-in decides what this hears, so it can't be changed here.</p>`}`;
  wire("rule", r, seen, () => {
    const now = {};
    for (const k in seen) { const x = document.getElementById("set-" + k).value; now[k] = k === "quiet" ? x === "true" : k === "message" ? x : x.trim(); }
    if ("title" in now && !now.title) throw new Error("Say what the page says.");
    if ("to" in now && !now.to) delete now.to;
    return now;
  });
}
