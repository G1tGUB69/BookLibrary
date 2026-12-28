"use strict";
const $ = (s, r = document) => r.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const fold = s => String(s ?? "").normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
const STATUS = {isbn: "ISBN confirmed", title: "Matched by title", check: "To check", none: "Not identified", manual: "Set by you", new: "Not looked up yet"};
const LANGS = {en: "English", fr: "French", es: "Spanish", de: "German", it: "Italian", pt: "Portuguese", ja: "Japanese", nl: "Dutch", ru: "Russian", pl: "Polish", zh: "Chinese"};
/* Small drawn flags: Windows does not show flag emoji. */
const bar = (x, y, w, h, c) => `<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="${c}"/>`;
const columns = (...c) => c.map((x, i) => bar(i * 18 / c.length, 0, 18 / c.length, 12, x)).join("");
const rows = (...c) => c.map((x, i) => bar(0, i * 12 / c.length, 18, 12 / c.length, x)).join("");
const FLAGS = {
  en: bar(0, 0, 18, 12, "#012169") + '<path d="M0 0l18 12M18 0L0 12" stroke="#fff" stroke-width="2.6"/><path d="M0 0l18 12M18 0L0 12" stroke="#c8102e" stroke-width="1"/><path d="M9 0v12M0 6h18" stroke="#fff" stroke-width="4"/><path d="M9 0v12M0 6h18" stroke="#c8102e" stroke-width="2.2"/>',
  fr: columns("#0055a4", "#fff", "#ef4135"), it: columns("#009246", "#fff", "#ce2b37"), de: rows("#000", "#d00", "#ffce00"),
  nl: rows("#ae1c28", "#fff", "#21468b"), ru: rows("#fff", "#0039a6", "#d52b1e"), pl: rows("#fff", "#dc143c"),
  es: bar(0, 0, 18, 12, "#c60b1e") + bar(0, 3, 18, 6, "#ffc400"), pt: bar(0, 0, 18, 12, "#f00") + bar(0, 0, 7.2, 12, "#060") + '<circle cx="7.2" cy="6" r="2.4" fill="#ff0"/>',
  ja: bar(0, 0, 18, 12, "#fff") + '<circle cx="9" cy="6" r="3.6" fill="#bc002d"/>',
  zh: bar(0, 0, 18, 12, "#de2910") + '<path d="M3.5 1.5l.9 2.7-2.3-1.7h2.8L2.6 4.2z" fill="#ffde00"/>'};
/* named: say the language to screen readers and on hover; leave it off when its name is written beside the flag. */
function flag(code, named) {
  if (!FLAGS[code]) return "";
  return `<svg class="flag" viewBox="0 0 18 12" ${named ? `role="img" aria-label="${LANGS[code]}"` : 'aria-hidden="true"'}>${named ? `<title>${LANGS[code]}</title>` : ""}${FLAGS[code]}</svg>`;
}
const langCode = name => Object.keys(LANGS).find(c => LANGS[c] === name);
function editionName(e) {   // "3e éd. mise à jour" and "3rd ed." are both the 3rd edition
  const n = /\b(\d{1,2})(?!\d)/.exec(e)?.[1], k = +n % 10, teen = +n > 10 && +n < 14;
  return n ? `${+n}${!teen && ["", "st", "nd", "rd"][k] || "th"} edition` : e;
}
const FACETS = [
  ["cats", "Subject", b => b.cats], ["tags", "Tags", b => b.tags], ["authors", "Author", b => b.authors],
  ["publisher", "Publisher", b => b.publisher ? [b.publisher] : []], ["language", "Language", b => [LANGS[b.language] || b.language || "Unknown"]],
  ["ext", "Format", b => b.ext], ["edition", "Edition", b => b.edition ? [editionName(b.edition)] : []], ["status", "Identification", b => [STATUS[b.status]]],
  ["extra", "Other", b => [b.copies > b.ext.length && "Has duplicate files", !b.cover && "No cover", !b.isbn && "No ISBN"].filter(Boolean)]];
/* Columns of the list view: key, heading, width in %, text to filter on. */
const COLUMNS = [["title", "Title", 23, b => b.title + " " + b.subtitle], ["author", "Author", 14, b => b.authors.join(" ")], ["publisher", "Publisher", 13, b => b.publisher],
  ["year", "Year", 10, b => b.year || ""], ["edition", "Edition", 10, b => b.edition], ["isbn", "ISBN", 12, b => b.isbn], ["format", "Format", 9, b => formatsOf(b).join(", ")], ["status", "Status", 12, b => STATUS[b.status]]];
/* Columns with a drop-down list, and the values a book has in it. */
const LISTS = {author: b => b.authors, publisher: b => b.publisher ? [b.publisher] : [], year: b => b.year ? [String(b.year)] : [], edition: b => b.edition ? [editionName(b.edition)] : []};
function formatsOf(b) { return b.ext.map(x => x.replace(/^\./, "").toUpperCase()); }
/* "2010", "201" (the 2010s), "2005-2010", "2005-" or "-1990" */
function yearMatches(year, text) {
  const m = /^(\d{4})?\s*[-–]\s*(\d{4})?$/.exec(text);
  if (m && (m[1] || m[2])) return !!year && year >= +(m[1] || 0) && year <= +(m[2] || 9999);
  return String(year || "").startsWith(text.replace(/\s*[-–].*$/, ""));
}
function columnTest(skip) {
  const tests = COLUMNS.filter(([k]) => k !== skip && state.col[k]?.trim()).map(([k, , , get]) => {
    const t = fold(state.col[k]).trim();
    if (state.picked[k]) return b => LISTS[k](b).some(x => fold(x).trim() === t);   // chosen in the list: exactly this one
    if (k === "year") return b => yearMatches(b.year, t);
    if (k === "status") return b => fold(get(b)) === t;
    if (k === "format") return b => formatsOf(b).some(x => fold(x) === t);
    if (k === "isbn") return b => b.isbn.includes(t.replace(/[\s-]/g, ""));
    return b => { const have = fold(get(b)); return t.split(/\s+/).every(w => have.includes(w)); };
  });
  return b => tests.every(f => f(b));
}
let books = [], byId = new Map(), rev = 0, shown = [], limit = 0, mind = null, only = null;
const state = {view: "grid", sort: "title", q: "", from: "", to: "", any: false, f: Object.fromEntries(FACETS.map(([k]) => [k, new Set()])), find: {}, col: {}, picked: {}, open: new Set(["cats", "tags"]), by: "cats", centre: ""};

