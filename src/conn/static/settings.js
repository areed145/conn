/* Conn's settings (areed145/conn#265): the project all of Conn shows, and how pages reach a person. Loaded before the page's own script,
   whose main and esc it uses, and after projects.js, which keeps the choice. */
async function settingsView() {
  const row = (name, says, exercise) => `<button class="choice${name === projects.here ? " on" : ""}" role="radio" aria-checked="${name === projects.here}" data-choose="${esc(name)}">
    <span><b>${esc(projectName(name))}</b>${exercise ? ` <span class="chip normal">exercise</span>` : ""}<span class="label">${esc(says)}</span></span><span aria-hidden="true">${name === projects.here ? "✓" : ""}</span></button>`;
  const says = p => [(p.sites || []).join(", "), p.open ? `${p.open} open` : "nothing open"].filter(Boolean).join(" · ");
  main.innerHTML = `<h1>Settings</h1><h2 id="project-title">Project</h2>` + (projects.rows.length > 1
    ? `<p class="meta">What all of Conn shows in this browser: here, on the web page, on the map and in the terminal. It stays until you pick another.</p>
      <div class="card choices" role="radiogroup" aria-labelledby="project-title">${projects.rows.map(p => row(p.name, says(p), p.exercise)).join("")}${row(EVERY, "every project together")}</div>
      <p class="note">Whichever you pick, the top of the page says when something is open in another project that is real.</p>`
    : `<p class="note">${projects.rows.length ? `This Conn works one project, ${esc(projectName(projects.rows[0].name))}.` : "There is one project here, so there is nothing to pick."}</p>`) +
    `<h2>Pages</h2><nav class="card pieces go"><a href="#/reach"><span>How to reach me</span><span class="label">›</span></a></nav>`;
  const me = document.getElementById("me");
  if (!me.hidden) main.innerHTML += `<p class="note">Signed in as <b>${esc(document.getElementById("me-name").textContent)}</b></p>`;
  main.querySelectorAll("[data-choose]").forEach(b => b.onclick = () => changeProject(b.dataset.choose));
}
