import { act, api, confirmBox, day, dialog, el, errorText, inTurn, lang, locale, money, num, onDate, report, t, toast, when, whenCalm } from "/ui/core.js";
import { levelTag } from "/ui/ai.js";
import { bars2, lines } from "/ui/charts.js";
import { reload, startApp } from "/ui/shell.js";

let info, sets = [];
const talk = [];            // the questions of this browser tab, newest last
const post = (path, body = {}) => api(path, { method: "POST", body });
const put = (path, body) => api(path, { method: "PUT", body });
const setOf = (id) => sets.find((s) => s.id === id);
const metricOf = (set, id) => set.metrics.find((m) => m.id === id);
const load = async () => { sets = await api(`/api/sets?lang=${lang}`); };
/** Percentages and rates always with one decimal, so that they line up. */
const pct = (x) => `${new Intl.NumberFormat(locale(), { minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(x * 100)}%`;
const points = (x) => t("report.points", { n: pct(x).slice(0, -1) });
/** m: a figure with its format and currency. Totals in whole pounds, prices and averages with pence. */
const show = (v, m) => {
  if (v === null || v === undefined) return "–";
  if (m.format === "percent") return pct(v);
  if (!["money", "price"].includes(m.format)) return num(v, Math.abs(v) >= 100 ? 0 : 1);
  const k = m.format === "price" && m.currency !== "JPY" ? 100 : 1, n = Math.sign(v) * Math.round(Math.abs(v) * k) / k || 0;
  return m.currency === "JPY" ? t("fact.yen", { n: num(n) }) : m.format === "price" && Number.isInteger(n) ? `${money(n, m.currency)}.00` : money(n, m.currency);
};
/** Short numbers for an axis: £250K, and 1,200万 in Japanese and Chinese. */
const short = (m) => (v) => m.format === "percent" ? `${num(v * 100, 1)}%` : new Intl.NumberFormat(locale(), { notation: "compact", maximumFractionDigits: 1, ...(["money", "price"].includes(m.format) && m.currency !== "JPY" ? { style: "currency", currency: m.currency, currencyDisplay: "narrowSymbol", minimumFractionDigits: 0 } : {}) }).format(v);
const shortMonth = (n) => t(`month.${n}`).slice(0, 3);
const monthName = (m) => { const [y, n] = m.split("-"); return t("fact.month", { y, m: t(`month.${Number(n)}`) }); };
/** A group as it is read: Oct–Dec 2026 and not 2026-Q4, which is the third quarter of a company whose year begins in April. */
const keyName = (k, grain) => {
  if (k === null) return t("result.blank");
  if (grain === "month") { const [y, n] = k.split("-"); return t("fact.month", { y, m: shortMonth(Number(n)) }); }
  if (grain === "quarter") { const [y, n] = k.split("-Q").map(Number); return t("result.quarter", { y, a: shortMonth(n * 3 - 2), b: shortMonth(n * 3) }); }
  return grain === "day" ? day(k) : grain === "week" ? t("result.week", { d: day(k) }) : k;
};
const rowName = (x, plan) => x.key.map((k, i) => keyName(k, plan.by[i].grain)).join(" / ");
const keyText = (k) => keyName(k, "");
const dayBefore = (iso) => { const d = new Date(`${iso}T00:00`); d.setDate(d.getDate() - 1); return d.toLocaleDateString("sv"); };
const dayAfter = (iso) => { const d = new Date(`${iso}T00:00`); d.setDate(d.getDate() + 1); return d.toLocaleDateString("sv"); };
const span = (p) => `${day(p.start)} – ${day(dayBefore(p.end))}`;
const sampleNote = () => info.samples && el("p.small.muted.no-print", el("span.tag.warn", t("sample.tag")), ` ${t("sample.text")}`);
const select = (value, options, changed, label) => el("select", { "aria-label": label, onchange: (e) => changed(e.target.value) }, options.map(([v, text]) => el("option", { value: v, selected: String(v) === String(value) }, text)));
const targetText = (target, set) => target.metric ? t("target.metric", { name: metricOf(set, target.metric)?.label ?? target.metric }) : target.by ? t("target.by", { name: target.by }) : t("target.filter", { column: target.filter.column, value: target.filter.value.join(t("common.comma")) });
async function download(path, body, name) {
  const res = await fetch(path, { method: "POST", body: JSON.stringify(body), headers: { "Content-Type": "application/json" } });
  if (!res.ok) { const e = (await res.json()).error; toast(errorText(e.code, e.params)); return; }
  const link = el("a", { href: URL.createObjectURL(await res.blob()), download: name });
  link.click(); setTimeout(() => URL.revokeObjectURL(link.href), 5000);
}