async function api(path, body) {
  const r = await fetch("/api/" + path, body === undefined ? {} : {method: "POST", headers: {"X-Book-Library": "1", "Content-Type": "application/json"}, body: JSON.stringify(body)});
  const d = await r.json();
  if (!r.ok) throw Error(d.error || "Something went wrong");
  return d;
}
let toastTimer;
function toast(text) { const t = $("#toast"); t.textContent = text; t.hidden = false; t.hidePopover(); t.showPopover(); clearTimeout(toastTimer); toastTimer = setTimeout(() => t.hidden = true, 5000); }
const guard = fn => async (...a) => { try { return await fn(...a); } catch (e) { toast(e.message); } };

/* ---------- filtering ---------- */
function parseQuery(q) {
  // "#game design" or tag:"game design" asks for a tag; everything else is free text.
  const tags = [], words = [];
  const rest = q.replace(/(?:#|tag:)(?:"([^"]+)"|([^\s#]+))/gi, (_, a, b) => { tags.push(fold(a || b).trim()); return " "; });
  rest.replace(/"([^"]+)"|(\S+)/g, (_, a, b) => { words.push(fold(a || b)); });
  return {tags, words};
}
function matcher(skip, skipColumn) {
  const {tags, words} = parseQuery(state.q), from = +state.from || 0, to = +state.to || 9999, column = columnTest(skipColumn);
  return b => {
    if (only && !only.ids.has(b.id) || !column(b)) return false;
    if (words.some(w => !b._t.includes(w))) return false;
    if (tags.some(t => !b._tags.some(x => x.includes(t)))) return false;
    if ((from || to < 9999) && !(b.year >= from && b.year <= to)) return false;
    for (const [k, , get] of FACETS) {
      const want = state.f[k];
      if (k === skip || !want.size) continue;
      const have = get(b);
      // Several tags narrow down (all of them) unless "any" is ticked; other filters widen.
      if (k === "tags" && !state.any ? [...want].some(v => !have.includes(v)) : !have.some(v => want.has(v))) return false;
    }
    return true;
  };
}
/* Sorting by title, author (surname) or publisher puts a heading before each first letter. */
const LETTERS = {title: b => b._s, author: b => b._a, publisher: b => b._p};
function letterOf(b) {
  const x = LETTERS[state.sort](b).trim();
  return !x ? (state.sort === "publisher" ? "No publisher" : state.sort === "author" ? "No author" : "#") : /^[a-z]/.test(x) ? x[0].toUpperCase() : "#";
}
/* Folded letters, kept apart for each sort order until the page is closed. */
const folded = new Set(), foldKey = l => state.sort + " " + l;
const rank = l => l === "#" ? 0 : l.length === 1 ? 1 : 2;
const byLetter = (a, b) => { const x = letterOf(a), y = letterOf(b); return rank(x) - rank(y) || x.localeCompare(y); };
const SORTS = {
  publisher: (a, b) => byLetter(a, b) || a._p.localeCompare(b._p, undefined, {numeric: true}),
  title: (a, b) => state.sort === "title" && byLetter(a, b) || a._s.localeCompare(b._s, undefined, {numeric: true}), author: (a, b) => byLetter(a, b) || a._a.localeCompare(b._a) || (a.authors[0] || "").localeCompare(b.authors[0] || ""),
  newest: (a, b) => (b.year || 0) - (a.year || 0), oldest: (a, b) => (a.year || 9999) - (b.year || 9999), added: (a, b) => b.added - a.added, size: (a, b) => b.size - a.size};

function render() {
  shown = books.filter(matcher()).sort((a, b) => SORTS[state.sort](a, b) || SORTS.title(a, b));
  $("#count").textContent = `${shown.length.toLocaleString("en")} ${shown.length === 1 ? "book" : "books"}`;
  document.querySelectorAll("[data-view]").forEach(b => b.setAttribute("aria-pressed", b.dataset.view === state.view));
  $(".sort").hidden = state.view === "map" || state.view === "dupes";
  $(".size").hidden = state.view !== "grid"; $("#foldall").hidden = true;
  $("#filters").hidden = state.view === "dupes";
  if (state.view === "dupes") { $("#chips").innerHTML = ""; $("#count").textContent = "Duplicates"; $("#view").classList.remove("map"); mind = null; return showDuplicates(); }
  renderFilters(); renderChips(); renderView();
}
function renderFilters() {
  const box = $("#filters"), top = box.scrollTop, focus = document.activeElement?.dataset?.find, scrolls = {};
  box.querySelectorAll(".facet").forEach(u => scrolls[u.dataset.k] = u.scrollTop);
  let h = "";
  for (const [k, name, get] of FACETS) {
    const n = new Map(), set = state.f[k];
    for (const b of books.filter(matcher(k === "tags" && !state.any ? null : k))) for (const v of get(b)) n.set(v, (n.get(v) || 0) + 1);
    set.forEach(v => n.has(v) || n.set(v, 0));
    const find = fold(state.find[k] || "");
    let list = [...n].filter(([v]) => set.has(v) || !find || fold(v).includes(find));
    if (!list.length && !find) continue;
    list.sort((a, b) => set.has(b[0]) - set.has(a[0]) || b[1] - a[1] || a[0].localeCompare(b[0]));
    h += `<details data-k="${k}" ${state.open.has(k) ? "open" : ""}><summary>${name}${set.size ? ` <b>(${set.size})</b>` : ""}</summary>`;
    if (n.size > 12 || find) h += `<input type="search" data-find="${k}" value="${esc(state.find[k] || "")}" placeholder="Find ${name.toLowerCase()}" aria-label="Find ${name.toLowerCase()}">`;
    if (k === "tags") h += `<label class="any"><input type="checkbox" id="any" ${state.any ? "checked" : ""}> Match any selected tag</label>`;
    h += `<ul class="facet" data-k="${k}">` + list.slice(0, 80).map(([v, c]) => `<li><label><input type="checkbox" data-f="${k}" value="${esc(v)}" ${set.has(v) ? "checked" : ""}><span>${k === "language" ? flag(langCode(v)) : ""}${esc(k === "ext" ? v.toUpperCase() : v)}</span><small>${c}</small></label></li>`).join("") + "</ul></details>";
    if (k === "tags") h += `<details data-k="years" ${state.open.has("years") || state.from || state.to ? "open" : ""}><summary>Published</summary><div class="years"><input type="number" id="from" placeholder="From" value="${esc(state.from)}" aria-label="From year"> to <input type="number" id="to" placeholder="To" value="${esc(state.to)}" aria-label="To year"></div></details>`;
  }
  box.innerHTML = h; box.scrollTop = top;
  box.querySelectorAll(".facet").forEach(u => u.scrollTop = scrolls[u.dataset.k] || 0);
  if (focus) { const i = $(`[data-find="${focus}"]`); if (i) { i.focus(); i.setSelectionRange(i.value.length, i.value.length); } }
}
function renderChips() {
  const c = [];
  if (only) c.push(`<button class="chip" data-chip="only">${esc(only.label)} ✕</button>`);
  for (const [k] of FACETS) for (const v of state.f[k]) c.push(`<button class="chip" data-chip="${k}" data-v="${esc(v)}">${k === "language" ? flag(langCode(v)) : ""}${esc(k === "tags" ? "#" + v : v)} ✕</button>`);
  if (state.from || state.to) c.push(`<button class="chip" data-chip="years">${esc(state.from || "…")}–${esc(state.to || "…")} ✕</button>`);
  for (const [k, name] of COLUMNS) if (state.col[k]?.trim()) c.push(`<button class="chip" data-chip="col" data-v="${k}">${name}: ${esc(state.col[k])} ✕</button>`);
  if (c.length > 1) c.push('<button class="link" data-chip="all">Clear all</button>');
  $("#chips").innerHTML = c.join("");
}
function coverHTML(b) { return b.cover ? `<div class="cover"><img loading="lazy" alt="" src="/cover/${b.id}?v=${b.cover}"></div>` : `<div class="cover none">${esc(b.title.slice(0, 90))}</div>`; }
function renderView() {
  const v = $("#view");
  if (state.view !== "list") closeList();
  v.classList.toggle("map", state.view === "map");
  if (state.view === "map") return renderMap();
  mind = null;
  if (!shown.length && !(books.length && state.view === "list")) { v.innerHTML = `<p class="empty">${books.length ? "No book matches these filters." : "No books yet. Press Scan to read your folders."}</p>`; return; }
  limit = 0; v.scrollTop = 0; letter = ""; letterCount = {};
  if (LETTERS[state.sort]) for (const b of shown) { const l = letterOf(b); letterCount[l] = (letterCount[l] || 0) + 1; }
  const seen = new Set();
  listed = !LETTERS[state.sort] ? shown : shown.filter(b => { const l = letterOf(b), first = !seen.has(l); seen.add(l); return first || !folded.has(foldKey(l)); });
  const all = Object.keys(letterCount), some = all.some(l => !folded.has(foldKey(l)));
  $("#foldall").hidden = !all.length; $("#foldall").textContent = some ? "Fold all" : "Unfold all";
  if (state.view === "grid") v.innerHTML = '<div class="grid"></div>';
  else {
    // The table is rebuilt on every change: put the cursor back in the filter being typed in.
    const at = document.activeElement?.dataset?.col, caret = document.activeElement?.selectionStart;
    const count = {}; for (const b of books) for (const x of formatsOf(b)) count[x] = (count[x] || 0) + 1;
    const choices = {status: Object.values(STATUS), format: Object.keys(count).sort((a, b) => count[b] - count[a])};
    v.innerHTML = `<table><thead><tr>${COLUMNS.map(([k, name, w]) => `<th style="width:${w}%">${name}${choices[k]
      ? `<select data-col="${k}" aria-label="Filter by ${name.toLowerCase()}"><option value="">All</option>${choices[k].map(s => `<option ${state.col[k] === s ? "selected" : ""}>${s}</option>`).join("")}</select>`
      : `<input type="search" data-col="${k}" value="${esc(state.col[k] || "")}" placeholder="Filter" ${LISTS[k] ? `class="combo" role="combobox" aria-controls="collist" aria-expanded="${listOf === k}"` : ""} ${k === "year" ? 'title="2010, 2005-2010, 2005- or -1990"' : ""} autocomplete="off" spellcheck="false" aria-label="Filter by ${name === "ISBN" ? name : name.toLowerCase()}">`}</th>`).join("")}</tr></thead><tbody></tbody></table>${shown.length ? "" : '<p class="empty">No book matches these filters.</p>'}`;
    if (at) { const i = $(`#view [data-col="${at}"]`); i.focus({preventScroll: true}); if (caret != null) i.setSelectionRange(caret, caret); }
    placeList();
  }
  fill();
}
/* Small covers or a tall window need more than one batch before there is anything to scroll. */
function fill() { const v = $("#view"); do more(); while (limit < listed.length && v.scrollHeight < v.clientHeight * 2); }
let letter = "", letterCount = {}, listed = [];   // listed: the shown books, with only the first one of a folded letter
function more() {
  if (limit >= listed.length || state.view === "map" || state.view === "dupes") return;
  const part = listed.slice(limit, limit += 150);
  const hidden = b => !!LETTERS[state.sort] && folded.has(foldKey(letterOf(b)));
  const heading = b => {
    if (!LETTERS[state.sort] || letterOf(b) === letter) return "";
    letter = letterOf(b);
    const text = `<button data-fold="${letter}" aria-expanded="${!folded.has(foldKey(letter))}" title="Fold or unfold"><span class="arrow">▾</span><strong>${letter}</strong> <small>${letterCount[letter]}</small></button>`;
    return state.view === "grid" ? `<div class="letter" role="heading" aria-level="2">${text}</div>` : `<tr class="letter"><td colspan="${COLUMNS.length}">${text}</tr>`;
  };
  const html = state.view === "grid"
    ? part.map(b => heading(b) + (hidden(b) ? "" : `<button class="card" data-id="${b.id}" title="${esc([b.title, b.authors[0]].filter(Boolean).join(" – "))}">${coverHTML(b)}<strong>${esc(b.title)}</strong><span class="by">${flag(b.language, true)}${esc([b.authors[0] && b.authors[0] + (b.authors.length > 1 ? " et al." : ""), b.year].filter(Boolean).join(", ") || "\u00a0")}</span></button>`)).join("")
    : part.map(b => heading(b) + (hidden(b) ? "" : `<tr data-id="${b.id}"><td><button>${flag(b.language, true)}${esc(b.title)}</button><td>${esc(b.authors.join(", "))}<td>${esc(b.publisher)}<td>${b.year || ""}<td>${esc(b.edition)}<td>${esc(b.isbn)}<td>${esc(formatsOf(b).join(", "))}<td><span class="badge ${b.status}">${STATUS[b.status]}</span></tr>`)).join("");
  $("#view .grid, #view tbody").insertAdjacentHTML("beforeend", html);
}
function toggleLetter(l) {
  // Fold or unfold, keeping the heading where it was under the pointer.
  const v = $("#view"), find = () => $(`#view [data-fold="${l}"]`), y = find().getBoundingClientRect().top, k = foldKey(l), had = limit;
  folded.has(k) ? folded.delete(k) : folded.add(k);
  renderView();
  while (limit < listed.length && (!find() || limit < had)) more();
  v.scrollTop += find().getBoundingClientRect().top - y; find().focus({preventScroll: true});
}
$("#foldall").onclick = () => {
  const all = Object.keys(letterCount), fold = all.some(l => !folded.has(foldKey(l)));
  for (const l of all) fold ? folded.add(foldKey(l)) : folded.delete(foldKey(l));
  renderView();
};
$("#view").addEventListener("scroll", e => { const v = e.target; if (v.scrollTop + v.clientHeight * 2 > v.scrollHeight) more(); });

/* ---------- mindmap ---------- */
function allTags() { const n = new Map(); for (const b of books) for (const t of b.tags) n.set(t, (n.get(t) || 0) + 1); return [...n].sort((a, b) => b[1] - a[1]); }
function renderMap() {
  const v = $("#view");
  v.innerHTML = `<div class="maptools"><label>Centre on <input id="centre" list="taglist" placeholder="any subject" value="${esc(state.centre)}"></label><datalist id="taglist">${allTags().filter(t => t[1] > 1).map(([t]) => `<option>${esc(t)}</option>`).join("")}</datalist>
    <label>Branches <select id="by"><option value="cats">Subjects</option><option value="tags">Tags</option><option value="authors">Authors</option><option value="publisher">Publishers</option></select></label>
    <button data-m="out" aria-label="Zoom out">−</button><button data-m="in" aria-label="Zoom in">+</button><button data-m="fit">Fit</button><button data-m="svg">Save as SVG</button>
    <span class="hint">Click a branch to open it · right-click to centre on it · drag to move</span></div><div style="height:100%"></div>`;
  $("#by").value = state.by;
  mind = new MindMap(v.lastElementChild, {onBook: openBook, onFilter: (bs, label) => { only = {ids: new Set(bs.map(b => b.id)), label}; state.view = "grid"; render(); }});
  mind.onRoot = n => { state.centre = n.label; $("#centre").value = n.label; state.by = "tags"; $("#by").value = "tags"; };
  drawMap();
}
function drawMap() {
  const c = fold(state.centre.trim());
  const set = c ? shown.filter(b => b._tags.includes(c) || b.cats.some(x => fold(x) === c)) : shown;
  if (!set.length) { toast(c ? `No book in this selection has the subject “${state.centre}”.` : "No book matches these filters."); if (!c) { $("#view svg g").replaceChildren(); return; } state.centre = ""; $("#centre").value = ""; return drawMap(); }
  const picked = [...state.f.tags].map(t => t.toLowerCase());
  const label = c ? state.centre : picked.length ? picked.join(" + ") : state.f.cats.size === 1 ? [...state.f.cats][0] : shown.length < books.length ? "Selection" : "My books";
  mind.show(set, label, c && state.by === "cats" ? "tags" : state.by, [...(c ? [state.centre.toLowerCase()] : []), ...picked, ...(state.f.cats.size === 1 ? [[...state.f.cats][0].toLowerCase()] : [])]);
}

/* ---------- book page ---------- */
function field(name, k, v) { return v ? `<dt>${name}</dt><dd>${k ? `<button class="link" data-go="${k}" data-v="${esc(v)}">${esc(v)}</button>` : esc(v)}</dd>` : ""; }
/* The details page walks through the books as they were listed when it was opened, even if an edit
   takes the present book out of that list. */
let strip = [], wanted = 0;
function step(by) {
  strip = strip.filter(id => byId.has(id) || id === wanted);
  const at = strip.indexOf(wanted); if (at < 0 || strip.length < 2) return;
  openBook(strip[(at + by + strip.length) % strip.length]);
}
const openBook = guard(async id => {
  const d = $("#book"); wanted = id;
  if (!d.open) strip = state.view === "dupes" ? [...new Set(dupShown().flatMap(g => g.files.map(f => f.book)))] : shown.map(b => b.id);
  const b = await api("book/" + id), s = b.suggest, arrow = document.activeElement?.dataset?.step, at = strip.indexOf(id);
  if (wanted !== id) return;     // the user has already moved on to another book
  d.innerHTML = `<div class="sheet"><div class="head">${coverHTML(b)}<div><h2>${esc(b.title)}</h2>${b.subtitle ? `<p class="sub">${esc(b.subtitle)}</p>` : ""}
    <span class="badge ${b.status}">${STATUS[b.status]}</span>${at >= 0 && strip.length > 1 ? `<span class="place">${(at + 1).toLocaleString("en")} of ${strip.length.toLocaleString("en")}</span>` : ""}
    <dl>${b.authors.length ? `<dt>Author</dt><dd>${b.authors.map(a => `<button class="link" data-go="authors" data-v="${esc(a)}">${esc(a)}</button>`).join(", ")}</dd>` : ""}
    ${field("Publisher", "publisher", b.publisher)}${field("Published", "", b.date || b.year)}${field("Edition", "", b.edition)}${field("ISBN", "", b.isbn)}
    ${b.language ? `<dt>Language</dt><dd>${flag(b.language)}${esc(LANGS[b.language] || b.language)}</dd>` : ""}${field("Pages", "", b.pages)}${field("Source", "", b.source)}</dl>
    ${filing(b, "cats", "Subjects", "subject")}${filing(b, "tags", "Tags", "tag")}</div></div>
    ${b.status === "title" ? '<p class="sub">Found by title and author: your file may be a different edition from the one described here.</p>' : ""}
    ${s ? `<div class="note">The ISBN in this file (${esc(s.isbn)}) belongs to “${esc(s.title)}”${s.authors.length ? " by " + esc(s.authors.join(", ")) : ""}. <button data-act="accept">Yes, that is this book</button></div>` : ""}
    ${b.error ? `<div class="note">This file could not be fully read: ${esc(b.error)}</div>` : ""}
    ${b.description ? `<h3>Description</h3><div>${esc(b.description)}</div>` : ""}
    <h3>${b.files.length > 1 ? b.files.length + " files" : "File"}</h3>${b.files.map((f, i) => `<div class="file"><code>${esc(f.path)}</code><small>${(f.size / 1048576).toFixed(1)} MB</small><button data-act="open" data-i="${i}">Open</button><button data-act="reveal" data-i="${i}">Show in folder</button>${FOLDERS.has(f.ext) ? "" : `<button data-act="delete" data-i="${i}" aria-label="Delete ${esc(f.path)}">Delete…</button>`}</div>`).join("")}
    <div class="row"><button data-act="find">Find the right book…</button><button data-act="edit">Edit details…</button>${b.cover ? `<a class="button" href="/api/book/${id}/cover.jpg" download>Save cover</a>` : ""}<button data-act="map">Mindmap of its main tag</button><button class="primary push" data-act="close">Close</button></div></div>${at >= 0 && strip.length > 1 ? '<button class="step" data-step="-1" aria-label="Previous book" title="Previous book (left arrow key)">‹</button><button class="step" data-step="1" aria-label="Next book" title="Next book (right arrow key)">›</button>' : ""}`;
  const refile = async (k, list, text) => {
    await api(`book/${id}/edit`, {[k]: list}); await load(); await openBook(id);
    $(`[data-add="${k}"] input`, d).focus({preventScroll: true}); toast(text);
  };
  d.onsubmit = guard(async e => {
    e.preventDefault(); const k = e.target.dataset.add, i = $("input", e.target), have = new Set(b[k].map(fold));
    const add = filingNames(k, i.value).filter(x => !have.has(fold(x)));
    if (!add.length) { if (i.value.trim()) toast("This book already has it."); i.value = ""; return; }
    await refile(k, [...b[k], ...add], `Added: ${add.join(", ")}`);
  });
  d.onclick = guard(async e => {
    if (e.target === d) return d.close();
    if (e.target.dataset.step) return step(+e.target.dataset.step);
    const drop = e.target.closest("[data-drop]")?.dataset;
    if (drop) return refile(drop.drop, b[drop.drop].filter(x => x !== drop.v), `Removed: ${drop.v}`);
    const go = e.target.closest("[data-go]"), act = e.target.closest("[data-act]")?.dataset.act;
    if (go) { d.close(); clear(); state.f[go.dataset.go].add(go.dataset.v); state.open.add(go.dataset.go); if (state.view === "map" || state.view === "dupes") state.view = "grid"; return render(); }
    if (act === "close") d.close();
    if (act === "open" || act === "reveal") await api(`book/${id}/${act}`, {path: b.files[e.target.dataset.i].path});
    if (act === "accept") { await api(`book/${id}/apply`, s); await load(); openBook(id); }
    if (act === "delete") deleteFile(b, b.files[e.target.dataset.i]);
    if (act === "find") findBook(b);
    if (act === "edit") editBook(b);
    if (act === "map" && b.tags.length) { d.close(); clear(); state.view = "map"; state.by = "tags"; state.centre = b.tags[0]; render(); }
  });
  if (!d.open) d.showModal();
  d.scrollTop = 0;
  if (arrow) $(`[data-step="${arrow}"]`, d)?.focus();
});
document.addEventListener("keydown", e => {
  if (!$("#book").open || $("#dialog").open || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) return;
  const by = {ArrowLeft: -1, ArrowRight: 1}[e.key]; if (by) { e.preventDefault(); step(by); }
});
/* Subjects or tags of a book: click one to see its books, × to remove it, or type to add. */
function filing(b, k, title, one) {
  const all = new Set(books.flatMap(x => x[k])); b[k].forEach(v => all.delete(v));
  return `<div class="filing"><strong>${title}</strong>${b[k].map(v => `<span class="chip"><button data-go="${k}" data-v="${esc(v)}">${k === "tags" ? "#" : ""}${esc(v)}</button>${k === "cats" && b[k].length === 1 ? "" : `<button data-drop="${k}" data-v="${esc(v)}" aria-label="Remove ${esc(v)}" title="Remove">×</button>`}</span>`).join("")}
    <form data-add="${k}"><input list="all_${k}" placeholder="Add a ${one}" aria-label="Add a ${one}" autocomplete="off" maxlength="80"><button>Add</button><datalist id="all_${k}">${[...all].sort((x, y) => x.localeCompare(y)).map(v => `<option value="${esc(v)}">`).join("")}</datalist></form></div>`;
}
/* "Level design; Boss fights" -> tidy names, reusing the spelling already in the library. */
function filingNames(k, text) {
  const known = new Map(books.flatMap(b => b[k]).map(v => [fold(v), v])), out = new Map();
  for (let v of text.split(";")) {
    v = v.replace(/\s+/g, " ").trim(); if (k === "tags") v = v.replace(/^#\s*/, "").toLowerCase();
    if (v && !out.has(fold(v))) out.set(fold(v), known.get(fold(v)) || (k === "cats" ? v[0].toUpperCase() + v.slice(1) : v));
  }
  return [...out.values()];
}
const FOLDERS = new Set([".images", ".audio"]);   // whole folders are never deleted from here
function deleteFile(b, f) {
  const d = $("#dialog"), last = b.files.length === 1;
  d.innerHTML = `<div class="sheet"><h2>Delete this file?</h2><div class="dellist"><code>${esc(f.path)}</code></div>
    <div class="note">${last ? `<strong>This is the only file of “${esc(b.title)}”.</strong> The book will disappear from your library.` : `${b.files.length - 1} other ${b.files.length === 2 ? "file" : "files"} of this book will stay.`}</div>
    <p class="sub">On this PC's own disks, it goes to the Recycle Bin. On a NAS, it goes to the #recycle folder only if that is turned on; otherwise it is gone for good.</p>
    <div class="row"><button class="push" data-x>Cancel</button><button class="danger" data-go>${last ? "Delete the only copy" : "Delete file"}</button></div></div>`;
  d.onclick = guard(async e => {
    if (e.target.closest("[data-x]")) return d.close();
    const go = e.target.closest("[data-go]"); if (!go) return;
    go.disabled = true; go.textContent = "Deleting…";
    let r; try { r = await api(`book/${b.id}/delete`, {path: f.path}); } finally { d.close(); }
    toast(r.how === "bin" ? "File deleted. It can be restored from the recycle bin." : "File permanently deleted (no recycle bin copy was found).");
    if (!r.left) $("#book").close();
    await load(); if (state.view === "dupes") showDuplicates();
    if (r.left) openBook(b.id);
  });
  d.showModal(); $("[data-x]", d).focus();
}
function findBook(b) {
  const d = $("#dialog"); let found = [];
  d.innerHTML = `<div class="sheet"><h2>Find the right book</h2><p class="sub">Type an ISBN, or words from the title and author. Picking a result replaces this book's details.</p>
    <form class="row"><input name="q" style="flex:1" value="${esc(b.isbn && b.status !== "none" ? b.isbn : [b.title, b.authors[0]].filter(Boolean).join(" "))}" aria-label="ISBN or words"><button class="primary">Search</button><button type="button" data-x>Cancel</button></form><div id="cands"></div></div>`;
  $("form", d).onsubmit = guard(async e => {
    e.preventDefault(); $("#cands").innerHTML = '<p class="sub">Searching…</p>';
    try { found = await api("search", {q: e.target.q.value}); } catch (x) { $("#cands").innerHTML = ""; throw x; }
    $("#cands").innerHTML = found.length ? found.map((r, i) => `<button class="cand" data-c="${i}"><span><strong>${esc(r.title)}</strong>${r.subtitle ? ": " + esc(r.subtitle) : ""}<small>${esc([r.authors.join(", "), r.publisher, r.date, r.edition, r.isbn].filter(Boolean).join(" · "))}</small><small>${esc(r.source)}</small></span></button>`).join("") : '<p class="sub">Nothing found. Try fewer words.</p>';
  });
  d.onclick = guard(async e => {
    if (e.target === d || e.target.closest("[data-x]")) return d.close();
    const c = e.target.closest("[data-c]");
    if (c) { await api(`book/${b.id}/apply`, found[c.dataset.c]); d.close(); await load(); openBook(b.id); }
  });
  d.showModal();
}
function editBook(b) {
  const d = $("#dialog"), rows = [["title", "Title"], ["subtitle", "Subtitle"], ["authors", "Authors", "Separate with ;"], ["publisher", "Publisher"], ["date", "Published"], ["edition", "Edition"], ["isbn", "ISBN"], ["language", "Language", "Two letters: en, fr…"], ["cats", "Subjects", "Separate with ;"], ["tags", "Tags", "Separate with ;"]];
  d.innerHTML = `<div class="sheet"><h2>Edit details</h2><form><div class="form">${rows.map(([k, n, h]) => `<label for="e_${k}">${n}</label><input id="e_${k}" name="${k}" value="${esc(Array.isArray(b[k]) ? b[k].join("; ") : b[k])}">${h ? `<p>${h}</p>` : ""}`).join("")}<label for="e_d">Description</label><textarea id="e_d" name="description">${esc(b.description)}</textarea></div>
    <div class="row"><span class="sub">Your changes are kept when the library is scanned again.</span><button type="button" class="push" data-x>Cancel</button><button class="primary">Save</button></div></form></div>`;
  $("form", d).onsubmit = guard(async e => {
    e.preventDefault(); const v = Object.fromEntries(new FormData(e.target));
    v.authors = [...new Set(v.authors.split(";").map(x => x.trim()).filter(Boolean))];
    for (const k of ["cats", "tags"]) v[k] = filingNames(k, v[k]);
    v.description = v.description.replace(/\r\n/g, "\n");
    if (v.date !== b.date) v.year = +(v.date.match(/\d{4}/)?.[0]) || null;
    await api(`book/${b.id}/edit`, v); d.close(); await load(); openBook(b.id);
  });
  d.onclick = e => { if (e.target.closest("[data-x]")) d.close(); };
  d.showModal();
}
const settings = guard(async () => {
  const s = await api("settings"), d = $("#dialog");
  d.innerHTML = `<div class="sheet"><h2>Settings</h2><form><div class="form"><label for="s_f">Folders</label><textarea id="s_f" name="folders">${esc(s.folders.join("\n"))}</textarea><p>One folder or drive per line. Files are only read, never changed.</p>
    <label for="s_g">Google Books key</label><input id="s_g" name="google_key" type="password" autocomplete="off" value="${esc(s.google_key)}"><p>Optional. A free API key finds more books and descriptions.</p>
    <label for="s_s">At start</label><label><input id="s_s" type="checkbox" name="scan_on_start" ${s.scan_on_start ? "checked" : ""}> Look for new books</label></div>
    <div class="row"><button type="button" class="push" data-x>Cancel</button><button class="primary">Save</button></div></form></div>`;
  $("form", d).onsubmit = guard(async e => {
    e.preventDefault(); const f = e.target;
    await api("settings", {folders: f.folders.value.split("\n").map(x => x.trim()).filter(Boolean), google_key: f.google_key.value.trim(), scan_on_start: f.scan_on_start.checked});
    d.close(); toast("Settings saved. Press Scan to use them.");
  });
  d.onclick = e => { if (e.target.closest("[data-x]")) d.close(); };
  d.showModal();
});

function restoreLibrary() {
  const d = $("#dialog");
  d.innerHTML = `<div class="sheet"><h2>Restore a saved library</h2><p>Choose a ZIP made with “Save library & images”. It replaces the list, your edits and the covers shown here. Your book files are not touched.</p>
    <p class="sub">The present library is saved first, so you can go back to it.</p><form><input type="file" name="file" accept=".zip" required aria-label="Saved library"><div class="row"><button type="button" class="push" data-x>Cancel</button><button class="primary">Replace my library</button></div></form></div>`;
  $("form", d).onsubmit = guard(async e => {
    e.preventDefault(); const b = $("button.primary", d); b.disabled = true; b.textContent = "Restoring…";
    try {
      const r = await fetch("/api/restore", {method: "POST", headers: {"X-Book-Library": "1"}, body: e.target.file.files[0]}), x = await r.json();
      if (!r.ok) throw Error(x.error);
      clear(); mind = null; if (state.view === "map") state.view = "grid"; await load();
      d.innerHTML = `<div class="sheet"><h2>Library restored</h2><p>${x.books.toLocaleString("en")} ${x.books === 1 ? "book is" : "books are"} back. The library you had before is saved here:</p><div class="dellist"><code>${esc(x.before)}</code></div><div class="row"><button class="primary push" data-x>Close</button></div></div>`;
    } finally { b.disabled = false; b.textContent = "Replace my library"; }
  });
  d.onclick = e => { if (e.target.closest("[data-x]")) d.close(); };
  d.showModal();
}

/* ---------- events ---------- */
function clear() { only = null; sug.hidden = true; state.q = $("#q").value = ""; state.from = state.to = ""; state.centre = ""; state.col = {}; for (const k in state.f) state.f[k].clear(); }
const input = $("#q"), sug = $("#suggest"); let pick = -1, options = [], timer;
function suggest() {
  const m = input.value.match(/(?:#|tag:)"?([^"#]*)$/i) || input.value.match(/(\S{2,})$/), t = m && fold(m[1]).trim(), hash = m && /^(#|tag:)/i.test(m[0]);
  options = m && (t || hash) ? allTags().filter(([x]) => fold(x).includes(t)).sort((a, b) => fold(b[0]).startsWith(t) - fold(a[0]).startsWith(t)).slice(0, hash ? 12 : 5).map(([x, n]) => [x, n, m[0]]) : [];
  pick = hash && options.length ? 0 : -1; sug.hidden = !options.length;
  sug.innerHTML = options.map(([x, n], i) => `<li role="option" data-i="${i}" aria-selected="${i === pick}">#${esc(x)}<small>${n} ${n === 1 ? "book" : "books"}</small></li>`).join("");
}
function choose(i) {
  const [tag, , raw] = options[i]; input.value = input.value.slice(0, input.value.length - raw.length).trim(); state.q = input.value;
  state.f.tags.add(tag); state.open.add("tags"); sug.hidden = true; options = []; if (state.view === "dupes") state.view = "grid"; render(); input.focus();
}
input.oninput = () => { suggest(); clearTimeout(timer); timer = setTimeout(() => { state.q = input.value; if (state.view === "dupes") state.view = "grid"; render(); }, 180); };
input.onkeydown = e => {
  if (sug.hidden) return;
  if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); pick = (pick + (e.key === "ArrowDown" ? 1 : -1) + options.length) % options.length; [...sug.children].forEach((l, i) => l.setAttribute("aria-selected", i === pick)); }
  else if (e.key === "Enter" && pick >= 0) { e.preventDefault(); clearTimeout(timer); choose(pick); } else if (e.key === "Escape" || e.key === "Enter") sug.hidden = true;
};
input.onblur = () => setTimeout(() => sug.hidden = true, 150);
sug.onmousedown = e => { const l = e.target.closest("li"); if (l) { e.preventDefault(); clearTimeout(timer); choose(+l.dataset.i); } };
document.querySelectorAll("[data-view]").forEach(b => b.onclick = () => { state.view = b.dataset.view; render(); });
/* Cover size: remembered on this PC. The smallest sizes show pictures only. */
function coverSize(px) {
  const v = $("#view"), at = v.scrollTop / v.scrollHeight;
  v.style.setProperty("--card", px + "px"); v.classList.toggle("small", px < 110);
  $("#size").value = px; $("#size").setAttribute("aria-valuetext", px + " pixels wide");
  if (state.view === "grid" && limit) { if (v.scrollHeight < v.clientHeight * 2) fill(); v.scrollTop = at * v.scrollHeight; }
}
$("#size").oninput = e => { coverSize(+e.target.value); try { localStorage.coverSize = e.target.value; } catch { /* storage is off */ } };
{ let px = 150; try { px = +localStorage.coverSize || px; } catch { /* storage is off */ } coverSize(Math.max(60, Math.min(260, px))); }
addEventListener("resize", () => { if (state.view === "grid" && limit) coverSize(+$("#size").value); });
$("#sort").onchange = e => { state.sort = e.target.value; render(); };
const F = $("#filters");
F.addEventListener("toggle", e => { const k = e.target.dataset.k; if (k) e.target.open ? state.open.add(k) : state.open.delete(k); }, true);
F.addEventListener("change", e => {
  const t = e.target;
  if (t.dataset.f) { t.checked ? state.f[t.dataset.f].add(t.value) : state.f[t.dataset.f].delete(t.value); render(); }
  if (t.id === "any") { state.any = t.checked; render(); }
  if (t.id === "from" || t.id === "to") { state[t.id] = t.value; render(); }
});
F.addEventListener("input", e => { const k = e.target.dataset.find; if (k) { state.find[k] = e.target.value; renderFilters(); } });
$("#chips").onclick = e => { const c = e.target.dataset; if (!c.chip) return; if (c.chip === "all") clear(); else if (c.chip === "only") only = null; else if (c.chip === "years") state.from = state.to = ""; else if (c.chip === "col") delete state.col[c.v]; else state.f[c.chip].delete(c.v); render(); };
$("#view").addEventListener("click", e => {
  const l = e.target.closest("[data-fold]"); if (l) return toggleLetter(l.dataset.fold);
  const c = e.target.closest("[data-id]"); if (c) return openBook(+c.dataset.id);
  const m = e.target.dataset?.m; if (m) ({in: () => mind.zoom(1.3), out: () => mind.zoom(1 / 1.3), fit: () => mind.fit(), svg: () => mind.exportSVG()})[m]();
});
/* ---------- drop-down lists of the column filters ---------- */
const colList = $("#collist"); let listOf = null, listAt = -1;
const colInput = () => $(`#view [data-col="${listOf}"]`);
function openList(k, typed) {
  // Offer only what the other filters leave, with the number of books.
  const n = new Map(), names = new Map(), t = fold(typed ? state.col[k] : "").trim(), now = state.picked[k] ? fold(state.col[k]).trim() : null;
  // "New Riders" and "new riders" are one choice, under the spelling used most.
  for (const b of books.filter(matcher(null, k))) {
    const mine = new Map(LISTS[k](b).map(x => [fold(x).trim(), x]));
    for (const [f, x] of mine) { n.set(f, (n.get(f) || 0) + 1); const s = names.get(f) || names.set(f, new Map()).get(f); s.set(x, (s.get(x) || 0) + 1); }
  }
  let list = [...n].map(([f, c]) => [[...names.get(f)].sort((a, b) => b[1] - a[1])[0][0], c]).filter(([x]) => !t || (k === "year" ? yearMatches(+x, t) : t.split(/\s+/).every(w => fold(x).includes(w))));
  list.sort((a, b) => k === "year" ? b[0] - a[0] : a[0].localeCompare(b[0], undefined, {numeric: true, sensitivity: "base"}));
  if (listOf && listOf !== k) closeList();
  listOf = k; listAt = -1;
  colList.innerHTML = (state.col[k] ? '<li role="option" data-all>All</li>' : "") + list.map(([x, c]) => `<li role="option" data-v="${esc(x)}" ${fold(x).trim() === now ? 'class="now"' : ""}><span>${esc(x)}</span><small>${c}</small></li>`).join("") || '<li class="nothing">Nothing to choose</li>';
  [...colList.children].forEach((li, i) => li.id = "collist" + i);
  colList.hidden = false; colList.scrollTop = 0; colInput()?.setAttribute("aria-expanded", true); placeList();
  colList.querySelector(".now")?.scrollIntoView({block: "nearest"});
}
function closeList() {
  if (!listOf) return;
  const i = colInput(); i?.setAttribute("aria-expanded", false); i?.removeAttribute("aria-activedescendant");
  listOf = null; colList.hidden = true;
}
function placeList() {
  const i = listOf && colInput(); if (!i) return closeList();
  const r = i.getBoundingClientRect(), w = Math.max(r.width, listOf === "year" ? 120 : listOf === "edition" ? 170 : 280);
  Object.assign(colList.style, {width: w + "px", left: Math.max(8, Math.min(r.left, innerWidth - w - 8)) + "px", top: r.bottom + 4 + "px", maxHeight: Math.max(120, innerHeight - r.bottom - 20) + "px"});
}
function chooseFrom(li) {
  if (!li || li.className === "nothing") return;
  const k = listOf, all = "all" in li.dataset;
  state.col[k] = all ? "" : li.dataset.v; state.picked[k] = !all;
  clearTimeout(colTimer); closeList(); render();
}
colList.onmousedown = e => e.preventDefault();   // keep the cursor in the filter
colList.onclick = e => chooseFrom(e.target.closest("li"));
document.addEventListener("mousedown", e => { if (listOf && !colList.contains(e.target) && e.target !== colInput()) closeList(); });
document.addEventListener("focusin", e => { if (listOf && e.target.dataset?.col !== listOf) closeList(); });
addEventListener("resize", closeList);
$("#view").addEventListener("scroll", () => listOf && placeList());
$("#view").addEventListener("click", e => { const k = e.target.dataset?.col; if (LISTS[k] && listOf !== k) openList(k, !state.picked[k]); });
$("#view").addEventListener("keydown", e => {
  const k = e.target.dataset?.col; if (!LISTS[k]) return;
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    if (listOf !== k) return openList(k, !state.picked[k]);
    const li = colList.children; li[listAt]?.removeAttribute("aria-selected");
    listAt = Math.max(0, Math.min(li.length - 1, listAt + (e.key === "ArrowDown" ? 1 : -1)));
    li[listAt].setAttribute("aria-selected", true); li[listAt].scrollIntoView({block: "nearest"}); e.target.setAttribute("aria-activedescendant", li[listAt].id);
  } else if (e.key === "Enter" && listOf) { listAt >= 0 ? chooseFrom(colList.children[listAt]) : closeList(); }
  else if (e.key === "Escape" && listOf) { e.preventDefault(); closeList(); }
});
let colTimer;
$("#view").addEventListener("input", e => {
  const k = e.target.dataset.col; if (!k) return;
  state.col[k] = e.target.value; state.picked[k] = false;
  if (LISTS[k]) openList(k, true);
  clearTimeout(colTimer); colTimer = setTimeout(render, e.target.tagName === "SELECT" ? 0 : 200);
});
$("#view").addEventListener("change", e => { if (e.target.id === "centre") { state.centre = e.target.value; drawMap(); } if (e.target.id === "by") { state.by = e.target.value; drawMap(); } });
const menu = $("#menu"), moreBtn = $("#more");
document.addEventListener("click", e => { const on = e.target === moreBtn && menu.hidden; menu.hidden = !on; moreBtn.setAttribute("aria-expanded", on); });
menu.onclick = guard(async e => {
  const a = e.target.dataset.do;
  if (a === "settings") settings();
  if (a === "save") toast("Preparing the ZIP. Your browser will download it in a moment.");
  if (a === "restore") restoreLibrary();
  if (a === "retry") { await api("scan", {retry: true}); poll(); }
  if (a === "quit") { await api("quit", {}); document.body.innerHTML = '<p class="empty">Book Library is closed. You can close this tab.</p>'; quitting = true; }
});
$("#scan").onclick = guard(async () => { await api(busy ? "stop" : "scan", {}); poll(); });
document.addEventListener("keydown", e => { if (e.key === "/" && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName) && !$("dialog[open]")) { e.preventDefault(); input.focus(); } });

