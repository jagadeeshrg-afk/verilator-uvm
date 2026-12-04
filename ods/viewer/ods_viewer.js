/* ODS debugger page. Data comes from ods.py html (embedded JSON). */
"use strict";
const D = JSON.parse(document.getElementById("ods-data").textContent);
const $ = (s, el) => (el || document).querySelector(s);
const $$ = (s, el) => Array.from((el || document).querySelectorAll(s));
const esc = s => String(s).replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
const RH = 22;  // row height in the wave view

// ---------------------------------------------------------------- utilities
function store(key, val) {
  try { if (val === undefined) return JSON.parse(localStorage.getItem("ods:" + D.meta.vcd + ":" + key) || "null");
        localStorage.setItem("ods:" + D.meta.vcd + ":" + key, JSON.stringify(val)); } catch (e) { return null; }
}
function toast(msg) { const t = $("#toast"); t.textContent = msg; t.classList.add("on"); clearTimeout(toast.h); toast.h = setTimeout(() => t.classList.remove("on"), 2200); }
const UNIT_EXP = {s: 0, ms: -3, us: -6, ns: -9, ps: -12, fs: -15};
const BASE_EXP = UNIT_EXP[D.meta.unit] ?? -12;
function fmtTime(t) {
  if (t === null || t === undefined) return "?";
  const secs = t * D.meta.factor * Math.pow(10, BASE_EXP);
  if (secs === 0) return "0";
  for (const [u, e] of [["s", 0], ["ms", -3], ["us", -6], ["ns", -9], ["ps", -12], ["fs", -15]]) {
    const v = secs / Math.pow(10, e);
    if (Math.abs(v) >= 1) return (+v.toFixed(3)) + " " + u;
  }
  return t + " " + D.meta.unit;
}
function parseTime(s) {
  s = String(s).trim().toLowerCase().replace(/\s+/g, "");
  const m = s.match(/^([0-9.]+)(fs|ps|ns|us|ms|s)?$/);
  if (!m) return null;
  if (!m[2]) return Math.round(+m[1]);
  return Math.round(+m[1] * Math.pow(10, UNIT_EXP[m[2]] - BASE_EXP) / D.meta.factor);
}
function bsr(arr, t) {  // index of last element <= t, or -1
  let lo = 0, hi = arr.length - 1, r = -1;
  while (lo <= hi) { const m = (lo + hi) >> 1; if (arr[m] <= t) { r = m; lo = m + 1; } else hi = m - 1; }
  return r;
}
function sigData(name) {
  const s = D.sigs[name];
  if (!s) return null;
  if (typeof s[1] === "string") { const a = D.sigs[s[1].slice(1)]; return {w: s[0], t: a[1], v: a[2], e: s[3]}; }
  return {w: s[0], t: s[1], v: s[2], e: s[3]};
}
function rawAt(name, t, before) {
  const s = sigData(name); if (!s) return null;
  const i = before ? bsr(s.t, t - 1e-9) : bsr(s.t, t);
  return i >= 0 ? s.v[i] : null;
}
function lastChange(name, t, strict) {
  const s = sigData(name); if (!s) return null;
  const i = strict ? bsr(s.t, t - 1e-9) : bsr(s.t, t);
  return i >= 0 ? s.t[i] : null;
}
function nextChange(name, t) {
  const s = sigData(name); if (!s) return null;
  const i = bsr(s.t, t) + 1;
  return i < s.t.length ? s.t[i] : null;
}
function bitsToHex(b) {
  const pad = (4 - b.length % 4) % 4;
  b = (b[0] === "x" || b[0] === "z" ? b[0] : "0").repeat(pad) + b;
  let o = "";
  for (let i = 0; i < b.length; i += 4) {
    const g = b.slice(i, i + 4);
    o += g.includes("x") ? "x" : g.includes("z") ? "z" : parseInt(g, 2).toString(16);
  }
  return o.replace(/^0+(?=.)/, "");
}
function fmtVal(name, raw, radix) {
  if (raw === null || raw === undefined) return "";
  if (raw[0] === "r" || raw[0] === "s") return raw.slice(1);
  const s = sigData(name); const w = s ? s.w : raw.length;
  if (w === 1) return raw;
  radix = radix || "auto";
  const clean = !/[xz]/.test(raw);
  if (radix === "auto" && s && s.e !== null && s.e !== undefined && clean) {
    const n = parseInt(raw, 2); const nm = D.enums[s.e][String(n)]; if (nm) return nm;
  }
  if (radix === "bin") return raw;
  if (radix === "dec" && clean) return raw.length > 52 ? BigInt("0b" + raw).toString() : String(parseInt(raw, 2));
  return bitsToHex(raw);
}
function valAt(name, t, before, radix) { return fmtVal(name, rawAt(name, t, before), radix); }
function short(name, ctx) { const p = (ctx || "") + "."; return ctx && name.startsWith(p) ? name.slice(p.length) : name; }
function leaf(name) { return name.slice(name.lastIndexOf(".") + 1); }
function scopeOf(name) { return name.slice(0, name.lastIndexOf(".")); }

// ---------------------------------------------------------------- state
const S = {
  rows: [], sel: -1, cursor: 0, t0: 0, t1: Math.max(1, D.meta.end), ctxInst: null,
  file: null, fileLine: null, hist: [], hpos: -1, net: null, bookmarks: store("bookmarks") || [],
  hlLines: new Set(), covTest: 0,
};
const ALL_SIGS = Object.keys(D.sigs).sort();

function navigate(opts, noHist) {
  if (opts.time !== undefined && opts.time !== null) setCursor(opts.time, true);
  if (opts.net) selectNet(opts.net, true);
  if (!noHist) pushHist();
  redraw();
}
function pushHist() {
  const h = {t: S.cursor, net: S.net};
  const top = S.hist[S.hpos];
  if (top && top.t === h.t && top.net === h.net) return;
  S.hist = S.hist.slice(0, S.hpos + 1); S.hist.push(h); S.hpos = S.hist.length - 1;
  renderTT();
}
function histGo(d) {
  const p = S.hpos + d; if (p < 0 || p >= S.hist.length) return;
  S.hpos = p; const h = S.hist[p];
  setCursor(h.t, true); if (h.net) selectNet(h.net, true); redraw(); renderTT();
}

// ---------------------------------------------------------------- rows
function addSignal(name, opts) {
  opts = opts || {};
  if (!D.sigs[name]) { toast("not in the waveform: " + name); return -1; }
  let i = S.rows.findIndex(r => r.type === "sig" && r.name === name);
  if (i < 0) {
    const row = {type: "sig", name, radix: "auto"};
    if (opts.after !== undefined && opts.after >= 0) { S.rows.splice(opts.after + 1, 0, row); i = opts.after + 1; }
    else { S.rows.push(row); i = S.rows.length - 1; }
  }
  if (opts.select !== false) { S.sel = i; S.net = name; }
  saveRows(); return i;
}
function addComment(text) { S.rows.push({type: "comment", text}); }
function addGroup(title, names) {
  const have = new Set(S.rows.filter(r => r.type === "sig").map(r => r.name));
  const list = names.filter(n => D.sigs[n] && !have.has(n));
  if (!list.length) { toast("already shown (or not in the waveform)"); return; }
  addComment(title); list.forEach(n => S.rows.push({type: "sig", name: n, radix: "auto"}));
  saveRows(); redraw();
}
function saveRows() {
  // lanes are saved by name: indices can change when the page is rebuilt
  store("rows", S.rows.map(r => r.type === "txn" ? {type: "txn", sname: D.txn[r.s].name}
    : r.type === "assert" ? {type: "assert", aname: D.asserts[r.a].file + ":" + D.asserts[r.a].line, k: r.k} : r));
}
function loadRows(saved) {
  return saved.map(r => {
    if (r.type === "txn") { const s = D.txn.findIndex(x => x.name === r.sname); return s >= 0 ? {type: "txn", s} : null; }
    if (r.type === "assert") { const a = D.asserts.findIndex(x => x.file + ":" + x.line === r.aname); return a >= 0 ? {type: "assert", a, k: r.k || 0} : null; }
    return r.type !== "sig" || D.sigs[r.name] ? r : null;
  }).filter(Boolean);
}
function selectNet(name, quiet) {
  S.net = name;
  const i = S.rows.findIndex(r => r.type === "sig" && r.name === name);
  if (i >= 0) S.sel = i;
  const inst = scopeOf(name); if (D.sch[inst]) S.ctxInst = inst;
  renderDrivers(); renderWhy(); if (activeBottom() === "sch") renderSchematic();
  if (!quiet) redraw();
}
function setCursor(t, quiet) {
  S.cursor = Math.max(0, Math.min(D.meta.end, Math.round(t)));
  $("#timebox").value = fmtTime(S.cursor).replace(" ", "");
  if (S.cursor < S.t0 || S.cursor > S.t1) { const w = S.t1 - S.t0; S.t0 = Math.max(0, S.cursor - w / 2); S.t1 = S.t0 + w; }
  if (!quiet) { renderWhy(); renderDrivers(); redraw(); }
  else { renderWhy(); renderDrivers(); }
  markTxnRows();
}

