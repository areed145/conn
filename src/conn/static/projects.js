/* One project at a time (areed145/relay#456), on the phone and the web page: which there are, as GET /api/projects says, a name at the
   top that picks one, and what is open in another one that is real. The choice is one for all of Conn (areed145/conn#265): this browser
   keeps it, and the settings page has it too. Until a person picks one, it is this node's own. With one project there is nothing to
   pick. The page has api() and esc(). */
const EVERY = "*";
/* Where the browser keeps it: with what it keeps for the terminal console, which reads and writes the same (layout.py). */
const KEPT = "conn-console-kept";
function kept() {
  try { const got = JSON.parse(localStorage.getItem(KEPT)); return got && typeof got === "object" && !Array.isArray(got) ? got : {}; } catch { return {}; }
}
const keptProject = () => typeof kept().project === "string" ? kept().project : "";
function keepProject(name) {  // in plain letters: the console's start takes no others
  const text = JSON.stringify({...kept(), project: name}).replace(/[\u007f-\uffff]/g, c => "\\u" + c.charCodeAt(0).toString(16).padStart(4, "0"));
  try { localStorage.setItem(KEPT, text); } catch { /* a browser that keeps nothing: the choice is this page's */ }
}
const projects = {rows: [], here: keptProject()};
/* The lists that are of one project. A page about one thing, where a link lands, reads them whole: it can be of any. So does the one
   of who is out, where a reminder to check in lands, and nobody may be missing from it. */
const LISTS = /^\/api\/(overview|panels\/[^/?]+|commands|aside|second-person|visits|on-call|hierarchy|map|map\/moving|alarms|site-alarms|document-limits|processes|handovers|methods(\/[^/?]+)?)(\?|$)/;
const ONE_THING = /^#\/((case|command|thing|alarm|site-alarm|rule|piece|process|handover|make|lesson|document-limits|paper)\/.|out(\/|$))/;
function ofProject(path) {
  if (projects.rows.length < 2 || !projects.here || projects.here === EVERY || !LISTS.test(path) || ONE_THING.test(location.hash)) return path;
  return path + (path.includes("?") ? "&" : "?") + "project=" + encodeURIComponent(projects.here);
}
/* Those that have something open while another is shown. An exercise isn't one: nothing there is real. */
const openElsewhere = () => projects.here === EVERY ? [] : projects.rows.filter(p => p.name !== projects.here && p.open && !p.exercise);
/* What people call it, as Lattice has it. What Conn asks and keeps goes by the name, which doesn't change. */
const projectName = name => name === EVERY ? "all" : (projects.rows.find(p => p.name === name) || {}).label || name;
function projectLine() {
  if (projects.rows.length < 2) return "";
  const says = p => [projectName(p.name), p.exercise ? "exercise" : "", p.open ? `${p.open} open` : ""].filter(Boolean).join(" · ");
  const option = (name, text) => `<option value="${esc(name)}"${name === projects.here ? " selected" : ""}>${esc(text)}</option>`;
  const exercise = projects.rows.some(p => p.name === projects.here && p.exercise);
  return `<span class="shown${exercise ? " exercise" : ""}"><span>Project</span><b>${esc(projectName(projects.here))}</b>${exercise ? "<i>exercise</i>" : ""}<span aria-hidden="true">▾</span>` +
    `<select id="project" aria-label="Project">${projects.rows.map(p => option(p.name, says(p))).join("")}${option(EVERY, "all")}</select></span>` +
    openElsewhere().map(p => `<button data-project="${esc(p.name)}"><span class="${p.urgent ? "no" : "late"}">●</span> ${esc(projectName(p.name))}: ${p.open} ${p.open === 1 ? "case or alert is" : "cases or alerts are"} open</button>`).join("");
}
/* Read them again. When Conn can't say, those there were stay. */
async function readProjects() {
  const rows = await api("/api/projects").catch(() => []);
  if (rows.length) projects.rows = rows;
  if (rows.length && projects.here !== EVERY && !rows.some(p => p.name === projects.here)) projects.here = (rows.find(p => p.own) || rows[0]).name;
  drawProjects();
}
/* Before a page is drawn. What the first list waits for, to be of one project already; what a link opened never does. */
let projectsAsked = false;
function projectsFirst() {
  const asked = readProjects(), wait = !projectsAsked && !ONE_THING.test(location.hash);
  projectsAsked = true;
  return wait ? asked : null;
}
/* A site on a page, by what people call its project where that has no other site. A page that a link opened can be drawn before the
   projects are known, and says it once they are. */
const siteName = site => { const p = projects.rows.find(p => (p.sites || []).includes(site)); return p && p.sites.length === 1 ? p.label || p.name : site; };
const siteLabel = site => `<span data-site="${esc(site)}">${esc(siteName(site))}</span>`;
let drawnProjects = "";
function drawProjects() {
  document.querySelectorAll("[data-site]").forEach(x => { x.textContent = siteName(x.dataset.site); });
  const at = document.getElementById("projects"), line = projectLine();
  if (line === drawnProjects) return;  // a list that is open stays open
  drawnProjects = line; at.innerHTML = line; at.hidden = !line;
}
/* `again` reads the page's lists again, once another is picked. A page about one thing isn't of a project, so that one goes to the
   first page. Another tab, or the console, can pick one too: this page follows, unless `busy()` says that would lose what a person is
   writing. Its lists follow then when they are next read. */
let changeProject = () => {};
function pickProjects(again, busy = () => false) {
  const at = document.getElementById("projects");
  const pick = changeProject = name => {
    projects.here = name; keepProject(name); drawProjects();
    if (ONE_THING.test(location.hash)) location.hash = "#/"; else again();
  };
  const follow = () => {
    const name = keptProject();
    if (!name || name === projects.here || projects.rows.length && name !== EVERY && !projects.rows.some(p => p.name === name)) return;
    projects.here = name; drawProjects();
    if (!busy() && !ONE_THING.test(location.hash)) again();
  };
  at.addEventListener("change", e => pick(e.target.value));
  at.addEventListener("click", e => { const b = e.target.closest("[data-project]"); if (b) pick(b.dataset.project); });
  addEventListener("storage", e => { if (e.key === KEPT) follow(); });
  addEventListener("pageshow", e => { if (e.persisted) follow(); });  // back from the map, to a page as it was left
}
