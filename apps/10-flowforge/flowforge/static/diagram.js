// The picture of a flow. Layers by the longest way, order within a layer by the middle of the steps above: moved from the author's earlier
// project FlowForge (github.com/yirenqiao/1219, web/static/app.js) and turned upright, so that whole sentences fit into a step.
import { el, t } from "/ui/core.js";

const WIDE = 330, NARROW = 206, H = 82, GX = 18, GY = 40, PAD = 6, SVG = "http://www.w3.org/2000/svg";
const s = (tag, props) => { const n = document.createElementNS(SVG, tag); for (const [k, v] of Object.entries(props)) n.setAttribute(k, v); return n; };

function layout(steps, room) {
  const by = new Map(steps.map((x) => [x.id, x])), layer = new Map(), layers = [], place = new Map();
  const depth = (id, seen) => {
    if (layer.has(id)) return layer.get(id);
    if (seen.has(id)) return 0;          // a circle: the check of the flow names it, the picture must not hang
    seen.add(id);
    const d = Math.max(-1, ...by.get(id).after.filter((a) => by.has(a)).map((a) => depth(a, seen))) + 1;
    layer.set(id, d);
    return d;
  };
  for (const x of steps) { const d = depth(x.id, new Set()); (layers[d] ||= []).push(x); }
  const at = new Map();
  layers.forEach((l, n) => {
    if (n) {
      const middle = new Map(l.map((x, i) => { const up = x.after.filter((a) => at.has(a)).map((a) => at.get(a)); return [x.id, up.length ? up.reduce((a, b) => a + b, 0) / up.length + (x.when === "else" ? .1 : 0) : i]; }));
      l.sort((a, b) => middle.get(a.id) - middle.get(b.id));
    }
    l.forEach((x, i) => at.set(x.id, i - (l.length - 1) / 2));
  });
  const widest = Math.max(1, ...layers.map((l) => l.length)), W = Math.round(Math.max(NARROW, Math.min(WIDE, (room - PAD * 2 - (widest - 1) * GX) / widest))), width = PAD * 2 + widest * W + (widest - 1) * GX, height = PAD * 2 + layers.length * H + Math.max(0, layers.length - 1) * GY;
  layers.forEach((l, n) => { const left = (width - l.length * W - (l.length - 1) * GX) / 2; l.forEach((x, i) => place.set(x.id, { x: left + i * (W + GX), y: PAD + n * (H + GY) })); });
  return { place, width, height, W };
}

/** steps, what to show for each: {title, text, tone, tag, selected, onclick}, and how much room there is */
export function diagram(steps, show, room = 480) {
  const { place, width, height, W } = layout(steps, room), svg = s("svg", { width, height, viewBox: `0 0 ${width} ${height}`, "aria-hidden": "true" }), box = el(".flow", { style: `width:${width}px;height:${height}px`, role: "group", "aria-label": t("flow.picture") }, svg);
  const known = new Map(steps.map((x) => [x.id, x]));
  for (const x of steps) for (const a of x.after) {
    if (!place.has(a)) continue;
    const p = place.get(a), q = place.get(x.id), x1 = p.x + W / 2, y1 = p.y + H, x2 = q.x + W / 2, y2 = q.y - 3, mid = (y1 + y2) / 2, fork = known.get(a).do === "check";
    svg.append(s("path", { class: `edge${fork && x.when === "else" ? " else" : ""}`, d: `M${x1},${y1} C${x1},${mid} ${x2},${mid} ${x2},${y2 - 5}` }), s("path", { class: "tip-end", d: `M${x2 - 5},${y2 - 6} L${x2 + 5},${y2 - 6} L${x2},${y2 + 1} z` }));
    if (fork) box.append(el(`span.way${x.when === "else" ? ".else" : ""}`, { style: `left:${(x1 + x2) / 2}px;top:${mid}px` }, t(x.when === "else" ? "way.else" : "way.ok")));
  }
  for (const x of steps) {
    const p = place.get(x.id), v = show(x), style = `left:${p.x}px;top:${p.y}px;width:${W}px;height:${H}px`;
    box.append(el(`${v.onclick ? "button" : "div"}.step${v.tone ? `.${v.tone}` : ""}`, { style, "data-step": x.id, ...(v.onclick ? { type: "button", onclick: v.onclick, "aria-pressed": String(!!v.selected) } : {}) }, el("span.step-top", el("b", v.title), v.tag && el(`span.tag.${v.tagTone || "plain"}`, v.tag)), el("span.step-text", { title: v.text }, v.text)));
  }
  return box;
}
