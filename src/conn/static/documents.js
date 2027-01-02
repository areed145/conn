/* What documents and records say about one thing (areed145/conn#303): a part of its page and of a case's, and #/paper/<version>/<page>/<thing>,
   one page of a drawing with the thing marked. Dossier reads them, and nothing here adds to what it says. Loaded before the page's own
   script, whose main, turn, api, esc and unfolded it uses. */
const FEW_LINES = 3;
const paperPage = (d, page, entity) => `#/paper/${encodeURIComponent(d.version)}/${page}/${encodeURIComponent(entity)}`;
const paperPages = d => [...new Set(d.says.filter(s => s.page && s.box).map(s => s.page))];
/* A drawing says little in words: where the thing is on it is what a person wants. Anything else is its own lines, the last of a table
   first, as that is where the newest are. */
function paper(d, entity) {
  const pages = paperPages(d), title = esc(d.title || d.says[0].cite), what = d.type ? `<span class="label">${esc(d.type)}</span>` : "";
  if (pages.length) return `<div class="card"><p>${what}<b>${title}</b></p><p class="meta">${pages.map(p => `<a href="${paperPage(d, p, entity)}">${pages.length > 1 ? `See it on page ${p}` : "See it there"}</a>`).join("")}</p></div>`;
  const lines = (d.says[0].kind === "row" ? [...d.says].reverse() : d.says).map(s => `<p class="said">${esc(s.text)}</p>`), key = "paper-" + d.id;
  const rest = lines.length - FEW_LINES;
  return `<div class="card"><p>${what}<b>${title}</b></p>${lines.slice(0, FEW_LINES).join("")}${rest > 0 ? `<details data-paper="${esc(key)}"${unfolded.has(key) ? " open" : ""}><summary>${rest} more</summary>${lines.slice(FEW_LINES).join("")}</details>` : ""}</div>`;
}
/* In the page's #papers-of. Apart from the page, which doesn't wait for it. Nothing where there is no Dossier or it has nothing. */
async function drawPapers(entity, short = false) {
  const here = turn, v = await api(`/api/thing/${encodeURIComponent(entity)}/documents`).catch(e => ({error: e.message}));
  const at = document.getElementById("papers-of");
  if (here !== turn || !at || at.innerHTML.includes("card piece")) return;  // moved on, or Dossier's own card has it already
  if (v.error) return void (at.innerHTML = `<p class="err">Can't get what documents say: ${esc(v.error)}</p>`);
  if (!v.documents || !v.documents.length) return;
  const shown = v.documents.flatMap(d => d.says).length, all = v.documents.map(d => paper(d, entity)).join("");
  const count = `${v.documents.length} document${v.documents.length === 1 ? "" : "s"}`, key = "papers " + entity;
  at.innerHTML = `<h2>In documents</h2>` + (short ? `<details class="card" data-paper="${esc(key)}"${unfolded.has(key) ? " open" : ""}><summary>${count} about ${esc(v.name || entity)}</summary>${all}</details>` : all) +
    (v.total > shown ? `<p class="note">These are the first ${shown} of ${v.total} places that name it. Dossier has them all.</p>` : "");
  at.querySelectorAll("[data-paper]").forEach(x => x.ontoggle = () => x.open ? unfolded.add(x.dataset.paper) : unfolded.delete(x.dataset.paper));
}
/* One page of a drawing. It stays as it is when the page is read again, so that a person keeps their place on it. */
let paperShown = null;
async function paperView(version, page, entity) {
  const drawn = document.getElementById("paper");
  if (drawn && drawn.dataset.of === location.hash) return;
  const here = turn, [v, picture] = await Promise.all([api(`/api/thing/${encodeURIComponent(entity)}/documents`),
    api(`/api/document-page/${encodeURIComponent(version)}/${encodeURIComponent(page)}`, {picture: true})]);
  if (here !== turn) return;
  if (paperShown) URL.revokeObjectURL(paperShown);
  paperShown = URL.createObjectURL(picture);
  const d = (v.documents || []).find(d => d.version === version), marks = (d ? d.says : []).filter(s => s.page === +page && s.box);
  const pct = x => (x * 100).toFixed(3) + "%";
  main.innerHTML = `<h1>${esc(d && d.title || "A document")}</h1><p class="meta"><a href="#/thing/${encodeURIComponent(entity)}">${esc(v.name || entity)}</a><span>page ${esc(page)}</span><span>${marks.length ? `named ${marks.length === 1 ? "once" : marks.length + " times"} here` : "no longer named here"}</span></p>
    <div class="actions"><button id="paper-size">Show the whole page</button></div>
    <div id="paper" data-of="${esc(location.hash)}"><div><img alt="Page ${esc(page)} of ${esc(d && d.title || "the document")}" src="${paperShown}">${marks.map(({box: [l, t, r, b], text}) =>
      `<i title="${esc(text)}" style="left:${pct(l)};top:${pct(t)};width:${pct(r - l)};height:${pct(b - t)}"></i>`).join("")}</div></div>`;
  const box = document.getElementById("paper"), first = box.querySelector("i"), size = document.getElementById("paper-size");
  const go = () => { if (first) box.scrollTo(first.offsetLeft - box.clientWidth / 2, first.offsetTop - box.clientHeight / 2); };
  box.querySelector("img").onload = go;
  size.onclick = () => { const whole = box.classList.toggle("whole"); size.textContent = whole ? "Show it up close" : "Show the whole page"; if (!whole) go(); };
}
