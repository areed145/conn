/* The cards about one thing, each from the piece that owns what it says (GET /api/cards), all drawn here in one way. Nothing here
   knows what is on them: a piece says how soon a person needs a card (its rank), and a page has a place for each rank. A part that Conn draws
   of its own gives way to the card that says the same, which data-until names, the first in its place, and piece:* is any of its
   cards. Where a person does something on Conn's own part, data-own names the card that it stands for, which is left out. Loaded before the
   page's own script, whose turn, api, esc, when and unfolded it uses. */
const FEW_ROWS = {act: 5, know: 5, reference: 4};
const CARD_PAGES = {entity: "thing", case: "case", command: "command"};  // the kinds that have a page here
/* A long list on which its piece has judged nothing to be wrong waits until after the readings, in the place "list". */
const isList = c => c.rank === "act" && Math.max(c.total || 0, c.rows.length) > FEW_ROWS.act + 1 && !c.rows.some(r => r.tone === "bad" || r.tone === "warning");
const placeOf = c => isList(c) && document.querySelectorAll('[data-cards="list"]').length ? "list" : c.rank;
const pieceName = p => p.charAt(0).toUpperCase() + p.slice(1);
function cardLink({kind, id}, of) {  // the page of a drawing, as <version>/<page>, opens with the thing marked on it
  if (kind === "page") return "#/paper/" + [...id.split("/"), of].map(encodeURIComponent).join("/");
  return CARD_PAGES[kind] ? `#/${CARD_PAGES[kind]}/${encodeURIComponent(id)}` : "";
}
function cardRow(r, i, rows, of) {  // a label that the row above has too isn't said again
  const page = r.to && cardLink(r.to, of), under = [r.note && esc(r.note), r.at && when(r.at)].filter(Boolean).join(" · ");
  const text = page ? `<a href="${esc(page)}">${esc(r.text)}</a>` : esc(r.text);
  return `<div class="row${r.tone ? ` is-${esc(r.tone)}` : ""}">${r.label && r.label !== (rows[i - 1] || {}).label ? `<span class="label">${esc(r.label)}</span>` : ""}<span>${text}</span>${under ? `<span class="label">${under}</span>` : ""}</div>`;
}
/* A card that Conn draws itself, because a person does something on it: it says too whose it is. */
const ownedCard = (title, piece, body) => `<section class="card piece"><div class="head"><h2>${esc(title)}</h2><span>${esc(pieceName(piece))}</span></div>${body}</section>`;
function pieceCard(c, of) {
  const key = `card ${of} ${c.piece} ${c.id}`, few = FEW_ROWS[c.rank], rows = c.rows.map((r, i, all) => cardRow(r, i, all, of)), total = Math.max(c.total || 0, rows.length);
  const first = rows.length > few + 1 ? few : rows.length, rest = rows.slice(first);  // one more row takes no more room than saying so
  return `<section class="card piece"><div class="head"><h2>${esc(c.title)}${total > first ? ` <span>${total}</span>` : ""}</h2><span>${esc(pieceName(c.piece))}${c.asOf ? `, as of ${when(c.asOf)}` : ""}</span></div>${rows.slice(0, first).join("")}
    ${rest.length ? `<details data-card="${esc(key)}"${unfolded.has(key) ? " open" : ""}><summary>${rest.length} more</summary>${rest.join("")}</details>` : ""}
    ${total > rows.length ? `<p class="note">${esc(pieceName(c.piece))} has ${total - rows.length} more.</p>` : ""}</section>`;
}
/* Kept as they were last drawn, so that a page that is drawn again every 30 seconds has them at once and doesn't jump. */
let cardsWere = {of: "", got: null};
const cardsPlace = rank => `<div data-cards="${rank}"></div>`;
const cardKey = c => `${c.piece}:${c.id}`;
function putCards({cards, errors: wrong, cut}, of) {
  const all = s => [...document.querySelectorAll(s)], own = new Set(all("[data-own]").map(x => x.dataset.own)), placed = new Set();
  cards = cards.filter(c => !own.has(cardKey(c)));
  all("[data-until]").forEach(at => {
    const [first, ...others] = at.dataset.until.split(" "), c = cards.find(c => cardKey(c) === first);
    if (c) placed.add(c);
    const given = c || cards.some(c => others.includes(cardKey(c)) || others.includes(c.piece + ":*"));
    if (given) at.innerHTML = c ? pieceCard(c, of) : "";
    at.dataset.given = given ? "yes" : "";  // for a part that is drawn later
  });
  all("[data-cards]").forEach(at => {
    const last = at.dataset.cards === "reference";
    at.innerHTML = cards.filter(c => placeOf(c) === at.dataset.cards && !placed.has(c)).map(c => pieceCard(c, of)).join("") +
      (last ? errors(wrong) + (cut ? `<p class="note">There is so much in this that not all of it was asked about.</p>` : "") : "");
  });
  all("[data-card]").forEach(d => {
    d.ontoggle = () => d.open ? unfolded.add(d.dataset.card) : unfolded.delete(d.dataset.card);
  });
}
const TRIES = 5;  // in a row, for a card that its piece is still reading. The page asks again by itself after that, as it does for all of it
const ASK_LATE = 5, STAND_IN = 600;  // seconds: until a piece that didn't answer is asked again, and how long its last cards stand in for it
function withKept(got, entity) {  // what a piece said last, each with its time, while it doesn't answer. Without an answer at all, everything
  const now = Date.now(), had = cardsWere.of === entity ? cardsWere.got.cards : [], late = got.late || [];
  const at = c => new Date(c.asOf || cardsWere.at).getTime();
  const kept = had.filter(c => !c.again && (got.lost || late.includes(c.piece)) && now - at(c) < STAND_IN * 1000).map(c => ({...c, asOf: new Date(at(c)).toISOString()}));
  const rank = c => ["act", "know", "reference"].indexOf(c.rank);
  return {...got, cards: [...got.cards, ...kept].sort((a, b) => rank(a) - rank(b))};
}
async function drawCards(entity, tries = TRIES) {
  const here = turn;
  if (cardsWere.of === entity) putCards(cardsWere.got, entity);
  const got = await api("/api/cards?entity=" + encodeURIComponent(entity)).catch(e => ({cards: [], errors: {cards: e.message}, lost: true}));
  if (here !== turn) return;  // moved on
  cardsWere = {of: entity, got: withKept(got, entity), at: Date.now()};
  putCards(cardsWere.got, entity);
  const again = Math.min(...got.cards.map(c => c.again || Infinity), got.lost || (got.late || []).length ? ASK_LATE : Infinity);
  if (tries > 1 && again < Infinity) setTimeout(() => { if (here === turn) drawCards(entity, tries - 1); }, again * 1000);
}