// ---------------------------------------------------------------- conditions: read by rules or AI, decided by the person
function conditionEditor(plan, changed) {
  const set = setOf(plan.set_id), texts = set.columns.filter((c) => c.kind === "text"), date = set.columns.find((c) => c.kind === "date");
  const box = el("dl.conditions"), words = el("p.explain", { role: "status" });
  const again = () => { draw(); changed(); };
  const draw = () => {
    words.textContent = explain(plan, set);
    const metric = metricOf(set, plan.metrics[0]);
    const splits = [["", t("plan.by_none")], ...(date ? ["day", "week", "month", "quarter", "year"].map((g) => [`@${g}`, t(`grain.${g}`)]) : []), ...texts.map((c) => [c.name, t("plan.each", { name: c.name })])];
    const setBy = (i) => (v) => { const b = v ? (v[0] === "@" ? { column: date.name, grain: v.slice(1) } : { column: v, grain: "" }) : null; if (b) plan.by[i] = b; else plan.by.splice(i, 1); plan.order = plan.by.some((x) => x.grain) ? "group" : plan.order === "group" ? "desc" : plan.order; if (plan.order === "group") plan.top = 0; again(); };
    const timed = plan.by.some((b) => b.grain), orders = [...(timed ? ["group"] : []), "desc", "asc", ...(plan.compare && !timed ? ["up", "down"] : [])];
    const rows = [
      [t("plan.table"), el("b", set.name), el("span.small.muted", t("plan.rows", { n: num(set.rows) })), levelTag(set.level)],
      [t("plan.metric"), select(plan.metrics[0], set.metrics.map((m) => [m.id, m.label]), (v) => { plan.metrics[0] = v; again(); }, t("plan.metric")), metric.kind !== "agg" && el("span.small.muted", formula(metric, set)),
        plan.metrics[1] && el("span.chip", metricOf(set, plan.metrics[1]).label, el("button", { type: "button", "aria-label": t("common.delete"), onclick: () => { plan.metrics.splice(1); again(); } }, "×"))],
      [t("plan.by"), ...plan.by.map((b, i) => select(b.grain ? `@${b.grain}` : b.column, splits, setBy(i), t("plan.by"))), plan.by.length < 2 && select("", [["", plan.by.length ? t("plan.by_add") : t("plan.by_none")], ...splits.slice(1)], (v) => v && setBy(plan.by.length)(v), t("plan.by_add"))],
      date && [t("plan.period"), plan.period
        ? [onDate(el("input", { type: "date", value: plan.period.start, "aria-label": t("plan.period") }), (v) => { if (v && v < plan.period.end) { plan.period = { ...plan.period, start: v, words: "" }; whenCalm(again); } }), t("plan.to"),
          onDate(el("input", { type: "date", value: dayBefore(plan.period.end), "aria-label": t("plan.period") }), (v) => { if (v && v >= plan.period.start) { plan.period = { ...plan.period, end: dayAfter(v), words: "" }; whenCalm(again); } }),
          plan.period.words && el("span.small.muted", t("plan.period_words", { words: plan.period.words })), el("button.quiet.small", { type: "button", onclick: () => { plan.period = null; plan.compare = ""; again(); } }, t("plan.period_all"))]
        : [el("span", t("plan.period_all")), el("button.quiet.small", { type: "button", onclick: () => { const m = info.today.slice(0, 8); plan.period = { start: `${m}01`, end: dayAfter(info.today), words: "" }; again(); } }, t("plan.change"))]],
      [t("plan.filter"), ...plan.filters.map((f, i) => el("span.chip", conditionText(f, set), el("button", { type: "button", "aria-label": t("common.delete"), onclick: () => { plan.filters.splice(i, 1); again(); } }, "×"))),
        !plan.filters.length && el("span.muted", t("plan.filter_none")), el("button.quiet.small", { type: "button", onclick: act(async () => { const f = await askFilter(set); if (f) { plan.filters.push(f); again(); } }) }, t("plan.filter_add"))],
      date && plan.period && [t("plan.compare"), select(plan.compare, ["", "previous", "prev_year"].map((c) => [c, t(`plan.compare_${c || "none"}`)]), (v) => { plan.compare = v; if (!v && ["up", "down"].includes(plan.order)) plan.order = "desc"; again(); }, t("plan.compare"))],
      plan.by.length > 0 && [t("plan.order"), select(plan.order, orders.map((o) => [o, t(`plan.order_${o}`)]), (v) => { plan.order = v; if (timed) plan.top = v === "group" ? 0 : plan.top || 5; again(); }, t("plan.order")),
        plan.order !== "group" && select(plan.top, [...new Set([...(timed ? [] : [0]), 3, 5, 10, 20, plan.top])].sort((a, b) => a - b).map((n) => [n, n ? t("plan.top_n", { n }) : t("plan.top_all")]), (v) => { plan.top = Number(v); again(); }, t("plan.top"))]];
    box.replaceChildren(...rows.filter(Boolean).flatMap(([name, ...parts]) => [el("dt", name), el("dd", parts)]));
  };
  draw();
  return [words, box];
}
const conditionText = (f, set) => { const m = set.metrics.find((x) => x.id.endsWith(`:${f.column}`)); return t(`explain.op_${f.op}`, { column: f.column, value: f.value.map((v) => typeof v !== "number" ? t("explain.quote", { value: v }) : m ? show(v, { ...m, currency: set.info.currency }) : num(v, 2)).join(t("common.comma")) }); };
/** The name of a figure in the middle of an English sentence: "total net amount", but "VAT". */
const inside = (name) => lang === "en" && /^[A-Z][a-z]/.test(name) ? name[0].toLowerCase() + name.slice(1) : name;
/** The conditions as one sentence. Written by the program from what will really be calculated. */
function explain(plan, set) {
  const split = plan.by.map((b) => b.grain ? t(`grain.${b.grain}`) : inside(b.column));
  const by = plan.by.length ? t("explain.by", { names: plan.by.map((b, i) => b.grain ? split[i].replace(/ごと$|^按|^by /, "") : split[i]).join(t("explain.join")) }) : "";
  const filter = plan.filters.length ? t("explain.filter", { conditions: plan.filters.map((f) => conditionText(f, set)).join(t("common.comma")) }) : "";
  const parts = [t("explain.main", { table: set.name, period: plan.period ? span(plan.period) : t("explain.all"), filter, by, metric: plan.metrics.map((m) => inside(metricOf(set, m).label)).join(t("explain.join")) })];
  if (plan.compare) parts.push(t("explain.compare", { what: inside(t(`plan.compare_${plan.compare}`)) }));
  if (plan.by.length && plan.order !== "group") parts.push(t(plan.top ? "explain.order_top" : "explain.order", { order: inside(t(`plan.order_${plan.order}`)), n: plan.top }));
  return parts.join("");
}
/** One part of a calculation, called as in the list of figures: "number of customers". */
const partName = (p, set) => set.metrics.find((m) => m.kind === "agg" && m.a.agg === p.agg && m.a.column === p.column)?.label ?? t(`metric.${p.agg}`, { name: p.column });
const formula = (m, set) => { const part = (p) => inside(partName(p, set)); return m.kind === "margin" ? `(${part(m.a)} − ${part(m.b)}) ÷ ${part(m.a)}` : `${part(m.a)} ${m.kind === "ratio" ? "÷" : "−"} ${part(m.b)}`; };
async function askFilter(set) {
  const full = await api(`/api/sets/${set.id}?lang=${lang}`);
  const size = (c) => c.kind === "number" ? 1e6 : full.values[c.name].length;      // branches first, voucher numbers last
  const usable = set.columns.filter((c) => c.kind !== "date").sort((a, b) => size(a) - size(b));
  let column = usable[0], op = "is";
  const holder = el(".stack"), chosen = () => [...holder.querySelectorAll("input:checked")].map((i) => i.value);
  const choices = (all) => {
    const list = el(".stack", { style: "max-height:300px;overflow-y:auto;gap:4px" }, all.map((v) => el("label.check", el("input", { type: "checkbox", value: v }), el("span", v))));
    return el(".stack", all.length > 15 && el("input", { type: "text", placeholder: t("plan.filter_search"), "aria-label": t("plan.filter_search"), oninput: (e) => { for (const row of list.children) row.hidden = !row.textContent.toLowerCase().includes(e.target.value.trim().toLowerCase()); } }), list);
  };
  const draw = () => {
    const ops = column.kind === "number" ? ["gte", "gt", "lte", "lt"] : ["is", "not", "contains"];
    if (!ops.includes(op)) op = ops[0];
    holder.replaceChildren(el(".row", select(column.name, usable.map((c) => [c.name, c.name]), (v) => { column = usable.find((c) => c.name === v); draw(); }, t("plan.filter")), select(op, ops.map((o) => [o, t(`op.${o}`)]), (v) => { op = v; draw(); }, t("plan.filter"))),
      column.kind === "text" && op !== "contains" ? choices(full.values[column.name])
        : el("input", { type: column.kind === "number" ? "number" : "text", name: "value", "aria-label": t("plan.filter") }));
  };
  draw();
  if (!await dialog(t("plan.filter_add"), holder, [{ label: t("common.cancel"), value: false }, { label: t("plan.filter_add"), value: true, primary: true }])) return null;
  const typed = holder.querySelector("[name=value]")?.value.trim();
  const value = typed === undefined ? chosen() : typed === "" ? [] : [column.kind === "number" ? Number(typed) : typed];
  return value.length ? { column: column.name, op, value } : null;
}

