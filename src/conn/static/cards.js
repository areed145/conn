/* The cards about one thing, each from the piece that owns what it says (GET /api/cards), all drawn here in one way. Nothing here
   knows what is on them: a piece says how soon a person needs a card (its rank), and a page has a place for each rank. Loaded before the
   page's own script, whose turn, api, esc, when and unfolded it uses. */
const FEW_ROWS = {act: 5, know: 5, reference: 4};
const CARD_PAGES = {entity: "thing", case: "case", command: "command"};  // the kinds that have a page here
const pieceName = p => p.charAt(0).toUpperCase() + p.slice(1);
function cardRow(r, i, rows) {  // a label that the row above has too isn't said again
  const page = r.to && CARD_PAGES[r.to.kind], under = [r.note && esc(r.note), r.at && when(r.at)].filter(Boolean).join(" · ");
  const text = page ? `<a href="#/${page}/${encodeURIComponent(r.to.id)}">${esc(r.text)}</a>` : esc(r.text);
  return `<div class="row${r.tone ? ` is-${esc(r.tone)}` : ""}">${r.label && r.label !== (rows[i - 1] || {}).label ? `<span class="label">${esc(r.label)}</span>` : ""}<span>${text}</span>${under ? `<span class="label">${under}</span>` : ""}</div>`;
}
/* A card that Conn draws itself, because a person does something on it: it says too whose it is. */
const ownedCard = (title, piece, body) => `<section class="card piece"><div class="head"><h2>${esc(title)}</h2><span>${esc(pieceName(piece))}</span></div>${body}</section>`;
function pieceCard(c, of) {
  const key = `card ${of} ${c.piece} ${c.id}`, few = FEW_ROWS[c.rank], rows = c.rows.map(cardRow), total = Math.max(c.total || 0, rows.length);
  const first = rows.length > few + 1 ? few : rows.length, rest = rows.slice(first);  // one more row takes no more room than saying so
  return `<section class="card piece"><div class="head"><h2>${esc(c.title)}${total > first ? ` <span>${total}</span>` : ""}</h2><span>${esc(pieceName(c.piece))}</span></div>${rows.slice(0, first).join("")}
    ${rest.length ? `<details data-card="${esc(key)}"${unfolded.has(key) ? " open" : ""}><summary>${rest.length} more</summary>${rest.join("")}</details>` : ""}
    ${total > rows.length ? `<p class="note">${esc(pieceName(c.piece))} has ${total - rows.length} more.</p>` : ""}</section>`;
}
/* Kept as they were last drawn, so that a page that is drawn again every 30 seconds has them at once and doesn't jump. */
let cardsWere = {of: "", got: null};
const cardsPlace = rank => `<div data-cards="${rank}"></div>`;
function putCards({cards, errors: wrong, cut}, of) {
  document.querySelectorAll("[data-cards]").forEach(at => {
    const last = at.dataset.cards === "reference";
    at.innerHTML = cards.filter(c => c.rank === at.dataset.cards).map(c => pieceCard(c, of)).join("") +
      (last ? errors(wrong) + (cut ? `<p class="note">There is so much in this that not all of it was asked about.</p>` : "") : "");
    at.querySelectorAll("[data-card]").forEach(d => d.ontoggle = () => d.open ? unfolded.add(d.dataset.card) : unfolded.delete(d.dataset.card));
  });
}
async function drawCards(entity) {
  const here = turn;
  if (cardsWere.of === entity) putCards(cardsWere.got, entity);
  const got = await api("/api/cards?entity=" + encodeURIComponent(entity)).catch(e => ({cards: [], errors: {cards: e.message}}));
  if (here !== turn) return;  // moved on
  cardsWere = {of: entity, got};
  putCards(got, entity);
}
