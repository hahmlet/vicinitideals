// Shapes: a part's simple shapes (scene.py's list) turned into triangles and edge lines, in inches
// in the 3D model's frame. No drawing library and no page here, so it is tested on its own.
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.HomeShapes = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  function sink() { return { pos: [], nor: [], edge: [] }; }
  function tri(out, a, b, c, n) {
    out.pos.push(a[0], a[1], a[2], b[0], b[1], b[2], c[0], c[1], c[2]);
    for (let i = 0; i < 3; i++) out.nor.push(n[0], n[1], n[2]);
  }
  function quad(out, a, b, c, d, n) { tri(out, a, b, c, n); tri(out, a, c, d, n); }
  function line(out, a, b) { out.edge.push(a[0], a[1], a[2], b[0], b[1], b[2]); }

  // A box less its cut-outs, as a grid of cells: only the faces and edges you could see are kept,
  // so no seam shows where the grid lines run.
  function gridBox(out, b, cuts) {
    const lo = [b[0], b[1], b[2]], hi = [b[0] + b[3], b[1] + b[4], b[2] + b[5]];
    const at = [0, 1, 2].map((i) => {
      const v = [lo[i], hi[i]];
      cuts.forEach((c) => [c[i], c[i] + c[i + 3]].forEach((x) => { if (x > lo[i] + 1e-6 && x < hi[i] - 1e-6) v.push(x); }));
      return v.sort((p, q) => p - q).filter((x, k, all) => !k || x - all[k - 1] > 1e-6);
    });
    const n = at.map((v) => v.length - 1);
    const cells = new Uint8Array(n[0] * n[1] * n[2]);
    const id = (i, j, k) => i + n[0] * (j + n[1] * k);
    for (let i = 0; i < n[0]; i++) for (let j = 0; j < n[1]; j++) for (let k = 0; k < n[2]; k++) {
      const m = [i, j, k].map((q, a) => (at[a][q] + at[a][q + 1]) / 2);
      if (!cuts.some((c) => [0, 1, 2].every((a) => m[a] > c[a] && m[a] < c[a] + c[a + 3]))) cells[id(i, j, k)] = 1;
    }
    const full = (q) => q.every((v, a) => v >= 0 && v < n[a]) && cells[id(q[0], q[1], q[2])] === 1;
    for (let a = 0; a < 3; a++) {
      const u = (a + 1) % 3, v = (a + 2) % 3;
      for (let p = 0; p < n[a]; p++) for (let i = 0; i < n[u]; i++) for (let j = 0; j < n[v]; j++) {
        const q = []; q[a] = p; q[u] = i; q[v] = j;
        if (!full(q)) continue;
        [-1, 1].forEach((s) => {
          const r = q.slice(); r[a] += s;
          if (full(r)) return;
          const c = (iu, iv) => { const w = []; w[a] = at[a][p + (s > 0 ? 1 : 0)]; w[u] = at[u][i + iu]; w[v] = at[v][j + iv]; return w; };
          const nn = [0, 0, 0]; nn[a] = s;
          if (s > 0) quad(out, c(0, 0), c(1, 0), c(1, 1), c(0, 1), nn);
          else quad(out, c(0, 0), c(0, 1), c(1, 1), c(1, 0), nn);
        });
      }
      // edges along this axis: where the four cells round it are not all alike or flat across
      for (let p = 0; p < n[a]; p++) for (let i = 0; i <= n[u]; i++) for (let j = 0; j <= n[v]; j++) {
        const f = [[0, 0], [1, 0], [1, 1], [0, 1]].map(([du, dv]) => { const q = []; q[a] = p; q[u] = i - du; q[v] = j - dv; return full(q); });
        const count = f.filter(Boolean).length;
        if (count === 0 || count === 4 || (count === 2 && f[0] !== f[2])) continue;
        const e = (d) => { const w = []; w[a] = at[a][p + d]; w[u] = at[u][i]; w[v] = at[v][j]; return w; };
        line(out, e(0), e(1));
      }
    }
  }

  // Cut a flat outline into triangles (ear clipping; outlines here have a handful of corners).
  function triangles(pts) {
    const cross = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
    let area = 0;
    pts.forEach((p, i) => { const q = pts[(i + 1) % pts.length]; area += p[0] * q[1] - q[0] * p[1]; });
    const left = pts.map((_, i) => i);
    if (area < 0) left.reverse();
    const out = [];
    let guard = 0;
    while (left.length > 3 && guard++ < 500) {
      let cut = false;
      for (let i = 0; i < left.length; i++) {
        const a = left[(i + left.length - 1) % left.length], b = left[i], c = left[(i + 1) % left.length];
        if (cross(pts[a], pts[b], pts[c]) <= 1e-12) continue;
        const inside = left.some((k) => k !== a && k !== b && k !== c &&
          cross(pts[a], pts[b], pts[k]) >= 0 && cross(pts[b], pts[c], pts[k]) >= 0 && cross(pts[c], pts[a], pts[k]) >= 0);
        if (inside) continue;
        out.push([a, b, c]); left.splice(i, 1); cut = true;
        break;
      }
      if (!cut) break;
    }
    out.push([left[0], left[1], left[2]]);
    return { tris: out, ccw: area >= 0 };
  }

  // A flat outline run along an axis (0: outline in y,z along x; 1: outline in x,z along y).
  function prism(out, axis, s0, s1, pts) {
    const at = (s, p) => axis === 0 ? [s, p[0], p[1]] : [p[0], s, p[1]];
    const { tris, ccw } = triangles(pts);
    const nm = (s) => axis === 0 ? [s, 0, 0] : [0, s, 0];
    tris.forEach(([a, b, c]) => {
      const lo = [at(s0, pts[a]), at(s0, pts[b]), at(s0, pts[c])], hi = [at(s1, pts[a]), at(s1, pts[b]), at(s1, pts[c])];
      if (axis === 0) { tri(out, hi[0], hi[1], hi[2], nm(1)); tri(out, lo[0], lo[2], lo[1], nm(-1)); }
      else { tri(out, hi[0], hi[2], hi[1], nm(1)); tri(out, lo[0], lo[1], lo[2], nm(-1)); }
    });
    pts.forEach((p, i) => {
      const q = pts[(i + 1) % pts.length], du = q[0] - p[0], dv = q[1] - p[1], l = Math.hypot(du, dv) || 1;
      const sgn = ccw ? 1 : -1, n2 = [sgn * dv / l, -sgn * du / l];
      const n = axis === 0 ? [0, n2[0], n2[1]] : [n2[0], 0, n2[1]];
      const a = at(s0, p), b = at(s0, q), c = at(s1, q), d = at(s1, p);
      if ((axis === 0) === ccw) quad(out, a, b, c, d, n); else quad(out, a, d, c, b, n);
      line(out, a, b); line(out, d, c); line(out, a, d);
    });
  }

  const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const cross3 = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const unit = (a) => { const l = Math.hypot(a[0], a[1], a[2]) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };

  // A round run along its path, mitred at each bend like a pipe elbow; a bend too sharp to mitre
  // (over 120 degrees back on itself) is drawn as two straight legs meeting.
  function tube(out, dia, path) {
    const pts = path.filter((p, i) => !i || Math.hypot(...sub(p, path[i - 1])) > 1e-6);
    if (pts.length < 2) return;
    const r = dia / 2, sides = dia < 1 ? 6 : dia < 3 ? 10 : 18;
    const dirs = pts.slice(1).map((p, i) => unit(sub(p, pts[i])));
    let ring = null;
    const start = (at, d) => {
      const up = Math.abs(d[2]) < 0.9 ? [0, 0, 1] : [1, 0, 0];
      const u = unit(cross3(d, up)), v = cross3(d, u);
      const normals = [];
      for (let k = 0; k < sides; k++) {
        const t = 2 * Math.PI * k / sides, c = Math.cos(t), s = Math.sin(t);
        normals.push([u[0] * c + v[0] * s, u[1] * c + v[1] * s, u[2] * c + v[2] * s]);
      }
      return { n: normals, p: normals.map((q) => [at[0] + r * q[0], at[1] + r * q[1], at[2] + r * q[2]]) };
    };
    const cap = (rg, at, d, s) => {
      const n = [d[0] * s, d[1] * s, d[2] * s];
      for (let k = 0; k < sides; k++) {
        const a = rg.p[k], b = rg.p[(k + 1) % sides];
        if (s > 0) tri(out, at, a, b, n); else tri(out, at, b, a, n);
        if (dia >= 2) line(out, a, b);
      }
    };
    for (let i = 0; i < dirs.length; i++) {
      const d = dirs[i];
      if (!ring) { ring = start(pts[i], d); cap(ring, pts[i], d, -1); }
      const next = dirs[i + 1], bend = next && dot(d, next) > -0.5;
      const plane = bend ? unit([d[0] + next[0], d[1] + next[1], d[2] + next[2]]) : d;
      const far = ring.p.map((p) => {
        const t = dot(sub(pts[i + 1], p), plane) / dot(d, plane);
        return [p[0] + d[0] * t, p[1] + d[1] * t, p[2] + d[2] * t];
      });
      for (let k = 0; k < sides; k++) {
        const m = (k + 1) % sides;
        const a = ring.p[k], b = ring.p[m], c = far[m], e = far[k], na = ring.n[k], nb = ring.n[m];
        out.pos.push(...a, ...b, ...c, ...a, ...c, ...e);
        out.nor.push(...na, ...nb, ...nb, ...na, ...nb, ...na);
      }
      if (bend) {
        // the same ring seen from the next leg: its outward directions turn with the bend
        const at = pts[i + 1];
        ring = { p: far, n: far.map((p) => { const v = sub(p, at), t = dot(v, next); return unit([v[0] - next[0] * t, v[1] - next[1] * t, v[2] - next[2] * t]); }) };
      } else {
        cap({ p: far }, pts[i + 1], d, 1);
        ring = null;
      }
    }
  }

  function build(shapes, into) {
    const out = into || sink();
    shapes.forEach((s) => {
      if (s[0] === "b") gridBox(out, s.slice(1, 7), []);
      else if (s[0] === "c") gridBox(out, s.slice(1, 7), s[7]);
      else if (s[0] === "x") prism(out, 0, s[1], s[2], s[3]);
      else if (s[0] === "y") prism(out, 1, s[1], s[2], s[3]);
      else if (s[0] === "t") tube(out, s[1], s[2]);
      else throw new Error("unknown shape " + s[0]);
    });
    return out;
  }

  // -- words for lengths, as on a tape --------------------------------------------------------
  // On the screen to the nearest 1/4 in (1/16 under an inch, where a quarter would hide the size);
  // exactly, to 1/32.
  const parts = (v, exact) => exact ? 32 : Math.abs(v) < 1 ? 16 : 4;
  const count = (v, d) => Math.floor(Math.abs(v) * d + 0.5 + 1e-9);
  function inches(v, exact) {
    let d = parts(v, exact), n = count(v, d);
    const whole = Math.floor(n / d);
    n %= d;
    if (!n) return whole + " in";
    while (n % 2 === 0) { n /= 2; d /= 2; }
    return (whole ? whole + " " : "") + n + "/" + d + " in";
  }
  function feetOnly(v, exact) {
    const d = parts(v, exact), n = count(v, d), foot = 12 * d;
    if (n < foot) return inches(v, exact);
    return Math.floor(n / foot) + " ft" + (n % foot ? " " + inches((n % foot) / d, exact) : "");
  }
  function feet(v, exact) { const f = feetOnly(v, exact); return f.includes("ft") ? f + " (" + inches(v, exact) + ")" : f; }

  // -- measuring: a tap goes to the nearest corner or edge of what it hit, if one is close -----
  function snap(edges, p, reach) {
    let best = null, near = reach * 0.8;
    for (let i = 0; i < edges.length; i += 6) for (let k = 0; k < 6; k += 3) {
      const q = [edges[i + k], edges[i + k + 1], edges[i + k + 2]], d = Math.hypot(...sub(q, p));
      if (d < near) { near = d; best = { p: q, to: "corner" }; }
    }
    if (best) return best;
    near = reach * 0.6;
    for (let i = 0; i < edges.length; i += 6) {
      const a = [edges[i], edges[i + 1], edges[i + 2]], v = sub([edges[i + 3], edges[i + 4], edges[i + 5]], a);
      const t = Math.max(0, Math.min(1, dot(sub(p, a), v) / (dot(v, v) || 1)));
      const q = [a[0] + v[0] * t, a[1] + v[1] * t, a[2] + v[2] * t], d = Math.hypot(...sub(q, p));
      if (d < near) { near = d; best = { p: q, to: "edge" }; }
    }
    return best || { p, to: "surface" };
  }
  // Two tapped points: the straight distance, its parts, and between two facing surfaces the gap.
  function measure(a, b) {
    const v = sub(b.p, a.p), out = { straight: Math.hypot(...v), across: Math.abs(v[0]), deep: Math.abs(v[1]), up: Math.abs(v[2]), gap: null };
    if (a.n && b.n && Math.abs(dot(a.n, b.n)) > 0.999) {
      const g = Math.abs(dot(v, a.n));
      if (g > 0.05) out.gap = g;
    }
    return out;
  }

  // -- labels: none on top of another or behind a card ("taken" boxes); the bigger room first. Each
  // may slide about inside its room, then drops to its name alone, then to nothing --------------
  const SLIDES = [[0, 0], [0, 0.5], [0, -0.5], [0.5, 0], [-0.5, 0], [-0.5, -0.5], [-0.5, 0.5], [0.5, -0.5], [0.5, 0.5]];
  function placeLabels(list, w, h, blocked) {
    const taken = (blocked || []).slice(), out = {};
    list.slice().sort((a, b) => b.prio - a.prio).forEach((l) => {
      out[l.key] = null;
      const tries = l.sizes.flatMap((s) => SLIDES.map((q) => [s, q]));
      for (const [s, q] of tries) {
        const x = Math.max(2, Math.min(w - s.w - 2, l.x + q[0] * (l.hw || 0) - s.w / 2)), y = l.y + q[1] * (l.hh || 0) - s.h / 2;
        if (l.x < 0 || l.x > w || y < 0 || y + s.h > h) continue;
        if (taken.some((t) => x < t.x + t.w + 2 && x + s.w + 2 > t.x && y < t.y + t.h + 2 && y + s.h + 2 > t.y)) continue;
        taken.push({ x, y, w: s.w, h: s.h });
        out[l.key] = { x, y, full: s.full };
        break;
      }
    });
    return out;
  }

  return { build, inches, feet, feetOnly, snap, measure, placeLabels, triangles };
});