function noteLines(item) {
  const set = setOf(item.plan.set_id), out = [];
  for (const m of item.meanings) out.push(["", t(`plan.meaning_${m.by}`, { word: m.word, target: targetText(m.target, set) })]);
  for (const n of item.notes) {
    if (n.code === "unused") out.push(["warn", t("note.unused", { words: n.words.join(t("common.comma")) })]);
    else if (n.code === "not_in_data") out.push(["warn", t("note.not_in_data", { word: n.word })]);
    else if (n.code === "assumed_metric") out.push(["", t("note.assumed_metric", { metric: metricOf(set, n.metric)?.label ?? "" })]);
    else if (n.code === "no_period") out.push(["", t("note.no_period")]);
    else if (n.code === "no_ai") out.push(["", t("note.no_ai", { reason: errorText(n.error.code, n.error.params) })]);
  }
  return out;
}

// ---------------------------------------------------------------- one question
function talkCard(item) {
  const card = el(".stack.answer", { style: "gap:14px" });
  const run = act(async () => {
    item.result = await post("/api/run", { plan: item.plan, lang, meanings: item.result ? [] : item.meanings });
    item.plan = item.result.plan; item.custom = null; item.chart = null; item.open = false;
    item.draw();
    card.querySelector(".said")?.scrollIntoView({ block: "center", behavior: "auto" });
  });
  item.draw = () => {
    if (item.error) { card.replaceChildren(el(".note.bad", errorText(item.error.code, item.error.params))); return; }
    if (!item.plan) { card.replaceChildren(el(".card", el("p.muted.cursor", t("ask.thinking")))); return; }
    const notes = noteLines(item), learns = item.meanings.some((m) => m.by === "ai");
    const editor = conditionEditor(item.plan, () => { item.dirty = true; });
    const conditions = el("section.card", el("h2", t("plan.title")),
      notes.some(([k]) => k === "warn") && el(".note.warn", notes.filter(([k]) => k === "warn").map(([, x]) => el("p", x))),
      notes.some(([k]) => !k) && el(".note", notes.filter(([k]) => !k).map(([, x]) => el("p.small", x)), learns && el("p.small.muted", t("plan.learn"))),
      editor, el("p.small.muted", item.made_by === "ai" ? t("plan.made_ai", { model: item.model }) : item.made_by === "rules" ? t("plan.made_rules") : ""),
      el(".row", el("button.primary", { type: "button", onclick: run }, t("plan.run"))));
    if (item.result && !item.open) card.replaceChildren(resultCard(item), el(".row", el("button", { type: "button", onclick: () => { item.open = true; item.draw(); } }, t("plan.change"))));
    else card.replaceChildren(conditions);
  };
  item.draw();
  return card;
}

function sentence(r, plan) {
  const m = r.metrics[0], f = (v) => show(v, m), rows = r.rows.filter((x) => x.values[0] !== null), out = [];
  if (!rows.length) return [t("result.empty")];
  const versus = (now, before) => { if (!before || now === null) return null; const d = (now - before) / Math.abs(before); return t(`result.versus_${plan.compare}`, { before: f(before), rate: m.format === "percent" ? points(Math.abs(now - before)) : pct(Math.abs(d)), way: t(d >= 0 ? "result.more" : "result.less") }); };
  if (!plan.by.length) return [t("result.one", { metric: m.name, value: f(rows[0].values[0]) }), plan.compare && versus(rows[0].values[0], r.total_before?.[0])];
  if (plan.order === "group" && plan.by.length === 1) { const s = [...rows].sort((a, b) => b.values[0] - a.values[0]); const g = plan.by[0].grain; out.push(t("result.peak", { name: keyName(s[0].key[0], g), value: f(s[0].values[0]), low: keyName(s.at(-1).key[0], g), low_value: f(s.at(-1).values[0]) })); }
  else if (["up", "down"].includes(plan.order)) { const x = r.rows[0]; out.push(t(`result.${plan.order}_most`, { name: rowName(x, plan), value: f(Math.abs((x.values[0] ?? 0) - (x.before?.[0] ?? 0))) })); }
  else { const x = rows[0]; out.push(t(plan.order === "asc" ? "result.bottom" : "result.top", { name: rowName(x, plan), value: f(x.values[0]) })); if (x.share && plan.order !== "asc") out.push(t("result.share", { share: pct(x.share) })); }
  if (r.additive[0]) out.push(t("result.total", { value: f(r.total[0]) }), plan.compare && versus(r.total[0], r.total_before?.[0]));
  return out;
}

/** The picture that fits the plan. At most four lines or thirty bars; the table has everything. */
function chartFor(r, plan, kind) {
  const m = r.metrics[0], f = (v) => show(v, m), time = plan.by.findIndex((b) => b.grain), named = (labels) => labels.map((l) => keyName(l, plan.by[time].grain));
  if (kind === "table" || !plan.by.length || r.rows.length < 2) return null;
  if (kind === "line" && time >= 0) {
    const labels = [...new Set(r.rows.map((x) => x.key[time]))].sort();
    if (plan.by.length === 1) {
      const series = [{ name: plan.compare ? t("result.now") : m.name, values: labels.map((l) => r.rows.find((x) => x.key[0] === l)?.values[0] ?? null) }];
      if (plan.compare) series.push({ name: t(`plan.compare_${plan.compare}`), values: labels.map((l) => r.rows.find((x) => x.key[0] === l)?.before?.[0] ?? null) });
      return lines({ labels: named(labels), series, format: f, axis: short(m), label: m.name });
    }
    const sums = new Map(); r.rows.forEach((x) => { const k = keyText(x.key[1 - time]); sums.set(k, (sums.get(k) || 0) + (x.values[0] || 0)); });
    const names = [...sums].sort((a, b) => b[1] - a[1]).slice(0, 4).map(([k]) => k);
    return lines({ labels: named(labels), series: names.map((n) => ({ name: n, values: labels.map((l) => r.rows.find((x) => x.key[time] === l && keyText(x.key[1 - time]) === n)?.values[0] ?? null) })), format: f, axis: short(m), label: m.name });
  }
  return bars2({ rows: r.rows.slice(0, 30).map((x) => ({ label: rowName(x, plan), value: x.values[0], before: plan.compare ? x.before?.[0] ?? 0 : undefined })), format: f, names: [t("result.now"), t(`plan.compare_${plan.compare || "none"}`)], label: m.name });
}

