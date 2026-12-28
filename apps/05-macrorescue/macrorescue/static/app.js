import { act, api, confirmBox, day, dialog, el, errorText, lang, num, t, toast, when } from "/ui/core.js";
import { levelTag } from "/ui/ai.js";
import { answerBody, checkNote, follow, routeLine, usageText } from "/ui/answer.js";
import { reload, startApp } from "/ui/shell.js";

let info;
const talks = new Map();            // questions of this browser tab, per macro; not saved anywhere
const post = (path, body = {}) => api(path, { method: "POST", body });
const comma = (list) => list.join(t("common.comma"));
const sampleTag = () => el("span.tag.warn", t("sample.tag"));
const go = (m, tab, ...rest) => `#macro/${[m.id, tab, ...rest].join(":")}`;
const save = (blobUrl) => el("a", { href: blobUrl, download: "" });

// ---------------------------------------------------------------- the list
async function macrosPage() {
  const list = await api("/api/macros");
  const file = el("input", { type: "file", accept: ".xlsm,.xls,.xlsb,.xlam,.xla,.xltm,.bas,.cls,.txt,.vb", hidden: true });
  const upload = act(async (f) => { if (!f) return; const form = new FormData(); form.append("file", f); const m = await api("/api/macros", { method: "POST", form }); toast(t("home.added_done", { title: m.title })); location.hash = go(m, "summary"); });
  file.addEventListener("change", () => upload(file.files[0]));
  const drop = el("section.panel.drop", { ondragover: (e) => { e.preventDefault(); drop.classList.add("on"); }, ondragleave: () => drop.classList.remove("on"), ondrop: (e) => { e.preventDefault(); drop.classList.remove("on"); upload(e.dataTransfer.files[0]); } },
    file, el("button.primary", { type: "button", onclick: () => file.click() }, t("home.add")), el("p.small.muted", { style: "margin-top:10px" }, t("home.drop", { mb: info.max_mb })));
  return el(".stack", { style: "gap:18px" }, el("p.lead", { style: "margin:0" }, t("home.lead")), drop,
    el("section.panel", list.length ? el(".scroll", el("table.mid", el("thead", el("tr", ["title", "size", "state", "added"].map((k) => el("th", t(`home.${k}`))))), el("tbody", list.map((m) => el("tr",
      el("td", el("a", { href: go(m, "summary") }, m.title), " ", m.sample && sampleTag(), " ", m.level === "confidential" && levelTag(m.level)), el("td.small", t("home.size_text", { lines: num(m.lines), procs: num(m.procs_n) })), el("td", stateTag(m.state)), el("td.small.date", when(m.added))))))) : el("p.empty", t("home.empty"))));
}
const stateTag = (s) => el(`span.tag.${{ same: "ok", differ: "bad", stopped: "warn", locked: "warn" }[s] || "plain"}`, t(`state.${s}`));

// ---------------------------------------------------------------- one macro
const TABS = ["summary", "code", "rules", "risks", "compare", "handover"];
let saving = Promise.resolve();          // whoever leaves while a note is on its way and comes back must not see (and then save) the text before it
async function macroPage(arg = "") {
  const [id, tab = "summary", ...rest] = arg.split(":").map(decodeURIComponent);
  if (!id) return macrosPage();
  await saving;
  const m = await api(`/api/macros/${Number(id)}?lang=${lang}`);
  const name = el(".row"), drawName = () => name.replaceChildren(...[el("h2", { style: "font-size:1.35rem" }, m.title), m.sample && sampleTag(), levelTag(m.level), el("span.small.muted", t("home.size_text", { lines: num(m.lines), procs: num(m.procs_n) }))].filter(Boolean));
  drawName();
  const head = el(".stack", { style: "gap:6px" }, el("a.small", { href: "#macros" }, t("macro.back")), el(".row.between", name,
    el(".row", { style: "gap:4px" }, el("button.quiet", { type: "button", onclick: act(async () => { if (await editMacro(m)) drawName(); }) }, t("macro.edit")), el("button.quiet.danger", { type: "button", onclick: act(async () => { if (await confirmBox(t("macro.delete_title"), t("macro.delete_text", { title: m.title }), t("common.delete"))) { await api(`/api/macros/${m.id}`, { method: "DELETE" }); location.hash = "#macros"; } }) }, t("common.delete")))));
  if (m.locked) return el(".stack", { style: "gap:16px" }, head, lockPanel(m));
  const count = { rules: m.rules.length, risks: m.risks.length };
  const now = TABS.includes(tab) ? tab : "summary";
  return el(".stack", { style: "gap:16px" }, head, el("nav.tabs", { "aria-label": m.title }, TABS.map((k) => el("a", { href: go(m, k), "aria-current": k === now ? "page" : null }, t(`tab.${k}`), count[k] !== undefined && el("span.n", ` ${count[k]}`)))),
    await { summary: summaryTab, code: codeTab, rules: rulesTab, risks: risksTab, compare: compareTab, handover: handoverTab }[now](m, ...rest));
}
const change = (m, body) => api(`/api/macros/${m.id}?lang=${lang}`, { method: "PUT", body });
const lockPanel = (m) => el("section.panel", el("h2", t("lock.title")), el("p", { style: "margin-bottom:14px" }, t("lock.text")), el("button.primary", { type: "button", onclick: act(async () => { await change(m, { allowed: true }); reload(); }) }, t("lock.yes")));
async function editMacro(m) {
  const title = el("input", { type: "text", value: m.title, maxLength: 120 }), region = el("select", ["en-GB", "en-US", "ja-JP"].map((r) => el("option", { value: r, selected: r === m.region }, t(`macro.region_${r}`)))), level = el("select", ["internal", "confidential"].map((l) => el("option", { value: l, selected: l === m.level }, t(`level.${l}`))));
  if (await dialog(t("macro.edit"), el(".stack", el("label.field", el("span", t("home.title")), title), el("label.field", el("span", t("macro.level")), level), el("p.small.muted", t("macro.level_text")), el("label.field", el("span", t("macro.region")), region), el("p.small.muted", t("macro.region_text"))), [{ label: t("common.cancel"), value: false }, { label: t("common.save"), value: true, primary: true }])) {          // the page below is not drawn anew: notes that are not saved yet stay in their fields
    const now = await change(m, { title: title.value, level: level.value, ...(region.value !== m.region && { region: region.value }) });
    Object.assign(m, { title: now.title, level: now.level, region: now.region, python: now.python, problems: now.problems }); toast(t("common.saved")); return true;
  }
}
const lineLink = (m, module, line, words) => el("a", { href: go(m, "code", encodeURIComponent(module), line) }, words || String(line));
const startWords = (s) => t(`start.${s.how}`, { label: s.label || "", sheet: s.sheet || "" });