// The size control, a piece of its own so that typed sizes can take the chooser's place later. It
// shows finished sizes (outer face of trim to outer face of trim), calls choose(size) when one is
// wanted, and show(home) is told the home that is on the screen.
(function (root) {
  "use strict";
  root.HomeSize = function (box, sizes, choose, homes, pickHome) {
    const S = root.HomeShapes;
    const both = (o) => S.feetOnly(o.width) + " x " + S.feetOnly(o.depth);
    box.innerHTML = '<label class="field"><span>Building size</span><select></select></label><div class="grid homes" role="group" aria-label="Which home"></div><p></p><details><summary>Exact sizes</summary><div></div></details>';
    const pick = box.querySelector("select"), said = box.querySelector("p"), exact = box.querySelector("details div");
    sizes.forEach((s, i) => pick.appendChild(new Option((s.size === "today" ? "Today: " : "") + both(s.outside), s.size, !i)));
    pick.addEventListener("change", () => choose(pick.value));
    // one home at a time; the choices come with the data, so more can be offered later
    const which = (homes || []).map((h) => {
      const b = document.createElement("button");
      b.value = h.key; b.textContent = h.label;
      b.addEventListener("click", () => pickHome(h.key));
      box.querySelector(".homes").appendChild(b);
      return b;
    });
    function show(home, key) {
      which.forEach((b) => b.setAttribute("aria-pressed", String(b.value === key)));
      const o = home.outside, add = (tag, text, cls) => { const e = document.createElement(tag); e.textContent = text; if (cls) e.className = cls; said.appendChild(e); };
      pick.value = home.size;
      said.textContent = "";
      add("span", "Whole building of " + o.homes + " homes, wide x deep. ", "more");
      const end = key === "end";
      add("span", end ? "This end home: " : "This middle home: ");
      add("b", S.feetOnly(o.own) + " x " + S.feetOnly(o.depth));
      add("span", end ? " (to the middle of the gap beside its neighbour)" : " (middle of one gap to middle of the next)", "more");
      add("span", ". Measured outside, from the outer face of the trim to the outer face of the trim.");
      exact.textContent = "Building " + S.feet(o.width, true) + " x " + S.feet(o.depth, true) + "; this home " + S.feet(o.own, true) + " of its length.";
    }
    return { show };
  };
})(window);