function resultTable(r, plan, limit = 100) {
  const compare = !!plan.compare, m = r.metrics, f = m[0];
  const change = (now, before) => { if (!before) return el("td.num", "–"); const d = (now ?? 0) - before; return el(`td.num.${d >= 0 ? "up" : "down"}`, f.format === "percent" ? points(Math.abs(d)) : pct(Math.abs(d / before))); };
  const share = r.rows.some((x) => x.share !== null) && !compare;
  return el(".scroll", el("table.mid", el("thead", el("tr", plan.by.map((b) => el("th", b.column)), m.map((x) => el("th.num", x.name)), share && el("th.num", t("result.share_col")), compare && [el("th.num", t(`plan.compare_${plan.compare}`)), el("th.num", t("result.difference")), el("th.num", t("result.rate"))])),
    el("tbody", r.rows.slice(0, limit).map((x) => el("tr", x.key.map((k, i) => el("td", keyName(k, plan.by[i].grain))), x.values.map((v, i) => el("td.num", show(v, m[i]))), share && el("td.num", x.share === null ? "–" : pct(x.share)), compare && [el("td.num", show(x.before?.[0] ?? (r.additive[0] ? 0 : null), f)), el("td.num", show((x.values[0] ?? 0) - (x.before?.[0] ?? 0), f)), change(x.values[0], x.before?.[0])])),
      r.other && el("tr", el("td.muted", { colSpan: plan.by.length }, t("result.others", { n: num(r.other.count) })), r.other.values.map((v, i) => el("td.num", show(v, m[i]))), compare && [el("td"), el("td"), el("td")], share && el("td"))),
    plan.by.length > 0 && r.additive.every(Boolean) && el("tfoot", el("tr", el("td", { colSpan: plan.by.length }, t("result.sum")), r.total.map((v, i) => el("td.num", show(v, m[i]))), share && el("td.num", "100%"), compare && [el("td.num", show(r.total_before?.[0], f)), el("td.num", show((r.total[0] ?? 0) - (r.total_before?.[0] ?? 0), f)), change(r.total[0], r.total_before?.[0])]))),
  r.rows.length > limit && el("p.small.muted", t("result.more_rows", { n: num(r.rows.length - limit) })));
}
/** A period that is not over yet looks worse than it is when it is compared with a whole one. */
function partialNote(item) {
  const r = item.result, plan = item.plan;
  if (!plan.period || !r.last) return null;
  const end = dayBefore(plan.period.end), cut = r.last < info.today ? r.last : info.today;
  if (cut < plan.period.start || !(end > info.today || (new Date(end) - new Date(cut)) / 864e5 > 4)) return null;
  return el(".note.warn.small", el("p", t("result.partial", { date: day(cut) }), plan.compare ? t("result.partial_compare") : ""),
    plan.compare && el("button", { type: "button", style: "margin-top:6px", onclick: act(async () => { item.plan.period = { ...plan.period, end: dayAfter(cut), words: "" }; item.result = await post("/api/run", { plan: item.plan, lang }); item.plan = item.result.plan; item.draw(); }) }, t("result.partial_fix", { date: day(cut) })));
}
const checkLine = (c) => c.ok === null ? el(".note.small", t("result.check_skipped")) : c.ok ? el(".note.ok.small", t("result.check_ok", { groups: num(c.groups), rows: num(c.rows) })) : el(".note.bad", t("result.check_bad", { names: c.wrong.map((w) => w.map(keyText).join(" / ")).join(t("common.comma")) }));

function resultCard(item) {
  const r = item.result, plan = item.plan, timed = plan.by.some((b) => b.grain);
  const kind = item.chart || (timed && plan.order === "group" ? "line" : "bar");
  const said = sentence(r, plan).filter(Boolean), one = !plan.by.length && r.rows.length;
  const sql = el("textarea.sql", { rows: Math.min(14, r.sql[0].sql.split("\n").length + 1), spellcheck: false, "aria-label": "SQL" });
  sql.value = item.custom?.sql ?? r.sql[0].sql;
  const custom = el("div");
  const drawCustom = () => custom.replaceChildren(...(item.custom ? [el(".note.warn.small", t("result.sql_unchecked")), el(".scroll", el("table.mid", el("thead", el("tr", item.custom.columns.map((c) => el("th", c)))), el("tbody", item.custom.rows.slice(0, 200).map((row) => el("tr", row.map((v) => el(typeof v === "number" ? "td.num" : "td", v === null ? "–" : typeof v === "number" ? num(v, 2) : v)))))))] : []));
  drawCustom();
  const useful = el("button", { type: "button", "aria-pressed": String(!!item.useful), onclick: act(async () => { const x = await post("/api/useful", { id: item.id, useful: !item.useful }); item.useful = x.useful; item.draw(); toast(t(x.useful ? "result.useful_on" : "result.useful_off", { n: num(x.minutes, 1) })); }) }, t("result.useful"));
  return el("section.card", el("p.small.muted", `${setOf(plan.set_id)?.name ?? ""}${plan.period ? ` · ${span(plan.period)}` : ""}${r.earlier ? ` · ${t(`plan.compare_${plan.compare}`)}${t("common.colon")}${span(r.earlier)}` : ""}`),
    one ? el(".said", el("span.small.muted", r.metrics[0].name), el("br"), el("span.huge", show(r.rows[0].values[0], r.metrics[0])), said[1] && el("p", { style: "font-weight:400" }, said[1])) : el("p.said", said.join(lang === "en" ? " " : "")),
    checkLine(r.check), partialNote(item),
    r.rows.length > 1 && el(".row", el("span.small.muted", t("chart.kind")), [timed && plan.order === "group" && "line", "bar", "table"].filter(Boolean).map((k) => el("button.small", { type: "button", "aria-pressed": String(k === kind), onclick: () => { item.chart = k; item.draw(); } }, t(`chart.${k === "table" ? "none" : k}`)))),
    chartFor(r, plan, kind), !one && resultTable(r, plan),
    el(".row", useful, el("button", { type: "button", onclick: act(() => download("/api/export", { plan, lang }, `${(item.question || item.name || "result").slice(0, 40)}.xlsx`)) }, t("result.excel")),
      el("button", { type: "button", onclick: act(async () => { const name = el("input", { type: "text", value: item.question || item.name || "", maxLength: 120, style: "width:100%" }); if (await dialog(t("result.save_title"), el("label.field", el("span", t("result.save_name")), name), [{ label: t("common.cancel"), value: false }, { label: t("result.save"), value: true, primary: true }])) { await post("/api/saved", { name: name.value || t("result.save"), plan }); toast(t("result.saved")); } }) }, t("result.save"))),
    el("details", { open: !!item.custom }, el("summary", t("result.sql")), el(".stack", el("p.small.muted", t("result.sql_text")), sql, el(".row", el("button", { type: "button", onclick: act(async () => { item.custom = { sql: sql.value, ...(await post("/api/sql", { sql: sql.value })) }; drawCustom(); }) }, t("result.sql_run"))), custom,
      r.sql[1] && el("details", el("summary.small", t("result.sql_before")), el("pre.text", { style: "font-family:var(--mono)" }, r.sql[1].sql)))));
}

