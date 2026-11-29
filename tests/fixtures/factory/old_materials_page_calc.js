// The old Materials & Suppliers page's calculation, byte for byte: Factory-Sim
// docs/ops/pages/gen_materials.py, its page template from "const DATA = __DATA__;" up to
// "const HELP" (identical in the frozen live page, move-2026-11-28/materials-page-live.html).
// Copied 2026-11-28 for the parity test; never edited. __DATA__ is filled in by the test.
const DATA = __DATA__;
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const KINDS = {single: "Single", pack: "Pack, roll or sheet", bulk: "Bulk", measure: "Any amount (cut to order)"};
let db = null, canWrite = false, dl = null;
let options = [], suppliers = [], custom = [], over = {}, settings = {mode: "cheapest", tol: 5, homes: 4};
const open = new Set();
let pendingFocus = null;
let renderQueued = false;
function scheduleRender() { if (renderQueued) return; renderQueued = true; setTimeout(() => { renderQueued = false; render(); }, 0); }
// Keep the cursor where it is across redraws (Tab moves to the next cell, typing is not lost).
function grabFocus() {
  const el = document.activeElement; if (!el || !el.id || el === document.body) return null;
  const s = {id: el.id};
  if (el.tagName === "INPUT") { s.value = el.value; try { s.a = el.selectionStart; s.b = el.selectionEnd; } catch (_) {} }
  return s;
}
function restoreFocus(s) {
  if (pendingFocus) { const p = document.getElementById(pendingFocus); if (p) { p.focus(); pendingFocus = null; return; } }
  if (!s) return; const el = document.getElementById(s.id); if (!el || el === document.activeElement) return;
  if (s.value !== undefined) el.value = s.value;
  el.focus(); if (s.a != null) { try { el.setSelectionRange(s.a, s.b); } catch (_) {} }
}
// Options are sorted when an item is opened (size, then price, then supplier) and keep that order while it stays open.
const optOrder = {};
const optSize = o => o.kind === "pack" ? (Number(o.pack) || 0) : 1;
const sortKey = o => (o.kind === "bulk" && baseOf(o)) || o;
const priceKey = o => o.price == null || o.price === "" ? Infinity : Number(o.price);
function sortOpts(list) { return list.slice().sort((a, b) => { const A = sortKey(a), B = sortKey(b); return (optSize(A) - optSize(B)) || (priceKey(A) - priceKey(B)) || supName(A.supplier).localeCompare(supName(B.supplier)) || String(A.createdAt || "").localeCompare(String(B.createdAt || "")) || ((a.kind === "bulk") - (b.kind === "bulk")) || (Number(a.bulkQty) || 0) - (Number(b.bulkQty) || 0) || String(a.createdAt || "").localeCompare(String(b.createdAt || "")); }); }
function openItem(code) { open.add(code); optOrder[code] = sortOpts(optsFor(code)).map(o => o.id); }
let view = "items";

const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const money = v => v == null || isNaN(v) ? "—" : "$" + v.toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2});
const qfmt = v => v == null ? "not counted" : (+v).toLocaleString(undefined, {maximumFractionDigits: 2});
function status(msg, err) { const s = document.getElementById("status"); s.textContent = msg; s.className = "status" + (err ? " err" : ""); }