// The home in 3D: draws one home's data with three.js and runs its own buttons. It knows no home by
// itself: every place, size and word comes from the data it is handed, and setHome() takes a newly
// solved one the same way. The 3D model's frame (x across, y front to back, z up, inches)
// is turned once, by the root group, into three.js's (y up).
// Placing it: HomeViewer.mount(container, {common, load, theme}). It fills that one element, whose
// size alone it goes by; its markup and styles stay inside a shadow root, so nothing leaks either
// way. options.tool() gives the drawing tool's two modules, for a page that has its own copy;
// without it the page's import map does. load(size) gives a home's data, now or as a promise, so a page can fetch or solve it.
(function (root) {
"use strict";
const S = root.HomeShapes, sizeControl = root.HomeSize;
const MARKUP = "<header id=\"top\">\n  <h1>The home in 3D<\/h1>\n  <div id=\"size\"><\/div>\n<\/header>\n<aside id=\"panel\">\n  <section id=\"sec-views\" class=\"sheet\">\n    <h2>View<\/h2>\n    <div class=\"grid\" id=\"views\">\n      <button data-view=\"whole\">Whole home<\/button>\n      <button data-view=\"front\">Front<\/button>\n      <button data-view=\"back\">Back<\/button>\n      <button data-view=\"up\">Upstairs from above<\/button>\n      <button data-view=\"down\">Downstairs from above<\/button>\n      <button data-view=\"walk\">Walk inside<\/button>\n    <\/div>\n    <div class=\"grid\" id=\"lens\">\n      <button value=\"depth\" aria-pressed=\"true\">With perspective<\/button>\n      <button value=\"flat\" aria-pressed=\"false\">Flat, no perspective<\/button>\n    <\/div>\n  <\/section>\n  <section id=\"sec-show\" class=\"sheet\">\n    <h2>What to show<\/h2>\n    <div class=\"grid two\" id=\"presets\"><\/div>\n    <div id=\"layers\"><\/div>\n    <label class=\"tick\"><input type=\"checkbox\" id=\"names\" checked><span>Room names and sizes<\/span><\/label>\n    <button id=\"theme\" class=\"plain\">Switch light or dark<\/button>\n  <\/section>\n  <section id=\"sec-measure\" class=\"wide-only\">\n    <button id=\"measure\" class=\"full\" aria-pressed=\"false\">Measure between two points<\/button>\n  <\/section>\n  <p id=\"help\" class=\"wide-only\">Drag to turn, scroll to zoom, right-drag to slide. Tap any part to see what it is.<\/p>\n<\/aside>\n<main id=\"stage\">\n  <canvas id=\"canvas\" tabindex=\"0\" aria-label=\"The home in 3D\"><\/canvas>\n  <svg id=\"over\" aria-hidden=\"true\"><\/svg>\n  <div id=\"labels\"><\/div>\n  <div id=\"hint\" role=\"status\" hidden><\/div>\n  <div id=\"card\" hidden>\n    <button id=\"close\" aria-label=\"Close\">Close<\/button>\n    <div id=\"card-body\"><\/div>\n  <\/div>\n  <div id=\"walkbar\" hidden>\n    <div class=\"grid\" id=\"doors\"><\/div>\n    <label class=\"field\"><span>Stand in<\/span><select id=\"room\"><\/select><\/label>\n    <div id=\"pad\">\n      <button data-go=\"left\" aria-label=\"Turn left\">Turn left<\/button>\n      <button data-go=\"forward\" aria-label=\"Forward\">Forward<\/button>\n      <button data-go=\"right\" aria-label=\"Turn right\">Turn right<\/button>\n      <button data-go=\"back\" aria-label=\"Back\">Back<\/button>\n    <\/div>\n  <\/div>\n  <div id=\"fail\" hidden><\/div>\n<\/main>\n<nav id=\"dock\">\n  <button data-sheet=\"sec-views\">Views<\/button>\n  <button data-sheet=\"sec-show\">What to show<\/button>\n  <button id=\"measure-2\" aria-pressed=\"false\">Measure<\/button>\n<\/nav>\n", STYLE = ":host { display: block; }\n#viewer {\n  all: initial; display: block; box-sizing: border-box;\n  --bg: #eef0f1; --card: #ffffff; --ink: #1d2124; --muted: #5a6269; --line: #d3d7da;\n  --accent: #1f5fa8; --on-accent: #ffffff; --edge: #4a4f55; --select: #e0218a;\n  --wood: #dcb888; --beam: #b9783f; --truss: #e2c48f; --sheathing: #d9ccb4; --deck: #d8c4a0;\n  --concrete: #c3c6c8; --metal: #8b939b; --insulation: #efb9c4;\n  color-scheme: light;\n  --siding: #dfe3e2; --trim: #fafbfa; --party: #c9c6bf; --surface: #f7f5f0; --ceiling: #ffffff; --door: #c4a57f; --glass: #8fc1e3;\n  --cabinet: #8fa39a; --counter: #55595e; --appliance: #b4bac0; --bath: #ffffff; --stair: #b98d5c;\n  --hot: #d2452f; --cold: #2b74d6; --drain: #3f4a86; --vent: #8f9ad0;\n  --cable: #e08a00; --lightwire: #6aa800; --elecbox: #b06400; --light: #ffd34d;\n  --supply: #3f9c6b; --return: #7a5bb5; --outside: #2a9aa8; --unit: #6d7680; --other: #ff6f3c;\n}\n#viewer[data-theme=\"dark\"] {\n  color-scheme: dark;\n  --bg: #15181b; --card: #1f2327; --ink: #eceae6; --muted: #a5acb3; --line: #3b4147;\n  --accent: #7db0ee; --on-accent: #10151a; --edge: #0b0d0f; --select: #ff5cb3;\n  --wood: #b08d60; --beam: #a4683a; --truss: #b89a68; --sheathing: #9c907b; --deck: #a08e6d;\n  --concrete: #7d8286; --metal: #868f98; --insulation: #b9838e;\n  --siding: #8d9594; --trim: #b9c0bf; --party: #6f706d; --surface: #a9a7a2; --ceiling: #b5b4b0; --door: #8a7253; --glass: #4d86ab;\n  --cabinet: #5f7369; --counter: #34383c; --appliance: #7f868d; --bath: #c9cccf; --stair: #8c6a44;\n  --hot: #ef6a55; --cold: #5c9cf0; --drain: #7f8be0; --vent: #aab2e0;\n  --cable: #f5a623; --lightwire: #b4f03c; --elecbox: #cf8420; --light: #ffdf70;\n  --supply: #56bd86; --return: #a386dd; --outside: #45bccb; --unit: #8d97a1; --other: #ff8f66;\n}\n* { box-sizing: border-box; }\n[hidden] { display: none !important; }\n#viewer { container-type: size; height: 100%; min-height: 320px; overflow: hidden; }\n#frame {\n  display: grid; grid-template: auto minmax(0, 1fr) / 296px minmax(0, 1fr); grid-template-areas: \"top stage\" \"panel stage\";\n  height: 100%; background: var(--bg); color: var(--ink);\n  font: 15px/1.4 system-ui, -apple-system, \"Segoe UI\", Roboto, Helvetica, Arial, sans-serif;\n}\nh1 { font-size: 18.5px; margin: 0 0 10px; }\nh2 { font-size: 15px; margin: 0 0 8px; }\nbutton, select {\n  font: inherit; color: var(--ink); background: var(--card); border: 1px solid var(--line);\n  border-radius: 8px; min-height: 40px; padding: 6px 10px; cursor: pointer;\n}\nbutton:hover { border-color: var(--accent); }\nbutton:focus-visible, select:focus-visible, input:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }\nbutton[aria-pressed=\"true\"] { background: var(--accent); border-color: var(--accent); color: var(--on-accent); }\n#top { grid-area: top; padding: 14px 14px 10px; background: var(--card); border-right: 1px solid var(--line); }\n#panel { grid-area: panel; scrollbar-width: thin; overflow-y: auto; padding: 4px 14px 14px; background: var(--card); border-right: 1px solid var(--line); }\n#panel section { margin: 10px 0 16px; }\n.field span { display: block; font-size: 13.5px; color: var(--muted); margin-bottom: 4px; }\n.field select { width: 100%; }\n#size .homes { margin-top: 8px; }\n#size p { margin: 6px 0 0; font-size: 13.5px; line-height: 1.35; color: var(--muted); }\n#size details { font-size: 13px; color: var(--muted); }\n#size summary { cursor: pointer; padding: 4px 0; }\n#size b { color: var(--ink); font-weight: 600; }\n.grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }\n#lens { margin-top: 12px; }\nbutton:disabled { opacity: 0.5; cursor: default; }\n.tick { display: flex; align-items: center; gap: 10px; min-height: 34px; cursor: pointer; }\n.tick input { width: 18px; height: 18px; margin: 0; accent-color: var(--accent); flex: none; }\n.dots { margin-left: auto; display: flex; gap: 3px; }\n.dots i { width: 11px; height: 11px; border-radius: 50%; border: 1px solid var(--line); }\n#layers { margin: 10px 0 6px; padding-bottom: 6px; border-bottom: 1px solid var(--line); }\n.plain { margin-top: 8px; min-height: 36px; width: 100%; color: var(--muted); }\n.full { width: 100%; }\n#help { color: var(--muted); font-size: 14px; margin: 0; }\n#stage { grid-area: stage; position: relative; overflow: hidden; }\n#canvas { position: absolute; inset: 0; width: 100%; height: 100%; display: block; touch-action: none; outline: none; }\n#over, #labels { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; }\n#over line { stroke: var(--select); stroke-width: 2.5; }\n#over circle { fill: var(--card); stroke: var(--select); stroke-width: 3; }\n#over text { fill: var(--ink); font-weight: 650; paint-order: stroke; stroke: var(--card); stroke-width: 5px; text-anchor: middle; }\n#labels button {\n  position: absolute; left: 0; top: 0; min-height: 0; padding: 3px 8px; text-align: center; white-space: nowrap;\n  pointer-events: auto; border-color: var(--line); font-size: 13px; line-height: 1.25; border-radius: 6px;\n}\n#labels b { display: block; font-weight: 650; }\n#labels .door { border: 2px solid var(--accent); }\n#card .act { margin-top: 10px; width: 100%; }\n#doors { margin-bottom: 8px; }\n#labels .open { border: 2px dashed var(--accent); }\n#hint {\n  position: absolute; left: 50%; top: 12px; transform: translateX(-50%); max-width: calc(100% - 24px); width: max-content;\n  background: var(--card); border: 1px solid var(--line); border-radius: 8px; padding: 8px 12px; text-align: center;\n}\n#card {\n  position: absolute; right: 14px; bottom: 14px; width: 330px; max-height: calc(100% - 28px); overflow-y: auto;\n  background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 14px 16px; box-shadow: 0 4px 18px rgba(0,0,0,0.16);\n}\n#card.left { right: auto; left: 14px; }\n#card.top { bottom: auto; top: 14px; }\n#card h3 { margin: 0 70px 8px 0; font-size: 17px; line-height: 1.3; }\n#card dl { margin: 0; }\n#card dt { color: var(--muted); font-size: 13.5px; margin-top: 7px; }\n#card dd { margin: 0; }\n#card .big { font-size: 21px; font-weight: 650; }\n#card p { margin: 10px 0 0; color: var(--muted); font-size: 14px; }\n#card details { margin-top: 10px; font-size: 13.5px; color: var(--muted); overflow-wrap: anywhere; }\n#card summary { cursor: pointer; min-height: 28px; }\n#close { position: absolute; right: 10px; top: 9px; min-height: 34px; padding: 3px 10px; font-size: 14px; }\n#walkbar { position: absolute; left: 14px; bottom: 14px; width: 270px; background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 12px; }\n#pad { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; margin-top: 10px; }\n#pad button { min-height: 46px; padding: 2px; touch-action: none; user-select: none; -webkit-user-select: none; }\n#pad [data-go=\"back\"] { grid-column: 2; }\n#fail { position: absolute; inset: 0; display: grid; place-content: center; padding: 24px; text-align: center; background: var(--bg); }\n#fail p { max-width: 460px; margin: 6px 0; }\n.only-message #frame { display: block; position: relative; }\n#dock { display: none; }\n\n@container (max-width: 760px) {\n  #frame { grid-template: auto minmax(0, 1fr) auto / minmax(0, 1fr); grid-template-areas: \"top\" \"stage\" \"dock\"; }\n  .wide-only { display: none; }\n  h1 { display: none; }\n  #top { padding: 8px 10px; border-right: 0; border-bottom: 1px solid var(--line); }\n  .field { display: flex; align-items: center; gap: 10px; }\n  #size .homes { margin-top: 6px; }\n  #size .homes button { min-height: 40px; }\n  #size p { margin-top: 4px; font-size: 12.5px; }\n  #doors { margin-bottom: 6px; }\n  #size .more { display: none; }\n  .field span { margin: 0; white-space: nowrap; }\n  .field select { min-width: 0; flex: 1; }\n  #dock {\n    grid-area: dock; display: grid; grid-template-columns: 1fr 1.3fr 1fr; gap: 8px; padding: 8px 10px calc(8px + env(safe-area-inset-bottom));\n    background: var(--card); border-top: 1px solid var(--line); z-index: 6;\n  }\n  #dock button { min-height: 48px; }\n  #panel {\n    grid-area: stage; align-self: end; z-index: 5; max-height: 100%; padding: 4px 12px 10px; border-right: 0;\n    border-top: 1px solid var(--line); border-radius: 14px 14px 0 0; box-shadow: 0 -4px 18px rgba(0,0,0,0.16); display: none;\n  }\n  #panel.open { display: block; }\n  #panel .sheet { display: none; margin-bottom: 4px; }\n  #panel .sheet.open { display: block; }\n  .grid button { min-height: 48px; }\n  .tick { min-height: 44px; }\n  #layers { display: grid; grid-template-columns: 1fr 1fr; column-gap: 14px; }\n  #layers .dots { display: none; }\n  #card { left: 8px; right: 8px; bottom: 8px; width: auto; max-height: 55%; padding: 12px 14px; z-index: 3; }\n  #card.left { left: 8px; right: 8px; }\n  #card.top { bottom: auto; top: 8px; }\n  #walkbar { left: 8px; right: 8px; bottom: 8px; width: auto; padding: 8px; }\n  #pad { grid-template-columns: repeat(4, 1fr); }\n  #pad button { min-height: 50px; font-size: 14.5px; }\n  #pad [data-go=\"back\"] { grid-column: auto; order: 1; }\n  #pad [data-go=\"right\"] { order: 2; }\n  #labels button { font-size: 12px; padding: 2px 6px; }\n}\n";
const [LAYER, LEVEL, COLOUR, NAME, SIZE, MATERIAL, FITTED, SOURCE, NOTE, ID, CODE, SHAPES, EXACT, DOES] = [...Array(14).keys()];
const PAST = 4000;  // display only: how far behind itself the flat view still sees, in
const TURN = "Drag to turn, pinch to zoom, two fingers to slide.";

// The markup and styles are the viewer's own, fixed text; what comes from a home's data goes in as
// text only. The styles are a sheet made here, not a style element, so a page whose security policy
// forbids inline styles can hold the viewer.
function dress(shadow) {
  const sheet = new CSSStyleSheet();
  sheet.replaceSync(STYLE);
  shadow.adoptedStyleSheets = [sheet];
  shadow.innerHTML = "<div id=\"viewer\"><div id=\"frame\">" + MARKUP + "</div></div>";
}
function say(box, why) {
  box.hidden = false;
  box.replaceChildren(...["The 3D picture could not load.", why].map((t, i) => {
    const p = document.createElement(i ? "p" : "h2");
    p.textContent = t;
    return p;
  }));
}
const wanted = (options) => options.theme || (root.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
// In place of the viewer, when there is no home to show: a plain message. An error whose words are
// fit to show carries them as err.plain.
function message(container, why, options) {
  const shadow = container.shadowRoot || container.attachShadow({ mode: "open" });
  dress(shadow);
  shadow.getElementById("viewer").dataset.theme = wanted(options || {});
  shadow.getElementById("frame").replaceChildren(shadow.getElementById("fail"));
  shadow.getElementById("viewer").classList.add("only-message");
  say(shadow.getElementById("fail"), why);
}

function mount(container, options) {
const COMMON = options.common;
  const MAX_OUT = COMMON.max_out;
const shadow = container.shadowRoot || container.attachShadow({ mode: "open" });
dress(shadow);
const $ = (id) => shadow.getElementById(id), all = (q) => shadow.querySelectorAll(q);
const viewer = $("viewer"), handle = { ready: null, destroy: () => shadow.replaceChildren() };

const fail = (why) => say($("fail"), why);

const dark = root.matchMedia("(prefers-color-scheme: dark)");
viewer.dataset.theme = wanted(options);
const css = (token) => getComputedStyle(viewer).getPropertyValue("--" + token).trim();

async function start() {
  let THREE, OrbitControls;
  const began = performance.now();
  try {
    // a page that keeps its own copy of the drawing tool says how to get it: options.tool()
    [THREE, { OrbitControls }] = await (options.tool ? options.tool() :
      Promise.all([import("three"), import("three/addons/controls/OrbitControls.js")]));
  } catch (err) {
    if (options.tool) return fail("The page's drawing tool did not arrive. Check the connection, then open the page again.");
    return fail("The page needs the internet once, to fetch its drawing tool. Check the connection, then open the page again.");
  }
  const canvas = $("canvas"), stage = $("stage"), ended = new AbortController();
  let renderer;
  try {
    renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
  } catch (err) {
    return fail("This browser or device has 3D pictures switched off. Try Chrome, Edge or Safari, or another computer or phone.");
  }
  renderer.setPixelRatio(Math.min(root.devicePixelRatio || 1, 2));
  renderer.localClippingEnabled = false;  // on only in the views that cut the home

  const scene = new THREE.Scene(), turn = new THREE.Group();
  turn.rotation.x = -Math.PI / 2;
  scene.add(turn);
  scene.add(new THREE.HemisphereLight(0xffffff, 0xb9b4aa, 2.1));
  const sun = new THREE.DirectionalLight(0xffffff, 1.3);
  sun.position.set(-0.55, 1, 0.8);
  scene.add(sun);
  const fill = new THREE.DirectionalLight(0xffffff, 0.45);
  fill.position.set(0.8, 0.3, -0.6);
  scene.add(fill);

  const camera = new THREE.PerspectiveCamera(38, 1, 4, 6000);
  const controls = new OrbitControls(camera, canvas);
  controls.minDistance = 30;
  controls.maxDistance = MAX_OUT;
  controls.screenSpacePanning = true;
  const at = (x, y, z) => new THREE.Vector3(x, z, -y);  // the model's frame to three.js's
  const from = (v) => [v.x, -v.z, v.y];
  // The flat view (no perspective) is drawn by a second camera that copies the first one's place each
  // time, as tall at the point looked at as the first one sees there. So turning, sliding, zooming and
  // switching between the two keep the direction, the target and the apparent size by themselves.
  const flatCamera = new THREE.OrthographicCamera(-1, 1, 1, -1, -PAST, 6000);
  const isFlat = () => state.flat && state.view !== "walk";
  const halfHigh = () => camera.position.distanceTo(controls.target) * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
  function eye() {
    camera.updateMatrixWorld();
    if (!isFlat()) return camera;
    const h = halfHigh(), w = h * camera.aspect;
    flatCamera.position.copy(camera.position);
    flatCamera.quaternion.copy(camera.quaternion);
    Object.assign(flatCamera, { left: -w, right: w, top: h, bottom: -h });
    flatCamera.updateProjectionMatrix();
    flatCamera.updateMatrixWorld();
    return flatCamera;
  }

  // -- materials: one per colour, repainted when light or dark changes --------------------------
  // (both sides, so that a part cut by a view from above is not see-through)
  const mats = new Map();
  // Seen from above, a floor is cut by this plane; lighting wiring ("free") is not, since it runs
  // over the ceiling and would be cut away. Views that cut nothing put the plane out of reach.
  const clip = new THREE.Plane(new THREE.Vector3(0, -1, 0), 1e9);
  const BEHIND = new Set(["truss", "wood", "beam", "insulation"]);  // pushed back a little more, so none shows through a finished face
  function material(token, free) {
    const key = token + (free ? "|free" : "");
    if (!mats.has(key)) {
      const glass = token === "glass";
      const m = new THREE.MeshLambertMaterial({ name: token, side: THREE.DoubleSide, transparent: glass, opacity: glass ? 0.45 : 1, depthWrite: !glass, polygonOffset: true, polygonOffsetFactor: BEHIND.has(token) ? 2 : token === "trim" ? -0.5 : 0.6, polygonOffsetUnits: 6, clippingPlanes: free ? [] : [clip] });
      if (free) m.transparent = true;  // solid, but drawn after all the rest: see onTop()
      m.color.set(css(token) || "#999999");
      if (token === "light") m.emissive.set(css(token)).multiplyScalar(0.5);
      mats.set(key, m);
    }
    return mats.get(key);
  }
  const edgeMat = new THREE.LineBasicMaterial({ transparent: true, opacity: 0.55, clippingPlanes: [clip] });
  const freeEdgeMat = new THREE.LineBasicMaterial({ transparent: true, opacity: 0.55 });
  const wireMat = new THREE.LineBasicMaterial({ transparent: true });  // lighting cable's middle line: seen at any zoom
  const pickMat = new THREE.MeshLambertMaterial({ polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -1 });
  const pickEdge = new THREE.LineBasicMaterial({ depthTest: false });
  function paint() {
    mats.forEach((m, key) => m.color.set(css(key.split("|")[0]) || "#999999"));
    edgeMat.color.set(css("edge"));
    freeEdgeMat.color.set(css("edge"));
    wireMat.color.set(css("lightwire"));
    pickMat.color.set(css("select"));
    pickEdge.color.set(css("select"));
    scene.background = new THREE.Color(css("bg"));
    all(".dots i").forEach((i) => { i.style.background = css(i.dataset.token); });
    draw();
  }

  // -- one home: every part's triangles joined by layer, floor and colour, so the whole home is a
  // few dozen drawings; "runs" says which triangles are whose, for tapping ---------------------
  let highest = 0;  // the top of the tallest part (the vent pipe over the roof), so that it is in the picture
  let home = null, sized = null, meshes = [], lines = [], picked = null;
  const state = { view: "whole", which: COMMON.homes[0].key, flat: false, on: new Set(), preset: "finished", measuring: false, a: null, b: null, part: null };
  const geometry = (pos, nor) => {
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(new Float32Array(pos), 3));
    if (nor) g.setAttribute("normal", new THREE.BufferAttribute(new Float32Array(nor), 3));
    return g;
  };
  function clear() {
    [...meshes, ...lines].forEach((m) => { turn.remove(m); m.geometry.dispose(); });
    meshes = []; lines = [];
    unpick();
  }
  // A size's data is its middle home, with what the end home has otherwise under "end".
  function compose(data) {
    const other = state.which === "end" && data.end;
    if (!other) return data;
    const less = (rows, drop) => { const gone = new Set(drop); return rows.filter((_, i) => !gone.has(i)); };
    return { ...data, ...other, parts: less(data.parts, other.drop_parts).concat(other.parts), surfaces: less(data.surfaces, other.drop_surfaces).concat(other.surfaces) };
  }
  function setWhich(which) {
    if (which === state.which) return;
    state.which = which;
    setHome(sized, true);  // the same view, layers, projection and place to look from
  }
  function setHome(given, stay) {
    clear();
    sized = given;
    const data = compose(given);
    home = data;
    sizes.show(data, state.which);
    const rows = [...data.parts, ...data.surfaces], solid = new Map(), edges = new Map(), wires = new Map();
    rows.forEach((row) => {
      const token = data.strings[row[COLOUR]], k = row[LAYER] + "|" + row[LEVEL], km = k + "|" + token;
      if (!solid.has(km)) solid.set(km, { pos: [], nor: [], edge: null, runs: [], row, token });
      if (!edges.has(k)) edges.set(k, { edge: [], row });
      const s = solid.get(km);
      s.edge = edges.get(k).edge;
      s.runs.push([s.pos.length / 9, row]);
      S.build(row[SHAPES], s);
      if (!isFree(row)) return;
      row[SHAPES].filter((q) => q[0] === "t" && q[1] < 2).forEach((q) => {
        if (!wires.has(k)) wires.set(k, { pos: [], row });
        q[2].slice(1).forEach((b, i) => wires.get(k).pos.push(...q[2][i], ...b));
      });
    });
    highest = 0;
    solid.forEach((s) => {
      for (let i = 2; i < s.pos.length; i += 3) highest = Math.max(highest, s.pos[i]);
      const m = new THREE.Mesh(geometry(s.pos, s.nor), material(s.token, isFree(s.row)));
      m.userData = { layer: s.row[LAYER], level: s.row[LEVEL], runs: s.runs, free: isFree(s.row) };
      meshes.push(m); turn.add(m);
    });
    edges.forEach((e) => {
      const l = new THREE.LineSegments(geometry(e.edge), isFree(e.row) ? freeEdgeMat : edgeMat);
      l.userData = { layer: e.row[LAYER], level: e.row[LEVEL], free: isFree(e.row) };
      lines.push(l); turn.add(l);
    });
    wires.forEach((w) => {
      const l = new THREE.LineSegments(geometry(w.pos), wireMat);
      l.userData = { layer: w.row[LAYER], level: w.row[LEVEL], free: true };
      lines.push(l); turn.add(l);
    });
    const used = new Set(rows.map((r) => r[LAYER]));
    all("#layers .tick").forEach((t, i) => { t.hidden = !used.has(i); });
    fillRooms();
    fillDoors();
    endMeasure();
    if (stay) { closeCard(); refresh(); } else show(state.view, true);
  }

  // -- what is seen: layers ticked, and the floors the view keeps -------------------------------
  const TOP = { up: 2, down: 0 };
  const isFree = (row) => COMMON.layers[row[LAYER]].key === "lightwire";
  // Seen from above, the lighting wiring of the floor on show is drawn over everything else, as on a
  // wiring plan: half of it runs under a truss or a wall's plates and would not be seen. The first
  // of its drawings in a picture forgets how near the rest is; they still hide one another.
  let wiped = -1;
  const wipe = (r) => { if (wiped !== r.info.render.frame) { wiped = r.info.render.frame; r.clearDepth(); } };
  const isOver = (o) => o.userData.free && o.userData.level === TOP[state.view];
  function onTop(o) {
    const over = isOver(o);
    o.renderOrder = over ? 5 : o.isMesh && o.material.name === "glass" ? 2 : 0;
    o.onBeforeRender = over ? wipe : () => {};
  }
  function refresh() {
    const top = TOP[state.view] === undefined ? 3 : TOP[state.view];
    [...meshes, ...lines].forEach((m) => {
      const key = COMMON.layers[m.userData.layer].key;
      m.visible = m.userData.level <= top && state.on.has(key);
      // from above, only the lights of the floor being looked at: the other floor's shine through
      if (key === "lights" && TOP[state.view] !== undefined && m.userData.level !== top) m.visible = false;
      onTop(m);
    });
    // framing behind a finished face gets no edge lines: from afar they would show through it
    const covered = state.on.has("board") || state.on.has("outside");
    lines.forEach((l) => { if (covered && ["walls", "frame"].includes(COMMON.layers[l.userData.layer].key)) l.visible = false; });
    // seen from above, a floor is cut just over its wall tops, so tall pipes do not stick out
    clip.constant = TOP[state.view] === undefined ? 1e9 : (state.view === "down" ? home.heights.walls_1 : home.heights.walls_2) + home.clip_above;
    renderer.localClippingEnabled = TOP[state.view] !== undefined;
    all("#lens button").forEach((b) => {
      b.disabled = state.view === "walk";
      b.setAttribute("aria-pressed", String((b.value === "flat") === isFlat()));
    });
    all("#layers input").forEach((c) => { c.checked = state.on.has(c.value); });
    all("#presets button").forEach((b) => b.setAttribute("aria-pressed", String(b.value === state.preset)));
    all("#views button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.view === state.view)));
    draw();
  }
  function preset(key) {
    state.preset = key;
    state.on = new Set(COMMON.presets[key].layers);
    refresh();
  }

  // -- the camera -------------------------------------------------------------------------------
  function frame(dir, lo, hi) {
    // far enough back that every corner of the box is in the picture, with a little air round it
    const mid = at((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2);
    dir.normalize();
    const right = new THREE.Vector3(0, 1, 0).cross(dir).normalize(), up = dir.clone().cross(right);
    const t = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)) * 0.93;
    let far = 0, wide = 0;  // the distance that fits it with perspective, and in the flat view
    for (let i = 0; i < 8; i++) {
      const c = at(i & 1 ? hi[0] : lo[0], i & 2 ? hi[1] : lo[1], i & 4 ? hi[2] : lo[2]).sub(mid);
      const side = Math.max(Math.abs(c.dot(right)) / camera.aspect, Math.abs(c.dot(up))) / t;
      far = Math.max(far, c.dot(dir) + side);
      wide = Math.max(wide, side);
    }
    // MAX_OUT, unless this home on this screen needs further to be seen whole (a narrow phone)
    controls.maxDistance = Math.max(MAX_OUT, far);
    controls.target.copy(mid);
    camera.position.copy(mid).addScaledVector(dir, state.flat ? wide : far);
    controls.update();
  }
  function show(view, keep) {
    const wasWalking = state.view === "walk";
    state.view = view;
    const { width: w, depth: d, heights: h } = home, roof = Math.max(h.walls_2 + 16, highest);
    const walking = view === "walk";
    controls.enabled = !walking;
    $("walkbar").hidden = !walking;
    camera.fov = walking ? 68 : 38;
    camera.near = walking ? 2 : 6;
    camera.updateProjectionMatrix();
    if (walking) { if (!wasWalking || keep) stand(home.rooms.find((r) => r.name === $("room").value) || home.rooms[0]); }
    else {
      // in the flat view Front, Back and the two from above are true elevations and plans
      const k = home.skin, box = (z0, z1) => [[state.which === "end" ? -k : 0, -k, z0], [w, d + k, z1]], above = new THREE.Vector3(0, 1, state.flat ? 1e-6 : 0.0005);
      const tilt = state.flat ? 0 : 0.12;
      if (view === "front") frame(new THREE.Vector3(0, tilt, 1), ...box(0, roof));
      else if (view === "back") frame(new THREE.Vector3(0, tilt, -1), ...box(0, roof));
      else if (view === "up") frame(above, ...box(h.floor_2, h.walls_2));
      else if (view === "down") frame(above, ...box(0, h.walls_1));
      else frame(new THREE.Vector3(-0.75, 0.62, 1), ...box(0, roof));
    }
    closeCard();
    hint(walking ? "Drag to look round. You can walk through walls and doors." : "", 5000);
    refresh();
  }

  function setFlat(flat) {
    state.flat = flat;
    refresh();
    if (!$("card").hidden) { place(); draw(); }
  }

  // -- walking ----------------------------------------------------------------------------------
  const me = { x: 0, y: 0, floor: 0, yaw: 0, pitch: 0 };  // yaw 0 looks to the back of the home
  const going = new Set();
  function look() {
    const c = Math.cos(me.pitch);
    camera.position.copy(at(me.x, me.y, me.floor + COMMON.eye_in));
    camera.lookAt(at(me.x + Math.sin(me.yaw) * c, me.y + Math.cos(me.yaw) * c, me.floor + COMMON.eye_in + Math.sin(me.pitch)));
    draw();
  }
  function stand(room) {
    const [x0, x1] = room.x, [y0, y1] = room.y, long = y1 - y0 >= x1 - x0;
    me.floor = room.level === 2 ? home.heights.floor_2 : 0;
    me.pitch = -0.08;
    me.x = long ? (x0 + x1) / 2 : x1 - Math.min(18, (x1 - x0) / 5);
    me.y = long ? y0 + Math.min(18, (y1 - y0) / 5) : (y0 + y1) / 2;
    me.yaw = long ? 0 : -Math.PI / 2;
    $("room").value = room.name;
    look();
  }
  function standDoor(door) {
    closeCard();
    if (state.view !== "walk") { endMeasure(); show("walk"); }
    me.floor = 0; me.pitch = -0.08;
    me.x = door.stand[0]; me.y = door.stand[1];
    me.yaw = door.front ? 0 : Math.PI;
    look();
  }
  function fillDoors() {
    $("doors").replaceChildren();
    home.doors.forEach((door) => {
      const b = document.createElement("button");
      b.textContent = door.label;
      b.addEventListener("click", () => { standDoor(door); canvas.focus(); });
      $("doors").appendChild(b);
    });
  }
  function doorCard(door) {
    const row = [...home.parts].find((r) => r[ID] === door.id);
    if (row) pick(row, door.at);
  }
  // shown from outside on its own side, on the plan of downstairs, and walking when nothing is in the way
  function doorSeen(door) {
    if (state.view === "up") return false;
    if (state.view === "down") return true;
    if (state.view !== "walk") { const y = from(camera.position)[1]; return door.front ? y < 0 : y > home.depth; }
    const p = project(door.at), r = canvas.getBoundingClientRect();
    if (!p.ok || p.x < 0 || p.x > r.width || p.y < 0 || p.y > r.height) return false;
    const hit = hitAt(r.left + p.x, r.top + p.y), far = camera.position.distanceTo(at(...door.at));
    return !hit || hit.row[ID] === door.id || hit.far > far - 12;
  }
  function fillRooms() {
    const was = $("room").value;
    $("room").replaceChildren();
    [[0, "Downstairs"], [2, "Upstairs"]].forEach(([level, label]) => {
      const g = document.createElement("optgroup");
      g.label = label;
      home.rooms.filter((r) => r.level === level).forEach((r) => g.appendChild(new Option(r.name, r.name)));
      $("room").appendChild(g);
    });
    if (home.rooms.some((r) => r.name === was)) $("room").value = was;
  }
  let last = 0;
  function step(now) {
    if (!going.size || state.view !== "walk") { last = 0; return; }
    const dt = last ? Math.min(0.1, (now - last) / 1000) : 0.016;
    last = now;
    const f = (going.has("forward") ? 1 : 0) - (going.has("back") ? 1 : 0);
    const s = (going.has("step-right") ? 1 : 0) - (going.has("step-left") ? 1 : 0);
    me.yaw += ((going.has("right") ? 1 : 0) - (going.has("left") ? 1 : 0)) * 1.4 * dt;
    const v = 60 * dt;  // inches: a slow indoor walk
    walkBy(f * v, s * v);
    requestAnimationFrame(step);
  }
  function walkBy(f, s) {
    const lim = (v, hi) => Math.max(-120, Math.min(hi + 120, v));
    me.x = lim(me.x + Math.sin(me.yaw) * f + Math.cos(me.yaw) * s, home.width);
    me.y = lim(me.y + Math.cos(me.yaw) * f - Math.sin(me.yaw) * s, home.depth);
    look();
  }
  function go(what, on) {
    if (on && !going.size) { going.add(what); requestAnimationFrame(step); }
    else if (on) going.add(what);
    else going.delete(what);
  }
  const KEYS = { ArrowUp: "forward", ArrowDown: "back", ArrowLeft: "left", ArrowRight: "right", w: "forward", s: "back", a: "step-left", d: "step-right" };
  viewer.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape") { closeCard(); if (state.measuring) endMeasure(); }
    const k = KEYS[ev.key];
    if (!k || state.view !== "walk" || /^(SELECT|INPUT)$/.test(ev.target.tagName)) return;
    ev.preventDefault();
    go(k, true);
  });
  viewer.addEventListener("keyup", (ev) => { if (KEYS[ev.key]) go(KEYS[ev.key], false); });
  viewer.addEventListener("focusout", () => going.clear());
  all("#pad button").forEach((b) => {
    b.addEventListener("pointerdown", (ev) => { ev.preventDefault(); b.setPointerCapture(ev.pointerId); go(b.dataset.go, true); });
    ["pointerup", "pointercancel", "lostpointercapture"].forEach((e) => b.addEventListener(e, () => go(b.dataset.go, false)));
    b.addEventListener("contextmenu", (ev) => ev.preventDefault());
    b.addEventListener("click", (ev) => { if (ev.detail === 0) { b.dataset.go === "left" ? me.yaw -= 0.3 : b.dataset.go === "right" ? me.yaw += 0.3 : walkBy(b.dataset.go === "back" ? -12 : 12, 0); look(); } });
  });
  canvas.addEventListener("wheel", (ev) => { if (state.view === "walk") { ev.preventDefault(); walkBy(-ev.deltaY * 0.12, 0); } }, { passive: false });

  // -- tapping ----------------------------------------------------------------------------------
  const ray = new THREE.Raycaster();
  function hitAt(px, py) {
    const r = canvas.getBoundingClientRect();
    ray.setFromCamera(new THREE.Vector2(((px - r.left) / r.width) * 2 - 1, 1 - ((py - r.top) / r.height) * 2), eye());
    // the flat view also draws what is behind its camera, so its line of sight starts back there
    if (isFlat()) ray.ray.origin.addScaledVector(ray.ray.direction, -PAST);
    const hits = ray.intersectObjects(meshes.filter((m) => m.visible), false).filter((h) => h.object.userData.free || clip.distanceToPoint(h.point) >= 0);
    // what is drawn on top is tapped first; measuring goes by what is nearest
    const hit = (!state.measuring && hits.find((h) => isOver(h.object))) || hits[0];
    if (!hit) return null;
    const runs = hit.object.userData.runs;
    let lo = 0, hi = runs.length - 1;
    while (lo < hi) { const m = (lo + hi + 1) >> 1; if (runs[m][0] <= hit.faceIndex) lo = m; else hi = m - 1; }
    const n = hit.face.normal;
    return { row: runs[lo][1], p: from(hit.point), n: [n.x, n.y, n.z], far: hit.distance };
  }
  const touches = new Set();
  let down = null;
  canvas.addEventListener("pointerdown", (ev) => {
    touches.add(ev.pointerId);
    down = touches.size === 1 ? { x: ev.clientX, y: ev.clientY, lx: ev.clientX, ly: ev.clientY, id: ev.pointerId, moved: false } : null;
    closeSheets();
    if (state.view === "walk") canvas.setPointerCapture(ev.pointerId);
  });
  canvas.addEventListener("pointermove", (ev) => {
    if (!down || ev.pointerId !== down.id) return;
    if (Math.hypot(ev.clientX - down.x, ev.clientY - down.y) > 6) down.moved = true;
    if (state.view === "walk" && down.moved) {
      me.yaw -= (ev.clientX - down.lx) * 0.0045;
      me.pitch = Math.max(-1.45, Math.min(1.45, me.pitch + (ev.clientY - down.ly) * 0.0045));
      look();
    }
    down.lx = ev.clientX; down.ly = ev.clientY;
  });
  canvas.addEventListener("pointerup", (ev) => {
    touches.delete(ev.pointerId);
    if (down && ev.pointerId === down.id && !down.moved) tap(ev.clientX, ev.clientY, ev.pointerType === "touch");
    down = null;
  });
  canvas.addEventListener("pointercancel", (ev) => { touches.delete(ev.pointerId); down = null; });

  function tap(px, py, finger) {
    const hit = hitAt(px, py);
    if (state.measuring) return mark(hit, finger);
    if (!hit) return closeCard();
    pick(hit.row, hit.p);
  }
  function unpick() {
    state.part = null;  // the chosen part's row and the point tapped
    if (!picked) return;
    picked.forEach((o) => { turn.remove(o); o.geometry.dispose(); });
    picked = null;
  }
  function pick(row, p) {
    unpick();
    state.part = { row, at: p || null };
    const s = S.build(row[SHAPES]);
    picked = [new THREE.Mesh(geometry(s.pos, s.nor), pickMat), new THREE.LineSegments(geometry(s.edge), pickEdge)];
    picked[1].renderOrder = 9;
    pickMat.clippingPlanes = pickEdge.clippingPlanes = isFree(row) ? [] : [clip];
    // a picked cable is drawn after the wiring it is part of
    const over = isFree(row) && row[LEVEL] === TOP[state.view];
    pickMat.transparent = pickEdge.transparent = over;
    pickMat.needsUpdate = pickEdge.needsUpdate = true;
    if (over) picked[0].renderOrder = 8;
    picked.forEach((o) => turn.add(o));
    const t = (i) => home.strings[row[i]];
    card(t(NAME), [["What it does", t(DOES)], ["Size", t(SIZE)], ["Made of", t(MATERIAL)], ["Who fits it", t(FITTED)], ["Where these numbers come from", t(SOURCE)]],
      t(NOTE), row[ID] ? [t(EXACT) ? "Exact size: " + t(EXACT) : "", "Part: " + row[ID], t(CODE) ? "Buying code: " + t(CODE) : ""] : null, p ? [p] : []);
    const door = home.doors.find((d) => d.id === row[ID]);
    if (door) {
      const b = document.createElement("button");
      b.className = "act"; b.textContent = "Go here";
      b.addEventListener("click", () => { standDoor(door); canvas.focus(); });
      $("card-body").insertBefore(b, $("card-body").children[1]);
    }
    draw();
  }
  // The card takes the first corner that covers none of the points it is about.
  let about = [];
  const area = (e) => { const a = stage.getBoundingClientRect(), b = e.getBoundingClientRect(); return { x: b.left - a.left, y: b.top - a.top, w: b.width, h: b.height }; };
  function place() {
    const box = $("card"), pts = about.map(project).filter((p) => p.ok);
    if (pts.length === 2) pts.push({ x: (pts[0].x + pts[1].x) / 2, y: (pts[0].y + pts[1].y) / 2 - 14 });
    let best = null;
    for (const c of ["", "left", "top", "top left"]) {
      box.className = c;
      const r = area(box), hid = pts.filter((p) => p.x > r.x - 30 && p.x < r.x + r.w + 30 && p.y > r.y - 16 && p.y < r.y + r.h + 16).length;
      if (!best || hid < best.hid) best = { c, hid };
      if (!hid) break;
    }
    box.className = best.c;
  }
  controls.addEventListener("end", () => { if (!$("card").hidden) { place(); draw(); } });
  function card(title, rows, note, details, points) {
    const box = $("card-body");
    box.replaceChildren();
    const add = (to, tag, text, cls) => { const e = document.createElement(tag); if (text) e.textContent = text; if (cls) e.className = cls; to.appendChild(e); return e; };
    add(box, "h3", title);
    const dl = add(box, "dl");
    rows.filter((r) => r[1]).forEach(([k, v, cls]) => { add(dl, "dt", k); add(dl, "dd", v, cls); });
    if (note) add(box, "p", note);
    if (details) {
      const d = add(box, "details");
      add(d, "summary", "Details");
      details.filter(Boolean).forEach((x) => add(d, "div", x));
    }
    $("card").hidden = false;
    $("walkbar").hidden = true;
    $("card").scrollTop = 0;
    about = points || [];
    place();
  }
  function closeCard() {
    $("card").hidden = true;
    $("walkbar").hidden = state.view !== "walk";
    unpick();
    draw();
  }

  // -- measuring --------------------------------------------------------------------------------
  function measureOn() {
    state.measuring = true; state.a = state.b = null;
    closeCard(); closeSheets();
    all("#measure, #measure-2").forEach((b) => b.setAttribute("aria-pressed", "true"));
    hint("Tap the first point.");
    draw();
  }
  function endMeasure() {
    state.measuring = false; state.a = state.b = null;
    all("#measure, #measure-2").forEach((b) => b.setAttribute("aria-pressed", "false"));
    hint("");
    draw();
  }
  const lower = (t) => t[0].toLowerCase() + t.slice(1);
  const spot = (p) => p.what + (p.to === "surface" ? "" : ", at its " + p.to);
  function mark(hit, finger) {
    if (!hit) return hint("Nothing there to measure from. Tap a wall, floor or part.");
    const px = finger ? 24 : 15;
    // px on the screen as inches at the tapped point
    const tall = isFlat() ? halfHigh() : hit.far * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
    const reach = px * 2 * tall / canvas.clientHeight;
    const s = S.snap(S.build(hit.row[SHAPES]).edge, hit.p, reach);
    const point = { p: s.p, n: hit.n, to: s.to, what: home.strings[hit.row[NAME]] };
    if (!state.a || state.b) { state.a = point; state.b = null; closeCard(); hint("Now tap the second point."); return draw(); }
    state.b = point;
    measured();
  }
  function measured() {  // the card for the two points held in state
    hint("");
    const m = S.measure(state.a, state.b), rows = [];
    if (m.gap !== null) rows.push(["Gap between the two surfaces", S.feet(m.gap), "big"]);
    if (m.gap !== null && m.straight - m.gap > 0.25) rows.push(["Straight line between the points", S.feet(m.straight)]);
    if (m.gap === null) rows.push(["Straight line between the points", S.feet(m.straight), "big"]);
    const finished = /^Finished/.test(state.a.what) || /^Finished/.test(state.b.what);
    rows.push(["Measured from", spot(state.a) + ", to " + lower(spot(state.b))]);
    [["Across the home", m.across], ["Front to back", m.deep], ["Up and down", m.up]].forEach(([k, v]) => { if (v >= 1 && m.straight - v > 1 / 32) rows.push([k, S.feet(v)]); });
    card("Measurement", rows, (finished ? "Finished faces include the wall board or siding. " : "These are bare parts, without wall board or siding. ") + "Tap again to start a new one.",
      ["Exactly: " + S.feet(m.gap === null ? m.straight : m.gap, true), "Across the home: " + S.feet(m.across, true), "Front to back: " + S.feet(m.deep, true), "Up and down: " + S.feet(m.up, true)], [state.a.p, state.b.p]);
    draw();
  }

  // -- the page over the picture: room labels, the measuring line --------------------------------
  const tmp = new THREE.Vector3();
  function project(p) {
    tmp.copy(at(...p)).project(eye());
    return { x: (tmp.x + 1) / 2 * canvas.clientWidth, y: (1 - tmp.y) / 2 * canvas.clientHeight, ok: tmp.z > -1 && tmp.z < 1 };
  }
  const spans = new Map();
  // what a room label must not cover: the card, the tapped points and the length on the line
  function blocked() {
    const out = $("card").hidden ? [] : [area($("card"))];
    [state.a, state.b].filter(Boolean).forEach((m) => { const p = project(m.p); out.push({ x: p.x - 12, y: p.y - 12, w: 24, h: 24 }); });
    const said = $("over").querySelector("text");
    if (said && state.b) out.push(area(said));
    return out;
  }
  function labels() {
    const level = TOP[state.view], list = [];
    const doors = $("names").checked ? home.doors.filter(doorSeen) : [];
    doors.forEach((door) => {
      const key = door.label;
      let e = spans.get(key);
      if (!e) {
        e = document.createElement("button");
        e.className = "door";
        e.innerHTML = "<b></b>";
        e.children[0].textContent = key;
        $("labels").appendChild(e);
        spans.set(key, e);
      }
      e.onclick = () => doorCard(home.doors.find((d) => d.label === key));
      e.hidden = false;
      const p = project(door.at), box = { w: e.offsetWidth, h: e.offsetHeight, full: true };
      // a door on screen near the edge keeps its whole label on screen
      const kept = (v, size, room) => (v < 0 || v > room ? v : Math.min(Math.max(v, size / 2 + 2), room - size / 2 - 2));
      if (p.ok) list.push({ key, hw: 40, hh: 40, x: kept(p.x, box.w, canvas.clientWidth), y: kept(p.y, box.h, canvas.clientHeight), sizes: [box], prio: 1e9 });
    });
    if (level !== undefined && $("names").checked) home.rooms.filter((r) => r.level === level).forEach((r) => {
      const z = level === 2 ? home.heights.floor_2 : 0, c = [(r.x[0] + r.x[1]) / 2, (r.y[0] + r.y[1]) / 2, z];
      let e = spans.get(r.name);
      if (!e) {
        e = document.createElement("button");
        e.innerHTML = "<b></b><span></span>";
        $("labels").appendChild(e);
        spans.set(r.name, e);
      }
      const size = (r.about ? "about " : "") + S.feetOnly(r.x[1] - r.x[0]) + " x " + S.feetOnly(r.y[1] - r.y[0]);
      if (e.dataset.size !== size) {
        e.dataset.size = size;
        e.children[0].textContent = r.name; e.children[1].textContent = size;
        e.classList.toggle("open", r.name.startsWith("Open space"));
        e.onclick = () => { unpick(); card(r.name, [["Across the home", S.feet(r.x[1] - r.x[0]), "big"], ["Front to back", S.feet(r.y[1] - r.y[0]), "big"], ["Where these numbers come from", r.source]], "", ["Exactly: " + S.feet(r.x[1] - r.x[0], true) + " across, " + S.feet(r.y[1] - r.y[0], true) + " front to back"], [c]); draw(); };
        e.hidden = false; e.children[1].hidden = false;
        const w = e.offsetWidth, h = e.offsetHeight;
        e.children[1].hidden = true;
        e.sizes = [{ w, h, full: true }, { w: e.offsetWidth, h: e.offsetHeight, full: false }];
      }
      const p = project(c);
      const q = project([r.x[1], r.y[1], z]);
      if (p.ok) list.push({ key: r.name, hw: q.x - p.x, hh: q.y - p.y, x: p.x, y: p.y, sizes: e.sizes, prio: (r.name.startsWith("Open space") ? 1e6 : 0) + (r.x[1] - r.x[0]) * (r.y[1] - r.y[0]) * (r.name.includes(": other part") ? 1e-6 : 1) });  // where there is no space for all, every room is named before a room's other part
    });
    const put = S.placeLabels(list, canvas.clientWidth, canvas.clientHeight, blocked());
    spans.forEach((e, k) => {
      const p = put[k];
      e.hidden = !p;
      if (!p) return;
      if (e.children[1]) e.children[1].hidden = !p.full;
      e.style.transform = "translate(" + p.x.toFixed(1) + "px," + p.y.toFixed(1) + "px)";
    });
  }
  let overlaid = "[]";
  function overlay() {
    const a = state.a && project(state.a.p), b = state.b && project(state.b.p), out = [];
    const add = (tag, at, text) => out.push([tag, Object.entries(at), text || ""]);
    if (a && b && a.ok && b.ok) add("line", { x1: a.x, y1: a.y, x2: b.x, y2: b.y });
    [a, b].forEach((p) => { if (p && p.ok) add("circle", { cx: p.x, cy: p.y, r: 6 }); });
    if (a && b && a.ok && b.ok) {
      const m = S.measure(state.a, state.b);
      add("text", { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 - 10 }, S.feetOnly(m.gap === null ? m.straight : m.gap));
    }
    const now = JSON.stringify(out);
    if (now === overlaid) return;
    overlaid = now;
    $("over").replaceChildren(...out.map(([tag, at, text]) => {
      const e = document.createElementNS($("over").namespaceURI, tag);
      at.forEach(([k, v]) => e.setAttribute(k, v));
      e.textContent = text;
      return e;
    }));
  }
  let hintTimer = 0;
  function hint(text, ms) {
    clearTimeout(hintTimer);
    $("hint").textContent = text;
    $("hint").hidden = !text;
    if (text && ms) hintTimer = setTimeout(() => { $("hint").hidden = true; }, ms);
  }

  // -- drawing only when something changed --------------------------------------------------------
  let due = false;
  function draw() { if (!due) { due = true; requestAnimationFrame(render); } }
  function render() {
    due = false;
    const w = stage.clientWidth, h = stage.clientHeight;
    if (!home || !w || !h) return;
    renderer.render(scene, eye());
    overlay();
    labels();
  }
  function resize() {
    const w = stage.clientWidth, h = stage.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h, false);
    const was = camera.aspect;
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    if (home && state.view !== "walk" && Math.abs(was - camera.aspect) > 0.02) show(state.view);
    render();
  }
  controls.addEventListener("change", draw);

  // -- the controls ------------------------------------------------------------------------------
  function closeSheets() {
    $("panel").classList.remove("open");
    all("#panel .sheet").forEach((s) => s.classList.remove("open"));
    all("#dock [data-sheet]").forEach((b) => b.setAttribute("aria-expanded", "false"));
  }
  COMMON.layers.forEach((l, i) => {
    const row = document.createElement("label");
    row.className = "tick";
    row.innerHTML = '<input type="checkbox"><span></span><span class="dots"></span>';
    row.children[0].value = l.key; row.children[1].textContent = l.label;
    row.querySelector("input").addEventListener("change", (ev) => {
      if (ev.target.checked) state.on.add(l.key); else state.on.delete(l.key);
      state.preset = null;
      closeCard();
      refresh();
    });
    (l.dots || []).forEach((t) => { const d = document.createElement("i"); d.dataset.token = t; row.lastChild.appendChild(d); });
    $("layers").appendChild(row);
  });
  Object.entries(COMMON.presets).forEach(([key, p]) => {
    const b = document.createElement("button");
    b.value = key; b.textContent = p.label;
    b.addEventListener("click", () => { closeCard(); preset(key); });
    $("presets").appendChild(b);
  });
  all("#lens button").forEach((b) => b.addEventListener("click", () => { closeSheets(); setFlat(b.value === "flat"); canvas.focus(); }));
  all("#views button").forEach((b) => b.addEventListener("click", () => { closeSheets(); if (b.dataset.view === "walk") endMeasure(); show(b.dataset.view); canvas.focus(); }));
  all("#dock [data-sheet]").forEach((b) => b.addEventListener("click", () => {
    const open = $(b.dataset.sheet).classList.contains("open");
    closeSheets();
    if (open) return;
    $("panel").classList.add("open"); $(b.dataset.sheet).classList.add("open");
    b.setAttribute("aria-expanded", "true");
  }));
  all("#measure, #measure-2").forEach((b) => b.addEventListener("click", () => { if (state.measuring) { endMeasure(); closeCard(); } else measureOn(); }));
  $("close").addEventListener("click", () => { state.a = state.b = null; closeCard(); if (state.measuring) hint("Tap the first point."); });
  $("names").addEventListener("change", draw);
  $("room").addEventListener("change", (ev) => { stand(home.rooms.find((r) => r.name === ev.target.value)); canvas.focus(); });
  $("theme").addEventListener("click", () => { viewer.dataset.theme = viewer.dataset.theme === "dark" ? "light" : "dark"; paint(); });
  if (!options.theme) dark.addEventListener("change", () => { viewer.dataset.theme = dark.matches ? "dark" : "light"; paint(); }, { signal: ended.signal });
  // the size control is a piece of its own (size.js): it asks for a size, and is told what came
  let asked = 0;
  async function choose(size) {
    const n = ++asked, last = sized;
    try {
      const data = await options.load(size);
      if (n === asked) setHome(data);
    } catch (err) {
      if (!last) throw err;
      if (!err.plain) console.error(err);
      if (n !== asked) return;
      if (sized !== last) setHome(last, true);  // it broke half drawn
      sizes.show(home, state.which); hint((err.plain || "That size could not load.") + " Still showing the last one.", 6000);
    }
  }
  const sizes = (options.sizeControl || sizeControl)($("size"), COMMON.sizes, choose, COMMON.homes, setWhich);

  state.on = new Set(COMMON.presets.finished.layers);
  camera.aspect = stage.clientWidth / Math.max(1, stage.clientHeight);
  renderer.setSize(stage.clientWidth, stage.clientHeight, false);
  await choose(COMMON.sizes[0].size);
  paint();
  const watch = new ResizeObserver(resize);
  watch.observe(stage);
  render();
  hint(root.matchMedia("(pointer: coarse)").matches ? TURN + " Tap a part to see what it is." : "", 6000);
  Object.assign(handle, {
    measured, setHome, choose, setWhich, standDoor, me, walkTo: look, show, preset, setFlat, eye, pick, tap, stand, state, camera, controls, project, render, renderer,
    setTheme: (t) => { viewer.dataset.theme = t; paint(); },
    home: () => home, info: () => renderer.info.render, took: performance.now() - began,
    destroy: () => { ended.abort(); watch.disconnect(); controls.dispose(); clear(); renderer.dispose(); shadow.replaceChildren(); },
  });
}
handle.ready = start().catch((err) => { if (!err.plain) console.error(err); fail(err.plain || "Something went wrong while drawing the home."); });
return handle;
}
root.HomeViewer = { mount, message };
})(window);