// ---------------------------------------------------------------- wave drawing
const axis = $("#axis"), wave = $("#wave"), names = $("#names");
function css(v) { return getComputedStyle(document.documentElement).getPropertyValue(v).trim(); }
function fitCanvas(c, h) {
  const dpr = window.devicePixelRatio || 1, w = c.parentElement.clientWidth - (c === axis ? $("#cursorinfo").offsetWidth : names.offsetWidth);
  c.style.width = w + "px"; c.style.height = h + "px"; c.width = Math.max(1, w * dpr); c.height = Math.max(1, h * dpr);
  const g = c.getContext("2d"); g.setTransform(dpr, 0, 0, dpr, 0, 0); return [g, w];
}
function x2t(x, w) { return S.t0 + (S.t1 - S.t0) * x / w; }
function t2x(t, w) { return (t - S.t0) * w / (S.t1 - S.t0); }
function niceStep(span, px) {
  const raw = span / Math.max(1, px / 90), p = Math.pow(10, Math.floor(Math.log10(raw)));
  for (const m of [1, 2, 5, 10]) if (m * p >= raw) return m * p; return 10 * p;
}
function redraw() { drawAxis(); drawNames(); drawWave(); }
function drawAxis() {
  const [g, w] = fitCanvas(axis, 24);
  g.fillStyle = css("--panel"); g.fillRect(0, 0, w, 24);
  g.strokeStyle = css("--line"); g.fillStyle = css("--muted"); g.font = "11px " + css("--mono");
  const step = niceStep(S.t1 - S.t0, w);
  for (let t = Math.ceil(S.t0 / step) * step; t <= S.t1; t += step) {
    const x = t2x(t, w); g.beginPath(); g.moveTo(x + .5, 16); g.lineTo(x + .5, 24); g.stroke(); g.fillText(fmtTime(t), x + 3, 12);
  }
  const cx = t2x(S.cursor, w); g.fillStyle = css("--cursor"); g.fillRect(cx - 1, 0, 2, 24);
  $("#cursorinfo").textContent = "cursor " + fmtTime(S.cursor);
}
function drawNames() {
  const html = S.rows.map((r, i) => {
    const sel = i === S.sel ? " sel" : "";
    if (r.type === "comment") return `<div class="row comment${sel}" data-i="${i}">${esc(r.text)}</div>`;
    if (r.type === "assert") { const a = D.asserts[r.a]; return `<div class="row lane${sel}" data-i="${i}" title="${esc(a.text)}">&#9670; ${esc(a.label || a.kind)}</div>`; }
    if (r.type === "txn") { const s = D.txn[r.s]; return `<div class="row lane${sel}" data-i="${i}">&#9636; ${esc(s.name)}</div>`; }
    const v = valAt(r.name, S.cursor, false, r.radix);
    return `<div class="row${sel}" data-i="${i}" title="${esc(r.name)}"><span>${esc(short(r.name, S.rowCtx(r.name)))}</span><span class="v">${esc(v)}</span></div>`;
  }).join("");
  names.innerHTML = html || `<div class="pad muted">Add signals: double-click one in the Design tab, click a name in the Source view, or type in "Add signal".</div>`;
}
S.rowCtx = name => { const parts = name.split("."); return parts.length > 3 ? parts.slice(0, -2).join(".") : ""; };
function drawWave() {
  const h = Math.max(S.rows.length * RH, $("#wavescroll").clientHeight - 2);
  const [g, w] = fitCanvas(wave, h);
  g.fillStyle = css("--panel"); g.fillRect(0, 0, w, h);
  const step = niceStep(S.t1 - S.t0, w); g.strokeStyle = css("--grid");
  for (let t = Math.ceil(S.t0 / step) * step; t <= S.t1; t += step) { const x = Math.round(t2x(t, w)) + .5; g.beginPath(); g.moveTo(x, 0); g.lineTo(x, h); g.stroke(); }
  const colors = {wave: css("--wave"), bus: css("--bus"), x: css("--x"), z: css("--z"), text: css("--text"), ok: css("--ok"), bad: css("--bad"), muted: css("--muted"), accent2: css("--accent2"), sel: css("--sel"), warn: css("--warn"), cursor: css("--cursor")};
  g.font = "11px " + css("--mono");
  S.rows.forEach((r, i) => {
    const y = i * RH;
    if (i === S.sel) { g.fillStyle = colors.sel; g.globalAlpha = .5; g.fillRect(0, y, w, RH); g.globalAlpha = 1; }
    if (r.type === "sig") drawSig(g, w, y, r, colors);
    else if (r.type === "assert") drawAssert(g, w, y, r, colors);
    else if (r.type === "txn") drawTxn(g, w, y, r, colors);
  });
  const cx = Math.round(t2x(S.cursor, w)) + .5; g.strokeStyle = css("--cursor"); g.lineWidth = 1.5;
  g.beginPath(); g.moveTo(cx, 0); g.lineTo(cx, h); g.stroke(); g.lineWidth = 1;
  S.bookmarks.forEach(b => { const x = Math.round(t2x(b.t, w)) + .5; if (x < 0 || x > w) return; g.strokeStyle = colors.accent2; g.setLineDash([3, 3]); g.beginPath(); g.moveTo(x, 0); g.lineTo(x, h); g.stroke(); g.setLineDash([]); });
}
function drawSig(g, w, y, r, c) {
  const s = sigData(r.name); if (!s) return;
  const top = y + 4, bot = y + RH - 4, mid = (top + bot) / 2;
  let i = Math.max(0, bsr(s.t, S.t0));
  const pxPerT = w / (S.t1 - S.t0);
  for (; i < s.t.length; i++) {
    const ta = s.t[i]; if (ta > S.t1) break;
    const tb = i + 1 < s.t.length ? s.t[i + 1] : D.meta.end;
    let xa = Math.max(0, t2x(ta, w)), xb = Math.min(w, t2x(tb, w));
    if (xb - xa < 1 && i + 1 < s.t.length && (s.t[i + 1] - ta) * pxPerT < 1) {
      // dense: skip ahead to the next change at least one pixel away
      let j = i; const lim = ta + 1 / pxPerT;
      while (j + 1 < s.t.length && s.t[j + 1] < lim) j++;
      g.fillStyle = s.w === 1 ? c.wave : c.bus; g.fillRect(xa, top, Math.max(1, t2x(s.t[Math.min(j + 1, s.t.length - 1)], w) - xa), bot - top);
      i = j; continue;
    }
    const v = s.v[i];
    if (s.w === 1) {
      const col = v === "x" ? c.x : v === "z" ? c.z : c.wave; g.strokeStyle = col;
      const yy = v === "1" ? top : v === "0" ? bot : mid;
      if (v === "x") { g.fillStyle = c.x; g.globalAlpha = .25; g.fillRect(xa, top, xb - xa, bot - top); g.globalAlpha = 1; }
      g.beginPath(); g.moveTo(xa, yy); g.lineTo(xb, yy); g.stroke();
      if (i + 1 < s.t.length && s.t[i + 1] <= S.t1) {
        const nv = s.v[i + 1], ny = nv === "1" ? top : nv === "0" ? bot : mid;
        g.beginPath(); g.moveTo(xb, yy); g.lineTo(xb, ny); g.stroke();
      }
    } else {
      const bad = /[xz]/.test(v); g.strokeStyle = bad ? c.x : c.bus;
      const k = Math.min(3, (xb - xa) / 2);
      g.beginPath(); g.moveTo(xa, mid); g.lineTo(xa + k, top); g.lineTo(xb - k, top); g.lineTo(xb, mid); g.lineTo(xb - k, bot); g.lineTo(xa + k, bot); g.closePath(); g.stroke();
      if (bad) { g.fillStyle = c.x; g.globalAlpha = .15; g.fill(); g.globalAlpha = 1; }
      const txt = fmtVal(r.name, v, r.radix), room = xb - xa - 8;
      if (room > 10) { g.fillStyle = c.text; let t2 = txt; while (t2.length > 1 && g.measureText(t2).width > room) t2 = t2.slice(0, -2) + "…"; if (g.measureText(t2).width <= room) g.fillText(t2, xa + 5, mid + 4); }
    }
  }
}
function drawAssert(g, w, y, r, c) {
  const a = D.asserts[r.a], ia = a.instances[r.k || 0]; if (!ia) return;
  const top = y + 5, bot = y + RH - 5;
  (ia.spans || []).forEach(([t0, t1, st]) => {
    if (t1 === null) t1 = D.meta.end; if (t1 < S.t0 || t0 > S.t1) return;
    const xa = Math.max(0, t2x(t0, w)), xb = Math.min(w, Math.max(t2x(t1, w), xa + 2));
    g.fillStyle = st === "pass" ? c.ok : st === "fail" ? c.bad : c.muted; g.globalAlpha = .55; g.fillRect(xa, top, xb - xa, bot - top); g.globalAlpha = 1;
  });
  const marks = new Set([...(ia.failures || []), ...(ia.log_failures || [])]);
  marks.forEach(t => { const x = t2x(t, w); if (x < -5 || x > w + 5) return; g.fillStyle = c.bad; g.beginPath(); g.moveTo(x, y + 3); g.lineTo(x + 5, y + RH - 3); g.lineTo(x - 5, y + RH - 3); g.closePath(); g.fill(); });
}
function drawTxn(g, w, y, r, c) {
  const st = D.txn[r.s]; const top = y + 3, bot = y + RH - 3;
  const items = st.items; let i = 0;
  for (; i < items.length && items[i][1] < S.t0; i++);
  for (; i < items.length; i++) {
    const [t0, t1, label] = items[i]; if (t0 > S.t1) break;
    const xa = Math.max(0, t2x(t0, w)), xb = Math.min(w, t2x(t1, w));
    g.fillStyle = i % 2 ? c.accent2 : c.bus; g.globalAlpha = .18; g.fillRect(xa, top, Math.max(1, xb - xa), bot - top); g.globalAlpha = 1;
    const picked = S.txnSel && S.txnSel.s === r.s && S.txnSel.i === i;
    g.strokeStyle = picked ? c.cursor : i % 2 ? c.accent2 : c.bus; g.lineWidth = picked ? 2.5 : 1;
    g.strokeRect(xa + .5, top + .5, Math.max(1, xb - xa - 1), bot - top - 1); g.lineWidth = 1;
    if (xb - xa > 24) { g.fillStyle = c.text; let t2 = String(label); const room = xb - xa - 6; while (t2.length > 1 && g.measureText(t2).width > room) t2 = t2.slice(0, -2) + "…"; if (g.measureText(t2).width <= room) g.fillText(t2, xa + 3, bot - 4); }
  }
}

// ---------------------------------------------------------------- wave interaction
names.addEventListener("click", e => {
  const el = e.target.closest(".row"); if (!el) return;
  const i = +el.dataset.i, r = S.rows[i]; S.sel = i;
  if (r.type === "sig") { selectNet(r.name, true); pushHist(); $("#radix").value = r.radix; }
  if (r.type === "assert") openAssert(r.a, false);
  if (r.type === "txn") showStream(r.s);
  redraw();
});
names.addEventListener("dblclick", e => {
  const el = e.target.closest(".row"); if (!el) return; const r = S.rows[+el.dataset.i];
  if (r.type === "sig") { const n = D.nets[r.name]; if (n && n[2]) openSource(n[2], n[3], scopeOf(r.name)); }
});
wave.addEventListener("click", e => {
  const rect = wave.getBoundingClientRect(); const t = x2t(e.clientX - rect.left, rect.width);
  const i = Math.floor((e.clientY - rect.top) / RH);
  if (i >= 0 && i < S.rows.length) { S.sel = i; const r = S.rows[i]; if (r.type === "sig") S.net = r.name; }
  // a transaction lane: select the transaction under the mouse (cursor to its start)
  const lane = S.rows[i];
  if (lane && lane.type === "txn") {
    const tol = (S.t1 - S.t0) / rect.width * 4, hit = txnAt(D.txn[lane.s], t, tol);
    if (hit.length) { showStream(lane.s); selectTxn(lane.s, hit[hit.length - 1], true); return; }
  }
  // snap to a nearby change of the clicked signal
  let tt = t; const r = S.rows[i];
  if (r && r.type === "sig") { const s = sigData(r.name), px = (S.t1 - S.t0) / rect.width * 5; const k = bsr(s.t, t); for (const j of [k, k + 1]) if (j >= 0 && j < s.t.length && Math.abs(s.t[j] - t) < px) tt = s.t[j]; }
  setCursor(tt, true); pushHist(); if (r && r.type === "sig") selectNet(r.name, true); redraw();
});
$("#wavescroll").addEventListener("wheel", e => {
  if (!(e.ctrlKey || e.metaKey || e.shiftKey)) return;
  e.preventDefault(); const rect = wave.getBoundingClientRect(); const w = rect.width;
  if (e.shiftKey && !e.ctrlKey) { const d = (S.t1 - S.t0) * (e.deltaY || e.deltaX) / w; pan(d); return; }
  const t = x2t(e.clientX - rect.left, w); zoom(e.deltaY < 0 ? 0.8 : 1.25, t);
}, {passive: false});
function zoom(f, about) {
  about = about ?? S.cursor; let span = Math.max(4, (S.t1 - S.t0) * f);
  span = Math.min(span, Math.max(1, D.meta.end) * 1.05);
  const frac = (about - S.t0) / (S.t1 - S.t0); S.t0 = about - span * frac; S.t1 = S.t0 + span;
  if (S.t0 < 0) { S.t1 -= S.t0; S.t0 = 0; } redraw();
}
function pan(d) { const span = S.t1 - S.t0; S.t0 = Math.max(0, S.t0 + d); S.t1 = S.t0 + span; redraw(); }
let drag = null;
axis.addEventListener("mousedown", e => { drag = {x: e.clientX, t0: S.t0}; });
window.addEventListener("mousemove", e => { if (!drag) return; const w = axis.clientWidth; const d = (drag.x - e.clientX) * (S.t1 - S.t0) / w; const span = S.t1 - S.t0; S.t0 = Math.max(0, drag.t0 + d); S.t1 = S.t0 + span; redraw(); });
window.addEventListener("mouseup", () => { drag = null; });
$("#zin").onclick = () => zoom(0.5); $("#zout").onclick = () => zoom(2);
$("#zfit").onclick = () => { S.t0 = 0; S.t1 = Math.max(1, D.meta.end); redraw(); };
function edge(dir) {
  const r = S.rows[S.sel]; if (!r || r.type !== "sig") { toast("select a signal first"); return; }
  const t = dir > 0 ? nextChange(r.name, S.cursor) : lastChange(r.name, S.cursor, true);
  if (t === null) { toast("no more changes"); return; }
  setCursor(t, true); pushHist(); redraw();
}
$("#eprev").onclick = () => edge(-1); $("#enext").onclick = () => edge(1);
$("#radix").onchange = () => { const r = S.rows[S.sel]; if (r && r.type === "sig") { r.radix = $("#radix").value; saveRows(); redraw(); } };
$("#rowdel").onclick = () => { if (S.sel >= 0) { S.rows.splice(S.sel, 1); S.sel = Math.min(S.sel, S.rows.length - 1); saveRows(); redraw(); } };
$("#rowclr").onclick = () => { S.rows = []; S.sel = -1; saveRows(); redraw(); };
function moveRow(d) { const i = S.sel, j = i + d; if (i < 0 || j < 0 || j >= S.rows.length) return; [S.rows[i], S.rows[j]] = [S.rows[j], S.rows[i]]; S.sel = j; saveRows(); redraw(); }
$("#rowup").onclick = () => moveRow(-1); $("#rowdn").onclick = () => moveRow(1);
document.addEventListener("keydown", e => {
  if (e.target.matches("input, select, textarea")) return;
  if (e.altKey && e.key === "ArrowLeft") { histGo(-1); e.preventDefault(); return; }
  if (e.altKey && e.key === "ArrowRight") { histGo(1); e.preventDefault(); return; }
  if (e.key === "ArrowLeft") { edge(-1); e.preventDefault(); }
  else if (e.key === "ArrowRight") { edge(1); e.preventDefault(); }
  else if (e.key === "ArrowUp") { if (S.sel > 0) { S.sel--; const r = S.rows[S.sel]; if (r.type === "sig") selectNet(r.name, true); redraw(); } e.preventDefault(); }
  else if (e.key === "ArrowDown") { if (S.sel < S.rows.length - 1) { S.sel++; const r = S.rows[S.sel]; if (r.type === "sig") selectNet(r.name, true); redraw(); } e.preventDefault(); }
  else if (e.key === "+" || e.key === "=") zoom(0.5);
  else if (e.key === "-") zoom(2);
  else if (e.key === "f" || e.key === "F") $("#zfit").click();
  else if (e.key === "Delete") $("#rowdel").click();
});
$("#back").onclick = () => histGo(-1); $("#fwd").onclick = () => histGo(1);
$("#timebox").addEventListener("keydown", e => { if (e.key === "Enter") { const t = parseTime(e.target.value); if (t === null) toast("time like 355ns, 1.2us or 355000"); else { setCursor(t, true); pushHist(); redraw(); } } });
$("#find").addEventListener("change", e => {
  const q = e.target.value.trim(); if (!q) return;
  let hit = D.sigs[q] ? q : ALL_SIGS.find(n => n.endsWith("." + q)) || ALL_SIGS.find(n => n.includes(q));
  if (!hit) { toast("no signal matching " + q); return; }
  addSignal(hit); selectNet(hit, true); e.target.value = ""; redraw();
});
$("#siglist").innerHTML = ALL_SIGS.slice(0, 5000).map(n => `<option value="${esc(n)}">`).join("");
$("#bmadd").onclick = () => { const label = prompt("Bookmark label", fmtTime(S.cursor)); if (label === null) return; S.bookmarks.push({t: S.cursor, label}); store("bookmarks", S.bookmarks); renderBookmarks(); redraw(); };
$("#bmlist").onchange = e => { const v = e.target.value; if (v !== "") { setCursor(+v, true); pushHist(); redraw(); } e.target.value = ""; };
function renderBookmarks() { $("#bmlist").innerHTML = `<option value="">Bookmarks (${S.bookmarks.length})</option>` + S.bookmarks.map(b => `<option value="${b.t}">${esc(b.label)} @ ${fmtTime(b.t)}</option>`).join(""); }
$("#theme").onclick = () => { const r = document.documentElement; const dark = r.dataset.theme ? r.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches; r.dataset.theme = dark ? "light" : "dark"; store("theme", r.dataset.theme); redraw(); if (activeBottom() === "sch") renderSchematic(); };
(() => { const th = store("theme"); if (th) document.documentElement.dataset.theme = th; })();
let split = null;
$("#split").addEventListener("mousedown", e => { split = {y: e.clientY, h: $("#wavepane").offsetHeight}; e.preventDefault(); });
window.addEventListener("mousemove", e => { if (!split) return; $("#wavepane").style.height = Math.max(120, split.h + e.clientY - split.y) + "px"; redraw(); });
window.addEventListener("mouseup", () => { split = null; });
window.addEventListener("resize", () => { redraw(); if (activeBottom() === "sch") renderSchematic(); });