function allItems() {
  const base = DATA.items.map(i => Object.assign({}, i, over[i.code] || {}));
  for (const c0 of custom) { const c = Object.assign({}, c0, {n: Number(c0.n) || 0, qtyHome: c0.qtyHome == null || !isFinite(Number(c0.qtyHome)) ? null : Number(c0.qtyHome)}); base.push(Object.assign({code: "custom/" + c.id, custom: true, pack: 1, unit: c.base || "each", qtyPod: c.qtyHome == null ? null : c.qtyHome * DATA.units, how: "added on this page", src: "[Steph]"}, c, over["custom/" + c.id] || {})); }
  return base.sort((a, b) => a.n - b.n);
}
function nextNumber() { return Math.max(0, ...DATA.items.map(i => i.n), ...(DATA.dormant || []).map(i => i.n), ...custom.map(c => c.n || 0)) + 1; }
const supName = id => (suppliers.find(s => s.id === id) || {}).name || "No supplier";
// Exact count kept; orders, display and prices use it rounded up to a whole unit (Steph 2026-11-10, B-bomid).
function needExact(it) { return it.qtyPod == null ? null : it.qtyPod / DATA.units * settings.homes; }
const up = v => Math.ceil(Math.round(v * 1e6) / 1e6);
// Items whose packs cannot be split between pods: each pod gets whole packs, shared by its homes; a part pod gets whole packs for its share.
function podPacks(qtyPod, size) { const full = Math.floor(settings.homes / DATA.units), rest = settings.homes - full * DATA.units; return up(qtyPod / size) * full + (rest ? up(qtyPod * rest / DATA.units / size) : 0); }
function need(it) { const e = needExact(it); if (e == null) return null; return it.per_pod ? podPacks(it.qtyPod, 1) : up(e); }
function perPodOf(code) { const it = DATA.items.find(i => i.code === code); return it && it.per_pod ? it.qtyPod : null; }
// Bulk (Steph 2026-11-10): a bulk line is a price break on another line of the same item (its
// "bulk of" line). It says: from this many of that line's buying units (packs, singles or ft), every
// one of them is at this price. It is never chosen on its own; it lowers its line's cost.
const numOk = v => v != null && v !== "" && !isNaN(v);
function baseOf(b) {
  const lines = options.filter(o => o.code === b.code && o.kind !== "bulk");
  if (b.of) return lines.find(o => o.id === b.of) || null;
  return lines.find(o => (o.supplier || "") === (b.supplier || "")) || lines[0] || null;
}
const plural = u => /^(ft|lf|sq ft|sq yd)$/.test(u) || /s$/.test(u) || /^packs of/.test(u) ? u : u + "s";
const SOLD = Object.entries(KINDS).filter(([v]) => v !== "bulk");
const unitsOf = (o, base) => o.kind === "pack" && Number(o.pack) !== 1 ? "packs of " + o.pack : base;
function optCost(o, q) {
  if (o.kind === "bulk") return null;
  if (q == null || !numOk(o.price)) return null;
  if (o.kind === "pack" && !(Number(o.pack) > 0)) return null;
  const p = Number(o.price), size = o.kind === "measure" || o.kind === "single" ? 1 : Math.max(1e-9, Number(o.pack) || 1);
  const pp = perPodOf(o.code);
  const count = o.kind === "measure" ? q : pp != null ? podPacks(pp, size) : Math.ceil(q / size - 1e-9);
  let best = {count, cost: count * p, perUnit: p / size, bulk: null};
  for (const b of options) {
    if (b.kind !== "bulk" || b.code !== o.code || !numOk(b.price) || !(Number(b.bulkQty) > 0)) continue;
    const base = baseOf(b);
    if (!base || base.id !== o.id || count + 1e-9 < Number(b.bulkQty)) continue;
    const cost = count * Number(b.price);
    if (cost < best.cost) best = {count, cost, perUnit: Number(b.price) / size, bulk: b};
  }
  return best;
}
function linkOf(v) { const s = String(v ?? "").trim(); if (!/^https?:\/\//i.test(s)) return null; try { const u = new URL(s); return u.protocol === "http:" || u.protocol === "https:" ? u.href : null; } catch (_) { return null; } }
function optsFor(code) { return options.filter(o => o.code === code); }

// Choose an option per item for the current mode (B-bomid).
function choose(list) {
  const out = {};
  const priced = list.map(it => ({it, q: need(it), os: optsFor(it.code).map(o => ({o, c: optCost(o, need(it))})).filter(x => x.c)}));
  if (settings.mode !== "simple") {
    const pref = suppliers.filter(s => Number(s.rank) > 0).sort((a, b) => a.rank - b.rank).map(s => s.id);
    for (const {it, os} of priced) {
      if (!os.length) continue;
      let best = os.reduce((a, b) => b.c.cost < a.c.cost ? b : a);
      if (settings.mode === "preferred" && pref.length) {
        const cap = best.c.cost * (1 + (Number(settings.tol) || 0) / 100) + 1e-9;
        for (const sid of pref) {
          const ok = os.filter(x => x.o.supplier === sid && x.c.cost <= cap);
          if (ok.length) { best = ok.reduce((a, b) => b.c.cost < a.c.cost ? b : a); break; }
        }
      }
      out[it.code] = best;
    }
    return out;
  }
  // Fewest suppliers: the supplier who can supply the most items fills first, then the next for what remains.
  let left = priced.filter(p => p.os.length);
  while (left.length) {
    const count = {};
    for (const p of left) for (const s of new Set(p.os.map(x => x.o.supplier || ""))) count[s] = (count[s] || 0) + 1;
    const top = Object.entries(count).sort((a, b) => b[1] - a[1] || supName(a[0]).localeCompare(supName(b[0])))[0][0];
    const rest = [];
    for (const p of left) {
      const mine = p.os.filter(x => (x.o.supplier || "") === top);
      if (mine.length) out[p.it.code] = mine.reduce((a, b) => b.c.cost < a.c.cost ? b : a); else rest.push(p);
    }
    left = rest;
  }
  return out;
}

// SITE-STOCK-BEGIN (d3, FOLLOWUPS 232 a): the site container's stock level per item. Claude's
// suggestion comes from config/sitepack.yaml (DATA.site); Steph's own level is saved on the item's
// doc in the items collection as siteStock and wins; clearing it falls back to the suggestion.
const SITE = DATA.site || {lines: {}, box: null};
function siteLine(code) { return SITE.lines[code] || null; }
function siteMine(it) { const v = it.siteStock; return v === null || v === undefined || v === "" || !isFinite(Number(v)) ? null : Number(v); }
function siteLevel(it) { const l = siteLine(it.code); if (!l) return null; const m = siteMine(it); return m === null ? l.suggest : m; }
// The box when it leaves (the planned work's tubs, loose lots, the shelf and its run stock, plus the
// site stock that rides in it) and the most it holds (adds the site stock that comes later with the
// van or a supplier, kept on the shelf). Shelf items take stow times their own room.
function boxTotals(list) {
  const b = SITE.box; if (!b) return null;
  let leaveV = b.fixed_cu_ft, leaveW = b.fixed_lb, mostV = b.fixed_cu_ft, mostW = b.fixed_lb, lines = 0, value = 0, unpriced = 0;
  for (const it of list) {
    const l = siteLine(it.code); if (!l) continue;
    const n = siteLevel(it); if (!(n > 0)) continue;
    lines += 1;
    const v = n * l.cu_ft * b.stow, w = n * l.lb;
    mostV += v; mostW += w;
    if (l.rides === "container") { leaveV += v; leaveW += w; }
    const x = it._pick; if (x && x.c && isFinite(x.c.perUnit)) value += n * x.c.perUnit; else unpriced += 1;
  }
  // d4: with the phase swap the later phases' tubs replace the first load's once the van has been
  if (b.swap_tubs) { mostV = Math.max(leaveV, mostV + b.swap_cu_ft); mostW = Math.max(leaveW, mostW + b.swap_lb); }
  return {leaveV, leaveW, mostV, mostW, lines, value, unpriced, inside: b.inside_cu_ft, check: b.check_lb, tubs: b.tubs, swapTubs: b.swap_tubs || 0};
}
function renderBox(list, pick) {
  const host = document.getElementById("box-stats"); if (!host) return;
  const t = boxTotals(list.map(it => Object.assign({}, it, {_pick: pick[it.code]})));
  if (!t) { host.innerHTML = ""; document.getElementById("box-help").textContent = "No site container data in this copy of the page."; return; }
  const f = v => Math.round(v).toLocaleString();
  const pct = v => Math.round(100 * v / t.inside) + "%";
  host.innerHTML = `<div class="stat ${t.leaveV > t.inside ? "over" : ""}"><b>${f(t.leaveV)} cu ft</b><span>Leaves the factory in the box, of ${f(t.inside)} cu ft (${pct(t.leaveV)})</span></div>`
    + `<div class="stat ${t.leaveW > t.check ? "over" : ""}"><b>${f(t.leaveW)} lb</b><span>Contents when it leaves; the trailer and crane checks used ${f(t.check)} lb</span></div>`
    + `<div class="stat ${t.mostV > t.inside ? "over" : ""}"><b>${f(t.mostV)} cu ft</b><span>Most it holds, once ${t.swapTubs ? "the van has swapped in the later phases and " : ""}the spares that come later are in (${pct(t.mostV)}), ${f(t.mostW)} lb</span></div>`
    + `<div class="stat"><b>${t.lines}</b><span>Items with site stock; about ${money(t.value)} a site${t.unpriced ? `, ${t.unpriced} not priced yet` : ""}</span></div>`;
  document.getElementById("box-help").textContent = `The box also holds the planned work for the four homes (${t.tubs} tubs, the loose items and the shelf); that part is fixed here.${t.swapTubs ? ` The rough-in and later phases' ${t.swapTubs} tubs come by van just before rough-in, and the van takes the first ${t.tubs} back.` : ""} Change an item's site stock in its row to see the box shrink or grow. Your number wins over Claude's suggestion; clear it to go back to the suggestion. Sizes and weights are estimates.`;
}
// SITE-STOCK-END