// ---------------------------------------------------------------- overview
function summaryTab(m) {
  const run = m.runs[0], c = run?.compare, high = m.risks.filter((r) => r.level === "high").length, left = m.problems.length;
  const area = (a) => el(".area", el("b", a.sheet || t("area.open_sheet")), a.sheet && !a.known && el("span.small.muted", ` ${t("area.unknown")}`), a.cols.length > 0 && el(".cols", comma(a.cols.map((x) => x.name || x.col))));
  const card = (e) => {
    const p = m.procs.find((x) => x.name === e.name), all = [p, ...m.procs.filter((x) => p.calls.includes(x.name))];
    const merge = (key) => { const by = new Map(); for (const a of all.flatMap((x) => x[key])) { if (!a.known && a.sheet && all.some((x) => x[key].some((y) => y.known))) continue; const old = by.get(a.sheet) || { sheet: a.sheet, known: a.known, cols: [] }; a.cols.forEach((x) => { if (!old.cols.some((y) => y.col === x.col)) old.cols.push(x); }); by.set(a.sheet, old); } return [...by.values()]; };
    const reads = merge("reads"), writes = merge("writes"), outside = [...new Set(e.why.filter((w) => w.kind === "outside" && !w.member).map((w) => w.what))];
    return el("section.panel", el("h2", el("a", { href: go(m, "code", encodeURIComponent(p.module), p.line) }, e.name)), el(".flow", el("div", el("p.small.muted", t("sum.reads")), reads.length ? reads.map(area) : el("p", t("sum.nothing"))), el(".arrow", { "aria-hidden": "true" }, "→"), el("div", el("p.small.muted", t("sum.writes")), writes.length ? writes.map(area) : el("p", t("sum.nothing")))),
      el("dl.facts", [["sum.starts", comma(e.starts.map(startWords))], ["sum.steps", p.calls.length && comma(p.calls)], ["sum.clears", all.some((x) => x.clears.length) && comma([...new Set(all.flatMap((x) => x.clears))])], ["sum.asks", e.prompts.length && comma(e.prompts.map((q) => q.text))], ["sum.outside", outside.length && el("span.tag.warn", { style: "white-space:normal" }, comma(outside))]].filter(([, v]) => v).flatMap(([k, v]) => [el("dt", t(k)), el("dd", v)])));
  };
  const tile = (tab, n, key, kind = "") => el(`a${kind}`, { href: go(m, tab) }, el("b", n), el("span", t(key)));
  return el(".stack", { style: "gap:16px" },
    el(".tiles", tile("rules", num(m.rules.length), "sum.tile_rules"), tile("risks", num(high), "sum.tile_risks", high ? ".bad" : ""), tile("code", num(left), "sum.tile_python"), tile("compare", t(`state.${!run ? "new" : c ? (c.same ? "same" : "differ") : run.status === "ok" ? "ran" : "stopped"}`), "sum.tile_compare", c ? (c.same ? ".ok" : ".bad") : "")),
    m.forms.length > 0 && el(".note.warn", t("macro.forms", { names: comma(m.forms) })), purposePanel(m), m.entries.map(card),
    m.author.length > 0 && el("section.panel", el("h2", t("sum.author")), m.author.map((a) => el("p", a))), askPanel(m));
}
function answerCard(m, item) {
  const card = el("article.a");
  item.card = card;
  const piece = (s) => el(".source", { "data-n": s.n }, el(".row", { style: "gap:8px" }, el("b", `[${s.n}]`), s.from > 0 ? lineLink(m, s.module, s.from, s.heading) : el("span", s.heading)), el("p", s.text));
  item.draw = () => {
    const cites = item.check?.citations || [], parts = [item.route && routeLine(item.route)];
    if (item.fallback) parts.push(el(".note.warn", t("ask.fallback", { reason: errorText(item.fallback.code, item.fallback.params), model: item.fallback.model })));
    if (item.state === "failed") parts.push(el(".note.bad", errorText(item.error.code, item.error.params)));
    else if (item.state === "not_found") parts.push(el(".body", t(item.dropped ? "ask.not_sure" : "ask.not_found_text")));
    else if (item.state === "no_ai") parts.push(el(".note.warn", t("ask.no_ai", { reason: errorText(item.error.code, item.error.params) })));
    else parts.push(el(`.body${item.state === "running" ? ".cursor" : ""}`, item.text ? answerBody(item.text, item.check?.unknown_numbers, (n) => { const s = card.querySelector(`.source[data-n="${n}"]`); if (s) { s.closest("details").open = true; s.scrollIntoView({ block: "center" }); } }) : el("span.muted", t("ask.reading"))));
    if (item.check) parts.push(checkNote(item.check));
    if (item.state !== "running" && item.sources.length) {
      const used = item.state === "done" ? item.sources.filter((s) => cites.includes(s.n)) : [];
      parts.push(el("details", { open: item.state !== "done" }, el("summary.small", t(used.length ? "ask.sources" : "ask.near")), el(".stack", { style: "margin-top:10px" }, (used.length ? used : item.sources.slice(0, 2)).map(piece))));
    }
    if (item.stopped) parts.push(el(".note.warn.small", t("ask.stopped")));
    if (item.state === "done") parts.push(el(".row.between", item.extra?.(item) || el("span"), el("span.small.muted", usageText(item.usage))));
    card.replaceChildren(...parts.flat().filter(Boolean));
  };
  item.draw();
  return card;
}
async function runAnswer(path, body, item, control) {
  try { await follow(path, (confirmed) => ({ ...body, lang, confirmed }), item, control.signal, { checked: (e) => { item.check = e; item.state = "done"; } }); }
  catch (e) { item.state = "failed"; item.error = e; } finally { item.draw(); }
}
function purposePanel(m) {
  const box = el(".stack"), make = el("button", { type: "button" }, t("purpose.make")), stop = el("button", { type: "button", hidden: true }, t("ask.stop"));
  const keepText = (text) => act(async () => { m.notes = (await change(m, { notes: { purpose: text } })).notes; toast(t("purpose.kept")); });
  make.onclick = async () => {
    const item = { sources: [], text: "", state: "running", extra: (i) => el("button", { type: "button", onclick: keepText(i.text.replace(/\s*\[\d{1,2}\]/g, "").trim()) }, t("purpose.keep_ai")) }, control = new AbortController();
    box.replaceChildren(answerCard(m, item)); stop.onclick = () => control.abort(); make.disabled = true; stop.hidden = false;
    await runAnswer(`/api/macros/${m.id}/purpose`, {}, item, control);
    make.disabled = false; stop.hidden = true; make.textContent = t("purpose.again");
  };
  return el("section.panel", el("h2", t("purpose.title")), el(".stack", m.notes.purpose && el("p", { style: "white-space:pre-line" }, el("b", `${t("note.purpose")}${t("common.colon")}`), m.notes.purpose), el("p", { style: "white-space:pre-line" }, m.gist), box, el("p.small.muted", t("purpose.text")), el(".row", !m.notes.purpose && el("button", { type: "button", onclick: keepText(m.gist) }, t("purpose.keep")), make, stop)));
}
function askPanel(m) {
  const talk = talks.get(m.id) || talks.set(m.id, []).get(m.id), list = el(".talk");
  const input = el("textarea", { rows: 1, maxLength: 500, placeholder: t("ask.placeholder"), "aria-label": t("ask.title"), required: true }), send = el("button.primary", { type: "submit" }, t("ask.send")), stop = el("button", { type: "button", hidden: true }, t("ask.stop"));
  const examples = el(".examples", [1, 2, 3].map((n) => el("button", { type: "button", onclick: () => ask(t(`ask.example_${n}`)) }, t(`ask.example_${n}`))));
  const paint = () => { list.replaceChildren(...talk.flatMap((i) => [el(".q", i.question), i.card])); examples.hidden = !m.sample || !m.recorded; };
  async function ask(question) {
    const item = { question, sources: [], text: "", state: "running" }, control = new AbortController();
    answerCard(m, item); talk.push(item); paint(); item.card.scrollIntoView({ block: "center" });
    stop.onclick = () => control.abort(); send.disabled = true; stop.hidden = false;
    await runAnswer(`/api/macros/${m.id}/ask`, { question: question.replace(/\s*[（(][^（）()]*[）)]$/, "") }, item, control);
    send.disabled = false; stop.hidden = true;
  }
  const form = el("form.composer", { onsubmit: (e) => { e.preventDefault(); const q = input.value.trim(); if (q && !send.disabled) { input.value = ""; ask(q); } } }, input, stop, send);
  input.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); } });
  paint();
  return el("section.panel", el("h2", t("ask.title")), el(".stack", { style: "gap:14px" }, list, examples, form));
}

