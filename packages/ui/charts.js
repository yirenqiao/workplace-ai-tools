// Small charts without a library: stacked columns with legend, tooltip and a table of the same numbers.
import { el, num, t } from "./core.js";

/** rows: [{label, values: [n, …]}], series: [text, …] (at most two; colours --series-1, --series-2) */
export function columns({ rows, series, label, height = 170 }) {
  const top = Math.max(1, ...rows.map((r) => r.values.reduce((a, b) => a + b, 0)));
  const step = top <= 5 ? 1 : top <= 10 ? 2 : top <= 25 ? 5 : top <= 50 ? 10 : Math.ceil(top / 50) * 10;
  const max = Math.ceil(top / step) * step;
  const ticks = Array.from({ length: max / step + 1 }, (_, i) => i * step);
  const tip = el(".tip", { hidden: true, role: "status" });
  const plot = el(".plot", { style: `height:${height}px` },
    ticks.map((v) => el(".grid", { style: `bottom:${(v / max) * 100}%` }, el("span", num(v)))),
    el(".cols", rows.map((r) => {
      const text = [r.label, ...series.map((s, i) => `${s}: ${num(r.values[i])}`)];
      const show = () => { tip.replaceChildren(...text.map((x, i) => el(i ? "span" : "b", x))); tip.hidden = false; tip.style.left = `${Math.max(0, Math.min(col.offsetLeft, plot.offsetWidth - tip.offsetWidth))}px`; };
      const col = el(".col", { tabindex: 0, role: "img", "aria-label": text.join(", "), onmouseenter: show, onfocus: show, onmouseleave: () => { tip.hidden = true; }, onblur: () => { tip.hidden = true; } },
        el(".stackbar", r.values.map((v, i) => v ? el(`i.s${i + 1}`, { style: `height:${(v / max) * height}px` }) : null).reverse()));
      return col;
    })), tip);
  return el("figure.chart", el(".legend", series.map((s, i) => el("span", el(`i.s${i + 1}`), s))), plot,
    el(".labels", rows.map((r) => el("span", r.label))), el("figcaption.small.muted", label),
    el("details", el("summary.small", t("chart.table")), el(".scroll", el("table", el("thead", el("tr", el("th", t("chart.period")), series.map((s) => el("th.num", s)))),
      el("tbody", rows.map((r) => el("tr", el("td", r.label), r.values.map((v) => el("td.num", num(v))))))))));
}

/** One horizontal bar per row, with its number at the end. rows: [{label, value, text}] */
export function bars(rows, label) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  return el("figure.hbars", { role: "group", "aria-label": label }, rows.map((r) => el(".hbar", el("span", r.label), el(".track", el("i", { style: `width:${(r.value / max) * 100}%` })), el("b.num", r.text))));
}

const SVG = "http://www.w3.org/2000/svg";
const svg = (tag, props = {}, ...children) => { const n = document.createElementNS(SVG, tag); for (const [k, v] of Object.entries(props)) if (v !== undefined && v !== null) n.setAttribute(k, v); n.append(...children.filter((c) => c !== null && c !== undefined)); return n; };
/** Round numbers for an axis that starts at zero (or below, when there are negative values). */
export function ticks(low, high, count = 4) {
  const span = (high - low) || 1, raw = span / count, power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((x) => x * power).find((x) => x >= raw) || raw;
  const out = [];
  for (let v = Math.floor(low / step) * step; v < high + step * .999; v += step) out.push(Math.abs(v) < step / 1e6 ? 0 : v);
  return out;
}