// ---------------------------------------------------------------- tabs
function tabs(navSel, onShow) {
  $$(navSel + " button").forEach(b => b.onclick = () => {
    $$(navSel + " button").forEach(x => x.classList.toggle("on", x === b));
    const box = $(navSel).parentElement;
    $$(":scope > .tabbody", box).forEach(s => s.classList.toggle("on", s.id === "tab-" + b.dataset.tab));
    onShow && onShow(b.dataset.tab);
  });
}
function showTab(navSel, name) { const b = $(`${navSel} button[data-tab="${name}"]`); if (b) b.click(); }
function activeBottom() { const b = $("#btabs button.on"); return b && b.dataset.tab; }
tabs("#ltabs");
tabs("#btabs", t => { if (t === "sch") renderSchematic(); if (t === "log") renderLog(); if (t === "tt") renderTT(); });

// ---------------------------------------------------------------- design tab
function renderHier() {
  const kids = {}; D.insts.forEach(i => { (kids[i.parent] = kids[i.parent] || []).push(i); });
  const node = i => `<li><span class="n${S.ctxInst === i.path ? " sel" : ""}" data-p="${esc(i.path)}">${esc(leaf(i.path))} <span class="muted">${esc(i.module)}</span></span>` +
    (kids[i.path] ? `<ul>${kids[i.path].map(node).join("")}</ul>` : "") + "</li>";
  const roots = kids[null] || [];
  const inst = S.ctxInst || (roots[0] && roots[0].path);
  const sigs = ALL_SIGS.filter(n => scopeOf(n) === inst);
  $("#tab-hier").innerHTML = `<div class="tree"><ul>${roots.map(node).join("")}</ul></div>
    <h4>Signals of ${esc(inst || "")}</h4><div class="muted">Double-click: add to the waveform</div>
    <div class="siglist">${sigs.map(n => `<div data-n="${esc(n)}" title="${esc(n)}"><span>${esc(leaf(n))}</span><span class="muted">${D.nets[n] && D.nets[n][4] && D.nets[n][4] !== "none" ? D.nets[n][4] : ""}</span><span class="muted" style="margin-left:auto">${sigData(n).w > 1 ? "[" + sigData(n).w + "]" : ""}</span></div>`).join("")}</div>
    <h4>Run</h4><div class="kv"><span class="muted">waveform</span><span class="mono">${esc(D.meta.vcd)}</span><span class="muted">netlist</span><span class="mono">${esc(D.meta.tree)}</span><span class="muted">end</span><span>${fmtTime(D.meta.end)}</span><span class="muted">built</span><span>${esc(D.meta.generated)} (ods ${esc(D.meta.version)})</span></div>`;
  $$("#tab-hier .tree .n").forEach(el => {
    el.onclick = () => { S.ctxInst = el.dataset.p; renderHier(); const i = D.insts.find(x => x.path === el.dataset.p); if (i && i.file) openSource(i.file, i.line, i.path); if (activeBottom() === "sch") renderSchematic(); };
  });
  $$("#tab-hier .siglist div").forEach(el => {
    el.onclick = () => selectNet(el.dataset.n);
    el.ondblclick = () => { addSignal(el.dataset.n); selectNet(el.dataset.n, true); pushHist(); redraw(); };
  });
}

// ---------------------------------------------------------------- source view
const KW = new Set("module endmodule input output inout logic wire reg bit int integer always always_ff always_comb always_latch assign begin end if else case casez casex endcase default unique priority for while repeat forever initial final function endfunction task endtask return parameter localparam typedef enum struct packed import posedge negedge or and not generate endgenerate genvar interface endinterface modport package endpackage class endclass extends virtual automatic static assert assume cover property sequence disable iff".split(" "));
function lineCoverage(fid) {
  const out = {}; if (!D.cov) return out;
  D.cov.points.forEach(p => { if (p[1] !== fid || (p[0] !== "line" && p[0] !== "branch")) return; const c = p[6][S.covTest]; const o = out[p[3]] || (out[p[3]] = {hit: 0, miss: 0, max: 0}); if (c > 0) o.hit++; else o.miss++; o.max = Math.max(o.max, c); });
  return out;
}
function instancesOfFile(fid) { return D.insts.filter(i => i.file === fid).map(i => i.path); }
function highlightLine(text, ctx) {
  let out = "", i = 0;
  const ci = text.indexOf("//");
  const code = ci >= 0 ? text.slice(0, ci) : text, cm = ci >= 0 ? text.slice(ci) : "";
  const re = /("(?:\\.|[^"\\])*")|([A-Za-z_][A-Za-z0-9_$]*)|([^"A-Za-z_]+)/g; let m;
  while ((m = re.exec(code))) {
    if (m[1]) out += `<span class="st">${esc(m[1])}</span>`;
    else if (m[2]) {
      const w = m[2], prev = code.slice(Math.max(0, m.index - 1), m.index);
      if (KW.has(w)) out += `<span class="kw">${w}</span>`;
      else if (ctx && prev !== "." && D.sigs[ctx + "." + w]) out += `<span class="id" data-n="${esc(ctx + "." + w)}">${w}</span>`;
      else if (ctx && prev === ".") {
        const before = code.slice(0, m.index - 1).match(/([A-Za-z_]\w*)$/);
        const full = before ? ctx + "." + before[1] + "." + w : null;
        out += full && D.sigs[full] ? `<span class="id" data-n="${esc(full)}">${w}</span>` : esc(w);
      } else out += esc(w);
    } else out += esc(m[3]);
    i++;
  }
  return out + (cm ? `<span class="cm">${esc(cm)}</span>` : "");
}
function openSource(fid, line, inst) {
  if (!D.files[fid]) { toast("source not embedded: " + fid); return; }
  S.file = fid; S.fileLine = line;
  const insts = instancesOfFile(fid);
  if (inst && (insts.includes(inst) || D.sch[inst])) S.srcCtx = inst;
  else if (!S.srcCtx || !insts.includes(S.srcCtx)) S.srcCtx = insts[0] || null;
  renderSource(); showTab("#btabs", "src");
  const row = $(`#tab-src tr[data-l="${line}"]`); if (row) row.scrollIntoView({block: "center"});
}
function renderSource() {
  const f = D.files[S.file]; if (!f) { $("#tab-src").innerHTML = `<div class="pad muted">Click a declaration, a driver or an instance to open its source here. Click a name in the source to add its signal to the waveform.</div>`; return; }
  const cov = lineCoverage(S.file), ctx = S.srcCtx, insts = instancesOfFile(S.file);
  const amarks = {}; D.asserts.forEach(a => { if (a.file === S.file) { const f = a.instances.reduce((s, x) => s + (x.fail || 0) + (x.log_failures || []).length, 0); amarks[a.line] = f ? "&#9888;" : "&#10003;"; } });
  const rows = f.lines.map((t, k) => {
    const ln = k + 1, c = cov[ln]; const cls = [S.hlLines.has(S.file + ":" + ln) ? "hl" : "", ln === S.fileLine ? "cur" : ""].join(" ");
    const cv = c ? `<td class="cv ${c.miss ? "miss" : "hit"}" title="${c.hit} hit, ${c.miss} missed point(s)">${c.max}</td>` : `<td class="cv"></td>`;
    return `<tr data-l="${ln}" class="${cls}"><td class="ln">${ln}</td>${cv}<td class="mk">${amarks[ln] || ""}</td><td>${highlightLine(t, ctx)}</td></tr>`;
  }).join("");
  const sel = insts.length > 1 ? `<select id="srcctx">${insts.map(p => `<option ${p === ctx ? "selected" : ""}>${esc(p)}</option>`).join("")}</select>` : `<span class="mono">${esc(ctx || "")}</span>`;
  const files = Object.entries(D.files).map(([k, v]) => `<option value="${k}" ${k === S.file ? "selected" : ""}>${esc(v.name)}</option>`).join("");
  $("#tab-src").innerHTML = `<div class="srcbar"><select id="srcfile">${files}</select><span class="muted">instance</span>${sel}<span class="muted">${D.cov ? "count column: line/branch coverage hits" : ""}</span></div><table>${rows}</table>`;
  $("#srcfile").onchange = e => openSource(e.target.value, 1);
  if ($("#srcctx")) $("#srcctx").onchange = e => { S.srcCtx = e.target.value; renderSource(); };
  $$("#tab-src .id").forEach(el => {
    el.title = el.dataset.n + " = " + valAt(el.dataset.n, S.cursor);
    el.onclick = () => { addSignal(el.dataset.n); selectNet(el.dataset.n, true); pushHist(); redraw(); toast(leaf(el.dataset.n) + " added to the waveform"); };
  });
}