// ---------------------------------------------------------------- code and explanation, line by line
function vbaLine(text) {        // the note of the author in another colour
  let inside = false;
  for (let i = 0; i < text.length; i++) { if (text[i] === '"') inside = !inside; else if (text[i] === "'" && !inside) return [text.slice(0, i), el("span.c", text.slice(i))]; }
  return [text];
}
function codeTab(m, module, line, side = "explain") {
  let shown = m.modules.find((x) => x.name === module) || m.modules.find((x) => m.entries.some((e) => e.module === x.name)) || m.modules[0], view = side;
  const mark = Number(line) || 0, box = el(".code"), run = m.runs.find((r) => r.covered);
  const draw = () => {
    const steps = new Map(), python = new Map(), rules = new Set(), risks = new Map(), missed = new Set((run?.missed || []).filter((x) => x.module === shown.name).map((x) => x.line));
    for (const p of m.procs) if (p.module === shown.name) { p.steps.forEach((s) => steps.set(s.line, [...(steps.get(s.line) || []), s])); }
    let waiting = [], last = 0;
    for (const p of m.python) {        // lines without a number belong to the next one, at the start of a function to its first line
      if (!p.at && last && p.text.trim() && !/^\s*("""|#|el(se|if)\b)/.test(p.text)) { python.get(last).push(p.text); continue; }
      if (!p.at) { if (p.text.trim() && !p.text.trim().startsWith('"""') && !/^(from|if __name__|\s*main\(|#|MacroRescue|app\.region|The number after)/.test(p.text)) waiting.push(p.text); continue; }
      if (p.at[0] !== shown.name) { waiting = []; continue; }
      python.set(p.at[1], [...(python.get(p.at[1]) || []), ...waiting, p.text.replace(/ {2}# \d+$/, "")]); waiting = []; last = p.text.startsWith("def ") ? p.at[1] : 0;
    }
    m.rules.forEach((r) => r.lines.forEach((x) => x.module === shown.name && rules.add(x.line))); m.risks.forEach((r) => r.module === shown.name && r.level !== "low" && r.lines.forEach((x) => risks.set(x, risks.get(x) === "high" ? "high" : r.level)));
    const starts = new Set(m.procs.filter((p) => p.module === shown.name).map((p) => p.line)), rows = [el(".h.n", t("code.line")), el(".h.v", t("code.vba")), el(".h.x", el(".seg", ["explain", "python"].map((k) => el("button", { type: "button", "aria-pressed": String(view === k), onclick: () => { view = k; draw(); box.querySelector(".h.x button[aria-pressed=true]").focus({ preventScroll: true }); } }, t(`code.${k}`)))))];
    shown.code.forEach((text, i) => {
      const n = i + 1, on = n === mark && module === shown.name ? ".on" : starts.has(n) ? ".proc" : "", gutter = `${rules.has(n) ? ".m-rule" : ""}${risks.has(n) ? (risks.get(n) === "high" ? ".m-high" : ".m-risk") : ""}${missed.has(n) ? ".m-missed" : ""}`;
      rows.push(el(`.n${gutter}${on}`, { "data-line": n, title: missed.has(n) ? t("code.legend_missed") : null }, n), el(`.v${on}`, vbaLine(text)), el(`.x${on}`, view === "python" ? (python.get(n) || []).map((x) => el(".py", x)) : (steps.get(n) || []).map((s) => el(`p.${s.kind}`, { style: `padding-left:${s.depth * 1.3}em` }, s.text))));
    });
    box.replaceChildren(...rows);
  };
  draw();
  if (mark) setTimeout(() => box.querySelector(`[data-line="${mark}"]`)?.scrollIntoView({ block: "center" }), 60);
  const read = el("button", { type: "button", onclick: act(async (e) => { const b = e.target, r = await post(`/api/macros/${m.id}/read`, { read: b.getAttribute("aria-pressed") !== "true" }); b.setAttribute("aria-pressed", String(r.read)); toast(t(r.read ? "code.read_on" : "code.read_off", { n: num(r.minutes) })); }) }, t("code.read"));
  const unknown = m.problems.filter((p) => p.kind !== "outside").length + m.problems.filter((p) => p.kind === "outside").length;
  return el(".stack", { style: "gap:14px" }, el("section.panel", el(".row.between", el(".row", m.modules.length > 1 && el("label.row.small", { style: "gap:8px" }, t("code.module"), el("select", { onchange: (e) => { shown = m.modules.find((x) => x.name === e.target.value); draw(); } }, m.modules.map((x) => el("option", { value: x.name, selected: x === shown }, x.name)))), el("span.small.muted", t("code.how"))), el(".row", read, m.entries.map((e) => el("a.button", { href: `/api/macros/${m.id}/python.zip?entry=${encodeURIComponent(e.name)}&lang=${lang}`, download: "" }, t("code.download"), m.entries.length > 1 && `${t("common.colon")}${e.name}`)))),
    el("p.small", { style: "margin-top:10px" }, unknown ? el("b", t("code.not_converted", { n: num(unknown) })) : t("code.all_converted", { n: num(m.statements) })),
    unknown > 0 && el("details", { style: "margin-top:6px" }, el("summary.small", t("sum.tile_python")), el("ul.small", m.problems.map((p) => el("li", lineLink(m, p.module, p.line), " ", p.what)))),
    el(".legend", { style: "margin-top:10px" }, el("span", el("i.r1"), t("code.legend_rule")), el("span", el("i.r2"), t("code.legend_risk")), run && el("span", el("i.r3"), t("code.legend_missed")))), el("section.panel", { style: "padding:0" }, box));
}

// ---------------------------------------------------------------- rules and risks
function rulesTab(m) {
  const progress = el("p.small.muted"), paint = () => { progress.textContent = t("rules.progress", { all: num(m.rules.length), n: num(m.rules.filter((r) => r.state).length) }); };
  const card = (r) => {
    const memo = el("input", { type: "text", value: r.memo, maxLength: 500, placeholder: t("rules.memo"), "aria-label": t("rules.memo") }), box = el(`article.rule.${r.state || "none"}`);
    let last = Promise.resolve();          // one after the other: a note typed right after a click must not undo the click
    const store = act(async (state = r.state) => { r.state = state; r.memo = memo.value; const rule = { key: r.key, state, memo: r.memo }; last = last.catch(() => {}).then(() => change(m, { rule })); saving = Promise.allSettled([saving, last]); await last; box.className = `rule ${state || "none"}`; seg.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.state === state))); paint(); });
    const seg = el(".seg", ["valid", "old", "ask"].map((s) => el("button", { type: "button", "data-state": s, "aria-pressed": String(r.state === s), onclick: () => store(r.state === s ? "" : s) }, t(`rules.state_${s}`))));
    memo.addEventListener("change", () => store());
    box.append(el("div", el(".row", { style: "gap:8px" }, el("span.tag", t(`rules.kind_${r.kind}`)), el("span.small", comma(r.lines.slice(0, 6).map((x) => t("cmp.by_line", { module: x.module, line: x.line }))).length < 60 ? r.lines.slice(0, 6).map((x, i) => [i > 0 && " ", lineLink(m, x.module, x.line, t("cmp.by_line", { module: x.module, line: x.line }))]) : lineLink(m, r.module, r.line, t("cmp.by_line", { module: r.module, line: r.line })))),
      el("p.text", { style: "margin-top:6px" }, r.text), r.then.length > 0 && el("ul", r.then.map((x) => el("li", x))), r.who && el("p.small", { style: "margin-top:6px" }, r.who), el("p.small", { style: "margin-top:6px" }, r.comment ? t("rules.author", { text: r.comment }) : el("span.muted", `${t("rules.reason")}${t("common.colon")}${t("rules.no_reason")}`))), el(".judge", seg, memo));
    return box;
  };
  paint();
  return el(".stack", { style: "gap:12px" }, el("p", { style: "max-width:52em" }, t("rules.lead")), m.rules.length ? [progress, m.rules.map(card)] : el("p.empty", t("rules.none")));
}
function risksTab(m) {
  return el(".stack", { style: "gap:12px" }, el("p", t("risks.lead")), m.risks.length ? m.risks.map((r) => el(`article.risk.${r.level}`, el(".row", { style: "gap:8px" }, el(`span.tag.${{ high: "bad", mid: "warn" }[r.level] || "plain"}`, t(`risks.${r.level}`)), el("span.small", r.lines.slice(0, 8).map((n, i) => [i > 0 && " ", lineLink(m, r.module, n, i ? String(n) : t("cmp.by_line", { module: r.module, line: n }))]), r.lines.length > 8 && " …")), el("p", el("b", r.text)), el("p.small", r.todo))) : el("p.empty", t("risks.none")));
}

// ---------------------------------------------------------------- old against new
function compareTab(m, runId) {
  const out = el(".stack", { style: "gap:16px;scroll-margin-top:84px" }), past = el("div"), show = (r) => { out.replaceChildren(resultView(m, r)); past.replaceChildren(...[m.runs.length > 1 && el("details", { open: past.firstChild?.open }, el("summary.small", t("cmp.history")), el("ul.small", m.runs.map((x) => el("li", el("a", { href: go(m, "compare", x.id) }, when(x.at)), " ", x.entry, " ", stateTag(x.compare ? (x.compare.same ? "same" : "differ") : x.status === "ok" ? "ran" : "stopped")))))].filter(Boolean)); };
  const entry = el("select", { "aria-label": t("cmp.entry") }, m.entries.map((e) => el("option", { value: e.name }, e.name))), form = el("form.stack", { style: "gap:16px" });
  const radio = (name, value, label, help, extra) => el("div", el("label.check", el("input", { type: "radio", name, value }), el("span", label, help && el(".help", help))), extra);
  const file = (label) => el("input", { type: "file", accept: ".xlsx,.xlsm", "aria-label": label });
  const files = { old: file(t("cmp.old_file")), new: file(t("cmp.new_file")), before: file(t("cmp.before")) };
  const date = el("input", { type: "date", value: m.recorded ? info.sample_day : new Date().toLocaleDateString("sv-SE"), "aria-label": t("cmp.day") });
  const button = el("button.primary", { type: "submit" }, t("cmp.run"));
  const picked = (name) => form.querySelector(`input[name="${name}"]:checked`)?.value;
  for (const k of ["old", "new"]) files[k].addEventListener("change", () => { form.querySelector(`input[name="${k}"][value="file"]`).checked = true; if (k === "old" && files.old.files[0]) date.value = new Date(files.old.files[0].lastModified).toLocaleDateString("sv-SE"); refresh(); });
  const refresh = () => { button.textContent = t(picked("old") === "none" ? "cmp.run_only" : "cmp.run"); };
  const draw = () => {
    const e = m.entries.find((x) => x.name === entry.value), blocked = e.outside, unsure = !blocked && e.why.length > 0;
    const answers = e.prompts.map((q) => q.kind === "yesno" ? el("select", { "aria-label": q.text }, el("option", { value: "yes" }, t("cmp.yes")), el("option", { value: "no" }, t("cmp.no"))) : el("input", { type: "text", value: q.default, "aria-label": q.text }));
    form.replaceChildren(...[
      m.entries.length > 1 && el("label.field", el("span", t("cmp.entry")), entry),
      blocked && el(".note.warn", el("b", t("cmp.outside")), el("p", t("cmp.outside_text")), el("ul", e.why.filter((w) => w.kind === "outside" && !w.member).map((w) => el("li", lineLink(m, w.module, w.line, t("cmp.by_line", { module: w.module, line: w.line })), " ", w.what)))),
      unsure && el(".note.warn", t("cmp.unsure"), el("ul", e.why.map((w) => el("li", lineLink(m, w.module, w.line, t("cmp.by_line", { module: w.module, line: w.line })), " ", w.what)))),
      el(".both", el("fieldset.choice", el("legend", t("cmp.old")), m.recorded && radio("old", "recorded", t("cmp.old_recorded"), t("cmp.old_recorded_help")), radio("old", "file", t("cmp.old_file"), t("cmp.old_file_help"), files.old), info.excel && !e.why.length && radio("old", "excel", t("cmp.old_excel"), t("cmp.old_excel_help")), !blocked && radio("old", "none", t("cmp.old_none"))),
        el("fieldset.choice", el("legend", t("cmp.new")), !blocked && radio("new", "python", t("cmp.new_python")), radio("new", "file", t("cmp.new_file"), null, files.new), m.recorded && radio("new", "rewritten", t("cmp.new_rewritten"), t("cmp.new_rewritten_help")))),
      e.prompts.length > 0 && !blocked && el("fieldset", el("legend", t("cmp.answers")), el("p.small.muted", t("cmp.answers_help")), e.prompts.map((q, i) => el("label.field", el("span", q.text), answers[i]))),
      el("details", { open: !m.workbook }, el("summary", t("cmp.more")), el(".both", { style: "margin-top:10px" }, el("label.field", el("span", t("cmp.day")), date, el("span.small.muted", t("cmp.day_help"))), el("label.field", el("span", t("cmp.before")), files.before, el("span.small.muted", t(m.workbook ? "cmp.before_help" : "cmp.before_need"))))),
      el(".row", button)].flat().filter(Boolean));
    form.querySelectorAll("fieldset.choice").forEach((f) => { f.querySelector("input").checked = true; });
    form.onchange = refresh; refresh();
    form.onsubmit = act(async (ev) => {
      ev.preventDefault();
      const body = new FormData();
      Object.entries({ entry: entry.value, old: picked("old"), new: picked("new"), day: date.value, answers: JSON.stringify(answers.map((a) => a.value)) }).forEach(([k, v]) => body.append(k, v));
      if (picked("old") === "file" && files.old.files[0]) body.append("old_file", files.old.files[0]);
      if (picked("new") === "file" && files.new.files[0]) body.append("new_file", files.new.files[0]);
      if (files.before.files[0]) body.append("before_file", files.before.files[0]);
      button.disabled = true; button.textContent = t("cmp.running");
      try { const r = await api(`/api/macros/${m.id}/runs`, { method: "POST", form: body }); m.runs.unshift(r); show(r); out.scrollIntoView({ block: "start", behavior: "smooth" }); } finally { button.disabled = false; refresh(); }
    });
  };
  entry.addEventListener("change", draw);
  if (m.entries.length) draw();
  const first = m.runs.find((r) => r.id === Number(runId)) || m.runs[0];
  if (first) show(first);
  return el(".stack", { style: "gap:16px" }, el("p", { style: "max-width:52em" }, t("cmp.lead")), m.entries.length > 0 && el("section.panel", form), out, past);
}
function resultView(m, r) {
  const c = r.compare, text = (module, n) => m.modules.find((x) => x.name === module)?.code[n - 1]?.trim() || "", says = (module, n) => m.procs.filter((p) => p.module === module).flatMap((p) => p.steps).filter((s) => s.line === n).map((s) => s.text);
  const parts = [];
  if (r.status !== "ok") {
    const at = r.error?.at;
    parts.push(el(".verdict.warn", el("b", r.status.startsWith("old_") ? t(r.status === "old_stopped" ? "cmp.old_stopped" : "cmp.old_failed", { text: r.error?.text || "" }) : r.status === "timeout" ? t("cmp.timeout") : t("cmp.stopped")), !r.status.startsWith("old_") && r.error?.text && el("p", r.error.text),
      at && el("p", lineLink(m, at[0], at[1], t("cmp.stopped_at", { module: at[0], line: at[1] })), " ", el("span.codeline", { style: "margin-top:6px" }, text(at[0], at[1]))), r.status === "stopped" && el("p", t("cmp.stopped_same")), r.status === "bug" && el("p", t("cmp.bug"))));
  } else if (!c) parts.push(el(".verdict.ok", el("b", t("cmp.done_only"))));
  else if (c.same) parts.push(el(`.verdict.${c.changed ? "ok" : "warn"}`, el("b", c.changed ? t("cmp.same", { changed: num(c.changed) }) : t("cmp.nothing_changed")), el("p", t("cmp.same_sub", { cells: num(c.cells) }))));
  else parts.push(el(".verdict.bad", el("b", c.differ ? t("cmp.differ", { n: num(c.differ) }) : t("cmp.sheets_differ", { old: comma(c.only_old) || "–", new: comma(c.only_new) || "–" })), el("p", t("cmp.differ_sub", { cells: num(c.cells) }))));
  if (c && c.differ && (c.only_old.length || c.only_new.length || !c.order)) parts.push(el(".note.warn", t("cmp.sheets_differ", { old: comma(c.only_old) || "–", new: comma(c.only_new) || "–" })));
  if (c?.differ) {
    const by = new Map();
    for (const d of c.diffs) { const k = d.at && d.at[1] ? d.at.join(":") : ""; by.set(k, [...(by.get(k) || []), d]); }
    const behind = (k) => (r.behind?.[k] || []).map((key) => m.rules.find((x) => x.key === key)).filter(Boolean);
    parts.push(el("section.panel", el(".stack", { style: "gap:12px" }, [...by].sort(([, a], [, b]) => (a[0].at?.[1] || 1e6) - (b[0].at?.[1] || 1e6)).map(([k, list]) => el(".cause", k ? [el("b", lineLink(m, list[0].at[0], list[0].at[1], t("cmp.by_line", { module: list[0].at[0], line: list[0].at[1] }))), el("code", text(...list[0].at)), says(...list[0].at).slice(0, 1).map((x) => el("p.small", x))] : el("b", t("cmp.not_written")),
      el(".cells", list.slice(0, 12).map((d) => el("span", `${d.sheet} ${d.cell}\u2002`, el("del", d.old || "–"), " → ", el("ins", d.new || "–"))), list.length > 12 && el("span", t("cmp.more_cells", { n: num(list.length - 12) }))),
      behind(k).length > 0 && el(".behind", el("p.small.muted", t("cmp.behind")), el("ul", behind(k).map((x) => el("li", lineLink(m, x.module, x.line, t("cmp.by_line", { module: x.module, line: x.line })), " ", x.text, x.then.length > 0 && ` → ${x.then.join(" / ")}`)))))))));
    parts.push(gridPanel(m, r));
  }
  if (r.missed?.length) parts.push(el("section.panel", el("h2", t("cmp.missed_title")), el("p", { style: "margin-bottom:10px" }, t("cmp.missed_text")), el(".stack", { style: "gap:8px" }, r.missed.slice(0, 30).map((x) => el("div", lineLink(m, x.module, x.line, t("cmp.by_line", { module: x.module, line: x.line })), " ", x.part && el("span.small.muted", t("cmp.missed_part")), el("span.codeline", x.text)))),
    el("p.small.muted", { style: "margin-top:10px" }, `${t("cmp.covered")}${t("common.colon")}${t("cmp.covered_text", { passed: num(r.covered.passed), all: num(r.covered.all) })}`)));
  const messages = (r.messages || []).filter((x) => x.text);
  if (messages.length) parts.push(el("section.panel", el("h2", t("cmp.messages")), messages.slice(0, 8).map((x) => el("p", x.text))));
  if (c?.looks) parts.push(el(".note.small", t("cmp.looks", { n: num(c.looks) })));
  if (r.status === "ok") parts.push(el(".row", r.old !== "none" && el("a.button", { href: `/api/macros/${m.id}/runs/${r.id}/old.xlsx`, download: "" }, t("cmp.get_old")), el("a.button", { href: `/api/macros/${m.id}/runs/${r.id}/new.xlsx`, download: "" }, t("cmp.get_new")), el("span.small.muted", `${when(r.at)}\u2002·\u2002${t("cmp.old")}${t("common.colon")}${t(`cmp.old_${r.old}`)}\u2002·\u2002${t("cmp.new")}${t("common.colon")}${t(`cmp.new_${r.new}`)}\u2002·\u2002${t("cmp.day")}${t("common.colon")}${day(r.day)}`)));
  return el(".stack", { style: "gap:16px" }, parts);
}
function gridPanel(m, r) {
  const names = [...new Set(r.compare.diffs.map((d) => d.sheet))], box = el(".scroll.grid"), letters = (n) => { let s = ""; while (n) { s = String.fromCharCode(65 + (n - 1) % 26) + s; n = Math.floor((n - 1) / 26); } return s; };
  const draw = act(async (sheet) => {
    const diffs = r.compare.diffs.filter((d) => d.sheet === sheet), at = new Map(diffs.map((d) => [d.cell, d])), top = Math.min(...diffs.map((d) => Number(d.cell.match(/\d+/)[0]))), first = top > 40 ? top - 5 : 1;
    const { rows } = await api(`/api/macros/${m.id}/runs/${r.id}/cells?which=new&sheet=${encodeURIComponent(sheet)}&first=${first}`);
    while (rows.length && rows.at(-1).every((v) => !v)) rows.pop();
    const width = Math.max(1, ...rows.map((x) => x.reduce((a, v, i) => v || at.has(`${letters(i + 1)}${first}`) ? i + 1 : a, 0)));
    box.replaceChildren(el("table", el("thead", el("tr", el("th"), Array.from({ length: width }, (_, i) => el("th", letters(i + 1))))), el("tbody", rows.map((x, j) => el("tr", el("th", first + j), Array.from({ length: width }, (_, i) => { const d = at.get(`${letters(i + 1)}${first + j}`); return d ? el("td.diff", el("del", d.old || "–"), " → ", el("b", d.new || "–")) : el("td", x[i]); }))))));
  });
  draw(names[0]);
  return el("section.panel", el(".row.between", { style: "margin-bottom:10px" }, el("h2", t("cmp.grid")), names.length > 1 && el("select", { "aria-label": t("cmp.grid"), onchange: (e) => draw(e.target.value) }, names.map((n) => el("option", n)))), el("p.small.muted", { style: "margin-bottom:8px" }, t("cmp.grid_help")), box);
}

// ---------------------------------------------------------------- handover document
async function handoverTab(m) {
  const left = el("div"), draw = async () => { const { open } = await api(`/api/macros/${m.id}/handover?lang=${lang}`); left.replaceChildren(open.length ? el("ul", open.map((x) => el("li", x))) : el("p", t("hand.open_none"))); };
  await draw();
  const fields = Object.fromEntries(["purpose", "owner", "when", "contact", "memo"].map((k) => [k, k === "purpose" || k === "memo" ? el("textarea", { rows: 3, maxLength: 3000 }, m.notes[k] || "") : el("input", { type: "text", maxLength: 200, value: m.notes[k] || "" })]));
  const keep = async () => { await change(m, { notes: Object.fromEntries(Object.entries(fields).map(([k, f]) => [k, f.value])) }); };
  return el(".stack", { style: "gap:16px" }, el("p", t("hand.lead")), el(".both", el("section.panel", el("h2", t("hand.notes")), el(".stack", Object.entries(fields).map(([k, f]) => el("label.field", el("span", t(`note.${k}`)), f)), el(".row", el("button", { type: "button", onclick: act(async () => { await keep(); toast(t("hand.saved")); await draw(); }) }, t("common.save"))))),
    el("section.panel", el("h2", t("hand.open")), left)),
    el(".row", el("button.primary", { type: "button", onclick: act(async () => { await keep(); const a = save(`/api/macros/${m.id}/handover.docx?lang=${lang}`); document.body.append(a); a.click(); a.remove(); }) }, t("hand.get"))));
}

async function settingsExtra() {
  const list = await api("/api/macros");
  return el("section.panel", el("h2", t("sample.title")), el("p.small.muted", { style: "margin-bottom:10px" }, t("sample.long")), el(".row", list.some((m) => m.sample) && el("button", { type: "button", onclick: act(async () => { await api("/api/samples", { method: "DELETE" }); reload(); }) }, t("sample.remove")), el("button.quiet", { type: "button", onclick: act(async () => { await post("/api/samples"); toast(t("common.saved")); reload(); }) }, t("sample.restore"))));
}

startApp({ name: "MacroRescue", home: "macros", under: { macro: "macros" }, settings: settingsExtra, menu: [[null, ["macros", "models", "savings", "audit", "settings"]]], pages: (i) => { info = i; return { macros: macrosPage, macro: macroPage }; } });