/* ---------- data ---------- */
/* "Ernest Adams", "Adams, Ernest" and "Adams, Ernest (Artist)" all give "adams". */
function surname(name) {
  const x = fold(name || "").replace(/\([^)]*\)/g, "").trim();
  return x.includes(",") ? x.split(",")[0].trim() : x.split(/\s+/).pop();
}
async function load() {
  const d = await api("books"); rev = d.rev; books = d.books;
  for (const b of books) { b._tags = b.tags.map(fold); b._t = fold([b.title, b.subtitle, b.authors.join(" "), b.publisher, b.isbn, b.year, b.tags.join(" "), b.cats.join(" "), b.paths].join(" ")); b._s = fold(b.title).replace(/^(the|a|an|le|la|les|l'|un|une) ?/, ""); b._a = surname(b.authors[0]); b._p = fold(b.publisher || "").trim(); }
  byId = new Map(books.map(b => [b.id, b]));
  const v = $("#view"), top = v.scrollTop, had = limit; 
  if (state.view === "dupes" || state.view === "map" && mind) return;               // do not rearrange a map being read
  render(); while (limit < had && limit < listed.length) more(); v.scrollTop = top;
}
let busy = false, quitting = false, last = 0, lastMsg = "", pollTimer;
async function poll() {
  clearTimeout(pollTimer); if (quitting) return;
  try {
    const s = await api("status"), was = busy; busy = s.phase !== "idle";
    $("#scan").textContent = busy ? "Stop" : "Scan"; $("#progress").hidden = !busy;
    if (busy) { $("#ptext").textContent = s.total ? `${s.phase}: ${s.done.toLocaleString("en")} of ${s.total.toLocaleString("en")}` : `${s.phase}…`; s.total ? $("#pbar").value = s.done / s.total : $("#pbar").removeAttribute("value"); }
    if (!busy && s.message && s.message !== lastMsg) toast(s.message);
    lastMsg = busy ? "" : s.message;
    if (s.rev !== rev && (!busy || Date.now() - last > 15000) || was && !busy) { last = Date.now(); await load(); }
  } catch { $("#progress").hidden = false; $("#ptext").textContent = "Book Library is not running. Start it again with “Book Library.bat”."; }
  pollTimer = setTimeout(poll, busy ? 1500 : 5000);
}
load().catch(e => toast(e.message)).then(poll);