// ---------------------------------------------------------------- drivers
function drvRow(id) {
  const d = D.drv[id];
  return {id, kind: d[0], inst: d[1], file: d[2], line: d[3], eline: d[4], text: d[5], targets: d[6], sources: d[7], conds: d[8], clocks: d[9], proc: d[10]};
}
function chip(name, ctx, t, before, changed) {
  const v = valAt(name, t ?? S.cursor, before);
  return `<span class="chip${changed ? " chg" : ""}" data-n="${esc(name)}" title="${esc(name)}">${esc(short(name, ctx))}${v !== "" ? ` = <span class="cv">${esc(v)}</span>` : ""}</span>`;
}
function bindChips(el) {
  $$(".chip[data-n]", el).forEach(c => c.onclick = e => { const n = c.dataset.n; if (e.shiftKey || e.ctrlKey) { addSignal(n); } selectNet(n, true); pushHist(); redraw(); });
  $$(".loc[data-f]", el).forEach(c => c.onclick = () => { const ls = (c.dataset.hl || "").split(",").filter(Boolean); S.hlLines = new Set(ls.map(x => c.dataset.f + ":" + x)); openSource(c.dataset.f, +c.dataset.l, c.dataset.i); });
}
function locLink(file, line, inst, label, hl) {
  if (!file) return `<span class="muted">${esc(label || "")}</span>`;
  const name = D.files[file] ? D.files[file].name : file;
  return `<span class="loc" data-f="${esc(file)}" data-l="${line}" data-i="${esc(inst || "")}" data-hl="${hl || line}">${esc(label || name + ":" + line)}</span>`;
}
function groupBy(ids) {
  const g = new Map();
  ids.forEach(id => { const d = drvRow(id); const k = d.proc + "|" + d.inst; if (!g.has(k)) g.set(k, []); g.get(k).push(d); });
  return Array.from(g.values());
}
function renderDrivers() {
  const box = $("#tab-drv"), name = S.net;
  if (!name) { box.innerHTML = `<div class="muted">Select a signal to see what drives it and what it drives.</div>`; return; }
  const n = D.nets[name], ctx = scopeOf(name);
  if (!n) { box.innerHTML = `<h3 class="mono">${esc(name)}</h3><div class="muted">Not in the netlist (a waveform-only signal).</div>`; return; }
  const [dIds, lIds, df, dl, dir] = n;
  let h = `<h3 class="mono">${esc(name)} = <span class="ok">${esc(valAt(name, S.cursor))}</span></h3>
    <div class="muted">${esc(dir && dir !== "none" ? dir + " port, " : "")}declared ${locLink(df, dl, ctx)} &middot; at ${fmtTime(S.cursor)}
    <button id="addins">+ drivers' inputs</button> <button id="addloads">+ loads</button> <button id="conein">Fan-in schematic</button></div>`;
  h += `<h4>Drivers (${dIds.length})</h4>`;
  if (!dIds.length) h += `<div class="muted">None in the netlist: a top-level input, or set outside it.</div>`;
  groupBy(dIds).forEach(ds => {
    const d0 = ds[0]; const ins = new Map();
    ds.forEach(d => { d.sources.forEach(x => ins.set(x, "data")); d.conds.forEach(x => { if (!ins.has(x)) ins.set(x, "cond"); }); d.clocks.forEach(x => ins.set(x, "clock")); });
    h += `<div class="card"><div><b>${esc(d0.proc)}</b> <span class="muted">in ${esc(d0.inst)}</span></div>` +
      ds.sort((a, b) => a.line - b.line).map(d => `<div class="stmt">${locLink(d.file, d.line, d.inst, null, rangeList(d.line, d.eline))} ${esc(d.text)}</div>`).join("") +
      `<div>${Array.from(ins).filter(([x]) => x !== name).map(([x, role]) => chip(x, ctx) + (role !== "data" ? `<span class="muted">${role}</span> ` : "")).join("")}</div></div>`;
  });
  h += `<h4>Loads (${groupBy(lIds).length} blocks)</h4>`;
  groupBy(lIds).forEach(ds => {
    const d0 = ds[0]; const outs = new Set(); ds.forEach(d => d.targets.forEach(t => outs.add(t)));
    h += `<div class="card"><div><b>${esc(d0.proc)}</b> <span class="muted">in ${esc(d0.inst)}</span> ${locLink(d0.file, d0.line, d0.inst)}</div><div>&rarr; ${Array.from(outs).map(x => chip(x, ctx)).join("")}</div></div>`;
  });
  box.innerHTML = h; bindChips(box);
  $("#addins").onclick = () => { const s = new Set(); dIds.forEach(id => { const d = drvRow(id); [...d.sources, ...d.conds, ...d.clocks].forEach(x => x !== name && s.add(x)); }); addSignal(name, {select: true}); addGroup("-- inputs of " + leaf(name) + "'s drivers", Array.from(s)); };
  $("#addloads").onclick = () => { const s = new Set(); lIds.forEach(id => drvRow(id).targets.forEach(x => x !== name && s.add(x))); addSignal(name, {select: true}); addGroup("-- driven from " + leaf(name), Array.from(s)); };
  $("#conein").onclick = () => { S.schMode = "cone"; showTab("#btabs", "sch"); };
}
function rangeList(a, b) { const o = []; for (let i = a; i <= (b || a) && o.length < 20; i++) o.push(i); return o.join(","); }

// ---------------------------------------------------------------- why (cause chain)
function causeAt(name, t) {
  const rows = D.causes[name]; if (!rows) return null;
  let lo = 0, hi = rows.length - 1, r = null;
  while (lo <= hi) { const m = (lo + hi) >> 1; if (rows[m][0] <= t) { r = rows[m]; lo = m + 1; } else hi = m - 1; }
  return r;
}
function renderWhy() {
  const box = $("#tab-why"), name = S.net;
  if (!name) { box.innerHTML = `<div class="muted">Select a signal: this shows the assignment that gave it its value at the cursor, the decisions that led there, and its sources. Follow a source to step back in time to its cause; Back/Forward (Alt+Left/Right) retrace the steps.</div>`; return; }
  const te = lastChange(name, S.cursor), cur = valAt(name, S.cursor), ctx = scopeOf(name);
  let h = `<h3 class="mono">${esc(name)} = <span class="ok">${esc(cur)}</span></h3>`;
  if (te === null) { box.innerHTML = h + `<div class="muted">Not in the waveform.</div>`; return; }
  const prev = te > 0 ? valAt(name, te, true) : "";
  h += `<div>since ${timeLink(te)}${prev !== "" ? ` (was <span class="mono">${esc(prev)}</span>)` : ""}</div>`;
  const c = causeAt(name, te);
  if (!c || c[0] !== te) {
    const n = D.nets[name], driven = n && n[0].length;
    const first = lastChange(name, te, true) === null, unknown = /[xz]/i.test(rawAt(name, te) || "");
    h += driven && first ? `<div class="muted">The value the run starts with: no assignment had run yet${unknown ? " (X: nothing has written it)" : ""}.</div>` :
      driven ? `<div class="muted">No cause recorded for this change. Command line: <code class="cmd">python3 ${esc(D.meta.ods)} why --tree ${esc(D.meta.tree)} --vcd ${esc(D.meta.vcd)} ${esc(name)} --time ${te}</code></div>` :
      `<div class="muted">No drivers in the netlist: a top-level input or a testbench value.</div>`;
    box.innerHTML = h; bindWhy(box); return;
  }
  const [t, did, sampled, how, decs, ncand, race] = c, d = drvRow(did);
  const at = sampled ? "sampled just before the clock edge at " + fmtTime(t) : "at " + fmtTime(t);
  h += `<div class="card"><div>set by <b>${esc(d.proc)}</b> in ${esc(d.inst)}${sampled ? ` <span class="pill">clock edge</span>` : ""}${how === "value" ? ` <span class="pill">matched by value (timing-controlled code)</span>` : ""}${how === "run?" ? ` <span class="pill bad">uncertain: x values on the way</span>` : ""}${how === "race" ? ` <span class="pill bad" title="The values from before the clock edge do not give this value; the values after it do. Inputs that changed at the same time as the edge reached the flip-flop with their new values: the code that drives them races with the clock.">race at the clock edge</span>` : ""}${ncand > 1 ? ` <span class="pill">1 of ${ncand} candidates</span>` : ""}</div>`;
  h += `<div class="stmt">${locLink(d.file, d.line, d.inst, null, rangeList(d.line, d.eline))} ${esc(d.text)}</div>`;
  if (decs.length) {
    h += `<h4>Decisions on the way</h4>`;
    decs.forEach(k => { const [fn, ln, text, nms, bl] = D.decs[k];
      const fid = Object.keys(D.files).find(f => D.files[f].name === fn);
      h += `<div class="stmt">${fid ? locLink(fid, ln, d.inst) : esc(fn + ":" + ln)} ${esc(text)}<br>&nbsp;&nbsp;${nms.map(x => chip(x, ctx, t, !!sampled)).join("")} ${bl ? `&rarr; line ${bl}` : ""}</div>`; });
  }
  if (race && race.length) {
    h += `<h4>Changed in the same time step as the clock edge</h4><div class="muted">The flip-flop used these with their new values (the code that changed them raced with the edge); the values before the edge do not give the new value.</div>` +
      race.map(x => `<div>${chip(x, ctx, t, false, true)} <span class="muted">was ${esc(valAt(x, t, true))}</span> <button class="go" data-n="${esc(x)}" data-t="${t}">&#8630; why</button></div>`).join("");
  }
  const srcs = Array.from(new Set([...d.sources, ...d.conds])).filter(x => !d.clocks.includes(x));
  h += `<h4>Sources (values ${race && race.length ? "in the waveform before the edge" : at})</h4><div>`;
  srcs.forEach(x => {
    const changed = !sampled && lastChange(x, t) === t;
    const when = sampled ? lastChange(x, t, true) : lastChange(x, t);
    h += `<div>${chip(x, ctx, t, !!sampled, changed)} ${when !== null ? `<button class="go" data-n="${esc(x)}" data-t="${when}" title="Step back to the change that made this value">&#8630; why (${fmtTime(when)})</button>` : `<span class="muted">not in the waveform</span>`}${changed ? ` <span class="warn">changed here: the trigger</span>` : ""}</div>`;
  });
  h += `</div></div>`;
  if (d.clocks.length) h += `<div class="muted">clocked by ${d.clocks.map(x => chip(x, ctx, t)).join("")}</div>`;
  box.innerHTML = h; bindWhy(box);
}
function timeLink(t) { return `<span class="loc tl" data-t="${t}">${fmtTime(t)}</span>`; }
function bindWhy(box) {
  bindChips(box);
  $$(".go", box).forEach(b => b.onclick = () => { const n = b.dataset.n; addSignal(n, {select: true}); setCursor(+b.dataset.t, true); selectNet(n, true); pushHist(); redraw(); });
  $$(".tl", box).forEach(b => b.onclick = () => { setCursor(+b.dataset.t, true); pushHist(); redraw(); });
}

