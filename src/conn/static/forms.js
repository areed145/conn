/* A step's form, drawn from the JSON Schema that Dispatch keeps for it (areed145/conn#46). Loaded before the page's own script, whose
   esc it uses. Dispatch checks what comes back, so a field this can't draw takes JSON, and Dispatch says what doesn't fit. */
const fieldsOf = form => Object.entries((form || {}).properties || {}).map(([name, x]) => [name, x && typeof x === "object" ? x : {}]);
const asksFor = form => fieldsOf(form).length > 0;
const fieldType = x => x.enum ? "enum" : (Array.isArray(x.type) ? x.type.find(t => t !== "null") : x.type) || "string";

function stepForm(form) {
  const needed = (form || {}).required || [];
  return fieldsOf(form).map(([name, x], i) => {
    const id = `fill-${i}`, type = fieldType(x), label = x.title || name.replace(/[-_]+/g, " ").replace(/^./, c => c.toUpperCase());
    const now = x.default == null ? "" : type === "enum" ? String(x.enum.indexOf(x.default)) : typeof x.default === "object" ? JSON.stringify(x.default) : String(x.default);
    const pick = rows => `<select id="${id}"><option value=""></option>${rows.map(([v, says]) => `<option value="${esc(v)}" ${v === now ? "selected" : ""}>${esc(says)}</option>`).join("")}</select>`;
    const box = type === "enum" ? pick(x.enum.map((v, n) => [String(n), String(v)])) : type === "boolean" ? pick([["true", "Yes"], ["false", "No"]])
      : type === "number" || type === "integer" ? `<input id="${id}" inputmode="decimal" autocomplete="off" value="${esc(now)}">`
      : `<textarea id="${id}" rows="2" ${type === "string" ? "" : `placeholder="JSON"`}>${esc(now)}</textarea>`;
    return `<div class="field"><label class="label" for="${id}">${esc(label)}${needed.includes(name) ? "" : " (if there is something to say)"}</label>${box}${x.description ? `<span class="label">${esc(x.description)}</span>` : ""}</div>`;
  }).join("");
}
/* What was filled in, as the types the form names: {result}, or {missing} with the first field that has to be. */
function filledIn(form, el) {
  const result = {}, needed = (form || {}).required || [], rows = fieldsOf(form);
  for (let i = 0; i < rows.length; i++) {
    const [name, x] = rows[i], type = fieldType(x), text = el.querySelector(`#fill-${i}`).value.trim();
    if (!text) { if (needed.includes(name)) return {missing: x.title || name}; continue; }
    if (type === "enum") result[name] = x.enum[+text];
    else if (type === "string") result[name] = text;
    else try { result[name] = JSON.parse(text); } catch (e) { result[name] = text; }  // Dispatch says what it wanted
  }
  return {result};
}
