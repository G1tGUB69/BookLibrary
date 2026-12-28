"use strict";
/* Duplicates: nothing is ticked in advance, and one copy of each book always stays. */
const dup = {groups: [], ticked: new Set(), kind: "all", q: "", max: 100};
const KINDS = {same: "Identical copies", versions: "Same book, different files", editions: "May be different editions", formats: "Same book in other formats"};
const mb = n => n >= 1073741824 ? (n / 1073741824).toFixed(1) + " GB" : n >= 104858 ? (n / 1048576).toFixed(1) + " MB" : Math.ceil(n / 1024) + " KB";
const relOf = f => f.path.slice(f.root.length).replace(/^[\\/]+/, "");
const topOf = f => /[\\/]/.test(relOf(f)) ? relOf(f).split(/[\\/]/)[0] : "(top folder)";

async function showDuplicates() {
  $("#view").innerHTML = '<p class="empty">Looking for duplicates…</p>';
  try { dup.groups = await api("duplicates"); } catch (e) { return toast(e.message); }
  const all = new Set(dup.groups.flatMap(g => g.files.map(f => f.path)));
  dup.ticked.forEach(p => all.has(p) || dup.ticked.delete(p));
  if (state.view === "dupes") drawDuplicates();
}
function dupShown() {
  const q = fold(dup.q);
  return dup.groups.filter(g => (dup.kind === "all" || g.kind === dup.kind) && (!q || fold(g.title + " " + g.authors.join(" ") + " " + g.files.map(f => f.path).join(" ")).includes(q)));
}
function dupList() {
  const list = dupShown();
  $("#duplist").innerHTML = list.slice(0, dup.max).map(g => `<fieldset class="dup"><legend>${esc(g.title)}${g.authors.length ? ` <small>${esc(g.authors.join(", "))}</small>` : ""}</legend>
    <span class="badge ${g.kind === "same" ? "" : "check"}">${KINDS[g.kind]}</span>
    ${g.files.map(f => `<label class="dupfile"><input type="checkbox" data-p="${esc(f.path)}" ${dup.ticked.has(f.path) ? "checked" : ""}><span>${esc(relOf(f))}<small>${esc([f.ext.slice(1).toUpperCase(), mb(f.size), f.year, f.edition && "edition: " + f.edition, f.isbn, new Set(g.files.map(x => x.same)).size > 1 && g.files.filter(x => x.same === f.same).length > 1 && "copy group " + f.same].filter(Boolean).join(" · "))}</small></span><button data-book="${f.book}">Details</button></label>`).join("")}</fieldset>`).join("")
    + (list.length > dup.max ? `<button id="dupmore">Show ${Math.min(100, list.length - dup.max)} more of ${list.length}</button>` : "") || '<p class="empty">No duplicates here.</p>';
  dupTotals();
}
function dupTotals() {
  const f = dup.groups.flatMap(g => g.files).filter(f => dup.ticked.has(f.path)), b = $("#dupdel");
  b.disabled = !f.length; b.textContent = f.length ? `Delete ${f.length} ticked ${f.length === 1 ? "file" : "files"} (${mb(f.reduce((s, x) => s + x.size, 0))})…` : "Delete ticked files…";
  $("#dupnone").hidden = !f.length;
}
function drawDuplicates() {
  const folders = new Map();
  for (const g of dup.groups) for (const f of g.files) if (g.files.some(x => x.same === f.same && topOf(x) !== topOf(f))) folders.set(topOf(f), (folders.get(topOf(f)) || 0) + 1);
  $("#count").textContent = `${dup.groups.length} books with several files`;
  $("#view").innerHTML = `<div class="duptools"><label>Show <select id="dupkind"><option value="all">All (${dup.groups.length})</option>${Object.entries(KINDS).map(([k, n]) => `<option value="${k}">${n} (${dup.groups.filter(g => g.kind === k).length})</option>`).join("")}</select></label>
    <input id="dupq" type="search" placeholder="Find a title or folder" aria-label="Find a duplicate" value="${esc(dup.q)}">
    ${folders.size ? `<label>Tick identical copies in <select id="dupfolder"><option value="">choose a folder…</option>${[...folders].sort((a, b) => b[1] - a[1]).map(([f, n]) => `<option value="${esc(f)}">${esc(f)} (${n})</option>`).join("")}</select></label>` : ""}
    <button id="dupnone" hidden>Untick all</button><button id="dupdel" class="primary push" disabled></button></div><div id="duplist"></div>`;
  $("#dupkind").value = dup.kind;
  $("#dupkind").onchange = e => { dup.kind = e.target.value; dup.max = 100; dupList(); };
  $("#dupq").oninput = e => { dup.q = e.target.value; dup.max = 100; dupList(); };
  $("#dupnone").onclick = () => { dup.ticked.clear(); dupList(); };
  $("#dupdel").onclick = confirmDelete;
  if (folders.size) $("#dupfolder").onchange = e => {
    // Only files with an identical, unticked copy in another folder; the user still reviews and confirms.
    let n = 0;
    for (const g of dupShown()) for (const f of g.files) if (topOf(f) === e.target.value && !dup.ticked.has(f.path) && g.files.some(x => x.same === f.same && topOf(x) !== topOf(f) && !dup.ticked.has(x.path))) { dup.ticked.add(f.path); n++; }
    e.target.value = ""; dupList(); toast(`${n} ${n === 1 ? "file" : "files"} ticked. Nothing is deleted yet.`);
  };
  $("#duplist").onclick = e => {
    if (e.target.dataset.book) { e.preventDefault(); openBook(+e.target.dataset.book); }
    if (e.target.id === "dupmore") { dup.max += 100; dupList(); }
  };
  $("#duplist").onchange = e => {
    const p = e.target.dataset.p; if (!p) return;
    const g = dup.groups.find(g => g.files.some(f => f.path === p));
    if (e.target.checked && g.files.every(f => f.path === p || dup.ticked.has(f.path))) { e.target.checked = false; return toast("One copy has to stay. Untick another one first."); }
    e.target.checked ? dup.ticked.add(p) : dup.ticked.delete(p); dupTotals();
  };
  dupList();
}
function confirmDelete() {
  const files = dup.groups.flatMap(g => g.files).filter(f => dup.ticked.has(f.path)), d = $("#dialog"), one = files.length === 1;
  d.innerHTML = `<div class="sheet"><h2>Delete ${files.length} ${one ? "file" : "files"}?</h2><p class="sub">${mb(files.reduce((s, x) => s + x.size, 0))} will be removed from your folders. At least one copy of each book stays.</p>
    <div class="note">On this PC's own disks, files go to the Recycle Bin. On a NAS they go to its #recycle folder only if that is turned on; otherwise they are gone for good.</div>
    <div class="dellist">${files.map(f => `<code>${esc(f.path)}</code>`).join("")}</div>
    <div class="row"><button class="push" data-x>Cancel</button><button class="danger" data-go>Delete ${files.length} ${one ? "file" : "files"}</button></div></div>`;
  d.onclick = guard(async e => {
    if (e.target.closest("[data-x]")) return d.close();
    const go = e.target.closest("[data-go]"); if (!go) return;
    go.disabled = true; go.textContent = "Deleting…";
    let r; try { r = await api("delete", {paths: files.map(f => f.path)}); } catch (x) { d.close(); throw x; }
    const ok = r.filter(x => x.ok), bad = r.filter(x => !x.ok), gone = ok.filter(x => x.how === "gone").length;
    dup.ticked.clear();
    d.innerHTML = `<div class="sheet"><h2>${ok.length} ${ok.length === 1 ? "file" : "files"} deleted</h2><p>${ok.length - gone ? `${ok.length - gone} can still be restored from the recycle bin. ` : ""}${gone ? `${gone} permanently deleted (no recycle bin copy was found).` : ""}</p>
      ${bad.length ? `<div class="note">${bad.length} could not be deleted:</div><div class="dellist">${bad.map(x => `<code>${esc(x.path)}: ${esc(x.error)}</code>`).join("")}</div>` : ""}<div class="row"><button class="primary push" data-x>Close</button></div></div>`;
    await load(); showDuplicates();
  });
  d.showModal(); $("[data-x]", d).focus();
}
