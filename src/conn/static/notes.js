/* Notes and reminders (areed145/relay#580): writing one on a case, a thing or the shift, and the list of your own (#/notes). Loaded before the
   page's own script, whose main, api, act, esc, when, toast and putTyped it uses. Dispatch keeps them and reminds. */
const REMIND_IN = {"20m": "20 min", "1h": "1 hour", tomorrow: "Tomorrow"};  // that is at nine
const remindPicks = key => `<div class="picks" id="in-${key}">${Object.entries(REMIND_IN).map(([v, x]) => `<button type="button" data-in="${v}" aria-pressed="false">${x}</button>`).join("")}</div>
  <label class="label" for="at-${key}">Or at</label><input type="datetime-local" id="at-${key}">`;
const noteForm = (about, open) => `<div id="to-note"${open ? " hidden" : ""}><div class="actions"><button class="wide" id="write-note">Write a note</button></div></div>
  <div id="noting"${open ? "" : " hidden"}><textarea id="note-text" data-typed="note" rows="3" maxlength="1000" aria-label="A note ${esc(about)}" placeholder="What did you notice?"></textarea>
    <p class="label">Remind me, if I want, in</p>${remindPicks("note")}
    <div class="actions"><button class="primary wide" id="keep-note">Keep it</button></div></div>`;
/* The time a person picked, if any: the last thing they touched counts. */
function wirePicks(key) {
  const picks = document.getElementById("in-" + key).querySelectorAll("[data-in]"), at = document.getElementById("at-" + key);
  picks.forEach(b => b.onclick = () => { at.value = ""; const on = b.getAttribute("aria-pressed") !== "true"; picks.forEach(x => x.setAttribute("aria-pressed", on && x === b)); });
  at.oninput = () => picks.forEach(x => x.setAttribute("aria-pressed", false));
  return () => {
    const chosen = [...picks].find(x => x.getAttribute("aria-pressed") === "true");
    if (chosen) return chosen.dataset.in;
    if (!at.value) return null;
    const then = new Date(at.value);  // on this phone's clock, which needn't be the site's
    return then.toISOString();
  };
}
function wireNoteForm(caseId, thing = {}) {
  const form = document.getElementById("noting"), write = document.getElementById("write-note");
  if (!form) return;
  const when = wirePicks("note"), text = document.getElementById("note-text");
  write.onclick = () => { turn++;  // a redraw still on its way must not close it
    form.hidden = false; document.getElementById("to-note").hidden = true; text.focus(); };
  document.getElementById("keep-note").onclick = () => {
    if (!text.value.trim()) return toast("Write something first");
    if (location.hash.endsWith("/note")) {  // so that it is closed again, and what was typed is still there if it is refused
      const was = location.hash, page = was.slice(0, -5), typed = typedAt(was);
      keepTyped(was, {}); keepTyped(page, typed); history.replaceState(null, "", page);
    }
    act("write_note", caseId, {text: text.value.trim(), remind: when(), ...thing});
  };
}
const reminds = (n, whose) => n.done ? `done ${when(n.done)}` : n.remind && !n.reminded ? `reminds ${whose && n.holder ? esc(n.holder) + " " : ""}${when(n.remind)}` : n.reminded ? `reminded ${when(n.reminded)}` : "";
const noteLine = n => `<div><span${n.done ? ` class="label"` : ""}>${esc(n.text)}<span class="label">${[esc(n.by), when(n.at), reminds(n, true), esc(n.case_title || n.entity_name || n.entity)].filter(Boolean).join(" · ")}</span></span></div>`;
/* What people noted on a case. An older Dispatch says nothing of it, and nobody can write one there. */
function caseNotes(c, away) {
  if (!c.notes) return "";
  const list = c.notes.length ? `<div class="card alerts">${c.notes.map(noteLine).join("")}</div>` : "";
  return (list ? `<h2>Notes</h2>${list}` : "") + (away || c.state !== "open" ? "" : noteForm("on this case"));
}
const noteCard = (n, i) => `<div class="card"><p class="said">${esc(n.text)}</p><p class="meta"><span>${esc(n.by)} · ${when(n.at)}</span>${reminds(n) ? `<span>${reminds(n)}</span>` : ""}</p>
  ${n.case_id ? `<p class="note">On <a href="#/case/${encodeURIComponent(n.case_id)}">${esc(n.case_title)}</a></p>` : n.entity ? `<p class="note">On <a href="#/thing/${encodeURIComponent(n.entity)}">${esc(n.entity_name || n.entity)}</a></p>` : ""}
  <div class="actions"><button data-done="${i}">Done</button><button data-again="${i}">Remind me</button></div>
  <div id="again-${i}" hidden>${remindPicks(i)}<div class="actions"><button class="primary wide" data-send="${i}">Remind me then</button></div></div></div>`;
/* The two buttons of each note in `notes`, drawn with noteCard inside `box`. */
function wireNotes(box, notes) {
  const on = (what, f) => box.querySelectorAll(`[data-${what}]`).forEach(b => b.onclick = () => f(+b.dataset[what]));
  on("done", i => act("finish_note", notes[i].id));
  on("again", i => { turn++; document.getElementById("again-" + i).hidden = false; });
  const picked = notes.map((_, i) => wirePicks(i));
  on("send", i => { const remind = picked[i](); return remind ? act("remind_note", notes[i].id, {remind}) : toast("Say when"); });
}
/* What people noted about one thing, and writing one, in the page's #notes-of: it needs no case. Nothing where notes aren't kept. */
async function drawNotes(entity, name, open = false) {
  const here = turn, spot = document.getElementById("notes-of"), v = await api("/api/notes?entity=" + encodeURIComponent(entity)).catch(e => ({error: e.message}));
  if (here !== turn || !spot || !spot.isConnected) return;  // moved on
  if (v.error) return void (spot.innerHTML = open ? `<p class="err">Can't get the notes: ${esc(v.error)}</p>` : "");
  if (!v.notes) return;
  spot.innerHTML = ownedCard("Notes", "dispatch", `${v.notes.map(noteCard).join("")}${noteForm("on " + (name || "it"), open)}<p class="note">A note holds nothing and silences nothing. It reminds you if you say when.</p>`);
  wireNoteForm(null, {entity, ...(name ? {entity_name: name} : {})});
  wireNotes(spot, v.notes);
  putTyped();
  if (open) document.getElementById("note-text").scrollIntoView({block: "center"});
}
async function notesView() {
  const here = turn, v = await api("/api/notes");
  if (here !== turn) return;
  main.innerHTML = `<h1>Notes and reminders</h1>` + (v.notes === null ? `<p class="err">This Dispatch is too old to keep notes. Update it first.</p>`
    : `<p class="meta">Yours until they are done, or until the next person accepts your shift.</p>${noteForm("on the shift", !v.notes.length)}${v.notes.map(noteCard).join("")}`);
  wireNoteForm(null);
  wireNotes(main, v.notes || []);
  putTyped();
}
