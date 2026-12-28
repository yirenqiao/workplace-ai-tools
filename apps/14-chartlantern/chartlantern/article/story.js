// The article in the browser of the reader: charts that follow the text, and numbers that show where they come from.
// Needs d3 and the data in #story. Nothing is loaded from anywhere; the page works from a USB stick.
(() => {
  const D = JSON.parse(document.getElementById("story").textContent), W = D.words;
  const $ = (s, at = document) => at.querySelector(s), $$ = (s, at = document) => [...at.querySelectorAll(s)];
  const say = (key, p = {}) => Object.entries(p).reduce((s, [k, v]) => s.replaceAll(`{${k}}`, v), W[key] ?? key);
  const el = (tag, cls, ...inside) => { const n = document.createElement(tag); if (cls) n.className = cls; n.append(...inside.filter((x) => x !== null && x !== undefined && x !== "")); return n; };
  const quiet = matchMedia("(prefers-reduced-motion: reduce)");
  let still = false;
  const ms = (n) => still || quiet.matches ? 0 : n;
  const narrow = () => innerWidth <= 860;

  // ------------------------------------------------------------ numbers, written as in the text
  const plain = (v, digits) => v.toLocaleString("en-GB", { minimumFractionDigits: 0, maximumFractionDigits: digits }).replace("-", "−");
  const SIZE = { "000": 1e3, k: 1e3, thousand: 1e3, m: 1e6, million: 1e6, bn: 1e9 }, BIG = [[1e9, " billion", "bn"], [1e6, " million", "m"]];
  /** £000 -> [£, 1000, ""], thousand kWh -> ["", 1000, "kWh"]: the same as parts_of() in words.py */
  const unitParts = (u) => { let m = /^([£$€])\s?(000|k|m|bn)?$/.exec(u); if (m) return [m[1], SIZE[m[2]] ?? 1, ""]; m = /^(thousand|million)\b\s?(.*)$/i.exec(u); return m ? ["", SIZE[m[1].toLowerCase()], m[2]] : ["", 1, u]; };
  const english = (unit) => D.lang === "en" || unitParts(unit)[0];
  const unitName = (unit) => { const [sign, , rest] = unitParts(unit); return english(unit) ? sign || rest : unit; };
  function fmt(v, unit = "", exact = false) {
    if (v === null || v === undefined) return "–";
    const a = Math.abs(v), minus = v < 0 ? "−" : "";
    if (unit === "%") return `${minus}${exact ? plain(a, 6) : a.toFixed(1)}%`;
    if (english(unit)) {
      const [sign, factor, name] = unitParts(unit), x = a * factor, rest = name ? ` ${name}` : "";
      if (!exact) for (const [size, word, letter] of BIG) if (x >= size * .9999995) return `${minus}${sign}${plain(x / size, x / size < 9.995 ? 2 : 1)}${sign ? letter : word}${rest}`;
      if (!exact && sign && factor === 1 && x < 1000 && !Number.isInteger(x)) return `${minus}${sign}${x.toFixed(2)}`;
      return `${minus}${sign}${plain(factor > 1 && !exact ? Math.round(x) : x, exact ? 6 : Number.isInteger(x) || factor > 1 || x >= 1000 ? 0 : x >= 10 ? 1 : 2)}${rest}`;
    }
    const gap = unit ? D.gap : "";
    if (!exact && a >= 1e6 && !/^(?:百?万|千|億|thousand|million|billion|k)/i.test(unit)) for (const [size, name] of D.scales) if (a >= size) { const x = a / size; return `${minus}${plain(x, Math.max(0, 4 - String(Math.floor(x)).length))}${name}${gap}${unit}`; }
    return `${minus}${plain(a, exact ? 6 : Number.isInteger(a) || a >= 1000 ? 0 : a >= 10 ? 1 : 2)}${gap}${unit}`;
  }
  function axis(v, unit) {
    if (unit === "%") return `${plain(v, 1)}%`;
    if (english(unit)) { const [sign, factor] = unitParts(unit), x = Math.abs(v) * factor, minus = v < 0 ? "−" : ""; for (const [size, , letter] of [...BIG, ...(sign ? [[1e4, "", "k"]] : [])]) if (x >= size) return `${minus}${sign}${plain(x / (letter === "k" ? 1e3 : size), 1)}${letter}`; return `${minus}${sign}${plain(x, 2)}`; }
    if (Math.abs(v) >= 1e6) for (const [size, name] of D.scales) if (Math.abs(v) >= size) return `${plain(v / size, 1)}${name}`;
    return plain(v, 2);
  }

  // ------------------------------------------------------------ calculating again, from the rows inside this file
  const agg = (m) => D.measures[m].agg;
  const cellsOf = (x) => {
    const c = D.cells[x.m], want = Object.entries(x.d || {}).map(([k, g]) => [c.d[k], new Set(g)]), out = [];
    let t = x.t; if (t && agg(x.m) === "last") t = [t[1], t[1]];
    const ts = x.ts && new Set(x.ts);
    for (let i = 0; i < c.v.length; i++) if ((ts ? ts.has(c.t[i]) : !t || c.t[i] >= t[0] && c.t[i] <= t[1]) && want.every(([col, g]) => g.has(col[i]))) out.push(i);
    return out;
  };
  function work(x) {
    if (x.op === "val" || x.op === "per") {
      const c = D.cells[x.m];
      if (x.ts) { const each = x.ts.map((i) => work({ ...x, op: "val", t: [i, i], ts: null })).filter((v) => v !== null); return each.length ? d3.sum(each) / (x.op === "per" || agg(x.m) !== "sum" ? each.length : 1) : null; }
      const at = cellsOf(x);
      if (!at.length) return D.rowwise && agg(x.m) === "sum" ? 0 : null;
      let s = 0; for (const i of at) s += c.v[i];
      const v = agg(x.m) === "mean" ? s / at.length : s;
      return x.op === "per" && x.t && agg(x.m) === "sum" ? v / (x.t[1] - x.t[0] + 1) : v;
    }
    if (x.a) { const a = work(x.a), b = work(x.b); if (a === null || b === null || x.op !== "diff" && !b) return null; return { diff: a - b, pct: (a - b) / Math.abs(b) * 100, times: a / b, share: a / b * 100 }[x.op]; }
    const all = () => D.dims[x.dim].groups.map((_g, g) => work({ op: "val", m: x.m, t: x.t, d: { ...x.d, [x.dim]: [g] } }));
    if (x.op === "rank") { const v = all(), mine = v[x.d[x.dim][0]]; return 1 + v.filter((y) => y !== null && (x.low ? y < mine : y > mine)).length; }
    if (x.op === "streak") { let n = 0; for (let t = x.t[1]; t - 1 >= x.t[0]; t--, n++) { const [a, b] = [t, t - 1].map((i) => work({ op: "val", m: x.m, t: [i, i], d: x.d })); if (a === null || b === null || (a - b) * (x.low ? -1 : 1) <= 0) break; } return n; }
    if (x.op === "k") return x.v;
    if (x.op === "n") return x.of === "groups" ? D.dims[x.dim].groups.length : x.t[1] - x.t[0] + 1;
    const p = D.dims[x.dim].groups.map((_g, g) => [x.m, x.m2].map((m) => work({ op: "val", m, t: x.t, d: { [x.dim]: [g] } }))).filter(([a, b]) => a !== null && b !== null);
    const mx = d3.mean(p, (q) => q[0]), my = d3.mean(p, (q) => q[1]);
    return d3.sum(p, (q) => (q[0] - mx) * (q[1] - my)) / Math.sqrt(d3.sum(p, (q) => (q[0] - mx) ** 2) * d3.sum(p, (q) => (q[1] - my) ** 2));
  }
  window.chartlantern = { work, D };          // the tests compare this with the calculation in Python

  // ------------------------------------------------------------ where a number comes from
  const letter = (n) => { let s = ""; for (n += 1; n; n = Math.floor((n - 1) / 26)) s = String.fromCharCode(65 + (n - 1) % 26) + s; return s; };
  const span = (t) => t ? t[0] === t[1] ? D.times[t[0]] : say("page.span", { a: D.times[t[0]], b: D.times[t[1]] }) : "";
  const groups = (x) => Object.entries(x.d || {}).map(([k, g]) => g.length > 3 ? say("page.some_groups", { n: g.length }) : g.map((i) => D.dims[k].groups[i]).join(D.comma)).join(" × ");
  const name = (x) => [D.measures[x.m].name, groups(x) || (D.dims.length ? say("page.all") : ""), x.ts ? say("page.each", { t: x.ts.map((i) => D.times[i]).join(D.comma) }) : span(x.t)].filter(Boolean).join(" / ");
  const unitOf = (x) => x.m !== undefined ? D.measures[x.m].unit : x.a ? unitOf(x.a) : "";
  const parts = (x) => x.op === "val" || x.op === "per" ? [x] : x.a ? [...parts(x.a), ...parts(x.b)] : [];
  const once = (list) => [...new Map(list.map((x) => [JSON.stringify(x), x])).values()];
  function formula(x, top = true) {
    if (x.op === "val" || x.op === "per") return fmt(x.v, unitOf(x), true);
    if (!x.a) return plain(x.v, 4);
    const a = formula(x.a, false), b = formula(x.b, false);
    const text = { diff: `${a} − ${b}`, pct: `(${a} − ${b}) ÷ ${b} × 100`, times: `${a} ÷ ${b}`, share: `${a} ÷ ${b} × 100` }[x.op];
    return top ? text : `(${text})`;
  }
  function result(x) {
    if (x.op === "pct" || x.op === "share") return `${plain(x.v, 4)}%`;
    if (x.op === "diff") return x.a.op === "share" || unitOf(x) === "%" ? say("page.points", { n: plain(x.v, 4) }) : fmt(x.v, unitOf(x), true);
    if (x.op === "times") return plain(x.v, 4);
    return x.op === "val" || x.op === "per" ? fmt(x.v, unitOf(x), true) : plain(x.v, 4);
  }
  function rowsTable(x, limit) {
    const c = D.cells[x.m], at = cellsOf(x), box = el("div");
    const head = el("tr", "", el("th", "", say("page.cell")), ...(D.times.length ? [el("th", "", say("page.when"))] : []), ...D.dims.map((d) => el("th", "", d.name)), el("th", "r", D.measures[x.m].name));
    const body = el("tbody");
    for (const i of at.slice(0, limit)) {
      const raw = D.raw[`${c.r[i]},${c.c[i]}`];
      body.append(el("tr", "", el("th", "", `${letter(c.c[i])}${c.r[i] + 1}`), ...(D.times.length ? [el("td", "", c.w ? D.texts[c.w[i]] : D.times[c.t[i]])] : []), ...D.dims.map((d, k) => el("td", "", d.groups[c.d[k][i]])), el("td", "r", D.measures[x.m].count ? "1" : raw ?? plain(c.v[i], 6))));
    }
    box.append(el("div", "scroll", el("table", "", el("thead", "", head), body)));
    if (at.length > limit) { const more = el("button", "plain", say("page.more_rows", { n: plain(at.length - limit, 0) })); more.style.marginTop = "10px"; more.onclick = () => box.replaceWith(rowsTable(x, limit === 20 ? 300 : at.length)); box.append(more); }
    return box;
  }
  function prove(button) {
    const box = el("dialog"), x = D.exprs[button.dataset.x], shut = el("button", "plain", say("page.close"));
    box.setAttribute("aria-label", say("page.proof"));
    const main = el("div", "proof", el("header", "", el("div", "", el("div", "", say("page.proof")), el("div", "value", button.textContent)), shut));
    if (!x) main.append(el("p", "how", button.dataset.note ? say("page.own", { note: button.dataset.note }) : button.dataset.why || say("page.no_proof")));
    else {
      main.append(el("p", "how", say(`page.how.${x.op}`, { measure: x.m !== undefined ? D.measures[x.m].name : "", dim: x.dim !== undefined ? D.dims[x.dim].name : "", group: x.d ? groups(x) : "", t: span(x.t) })));
      if (x.a) main.append(el("div", "formula", `${formula(x)} = ${result(x)}`));
      else main.append(el("div", "formula", x.m !== undefined && (x.op === "val" || x.op === "per") ? `${name(x)} = ${result(x)}` : `= ${result(x)}`));
      if (D.cells) {
        const again = work(x), same = again !== null && Math.abs(again - x.v) <= Math.max(1e-9, Math.abs(x.v) * 1e-9);
        main.append(el("p", `same${same ? "" : " not"}`, say(same ? "page.same" : "page.not_same", { n: plain(again ?? NaN, 4) })));
      }
      for (const p of once(parts(x))) {
        const d = el("div", "part", el("div", "", name(p)), el("div", "", el("b", "", fmt(p.v, unitOf(p), true)), ` ${say(p.cells === 1 ? "page.one_cell" : p.op === "per" ? "page.per_of" : `page.${agg(p.m)}_of`, { n: plain(p.cells, 0) })}`), el("div", "where", say("page.where", { cells: p.where })));
        if (D.cells) { const all = el("details", "", el("summary", "", say("page.show_rows"))); all.addEventListener("toggle", () => { if (all.open && all.children.length === 1) all.append(rowsTable(p, 20)); }); d.append(all); }
        main.append(d);
      }
      main.append(el("h3", "", say("page.file")), el("p", "where", [D.source.file, D.source.sheet, `SHA-256 ${D.source.sha.slice(0, 16)}…`].filter(Boolean).join(" / ")));
      if (!D.cells) main.append(el("p", "how", say("page.no_rows")));
    }
    box.append(main); document.body.append(box);
    const away = () => { box.close(); box.remove(); button.focus({ preventScroll: true }); };
    shut.onclick = away; box.oncancel = (e) => { e.preventDefault(); away(); }; box.onclick = (e) => { if (e.target === box) away(); };
    box.showModal();
  }
  document.addEventListener("click", (e) => { const b = e.target.closest("button.n"); if (b && !b.closest(".hint")) prove(b); });

  // ------------------------------------------------------------ charts
  const COLOR = ["var(--one)", "var(--two)"], GREY = "var(--quiet)";
  const clip = (s, n) => s.length > n ? `${s.slice(0, n - 1)}…` : s;
  let ids = 0;
  function frame(box) {
    box.replaceChildren();
    const w = box.clientWidth || 600, h = Math.max(150, box.clientHeight || 400);
    const svg = d3.select(box).append("svg").attr("viewBox", `0 0 ${w} ${h}`).attr("aria-hidden", "true");
    const tip = el("div", "tip"); tip.hidden = true; box.append(tip);
    const show = (x, y, title, rows) => { tip.replaceChildren(el("b", "", title), ...rows.map((r) => el("div", "", r))); tip.hidden = false; tip.style.left = `${Math.max(0, Math.min(w - tip.offsetWidth, x - tip.offsetWidth / 2))}px`; tip.style.top = `${Math.max(0, y - tip.offsetHeight - 14)}px`; };
    return { w, h, svg, show, hide: () => { tip.hidden = true; } };
  }
  const middle = (svg, h, used) => svg.append("g").attr("transform", `translate(0,${narrow() ? 0 : Math.max(0, (h - used) * .42)})`);
  const lift = (g) => +/,([\d.]+)/.exec(g.attr("transform"))[1];
  const tween = (sel, n = 750) => ms(n) ? sel.transition().duration(n).ease(d3.easeCubicInOut) : sel;

  /** Lines over time. Only what the text speaks of has a colour; the line is drawn as far as the story has come. */
  function line(box, c, cap) {
    const { w, h, svg, show, hide } = frame(box), many = c.series.length > 1, n = c.times.length, small = w < 520;
    const label = (s) => /[^\x00-\xff]/.test(s) ? clip(s, small ? 7 : 14) : clip(s, small ? 11 : 20);
    const wide = many ? Math.min(small ? 96 : 168, 14 + d3.max(c.series, (s) => [...label(s.name)].reduce((a, ch) => a + (ch.charCodeAt(0) > 255 ? 13 : 7.4), 0))) : small ? 18 : 34;
    const all = c.series.flatMap((s) => s.values).filter((v) => v !== null), lo = d3.min(all), hi = d3.max(all);
    const y = d3.scaleLinear().domain(c.zero ? [Math.min(0, lo), hi * 1.12 || 1] : [lo - (hi - lo) * .18, hi + (hi - lo) * .22]).nice(5);
    const ticks = y.ticks(5), left = 12 + d3.max(ticks, (v) => axis(v, c.unit).length) * (small ? 7.6 : 8.4), top = 26, bottom = 30;
    y.range([h - bottom, top]);
    const x = d3.scalePoint().domain(d3.range(n)).range([left, w - wide]).padding(n < 8 ? .25 : 0);
    const g = svg.append("g").attr("class", "grid");
    for (const v of ticks) { g.append("line").attr("x1", left).attr("x2", w - wide).attr("y1", y(v)).attr("y2", y(v)).attr("class", v === 0 || c.index && v === 100 ? "zero" : ""); svg.append("text").attr("x", left - 8).attr("y", y(v) + 4).attr("text-anchor", "end").text(axis(v, c.unit)); }
    const every = Math.max(1, Math.ceil(n * Math.max(small ? 54 : 62, d3.max(c.times, (t) => t.length) * 8 + (many ? 14 : 34)) / (w - left - wide)));
    c.times.forEach((t, i) => { if ((n - 1 - i) % every === 0) svg.append("text").attr("x", x(i)).attr("y", h - 8).attr("text-anchor", n > 8 && i === n - 1 && !many ? "end" : "middle").text(t); });
    const bands = [GREY, "var(--one)"].map((fill, i) => svg.append("rect").attr("y", top).attr("height", h - bottom - top).attr("fill", fill).attr("opacity", 0).attr("data-o", i ? .1 : .2));
    const id = `clip${ids++}`, room = svg.append("clipPath").attr("id", id).append("rect").attr("x", 0).attr("y", 0).attr("height", h).attr("width", left);
    const path = d3.line().defined((v) => v !== null).x((_v, i) => x(i)).y((v) => y(v));
    const drawn = svg.append("g").attr("clip-path", `url(#${id})`);
    const curves = c.series.map((s) => drawn.append("path").attr("d", path(s.values)).attr("fill", "none").attr("stroke-linejoin", "round").attr("stroke-linecap", "round").attr("stroke", GREY).attr("stroke-width", 1.8));
    if (n <= 14) c.series.forEach((s, k) => curves[k].dots = drawn.append("g").selectAll("circle").data(s.values.map((v, i) => [v, i]).filter((p) => p[0] !== null)).join("circle").attr("cx", (p) => x(p[1])).attr("cy", (p) => y(p[0])).attr("r", 3).attr("fill", GREY));
    const names = many ? c.series.map((s) => { const last = s.values.findLastIndex((v) => v !== null); return svg.append("text").attr("x", x(last) + 10).attr("y", y(s.values[last]) + 4).datum(y(s.values[last]) + 4).text(label(s.name)); }) : [];
    if (many) {          // names that would lie on each other move apart
      const order = [...names].sort((p, q) => p.datum() - q.datum()), low = h - bottom + 4, ys = order.map((t) => t.datum());
      for (let i = 1; i < ys.length; i++) ys[i] = Math.max(ys[i], ys[i - 1] + 17);
      ys[ys.length - 1] = Math.min(ys.at(-1), low);
      for (let i = ys.length - 2; i >= 0; i--) ys[i] = Math.min(ys[i], ys[i + 1] - 17);
      order.forEach((t, i) => t.attr("y", ys[i]));
    }
    const over = svg.append("g"), cross = svg.append("line").attr("y1", top).attr("y2", h - bottom).attr("stroke", "var(--ink-3)").attr("visibility", "hidden");
    let at = n - 1;
    const look = (i) => { at = Math.max(0, Math.min(n - 1, i)); cross.attr("x1", x(at)).attr("x2", x(at)).attr("visibility", "visible"); show(x(at), top + 40, c.full[at], c.series.map((s) => `${many ? `${s.name}: ` : ""}${c.index ? plain(s.values[at] ?? 0, 1) : fmt(s.values[at], c.unit)}`)); };
    const gone = () => { cross.attr("visibility", "hidden"); hide(); };
    box.onpointermove = (e) => { const r = box.getBoundingClientRect(), px = e.clientX - r.left; look(d3.least(d3.range(n), (i) => Math.abs(x(i) - px))); };
    box.onpointerleave = gone; box.onblur = gone; box.onkeydown = (e) => { const d = { ArrowLeft: -1, ArrowRight: 1 }[e.key]; if (d) { look(at + d); e.preventDefault(); } };
    return (s) => {
      const focus = s.focus ?? (many ? [] : [0]), color = (k) => focus.includes(k) ? COLOR[focus.indexOf(k)] ?? COLOR[0] : GREY;
      const till = s.upto ?? n - 1;
      tween(room, 900).attr("width", till >= n - 1 ? w : (x(till) + (x(Math.min(n - 1, till + 1)) - x(till)) * .12));
      curves.forEach((p, k) => { tween(p, 400).attr("stroke", color(k)).attr("stroke-width", focus.includes(k) ? 3.2 : 1.8).attr("opacity", focus.length && !focus.includes(k) ? .75 : 1); if (p.dots) tween(p.dots, 400).attr("fill", color(k)); if (focus.includes(k)) p.raise(); });
      names.forEach((t, k) => t.attr("class", focus.includes(k) ? "strong halo" : "halo").attr("opacity", till >= n - 1 || focus.includes(k) ? 1 : .35));
      [s.ghost, s.span].forEach((t, i) => { if (t) { const pad = n > 1 ? (x(1) - x(0)) / 2 : 10; bands[i].attr("x", Math.max(left, x(t[0]) - pad)).attr("width", Math.min(w - wide + 6, x(t[1]) + pad) - Math.max(left, x(t[0]) - pad)); } tween(bands[i], 400).attr("opacity", t ? bands[i].attr("data-o") : 0); });
      over.selectAll("*").remove();
      const put = over.append("g").attr("opacity", ms(1) ? 0 : 1), taken = [];
      if (s.avg) { const [k, a, b] = s.avg, v = d3.mean(c.series[k].values.slice(a, b + 1)); put.append("line").attr("x1", x(a)).attr("x2", x(b)).attr("y1", y(v)).attr("y2", y(v)).attr("stroke", "var(--ink)").attr("stroke-width", 2); taken.push([x((a + b) >> 1), y(v)]); put.append("text").attr("class", "strong halo").attr("x", Math.max(left + 30, Math.min(w - wide - 30, (x(a) + x(b)) / 2))).attr("y", y(v) - 12).attr("text-anchor", "middle").text(say("page.average", { n: fmt(v, c.unit) })); }
      for (const [k, i] of s.marks ?? []) {
        const v = c.series[k].values[i]; if (v === null) continue;
        put.append("circle").attr("cx", x(i)).attr("cy", y(v)).attr("r", 6).attr("fill", many ? color(k) : COLOR[0]).attr("stroke", "#fff").attr("stroke-width", 2);
        const text = c.index ? plain(v, 0) : fmt(v, c.unit), wide2 = text.length * 9;
        const prev = c.series[k].values[i - 1] ?? v, next = c.series[k].values[i + 1] ?? v, peers = s.marks.filter((m) => m[1] === i).map((m) => c.series[m[0]].values[m[1]]), low = peers.length > 1 ? v < d3.max(peers) : v <= prev && v <= next && (v < prev || v < next) || taken.some(([a, b]) => Math.abs(a - x(i)) < wide2 && b >= y(v) - 24 && b < y(v) + 8);
        const ty = Math.min(h - bottom - 6, y(v) + (low ? 26 : -14)); taken.push([x(i), ty]);
        put.append("text").attr("class", "strong halo").attr("x", Math.max(left + wide2 / 2, Math.min(w - (many ? wide : 4) - wide2 / 2, x(i)))).attr("y", ty).attr("text-anchor", "middle").text(text);
      }
      if (ms(1)) put.transition().delay(s.upto !== undefined ? 650 : 250).duration(300).attr("opacity", 1);
      cap(c.index ? [say("page.index", { t: c.index })] : [!c.zero ? say("page.not_zero") : "", unitName(c.unit) && !unitParts(c.unit)[0] ? say("page.unit", { u: unitName(c.unit) }) : ""]);
    };
  }

  /** One bar per group; from the first period to the last the bars grow or shrink. The thin line is where they started. */
  function bars(box, c, cap) {
    const { w, h, svg: page, show, hide } = frame(box), both = c.rows.some((r) => r.a !== null), small = w < 520;
    const long = d3.max(c.rows, (r) => [...r.name].reduce((a, ch) => a + (ch.charCodeAt(0) > 255 ? 14 : 8), 0)), left = Math.min(long + 14, w * (small ? .3 : .28)), letters = Math.floor(left / (c.rows.some((r) => /[^\x00-\xff]/.test(r.name)) ? 13.5 : 7.8));
    const max = d3.max(c.rows, (r) => Math.max(r.a ?? 0, r.b ?? 0)) || 1, right = 20 + d3.max(c.rows, (r) => fmt(r.b, c.unit).length) * 9;
    const x = d3.scaleLinear().domain([0, max]).range([left, w - right]), y = d3.scaleBand().domain(d3.range(c.rows.length)).range([6, Math.min(h - 6, 14 + c.rows.length * 68)]).padding(.34), svg = middle(page, h, y.range()[1]);
    svg.append("line").attr("x1", left).attr("x2", left).attr("y1", 0).attr("y2", y.range()[1] + 4).attr("stroke", "var(--ink-3)");
    const rows = svg.selectAll("g.row").data(c.rows).join("g").attr("class", "row").attr("transform", (_r, i) => `translate(0,${y(i)})`);
    const names = rows.append("text").attr("x", left - 10).attr("y", y.bandwidth() / 2 + 5).attr("text-anchor", "end").text((r) => clip(r.name, letters));
    const thick = Math.min(30, y.bandwidth()), off = (y.bandwidth() - thick) / 2;
    const bar = rows.append("path").attr("fill", GREY), begin = rows.append("line").attr("y1", off - 4).attr("y2", off + thick + 4).attr("stroke", "var(--ink)").attr("stroke-width", 2).attr("opacity", 0);
    const value = rows.append("text").attr("y", y.bandwidth() / 2 + 5);
    const shape = (len) => { const l = Math.max(1, len), r = Math.min(4, l); return `M${left},${off}h${l - r}q${r},0 ${r},${r}v${thick - 2 * r}q0,${r} ${-r},${r}h${-(l - r)}z`; };
    rows.append("rect").attr("width", w).attr("height", y.bandwidth()).attr("fill", "transparent").on("pointermove", (_e, r) => show(x(r.b ?? 0), y(c.rows.indexOf(r)) + lift(svg), r.name, [both && `${c.a}: ${fmt(r.a, c.unit)}`, `${c.b ? `${c.b}: ` : ""}${fmt(r.b, c.unit)}`].filter(Boolean))).on("pointerleave", hide);
    let first = true;
    return (s) => {
      const key = s.show === "a" && both ? "a" : "b", focus = s.focus ?? [];
      rows.each(function (r) { const p = d3.select(this).select("path"), from = p.node().len ?? 0, to = x(r[key] ?? 0) - left; p.node().len = to; const color = focus.includes(r.name) ? COLOR[Math.min(1, focus.length > 2 ? 0 : focus.indexOf(r.name))] : focus.length ? GREY : "var(--one)"; if (ms(1)) p.transition().duration(first ? 700 : 900).ease(d3.easeCubicInOut).attrTween("d", () => (t) => shape(from + (to - from) * t)).attr("fill", color); else p.attr("d", shape(to)).attr("fill", color); });
      tween(value, 900).attr("x", (r) => { const end = x(r[key] ?? 0), mark = x(r.a ?? 0); return key === "b" && both && mark > end - 4 && mark < end + 16 + fmt(r.b, c.unit).length * 9 ? mark + 10 : end + 10; });
      value.text((r) => fmt(r[key], c.unit)).attr("class", (r) => focus.includes(r.name) ? "strong halo" : "halo"); names.attr("class", (r) => focus.includes(r.name) ? "strong" : "");
      begin.attr("x1", (r) => x(r.a ?? 0)).attr("x2", (r) => x(r.a ?? 0)); tween(begin, 400).attr("opacity", key === "b" && both ? 1 : 0);
      first = false;
      cap([el("b", "", c[key] || ""), key === "b" && both ? say("page.start_line", { t: c.a }) : "", c.more ? say("page.more", { n: c.more }) : ""]);
    };
  }

  /** What every group added or took away. */
  function delta(box, c, cap) {
    const { w, h, svg: page, show, hide } = frame(box), small = w < 520, sign = (v) => `${v > 0 ? "+" : ""}${fmt(v, c.unit)}`;
    const list = [{ name: say("page.whole"), b: c.total, whole: true }, ...c.rows], room = d3.max(list, (r) => sign(r.b).length) * 9 + 12;
    const long = d3.max(list, (r) => [...r.name].reduce((a, ch) => a + (ch.charCodeAt(0) > 255 ? 14 : 8), 0)), left = Math.min(long + 14, w * (small ? .3 : .26)), letters = Math.floor(left / (list.some((r) => /[^\x00-\xff]/.test(r.name)) ? 13.5 : 7.8));
    const lo = Math.min(0, d3.min(list, (r) => r.b)), hi = Math.max(0, d3.max(list, (r) => r.b));
    const x = d3.scaleLinear().domain([lo, hi]).range([left + (lo < 0 ? room : 8), w - (hi > 0 ? room : 8)]), y = d3.scaleBand().domain(d3.range(list.length)).range([4, Math.min(h - 6, 14 + list.length * 66)]).padding(.34), svg = middle(page, h, y.range()[1]);
    svg.append("line").attr("x1", x(0)).attr("x2", x(0)).attr("y1", 0).attr("y2", y.range()[1] + 4).attr("stroke", "var(--ink-3)");
    const rows = svg.selectAll("g.row").data(list).join("g").attr("transform", (_r, i) => `translate(0,${y(i)})`), thick = Math.min(28, y.bandwidth()), off = (y.bandwidth() - thick) / 2;
    const names = rows.append("text").attr("x", left - 10).attr("y", y.bandwidth() / 2 + 5).attr("text-anchor", "end").text((r) => clip(r.name, letters));
    const bar = rows.append("rect").attr("y", off).attr("height", thick).attr("rx", 2).attr("x", x(0)).attr("width", 0);
    const value = rows.append("text").attr("y", y.bandwidth() / 2 + 5).attr("x", (r) => x(r.b) + (r.b < 0 ? -8 : 8)).attr("text-anchor", (r) => r.b < 0 ? "end" : "start").text((r) => sign(r.b));
    rows.append("rect").attr("width", w).attr("height", y.bandwidth()).attr("fill", "transparent").on("pointermove", (_e, r) => show(x(r.b), y(list.indexOf(r)) + lift(svg), r.name, [sign(r.b)])).on("pointerleave", hide);
    return (s) => {
      const focus = s.focus ?? [], on = (r) => focus.includes(r.name) || r.whole;
      tween(bar.attr("fill", (r) => r.whole ? "var(--ink-2)" : focus.includes(r.name) ? COLOR[Math.min(1, focus.indexOf(r.name))] : GREY)).attr("x", (r) => Math.min(x(0), x(r.b))).attr("width", (r) => Math.max(1.5, Math.abs(x(r.b) - x(0))));
      value.attr("class", (r) => on(r) ? "strong" : ""); names.attr("class", (r) => on(r) ? "strong" : "");
      cap([say("page.change", { a: c.a, b: c.b }), c.more ? say("page.more", { n: c.more }) : ""]);
    };
  }

  /** A hundred squares are everything. */
  function squares(box, c, cap) {
    const { w, h, svg: page } = frame(box), side = Math.min(w * .92, h - 84, 480), cell = side / 10, left = w < 520 ? (w - side) / 2 : Math.min(60, (w - side) / 2), svg = middle(page, h, side + 84);
    const big = svg.append("text").attr("class", "huge").attr("x", left).attr("y", 54);
    const s100 = svg.append("g").attr("transform", `translate(${left},76)`).selectAll("rect").data(d3.range(100)).join("rect").attr("x", (i) => (i % 10) * cell + 1.5).attr("y", (i) => Math.floor(i / 10) * cell + 1.5).attr("width", cell - 3).attr("height", cell - 3).attr("rx", 2).attr("fill", "#d5dbe3");
    let now = 0;
    return (s) => {
      const v = c[s.show], full = Math.round(v), was = now, other = Math.round(c.a), key = s.show === "b"; now = full;
      const paint = s100.interrupt(), fill = (i) => i < full ? COLOR[0] : key && i < other ? "#9fb9d8" : "#d5dbe3";
      if (ms(1)) paint.transition().delay((i) => Math.abs(i - was) * 14).duration(220).attr("fill", fill); else paint.attr("fill", fill);
      big.text(`${v.toFixed(1)}%`);
      cap([el("b", "", s.show === "a" ? c.la : c.lb), c.name, say("page.square")]);
    };
  }

  /** Years below each other: what repeats stands in one column. */
  function heat(box, c, cap) {
    const { w, h, svg: page, show, hide } = frame(box), left = Math.min(w * .24, 14 + d3.max(c.rows, (r) => [...r.name].reduce((a, ch) => a + (ch.charCodeAt(0) > 255 ? 13 : 7.6), 0))), n = c.cols.length;
    const cw = (w - left) / n, ch = Math.min(narrow() ? 64 : 92, (h - 40) / c.rows.length), svg = middle(page, h, ch * c.rows.length + 40), all = c.rows.flatMap((r) => r.values).filter((v) => v !== null);
    const color = d3.scaleLinear().domain([d3.min(all), d3.max(all)]).range(["#e3edf8", "#123f78"]).interpolate(d3.interpolateLab);
    const cols = c.cols.map((t, i) => svg.append("text").attr("x", left + cw * (i + .5)).attr("y", 18).attr("text-anchor", "middle").text(cw < 30 ? t.replace(/月$/, "").slice(0, 1 + /\d\d/.test(t)) : cw < 62 ? t.slice(0, 3) : t));
    c.rows.forEach((r, k) => svg.append("text").attr("x", left - 10).attr("y", 30 + ch * (k + .5) + 5).attr("text-anchor", "end").text(clip(r.name, Math.floor((left - 10) / (/[^\x00-\xff]/.test(r.name) ? 11 : 7.2)))));
    const cells = svg.append("g").selectAll("rect").data(c.rows.flatMap((r, k) => r.values.map((v, i) => ({ v, i, k })).filter((d) => d.v !== null))).join("rect").attr("x", (d) => left + d.i * cw + 1).attr("y", (d) => 30 + d.k * ch + 1).attr("width", cw - 2).attr("height", ch - 2).attr("rx", 2).attr("fill", (d) => color(d.v))
      .on("pointermove", (_e, d) => show(left + (d.i + .5) * cw, 30 + d.k * ch + lift(svg), `${c.rows[d.k].name} ${c.cols[d.i]}`, [fmt(d.v, c.unit)])).on("pointerleave", hide);
    const rings = svg.append("g");
    return (s) => {
      const f = s.focus ?? [];
      tween(cells, 450).attr("opacity", (d) => !f.length || f.includes(d.i) ? 1 : .32);
      cols.forEach((t, i) => t.attr("class", f.includes(i) ? "strong" : ""));
      rings.selectAll("rect").data(f).join("rect").attr("x", (i) => left + i * cw - 1).attr("y", 28).attr("width", cw + 2).attr("height", ch * c.rows.length + 4).attr("rx", 4).attr("fill", "none").attr("stroke", (_i, k) => COLOR[k ? 1 : 0]).attr("stroke-width", 3);
      cap([say("page.heat", { lo: fmt(d3.min(all), c.unit), hi: fmt(d3.max(all), c.unit) })]);
    };
  }

  function dots(box, c, cap) {
    const { w, h, svg, show, hide } = frame(box), left = 62, bottom = 48, pad = (v) => { const [a, b] = d3.extent(v); return [a - (b - a) * .1, b + (b - a) * .1]; };
    const x = d3.scaleLinear().domain(pad(c.points.map((p) => p.x))).nice(5).range([left, w - 24]), y = d3.scaleLinear().domain(pad(c.points.map((p) => p.y))).nice(5).range([h - bottom, 34]);
    const g = svg.append("g").attr("class", "grid");
    for (const v of y.ticks(5)) { g.append("line").attr("x1", left).attr("x2", w - 24).attr("y1", y(v)).attr("y2", y(v)); svg.append("text").attr("x", left - 8).attr("y", y(v) + 4).attr("text-anchor", "end").text(axis(v, c.unit)); }
    for (const v of x.ticks(w < 520 ? 4 : 6)) svg.append("text").attr("x", x(v)).attr("y", h - bottom + 20).attr("text-anchor", "middle").text(axis(v, c.xunit));
    svg.append("text").attr("x", left).attr("y", 16).text(`↑ ${c.yname}${c.unit ? ` (${unitName(c.unit)})` : ""}`); svg.append("text").attr("x", w - 24).attr("y", h - 6).attr("text-anchor", "end").text(`${c.xname}${c.xunit ? ` (${unitName(c.xunit)})` : ""} →`);
    const mx = d3.mean(c.points, (p) => p.x), my = d3.mean(c.points, (p) => p.y), k = d3.sum(c.points, (p) => (p.x - mx) * (p.y - my)) / d3.sum(c.points, (p) => (p.x - mx) ** 2), [x0, x1] = d3.extent(c.points, (p) => p.x);
    const trend = svg.append("line").attr("x1", x(x0)).attr("y1", y(my + k * (x0 - mx))).attr("x2", x(x0)).attr("y2", y(my + k * (x0 - mx))).attr("stroke", "var(--ink-2)").attr("stroke-width", 2);
    const spots = svg.append("g").selectAll("circle").data(c.points).join("circle").attr("cx", (p) => x(p.x)).attr("cy", (p) => y(p.y)).attr("r", 7).attr("stroke", "#fff").attr("stroke-width", 2).on("pointermove", (_e, p) => show(x(p.x), y(p.y), p.name, [`${c.xname}: ${fmt(p.x, c.xunit)}`, `${c.yname}: ${fmt(p.y, c.unit)}`])).on("pointerleave", hide);
    const names = svg.append("g");
    return (s) => {
      const f = s.focus ?? [];
      tween(spots, 400).attr("fill", (p) => !f.length || f.includes(p.name) ? COLOR[0] : GREY);
      tween(trend, 800).attr("x2", s.trend ? x(x1) : x(x0)).attr("y2", s.trend ? y(my + k * (x1 - mx)) : y(my + k * (x0 - mx)));
      names.selectAll("text").data(c.points.filter((p) => f.includes(p.name))).join("text").attr("class", "strong halo").attr("x", (p) => Math.max(left + 40, Math.min(w - 60, x(p.x)))).attr("y", (p) => y(p.y) - 14).attr("text-anchor", "middle").text((p) => p.name);
      cap([say("page.dot")]);
    };
  }
  const KINDS = { line, bars, delta, squares, heat, dots };

  // ------------------------------------------------------------ the text moves, the picture follows
  const scenes = $$(".chapter").map((node) => {
    const c = D.chapters.find((k) => k.id === node.id), box = $(".chart", node), caption = $(".cap", node), steps = $$(".step", node);
    const cap = (list) => caption.replaceChildren(...list.filter(Boolean).map((x) => x instanceof Node ? x : el("span", "", x)));
    const scene = { node, steps, at: -1, draw() { this.update = KINDS[c.chart.type](box, c.chart, cap); this.go(Math.max(0, this.at), true); }, go(i, again) { if (i === this.at && !again) return; this.at = i; steps.forEach((s, k) => s.classList.toggle("on", k === i)); this.update(c.states[i] ?? {}); } };
    return scene;
  });
  const seen = new IntersectionObserver((list) => { for (const e of list) if (e.isIntersecting) { const s = scenes.find((k) => k.node === e.target); if (!s.update) { s.draw(); follow(); } } }, { rootMargin: "60% 0px" });
  scenes.forEach((s) => seen.observe(s.node));
  let waiting = false;
  const follow = () => {
    waiting = false;
    const mark = innerHeight * (narrow() ? .8 : .56);
    for (const s of scenes) if (s.update) { let i = 0; s.steps.forEach((n, k) => { if (n.getBoundingClientRect().top + (narrow() ? 0 : n.offsetHeight * .3) < mark) i = k; }); s.go(i); }
  };
  addEventListener("scroll", () => { if (!waiting) { waiting = true; requestAnimationFrame(follow); } }, { passive: true });
  let size = innerWidth;
  addEventListener("resize", () => { if (innerWidth === size) return; size = innerWidth; scenes.forEach((s) => s.update && s.draw()); horizon(); });
  addEventListener("beforeprint", () => { still = true; scenes.forEach((s) => { s.at = s.steps.length - 1; s.draw(); }); });

  /** The whole story in one line, before the first word of it. */
  function horizon() {
    const box = $(".horizon"); if (!box) return;
    const { w, h, svg } = frame(box), v = D.horizon.values, n = v.length, y = d3.scaleLinear().domain([D.horizon.zero ? 0 : d3.min(v) * .98, d3.max(v)]).range([h - 26, 34]), side = Math.max(24, (w - Math.min(1120, w - 48)) / 2), x = d3.scaleLinear().domain([0, n - 1]).range([side + 6, w - side - 6]);
    svg.append("line").attr("x1", 0).attr("x2", w).attr("y1", h - 26).attr("y2", h - 26).attr("stroke", "var(--rule)");
    const p = svg.append("path").attr("d", d3.line().defined((d) => d !== null).x((_d, i) => x(i)).y(y)(v)).attr("fill", "none").attr("stroke", COLOR[0]).attr("stroke-width", 3).attr("stroke-linejoin", "round").attr("stroke-linecap", "round");
    const len = p.node().getTotalLength();
    if (ms(1)) p.attr("stroke-dasharray", `${len} ${len}`).attr("stroke-dashoffset", len).transition().duration(1600).ease(d3.easeCubicInOut).attr("stroke-dashoffset", 0);
    for (const [i, a] of [[0, "start"], [n - 1, "end"]]) if (v[i] !== null) { svg.append("circle").attr("cx", x(i)).attr("cy", y(v[i])).attr("r", 5).attr("fill", COLOR[0]); svg.append("text").attr("x", x(i)).attr("y", h - 6).attr("text-anchor", a).text(D.times[i]); }
    svg.selectAll("text").style("font-size", "13px").style("fill", "var(--ink-2)");
  }
  horizon();

  // ------------------------------------------------------------ the same numbers as a table, for everybody who cannot or does not want to see the picture
  for (const node of $$(".chapter .data")) node.addEventListener("toggle", () => {
    if (!node.open || node.children.length > 1) return;
    const c = D.chapters.find((k) => k.id === node.closest(".chapter").id).chart, t = el("table"), cell = (v, u) => el("td", "r", c.index ? v === null ? "–" : plain(v, 1) : fmt(v, u));
    const table = (head, rows) => t.append(el("thead", "", el("tr", "", ...head.map((x, i) => el("th", i ? "r" : "", x)))), el("tbody", "", ...rows));
    if (c.type === "line") table([say("page.when"), ...c.series.map((s) => s.name)], c.full.map((p, i) => el("tr", "", el("th", "", p), ...c.series.map((s) => cell(s.values[i], c.unit)))));
    else if (c.type === "heat") table(["", ...c.cols], c.rows.map((r) => el("tr", "", el("th", "", r.name), ...r.values.map((v) => cell(v, c.unit)))));
    else if (c.type === "dots") table(["", c.xname, c.yname], c.points.map((p) => el("tr", "", el("th", "", p.name), cell(p.x, c.xunit), cell(p.y, c.unit))));
    else if (c.type === "squares") table(["", c.la, c.lb], [el("tr", "", el("th", "", c.name), cell(c.a, "%"), cell(c.b, "%"))]);
    else { const two = c.type === "bars" && c.rows.some((r) => r.a !== null); table(["", ...(two ? [c.a] : []), c.type === "delta" ? say("page.change", { a: c.a, b: c.b }) : c.b || say("page.value")], c.rows.map((r) => el("tr", "", el("th", "", r.name), ...(two ? [cell(r.a, c.unit)] : []), cell(r.b, c.unit)))); }
    node.append(el("div", "scroll", t)); node.lastChild.tabIndex = 0;
  });

  const stop = $("#still");
  if (stop) { const set = (v) => { still = v; document.documentElement.classList.toggle("still", v); stop.setAttribute("aria-pressed", v); stop.textContent = say(v ? "page.move" : "page.still"); }; if (quiet.matches) set(true); stop.onclick = () => set(!still); }

  // ------------------------------------------------------------ while it is written: the editor sends the new words
  if (D.edit && parent !== window) addEventListener("message", (e) => {
    if (e.source !== parent || !e.data) return;
    if (e.data.set) for (const [key, block] of Object.entries(e.data.set)) {
      for (const x of block.exprs) D.exprs[x[0]] = x[1];
      const node = $(`[data-key="${CSS.escape(key)}"]`); if (!node) continue;
      node.replaceChildren(...block.parts.flatMap((p) => key === "title" && typeof p === "string" ? p.split("\u3000").flatMap((x, i) => i ? [el("br"), x] : [x]) : [p]).map((p) => { if (typeof p === "string" || p instanceof Node) return p; const b = el(p.cause ? "mark" : "button", p.cause ? "cause" : `n${p.bad ? " bad" : p.unsure ? " open" : p.note ? " own" : ""}`, p.text); if (!p.cause) { b.type = "button"; if (p.x !== undefined && p.x !== null) b.dataset.x = p.x; if (p.note) b.dataset.note = p.note; if (p.why) b.dataset.why = p.why; } return b; }));
    }
    if (e.data.show) { const node = $(`[data-key="${CSS.escape(e.data.show)}"]`); const at = node?.closest(".step, h1, h2, .lead"); if (at) scrollTo({ top: scrollY + at.getBoundingClientRect().top - (at.matches(".step") ? narrow() ? innerHeight * .58 : (innerHeight - at.offsetHeight) / 2 : innerHeight * .3), behavior: ms(1) ? "smooth" : "auto" }); }
    if (e.data.top !== undefined) scrollTo(0, e.data.top);
  });
  if (D.edit && parent !== window) addEventListener("scroll", () => parent.postMessage({ top: scrollY }, "*"), { passive: true });
})();