// The feedback box: words, pictures of what is on screen, and every setting of the home, sent as
// one note (note.py says the form). HomeFeedback.attach(viewer, container, options), where viewer
// is what HomeViewer.mount gave, ready, and container the element it fills. options:
//   send     the address a note is posted to: the one thing that differs from page to page
//   facts    facts(size) gives {design_key, source_commit, data_date} for the size on screen
//   headers  more request headers, if the page's site needs them
//   away     what to say when the address does not answer
// It gives back {settings, restore, picture, open}; replay.py uses the first three.
// Nothing here is put on the page as HTML: text goes in as text, pictures onto a canvas.
(function (root) {
"use strict";
const STYLE = "/* The feedback box (feedback.js), inside the viewer's own frame. Every class starts with fb-.\n   --fb-high and --fb-low: how much of the picture area is out of sight above and below (fit). */\n#viewer { --fb-high: 0px; --fb-low: 0px; contain: layout; }\n#stage { --fb-seen: calc(100% - var(--fb-high) - var(--fb-low)); }\n.fb-box {\n  position: absolute; right: 14px; top: calc(14px + var(--fb-high)); width: 320px; max-height: calc(var(--fb-seen) - 28px); z-index: 5;\n  display: flex; flex-direction: column; overflow-y: auto;\n  background: var(--card); color: var(--ink); border: 2px solid var(--accent); border-radius: 12px; padding: 10px 12px; box-shadow: 0 4px 18px rgba(0,0,0,0.16);\n}\n.fb-head, .fb-row { flex: none; }\n.fb-body { flex: 0 1 auto; min-height: 44px; display: flex; flex-direction: column; overflow-y: auto; }\n.fb-thumbs, .fb-said { flex: none; }\n.fb-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px; }\n.fb-head h2 { margin: 0; font-size: 16px; }\n.fb-close { min-height: 32px; padding: 2px 10px; font-size: 14px; }\n.fb-text {\n  display: block; flex: 0 1 auto; width: 100%; resize: vertical; min-height: 52px; font: inherit; font-size: 16px; line-height: 1.35;\n  color: var(--ink); background: var(--bg); border: 1px solid var(--line); border-radius: 8px; padding: 8px;\n}\n.fb-text:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }\n.fb-row { display: grid; grid-template-columns: 1.5fr 1fr; gap: 8px; margin-top: 8px; }\n.fb-send:not(:disabled) { background: var(--accent); border-color: var(--accent); color: var(--on-accent); }\n.fb-thumbs { display: flex; gap: 8px; overflow-x: auto; margin-top: 8px; }\n.fb-thumbs:empty { display: none; }\n.fb-thumb { flex: none; display: grid; justify-items: center; }\n.fb-thumb canvas { height: 56px; display: block; border: 1px solid var(--line); border-radius: 6px; }\n.fb-remove { min-height: 30px; padding: 2px 6px; border: 0; background: none; color: var(--muted); font-size: 13px; text-decoration: underline; }\n.fb-said { margin: 8px 0 0; font-size: 14px; }\n.fb-said:empty { display: none; }\n.fb-bad { color: #b3261e; }\n#viewer[data-theme=\"dark\"] .fb-bad { color: #ff9d94; }\n/* little height, as over a phone's keyboard: the words and Send, and the rest comes back after */\n.fb-tight .fb-box { flex-direction: row; align-items: flex-start; gap: 8px; padding: 4px 6px; }\n.fb-tight .fb-head, .fb-tight .fb-thumbs, .fb-tight .fb-snap { display: none; }\n.fb-tight .fb-body { flex: 1; min-width: 0; min-height: 0; max-height: 100%; }\n.fb-tight .fb-row { display: block; margin: 0; }\n/* the part card keeps clear of the box: beside it when there is room */\n@container (min-width: 1040px) {\n  .fb-on #card { right: 348px; bottom: calc(14px + var(--fb-low)); max-height: calc(var(--fb-seen) - 28px); }\n  .fb-on #card.left { right: auto; }\n  .fb-on #card.top { bottom: auto; top: calc(14px + var(--fb-high)); }\n}\n/* else below it, whichever corner it would take: the two shares and the edges come to 8px short of\n   the whole, so they cannot meet at any height */\n@container (max-width: 1039.98px) {\n  .fb-box { top: calc(8px + var(--fb-high)); max-height: calc(var(--fb-seen) * 0.58 - 12px); }\n  .fb-on #card, .fb-on #card.top { top: auto; bottom: calc(8px + var(--fb-low)); max-height: calc(var(--fb-seen) * 0.42 - 12px); }\n}\n@container (max-width: 760px) {\n  #dock { grid-template-columns: 1fr 1.25fr 1.05fr 1.15fr; gap: 6px; }\n  #dock button { padding: 4px; font-size: 14px; }\n  .fb-box { left: 8px; right: 8px; width: auto; padding: 8px 10px; }\n  .fb-head { margin-bottom: 4px; }\n  .fb-text { height: 44px; min-height: 44px; resize: none; }\n  .fb-text:focus { height: 92px; }\n  .fb-row, .fb-thumbs, .fb-said { margin-top: 6px; }\n  .fb-row button { min-height: 44px; }\n  .fb-thumb { display: flex; align-items: center; }\n  .fb-thumb canvas { height: 40px; }\n  .fb-remove { min-height: 40px; }\n  .fb-tight .fb-box { padding: 4px 6px; }\n  .fb-tight .fb-row, .fb-tight .fb-text:focus { margin: 0; height: 44px; }\n  /* fixed is to #viewer here, so the picture area does not cut them off */\n  .fb-over .fb-box { position: fixed; top: calc(4px + var(--fb-top)); max-height: calc(var(--fb-all) * 0.5 - 8px); }\n  .fb-over .fb-text, .fb-over .fb-text:focus { height: 88px; }\n  .fb-over.fb-on #card, .fb-over.fb-on #card.top { position: fixed; bottom: calc(8px + var(--fb-foot)); max-height: calc(var(--fb-all) * 0.5 - 8px); }\n}\n";
const FORMAT = 1, KIND = "home-viewer-note", MAX_TEXT = 5000, MAX_PICTURES = 6, MAX_BYTES = 1000000, MAX_SIDE = 1600, WAIT_MS = 60000;
const TIGHT = 260;  // px: with less height than this the box is only the words and Send (an estimate)
const OVER = 60;  // px: with less than this above the picture area there is nothing to gain up there (an estimate)
const [LAYER, NAME, ID] = [0, 3, 9];  // columns of a part's row (view.js)
const AWAY = "It could not be sent. Check the connection, then press Send again.";
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text) e.textContent = text; return e; };
const button = (cls, text, act) => { const b = el("button", cls, text); b.type = "button"; b.addEventListener("click", act); return b; };
const newId = () => [...crypto.getRandomValues(new Uint8Array(16))].map((b) => b.toString(16).padStart(2, "0")).join("");
// no control characters and no broken half characters, which no store would take
const clean = (t) => t.replace(/\r\n?/g, "\n").replace(/[\x00-\x08\x0b-\x1f\x7f]/g, "").replace(/\p{Surrogate}/gu, "\ufffd");
const line = (t, most) => clean(t).replace(/\s+/g, " ").trim().slice(0, most);