async function askPage() {
  await load();
  const saved = await api("/api/saved");
  const list = el(".stack", { style: "gap:16px" });
  const input = el("textarea", { rows: 2, maxLength: 500, placeholder: t("ask.placeholder"), "aria-label": t("ask.placeholder"), required: true });
  const table = select("", [["", t("ask.table_auto")], ...sets.map((s) => [s.id, s.name])], () => {}, t("ask.table"));
  const send = el("button.primary", { type: "submit" }, t("ask.send"));
  const add = (item) => { item.card = talkCard(item); talk.push(item); paint(); return item; };
  const savedPanel = el("section.panel", el("h2", t("ask.saved")), saved.length ? el(".stack", { style: "gap:4px" }, saved.map((s) => el(".row.between", el("span", s.name), el(".row", { style: "gap:4px" },
    el("button", { type: "button", onclick: act(async () => { const item = { name: s.name, question: "", plan: s.plan, notes: [], meanings: [], made_by: "saved", id: crypto.randomUUID().replaceAll("-", "") }; item.result = await post("/api/run", { plan: s.plan, lang }); item.plan = item.result.plan; add(item); }) }, t("ask.saved_run")),
    el("button.quiet.danger", { type: "button", onclick: act(async () => { await api(`/api/saved/${s.id}`, { method: "DELETE" }); reload(); }) }, t("common.delete")))))) : el("p.small.muted", t("ask.saved_empty")));
  const intro = el("section.panel", el("h2", t("ask.intro")), el("p.muted", { style: "margin-bottom:12px" }, t("ask.intro_text")), el(".examples", ["1", "2", "3", "4"].map((n) => el("button", { type: "button", onclick: () => run(t(`ask.example_${n}`)) }, t(`ask.example_${n}`)))));
  const clear = el("button.quiet", { type: "button", onclick: () => { talk.length = 0; reload(); } }, t("ask.clear"));
  const paint = () => { list.replaceChildren(...(talk.length ? talk.flatMap((i) => [el(".q", i.question || i.name), i.card]) : [intro])); clear.hidden = !talk.length; };
  async function run(question) {
    const item = add({ question, notes: [], meanings: [] });
    send.disabled = true;
    try { Object.assign(item, await post("/api/plan", { question: question.replace(/[（(][^（）()]*[）)]$/, ""), lang, set_id: Number(table.value) || null })); } catch (e) { item.error = e; }
    item.draw(); send.disabled = false;
    item.card.scrollIntoView({ block: "start", behavior: "auto" });
  }
  const form = el("form.composer", { onsubmit: (e) => { e.preventDefault(); const q = input.value.trim(); if (q && !send.disabled) { input.value = ""; run(q); } } }, input,
    el(".row.between", el("label.row.small", { style: "gap:8px" }, el("span", t("ask.table")), table), el(".row", clear, send)));
  input.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); } });
  for (const i of talk) if (i.plan && !setOf(i.plan.set_id)) talk.splice(talk.indexOf(i), 1);
  talk.forEach((i) => i.draw());
  paint();
  return el(".talk", list, form, savedPanel, sampleNote());
}