/** Lines over time. labels: [text], series: [{name, values: [number | null]}] (at most four), format: (n) => text */
export function lines({ labels, series, format, axis = format, label, height = 230 }) {
  const W = 760, H = height, left = 74, right = 16, top = 12, bottom = 26;
  const all = series.flatMap((s) => s.values).filter((v) => v !== null && v !== undefined);
  const marks = ticks(Math.min(0, ...all), Math.max(0, ...all, 1e-9)), low = marks[0], high = marks.at(-1);
  const x = (i) => left + (labels.length > 1 ? (i / (labels.length - 1)) * (W - left - right) : (W - left - right) / 2);
  const y = (v) => top + (1 - (v - low) / (high - low)) * (H - top - bottom);
  const every = Math.ceil(labels.length / 9);
  const cross = svg("line", { y1: top, y2: H - bottom, class: "cross", visibility: "hidden" });
  const picture = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "lines", role: "img", "aria-label": label },
    ...marks.map((v) => svg("line", { x1: left, x2: W - right, y1: y(v), y2: y(v), class: v === 0 ? "zero" : "gridline" })),
    ...marks.map((v) => { const n = svg("text", { x: left - 8, y: y(v) + 4, class: "tick", "text-anchor": "end" }); n.textContent = axis(v); return n; }),
    ...labels.map((l, i) => { if ((labels.length - 1 - i) % every) return null; const n = svg("text", { x: x(i), y: H - 6, class: "tick", "text-anchor": i === labels.length - 1 && labels.length > 1 ? "end" : "middle" }); n.textContent = l; return n; }),
    cross,
    ...series.map((s, k) => { let d = "", pen = false; s.values.forEach((v, i) => { if (v === null || v === undefined) { pen = false; return; } d += `${pen ? "L" : "M"}${x(i).toFixed(1)} ${y(v).toFixed(1)}`; pen = true; }); return svg("path", { d, class: `line l${k + 1}` }); }),
    ...series.map((s, k) => { const i = s.values.findLastIndex((v) => v !== null && v !== undefined); return i < 0 ? null : svg("circle", { cx: x(i), cy: y(s.values[i]), r: 4.5, class: `dot d${k + 1}` }); }));
  const tip = el(".tip", { hidden: true, role: "status" });
  const plot = el(".lineplot", { tabindex: 0, "aria-label": label }, tip);
  plot.prepend(picture);
  let at = labels.length - 1;
  const show = (i) => {
    at = Math.max(0, Math.min(labels.length - 1, i));
    tip.replaceChildren(el("b", labels[at]), ...series.map((s, k) => el("span.key", el(`i.s${k + 1}`), `${series.length > 1 ? `${s.name}: ` : ""}`, el("b", s.values[at] === null || s.values[at] === undefined ? "–" : format(s.values[at])))));
    tip.hidden = false;
    cross.setAttribute("x1", x(at)); cross.setAttribute("x2", x(at)); cross.setAttribute("visibility", "visible");
    const px = (x(at) / W) * plot.clientWidth;
    tip.style.left = `${Math.max(0, Math.min(plot.clientWidth - tip.offsetWidth, px > plot.clientWidth / 2 ? px - tip.offsetWidth - 12 : px + 12))}px`;
  };
  const hide = () => { tip.hidden = true; cross.setAttribute("visibility", "hidden"); };
  plot.addEventListener("pointermove", (e) => { const box = picture.getBoundingClientRect(); show(Math.round(((e.clientX - box.left) / box.width * W - left) / (W - left - right) * (labels.length - 1))); });
  plot.addEventListener("pointerleave", hide); plot.addEventListener("blur", hide); plot.addEventListener("focus", () => show(at));
  plot.addEventListener("keydown", (e) => { if (e.key === "ArrowLeft") show(at - 1); else if (e.key === "ArrowRight") show(at + 1); else return; e.preventDefault(); });
  return el("figure.chart", series.length > 1 && el(".legend", series.map((s, k) => el("span", el(`i.line.s${k + 1}`), s.name))), plot);
}

/** Bars from a zero line, the largest first or in the given order. rows: [{label, value, before}] ; before draws a second, quieter bar. */
export function bars2({ rows, format, names = [], label }) {
  const values = rows.flatMap((r) => [r.value, r.before]).filter((v) => v !== null && v !== undefined);
  const high = Math.max(0, ...values, 1e-9), low = Math.min(0, ...values), span = high - low, zero = (-low / span) * 100;
  const bar = (v, k) => v === null || v === undefined ? el(".b") : el(".b", { title: format(v) }, el(`i.s${k}`, { style: `left:${v < 0 ? zero - (-v / span) * 100 : zero}%;width:${Math.max(.3, (Math.abs(v) / span) * 100)}%`, className: `s${k}${v < 0 ? " minus" : ""}` }));
  const both = rows.some((r) => r.before !== undefined && r.before !== null);
  return el("figure.chart.rows", { role: "group", "aria-label": label }, both && el(".legend", names.map((n, i) => el("span", el(`i.s${i ? "0" : "1"}`), n))),
    rows.map((r) => el(".barrow", el("span.name", { title: r.label }, r.label), el(".pair", bar(r.value, 1), both && bar(r.before, 0)), el("b.num", r.value === null ? "–" : format(r.value)))));
}