// -- the picture: the 3D drawing, then what the page lays over it, painted from the page itself ----
function paintBox(ctx, e, r) {
  const s = getComputedStyle(e), b = parseFloat(s.borderTopWidth) || 0, round = Math.min(parseFloat(s.borderTopLeftRadius) || 0, r.height / 2, r.width / 2);
  ctx.beginPath();
  ctx.roundRect(r.left + b / 2, r.top + b / 2, Math.max(0, r.width - b), Math.max(0, r.height - b), round);
  ctx.fillStyle = s.backgroundColor;
  ctx.fill();
  if (!b) return;
  ctx.setLineDash(s.borderTopStyle === "dashed" ? [b * 3, b * 2] : []);
  ctx.lineWidth = b; ctx.strokeStyle = s.borderTopColor;
  ctx.stroke();
  ctx.setLineDash([]);
}
function paintText(ctx, node) {
  const s = getComputedStyle(node.parentElement), range = document.createRange();
  ctx.font = `${s.fontStyle} ${s.fontWeight} ${s.fontSize} ${s.fontFamily}`;
  ctx.fillStyle = s.color; ctx.textAlign = "left"; ctx.textBaseline = "alphabetic";
  const m = ctx.measureText("Mg"), up = m.fontBoundingBoxAscent, tall = up + m.fontBoundingBoxDescent;
  const put = (from, to) => {
    range.setStart(node, from); range.setEnd(node, to);
    const at = range.getClientRects();
    if (at.length > 1 && to - from > 1) for (let i = from; i < to; i++) put(i, i + 1);  // a long word broken over two lines
    else if (at.length) ctx.fillText(node.data.slice(from, to), at[0].left, at[0].top + (at[0].height - tall) / 2 + up);
  };
  for (const w of node.data.matchAll(/\S+/g)) put(w.index, w.index + w[0].length);
}
function paint(ctx, e) {
  if (e.hidden || getComputedStyle(e).display === "none") return;
  const r = e.getBoundingClientRect();
  if (!r.width || !r.height) return;
  ctx.save();
  paintBox(ctx, e, r);
  if (getComputedStyle(e).overflowY !== "visible") { ctx.beginPath(); ctx.rect(r.left, r.top, r.width, r.height); ctx.clip(); }
  const shut = e.tagName === "DETAILS" && !e.open;
  e.childNodes.forEach((c) => {
    if (c.nodeType === 3) paintText(ctx, c);
    else if (c.nodeType === 1 && !(shut && c.tagName !== "SUMMARY")) paint(ctx, c);
  });
  ctx.restore();
}
function paintMarks(ctx, svg, corner) {
  ctx.save();
  ctx.translate(corner.left, corner.top);
  [...svg.children].forEach((e) => {
    const s = getComputedStyle(e), n = (k) => Number(e.getAttribute(k));
    ctx.fillStyle = s.fill; ctx.strokeStyle = s.stroke; ctx.lineWidth = parseFloat(s.strokeWidth) || 1; ctx.lineJoin = "round";
    ctx.beginPath();
    if (e.tagName === "line") { ctx.moveTo(n("x1"), n("y1")); ctx.lineTo(n("x2"), n("y2")); ctx.stroke(); }
    else if (e.tagName === "circle") { ctx.arc(n("cx"), n("cy"), n("r"), 0, 2 * Math.PI); ctx.fill(); ctx.stroke(); }
    else if (e.tagName === "text") {
      ctx.font = `${s.fontWeight} ${s.fontSize} ${s.fontFamily}`; ctx.textAlign = "center"; ctx.textBaseline = "alphabetic";
      ctx.strokeText(e.textContent, n("x"), n("y")); ctx.fillText(e.textContent, n("x"), n("y"));
    }
  });
  ctx.restore();
}
function shoot(viewer, $) {
  const stage = $("stage").getBoundingClientRect(), gl = $("canvas");
  const scale = Math.min(root.devicePixelRatio || 1, 2, MAX_SIDE / Math.max(stage.width, stage.height));
  const out = el("canvas"), ctx = out.getContext("2d");
  out.width = Math.min(MAX_SIDE, Math.round(stage.width * scale)); out.height = Math.min(MAX_SIDE, Math.round(stage.height * scale));
  viewer.render();  // the drawing is only there until the browser shows it, so it is copied at once
  ctx.drawImage(gl, 0, 0, out.width, out.height);
  ctx.scale(out.width / stage.width, out.height / stage.height);
  ctx.translate(-stage.left, -stage.top);
  paintMarks(ctx, $("over"), stage);
  [...$("labels").children].forEach((e) => paint(ctx, e));
  paint(ctx, $("card"));
  let q = 0.9, url, bytes;
  do {  // smaller by quality first, so that what is on it stays readable
    url = out.toDataURL("image/jpeg", q);
    const data = url.slice(url.indexOf(",") + 1);
    bytes = data.length / 4 * 3 - (data.endsWith("==") ? 2 : data.endsWith("=") ? 1 : 0);
    q -= 0.15;
  } while (bytes > MAX_BYTES && q > 0.2);
  if (!url.startsWith("data:image/jpeg") || bytes > MAX_BYTES) throw new Error("no picture");
  return { type: "image/jpeg", width: out.width, height: out.height, bytes, data: url.slice(url.indexOf(",") + 1) };
}