// ---------------------------------------------------------------- schematic
function layout(nodes, edges) {
  const id2 = new Map(nodes.map((n, i) => [n.id, i])); const N = nodes.length;
  const out = Array.from({length: N}, () => []), indeg = new Array(N).fill(0);
  const es = edges.map(e => ({...e, a: id2.get(e.from), b: id2.get(e.to)})).filter(e => e.a !== undefined && e.b !== undefined && e.a !== e.b);
  // break cycles with a DFS
  const state = new Array(N).fill(0);
  const order = nodes.map((n, i) => i).sort((x, y) => (nodes[x].rank0 ?? 1) - (nodes[y].rank0 ?? 1));
  const adj = Array.from({length: N}, () => []); es.forEach((e, k) => adj[e.a].push(k));
  const visit = u => { state[u] = 1; adj[u].forEach(k => { const v = es[k].b; if (state[v] === 1) es[k].back = true; else if (!state[v]) visit(v); }); state[u] = 2; };
  order.forEach(u => { if (!state[u]) visit(u); });
  es.forEach(e => { if (!e.back) { out[e.a].push(e.b); indeg[e.b]++; } });
  const rank = new Array(N).fill(0); const q = []; for (let i = 0; i < N; i++) if (!indeg[i]) q.push(i);
  while (q.length) { const u = q.shift(); out[u].forEach(v => { rank[v] = Math.max(rank[v], rank[u] + 1); if (--indeg[v] === 0) q.push(v); }); }
  nodes.forEach((n, i) => { if (n.rank0 === 0) rank[i] = 0; });
  const maxR = Math.max(0, ...rank.map((r, i) => nodes[i].rank0 === 99 ? 0 : r));
  nodes.forEach((n, i) => { if (n.rank0 === 99) rank[i] = maxR + 1; });
  const layers = []; rank.forEach((r, i) => (layers[r] = layers[r] || []).push(i));
  const pos = new Array(N).fill(0); layers.forEach(L => L && L.forEach((u, k) => pos[u] = k));
  const nb = Array.from({length: N}, () => []); es.forEach(e => { nb[e.a].push(e.b); nb[e.b].push(e.a); });
  for (let it = 0; it < 6; it++) layers.forEach(L => { if (!L) return; const bc = new Map(L.map(u => [u, nbAvg(u)])); L.sort((a, b) => bc.get(a) - bc.get(b)); L.forEach((u, k) => pos[u] = k); });
  function nbAvg(u) { const ps = nb[u].map(v => pos[v]); return ps.length ? ps.reduce((a, b) => a + b, 0) / ps.length : pos[u]; }
  const colW = [], X = [], Y = [];
  layers.forEach((L, r) => { colW[r] = Math.max(60, ...(L || []).map(u => nodes[u].w)); });
  let x = 20; layers.forEach((L, r) => { X[r] = x; x += (colW[r] || 60) + 90; });
  let H = 0;
  layers.forEach((L, r) => { let y = 20; (L || []).forEach(u => { Y[u] = y; y += nodes[u].h + 18; }); H = Math.max(H, y); });
  layers.forEach((L, r) => { if (!L) return; const used = L.reduce((s, u) => s + nodes[u].h + 18, 0); const off = (H - 20 - used) / 2; L.forEach(u => Y[u] += Math.max(0, off)); });
  nodes.forEach((n, i) => { n.x = X[rank[i]]; n.y = Y[i]; });
  return {W: x, H: H + 20, edges: es};
}
function textW(s) { return Math.max(40, s.length * 6.8 + 16); }
function renderSchematic() {
  const box = $("#tab-sch");
  const mode = S.schMode || "inst";
  const bar = `<div class="srcbar"><button data-m="inst" class="${mode === "inst" ? "on" : ""}">Instance</button><button data-m="cone" class="${mode === "cone" ? "on" : ""}">Fan-in of the selected signal</button><button data-m="out" class="${mode === "out" ? "on" : ""}">Fan-out</button>
    <span class="muted" id="schinfo"></span><span class="muted" style="margin-left:auto">Drag: pan. Wheel: zoom. Click a block: source. Click a signal: select it.</span></div>`;
  box.innerHTML = bar + `<svg id="schem" xmlns="http://www.w3.org/2000/svg"></svg>`;
  $$(".srcbar button", box).forEach(b => b.onclick = () => { S.schMode = b.dataset.m; renderSchematic(); });
  const g = mode === "inst" ? instGraph(S.ctxInst || (D.insts[0] && D.insts[0].path)) : coneGraph(S.net, mode === "out" ? "out" : "in", S.schDepth || 2);
  if (!g) { $("#schinfo").textContent = mode === "inst" ? "select an instance" : "select a signal"; return; }
  $("#schinfo").textContent = g.title;
  drawGraph($("#schem"), g);
}
function instGraph(path) {
  const sch = D.sch[path]; if (!sch) return null;
  const nodes = [], edges = [], prod = {}, cons = {};
  const add = (map, net, id) => { (map[net] = map[net] || []).push(id); };
  sch.ports.forEach(([nm, dir]) => {
    const id = "p:" + nm; nodes.push({id, label: nm, kind: "port", w: textW(nm), h: 22, rank0: dir === "input" ? 0 : 99, net: path + "." + nm});
    if (dir === "input") add(prod, path + "." + nm, id); else add(cons, path + "." + nm, id);
  });
  sch.blocks.forEach(([pid, kind, label, f, l, ins, outs]) => {
    const id = "b:" + pid, lab = `${label} :${l}`; nodes.push({id, label: lab, kind: "proc", w: textW(lab), h: 26, file: f, line: l});
    ins.forEach(n => add(cons, n, id)); outs.forEach(n => add(prod, n, id));
  });
  sch.cells.forEach(([nm, mod, pins]) => {
    const id = "c:" + nm, lab = `${nm} : ${mod}`; const ip = pins.filter(p => p[1] !== "output").length, op = pins.length - ip;
    nodes.push({id, label: lab, kind: "cell", w: textW(lab), h: 26 + 6 * Math.max(ip, op) / 3, inst: path + "." + nm});
    pins.forEach(([port, dir, nets]) => nets.forEach(n => { if (dir === "output") add(prod, n, id); else add(cons, n, id); if (dir === "inout") add(prod, n, id); }));
  });
  const pair = new Map();
  Object.keys(prod).forEach(n => (cons[n] || []).forEach(c => prod[n].forEach(p => { if (p === c) return; const k = p + ">" + c; if (!pair.has(k)) pair.set(k, []); pair.get(k).push(n); })));
  pair.forEach((nets, k) => { const [a, b] = k.split(">"); edges.push({from: a, to: b, nets}); });
  return {nodes, edges, title: `${path}: ${sch.blocks.length} processes, ${sch.cells.length} instances, ${sch.ports.length} ports`};
}
function coneGraph(name, dir, depth) {
  if (!name || !D.nets[name]) return null;
  const nodes = new Map(), edges = [];
  const netNode = n => { if (!nodes.has("n:" + n)) nodes.set("n:" + n, {id: "n:" + n, label: short(n, scopeOf(name)), kind: "net", w: textW(short(n, scopeOf(name))), h: 22, net: n}); return "n:" + n; };
  const blk = d => { const k = "d:" + d.proc + "|" + d.inst; if (!nodes.has(k)) { const lab = d.proc.split(" @ ")[0] + " :" + (d.line || ""); nodes.set(k, {id: k, label: lab, kind: d.kind === "port" ? "cell" : "proc", w: textW(lab), h: 26, file: d.file, line: d.line, inst: d.inst}); } return k; };
  let front = [name]; const seen = new Set([name]); netNode(name).focus = true; nodes.get("n:" + name).focus = true;
  for (let l = 0; l < depth; l++) {
    const nx = [];
    front.forEach(n => {
      const ids = dir === "in" ? D.nets[n][0] : D.nets[n][1];
      ids.forEach(id => { const d = drvRow(id), b = blk(d);
        if (dir === "in") { const ins = [...d.sources, ...d.conds, ...d.clocks]; edges.push({from: b, to: netNode(n), nets: [n]}); ins.forEach(x => { edges.push({from: netNode(x), to: b, nets: [x]}); if (!seen.has(x) && D.nets[x]) { seen.add(x); nx.push(x); } }); }
        else { edges.push({from: netNode(n), to: b, nets: [n]}); d.targets.forEach(x => { edges.push({from: b, to: netNode(x), nets: [x]}); if (!seen.has(x) && D.nets[x]) { seen.add(x); nx.push(x); } }); }
      });
    });
    front = nx;
  }
  const uniq = new Map(); edges.forEach(e => uniq.set(e.from + ">" + e.to, e));
  return {nodes: Array.from(nodes.values()), edges: Array.from(uniq.values()), title: `${dir === "in" ? "fan-in" : "fan-out"} of ${name}, ${depth} levels (cursor values shown)`};
}
function drawGraph(svg, g) {
  const L = layout(g.nodes, g.edges);
  const byId = new Map(g.nodes.map(n => [n.id, n]));
  let s = `<g id="vp">`;
  L.edges.forEach(e => {
    const a = byId.get(e.from), b = byId.get(e.to);
    const x1 = a.x + a.w, y1 = a.y + a.h / 2, x2 = b.x, y2 = b.y + b.h / 2;
    const tip = esc((e.nets || []).slice(0, 8).map(n => leaf(n) + " = " + valAt(n, S.cursor)).join("\n") + ((e.nets || []).length > 8 ? "\n…" : ""));
    let d;
    if (x2 > x1) { const mx = (x1 + x2) / 2; d = `M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}`; }
    else { const low = Math.max(a.y + a.h, b.y + b.h) + 24; d = `M${x1},${y1} C${x1 + 60},${y1} ${x1 + 60},${low} ${(x1 + x2) / 2},${low} S${x2 - 60},${y2} ${x2},${y2}`; }
    s += `<path class="e${e.back || x2 <= x1 ? " back" : ""}" d="${d}" data-n="${esc((e.nets || [])[0] || "")}"><title>${tip}</title></path>`;
  });
  g.nodes.forEach(n => {
    const v = n.net ? valAt(n.net, S.cursor) : "";
    const lab = n.label + (n.kind === "net" || n.kind === "port" ? (v !== "" ? " = " + v : "") : "");
    const w = Math.max(n.w, textW(lab));
    s += `<g class="nb ${n.kind}${n.focus ? " focus" : ""}" data-id="${esc(n.id)}" transform="translate(${n.x},${n.y})"><rect width="${w}" height="${n.h}" rx="${n.kind === "net" ? 11 : 4}"></rect><text x="8" y="${n.h / 2 + 4}">${esc(lab)}</text></g>`;
    n.w = w;
  });
  s += `</g>`; svg.innerHTML = s;
  const vb = {x: 0, y: 0, w: Math.max(L.W, 400), h: Math.max(L.H, 200)};
  const set = () => svg.setAttribute("viewBox", `${vb.x} ${vb.y} ${vb.w} ${vb.h}`); set();
  let dr = null;
  svg.onmousedown = e => { dr = {x: e.clientX, y: e.clientY, vx: vb.x, vy: vb.y}; svg.style.cursor = "grabbing"; };
  svg.onmousemove = e => { if (!dr) return; const k = vb.w / svg.clientWidth; vb.x = dr.vx - (e.clientX - dr.x) * k; vb.y = dr.vy - (e.clientY - dr.y) * k; set(); };
  svg.onmouseup = svg.onmouseleave = () => { dr = null; svg.style.cursor = "grab"; };
  svg.onwheel = e => { e.preventDefault(); const f = e.deltaY < 0 ? .85 : 1.18, r = svg.getBoundingClientRect(); const px = vb.x + (e.clientX - r.left) * vb.w / r.width, py = vb.y + (e.clientY - r.top) * vb.h / r.height; vb.w *= f; vb.h *= f; vb.x = px - (px - vb.x) * f; vb.y = py - (py - vb.y) * f; set(); };
  $$(".nb", svg).forEach(el => el.onclick = e => {
    e.stopPropagation(); const n = byId.get(el.dataset.id);
    if (n.net) { selectNet(n.net, true); pushHist(); redraw(); renderSchematic(); }
    else if (n.kind === "cell" && n.inst && D.sch[n.inst] && S.schMode === "inst") { S.ctxInst = n.inst; renderHier(); renderSchematic(); }
    else if (n.file) openSource(n.file, n.line, n.inst || S.ctxInst);
  });
  $$("path.e", svg).forEach(p => p.onclick = () => { if (p.dataset.n) { selectNet(p.dataset.n, true); pushHist(); redraw(); } });
}

// ---------------------------------------------------------------- assertions
function renderAsserts() {
  const box = $("#tab-asserts");
  if (!D.asserts.length) { box.innerHTML = `<div class="muted">No concurrent assertions found in the design sources.</div>`; return; }
  let fails = 0, evals = 0, agree = 0;
  D.asserts.forEach(a => a.instances.forEach(i => { fails += (i.fail || 0) + (i.evaluated ? 0 : (i.log_failures || []).length); if (i.evaluated) { evals++; if (i.agrees_with_log !== false) agree++; } }));
  let h = `<div class="kv"><span class="muted">assertions</span><span>${D.asserts.length}</span><span class="muted">evaluated from the waveform</span><span>${evals}</span><span class="muted">failures</span><span class="${fails ? "bad" : "ok"}">${fails}</span><span class="muted">agree with the log</span><span>${agree} of ${evals}</span></div>
  <label><input type="checkbox" id="afail"> failing only</label>
  <table class="grid"><tr><th>name</th><th class="num">attempts</th><th class="num">pass</th><th class="num">fail</th><th class="num">vacuous</th></tr>`;
  D.asserts.forEach((a, k) => a.instances.forEach((i, j) => {
    const f = (i.fail || 0) || (i.log_failures || []).length;
    h += `<tr class="click arow${f ? "" : " okrow"}" data-a="${k}" data-k="${j}" title="${esc(a.text)}"><td><span class="${f ? "bad" : "ok"}">${f ? "&#10007;" : "&#10003;"}</span> ${esc(a.label || a.kind)} <span class="muted">${esc(a.file_name)}:${a.line}</span>${i.evaluated ? "" : ` <span class="pill" title="${esc(i.why_not || "")}">log only</span>`}${i.agrees_with_log === false ? ` <span class="pill bad">differs from log</span>` : ""}</td>
      <td class="num">${i.evaluated ? i.attempts : "-"}</td><td class="num">${i.evaluated ? i.pass : "-"}</td><td class="num ${f ? "bad" : ""}">${i.evaluated ? i.fail : (i.log_failures || []).length}</td><td class="num">${i.evaluated ? i.vacuous : "-"}</td></tr>`;
  }));
  box.innerHTML = h + `</table><div class="muted">Click: the property's signals and an attempt lane go to the waveform (green pass, red fail, grey pending; red marks: failures) and the cursor to the first failure.</div>`;
  $("#afail").onchange = e => $$(".okrow", box).forEach(r => r.style.display = e.target.checked ? "none" : "");
  $$(".arow", box).forEach(r => r.onclick = () => openAssert(+r.dataset.a, true, +r.dataset.k));
}
function openAssert(k, addRows, j) {
  const a = D.asserts[k], i = a.instances[j || 0];
  openSource(a.file, a.line, i && i.path);
  S.hlLines = new Set(); for (let l = a.line; l <= a.eline; l++) S.hlLines.add(a.file + ":" + l); renderSource();
  if (addRows) {
    if (!S.rows.some(r => r.type === "assert" && r.a === k && (r.k || 0) === (j || 0))) { S.rows.push({type: "comment", text: "-- " + (a.label || a.kind) + " (" + a.file_name + ":" + a.line + ")"}); S.rows.push({type: "assert", a: k, k: j || 0}); (i.signals || []).forEach(n => S.rows.push({type: "sig", name: n, radix: "auto"})); saveRows(); }
    const f = [...(i.failures || []), ...(i.log_failures || [])].sort((x, y) => x - y)[0];
    if (f !== undefined) { setCursor(f, true); const span = Math.max(20, (S.t1 - S.t0)); S.t0 = Math.max(0, f - span / 2); S.t1 = S.t0 + span; pushHist(); }
    redraw();
  }
}

