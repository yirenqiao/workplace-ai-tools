import { act, api, confirmBox, el, errorText, lang, lines, locale, num, onDate, poll, report, t, toast, whenCalm } from "/ui/core.js";
import { reload, startApp } from "/ui/shell.js";

let info;
const put = (path, body) => api(path, { method: "PUT", body });
const post = (path, body = {}) => api(path, { method: "POST", body });
const comma = (list) => list.join(t("common.comma"));
const get = (path) => { const a = el("a", { href: path, download: "", hidden: true }); document.body.append(a); a.click(); a.remove(); };
/** Texts of the sample exist in every language, those of people only as they were written. */
const say = (x) => (typeof x === "string" ? x : x?.[lang] ?? x?.ja ?? "");
const stamp = (at, seconds = true) => new Intl.DateTimeFormat(locale(), { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", ...(seconds ? { second: "2-digit" } : {}), hourCycle: "h23" }).format(new Date(at * 1000));
const hour = (at) => new Intl.DateTimeFormat(locale(), { hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" }).format(new Date(at * 1000));
function span(s) {
  s = Math.max(0, Math.round(s));
  if (s < 90) return t("span.s", { n: num(s) });
  const m = Math.round(s / 60);
  if (m < 90) return t("span.m", { n: num(m) });
  return m < 2880 ? (m % 60 ? t("span.hm", { h: num(Math.floor(m / 60)), m: num(m % 60) }) : t("span.h", { h: num(m / 60) })) : t("span.d", { n: num(Math.round(m / 1440)) });
}
const TONE = { up: "ok", slow: "warn", down: "bad", paused: "plain", wait: "plain" };
const SIGN = { up: "●", slow: "▲", down: "■", paused: "‖", wait: "…" };
const statusTag = (s) => el(`span.tag.${TONE[s]}`, el("span", { "aria-hidden": "true" }, SIGN[s]), t(`status_${s}`));
const LEVEL = { strong: "bad", possible: "warn", weak: "plain" };
const effect = (x) => t(`effect.${x.symptom}`, { name: say(x.name) });

/** A change as a sentence in the language of the page. The codes and values come from the server. */
function words(c) {
  if (!c.code) return say(c.text);
  const p = { ...c.params };
  let code = c.code;
  if (code === "setting") code = p.from == null ? "setting_new" : p.to == null ? "setting_gone" : code;
  if (typeof p.until === "number") p.until = stamp(p.until);
  if (p.symptom) p.symptom = t(`symptom.${p.symptom}`);
  return t(`chg.${code}`, p);
}
function reason(w, c) {
  const p = { ...w.params };
  if (p.kind) p.kind = t(`kind.${p.kind}`);
  if (p.symptom) p.symptom = t(`symptom.${p.symptom}`);
  if (p.topic) p.topic = t(`topic.${p.topic}`);
  if (p.words) p.words = comma(p.words);
  if (w.code === "near" && Math.abs(c.minutes) < .02) return t("why.near_now");
  if ("minutes" in p) p.ago = span(Math.abs(["near", "before"].includes(w.code) ? c.minutes : Math.max(.017, p.minutes)) * 60);
  if ("target" in p) p.target = say(c.change.target) || "–";
  if (p.at) p.at = stamp(new Date(p.at) / 1000);
  return t(`why.${w.code}`, p);
}
const TELLING = ["undone_cured", "ran_out", "error_says", "woke_up", "wording", "same_words", "big", "near", "rel_same", "rel_needed", "seen_before", "fit"];          // what says most comes first
const pro = (c) => c.why.filter((w) => w.points >= info.shown && w.code !== "fit_weak").toSorted((a, b) => (TELLING.indexOf(a.code) + 99) % 99 - (TELLING.indexOf(b.code) + 99) % 99);
const ago = (c) => (c.minutes > .02 ? t("inc.before", { ago: span(c.minutes * 60) }) : t("inc.same_time"));

// ---------------------------------------------------------------- told on every page, and outside of the window
let told = null, sign = "";
/** ■ in the title of the window while something is down. Every page writes a title of its own, so it is put back at once. */
const mark = () => { const want = sign + document.title.replace(/^■ [^|]*\| /, ""); if (document.title !== want) document.title = want; };
new MutationObserver(mark).observe(document.querySelector("title"), { childList: true });
function banner() {
  const box = el(".alarm-bar", { hidden: true, role: "status" });
  const draw = async () => {
    const d = await api("/api/now"), open = d.incidents.filter((i) => i.end === null);
    box.hidden = !open.length || (location.hash.slice(1) || "now").startsWith("now");
    box.replaceChildren(...open.slice(0, 1).map((i) => el("a", { href: `#incident/${i.id}` }, el("b", `■ ${effect(i.members[0])}`), " ", t("now.since", { at: hour(i.start) }))));
    sign = open.length ? `■ ${t("status_down")} | ` : "";
    mark();
    const newest = Math.max(0, ...d.incidents.map((i) => i.id));
    if (told !== null && newest > told && open.some((i) => i.id === newest) && globalThis.Notification?.permission === "granted") {
      const i = open.find((x) => x.id === newest), n = new Notification(effect(i.members[0]), { body: `${t("now.since", { at: hour(i.start) })}  PulseWatch AI`, tag: `pulsewatch-${i.id}` });
      n.onclick = () => { focus(); location.hash = `#incident/${i.id}`; n.close(); };
    }
    told = Math.max(told ?? 0, newest);
  };
  draw().catch(() => {});
  setTimeout(() => poll(box, 2000, draw));
  return box;
}

// ---------------------------------------------------------------- now
/** The last 48 hours, one mark per hour. Low and pale: nothing known. */
function bars(m) {
  const row = el(".hours", { role: "img", "aria-label": t("now.bars") });
  row.append(...m.bars.map((b) => {
    if (!b) return el("i.none", { title: t("now.bar_none") });
    const share = (b.n - b.down) / b.n;
    return el(`i.${b.down ? "bad" : b.slow > b.n * .2 ? "warn" : "ok"}`, { title: `${stamp(b.hour, false)}  ${t("now.bar", { n: num(share * 100, 1) })}${b.ms ? `  ${num(b.ms)} ms` : ""}` });
  }));
  return row;
}
async function nowPage() {
  const box = el(".stack", { style: "gap:18px" }), head = el(".stack"), alarm = el(".stack"), list = el("section.panel"), rest = el(".stack"), play = el("section.panel.play");
  let last = "", playKey = "";
  const ask = globalThis.Notification?.permission === "default" && el("button", { type: "button", onclick: act(async (e) => { const b = e.currentTarget; if (await Notification.requestPermission() !== "default") b.remove(); }) }, t("now.notify"));
  head.append(el(".row.between", el("p.lead", { style: "margin:0" }, t("now.lead")), ask));
  const card = (i) => {
    const run = el("b.clock", { "data-start": i.start }, span(Date.now() / 1000 - i.start)), g = i.guess, over = i.end !== null;
    return el(`a.incident${over ? ".over" : ""}`, { href: `#incident/${i.id}` },
      el(".row.between", el(".row", over ? el("span.tag.ok", `● ${t("inc.over")}`) : statusTag(i.members.some((x) => x.status === "down" && !x.end) ? "down" : "slow"), el("b.name", effect(i.root || i.members[0]))), el("span.small", over ? t("inc.lasted", { span: span(i.end - i.start) }) : [t("now.since", { at: hour(i.start) }), " ", run])),
      el(".guess", el("p.small.muted", t("inc.changed_title")), g ? [el("p.big-guess", el("b", ago(g)), " ", words(g.change)), el(".row", el("span.tag.warn", t("inc.guess")), el("span.small", reason(pro(g)[0] || g.why[0], g)))] : el("p.big-guess", t("inc.nothing", { n: num(i.looked_at ?? 0) }))),
      el("span.go", t("now.open")));
  };
  const draw = async () => {
    const d = await api("/api/now"), key = JSON.stringify([d.monitors.map((m) => [m.id, m.name, m.status, m.symptom, m.flapping, m.paused, m.bars.map((b) => b && [b.down > 0, b.slow > b.n * .2])]), d.incidents]);
    for (const x of box.querySelectorAll(".ms[data-id]")) { const m = d.monitors.find((y) => String(y.id) === x.dataset.id); if (m) x.textContent = speed(m); }
    for (const x of box.querySelectorAll(".clock")) x.textContent = span(d.at - x.dataset.start);
    if (key !== last) whenCalm(() => {
      last = key;
      const open = d.incidents.filter((i) => i.end === null), done = d.incidents.filter((i) => i.state === "ended");
      alarm.replaceChildren(...(open.length ? open.map(card) : d.monitors.length ? [el(`.all-fine${d.monitors.some((m) => m.status === "wait") ? ".wait" : ""}`, el("b", d.monitors.some((m) => m.status === "wait") ? t("now.first_look") : t("now.fine")))] : []));
      list.replaceChildren(el(".row.between", el(".row", el("h2", t("now.list")), d.monitors.some((m) => m.demo) && d.monitors.every((m) => m.demo) && el("span.tag.plain", t("sample.tag"))), el("a.small", { href: "#monitors" }, t("now.add"))), d.monitors.length ? el(".watch-list", d.monitors.map((m) => el(".watch", statusTag(m.status), el(".who", el("b", say(m.name)), m.demo && !d.monitors.every((x) => x.demo) && el("span.small.muted", ` ${t("sample.tag")}`), m.flapping && " ", m.flapping && el("span.tag.warn", t("now.flapping")), m.status === "down" && el("p.small.bad-text", t(`symptom.${m.symptom}`))), bars(m), el("span.ms.num.small", { "data-id": m.id }, speed(m))))) : el("p.empty", t("now.none")), d.monitors.length > 0 ? el(".row.small.muted.key", el("span", el("i.k.ok"), t("status_up")), el("span", el("i.k.warn"), t("status_slow")), el("span", el("i.k.bad"), t("now.bar_bad")), el("span", el("i.k.none"), t("now.bar_none")), el("span", t("now.bars"))) : "");
      rest.replaceChildren(...(done.length ? [el("h2", t("now.done")), ...done.map(card)] : []));
    });
    const pk = JSON.stringify([d.sample, d.scene]);
    if (pk !== playKey) whenCalm(() => {
      playKey = pk;
      play.hidden = !d.sample;
      const go = (s) => act(async () => { await post(`/api/play/${s}`); playKey = ""; await draw(); });
      play.replaceChildren(el(".row.between", el("div", el("h2", t("play.title")), el("p.small.muted", t("play.text"))), el("span.tag.plain", t("sample.tag"))),
        el(".scenes", info.scenes.map((s) => el("button.scene", { type: "button", "aria-pressed": String(d.scene === s), onclick: go(s) }, el("b", t(`play.${s}`)), el("span.small", t(`play.${s}_text`))))),
        el(".row", { style: "margin-top:12px" }, el("button.primary", { type: "button", disabled: !d.scene, onclick: go("restore") }, t("play.restore")), el("span.small.muted", t(d.scene ? "play.running" : "play.wait"))));
    });
  };
  box.append(head, alarm, el(".desk.now", el(".stack", { style: "gap:18px" }, list, rest), play));
  await draw();
  poll(box, 1000, draw);
  return box;
}
const speed = (m) => (m.kind === "beat" ? (m.last ? t("now.last", { at: hour(m.last) }) : "–") : m.ms == null || m.status === "down" ? "–" : `${num(m.ms)} ms`);

// ---------------------------------------------------------------- one outage
const SVG = "http://www.w3.org/2000/svg";
const svg = (tag, props = {}, ...children) => { const n = document.createElementNS(SVG, tag); for (const [k, v] of Object.entries(props)) if (v != null) n.setAttribute(k, v); n.append(...children.filter(Boolean)); return n; };
/** Answer times before and during the stop, with the changes as numbered flags: what came first can be seen. */
function picture(d, order) {
  const W = 660, H = 180, left = 62, right = 14, top = 44, bottom = 28, rows = d.trace;
  if (rows.length < 3) return null;
  const a = rows[0].at, z = rows.at(-1).at, x = (v) => left + ((v - a) / (z - a || 1)) * (W - left - right), good = rows.filter((r) => r.status !== "down");
  const high = Math.max(100, ...good.map((r) => r.ms)) * 1.15, y = (v) => top + (1 - Math.min(1, v / high)) * (H - top - bottom), start = d.start, end = Math.min(d.incident.end ?? z, z);
  let path = "", pen = false;
  for (const r of rows) { if (r.status === "down") { pen = false; continue; } path += `${pen ? "L" : "M"}${x(r.at).toFixed(1)} ${y(r.ms).toFixed(1)}`; pen = true; }
  const text = (props, words) => { const n = svg("text", props); n.textContent = words; return n; };
  const flags = d.candidates.filter((c) => c.change.at >= a - 1 && c.change.at <= z).toSorted((p, q) => p.change.at - q.change.at);
  let lastX = -99, level = 0;
  const tip = el(".tip", { hidden: true, role: "status" });
  const g = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "lines trace", role: "img", "aria-label": t("inc.picture") },
    svg("rect", { x: x(Math.max(a, start)), y: top, width: Math.max(3, x(end) - x(Math.max(a, start))), height: H - top - bottom, class: "stopped" }),
    svg("line", { x1: left, x2: W - right, y1: H - bottom, y2: H - bottom, class: "zero" }), text({ x: left - 8, y: H - bottom + 4, class: "tick", "text-anchor": "end" }, "0"), text({ x: left - 8, y: y(high / 1.15) + 4, class: "tick", "text-anchor": "end" }, `${num(high / 1.15)} ms`),
    text({ x: left, y: H - 8, class: "tick" }, hour(a)), text({ x: W - right, y: H - 8, class: "tick", "text-anchor": "end" }, hour(z)), x(start) > left + 90 && x(start) < W - 130 && text({ x: x(start), y: H - 8, class: "tick strong", "text-anchor": "middle" }, t("inc.stopped_at", { at: hour(start) })),
    svg("path", { d: path, class: "line l1" }),
    ...flags.map((c) => { const px = x(Math.max(a, c.change.at)); level = px - lastX < 24 ? (level + 1) % 2 : 0; lastX = px; const cy = 12 + level * 20; return svg("g", { class: `flag ${c.level}` }, svg("line", { x1: px, x2: px, y1: cy + 9, y2: H - bottom }), svg("circle", { cx: px, cy, r: 10 }), text({ x: px, y: cy + 4, "text-anchor": "middle" }, String(order.get(c.id)))); }));
  const plot = el(".lineplot", { tabindex: 0, "aria-label": t("inc.picture") }, tip);
  plot.prepend(g);
  const show = (px) => { const want = a + ((px / g.getBoundingClientRect().width) * W - left) / (W - left - right) * (z - a), r = rows.reduce((p, q) => (Math.abs(q.at - want) < Math.abs(p.at - want) ? q : p)); tip.replaceChildren(el("b", hour(r.at)), el("span", r.status === "down" ? t("status_down") : `${num(r.ms)} ms`)); tip.hidden = false; tip.style.left = `${Math.max(0, Math.min(plot.clientWidth - tip.offsetWidth, px + 12))}px`; };
  plot.addEventListener("pointermove", (e) => show(e.clientX - g.getBoundingClientRect().left));
  plot.addEventListener("pointerleave", () => { tip.hidden = true; });
  return el("figure.chart", plot, el("figcaption.small.muted", t("inc.picture_note", { name: say(d.root.name) })));
}

async function incidentPage(id) {
  let d;
  try { d = await api(`/api/incidents/${id}`); } catch (e) { if (e.code !== "incident_missing") throw e; return el("section.panel.empty", el("p", t("inc.gone")), el("a.button", { href: "#now" }, t("inc.back"))); }
  const box = el(".stack", { style: "gap:16px" }), top = el("section.panel"), before = el("section.panel"), alike = el("section.panel"), ai = el("section.panel"), acts = el("section.panel"), facts = el("section.panel"), papers = el("section.panel"), sample = d.incident.sample;
  let all = false, key = "";
  // one save after the other, and nothing that a person is typing is drawn anew
  let queue = Promise.resolve();
  const next = (call) => (queue = queue.catch(() => {}).then(async () => { d = await call(); drawAll(); }));
  const shape = () => JSON.stringify([d.incident, d.candidates.map((c) => [c.id, c.points]), d.after.length, d.similar.map((s) => s.id), d.incident.end === null ? d.trace.length : 0]);

  function drawTop() {
    const i = d.incident, over = i.end !== null, cell = (label, ...value) => el(".cell", el("span.small.muted", label), ...value);
    top.replaceChildren(...[el(".row.between", el(".row", over ? el("span.tag.ok", `● ${t(i.state === "closed" ? "inc.closed" : "inc.over")}`) : statusTag(i.members.some((x) => x.status === "down" && !x.end) ? "down" : "slow"), el("b.big-name", effect(d.root)), (i.sample || i.demo) && el("span.tag.plain", t("sample.tag"))), over && !i.sample && el(".row", i.state === "ended" ? el("button", { type: "button", onclick: act(() => next(() => put(`/api/incidents/${id}`, { state: "closed" }))) }, t("inc.close")) : el("button.quiet", { type: "button", onclick: act(() => next(() => put(`/api/incidents/${id}`, { state: "ended" }))) }, t("inc.reopen")))),
      el(".cells", cell(t("inc.start"), el("b", stamp(i.start))), cell(t("inc.end"), el("b", over ? stamp(i.end) : t("inc.not_yet"))), cell(t("inc.length"), el("b.clock", { "data-start": over ? null : i.start }, span((over ? i.end : Date.now() / 1000) - i.start))), !i.sample && cell(t("inc.told"), el("b", t("inc.told_after", { span: span(i.told - i.start) }))), cell(t("inc.members"), el("b", comma(i.members.map((x) => say(x.name)))))),
      d.root.text && el("p.small", `${t("inc.error")}${t("common.colon")}`, el("code", say(d.root.text))),
      d.chain.length > 1 && el(".note.warn", t("inc.chain", { root: say(d.root.name), names: comma(d.chain.slice(0, -1).map((x) => say(x.name))) })), d.own_line && el(".note.warn", t("inc.own_line"))].filter(Boolean));
  }
  const confirmed = () => d.incident.cause.confirmed;
  async function choose(c) {
    const text = el("textarea", { rows: 3, maxLength: 1000, "aria-label": t("inc.cause_text") }, c ? words(c.change) : ""), kind = el("select", { "aria-label": t("chgs.kind") }, info.kinds.map((k) => el("option", { value: k, selected: k === "other" }, t(`kind.${k}`))));
    const dlg = (await import("/ui/core.js")).dialog;
    if (await dlg(t("inc.confirm_title"), el(".stack", el("p", t("inc.confirm_text")), !c && el("label.field", el("span", t("chgs.kind")), kind), el("label.field", el("span", t("inc.cause_text")), text)), [{ label: t("common.cancel"), value: false }, { label: t("inc.confirm_do"), value: true, primary: true }])) await next(() => put(`/api/incidents/${id}/cause`, { id: c?.id || 0, kind: kind.value, text: text.value }));
  }
  function drawBefore() {
    const order = new Map(d.candidates.map((c, n) => [c.id, n + 1])), i = d.incident, shown = all ? d.candidates : d.candidates.filter((c, n) => n < 4 && (c.level !== "weak" || n < 3)), first = d.found ? d.candidates[0] : null, open = new Set([...before.querySelectorAll("details[open]")].map((x) => x.dataset.id));
    const row = (c) => el(`li.cand.${c.level}${i.cause.id === c.id && confirmed() ? ".chosen" : ""}`, el("span.no", String(order.get(c.id))), el("div", el(".row.between", el("p", el("b.ago", ago(c)), " ", el("span.tag.plain", t(`kind.${c.kind}`)), " ", say(c.change.target) && el("span.muted", `${say(c.change.target)}${t("common.colon")}`), el("b", words(c.change))), el(`span.tag.${LEVEL[c.level]}`, t(`level.${c.level}`))),
      el("ul.why", pro(c).slice(0, 3).map((w) => el("li", reason(w, c)))),
      el(".row.acts", el("details.small", { "data-id": c.id, open: open.has(String(c.id)) }, el("summary", t("inc.points", { n: num(c.points, 1) })), el("table.points", el("tbody", c.why.map((w) => el("tr", el("td.num", `${w.points > 0 ? "+" : ""}${num(w.points, 1)}`), el("td", reason(w, c))))))), !sample && !confirmed() && el("button.small", { type: "button", onclick: act(() => choose(c)) }, t("inc.confirm")))));
    before.replaceChildren(...[el(".row.between", el("h2", t("inc.changed_title")), el("span.tag.warn", t(confirmed() ? "inc.confirmed" : "inc.guess"))),
      confirmed() ? el(".note.ok", el("b", say(i.cause.text)), el("p.small", t("inc.confirmed_text"), !sample && el("button.quiet.small", { type: "button", onclick: act(() => next(() => put(`/api/incidents/${id}/cause`, { confirmed: false }))) }, t("inc.unconfirm")))) : first ? el("p.verdict", t("inc.verdict", { ago: ago(first), what: words(first.change) })) : el(".note", el("b", t("inc.nothing", { n: num(d.looked_at) })), el("p.small", t("inc.nothing_text"))),
      picture(d, order), shown.length > 0 && el("ol.cands", shown.map(row)), el(".row", d.candidates.length > shown.length || all ? el("button.quiet", { type: "button", onclick: () => { all = !all; drawBefore(); } }, t(all ? "inc.less" : "inc.more", { n: num(d.candidates.length) })) : null, !sample && !confirmed() && el("button.quiet", { type: "button", onclick: act(() => choose(null)) }, t("inc.other_cause"))),
      d.after.length > 0 && el("details", el("summary.small", t("inc.after", { n: num(d.after.length) })), el("ul.why.small", d.after.map((r) => el("li", `${stamp(r.at)}  ${say(r.target)}${say(r.target) ? t("common.colon") : ""}${words(r)}`)))), el("p.small.muted", t("inc.points_note"))].filter(Boolean));
  }
  function drawAlike() {
    alike.replaceChildren(el("h2", t("inc.similar")), d.similar.length ? el("ul.alike", d.similar.map((s) => { const p = s.case; return el("li", el(".row.between", el("a", { href: `#incident/${p.id}` }, el("b", effect(p.members[0]))), el("span.small.muted", `${stamp(p.start, false)}  ${t("inc.lasted", { span: span((p.end || p.start) - p.start) })}`)), el("p", el("b", `${t("inc.cause")}${t("common.colon")}`), say(p.cause.text)), el("p", el("b", `${t("inc.fix_then")}${t("common.colon")}`), say(p.facts.fix) || t("inc.no_record")), el("p.small.muted", t("inc.alike_why", { list: comma(s.why.map((w) => t(`alike.${w}`))) }))); })) : el("p.muted", t("inc.similar_none")));
  }
  const answer = el("div");
  function drawAi() {
    ai.replaceChildren(el(".row.between", el("div", el("h2", t("ai.title")), el("p.small.muted", t("ai.text"))), el("button", { type: "button", onclick: act(ask) }, t("ai.ask"))), answer);
  }
  async function ask() {
    answer.replaceChildren(el("p.muted", t("ai.wait")));
    for await (const e of lines(`/api/incidents/${id}/guess`, { lang })) {
      if (e.type === "error") answer.replaceChildren(el(".note.warn", errorText(e.code, e.params), el("p.small", t("ai.rules_stay"))));
      if (e.type !== "result") continue;
      if (e.dropped) { answer.replaceChildren(el(".note.bad", t(`ai.drop_${e.dropped}`), el("p.small", t("ai.rules_stay")))); continue; }
      const why = e.why.split(/([[［【]\d{1,2}[\]］】])/).map((x) => { const n = x.match(/^[[［【](\d{1,2})[\]］】]$/); return n ? el("button.cite", { type: "button", onclick: () => { const li = answer.querySelector(`.fact[data-n="${n[1]}"]`); li.closest("details").open = true; li.scrollIntoView({ block: "center" }); li.classList.add("on"); setTimeout(() => li.classList.remove("on"), 2000); } }, n[1]) : x; });
      const pick = d.candidates.find((c) => c.id === e.pick);
      answer.replaceChildren(el(".a", el(".row", el("span.tag.warn", t("ai.guess")), el("b", pick ? `${ago(pick)} ${words(pick.change)}` : t("ai.none"))), el("p.body", { style: "min-height:0" }, why), e.look.length > 0 && el("div", el("b.small", t("ai.look")), el("ul.why", e.look.map((x) => el("li", x)))), el(`.note.small${e.same ? ".ok" : ".warn"}`, t(e.same ? "ai.same" : "ai.differs")), el("details.small", el("summary", t("ai.facts")), el("ul.facts", { lang: "ja" }, e.facts.map((f, n) => el("li.fact", { "data-n": n + 1 }, f)))), el("p.small.muted", `${t("ai.note")} ${e.model}`)));
      answer.scrollIntoView({ block: "nearest" });
    }
  }
  const free = el("input", { type: "text", maxLength: 300, "aria-label": t("inc.act_free"), placeholder: t("inc.act_free") }), time = el("input", { type: "datetime-local", max: "9999-12-31T23:59", "aria-label": t("inc.act_at") });
  function drawActs() {
    const focus = [free, time].find((x) => x === document.activeElement), record = (code) => act(() => next(() => post(`/api/incidents/${id}/acts`, { code })));
    acts.replaceChildren(...[el("h2", t("inc.acts")), d.incident.acts.length ? el("ul.acts-list", d.incident.acts.map((a) => el("li", el("span.small.muted", stamp(a.at, false)), " ", a.note || t(`act.${a.code}`), el("button.quiet.danger", { type: "button", "aria-label": `${a.note || t(`act.${a.code}`)} ${t("common.delete")}`, onclick: act(() => next(() => api(`/api/incidents/${id}/acts/${a.id}`, { method: "DELETE" }))) }, "×")))) : el("p.small.muted", t("inc.acts_none")),
      el(".row.quick", ["looked", "rolled_back", "restarted", "called", "told_users"].map((c) => el("button.small", { type: "button", onclick: record(c) }, `+ ${t(`act.${c}`)}`))),
      el(".row", { style: "margin-top:10px" }, free, time, el("button", { type: "button", onclick: act(async () => { if (!free.value.trim()) { free.focus(); return; } const body = { code: "other", note: free.value, at: time.value }; free.value = time.value = ""; await next(() => post(`/api/incidents/${id}/acts`, body)); }) }, t("inc.act_add")))].filter(Boolean));
    focus?.focus({ preventScroll: true });
  }
  function drawFacts() {
    const f = d.incident.facts, field = (k, more = {}) => { const input = el(more.rows ? "textarea" : "input", { ...(more.rows ? {} : { type: "text" }), value: say(f[k] ?? ""), maxLength: 1000, "aria-label": t(`fact.${k}`), disabled: sample, ...more }); input.addEventListener("change", act(async () => { await next(() => put(`/api/incidents/${id}`, { facts: { [k]: input.value } })); toast(t("common.saved")); })); return el("label.field", el("span", t(`fact.${k}`)), input); };
    facts.replaceChildren(el("h2", t("inc.facts")), el("p.small.muted", { style: "margin-bottom:10px" }, t("inc.facts_text")), el(".stack", field("affect", { rows: 2 }), field("people"), field("noticed"), field("fix", { rows: 2 }), field("prevent", { rows: 2 }), field("next"), field("contact"), field("writer")));
  }
  function drawPapers() {
    papers.replaceChildren(...[el("h2", t("paper.title")), el("p.small.muted", t("paper.text")), el(".row", { style: "margin-top:10px" }, ["inner", "notice"].map((k) => el("a.button", { href: `#paper/${id}-${k}` }, t(`paper.${k}`)))), d.incident.end !== null && el("p", { style: "margin-top:14px" }, el("button.quiet.danger", { type: "button", onclick: act(async () => { if (await confirmBox(t("inc.drop"), t("inc.drop_text"), t("common.delete"))) { await api(`/api/incidents/${id}`, { method: "DELETE" }); location.hash = "#incidents"; } }) }, t("inc.drop")))].filter(Boolean));
  }
  function drawAll() { key = shape(); drawTop(); drawBefore(); drawAlike(); if (!sample) drawActs(); drawPapers(); }
  drawAll(); drawAi(); drawFacts();
  onDate(time, () => {});
  box.append(el("a.small", { href: sample ? "#incidents" : "#now" }, t("inc.back")), top, el(".desk", el(".stack", { style: "gap:16px" }, before, ai), el(".stack", { style: "gap:16px" }, alike, papers, !sample && acts, facts)));
  poll(box, 2000, async () => {
    for (const x of box.querySelectorAll(".clock[data-start]")) x.textContent = span(Date.now() / 1000 - x.dataset.start);
    if (sample || d.incident.state === "closed") return;
    await next(async () => { const fresh = await api(`/api/incidents/${id}`), old = key; const keep = d; d = fresh; if (shape() === old) { d = keep; throw new Error("same"); } return fresh; }).catch(() => {});
  });
  return box;
}

// ---------------------------------------------------------------- report and notice
async function paperPage(arg) {
  const [id, kind = "inner"] = (arg || "").split("-"), box = el(".stack", { style: "gap:16px" }), body = el(".stack");
  let p = await api(`/api/incidents/${id}/papers/${kind}`);
  const word = () => get(`/api/incidents/${id}/papers/${kind}/word`);
  const checks = () => el("section.panel", el("h2", t("paper.check")), p.checks.length ? el("ul.checks", p.checks.map((c) => el("li", t(`check.${c.code}`, c)))) : el(".note.ok", t("paper.check_ok")), el("p.small.muted", { style: "margin-top:8px" }, t("paper.check_saved")));
  function draw() {
    const text = el("textarea.paper-text", { rows: Math.min(34, p.text.split("\n").length + 2), lang: "ja", "aria-label": t(`paper.${kind}`), readOnly: p.sample }, p.text), note = el("div");
    const save = act(async () => { p = await put(`/api/incidents/${id}/papers/${kind}`, { text: text.value }); draw(); toast(t("common.saved")); });
    const polish = act(async () => {
      note.replaceChildren(el("p.muted", t("ai.wait")));
      for await (const e of lines(`/api/incidents/${id}/papers/${kind}/polish`, { draft: text.value })) {
        if (e.type === "error") note.replaceChildren(el(".note.warn", errorText(e.code, e.params), el("p.small", t("paper.no_ai"))));
        if (e.type !== "result") continue;
        const bad = [e.missing.length && t("paper.missing", { list: comma(e.missing) }), e.new_numbers.length && t("paper.new_numbers", { list: comma(e.new_numbers) }), e.firmer.length && t("paper.firmer", { list: comma(e.firmer) })].filter(Boolean);
        note.replaceChildren(el("section.panel", el(".row.between", el("b", t("paper.polished")), el("span.small.muted", e.model)), el("pre.text", { lang: "ja" }, e.text), bad.length ? el(".note.bad", bad.map((x) => el("p", x))) : el(".note.ok", t("paper.same")), el(".row", { style: "margin-top:10px" }, el("button", { type: "button", onclick: () => { text.value = e.text; note.replaceChildren(); text.focus(); } }, t("paper.use")), el("button.quiet", { type: "button", onclick: () => note.replaceChildren() }, t("paper.drop")))));
        note.scrollIntoView({ block: "nearest" });
      }
    });
    const name = el("input", { type: "text", maxLength: 60, "aria-label": t("paper.approve_name"), placeholder: t("paper.approve_name") });
    const approval = kind === "notice" && !p.sample && el("section.panel", p.approved ? el(".note.ok", t("paper.approved", { name: p.approved })) : el(".stack", el("b", t("paper.approve")), el("p.small.muted", t("paper.approve_need")), el(".row", name, el("button", { type: "button", onclick: act(async () => { if (!name.value.trim()) { name.focus(); return; } await put(`/api/incidents/${id}`, { facts: { public: name.value } }); p = await api(`/api/incidents/${id}/papers/${kind}`); draw(); }) }, t("paper.approve_do")))));
    body.replaceChildren(...[p.changed && el("p.small.muted", t("paper.edited")), p.stale && el(".note.warn", t("paper.stale")), el(".paper-desk", el(".stack", text, !p.sample && el(".row", el("button.primary", { type: "button", onclick: save }, t("paper.save")), el("button", { type: "button", onclick: polish }, t("paper.polish")), p.changed && el("button.quiet", { type: "button", onclick: act(async () => { p = await api(`/api/incidents/${id}/papers/${kind}`, { method: "DELETE" }); draw(); }) }, t("paper.reset"))), note),
      el(".stack", checks(), approval, el("button", { type: "button", disabled: kind === "notice" && !p.approved, onclick: word }, t("paper.word"))))].filter(Boolean));
  }
  draw();
  box.append(el("a.small", { href: `#incident/${id}` }, t("paper.back")), el("p.lead", { style: "margin:0" }, t("paper.lead"), lang === "ja" ? "" : ` ${t("paper.ja")}`), el(".seg", ["inner", "notice"].map((k) => el("a.button", { href: `#paper/${id}-${k}`, "aria-current": k === kind ? "page" : null }, t(`paper.${k}`)))), body);
  return box;
}

// ---------------------------------------------------------------- lists
async function incidentsPage() {
  const all = await api("/api/incidents");
  return el(".stack", el("p.lead", { style: "margin:0" }, t("incs.lead")), all.length ? el("section.panel", el(".scroll", el("table", el("thead", el("tr", el("th", t("inc.start")), el("th", t("incs.what")), el("th", t("inc.length")), el("th", t("inc.cause")))), el("tbody", all.map((i) => el("tr", el("td.date", stamp(i.start, false)), el("td", el("a", { href: `#incident/${i.id}` }, effect(i.members[0])), i.members.length > 1 && el("span.small.muted", ` ${t("incs.others", { n: num(i.members.length - 1) })}`), (i.sample || i.demo) && el("span.small.muted", ` ${t("sample.tag")}`)), el("td.date", i.end === null ? el("span.tag.bad", t("inc.not_yet")) : span(i.end - i.start)), el("td", i.cause.confirmed ? [el("span.tag.plain", t(`kind.${i.cause.kind}`)), " ", say(i.cause.text)] : el("span.muted", t("incs.unknown"))))))))) : el("section.panel.empty", t("incs.none")));
}
async function changesPage() {
  const box = el(".stack", { style: "gap:16px" }), table = el("section.panel"), first = await api("/api/changes");
  const text = el("input", { type: "text", maxLength: 500, "aria-label": t("chgs.what"), placeholder: t("chgs.example"), style: "flex:1 1 20em" }), kind = el("select", { "aria-label": t("chgs.kind") }, info.kinds.map((k) => el("option", { value: k }, t(`kind.${k}`)))), target = el("select", { "aria-label": t("chgs.target") }, el("option", { value: "" }, t("chgs.unknown")), first.monitors.map((m) => el("option", { value: say(m.name) }, say(m.name)))), time = onDate(el("input", { type: "datetime-local", max: "9999-12-31T23:59", "aria-label": t("chgs.at") }), () => {});
  let last = "";
  const draw = async () => {
    const d = await api("/api/changes"), key = JSON.stringify(d.changes);
    if (key === last) return;
    whenCalm(() => { last = key; table.replaceChildren(el("h2", t("chgs.list")), d.changes.length ? el(".scroll", el("table", el("thead", el("tr", ["at", "kind", "target", "what", "by"].map((k) => el("th", t(`chgs.${k}`))), el("th"))), el("tbody", d.changes.map((c) => el("tr", el("td.date", stamp(c.at)), el("td", el("span.tag.plain", t(`kind.${c.kind}`))), el("td", say(c.target) || "–"), el("td.wide", words(c), c.sample && el("span.small.muted", ` ${t("sample.tag")}`)), el("td.small", t(`by.${c.source}`)), el("td", c.source !== "auto" && el("button.quiet.danger", { type: "button", "aria-label": `${words(c)} ${t("common.delete")}`, onclick: act(async () => { await api(`/api/changes/${c.id}`, { method: "DELETE" }); await draw(); }) }, "×"))))))) : el("p.empty", t("chgs.none"))); });
  };
  const code = (x) => el("pre.code", x), base = `http://127.0.0.1:${info.port}`;
  box.append(el("p.lead", { style: "margin:0" }, t("chgs.lead")), el("section.panel", el("h2", t("chgs.write")), el(".row", text, kind, target, time, el("button.primary", { type: "button", onclick: act(async () => { if (!text.value.trim()) { text.focus(); return; } await post("/api/changes", { text: text.value, kind: kind.value, target: target.value, at: time.value }); text.value = time.value = ""; toast(t("common.saved")); await draw(); }) }, t("inc.act_add"))), el("p.small.muted", { style: "margin-top:8px" }, t("chgs.write_text"))), table,
    el("details.panel", el("summary", el("b", t("chgs.hook"))), el("p.small", { style: "margin:10px 0" }, t("chgs.hook_text")), code(`curl -X POST "${base}/api/changes?by=hook" -H "Content-Type: application/json" -d "{\\"kind\\":\\"deploy\\",\\"target\\":\\"${first.monitors.length ? say(first.monitors[0].name) : "web"}\\",\\"text\\":\\"v1.2.3\\"}"`)));
  await draw();
  poll(box, 2500, draw);
  return box;
}
async function monitorsPage() {
  const box = el(".stack", { style: "gap:16px" }), table = el("section.panel"), form = el("section.panel");
  let all = [], edit = null;
  const target = (m) => (m.kind === "beat" ? `http://127.0.0.1:${info.port}/api/beat/${m.token}` : m.target);
  async function draw() {
    all = await api("/api/monitors");
    table.replaceChildren(el("h2", t("now.list")), all.length ? el(".scroll", el("table.mons", el("thead", el("tr", el("th", t("mon.name")), el("th", t("mon.kind")), el("th", t("mon.target")), el("th.num", t("mon.every")), el("th"))), el("tbody", all.map((m) => el("tr", el("td", el("b", say(m.name)), m.demo && el("span.small.muted", ` ${t("sample.tag")}`), m.needs.length > 0 && el("p.small.muted", t("mon.uses", { list: comma(m.needs.map((n) => say(all.find((x) => x.id === n)?.name))) }))), el("td", t(`type.${m.kind}`)), el("td.target", m.demo && m.kind === "beat" ? "–" : target(m)), el("td.num", t("span.s", { n: num(m.every) })), el("td", el(".row", el("button.quiet", { type: "button", "aria-label": `${say(m.name)} ${t(m.paused ? "mon.resume" : "mon.pause")}`, onclick: act(async () => { await post(`/api/monitors/${m.id}/pause`, { on: !m.paused }); await draw(); }) }, t(m.paused ? "mon.resume" : "mon.pause")), !m.demo && el("button.quiet", { type: "button", "aria-label": `${say(m.name)} ${t("mon.edit")}`, onclick: () => { edit = m; drawForm(); form.scrollIntoView({ block: "start" }); } }, t("mon.edit")), !m.demo && el("button.quiet.danger", { type: "button", "aria-label": `${say(m.name)} ${t("common.delete")}`, onclick: act(async () => { if (await confirmBox(t("mon.drop"), t("mon.drop_text", { name: say(m.name) }), t("common.delete"))) { await api(`/api/monitors/${m.id}`, { method: "DELETE" }); if (edit?.id === m.id) { edit = null; drawForm(); } await draw(); } }) }, t("common.delete"))))))))) : el("p.empty", t("now.none")));
  }
  function drawForm() {
    const m = edit || { kind: "http", every: 60, timeout: 10, slow_ms: 3000, retries: 1, needs: [], files: [], name: "", target: "", system: "", keyword: "" }, out = el("div");
    const f = { name: el("input", { type: "text", maxLength: 80, value: say(m.name) }), kind: el("select", ["http", "tcp", "beat"].map((k) => el("option", { value: k, selected: k === m.kind }, t(`type.${k}`)))), target: el("input", { type: "text", maxLength: 500, value: m.target || "" }), every: el("input", { type: "number", min: 5, max: 86400, value: m.every }), timeout: el("input", { type: "number", min: 1, max: 30, value: m.timeout }), slow_ms: el("input", { type: "number", min: 0, max: 60000, value: m.slow_ms }), retries: el("input", { type: "number", min: 0, max: 10, value: m.retries }), keyword: el("input", { type: "text", maxLength: 200, value: m.keyword }), system: el("input", { type: "text", maxLength: 80, value: say(m.system) }), files: el("textarea", { rows: 2, value: m.files.join("\n") }) };
    const mine = el("input", { type: "checkbox" }), needs = all.filter((x) => x.id !== m.id && !x.demo).map((x) => { const c = el("input", { type: "checkbox", value: x.id, checked: m.needs.includes(x.id) }); return el("label.check", c, el("span", say(x.name))); });
    const body = () => ({ name: f.name.value, kind: f.kind.value, target: f.target.value, every: Number(f.every.value) || 60, timeout: Number(f.timeout.value) || 10, slow_ms: Number(f.slow_ms.value) || 0, retries: Number(f.retries.value) || 0, keyword: f.keyword.value, system: f.system.value, files: f.files.value.split("\n").map((x) => x.trim()).filter(Boolean), needs: needs.map((n) => n.querySelector("input")).filter((x) => x.checked).map((x) => Number(x.value)), mine: mine.checked });
    const field = (k, hint) => { f[k].setAttribute("aria-label", t(`mon.${k}`)); return el(`label.field.f-${k}`, el("span", t(`mon.${k}`)), f[k], hint && el("span.small.muted.hint", t(hint))); };
    const net = [field("target", "mon.target_hint"), field("slow_ms"), field("keyword", "mon.keyword_hint"), field("files", "mon.files_hint")], own = el("label.check", mine, el("span", t("mon.mine"))), more = el("details.small", el("summary", t("mon.json")), el("p", { style: "margin:8px 0" }, t("mon.json_text")), el("pre.code", '{"status": "ok", "version": "1.4.2", "disk_used_percent": 63, "requests_per_minute": 120}'));
    const kinds = () => { for (const n of [...net, own, more, tryIt]) n.hidden = f.kind.value === "beat"; net[3].hidden = f.kind.value !== "http"; net[2].hidden = f.kind.value !== "http"; more.hidden = f.kind.value !== "http"; beatHint.hidden = f.kind.value !== "beat"; };
    const beatHint = el(".note.small", t("mon.beat_hint"));
    const tryIt = el("button", { type: "button", onclick: act(async () => { out.replaceChildren(el("p.muted", t("mon.trying"))); try { const r = await post("/api/look", { ...body(), name: f.name.value || "-" }); out.replaceChildren(el(`.note.${TONE[r.status]}`, el("b", `${SIGN[r.status]} ${t(`status_${r.status}`)}`), " ", r.symptom && r.status !== "slow" ? t(`symptom.${r.symptom}`) : `${num(r.ms)} ms`, r.code ? ` (HTTP ${r.code})` : "", r.text && el("p.small", el("code", r.text)), r.cert > 0 && el("p.small", t("mon.cert", { at: stamp(r.cert, false) })), Object.keys(r.facts).length > 0 && el("p.small", t("mon.tells", { list: comma(Object.keys(r.facts).map((k) => t(`tells.${k}`))) })), el("p.small", t("mon.least", { n: num(r.least) })))); } catch (e) { out.replaceChildren(); throw e; } }) }, t("mon.try"));
    f.kind.addEventListener("change", kinds);
    form.replaceChildren(...[el("h2", t(edit ? "mon.edit_title" : "mon.add")), el(".form-grid", field("name"), field("kind"), net[0], field("every", "mon.every_hint"), field("timeout"), net[1], field("retries", "mon.retries_hint"), field("system", "mon.system_hint"), net[2], net[3]), needs.length > 0 && el("fieldset", el("legend", t("mon.needs")), el(".row", needs)), beatHint, own, more, el(".row", { style: "margin-top:12px" }, tryIt, el("button.primary", { type: "button", onclick: act(async () => { const r = await (edit ? put(`/api/monitors/${edit.id}`, body()) : post("/api/monitors", body())); toast(t("common.saved")); edit = null; await draw(); drawForm(); return r; }) }, t("common.save")), edit && el("button.quiet", { type: "button", onclick: () => { edit = null; drawForm(); } }, t("common.cancel"))), out].filter(Boolean));
    kinds();
  }
  await draw(); drawForm();
  box.append(el("p.lead", { style: "margin:0" }, t("mon.lead")), table, form);
  return box;
}

// ---------------------------------------------------------------- settings
async function settingsExtra() {
  let a = await api("/api/alert");
  const d = await api("/api/now"), languages = await api("/api/languages"), hook = el("section.panel"), draw = () => {
    const url = el("input", { type: "password", maxLength: 1000, autocomplete: "off", "aria-label": t("hook.url"), placeholder: "https://…", style: "flex:1 1 20em" }), speak = el("select", { "aria-label": t("hook.lang") }, languages.map((l) => el("option", { value: l.code, selected: l.code === a.lang }, l.name)));
    hook.replaceChildren(...[el("h2", t("hook.title")), el("p.small.muted", { style: "margin-bottom:10px" }, t("hook.text")), a.on && el(".note.ok", { style: "margin-bottom:10px" }, t("hook.on", { host: a.host })), el(".row", url, speak, el("button", { type: "button", onclick: act(async () => { a = await put("/api/alert", { url: url.value, lang: speak.value }); draw(); toast(t("common.saved")); }) }, t("common.save")), a.on && el("button", { type: "button", onclick: act(async () => { a = await post("/api/alert/test"); draw(); }) }, t("hook.try")), a.on && el("button.quiet.danger", { type: "button", onclick: act(async () => { a = await put("/api/alert", { url: "", lang: speak.value }); draw(); }) }, t("hook.off"))), a.log.length > 0 && el("p.small", { style: "margin-top:8px" }, `${stamp(a.log[0].at)}  ${t(a.log[0].ok ? "hook.ok" : "hook.failed")}`)].filter(Boolean));
  };
  draw();
  return [hook, el("section.panel", el("h2", t("sample.title")), el("p.small.muted", { style: "margin-bottom:10px" }, t("sample.long")), el(".row", d.sample && el("button", { type: "button", onclick: act(async () => { await api("/api/samples", { method: "DELETE" }); reload(); }) }, t("sample.remove")), el("button.quiet", { type: "button", onclick: act(async () => { await post("/api/samples"); toast(t("sample.back")); location.hash = "#now"; }) }, t("sample.reset"))))];
}

addEventListener("error", (e) => report(e.error || e));
startApp({ name: "PulseWatch AI", home: "now", banner, under: { incident: "incidents", paper: "incidents" }, settings: settingsExtra, menu: [[null, ["now", "incidents", "changes", "monitors"]], ["nav.group_tool", ["models", "savings", "audit", "settings"]]],
  pages: (i) => { info = i; return { now: nowPage, incident: incidentPage, incidents: incidentsPage, changes: changesPage, monitors: monitorsPage, paper: paperPage }; } });