// -- the settings: read off the viewer, and put back on it --------------------------------------
const shown = (v) => [v.x, -v.z, v.y];  // three.js's frame to the home's: x across, y to the back, z up, inches
function readSettings(viewer, $, facts) {
  const { state, camera, controls, me } = viewer, home = viewer.home(), walking = state.view === "walk";
  const rows = [...home.parts, ...home.surfaces], dir = camera.getWorldDirection(camera.position.clone());
  const far = camera.position.distanceTo(controls.target), layers = {};
  $("viewer").querySelectorAll("#layers input").forEach((c) => { layers[c.value] = state.on.has(c.value); });
  const p = state.part, title = $("card").hidden ? null : $("card-body").querySelector("h3");
  const f = facts(home.size), stage = $("stage");
  return {
    design_key: f.design_key, source_commit: f.source_commit, data_date: f.data_date,
    size: home.size,
    outside: { homes: home.outside.homes, width: home.outside.width, depth: home.outside.depth, own: home.outside.own },
    framing: { width: home.width, depth: home.depth },
    home: state.which, view: state.view, lens: state.flat ? "flat" : "depth",
    camera: {
      at: shown(camera.position), to: walking ? shown(camera.position).map((v, i) => v + shown(dir)[i]) : shown(controls.target),
      direction: shown(dir), distance: walking ? 1 : far,
      tall: 2 * (walking ? 1 : far) * Math.tan(camera.fov * Math.PI / 360), angle: camera.fov,
    },
    walk: walking ? { x: me.x, y: me.y, floor: me.floor, yaw: me.yaw, pitch: me.pitch } : null,
    look: state.preset || null, layers, names: $("names").checked, theme: $("viewer").dataset.theme,
    part: p ? { id: p.row[ID], row: rows.indexOf(p.row), kind: $("viewer").querySelectorAll("#layers input")[p.row[LAYER]].value, title: line(home.strings[p.row[NAME]], 600), at: p.at } : null,
    card: title ? line(title.textContent, 600) : null,
    measure: { on: state.measuring, points: [state.a, state.b].filter(Boolean).map((m) => ({ at: m.p, normal: m.n, to: m.to, what: line(m.what, 600) })) },
    window: { width: root.innerWidth, height: root.innerHeight, stage_width: stage.clientWidth, stage_height: stage.clientHeight, pixel_ratio: root.devicePixelRatio || 1 },
    time: new Date().toISOString(),
  };
}
// The home must already be there at the note's size (choose). Gives what could not be put back.
function putBack(viewer, $, s) {
  const { state, camera, controls, me } = viewer, lost = [];
  viewer.setTheme(s.theme);
  viewer.setWhich(s.home);
  $("names").checked = s.names;
  state.flat = s.lens === "flat";
  state.on = new Set(Object.keys(s.layers).filter((k) => s.layers[k]));
  state.preset = s.look;
  viewer.show(s.view, true);
  if (s.walk) { Object.assign(me, s.walk); viewer.walkTo(); }
  else {
    controls.maxDistance = Math.max(controls.maxDistance, s.camera.distance);
    camera.position.set(s.camera.at[0], s.camera.at[2], -s.camera.at[1]);
    controls.target.set(s.camera.to[0], s.camera.to[2], -s.camera.to[1]);
    controls.update();
  }
  viewer.render();
  const home = viewer.home(), rows = [...home.parts, ...home.surfaces];
  state.measuring = s.measure.on;
  $("viewer").querySelectorAll("#measure, #measure-2").forEach((b) => b.setAttribute("aria-pressed", String(s.measure.on)));
  [state.a, state.b] = [0, 1].map((i) => s.measure.points[i]).map((p) => (p ? { p: p.at, n: p.normal, to: p.to, what: p.what } : null));
  if (s.part) {
    const named = (r) => home.strings[r[NAME]] === s.part.title;
    const row = s.part.id ? rows.find((r) => r[ID] === s.part.id) : [rows[s.part.row], ...rows].find((r) => r && !r[ID] && named(r));
    if (row) viewer.pick(row, s.part.at); else lost.push("the chosen part, " + s.part.title);
  } else if (state.b && s.card) viewer.measured();
  else if (s.card) {
    const room = [...$("labels").children].find((e) => e.firstChild && e.firstChild.textContent === s.card);
    if (room) room.click(); else lost.push("the card " + s.card);
  }
  viewer.render();
  return lost;
}