// ---------------------------------------------------------------- coverage
function renderCov() {
  const box = $("#tab-cov"); const C = D.cov;
  if (!C) { box.innerHTML = `<div class="muted">No coverage data. Pass --cov merged.dat [per-test .dat files] to ods.py html.</div>`; return; }
  const T = S.covTest, types = {}, insts = {}, files = {};
  C.points.forEach(p => {
    const hit = p[6][T] > 0; const t = types[p[0]] || (types[p[0]] = [0, 0]); t[0] += hit; t[1]++;
    const ii = (insts[p[4]] = insts[p[4]] || {}); const x = ii[p[0]] || (ii[p[0]] = [0, 0]); x[0] += hit; x[1]++;
    if (p[0] === "line" || p[0] === "branch") { const f = files[p[2]] || (files[p[2]] = [0, 0, p[1]]); f[0] += hit; f[1]++; }
  });
  const pc = (h, n) => n ? 100 * h / n : 100;
  const bar = (h, n) => `<div class="bar" title="${h}/${n}"><i style="width:${pc(h, n).toFixed(1)}%"></i></div>`;
  let h = `<div>Data: <select id="covtest">${C.labels.map((l, k) => `<option value="${k}" ${k === T ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></div>
    <h4>By type</h4><table class="grid"><tr><th>type</th><th class="num">hit</th><th class="num">total</th><th class="num">%</th><th></th></tr>` +
    Object.entries(types).map(([t, [a, n]]) => `<tr class="click ctype" data-t="${t}"><td>${t}</td><td class="num">${a}</td><td class="num">${n}</td><td class="num">${pc(a, n).toFixed(1)}</td><td>${bar(a, n)}</td></tr>`).join("") + `</table>`;
  if (C.labels.length > 2) {
    h += `<h4>Per test (unique hits)</h4><table class="grid"><tr><th>data</th><th class="num">points hit</th><th class="num">only this</th></tr>`;
    for (let k = 1; k < C.labels.length; k++) { let hit = 0, only = 0; C.points.forEach(p => { if (p[6][k] > 0) { hit++; if (p[6].every((c, j) => j === 0 || j === k || c === 0)) only++; } }); h += `<tr><td>${esc(C.labels[k])}</td><td class="num">${hit}</td><td class="num">${only}</td></tr>`; }
    h += `</table>`;
  }
  h += `<h4>Source files (line + branch)</h4><table class="grid">` + Object.entries(files).map(([f, [a, n, fid]]) => `<tr class="click cfile" data-f="${esc(fid || "")}"><td title="${esc(f)}">${esc(f.split("/").pop())}</td><td class="num">${pc(a, n).toFixed(0)}%</td><td>${bar(a, n)}</td></tr>`).join("") + `</table>`;
  const instRow = ([i, ts]) => `<div class="card"><div class="mono">${esc(i || "(none)")}</div><div>${Object.entries(ts).map(([t, [a, n]]) => `<span class="pill" title="${a}/${n}">${t} ${pc(a, n).toFixed(0)}%</span>`).join(" ")}</div></div>`;
  const design = new Set(D.insts.map(i => i.path));
  const ents = Object.entries(insts).sort();
  h += `<h4>Instances</h4>` + ents.filter(([i]) => design.has(i)).map(instRow).join("");
  const other = ents.filter(([i]) => !design.has(i));
  if (other.length) h += `<details><summary class="muted">${other.length} other scopes (classes, packages)</summary>${other.map(instRow).join("")}</details>`;
  const fsm = C.points.filter(p => p[0] === "fsm_state" || p[0] === "fsm_arc");
  if (fsm.length) h += `<h4>FSM states and arcs</h4><table class="grid"><tr><th>point</th><th class="num">count</th></tr>` + fsm.map(p => `<tr class="click cpt" data-f="${esc(p[1] || "")}" data-l="${p[3]}"><td class="mono ${p[6][T] ? "" : "bad"}">${esc((p[5] || "").replace(/^.*::/, ""))}${p[7] && p[7].Fg ? ` <span class="muted">(${esc(p[7].Fg)})</span>` : ""}</td><td class="num">${p[6][T]}</td></tr>`).join("") + `</table>`;
  h += `<h4>Uncovered <select id="covtype"><option value="">all types</option>${Object.keys(types).map(t => `<option>${t}</option>`).join("")}</select></h4><div id="uncov"></div>`;
  box.innerHTML = h;
  const showUncov = () => {
    const t = $("#covtype").value; const list = C.points.filter(p => p[6][T] === 0 && (!t || p[0] === t)).slice(0, 600);
    $("#uncov").innerHTML = `<table class="grid">` + list.map(p => `<tr class="click cpt" data-f="${esc(p[1] || "")}" data-l="${p[3]}"><td>${p[0]}</td><td class="mono">${esc(p[2].split("/").pop())}:${p[3]}</td><td class="mono" title="${esc(p[4])}">${esc(p[5])}</td></tr>`).join("") + `</table>` + (list.length >= 600 ? `<div class="muted">first 600 shown</div>` : "");
    $$("#uncov .cpt").forEach(r => r.onclick = () => r.dataset.f ? openSource(r.dataset.f, +r.dataset.l) : toast("source not embedded"));
  };
  $("#covtype").onchange = showUncov; showUncov();
  $("#covtest").onchange = e => { S.covTest = +e.target.value; renderCov(); if (S.file) renderSource(); };
  $$(".cfile", box).forEach(r => r.onclick = () => r.dataset.f ? openSource(r.dataset.f, 1) : toast("source not embedded"));
  $$(".cpt", box).forEach(r => r.onclick = () => r.dataset.f ? openSource(r.dataset.f, +r.dataset.l) : toast("source not embedded"));
  $$(".ctype", box).forEach(r => r.onclick = () => { $("#covtype").value = r.dataset.t; showUncov(); });
}

// ---------------------------------------------------------------- UVM
function tLink(t) { return t === null || t === undefined ? `<span class="muted">-</span>` : timeLink(t); }
function bindTimes(el) { $$(".tl[data-t]", el).forEach(b => b.onclick = e => { e.stopPropagation(); setCursor(+b.dataset.t, true); pushHist(); redraw(); }); }
function srcLink(src, label) { return src ? locLink(src[0], src[1], "", label) : esc(label); }
function zoomTo(a, b) { const span = Math.max(b - a, 1); S.t0 = Math.max(0, a - span * .1); S.t1 = S.t0 + span * 1.2; }
const PORTCATS = ["port", "export", "imp", "portcomp"];
// The simulator's own capture (verilator --uvm-debug): factory, topology, sequences, arbitration, locks, phases
function renderUvmDbg(box) {
  const X = D.uvmdbg, s = X.summary, f = X.factory, T = X.topology;
  const sev = Object.entries(s.messages).map(([k, v]) => `<span class="pill ${/ERROR|FATAL/.test(k) && v ? "bad" : ""}">${k.replace("UVM_", "")} ${v}</span>`).join(" ");
  let h = `<div class="muted">Captured in the simulator (--uvm-debug) &middot; ${esc(s.uvm || "")}${s.complete ? "" : ` &middot; <span class="bad">the run stopped before post_run_test: no final tables</span>`}</div>
    <div>${sev} <span class="pill">${s.components} components</span> <span class="pill">${s.sequences} sequences</span> <span class="pill">${s.items} items</span> <span class="pill ${s.conflicts ? "bad" : "ok"}">${s.conflicts} factory findings</span></div>`;
  if (f.conflicts.length) h += `<h4>Factory findings</h4>` + f.conflicts.map(c => `<div class="card"><b class="${["late", "loop", "shadowed", "unused"].includes(c.what) ? "bad" : "warn"}">${esc(c.what)}</b> ${esc(c.detail)}</div>`).join("");
  h += `<h4>Overrides (${f.overrides.length})</h4><table class="grid"><tr><th>set at</th><th>override</th><th>outcome</th><th class="num">used</th></tr>` +
    f.overrides.map(o => `<tr><td>${tLink(o.t)}</td><td class="mono">${esc(o.orig)} &rarr; ${srcLink(o.src, o.ovrd)}${o.kind === "inst" ? ` <span class="muted">@ ${esc(o.path)}</span>` : ""}${o.late ? ` <b class="bad" title="${esc(o.orig)} was first created at ${esc(o.late.path)}, before this override">late</b>` : ""}</td><td class="${o.outcome === "added" ? "" : "warn"}">${esc(o.outcome)}</td><td class="num">${o.used ?? ""}</td></tr>`).join("") + `</table>`;
  h += `<h4>Creations: what was asked for, what was made</h4><input id="fcq" placeholder="filter type or path" size="24"><table class="grid" id="fctab"><tr><th>requested</th><th class="num">n</th><th>made (override chain)</th></tr>` +
    f.creates.map((g, k) => `<tr class="click fc" data-k="${k}"><td class="mono">${esc(g.req)}</td><td class="num">${g.count}</td><td class="mono">${Object.entries(g.results).map(([r, n]) => esc(r) + (n !== g.count ? ` &times;${n}` : "")).join(", ")}${g.chains.length ? `<div class="muted">${g.chains.map(esc).join("<br>")}</div>` : ""}<div class="muted fcp" style="display:none">${g.paths.map(esc).join("<br>")}</div></td></tr>`).join("") + `</table>`;
  const comp = p => {
    const n = T.nodes[p]; if (!n) return "";
    const kids = n.children.filter(c => T.nodes[c] && !PORTCATS.includes(T.nodes[c].cat));
    const ports = n.children.filter(c => T.nodes[c] && PORTCATS.includes(T.nodes[c].cat) && ((T.nodes[c].conn || []).length || T.nodes[c].counts));
    const cnt = n.counts ? Object.entries(n.counts).map(([k, v]) => `${k.replace(/_/g, " ")} ${v}`).join(", ") : "";
    const extra = [n.arb ? n.arb.replace("UVM_SEQ_ARB_", "").toLowerCase() : "", n.active ? n.active.replace("UVM_", "").toLowerCase() : ""].filter(Boolean).join(", ");
    return `<li><span class="n" data-p="${esc(p)}" title="${esc(cnt)}">${esc(n.name)}</span> <span class="muted">${srcLink(n.src, n.type)} &middot; ${esc(n.cat)}${extra ? " &middot; " + esc(extra) : ""}${cnt ? " &middot; " + esc(cnt) : ""}</span>` +
      (ports.length ? `<div class="mono muted" style="padding-left:14px">${ports.map(q => { const pn = T.nodes[q]; return `${esc(pn.name)} <i>${esc(pn.cat)}</i>${(pn.conn || []).length ? " &rarr; " + pn.conn.map(esc).join(", ") : ""}${pn.counts && pn.counts.writes ? ` (${pn.counts.writes} writes)` : ""}`; }).join("<br>")}</div>` : "") +
      (kids.length ? `<ul>${kids.map(comp).join("")}</ul>` : "") + `</li>`;
  };
  if (T.roots.length) h += `<h4>Topology (end of elaboration)</h4><div class="tree"><ul>${T.roots.map(comp).join("")}</ul></div>`;
  const seq = k => { const q = X.seqs[k]; return `<li><span class="n sq" data-k="${k}">${esc(leaf(q.name))}</span> <span class="muted">${srcLink(q.src, q.type)} &middot; prio ${q.prio} &middot; ${fmtTime(q.start)}..${q.end === null ? "running" : fmtTime(q.end)} &middot; ${q.items} items</span>${q.children.length ? `<ul>${q.children.map(seq).join("")}</ul>` : ""}</li>`; };
  if (X.seqs.length) h += `<h4>Sequences (${X.seqs.length})</h4><div class="tree"><ul>${X.seqs.map((q, k) => q.parent === null ? seq(k) : "").join("")}</ul></div>`;
  X.arb.forEach(a => {
    const sel = a.selects.filter(r => r.wait.length > 1);
    h += `<h4>Arbitration ${esc(a.sqr)}</h4><div class="muted">${esc((a.mode || "").replace("UVM_SEQ_ARB_", "").toLowerCase())}: ${a.requests} requests, ${a.grants} grants, up to ${a.max_waiting} waiting at once, longest wait for a grant ${fmtTime(a.wait_max)}</div>` +
      (sel.length ? `<table class="grid"><tr><th>time</th><th>chosen</th><th>competing (priority)</th></tr>` + sel.map(r => `<tr><td>${tLink(r.t)}</td><td class="mono">${esc(leaf(r.seq))}</td><td class="mono">${r.wait.map(w => `<span class="${w[3] ? "muted" : ""}" title="${w[3] ? "blocked by another sequence's lock" : ""}">${esc(leaf(w[0]))} (${w[1]}${w[2] ? ", lock" : ""}${w[3] ? ", blocked" : ""})</span>`).join(", ")}</td></tr>`).join("") + `</table>` : "");
  });
  if (X.locks.length) h += `<h4>Locks and grabs</h4><table class="grid"><tr><th>sequence</th><th></th><th>requested</th><th>granted</th><th>released</th></tr>` +
    X.locks.map(x => `<tr><td class="mono" title="${esc(x.sqr)}">${esc(leaf(x.seq))}</td><td>${esc(x.kind)}</td><td>${tLink(x.request)}</td><td>${tLink(x.granted)}</td><td>${tLink(x.released)}${x.how === "release_at_end" ? ` <span class="warn" title="still held when the sequence ended">at end</span>` : ""}</td></tr>`).join("") + `</table>`;
  const ph = X.phases.filter(p => p.start !== null);
  if (ph.length) h += `<h4>Phases</h4><table class="grid"><tr><th>phase</th><th>start</th><th>end</th></tr>` + ph.map(p => `<tr><td>${esc(p.phase)} <span class="muted">${esc(p.domain)}</span></td><td>${tLink(p.start)}</td><td>${tLink(p.end)}</td></tr>`).join("") + `</table>`;
  if (X.objections.length) h += `<h4>Objections</h4><table class="grid"><tr><th>component</th><th class="num">raised</th><th class="num">dropped</th><th>first</th><th>last</th></tr>` +
    X.objections.map(o => `<tr><td class="mono" title="${esc(o.objection)}">${esc(o.comp || "(top)")}</td><td class="num">${o.raised}</td><td class="num">${o.dropped}</td><td>${tLink(o.first)}</td><td>${tLink(o.last)}</td></tr>`).join("") + `</table>`;
  box.innerHTML = h;
  bindTimes(box); bindChips(box);
  $$(".fc", box).forEach(r => r.onclick = () => { const p = $(".fcp", r); p.style.display = p.style.display === "none" ? "" : "none"; });
  $("#fcq").oninput = e => { const q = e.target.value.toLowerCase(); $$(".fc", box).forEach(r => r.style.display = r.textContent.toLowerCase().includes(q) ? "" : "none"); };
  $$(".tree .n[data-p]", box).forEach(el => el.onclick = () => { S.logFilter = el.dataset.p; showTab("#btabs", "log"); });
  $$(".sq", box).forEach(el => el.onclick = () => { const q = X.seqs[+el.dataset.k]; zoomTo(q.start, q.end ?? D.meta.end); setCursor(q.start, true); pushHist(); redraw(); });
}
function renderUvm() {
  const box = $("#tab-uvm"), U = D.uvm;
  if (D.uvmdbg) { renderUvmDbg(box); return; }
  if (!U) { box.innerHTML = `<div class="muted">No UVM data. Build with verilator --uvm-debug and pass its capture (--uvm-debug FILE), or pass the UVM run's log (--log) and testbench sources (--uvm-src).</div>`; return; }
  const sum = Object.entries(U.summary).map(([k, v]) => `<span class="pill ${/ERROR|FATAL/.test(k) && v ? "bad" : ""}">${k.replace("UVM_", "")} ${v}</span>`).join(" ");
  const node = n => { const st = U.components[n.path]; return `<li><span class="n" data-p="${esc(n.path)}" title="${esc(n.type)}">${esc(n.name)} <span class="muted">${esc(n.type)}</span>${st ? ` <span class="pill">${st.info + st.warning + st.error + st.fatal} msg</span>` : ""}</span>${n.children.length ? `<ul>${n.children.map(node).join("")}</ul>` : ""}</li>`; };
  let h = `<div>test <b>${esc(U.test || "?")}</b> ${sum}</div>`;
  if (U.topology) h += `<h4>Topology</h4><div class="tree"><ul>${node(U.topology)}</ul></div>`;
  if (U.connections.length) h += `<h4>TLM connections</h4>` + U.connections.map(c => `<div class="mono">${esc(c.in_class)}: ${esc(c.from)} &rarr; ${esc(c.to)}</div>`).join("");
  if (U.sequences.length) h += `<h4>Sequences</h4><table class="grid"><tr><th>sequence</th><th>start</th><th>end</th></tr>` + U.sequences.map((s, k) => `<tr class="click useq" data-t="${s.start}"><td title="${esc(s.sequencer)}">${esc(s.name)}</td><td>${fmtTime(s.start)}</td><td>${fmtTime(s.end)}</td></tr>`).join("") + `</table>`;
  h += `<h4>Factory (${U.factory.length})</h4><table class="grid"><tr><th>class</th><th>kind</th><th>extends</th></tr>` + U.factory.map(c => `<tr><td class="mono">${esc(c.name)}</td><td>${esc(c.kind)}</td><td class="mono">${esc(c.base)}</td></tr>`).join("") + `</table>`;
  if (U.overrides.length) h += `<h4>Overrides</h4>` + U.overrides.map(o => `<div class="mono">${esc(o.call)}(${esc(o.args)})</div>`).join("");
  box.innerHTML = h;
  $$(".useq", box).forEach(r => r.onclick = () => { setCursor(+r.dataset.t, true); pushHist(); redraw(); });
  $$("#tab-uvm .tree .n").forEach(el => el.onclick = () => { S.logFilter = el.dataset.p; showTab("#btabs", "log"); });
}

// ---------------------------------------------------------------- transactions
function renderTxn() {
  const box = $("#tab-txn");
  if (!D.txn.length) { box.innerHTML = `<div class="muted">No streams. State registers of enum type get one automatically; add others with --txn NAME=SIG,SIG...</div>`; return; }
  box.innerHTML = `<div class="muted">Click a stream: it goes to the waveform as a lane and its transactions are listed. Click a transaction (here or on its lane) to put the cursor at its start with the whole transaction in view; signal streams also show their signals and where the value came from (Drivers, Why).</div>` +
    D.txn.map((s, k) => `<div class="card click tstream" data-s="${k}" style="cursor:pointer"><b>${esc(s.name)}</b> <span class="muted">${s.items.length} transactions${s.signals.length ? " &middot; " + esc(s.signals.map(leaf).join(", ")) : ""}</span></div>`).join("") + `<div id="txnat"></div><div id="txndet"></div><div id="txnlist"></div>`;
  $$(".tstream", box).forEach(el => el.onclick = () => { const k = +el.dataset.s; if (!S.rows.some(r => r.type === "txn" && r.s === k)) { S.rows.unshift({type: "txn", s: k}); saveRows(); } showStream(k); redraw(); });
  markTxnRows();
}
function showStream(k) {
  const s = D.txn[k]; const list = s.items.slice(0, 2000);
  showTab("#ltabs", "txn"); S.txnShown = k;
  $("#txnlist").innerHTML = `<h4>${esc(s.name)}</h4><input id="txnq" placeholder="filter"><table class="grid"><tr><th>start</th><th class="num">length</th><th>transaction</th></tr>` +
    list.map((it, i) => `<tr class="click titem" data-i="${i}"><td>${fmtTime(it[0])}</td><td class="num">${fmtTime(it[1] - it[0])}</td><td class="mono" title="${esc(JSON.stringify(it[3]))}">${esc(it[2])}</td></tr>`).join("") + `</table>`;
  $$("#txnlist .titem").forEach(r => r.onclick = () => selectTxn(k, +r.dataset.i));
  $("#txnq").oninput = e => { const q = e.target.value.toLowerCase(); $$("#txnlist .titem").forEach(r => r.style.display = r.textContent.toLowerCase().includes(q) ? "" : "none"); };
  markTxnRows();
}
// transactions of a stream in flight at time t (items are sorted by start)
function txnAt(st, t, tol) {
  tol = tol || 0; const a = st._t0 || (st._t0 = st.items.map(x => x[0]));
  const k = bsr(a, t + tol), out = [];
  // in flight: started at or before t and not yet ended (an item ending at t has handed over);
  // zero-length transactions (analysis writes) at t
  for (let j = k; j >= 0 && j > k - 6; j--) { const [a0, a1] = st.items[j]; if (a1 + tol > t || (a0 === a1 && Math.abs(a0 - t) <= tol)) out.push(j); }
  return out.reverse();
}
// Transaction -> waveform and source: cursor at the start, the transaction in view, its signals
// shown and selected (Drivers/Why follow), its details with class and message source links
function selectTxn(k, i, fromWave) {
  const st = D.txn[k], it = st.items[i]; if (!it) return;
  S.txnSel = {s: k, i};
  if (!S.rows.some(r => r.type === "txn" && r.s === k)) { S.rows.unshift({type: "txn", s: k}); saveRows(); }
  const span = it[1] - it[0], vis = S.t1 - S.t0;
  if (!fromWave && span > 0 && (it[0] < S.t0 || it[1] > S.t1 || span < vis / 60)) zoomTo(it[0], it[1]);
  if (st.kind === "signals") { st.signals.forEach(n => { if (D.sigs[n]) addSignal(n, {select: false}); }); if (st.signals.length && D.sigs[st.signals[0]]) selectNet(st.signals[0], true); }
  setCursor(it[0], true); pushHist();
  showTxnDetail(k, i); markTxnRows(); redraw();
}
function showTxnDetail(k, i) {
  const el = $("#txndet"); if (!el) return;
  const st = D.txn[k], it = st.items[i], a = it[3] || {}, rows = [];
  const fname = src => src && D.files[src[0]] ? `${D.files[src[0]].name}:${src[1]}` : "";
  rows.push(["stream", esc(st.name)], ["time", `${timeLink(it[0])} .. ${timeLink(it[1])} <span class="muted">(${fmtTime(it[1] - it[0])})</span>`]);
  for (const [key, v] of Object.entries(a)) {
    if (v === null || v === undefined || v === "" || ["msgs", "src", "seqsrc"].includes(key)) continue;
    if (["request", "grant", "send", "done", "released"].includes(key)) rows.push([key, timeLink(v)]);
    else rows.push([esc(key), `<span class="mono">${esc(typeof v === "object" ? JSON.stringify(v) : v)}</span>`]);
  }
  if (a.src) rows.push(["class source", srcLink(a.src, fname(a.src))]);
  if (a.seqsrc) rows.push(["sequence source", srcLink(a.seqsrc, fname(a.seqsrc))]);
  if (st.kind === "signals") rows.push(["signals", st.signals.map(n => chip(n, "", it[0])).join(" ")]);
  let h = `<h4>Selected transaction</h4><div class="kv">${rows.map(([x, y]) => `<span class="muted">${x}</span><span>${y}</span>`).join("")}</div>`;
  if (a.msgs && a.msgs.length) h += `<h4>Driver messages while in flight</h4>` + a.msgs.map(m => `<div>${timeLink(m[0])} ${m[4] ? locLink(m[4], m[2], "", `${m[1].split(/[\\/]/).pop()}:${m[2]}`) : `<span class="mono">${esc(m[1])}:${m[2]}</span>`} <span class="mono">${esc(m[3])}</span></div>`).join("");
  if (st.kind === "signals" && st.signals.length) h += `<div class="muted">The Drivers and Why tabs show where ${esc(leaf(st.signals[0]))} got this value.</div>`;
  el.innerHTML = h; bindTimes(el); bindChips(el);
}
// Waveform -> transaction: the cursor marks the transactions in flight
function markTxnRows() {
  const k = S.txnShown;
  if (k !== undefined && $("#txnlist")) {
    const act = new Set(txnAt(D.txn[k], S.cursor));
    $$("#txnlist .titem").forEach(r => { const i = +r.dataset.i; r.classList.toggle("at", act.has(i)); r.classList.toggle("sel", !!S.txnSel && S.txnSel.s === k && S.txnSel.i === i); });
  }
  const el = $("#txnat"); if (!el || !D.txn.length) return;
  const hits = []; D.txn.forEach((st, s) => txnAt(st, S.cursor).forEach(i => hits.push([s, i])));
  el.innerHTML = `<h4>In flight at the cursor (${fmtTime(S.cursor)})</h4>` + (hits.length ? hits.slice(0, 40).map(([s, i]) => `<div class="tat" data-s="${s}" data-i="${i}" style="cursor:pointer"><span class="muted">${esc(D.txn[s].name)}</span> <span class="mono">${esc(D.txn[s].items[i][2])}</span></div>`).join("") : `<div class="muted">none</div>`);
  $$(".tat", el).forEach(d => d.onclick = () => { showStream(+d.dataset.s); selectTxn(+d.dataset.s, +d.dataset.i); });
}

// ---------------------------------------------------------------- UVM resource database
function renderRes() {
  const box = $("#tab-res"), X = D.uvmdbg;
  if (!box) return;
  if (!X) { box.innerHTML = `<div class="muted">No resource data. Build the simulation with verilator --uvm-debug and pass the capture with --uvm-debug FILE.</div>`; return; }
  const fields = [...new Set([...X.config.map(r => r.field), ...X.pool.map(r => r.name), ...X.lookups.map(r => r.name)])].filter(Boolean).sort();
  const val = r => r.ok ? `${esc(r.val)} <span class="muted">(${esc(r.type)} from ${esc(r.rscope)}, precedence ${r.prec})</span>` : `<span class="bad">not found</span>`;
  box.innerHTML = `<div class="srcbar" style="padding:4px 0"><input id="resq" placeholder="filter field, scope, value" size="20"><select id="resf"><option value="">Trace a field...</option>${fields.map(x => `<option>${esc(x)}</option>`).join("")}</select><label><input type="checkbox" id="resmiss" checked> failed gets</label></div><div id="restrace"></div>
  <h4>Config DB (${X.config.length})</h4><table class="grid"><tr><th>time</th><th>op</th><th>by</th><th>field @ scope</th><th>value</th></tr>${X.config.map(r => `<tr class="click rrow${r.ok ? "" : " miss"}" data-t="${r.t}" data-f="${esc(r.field)}"><td>${fmtTime(r.t)}</td><td>${r.op}</td><td class="mono">${esc(r.cntxt || "(null)")}</td><td class="mono">${esc(r.field)} <span class="muted">@ ${esc(r.scope)}</span></td><td class="mono">${val(r)}</td></tr>`).join("")}</table>
  <h4>Resource DB (${X.pool.length})</h4><table class="grid"><tr><th>name</th><th>scope</th><th>value</th><th>accessed by (reads/writes)</th></tr>${X.pool.map(r => `<tr class="click rrow" data-f="${esc(r.name)}"><td class="mono">${esc(r.name || "(anonymous)")}</td><td class="mono">${esc(r.scope)}</td><td class="mono">${esc(r.val)} <span class="muted">${esc(r.type)}, precedence ${r.prec}${r.ro ? ", read-only" : ""}</span></td><td class="mono">${r.access.map(a => `${esc(a.who || "(null)")} <span class="muted">${a.r}/${a.w}</span>`).join("<br>")}</td></tr>`).join("")}</table>
  <h4>Lookups (${X.lookups.length})</h4><table class="grid"><tr><th>time</th><th>name</th><th>scope</th><th>result</th></tr>${X.lookups.map(r => `<tr class="click rrow${r.ok ? "" : " miss"}" data-t="${r.t}" data-f="${esc(r.name)}"><td>${fmtTime(r.t)}</td><td class="mono">${esc(r.name)}</td><td class="mono">${esc(r.scope)}</td><td>${r.ok ? `found <span class="muted">${esc(r.type || "")}, set for ${esc(r.rscope || "")}</span>` : `<span class="bad">not found</span>`}</td></tr>`).join("")}</table>`;
  const apply = () => { const q = $("#resq").value.toLowerCase(), miss = $("#resmiss").checked; $$(".rrow", box).forEach(r => r.style.display = (miss || !r.classList.contains("miss")) && r.textContent.toLowerCase().includes(q) ? "" : "none"); };
  $("#resq").oninput = apply; $("#resmiss").onchange = apply;
  // lookup trace: every set, get and lookup of one field, in time order, with the resource it resolved to
  const trace = name => {
    const ev = [...X.config.filter(r => r.field === name).map(r => [r.t, r.op === "set" ? `<b>set</b> by ${esc(r.cntxt || "(null)")} for scope ${esc(r.scope)}: ${val(r)}` : `<b>get</b> by ${esc(r.cntxt || "(null)")} @ ${esc(r.scope)}: ${val(r)}${r.n > 1 ? ` <span class="muted">(${r.n} candidates)</span>` : ""}`]),
      ...X.lookups.filter(r => r.name === name).map(r => [r.t, `<b>lookup</b> in ${esc(r.scope)}: ${r.ok ? `found, set for ${esc(r.rscope)}` : `<span class="bad">not found</span>`}`])].sort((a, b) => a[0] - b[0]);
    const pool = X.pool.filter(r => r.name === name);
    $("#restrace").innerHTML = `<h4>Trace of ${esc(name)}</h4>` + ev.map(([t, x]) => `<div>${timeLink(t)} <span class="mono">${x}</span></div>`).join("") +
      pool.map(r => `<div class="card mono">final: ${esc(r.val)} <span class="muted">@ ${esc(r.scope)}; ${r.access.map(a => `${esc(a.who || "(null)")}: ${a.r} read${a.r === 1 ? "" : "s"}, ${a.w} write${a.w === 1 ? "" : "s"}`).join("; ")}</span></div>`).join("");
    bindTimes($("#restrace"));
  };
  $("#resf").onchange = e => e.target.value ? trace(e.target.value) : ($("#restrace").innerHTML = "");
  $$(".rrow", box).forEach(r => r.onclick = () => { $("#resf").value = r.dataset.f; trace(r.dataset.f); if (r.dataset.t !== undefined) { setCursor(+r.dataset.t, true); pushHist(); redraw(); } });
}

// ---------------------------------------------------------------- log
function renderLog() {
  const box = $("#tab-log");
  const rows = [];
  (D.simlog || []).forEach(m => rows.push({t: m.time, sev: m.severity, ctx: m.scope, id: "", msg: m.message, file: m.file, line: m.line}));
  if (D.uvmdbg) D.uvmdbg.msgs.forEach(m => rows.push({t: m[0], sev: m[1].replace("UVM_", "").toLowerCase(), ctx: m[3], id: m[2], msg: m[6], file: m[4].split(/[\\/]/).pop(), line: m[5], fid: m[7]}));
  else if (D.uvm) D.uvm.messages.forEach(m => rows.push({t: m.time, sev: m.severity, ctx: m.context, id: m.id, msg: m.message, file: m.file, line: m.line}));
  rows.sort((a, b) => a.t - b.t);
  // file:line is a link when that source is embedded in the page
  const embedded = new Set(Object.values(D.files || {}).map(f => f.name));
  const srcCell = r => !r.file ? "" : r.fid || embedded.has(r.file) ? `<span class="loc">${esc(r.file)}:${r.line}</span>` : `${esc(r.file)}:${r.line}`;
  box.innerHTML = `<div class="srcbar"><input id="logq" placeholder="filter text, id or component" value="${esc(S.logFilter || "")}" size="34"> ${["info", "warning", "error", "fatal"].map(s => `<label><input type="checkbox" class="sevf" value="${s}" checked> ${s}</label>`).join(" ")}<span class="muted">${rows.length} messages; click one to put the cursor there</span></div>
  <table class="grid" style="padding:0 8px"><tr><th>time</th><th>severity</th><th>source</th><th>component</th><th>id</th><th>message</th></tr>` +
    rows.map(r => `<tr class="click lrow" data-t="${r.t}" data-s="${r.sev}" data-f="${esc(r.file || "")}" data-fid="${esc(r.fid || "")}" data-l="${r.line}"><td>${fmtTime(r.t)}</td><td class="${r.sev === "error" || r.sev === "fatal" ? "bad" : r.sev === "warning" ? "warn" : ""}">${r.sev}</td><td class="mono">${srcCell(r)}</td><td class="mono">${esc(r.ctx)}</td><td>${esc(r.id)}</td><td class="mono">${esc(r.msg)}</td></tr>`).join("") + `</table>`;
  const apply = () => { const q = $("#logq").value.toLowerCase(); const sev = new Set($$(".sevf", box).filter(c => c.checked).map(c => c.value)); $$(".lrow", box).forEach(r => r.style.display = sev.has(r.dataset.s) && r.textContent.toLowerCase().includes(q) ? "" : "none"); };
  $("#logq").oninput = apply; $$(".sevf", box).forEach(c => c.onchange = apply); apply();
  // a message: click puts the cursor at its time; double-click (or its file:line) opens its source line
  const msgSrc = r => { const fid = r.dataset.fid || (r.dataset.f && Object.keys(D.files).find(f => D.files[f].name === r.dataset.f)); if (fid && D.files[fid]) openSource(fid, +r.dataset.l); else toast(r.dataset.f ? "source not embedded: " + r.dataset.f : "no source location"); };
  $$(".lrow", box).forEach(r => {
    r.onclick = e => { setCursor(+r.dataset.t, true); pushHist(); redraw(); if (e.target.closest(".loc")) msgSrc(r); };
    r.ondblclick = () => msgSrc(r);
  });
}

// ---------------------------------------------------------------- time travel
function renderTT() {
  const box = $("#tab-tt"); if (!box) return;
  let h = `<h4>Navigation history</h4><div class="muted">Every jump (cause steps, assertion failures, log messages, edges) is recorded; Back/Forward (Alt+Left/Right) move through it.</div><table class="grid"><tr><th></th><th>time</th><th>signal</th></tr>` +
    S.hist.map((x, k) => `<tr class="click hrow" data-k="${k}"><td>${k === S.hpos ? "&#9654;" : ""}</td><td>${fmtTime(x.t)}</td><td class="mono">${esc(x.net || "")}</td></tr>`).join("") + `</table>`;
  h += `<h4>Bookmarks</h4>` + (S.bookmarks.length ? S.bookmarks.map((b, k) => `<div><span class="loc tl" data-t="${b.t}">${esc(b.label)} @ ${fmtTime(b.t)}</span> <button class="bmdel" data-k="${k}">remove</button></div>`).join("") : `<div class="muted">None yet: use the Bookmark button.</div>`);
  const C = D.ckpt;
  h += `<h4>Checkpoints (re-simulation)</h4>`;
  if (C) {
    const before = (C.checkpoints || []).filter(c => c.time <= S.cursor).pop();
    h += `<div>Replay of <b class="mono">${esc(C.instance)}</b> (${esc(C.module)}), ${C.checkpoints.length} checkpoints every ${fmtTime(C.every)}; replay ${C.check ? `matched the recorded waveform: <span class="${C.check.ok ? "ok" : "bad"}">${C.check.ok ? "yes" : "no, first difference at " + fmtTime(C.check.first_diff)}</span>` : "not checked"}.</div>
      <div>Nearest checkpoint before the cursor: ${before ? fmtTime(before.time) : "none"}. To re-simulate from it up to the cursor, with every signal of the instance dumped (and optional what-if changes):</div>
      <code class="cmd">python3 ${esc(D.meta.ods)} replay-run --dir ${esc(C.dir)} --goto ${S.cursor} --vcd window.vcd</code>
      <code class="cmd">python3 ${esc(D.meta.ods)} replay-run --dir ${esc(C.dir)} --goto ${S.cursor} --force INPUT=VALUE@TIME --vcd whatif.vcd</code>`;
  } else h += `<div class="muted">No replay. Build one with <span class="mono">ods.py replay-build</span> and pass --checkpoints DIR to ods.py html.</div>`;
  box.innerHTML = h;
  $$(".hrow", box).forEach(r => r.onclick = () => { S.hpos = +r.dataset.k - 0; histGo(0); });
  $$(".tl", box).forEach(b => b.onclick = () => { setCursor(+b.dataset.t, true); pushHist(); redraw(); });
  $$(".bmdel", box).forEach(b => b.onclick = () => { S.bookmarks.splice(+b.dataset.k, 1); store("bookmarks", S.bookmarks); renderBookmarks(); renderTT(); redraw(); });
}

// ---------------------------------------------------------------- start
(function init() {
  $("#title").textContent = `${D.meta.title} \u00b7 ${D.meta.top} \u00b7 ${fmtTime(D.meta.end)}`;
  document.title = "ODS \u00b7 " + D.meta.title;
  const saved = store("rows");
  if (saved && saved.length) S.rows = loadRows(saved);
  else {
    // a first view: the state registers with their streams, and the top instance's ports
    D.txn.forEach((s, k) => { if (s.kind === "signals" || (/^uvm-(items|seq|lock|phase)$/.test(s.kind) && S.rows.length < 16)) S.rows.push({type: "txn", s: k}); });
    const regs = Object.keys(D.causes).filter(n => D.nets[n] && D.nets[n][0].some(id => D.drv[id][0] === "always_ff")).slice(0, 6);
    if (regs.length) { addComment("-- registers"); regs.forEach(n => S.rows.push({type: "sig", name: n, radix: "auto"})); }
  }
  const roots = D.insts.filter(i => !i.parent);
  S.ctxInst = (D.insts.find(i => i.path.split(".").length === 3) || roots[0] || {}).path;
  renderBookmarks(); renderHier(); renderAsserts(); renderCov(); renderUvm(); renderRes(); renderTxn(); renderSource(); renderDrivers(); renderWhy();
  const first = S.rows.find(r => r.type === "sig"); if (first) { S.net = first.name; S.sel = S.rows.indexOf(first); renderDrivers(); renderWhy(); }
  setCursor(0, true); pushHist(); redraw();
})();
