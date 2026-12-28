"use strict";
/* Mindmap: every branch narrows the books of its parent, so any subject can be explored to any depth. */
class MindMap {
  constructor(host, {onBook, onFilter}) {
    this.host = host; this.onBook = onBook; this.onFilter = onFilter;
    this.t = {x: 0, y: 0, k: 1};
    this.host.innerHTML = '<svg class="mind" role="tree" aria-label="Mindmap"><g></g></svg>';
    this.svg = host.querySelector("svg"); this.g = this.svg.firstChild;
    this.pan();
  }
  /* by: "tags" | "authors" | "publisher" | "cats" - how branches are made */
  show(books, label, by, used = []) {
    this.by = by;
    this.root = {label, books, used, depth: 0, open: true, kids: null, hue: 165};
    this.expand(this.root);
    this.draw(); this.fit();
  }
  values(b, by) { const v = b[by]; return Array.isArray(v) ? v : v ? [v] : []; }
  expand(n) {
    n.open = true;
    if (n.kids) return;
    // Below the first level, authors and publishers lead to their subjects.
    const by = n.depth === 0 ? this.by : (this.by === "cats" || this.by === "tags" || n.depth > 0) ? "tags" : this.by;
    const used = new Set(n.used);
    if (n.books.length > 10 || n.depth === 0) {
      const groups = new Map();
      for (const b of n.books) for (const v of new Set(this.values(b, by))) {
        if (used.has(v.toLowerCase())) continue;
        if (!groups.has(v)) groups.set(v, []);
        groups.get(v).push(b);
      }
      let list = [...groups].filter(([, bs]) => bs.length > 1 && (n.depth === 0 && !n.used.length || bs.length < n.books.length))
        .sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0]));
      const max = n.depth === 0 ? (by === "cats" ? 60 : 24) : 10;
      list = list.slice(0, max);
      if (list.length > 1) {
        n.kids = list.map(([v, bs], i) => ({label: v, books: bs, used: [...n.used, v.toLowerCase()], depth: n.depth + 1, parent: n, by, value: v,
          hue: n.depth === 0 ? Math.round(i * 137.5) % 360 : n.hue}));
        const seen = new Set(list.flatMap(([, bs]) => bs.map(b => b.id)));
        const rest = n.books.filter(b => !seen.has(b.id));
        if (rest.length && rest.length <= 10) n.kids.push(...this.leaves(n, rest));
        else if (rest.length) n.kids.push({label: `Other (${rest.length})`, books: rest, more: true, parent: n, depth: n.depth + 1, hue: n.hue});
        return;
      }
    }
    n.kids = this.leaves(n, n.books.slice(0, 15));
    if (n.books.length > 15) n.kids.push({label: `See all ${n.books.length} in a list`, books: n.books, more: true, parent: n, depth: n.depth + 1, hue: n.hue});
  }
  leaves(n, books) {
    return [...books].sort((a, b) => a.title.localeCompare(b.title)).map(b => ({label: b.title, book: b, parent: n, depth: n.depth + 1, hue: n.hue}));
  }
  width(n) {
    this.ctx ??= document.createElement("canvas").getContext("2d");
    this.ctx.font = `${n.depth ? (n.depth === 1 ? 600 : 400) : 700} ${n.depth ? 13 : 16}px "Segoe UI",system-ui,sans-serif`;
    n.text = n.label.length > 46 ? n.label.slice(0, 44).trimEnd() + "…" : n.label;
    n.w = this.ctx.measureText(n.text).width + (n.depth ? 20 : 36);
    if (!n.book && !n.more && n.depth) { n.num = String(n.books.length); n.w += 12 + this.ctx.measureText(n.num).width; }
    n.h = n.depth ? 26 : 44;
  }
  size(n) {
    this.width(n);
    const kids = n.open && n.kids || [];
    kids.forEach(k => this.size(k));
    n.span = Math.max(n.h + 8, kids.reduce((s, k) => s + k.span, 0) + (kids.length > 1 ? 6 : 0));
  }
  place(n, x, top, dir) {
    n.dir = dir; n.x = dir > 0 ? x : x - n.w; n.y = top + n.span / 2;
    let y = top + (n.span - (n.open && n.kids || []).reduce((s, k) => s + k.span, 0)) / 2;
    for (const k of n.open && n.kids || []) { this.place(k, dir > 0 ? n.x + n.w + 46 : n.x - 46, y, dir); y += k.span; }
  }
  layout() {
    const r = this.root; this.size(r);
    const half = r.kids.reduce((s, k) => s + k.span, 0) / 2;
    r.x = -r.w / 2; r.y = 0;
    const right = [], left = []; let sum = 0;
    for (const k of r.kids) { (sum < half ? right : left).push(k); sum += k.span; }
    for (const [side, dir] of [[right, 1], [left, -1]]) {
      let y = -side.reduce((s, k) => s + k.span, 0) / 2;
      for (const k of side) { this.place(k, dir * (r.w / 2 + 70), y, dir); y += k.span; }
    }
  }
  nodes(n = this.root, out = []) { out.push(n); if (n.open) (n.kids || []).forEach(k => this.nodes(k, out)); return out; }
  draw(focus) {
    this.layout();
    const NS = "http://www.w3.org/2000/svg", dark = matchMedia("(prefers-color-scheme:dark)").matches;
    const el = (tag, at, parent) => { const e = document.createElementNS(NS, tag); for (const k in at) e.setAttribute(k, at[k]); parent.append(e); return e; };
    this.g.replaceChildren();
    const all = this.nodes(), ink = dark ? "#e6ecea" : "#18211e";
    for (const n of all) if (n.parent) {
      const p = n.parent, d = n.dir, x1 = p.depth ? (d > 0 ? p.x + p.w : p.x) : d * p.w / 2, x2 = d > 0 ? n.x : n.x + n.w, m = (x1 + x2) / 2;
      el("path", {d: `M${x1},${p.y}C${m},${p.y} ${m},${n.y} ${x2},${n.y}`, fill: "none", stroke: `hsl(${n.hue} ${dark ? "40% 50%" : "45% 55%"})`, "stroke-width": n.depth === 1 ? 2.5 : 1.3}, this.g);
    }
    for (const n of all) {
      const g = el("g", {class: "node", tabindex: 0, role: "treeitem", transform: `translate(${n.x},${n.y - n.h / 2})`}, this.g);
      if (n.kids || !n.book && !n.more) g.setAttribute("aria-expanded", !!n.open);
      const fill = !n.depth ? (dark ? "#5fc0a6" : "#1f6f5c") : n.book || n.more ? (dark ? "#1c2220" : "#ffffff") : `hsl(${n.hue} ${dark ? "30% 22%" : "55% 91%"})`;
      el("rect", {width: n.w, height: n.h, rx: n.depth ? 6 : 10, fill, stroke: `hsl(${n.hue} ${dark ? "40% 50%" : "40% 60%"})`, "stroke-width": n.depth ? 1 : 0}, g);
      const t = el("text", {x: n.depth ? 10 : 18, y: n.h / 2, dy: "0.35em", fill: n.depth ? ink : (dark ? "#0d1513" : "#ffffff"), "font-family": '"Segoe UI",system-ui,sans-serif',
        "font-size": n.depth ? 13 : 16, "font-weight": n.depth ? (n.depth === 1 ? 600 : 400) : 700, "font-style": n.more ? "italic" : "normal"}, g);
      t.textContent = n.text;
      if (n.num) el("text", {x: n.w - 9, y: n.h / 2, dy: "0.35em", "text-anchor": "end", fill: ink, opacity: .65, "font-size": 12, "font-family": '"Segoe UI",system-ui,sans-serif'}, g).textContent = n.num;
      el("title", {}, g).textContent = n.book ? [n.book.title, n.book.authors.join(", "), n.book.year].filter(Boolean).join("\n") : n.label;
      const act = () => this.act(n);
      g.onclick = () => { if (!this.moved) act(); };
      g.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); act(); } };
      g.ondblclick = e => e.stopPropagation();
      g.oncontextmenu = e => { if (n.depth && !n.book && !n.more) { e.preventDefault(); this.recentre(n); } };
      if (n === focus) g.focus({preventScroll: true});
    }
    this.apply();
  }
  act(n) {
    if (n.book) return this.onBook(n.book.id);
    if (n.more) return this.onFilter(n.books, n.label);
    if (!n.depth) return;
    const before = {x: n.x, y: n.y};
    if (n.open) n.open = false; else { this.expand(n); }
    this.current = n;
    this.draw(n);
    // Keep the clicked branch where it was on screen, and make room for what opened.
    this.t.x += (before.x - n.x) * this.t.k; this.t.y += (before.y - n.y) * this.t.k;
    if (n.open) {
      const xs = n.kids.map(k => n.dir > 0 ? k.x + k.w : k.x), w = this.svg.clientWidth;
      const far = (n.dir > 0 ? Math.max(...xs) : Math.min(...xs)) * this.t.k + this.t.x;
      if (n.dir > 0 && far > w - 20) this.t.x -= far - w + 20;
      if (n.dir < 0 && far < 20) this.t.x += 20 - far;
    }
    this.apply();
    this.onSelect?.(n);
  }
  recentre(n) { this.show(n.books, n.label, "tags", n.used); this.onRoot?.(n); }
  apply() { this.g.setAttribute("transform", `translate(${this.t.x},${this.t.y}) scale(${this.t.k})`); }
  box() {
    const a = this.nodes(); const x0 = Math.min(...a.map(n => n.x)), x1 = Math.max(...a.map(n => n.x + n.w));
    const y0 = Math.min(...a.map(n => n.y - n.h / 2)), y1 = Math.max(...a.map(n => n.y + n.h / 2));
    return {x: x0, y: y0, w: x1 - x0, h: y1 - y0};
  }
  fit() {
    const b = this.box(), W = this.svg.clientWidth, H = this.svg.clientHeight, top = (this.host.previousElementSibling?.offsetHeight || 40) + 8;
    const k = Math.min(1.25, (W - 40) / b.w, (H - top - 20) / b.h);
    this.t = {k, x: W / 2 - (b.x + b.w / 2) * k, y: top + (H - top) / 2 - (b.y + b.h / 2) * k};
    this.apply();
  }
  zoom(f, x = this.svg.clientWidth / 2, y = this.svg.clientHeight / 2) {
    const k = Math.min(3, Math.max(.15, this.t.k * f)), r = k / this.t.k;
    this.t = {k, x: x - (x - this.t.x) * r, y: y - (y - this.t.y) * r}; this.apply();
  }
  pan() {
    let start = null;
    this.svg.onwheel = e => { e.preventDefault(); const r = this.svg.getBoundingClientRect(); this.zoom(Math.exp(-e.deltaY * .0015), e.clientX - r.left, e.clientY - r.top); };
    this.svg.onpointerdown = e => { if (e.button) return; this.moved = false; start = {x: e.clientX, y: e.clientY, tx: this.t.x, ty: this.t.y}; };
    this.svg.onpointermove = e => {
      if (!start) return;
      const dx = e.clientX - start.x, dy = e.clientY - start.y;
      if (!this.moved && Math.hypot(dx, dy) < 5) return;
      if (!this.moved) { this.moved = true; this.svg.setPointerCapture(e.pointerId); this.svg.classList.add("drag"); }
      this.t.x = start.tx + dx; this.t.y = start.ty + dy; this.apply();
    };
    this.svg.onpointerup = this.svg.onpointercancel = () => { start = null; this.svg.classList.remove("drag"); };
  }
  exportSVG() {
    const b = this.box(), s = this.svg.cloneNode(true), dark = matchMedia("(prefers-color-scheme:dark)").matches;
    s.setAttribute("xmlns", "http://www.w3.org/2000/svg"); s.setAttribute("viewBox", `${b.x - 20} ${b.y - 20} ${b.w + 40} ${b.h + 40}`);
    s.setAttribute("width", b.w + 40); s.setAttribute("height", b.h + 40); s.style.background = dark ? "#141817" : "#f3f5f4";
    s.querySelector("g").removeAttribute("transform");
    const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(s)], {type: "image/svg+xml"}));
    a.download = `mindmap ${this.root.label}.svg`.replace(/[\\/:*?"<>|]/g, " "); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  }
}