// -- the draft, kept in this browser until it is sent, so a reload does not lose it ----------------
function draftStore(name) {
  const open = new Promise((yes, no) => {
    const ask = indexedDB.open("home-feedback", 1);
    ask.onupgradeneeded = () => ask.result.createObjectStore("drafts");
    ask.onsuccess = () => yes(ask.result); ask.onerror = () => no(ask.error);
  });
  open.catch(() => {});
  const run = (mode, act) => open.then((db) => new Promise((yes, no) => { const r = act(db.transaction("drafts", mode).objectStore("drafts")); r.onsuccess = () => yes(r.result); r.onerror = () => no(r.error); }));
  // a browser that keeps nothing (private windows) still has the draft while the page is open
  return { get: () => run("readonly", (s) => s.get(name)).catch(() => null), put: (v) => run("readwrite", (s) => s.put(v, name)).catch(() => {}) };
}

function attach(viewer, container, options) {
  const shadow = container.shadowRoot, $ = (id) => shadow.getElementById(id);
  const sheet = new CSSStyleSheet();
  sheet.replaceSync(STYLE);
  shadow.adoptedStyleSheets = [...shadow.adoptedStyleSheets, sheet];
  const store = draftStore(new URL(options.send, document.baseURI).pathname);
  let pictures = [], id = newId(), busy = false;
  const settings = () => readSettings(viewer, $, options.facts);

  const box = el("section", "fb-box"), words = el("textarea", "fb-text"), thumbs = el("div", "fb-thumbs"), said = el("p", "fb-said"), body = el("div", "fb-body");
  box.hidden = true;
  box.setAttribute("aria-label", "Feedback");
  words.rows = 3; words.maxLength = MAX_TEXT; words.placeholder = "What did you see?";
  words.setAttribute("aria-label", "Your feedback");
  said.setAttribute("role", "status");
  const head = el("div", "fb-head"), row = el("div", "fb-row");
  const snap = button("fb-snap", "Take screenshot", take), send = button("fb-send", "Send", post);
  head.append(el("h2", "", "Feedback"), button("fb-close", "Close", () => open(false)));
  row.append(snap, send);
  body.append(words, thumbs, said);
  box.append(head, body, row);
  $("stage").append(box);
  const openers = ["panel", "dock"].map((where) => {
    const b = button("fb-open", "Feedback", () => open(box.hidden));
    b.setAttribute("aria-pressed", "false");
    if (where === "panel") { const s = el("section", "wide-only fb-section"); s.append(b); $("panel").prepend(s); b.classList.add("full"); }
    else $("dock").append(b);
    return b;
  });

  const say = (text, bad) => { said.textContent = text; said.classList.toggle("fb-bad", !!bad); if (text) body.scrollTop = body.scrollHeight; };
  // How much of the picture area can be seen: a phone's keyboard covers the foot of the page
  // without making it any shorter. feedback.css shares what is left between the box and the card.
  function fit() {
    const s = $("stage").getBoundingClientRect(), v = root.visualViewport, zoomed = v && v.scale > 1.01;
    const from = v && !zoomed ? v.offsetTop : 0, to = zoomed ? Infinity : v ? v.offsetTop + v.height : root.innerHeight;
    const high = Math.max(0, from - s.top), low = Math.max(0, s.bottom - to), css = $("viewer").style;
    css.setProperty("--fb-high", high + "px");
    css.setProperty("--fb-low", low + "px");
    const tight = s.height - high - low < TIGHT, all = $("viewer").getBoundingClientRect(), top = Math.max(from, all.top), foot = Math.min(to, all.bottom);
    // on a phone the two then go up over the size buttons, which leaves room for both
    css.setProperty("--fb-top", top - all.top + "px");
    css.setProperty("--fb-foot", all.bottom - foot + "px");
    css.setProperty("--fb-all", foot - top + "px");
    $("viewer").classList.toggle("fb-tight", tight);
    $("viewer").classList.toggle("fb-over", tight && s.top - top >= OVER);
  }
  const keep = () => store.put({ text: words.value, pictures });
  function changed() { id = newId(); keep(); show(); }  // a changed note is a new note, not the last one sent again
  function show() {
    openers.forEach((b) => { b.textContent = "Feedback" + (box.hidden && pictures.length ? " (" + pictures.length + ")" : ""); b.setAttribute("aria-pressed", String(!box.hidden)); });
    snap.disabled = busy;
    send.disabled = busy;
    words.readOnly = busy;
    send.textContent = busy ? "Sending" : "Send";
    thumbs.querySelectorAll("button").forEach((b) => { b.disabled = busy; });
  }
  function open(on) {
    box.hidden = !on;
    $("viewer").classList.toggle("fb-on", on);
    fit();
    show();
    if (on && root.matchMedia("(pointer: fine)").matches) words.focus();
  }
  function thumb(p) {
    const holder = el("div", "fb-thumb"), pic = el("canvas");
    pic.height = 112; pic.width = Math.round(112 * Math.min(1.6, p.width / p.height));
    pic.setAttribute("role", "img");
    pic.setAttribute("aria-label", "Screenshot, " + Math.round(p.bytes / 1000) + " KB");
    const raw = Uint8Array.from(atob(p.data), (c) => c.charCodeAt(0));
    createImageBitmap(new Blob([raw], { type: p.type })).then((b) => {
      const k = Math.max(pic.width / b.width, pic.height / b.height);
      pic.getContext("2d").drawImage(b, (pic.width - b.width * k) / 2, (pic.height - b.height * k) / 2, b.width * k, b.height * k);
    }).catch(() => {});
    const gone = button("fb-remove", "Remove", () => { pictures = pictures.filter((x) => x !== p); holder.remove(); say(""); changed(); });
    gone.setAttribute("aria-label", "Remove this screenshot");
    holder.append(pic, gone);
    thumbs.append(holder);
  }
  function take() {
    if (pictures.length >= MAX_PICTURES) return say("That is " + MAX_PICTURES + " screenshots, the most one message holds. Send it, or remove one.", true);
    let p;
    try { p = { ...shoot(viewer, $), settings: settings() }; }
    catch (err) { console.error(err); return say("The screenshot did not work. Your words are still here.", true); }
    pictures.push(p);
    thumb(p);
    thumbs.scrollLeft = thumbs.scrollWidth;
    say("Screenshot added.");
    changed();
  }
  async function post() {
    const text = clean(words.value);
    if (!text.trim() && !pictures.length) return say("Write something or take a screenshot first.", true);
    busy = true; say(""); show();
    if (root.matchMedia("(pointer: coarse)").matches) words.blur();  // puts a phone's keyboard away, so the answer is seen
    let answer = null, reply = {};
    const stop = new AbortController(), timer = setTimeout(() => stop.abort(), WAIT_MS);
    try {
      answer = await fetch(options.send, {
        method: "POST", credentials: "same-origin", signal: stop.signal,
        headers: { "Content-Type": "application/json", Accept: "application/json", ...options.headers },
        body: JSON.stringify({ format: FORMAT, kind: KIND, id, text, settings: settings(), pictures }),
      });
      reply = await answer.json();
    } catch (err) { /* no answer, or not one of ours: said below */ }
    clearTimeout(timer);
    busy = false;
    if (answer && answer.ok && !answer.redirected && reply && reply.ok === true) {
      words.value = ""; pictures = []; thumbs.replaceChildren();
      changed();
      return say("Sent.");
    }
    show();
    const why = !answer ? options.away || AWAY :
      answer.redirected || answer.status === 401 ? "You are signed out. Sign in on another tab, then press Send again." :
      reply && typeof reply.why === "string" ? line(reply.why, 300) : AWAY;
    say("Not sent. " + why + " Your words and screenshots are still here.", true);
  }
  words.addEventListener("input", () => { say(""); id = newId(); keep(); });
  // letters typed here must not walk the viewer about, nor Escape close its card
  ["keydown", "keyup"].forEach((k) => box.addEventListener(k, (ev) => ev.stopPropagation()));
  // a press on a button leaves the cursor in the words: losing it there makes the words' field
  // smaller and puts a phone's keyboard away, which would move the button from under the finger
  box.addEventListener("mousedown", (ev) => { if (ev.target.closest("button")) ev.preventDefault(); });
  new ResizeObserver(fit).observe($("stage"));
  if (root.visualViewport) ["resize", "scroll"].forEach((k) => root.visualViewport.addEventListener(k, fit));
  const ready = store.get().then((was) => {
    if (!was || words.value || pictures.length) return;
    words.value = was.text || "";
    pictures = was.pictures || [];
    pictures.forEach(thumb);
    show();
  });
  show();
  return { ready, open, settings, picture: () => shoot(viewer, $), restore: (s) => putBack(viewer, $, s) };
}
root.HomeFeedback = { attach };
})(window);