// ---------------------------------------------------------------- data
let opened = null;       // the file that is being tidied up
async function dataPage(id) {
  await load();
  if (opened) return cleanPage();
  if (id) return setPage(Number(id));
  const file = el("input", { type: "file", accept: ".xlsx,.xlsm,.csv,.tsv", hidden: true });
  const take = act(async (f) => { const form = new FormData(); form.append("file", f); opened = await api("/api/files", { method: "POST", form }); reload(); });
  file.addEventListener("change", () => file.files[0] && take(file.files[0]));
  return el(".stack", { style: "gap:16px" }, el("p.lead", { style: "margin:0" }, t("data.lead")),
    el(".two", el("section.panel", { ondragover: (e) => e.preventDefault(), ondrop: (e) => { e.preventDefault(); if (e.dataTransfer.files[0]) take(e.dataTransfer.files[0]); } }, el("h2", t("data.add")), el("p.small.muted", { style: "margin-bottom:10px" }, t("data.drop", { mb: info.max_mb })), file, el("button.primary", { type: "button", onclick: () => file.click() }, t("data.add"))),
      el("section.panel", el("h2", t("data.practice")), el("p.small.muted", { style: "margin-bottom:10px" }, t("data.practice_text")), el(".row", el("button", { type: "button", onclick: act(async () => { opened = await post("/api/practice"); reload(); }) }, t("data.practice")), el("a.small", { href: "/api/practice.xlsx", download: "practice.xlsx" }, t("data.practice_file"))))),
    el("section.panel", el("h2", t("data.list")), sets.length ? el(".scroll", el("table.mid", el("thead", el("tr", ["name", "rows", "columns", "level", "added"].map((k) => el(`th${["rows"].includes(k) ? ".num" : ""}`, t(`data.${k}`))))),
      el("tbody", sets.map((s) => el("tr", el("td", el("a", { href: `#data/${s.id}` }, s.name), s.sample ? el("span.tag.warn", { style: "margin-left:8px" }, t("sample.tag")) : null), el("td.num", num(s.rows)), el("td.small.wide", s.columns.map((c) => c.name).join(t("common.comma"))), el("td", levelTag(s.level)), el("td.date", when(s.added))))))) : el("p.empty", t("data.empty"))));
}
function cleanPage() {
  let o = opened;
  const next = inTurn(() => whenCalm(draw)), redo = (change) => act(() => next(async () => { const now = await post(`/api/files/${o.token}/clean`, { sheet: o.sheet, skip: o.skip, ...change(o) }); if (opened) o = opened = now; }))();
  const store = (append) => act(async () => { const s = await post(`/api/files/${o.token}/store`, { sheet: o.sheet, skip: o.skip, name: name.value.trim(), append_to: append }); opened = null; toast(t("clean.stored", { n: num(o.count) })); location.hash = `#data/${s.id}`; reload(); });
  const name = el("input", { type: "text", value: o.file.replace(/\.\w+$/, ""), maxLength: 60 });
  const f = (v, column) => typeof v !== "number" ? v : o.columns.find((c) => c.name === column)?.money && o.currency ? show(v, { format: "price", currency: o.currency }) : num(v, 2);
  const noteText = (n) => t(`clean.note_${n.code}`, { ...n, count: num(n.count ?? 0) });
  const table = el(".stack", { style: "gap:16px" }), same = el("div", { style: "display:contents" });
  const draw = () => {          // all but the name: a person may be typing it
    same.replaceChildren(...o.same.map((s) => el("button", { type: "button", onclick: store(s.id) }, t("clean.append", { name: s.name }))));
    table.replaceChildren(...[el(".row.between", el("h2", t("clean.title", { file: o.file })), o.sheets.length > 1 && el("label.row.small", { style: "gap:8px" }, t("clean.sheet"), select(o.sheet, o.sheets.map((s, i) => [i, s]), (v) => redo(() => ({ sheet: Number(v) })), t("clean.sheet")))),
      el(".two", el("section.panel", el("h2", t("clean.before")), el(".scroll.raw", el("table", el("tbody", o.raw.map((r) => el("tr", r.map((c) => el("td", c)))))))),
        el("section.panel", el("h2", t("clean.after", { n: num(o.count) })), el(".scroll.raw", el("table", el("thead", el("tr", o.columns.map((c) => el("th", c.name, el("br"), el("span.small.muted", t(`kind.${c.kind}`)))))), el("tbody", o.rows.slice(0, 14).map((r) => el("tr", r.map((c, i) => el(typeof c === "number" ? "td.num" : "td", c === null ? "" : f(c, o.columns[i].name)))))))))),
      o.totals.length > 0 && el("section.panel", el("h2", t("clean.totals")), el(".stack", { style: "gap:8px" }, o.totals.flatMap((x) => Object.entries(x.cells).map(([column, c]) => el(`.note.${c.ok ? "ok" : "bad"}`, t(c.ok ? "clean.total_ok" : "clean.total_bad", { label: x.label, column, written: f(c.written, column), added: f(c.added, column), diff: f(Math.abs(c.written - c.added), column) })))))),
      o.notes.length > 0 && el("section.panel", el("h2", t("clean.notes")), el("ul", o.notes.map((n) => el("li", noteText(n))))),
      el("section.panel", el("h2", t("clean.fixes")), Object.keys(o.fixes).length || o.skip.length ? el("ul.fixes", Object.entries(o.fixes).map(([k, x]) => el("li", el(".row.between", el("span", t(`clean.fix_${k}`, { n: num(x.count) })), o.optional.includes(k) && el("button.quiet.small", { type: "button", onclick: () => redo((now) => ({ skip: [...new Set([...now.skip, k])] })) }, t("clean.undo"))), x.examples.length > 0 && el("p.small.muted", x.examples.join(" · ")))),
        o.skip.map((k) => el("li.muted", el(".row.between", el("s", t(`clean.fix_${k}`, { n: "–" })), el("button.quiet.small", { type: "button", onclick: () => redo((now) => ({ skip: now.skip.filter((s) => s !== k) })) }, t("clean.redo")))))) : el("p.muted", t("clean.none")))].filter(Boolean));
  };
  draw();
  return el(".stack", { style: "gap:16px" }, table,
    el("section.panel", el(".row", { style: "align-items:flex-end" }, el("label.field", el("span", t("data.name")), name), el("button.primary", { type: "button", onclick: store(null) }, t("clean.store")), same, el("button.quiet", { type: "button", onclick: () => { opened = null; reload(); } }, t("clean.cancel")))));
}
async function setPage(id) {
  const s = await api(`/api/sets/${id}?lang=${lang}`);
  const i = s.info || {}, words = Object.entries(s.words);
  const addMetric = act(async () => {
    const parts = [["count", t("metric.count")], ...s.columns.filter((c) => c.kind === "number").flatMap((c) => ["sum", "avg"].map((a) => [`${a}:${c.name}`, partName({ agg: a, column: c.name }, s)])), ...s.columns.filter((c) => c.kind === "text").map((c) => [`distinct:${c.name}`, partName({ agg: "distinct", column: c.name }, s)])];
    const name = el("input", { type: "text", maxLength: 40 }), a = select(parts[0][0], parts, () => {}, "A"), b = select(parts[0][0], parts, () => {}, "B"), kind = select("ratio", [["ratio", t("data.metric_ratio")], ["diff", t("data.metric_diff")]], () => {}, t("data.metric_add")), format = select("number", ["number", "money", "price", "percent"].map((x) => [x, t(`data.format_${x}`)]), () => {}, t("data.metric_format"));
    if (!await dialog(t("data.metric_add"), el(".stack", el("label.field", el("span", t("data.metric_name")), name), el("label.field", el("span", t("data.metric_add")), kind), el("label.field", el("span", "A"), a), el("label.field", el("span", "B"), b), el("label.field", el("span", t("data.metric_format")), format)), [{ label: t("common.cancel"), value: false }, { label: t("common.save"), value: true, primary: true }]) || !name.value.trim()) return;
    const part = (v) => v === "count" ? { agg: "count", column: "" } : { agg: v.slice(0, v.indexOf(":")), column: v.slice(v.indexOf(":") + 1) };
    await put(`/api/sets/${id}`, { metrics: [...s.metrics.map(({ label, ...m }) => m), { id: `own:${name.value.trim()}`, name: name.value.trim(), kind: kind.value, a: part(a.value), b: part(b.value), format: format.value }] });
    reload();
  });
  return el(".stack", { style: "gap:16px" }, el(".row.between", el("a", { href: "#data" }, t("data.back")), el("button.quiet.danger", { type: "button", onclick: act(async () => { if (await confirmBox(t("data.delete_title"), t("data.delete_text", { name: s.name }), t("common.delete"))) { await api(`/api/sets/${id}`, { method: "DELETE" }); location.hash = "#data"; } }) }, t("common.delete"))),
    el("section.panel", el(".row.between", el("h2", s.name), el(".row", el("span.small.muted", t("plan.rows", { n: num(s.rows) })), select(s.level, ["public", "internal", "confidential"].map((l) => [l, t(`level.${l}`)]), act(async (v) => { await put(`/api/sets/${id}`, { level: v }); toast(t("common.saved")); }), t("data.level")),
      s.metrics.some((m) => ["money", "price"].includes(m.format)) && select(s.info.currency, Object.keys(info.currencies).map((c) => [c, c]), act(async (v) => { await put(`/api/sets/${id}`, { currency: v }); toast(t("common.saved")); }), t("data.currency")))),
      i.notes?.length > 0 && el(".note.warn.small", i.notes.map((n) => el("p", t(`clean.note_${n.code}`, { ...n, count: num(n.count ?? 0) }))))),
    el(".two", el("section.panel", el("h2", t("data.metrics")), el("p.small.muted", { style: "margin-bottom:8px" }, t("data.metrics_text")), el("ul", s.metrics.map((m) => el("li", m.label, m.kind !== "agg" && el("span.small.muted", ` = ${formula(m, s)}`), m.id.startsWith("own:") && el("button.quiet.small.danger", { type: "button", onclick: act(async () => { await put(`/api/sets/${id}`, { metrics: s.metrics.filter((x) => x.id !== m.id).map(({ label, ...x }) => x) }); reload(); }) }, t("common.delete"))))), el("button", { type: "button", style: "margin-top:10px", onclick: addMetric }, t("data.metric_add"))),
      el("section.panel", el("h2", t("data.words")), el("p.small.muted", { style: "margin-bottom:8px" }, t("data.words_text")), words.length ? el("ul", words.map(([w, target]) => el("li", `${t("explain.quote", { value: w })} → ${targetText(target, s)} `, el("button.quiet.small", { type: "button", onclick: act(async () => { await put(`/api/sets/${id}/words`, { word: w, target: null }); reload(); }) }, t("data.forget"))))) : el("p.muted.small", t("data.words_empty")))),
    el("section.panel", el("h2", t("data.preview", { n: s.preview.length })), el(".scroll.raw", el("table", el("thead", el("tr", s.columns.map((c) => el("th", c.name)))), el("tbody", s.preview.map((r) => el("tr", r.map((c) => el(typeof c === "number" ? "td.num" : "td", c === null ? "" : typeof c === "number" ? num(c, 2) : c)))))))));
}