// The published page's own part: fetches one data file a size (data_file.py says what is in one),
// checks it, and hands it to the viewer. An element with data-hv-data="address" becomes the viewer;
// address alone gives the first size, address?size=NAME another. A file that is missing, damaged or
// made for a newer page gives a plain message in the viewer's place, never an empty page.
(function (root) {
"use strict";
const FORMAT = 1, KIND = "home-viewer";
const WORDS = {
  none: "There is no 3D home for this plan yet.",
  out: "You are signed out. Sign in, then open this page again.",
  far: "The home could not be fetched. Check the connection, then open the page again.",
  bad: "The file for this home is damaged, so it cannot be drawn.",
  newer: "This home was made for a newer version of this page. Refresh the page. If it still does not show, the site needs an update.",
  moved: "This home has been updated since the page was opened. Refresh the page to see it.",
};
const trouble = (what) => Object.assign(new Error(what), { plain: WORDS[what] });

const isList = Array.isArray, isNum = Number.isFinite, isText = (v) => typeof v === "string";
const nums = (v, n) => isList(v) && v.length === n && v.every(isNum);
const SHAPES = {
  b: (s) => nums(s.slice(1), 6),
  c: (s) => nums(s.slice(1, 7), 6) && isList(s[7]) && s[7].every((c) => nums(c, 6)),
  x: (s) => nums(s.slice(1, 3), 2) && isList(s[3]) && s[3].length > 2 && s[3].every((p) => nums(p, 2)),
  t: (s) => isNum(s[1]) && isList(s[2]) && s[2].length > 1 && s[2].every((p) => nums(p, 3)),
};
SHAPES.y = SHAPES.x;
const TEXT_AT = [2, 3, 4, 5, 6, 7, 8, 10, 12, 13];  // columns that point into the strings
// Enough of the format to be sure the viewer can draw it; the full check is made before publishing.
function sound(d) {
  const s = d.scene, c = d.common, place = (v, n) => Number.isInteger(v) && v >= 0 && v < n;
  const rows = (list) => isList(list) && list.every((r) => isList(r) && r.length === 14 && place(r[0], c.layers.length) && place(r[1], 4) &&
    TEXT_AT.every((k) => place(r[k], s.strings.length)) && isList(r[11]) && r[11].every((q) => isList(q) && Object.hasOwn(SHAPES, q[0]) && SHAPES[q[0]](q)));
  const outside = (o) => ["homes", "width", "depth"].every((k) => isNum(o[k]));
  const home = (h) => outside(h.outside) && isNum(h.outside.own) &&
    [h.width, h.depth, h.skin, h.clip_above, h.heights.floor_2, h.heights.walls_1, h.heights.walls_2].every(isNum) &&
    h.rooms.length > 0 && h.rooms.every((r) => isText(r.name) && isText(r.source) && nums(r.x, 2) && nums(r.y, 2)) &&
    h.doors.every((o) => isText(o.label) && nums(o.at, 3) && nums(o.stand, 2));
  return isText(d.size) && d.sizes.length > 0 && d.sizes.every((z) => isText(z.size) && outside(z.outside)) &&
    d.sizes.some((z) => z.size === d.size) && isNum(c.max_out) && isNum(c.eye_in) &&
    c.layers.every((l) => isText(l.key) && isText(l.label) && isList(l.dots)) && c.homes.every((h) => isText(h.key) && isText(h.label)) &&
    isList(c.presets.finished.layers) && Object.values(c.presets).every((p) => isText(p.label) && isList(p.layers)) &&
    isList(s.strings) && s.strings.every(isText) && s.parts.length > 0 && rows(s.parts) && rows(s.surfaces) &&
    isList(s.end.drop_parts) && isList(s.end.drop_surfaces) && rows(s.end.parts) && rows(s.end.surfaces) && home(s) && home({ ...s, ...s.end });
}

function read(text) {
  let d;
  try { d = JSON.parse(text); } catch (err) { throw trouble("bad"); }
  if (!d || d.kind !== KIND || !Number.isInteger(d.format)) throw trouble("bad");
  if (d.format > FORMAT) throw trouble("newer");
  let ok = false;
  try { ok = d.format === FORMAT && sound(d); } catch (err) { /* a field is not there */ }
  if (!ok) throw trouble("bad");
  return d;
}

async function get(address, size) {
  const url = new URL(address, document.baseURI);
  if (size) url.searchParams.set("size", size);
  let answer, text;
  try {
    answer = await fetch(url, { headers: { Accept: "application/json" }, cache: "no-cache" });
    text = await answer.text();
  } catch (err) { throw trouble("far"); }
  if (answer.redirected || answer.status === 401 || answer.status === 403) throw trouble("out");
  if (answer.status === 404) throw trouble("none");
  if (!answer.ok) throw trouble("far");
  return read(text);
}

async function open(box) {
  const address = box.dataset.hvData, options = { theme: box.dataset.hvTheme }, facts = new Map();
  try {
    const first = await get(address), kept = new Map([[first.size, first.scene]]);
    const know = (d) => facts.set(d.size, { design_key: d.design_key, source_commit: d.source_commit, data_date: d.date });
    know(first);
    const same = JSON.stringify([first.common, first.sizes]);
    const load = async (size) => {
      if (!kept.has(size)) {
        const d = await get(address, size);
        if (d.size !== size) throw trouble("bad");
        if (JSON.stringify([d.common, d.sizes]) !== same) throw trouble("moved");
        kept.set(size, d.scene);
        know(d);
      }
      return kept.get(size);
    };
    // the first size is drawn first, whatever its place in the list
    const sizes = [...first.sizes].sort((a, b) => (b.size === first.size) - (a.size === first.size));
    root.homeViewer = root.HomeViewer.mount(box, {
      ...options, common: { ...first.common, sizes }, load,
      tool: () => Promise.all([import("./three-0.170.0.min.js"), import("./three-orbit-0.170.0.js")]),
    });
  } catch (err) {
    if (!err.plain) console.error(err);
    return root.HomeViewer.message(box, err.plain || WORDS.bad, options);
  }
  if (box.dataset.hvSend) feedback(root.homeViewer, box, (size) => facts.get(size)).catch((err) => console.error(err));
}
// The feedback box, only on a page that says where notes go. The home is on show whatever happens here.
async function feedback(viewer, box, facts) {
  await viewer.ready;
  if (!viewer.home) return;  // the drawing did not start, and the page says so
  const token = box.dataset.hvToken;
  root.homeFeedback = root.HomeFeedback.attach(viewer, box, { send: box.dataset.hvSend, facts, headers: token ? { "X-CSRF-Token": token } : {} });
}
document.querySelectorAll("[data-hv-data]").forEach(open);
})(window);