// ---------------------------------------------------------------- monthly report
async function monthlyPage(id) {
  await load();
  if (id) return reportPage(Number(id));
  const list = await api("/api/reports"), usable = sets.filter((s) => s.columns.some((c) => c.kind === "date"));
  const last = new Date(`${info.today.slice(0, 8)}01T00:00`); last.setMonth(last.getMonth() - 1);
  const month = el("input", { type: "month", value: last.toLocaleDateString("sv").slice(0, 7), "aria-label": t("report.month") }), table = select(usable[0]?.id, usable.map((s) => [s.id, s.name]), () => {}, t("report.table"));
  const make = el("button.primary", { type: "button", disabled: !usable.length, onclick: act(async () => { const r = await post("/api/reports", { set_id: Number(table.value), month: month.value, lang }); writing = r.id; location.hash = `#monthly/${r.id}`; }) }, t("report.make", { m: monthName(month.value) }));
  month.addEventListener("change", () => { if (month.value) make.textContent = t("report.make", { m: monthName(month.value) }); });
  return el(".stack", { style: "gap:16px" }, el("p.lead", { style: "margin:0" }, t("report.lead")),
    el("section.panel", el("h2", t("report.new")), el(".row", { style: "align-items:flex-end" }, el("label.field", el("span", t("report.table")), table), el("label.field", el("span", t("report.month")), month), make)),
    el("section.panel", el("h2", t("report.list")), list.length ? el(".scroll", el("table.mid", el("tbody", list.map((r) => el("tr", el("td", el("a", { href: `#monthly/${r.id}` }, `${monthName(r.month)} · ${r.set}`)), el("td.date", when(r.created)), el("td", el(`span.tag${r.confirmed ? ".ok" : ""}`, t(r.confirmed ? "report.confirmed" : `report.state_${r.state}`))),
      el("td", el("button.quiet.danger", { type: "button", onclick: act(async () => { if (await confirmBox(t("report.delete_title"), t("report.delete_text"), t("common.delete"))) { await api(`/api/reports/${r.id}`, { method: "DELETE" }); reload(); } }) }, t("common.delete")))))))) : el("p.empty", t("report.empty"))), sampleNote());
}
let writing = null;       // this report gets its text from the AI as soon as its page is open
async function reportPage(id) {
  let r = await api(`/api/reports/${id}`);
  const page = el(".stack", { style: "gap:16px" });
  // One save after the other, and no drawing between the press and the release of a button. `save.now` is the report after all that was clicked before.
  let queue = Promise.resolve();
  const save = (body) => (queue = save.now().then(async () => { r = await put(`/api/reports/${id}`, body); whenCalm(() => draw(false)); return r; }));
  save.now = () => queue.catch(() => {}).then(() => r);
  const draw = (busy) => page.replaceChildren(...reportParts(r, busy, save));
  const start = writing === id;
  writing = null;
  /** A model that is still being loaded is asked again, for up to three minutes. */
  const write = async () => {
    draw(true);
    try {
      for (let i = 0; i < 45; i += 1) { r = await post(`/api/reports/${id}/write`); if (r.data.note !== "model_loading" || !page.isConnected) break; await new Promise((done) => setTimeout(done, 4000)); }
    } catch (e) { report(e); }
    if (page.isConnected) draw(false);
  };
  page.addEventListener("write", write);
  if (start) setTimeout(write); else draw(false);
  return page;
}
function reportParts(r, busy, save) {
  const d = r.data, main = d.main, f = (v) => show(v, main), [y, m] = d.month.split("-");
  const total = d.kpis[0], change = total.previous !== null ? (total.value ?? 0) - total.previous : null;
  const versus = (k, before) => { if (before === null || before === undefined || k.value === null) return "–"; const diff = k.value - before; return `${diff >= 0 ? "+" : "−"}${k.format === "percent" ? points(Math.abs(diff)) : pct(Math.abs(diff / (before || 1)))}`; };
  const editText = act(async () => { const area = el("textarea", { rows: 10 }); area.value = d.summary.map((s) => s.text).join("\n\n"); if (await dialog(t("report.edit"), area, [{ label: t("common.cancel"), value: false }, { label: t("common.save"), value: true, primary: true }])) await save({ summary: area.value.split(/\n+/) }); });
  const doubtText = (x) => t(`report.doubt_${x.code}`, { ...x, metric: inside(main.name), count: num(x.count ?? 0), effect: f(x.effect), value: num(x.value ?? 0), usual: num(x.usual ?? 0, 1), times: num(x.times ?? 0, 0), date: x.date ? day(x.date) : "" });
  return [
    el(".row.between.no-print", el("a", { href: "#monthly" }, t("report.back")), el(".row", el("button", { type: "button", onclick: () => print() }, t("report.print")), el("a.button", { href: `/api/reports/${r.id}/file.xlsx`, download: `${d.month}.xlsx` }, t("report.excel")),
      el(`button${r.confirmed ? "" : ".primary"}`, { type: "button", "aria-pressed": String(r.confirmed), disabled: busy, onclick: act(async () => { const now = await save.now(); if (!now.confirmed && now.data.guesses.length && !await confirmBox(t("report.confirm"), t("report.confirm_first"), t("report.confirm"), false)) return; const x = await save({ confirmed: !now.confirmed }); toast(t(x.confirmed ? "result.useful_on" : "result.useful_off", { n: num(x.minutes) })); }) }, t(r.confirmed ? "report.confirmed" : "report.confirm")))),
    el("article.sheet",
      el("header", el("h1", t("report.title", { y, m: t(`month.${Number(m)}`) })), el("p.small.muted", t("report.made", { date: day(r.created.slice(0, 10)), set: d.set }), " ", setOf(r.set_id)?.sample ? el("span.tag.warn", { style: "margin-left:8px" }, t("sample.tag")) : null)),
      el("section", el(".row.between", el("h2", { style: "flex:1" }, t("report.summary")), !busy && el("button.quiet.no-print", { type: "button", onclick: editText }, t("report.edit"))),
        el(".summary", d.summary.map((s) => el("p", `${lang === "ja" ? "・" : "• "}${s.text}`, s.facts.map((n) => el("sup.fact", { title: d.facts[n - 1] }, `[${n}]`)), s.edited && el("span.tag.no-print", t("report.edited")), s.unknown?.length > 0 && el("span.tag.warn.no-print", t("report.why_number", { numbers: s.unknown.join(t("common.comma")) }))))),
        busy ? el(".note.small", el("p.cursor", t("report.writing"))) : el("p.small.muted.no-print", { style: "margin-top:10px" }, d.summary.length && d.summary.every((s) => s.edited) ? t("report.by_hand") : d.model ? t("report.by_ai", { model: d.model }) : t("report.by_code"), d.note ? ` ${errorText(d.note)}` : "", " ", el("button.quiet.small", { type: "button", onclick: act(async (e) => { const button = e.target; if (d.summary.some((s) => s.edited) && !await confirmBox(t("report.rewrite"), t("report.rewrite_text"), t("report.rewrite"))) return; button.closest(".stack").dispatchEvent(new Event("write")); }) }, t(d.model ? "report.rewrite" : "report.ask_ai"))),
        d.dropped.length > 0 && el("details.no-print", el("summary.small", t("report.dropped", { n: d.dropped.length })), el("ul.small", d.dropped.map((x) => el("li", el("s", x.text), ` — ${t(`report.why_${x.why}`, { numbers: x.numbers.join(t("common.comma")) })}`))))),
      d.guesses.length > 0 && el("section", el("h2", t("report.guesses")), el("p.small.muted", { style: "margin-bottom:8px" }, t("report.guesses_text")), d.guesses.map((g, i) => el(".guess", el(".row.between", el("span", { style: "flex:1" }, g.text), el("button.quiet.small.no-print", { type: "button", onclick: act(async () => { const now = await save.now(); await save({ guesses: now.data.guesses.filter((x) => x.text !== g.text) }); }) }, t("report.remove"))), g.check && el("p.small", t("report.ask_whom", { check: g.check }))))),
      el("section", el("h2", t("report.doubts")), d.doubts.length ? [el("p.small.muted", { style: "margin-bottom:8px" }, t("report.doubts_text")), el(".doubts", d.doubts.map((x) => el(".note.warn", el("p", doubtText(x)), x.rows?.length > 0 && el("p.small.muted", x.rows.map((row) => el("span", { style: "display:block" }, row))))))] : el("p.muted", t("report.doubts_none"))),
      el("section", el("h2", t("report.figures")), el(".kpis", d.kpis.map((k) => el("div", el("p.small.muted", k.name), el("p.big", show(k.value, k)), el("p.small", `${t("report.previous")} ${versus(k, k.previous)}`), el("p.small", `${t("report.prev_year")} ${versus(k, k.prev_year)}`))))),
      d.trend.length > 1 && el("section", el("h2", t("report.trend", { name: main.name })), lines({ labels: d.trend.map((x) => keyName(x.month, "month")), series: [{ name: main.name, values: d.trend.map((x) => x.value) }], format: f, axis: short(main), label: main.name })),
      (d.drivers.length > 0 || d.movers.length > 0) && el("section", el("h2", t("report.drivers")), change !== null && el("p.small.muted", { style: "margin-bottom:8px" }, t("report.drivers_text", { change: `${change >= 0 ? "+" : "−"}${f(Math.abs(change))}` })),
        el("ul", d.drivers.map((x) => el("li", el("b", x.path.map((p) => `${p.column}${t("common.colon")}${keyText(p.value)}`).join(" › ")), ` ${x.change >= 0 ? "+" : "−"}${f(Math.abs(x.change))}`, el("span.muted.small", ` · ${x.share > 1 ? t("report.driver_more") : t("report.driver_share", { share: `${num(x.share * 100)}%` })}`))), d.movers.map((x) => el("li", t(x.kind === "gone" ? "report.gone" : "report.new_name", { column: x.column, name: x.name, value: f(x.value) }))))),
      d.breakdowns.slice(0, 4).map((b) => el("section", el("h2", t("report.breakdown", { column: inside(b.column) })), bars2({ rows: [...b.rows].sort((p, q) => q.value - p.value).slice(0, 10).map((x) => ({ label: keyText(x.key), value: x.value, before: total.previous !== null ? x.previous : undefined })), format: f, names: [monthName(d.month), t("report.previous")], label: b.column }))),
      (d.extra || []).map((x) => el("section", el("h2", x.name), el(".stack", chartFor(x.result, x.plan, x.plan.by.some((b) => b.grain) ? "line" : "bar"), resultTable(x.result, x.plan, 20)))),
      el("section", el("details", el("summary", t("report.facts", { n: d.facts.length })), el("ol", d.facts.map((x) => el("li.small", x)))), el(`.note.small.${d.check.ok ? "ok" : "bad"}`, { style: "margin-top:10px" }, t(d.check.ok ? "report.check" : "report.check_bad", { n: num(d.check.groups) }))))];
}

// ---------------------------------------------------------------- settings
async function settingsExtra() {
  const s = await api("/core/settings");
  const again = async () => { talk.length = 0; toast(t("common.saved")); info.samples = (await api("/api/info")).samples; reload(); };
  return el(".stack", { style: "gap:16px" },
    el("section.panel", el("h2", t("fiscal.title")), el("p.small.muted", { style: "margin-bottom:8px" }, t("fiscal.text")), select(s.fiscal_start, Array.from({ length: 12 }, (_, i) => [i + 1, t("fiscal.month", { m: t(`month.${i + 1}`) })]), act(async (v) => { await put("/core/settings", { fiscal_start: Number(v) }); toast(t("common.saved")); }), t("fiscal.title"))),
    el("section.panel", el("h2", t("sample.title")), el("p.small.muted", { style: "margin-bottom:10px" }, t("sample.long")), el(".row",
      info.samples && el("button", { type: "button", onclick: act(async () => { await api("/api/samples", { method: "DELETE" }); await again(); }) }, t("sample.remove")), el("button.quiet", { type: "button", onclick: act(async () => { await post("/api/samples"); await again(); }) }, t("sample.restore")),
      el("button.quiet.danger", { type: "button", onclick: act(async () => { if (await confirmBox(t("sample.reset_title"), t("sample.reset_text"), t("sample.reset"))) { await post("/api/samples?reset=true"); await again(); } }) }, t("sample.reset")))));
}

startApp({ name: "InsightDesk AI", home: "ask", settings: settingsExtra, menu: [[null, ["ask", "monthly", "data", "models", "savings", "audit", "settings"]]],
  pages: (i) => { info = i; return { ask: askPage, monthly: monthlyPage, data: dataPage }; } });
