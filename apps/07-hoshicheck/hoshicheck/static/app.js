import { act, api, confirmBox, day, dialog, el, errorText, fill, inTurn, lang, lines, num, onDate, poll, report, t, toast, when, whenCalm } from "/ui/core.js";
import { confirmSend, levelTag } from "/ui/ai.js";
import { answerParts, follow, routeLine } from "/ui/answer.js";
import { reload, startApp } from "/ui/shell.js";

let info, projects = [], forms = [], pid = 0, fid = 0, filter = "all";
const VIEWS = ["complete", "exact", "timely", "consistent"], GROUPS = ["ready", "look", "none"], STATES = ["yes", "partly", "no", "out"];
const comma = (list) => list.join(t("common.comma"));
const pick = (x) => typeof x === "string" ? x : x?.[lang] || x?.en || "";
const base = () => `/api/projects/${pid}`, form = () => `/api/forms/${fid}`;
const put = (path, body) => api(path, { method: "PUT", body });
const post = (path, body = {}) => api(path, { method: "POST", body });
const project = () => projects.find((p) => p.id === pid), current = () => forms.find((f) => f.id === fid);
const named = (key) => t(key, { name: info.name });          // texts in which this program names itself
const itemUrl = (n) => `#question/${fid}-${n}`;
const formName = (f) => f.kind === "basics" ? t("form.basics") : f.customer || f.name;
const get = (path) => { const a = el("a", { href: path, download: "", hidden: true }); document.body.append(a); a.click(); a.remove(); };
const keep = (k, v) => { try { localStorage.setItem(`desk-${k}`, String(v)); } catch { /* private mode */ } };
const kept = (k) => { try { return Number(localStorage.getItem(`desk-${k}`)); } catch { return 0; } };

/** Codes from the server become sentences here, so that every language has its own. */
function why([code, params]) {
  const p = { ...params };
  if (p.items) p.items = comma(p.items.map((i) => t(`need.${i}`)));
  if (p.things) p.things = comma(p.things.map((x) => t(`things.${x}`)));
  if (p.names) p.names = comma(p.names);
  if (p.words) p.words = comma(p.words);
  if (p.what) p.what = t(`wants.${p.what}`);
  if (p.day) p.day = day(p.day);
  return t(`why.${code}`, p);
}
const foundTag = (s) => el(`span.tag.${{ met: "ok", partly: "warn", no: "bad", none: "none" }[s]}`, t(`found.${s}`));
const stateTag = (s) => el(`span.tag.${{ yes: "ok", partly: "warn", no: "bad", out: "plain" }[s]}`, t(`state.${s}`));

// ---------------------------------------------------------------- which company, which questionnaire
async function loadProjects() {
  projects = await api("/api/projects");
  pid = [pid, kept("project"), projects[0]?.id].find((x) => projects.some((p) => p.id === x)) || 0;
  await loadForms();
}
async function loadForms() {
  forms = pid ? (await api(`${base()}/forms`)).forms : [];
  const first = forms.find((f) => f.kind === "file" && !f.sent) || forms[0];
  fid = [fid, kept("form"), first?.id].find((x) => forms.some((f) => f.id === x)) || 0;
}
const choose = (id) => { pid = id; fid = 0; keep("project", id); };
const chooseForm = (id) => { fid = id; keep("form", id); drawBar(); };
async function newProject() {
  const name = el("input", { type: "text", maxLength: 80 });
  if (await dialog(t("project.new"), el(".stack", el("p", t("project.new_text")), el("label.field", el("span", t("project.name")), name)), [{ label: t("common.cancel"), value: false }, { label: t("common.save"), value: true, primary: true }])) {
    if (!name.value.trim()) return;
    choose((await post("/api/projects", { name: name.value })).id); await loadProjects(); drawBar(); location.hash = "#papers"; reload();
  }
}
async function editProject() {
  const p = project(), name = el("input", { type: "text", value: p.name, maxLength: 80 }), on = el("input", { type: "date", value: p.base });
  const done = await dialog(t("project.edit"), el(".stack", el("label.field", el("span", t("project.name")), name), el("label.field", el("span", t("project.day")), on), el("p.small.muted", t("project.day_help"))),
    [{ label: t("common.delete"), value: "delete", danger: true }, { label: t("common.cancel"), value: false }, { label: t("common.save"), value: true, primary: true }]);
  if (done === "delete") { if (await confirmBox(t("project.delete_title"), t("project.delete_text", { name: p.name }), t("common.delete"))) { await api(base(), { method: "DELETE" }); choose(0); } } else if (done) await put(base(), { name: name.value, base: on.value });
  if (done) { await loadProjects(); drawBar(); reload(); }
}
const bar = el(".bar");
function drawBar() {
  const p = project(), select = (label, list, value, name, change) => el(".pick", el("b", label), el("select", { "aria-label": label, onchange: act(change) }, list.map((x) => el("option", { value: x.id, selected: x.id === value }, name(x)))));
  bar.replaceChildren(...[projects.length > 0 && select(t("project.label"), projects, pid, (x) => x.name, async (e) => { choose(Number(e.target.value)); await loadForms(); drawBar(); location.hash = "#forms"; reload(); }), p?.sample && el("span.tag.warn", t("sample.tag")),
    p && el("button.quiet", { type: "button", onclick: act(editProject) }, t("project.edit")), el("button.quiet", { type: "button", onclick: act(newProject) }, t("project.new")),
    forms.length > 0 && select(t("form.label"), forms, fid, formName, (e) => { chooseForm(Number(e.target.value)); location.hash = "#questions"; reload(); })].filter(Boolean));
}
const nobody = () => el(".stack", el("p.lead", named("home.lead")), el("button.primary", { type: "button", style: "justify-self:start", onclick: act(newProject) }, t("project.new")));

// ---------------------------------------------------------------- all questionnaires
/** The three numbers that a busy person wants to see first. */
const tiles = (c, click) => el(".tiles", GROUPS.map((g) => el(`${click ? "button" : "div"}.tile.${g}`, click ? { type: "button", "data-g": g, onclick: () => click(g) } : {}, el("b", num(c[g])), el("span", t(`group.${g}`)), el("span.small.muted", t(`group.${g}_text`)))),
  el(`${click ? "button" : "div"}.tile.done`, click ? { type: "button", "data-g": "done", onclick: () => click("done") } : {}, el("b", t("home.of", { n: num(c.done), all: num(c.all) })), el("span", t("group.done")), el("span.small.muted", t("group.done_text"))));
const meter = (c) => el(".meter", { "aria-hidden": "true" }, ["done", ...GROUPS].map((g) => c[g] ? el(`i.${g}`, { style: `width:${c[g] / (c.all || 1) * 100}%` }) : null));
async function formsPage() {
  if (!pid) return nobody();
  const got = await api(`${base()}/forms`);
  forms = got.forms; drawBar();
  const file = el("input", { type: "file", accept: info.form_types.join(","), hidden: true });
  const upload = act(async (f) => { if (!f) return; const body = new FormData(); body.append("file", f); const r = await api(`${base()}/forms`, { method: "POST", form: body }); await loadForms(); chooseForm(r.id); toast(t("form.added", { n: num(r.questions) })); location.hash = r.questions ? "#questions" : "#columns"; });
  file.addEventListener("change", () => upload(file.files[0]));
  const drop = el("section.panel.drop", { ondragover: (e) => { e.preventDefault(); drop.classList.add("on"); }, ondragleave: () => drop.classList.remove("on"), ondrop: (e) => { e.preventDefault(); drop.classList.remove("on"); upload(e.dataTransfer.files[0]); } }, file, el("button.primary", { type: "button", onclick: () => file.click() }, t("form.add")), el("p.small.muted", { style: "margin-top:10px" }, t("form.drop")));
  const card = (f) => el("a.formcard", { href: "#questions", "data-form": f.id, onclick: () => chooseForm(f.id) }, el(".row.between", el("b", formName(f)), el("span.small.muted", f.sent ? t("form.sent_on", { day: when(f.sent) }) : f.due ? t("form.due_on", { day: day(f.due) }) : "")),
    f.kind === "file" && f.customer && el("span.small.muted", f.name), f.kind === "basics" && el("span.small.muted", t("form.basics_text", { n: num(f.count.all) })), meter(f.count),
    el("span.small", comma([t("home.of_answered", { n: num(f.count.done), all: num(f.count.all) }), ...GROUPS.filter((g) => f.count[g]).map((g) => `${t(`group.${g}`)} ${num(f.count[g])}`)])));
  const open = forms.filter((f) => f.kind === "file" && !f.sent), sent = forms.filter((f) => f.kind === "file" && f.sent), basics = forms.filter((f) => f.kind === "basics");
  return el(".stack", { style: "gap:18px" }, el("p.lead", { style: "margin:0" }, named("home.lead")), !got.papers && el(".note.warn", t("home.no_papers"), " ", el("a", { href: "#papers" }, t("nav.papers"))), drop,
    el("section.stack", { style: "gap:10px" }, el("h2", t("form.open")), open.length ? open.map(card) : el("p.empty", t("form.none"))),
    sent.length > 0 && el("section.stack", { style: "gap:10px" }, el("h2", t("form.sent")), el("p.small.muted", t("form.sent_text")), sent.map(card)),
    el("section.stack", { style: "gap:10px" }, el("h2", t("form.check")), basics.map(card)), el("p.small.muted", named("legal.short")));
}

// ---------------------------------------------------------------- the questions of one of them
async function questionsPage(arg) {
  if (arg && Number(arg) !== fid) { fid = Number(arg); keep("form", fid); drawBar(); }
  if (!fid) return formsPage();
  const f = await api(form()), group = (x) => x.state ? "done" : x.group, chosen = new Set(), list = el(".stack", { style: "gap:10px" });
  const all = { all: f.items, ...Object.fromEntries([...GROUPS, "done"].map((g) => [g, f.items.filter((x) => group(x) === g)])) };
  const seg = el(".seg", Object.keys(all).map((k) => el("button", { type: "button", "data-f": k, onclick: () => { filter = k; draw(); } }, `${t(k === "all" ? "home.filter_all" : `group.${k}`)} ${num(all[k].length)}`)));
  const button = el("button.primary", { type: "button", onclick: act(async () => { const r = await post(`${form()}/confirm`, { items: [...chosen] }); toast(t("home.confirmed", { n: num(r.confirmed) })); await loadForms(); reload(); }) });
  const bulk = el(".note.bulk", el("p", t("home.bulk_text")), el(".row", el("button", { type: "button", onclick: () => { const mine = all.ready.map((x) => x.n), every = mine.every((n) => chosen.has(n)); mine.forEach((n) => every ? chosen.delete(n) : chosen.add(n)); draw(); } }, t("home.bulk_all")), button));
  const line = (x) => el(".line", { "data-n": x.n }, filter === "ready" ? el("input", { type: "checkbox", checked: chosen.has(x.n), "aria-label": t("home.choose", { no: x.no || x.n + 1 }), onchange: (e) => { e.target.checked ? chosen.add(x.n) : chosen.delete(x.n); count(); } }) : el("span"),
    el("a.lineto", { href: itemUrl(x.n) }, el("span.no", x.no || num(x.n + 1)), el("span", el("span.t", pick(x.text)), filter === "ready" ? el("span.why", x.short) : x.status !== "met" && !x.state && x.why.length > 0 && el("span.why", comma(x.why.slice(0, 3).map(why)))),
      el("span.tags", x.read && !x.state && el("span.tag", t("home.ai_read")), x.before && !x.state && el(`span.tag${x.stale ? ".warn" : ""}`, t(x.stale ? "home.before_stale" : "home.before")), x.state ? stateTag(x.state) : foundTag(x.status))));
  const count = () => { button.disabled = !chosen.size; button.textContent = t("home.confirm_n", { n: num(chosen.size) }); };
  const draw = () => {
    if (!all[filter]) filter = "all";
    seg.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.f === filter)));
    bulk.hidden = filter !== "ready" || !all.ready.length; count();
    const sections = [...new Set(all[filter].map((x) => pick(x.section)))];
    list.replaceChildren(...(all[filter].length ? sections.map((s) => el("section.req", s && el("h3", s), all[filter].filter((x) => pick(x.section) === s).map(line))) : [el("p.empty", t("home.nothing"))]));
  };
  draw();
  const reading = el("div");
  return el(".stack", { style: "gap:18px" }, !f.papers && el(".note.warn", t("home.no_papers"), " ", el("a", { href: "#papers" }, t("nav.papers"))),
    el(".row.between", el("p.lead", { style: "margin:0" }, f.kind === "basics" ? t("form.basics_lead") : t("form.lead", { customer: f.customer || f.name, n: num(f.items.length) })), f.kind === "file" && el(".row", el("button.quiet", { type: "button", onclick: act(() => editForm(f)) }, t("form.edit")), el("a", { href: "#columns" }, t("form.columns")))),
    tiles(f.count, (g) => { filter = g; draw(); list.scrollIntoView({ block: "nearest" }); }), f.papers > 0 && el("section.panel", el(".row.between", el("p.small.muted", { style: "flex:1;min-width:260px" }, t("home.read_text")), readOpen(reading)), reading), seg, bulk, list, f.kind === "basics" ? sourcesNote() : el("p.small.muted", named("legal.short")));
}
async function editForm(f) {
  const customer = el("input", { type: "text", maxLength: 120, value: f.customer }), due = el("input", { type: "date", value: f.due });
  const done = await dialog(t("form.edit"), el(".stack", el("label.field", el("span", t("form.customer")), customer), el("label.field", el("span", t("form.due")), due)), [{ label: t("common.delete"), value: "delete", danger: true }, { label: t("common.cancel"), value: false }, { label: t("common.save"), value: true, primary: true }]);
  if (done === "delete") { if (!await confirmBox(t("form.delete_title"), t("form.delete_text", { name: f.name }), t("common.delete"))) return; await api(form(), { method: "DELETE" }); fid = 0; await loadForms(); drawBar(); location.hash = "#forms"; } else if (done) { await put(form(), { customer: customer.value, due: due.value }); await loadForms(); drawBar(); reload(); }
}
const sourcesNote = () => { const { csf, ncsc } = info.sources; return el("section.small.muted.sources", el("p", named("legal.basics")), el("p", t("source.csf"), " ", csf.cite.replace(csf.url, ""), el("a", { href: csf.url, target: "_blank", rel: "noopener" }, csf.url), " ", csf.courtesy), el("p", t("source.ncsc", { title: ncsc.title, url: "" }), el("a", { href: ncsc.url, target: "_blank", rel: "noopener" }, ncsc.url))); };
function readOpen(box) {
  const button = el("button", { type: "button" }, t("home.read_open"));
  const show = (s) => {
    if (s.form !== fid || s.state === "idle") { box.replaceChildren(); return; }
    const text = { running: () => t("home.reading", { done: num(s.done), total: num(s.total), found: num(s.found) }), done: () => t("home.read_done", { found: num(s.found) }), stopped: () => t("home.read_stopped", { done: num(s.done), total: num(s.total) }), error: () => errorText(s.error.code, s.error.params) }[s.state]();
    box.replaceChildren(el(".note", { style: "margin-top:14px" }, el(".row.between", el("span", text), s.state === "running" && el("button", { type: "button", onclick: act(async () => { await api("/api/reading", { method: "DELETE" }); }) }, t("home.stop"))), s.state === "running" && el("progress", { max: s.total || 1, value: s.done, style: "margin-top:8px" })));
  };
  const watch = () => poll(box, 2500, async () => { const s = await api("/api/reading"); show(s); });
  button.onclick = act(async () => { show(await post(`${form()}/read`, { lang })); watch(); });
  api("/api/reading").then((s) => { show(s); if (s.state === "running") watch(); }).catch(report);
  return button;
}

/** Which column holds the questions, and where do the answers go? Found by the program, corrected by a person. */
async function columnsPage() {
  if (!current() || current().kind !== "file") return formsPage();
  const x = await api(`${form()}/layout`), rows = x.sheets.map((s) => {
    const use = el("input", { type: "checkbox", checked: Boolean(s.layout) }), side = (key, none) => el("select", none ? { "data-k": key } : { "data-k": key }, none && el("option", { value: -1 }, t("columns.none")), s.columns.map((c) => el("option", { value: c.index, selected: s.layout?.[key] === c.index }, `${c.letter}${c.head ? ` · ${c.head}` : ""}`)));
    const f = { question: side("question"), answer: side("answer"), comment: side("comment", true), first: el("input", { type: "number", min: 1, max: s.rows, value: (s.layout?.first ?? 1) + 1 }), last: el("input", { type: "number", min: 1, max: s.rows, value: (s.layout?.last ?? s.rows - 1) + 1 }) };
    return { s, use, f, node: el("section.panel", el("label.row", use, el("b", s.name || t("columns.file"))), el(".cells", Object.entries(f).map(([k, field]) => el("label.field", el("span", t(k === "first" ? "columns.first_row" : `columns.${k}`)), field)))) };
  });
  const save = act(async () => { const layout = Object.fromEntries(rows.map(({ s, use, f }) => [s.name, use.checked ? { question: Number(f.question.value), answer: Number(f.answer.value), comment: Number(f.comment.value), first: Number(f.first.value) - 1, last: Number(f.last.value) - 1 } : null])); const r = await put(form(), { layout }); toast(t("form.added", { n: num(r.questions) })); await loadForms(); reload(); });
  return el(".stack", { style: "gap:16px" }, el("a.small", { href: "#questions" }, t("check.back")), el("p.lead", { style: "margin:0" }, t("columns.lead", { n: num(x.found) })),
    x.first.length > 0 && el("section.panel", el("h2", t("columns.first")), x.first.map((q) => el("p", { style: "margin-top:8px" }, el("b", `${q.no} `), q.text, el("span.small.muted", { style: "display:block" }, t("columns.goes_to", { at: q.at, answer: q.answer, comment: q.comment || "–" }))))), rows.map((r) => r.node), el(".row", el("button.primary", { type: "button", onclick: save }, t("columns.save"))));
}

// ---------------------------------------------------------------- one question
async function questionPage(arg) {
  const [f, n] = (arg || "").split("-").map(Number);
  if (f !== fid) { fid = f; keep("form", fid); drawBar(); }
  const c = await api(`${form()}/items/${n}`), a = c.answer, url = `${form()}/items/${n}`;
  const save = async (body) => { Object.assign(a, await put(url, body)); };
  const text = el("textarea", { rows: 5, maxLength: 6000 }, a.text || c.draft.text);
  const move = el(".row", n > 0 && el("a", { href: itemUrl(n - 1) }, `← ${t("check.before")}`), n + 1 < c.all && el("a", { href: itemUrl(n + 1) }, `${t("check.after")} →`), c.next_open >= 0 && el("a", { href: itemUrl(c.next_open) }, t("check.next_open")));
  return el(".stack", { style: "gap:16px" }, el(".row.between", el("a.small", { href: "#questions" }, t("check.back")), move),
    el("div", el("p.small.muted", comma([c.no, pick(c.section)].filter(Boolean))), el("h2.question", pick(c.text)), c.topic && el("p.small.muted", c.kind === "file" ? t("check.topic", { topic: pick(c.about.title) }) : pick(c.about.title))),
    el(".cols", el(".stack", { style: "gap:16px" }, foundPanel(c), aiPanel(c, url, text), aboutPanel(c)), el(".stack", { style: "gap:16px" }, answerPanel(c, a, save, text), beforePanel(c, text), templatePanel(c))));
}
function proof(e, kind = "") {
  if (e.source === "pc") return el(`.proof${e.ok < e.of ? ".against" : ""}`, el("blockquote", t("check.pcs", { ok: num(e.ok), of: num(e.of) })), e.ok < e.of && el("p.small", t("check.pcs_not", { names: e.quote })), el(".from", el("span.tag", t("kindof.pc"))));
  const need = e.need && e.need !== "concern" ? e.need.split(",").filter((x) => x && !["told", "said", "fact", "near"].includes(x)).map((x) => t(`need.${x}`)) : [];
  return el(`.proof${kind || (e.need === "concern" ? ".against" : "")}`, el("blockquote", e.quote || e.text), el(".from", el("a", { href: `#paper/${e.doc || e.doc_id}`, title: t("check.view_paper") }, e.name), e.label && e.label !== e.name && el("span", e.label), e.kind && el("span.tag", t(`kindof.${e.kind}`)), e.ai && el("span.tag", t("check.by_ai")), e.day && el("span", t("check.day", { day: day(e.day) })), need.length > 0 && el("span.muted", comma(need))));
}
/** Something was found and only has to be read: neither a gap nor a fault. */
const unsure = (f) => f.status === "partly" && f.why.every(([code]) => ["one_sign", "only_similar"].includes(code));
function foundPanel(c) {
  const f = c.found, against = (e) => e.need === "concern" || e.source === "pc" && e.ok < e.of, good = f.evidence.filter((e) => !against(e)), bad = f.evidence.filter(against);
  return el("section.panel", el("h2", t("check.found")), el(".stack", el(`.verdict.${f.status}`, t(`found.${unsure(f) ? "check" : f.status}_long`)),
    f.why.length > 0 && el("div", el("h3", t(unsure(f) ? "check.note" : "check.missing")), el("ul.miss", f.why.map((w) => el("li", why(w))))),
    bad.length > 0 && el(".stack", { style: "gap:8px" }, el("h3", t("check.concern")), bad.map((e) => proof(e))),
    good.length > 0 && el(".stack", { style: "gap:8px" }, el("h3", t("check.proof")), good.map((e) => proof(e))),
    !f.evidence.length && el("p.muted", t("check.nothing")),
    f.near.length > 0 && el("details", { open: f.status !== "met" }, el("summary.small", t("check.near")), el(".stack", { style: "gap:8px;margin-top:10px" }, f.near.map((e) => proof(e, ".near"))))));
}
function aiPanel(c, url, text) {
  const box = el(".stack"), button = el("button", { type: "button" }, t("check.ai")), word = el("button", { type: "button" }, t("check.word"));
  const show = (h) => box.replaceChildren(...[el("p", el("b", t(`check.ai_${h.answer}`))), h.missing.length > 0 && el("div", el("h3", t("check.ai_missing")), el("ul.miss", h.missing.map((x) => el("li", x)))), h.dropped > 0 && el("p.small.muted", t("check.ai_dropped", { n: num(h.dropped) })), h.model && el("p.small.muted", h.model)].filter(Boolean));
  if (c.answer.hint) show(c.answer.hint);
  const run = async (confirmed) => {
    for await (const e of lines(`${url}/read`, { lang, confirmed })) {
      if (e.type === "confirm") { if (await confirmSend(e)) await run(true); else box.replaceChildren(el(".note.warn", errorText("not_sent"))); return; }
      if (e.type === "route") box.replaceChildren(routeLine(e), el("p.muted", t("check.ai_reading")));
      if (e.type === "hint") { await loadForms(); reload(); }          // what it found stands among the evidence now
      if (e.type === "error") box.replaceChildren(el(".note.warn", t("check.ai_off", { reason: errorText(e.code, e.params) })));
    }
  };
  button.onclick = act(() => run(false));
  word.onclick = act(() => written(box, `${url}/word`, {}, "check.worded", (x) => el("button", { type: "button", onclick: () => { text.value = x; text.dispatchEvent(new Event("change")); toast(t("check.taken")); } }, t("check.take"))));
  return el("section.panel", el("h2", t("check.ai_title")), el(".stack", el("p.small.muted", t("check.ai_text")), el(".row", button, word), box));
}
/** A text of the model, with what the program found out about it afterwards. */
async function written(box, url, body, title, use) {
  const item = { text: "", state: "running" };
  item.draw = () => box.replaceChildren(...[item.route && routeLine(item.route), item.error ? el(".note.warn", t("check.ai_off", { reason: errorText(item.error.code, item.error.params) })) : el("div", el("h3", t(title)), el(".clause", { style: "margin-top:6px" }, item.text || t("check.ai_reading"))),
    item.check?.unknown_numbers.length > 0 && el(".note.bad.small", t("check.fitted_numbers", { numbers: comma(item.check.unknown_numbers.map((x) => x.number)) })), item.check?.filled.length > 0 && el(".note.warn.small", t("check.fitted_holes", { items: comma(item.check.filled) })), item.check?.strong?.length > 0 && el(".note.bad.small", t("check.strong", { words: comma(item.check.strong) })), item.check && use && el("p.small.muted", t("check.worded_note")), item.check && use && el(".row", use(item.text.trim()))].filter(Boolean));
  await follow(url, (confirmed) => ({ lang, confirmed, ...body }), item, undefined, { checked: (e) => { item.check = e; item.state = "done"; } });
}
function answerPanel(c, a, save, text) {
  const buttons = el(".decide", STATES.map((s) => el(`button.${s}`, { type: "button", "data-s": s, onclick: act(async () => { const off = a.state === s; await save(off ? { state: "" } : { state: s, text: text.value, choice: c.choices.length ? choiceFor(s) : "" }); draw(); await loadForms(); toast(t(off ? "check.reopened" : "check.saved")); }) }, t(c.open && s === "yes" && c.kind === "file" ? "state.right" : `state.${s}`))));
  const choice = el("select", { "aria-label": t("check.choice"), onchange: act(async () => { await save({ choice: choice.value }); toast(t("check.saved")); }) }, el("option", { value: "" }, t("check.choice_none")), c.choices.map((x) => el("option", { value: x }, x)));
  // the customer's own words for yes, partly, no and not applicable
  const kinds = [["out", /\b(n\/?a|not applicable|not relevant)\b/i], ["partly", /\b(part\w*|in progress|planned|some\w*|ongoing)\b/i], ["no", /\b(no|not|non-?\w+|none)\b/i], ["yes", /\b(yes|full\w*|complian\w+|in place|implemented|met|true|done|complete\w*)\b/i]];
  const choiceFor = (s) => s === c.draft.state && c.draft.choice || c.choices.find((x) => kinds.find(([, p]) => p.test(x))?.[0] === s) || "";
  const draw = () => { buttons.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.s === a.state))); choice.value = a.choice || ""; missing.hidden = !(a.state && c.choices.length && !a.choice); };
  const missing = el(".note.warn.small", t("check.choice_missing"));
  const more = { text, memo: el("textarea", { rows: 2, maxLength: 2000 }, a.memo), owner: el("input", { type: "text", maxLength: 80, value: a.owner }), due: el("input", { type: "date", value: a.due }) };
  for (const [k, f] of Object.entries(more)) { const store = act(async () => { await save({ [k]: f.value }); toast(t("check.saved")); }); if (f.type === "date") onDate(f, () => store()); else f.addEventListener("change", store); }
  draw();
  return el("section.panel", el("h2", t("check.answer")), el(".stack", { style: "gap:14px" }, el("p.small.muted", t(c.draft.group === "none" ? "check.answer_none" : c.draft.group === "ready" ? "check.answer_ready" : unsure(c.found) ? "check.answer_unsure" : "check.answer_look")), el("label.field", el("span", t(a.text ? "check.text" : c.draft.text ? "check.text_draft" : "check.text")), text),
    c.draft.sources.length > 0 && el("p.small.muted", t("check.sources", { sources: comma(c.draft.sources) })), el("p", { style: "font-weight:700" }, t("check.confirm")), buttons, c.choices.length > 0 && el("label.field", el("span", t("check.choice_text")), choice), missing,
    c.twins.length > 0 && el(".note.small", t("check.twins"), c.twins.map((x) => el("p", el("a", { href: itemUrl(x.n) }, x.no || num(x.n + 1)), " ", pick(x.text), " ", x.state && stateTag(x.state)))),
    el(".three", el("label.field", el("span", t("check.owner")), more.owner), el("label.field", el("span", t("check.due")), more.due)), el("label.field", el("span", t("check.memo")), more.memo)));
}
function beforePanel(c, text) {
  const b = c.before;
  if (!b) return null;
  return el("section.panel", el("h2", t("check.earlier")), el(".stack", el("p.small.muted", t("check.earlier_from", { customer: b.customer, day: when(b.at) })), el("p", b.question), el(".row", stateTag(b.state)), b.text && el(".clause", b.text),
    b.stale.length ? el(".note.warn", el("b", t("check.stale")), el("ul.miss", b.stale.map(([code, p]) => el("li", t(`stale.${code}`, { ...p, ...(p.day ? { day: day(p.day) } : {}) }))))) : el(".note.ok", t("check.still_true")),
    b.text && el(".row", el("button", { type: "button", onclick: () => { text.value = b.text; text.dispatchEvent(new Event("change")); toast(t("check.taken")); } }, t("check.take")))));
}
function aboutPanel(c) {
  if (!c.topic || !c.about.look?.en) return null;
  return el("section.panel.official", el("h2", t("check.about")), el("p", pick(c.about.look)), el("details", { style: "margin-top:10px" }, el("summary.small", t("check.where_from")), el("dl", { style: "margin:0" }, Object.entries(c.outcomes).flatMap(([k, v]) => [el("dt", `NIST CSF 2.0, ${k}`), el("dd", v)])), c.about.ncsc && el("p.small.muted", { style: "margin-top:10px" }, t("check.consulted", { title: info.sources.ncsc.title, section: c.about.ncsc })), el("p.small.muted", { style: "margin-top:6px" }, info.sources.csf.courtesy)));
}
function templatePanel(c) {
  if (!c.template || c.found.status === "met" || unsure(c.found)) return null;
  const box = el(".stack"), button = el("button", { type: "button", onclick: act(() => written(box, `${form()}/clause`, { topic: c.topic }, "check.fitted")) }, t("check.fit")), cols = c.template.columns;
  return el("section.panel", el("h2", t("check.template")), el(".stack", el(".clause", c.template.text), cols && el(".scroll", el("table.mid", el("thead", el("tr", cols.map((x) => el("th", x)))), el("tbody", el("tr", cols.map(() => el("td", " ")))))), el("p.small.muted", t("check.template_help")), el(".row", el("button", { type: "button", onclick: act(async () => { await navigator.clipboard.writeText(c.template.text); toast(t("common.copied")); }) }, t("common.copy")), button), box));
}

// ---------------------------------------------------------------- papers
async function papersPage() {
  if (!pid) return nobody();
  const { papers, apps, pcs } = await api(`${base()}/papers`);
  const file = el("input", { type: "file", multiple: true, accept: ".docx,.xlsx,.pdf,.csv,.txt,.md,.json", hidden: true });
  const upload = act(async (files) => { let n = 0; for (const f of files) { const body = new FormData(); body.append("file", f); try { await api(`${base()}/papers`, { method: "POST", form: body }); n++; } catch (e) { toast(`${f.name}${t("common.colon")}${errorText(e.code, e.params)}`); await new Promise((r) => setTimeout(r, 1800)); } } if (n) { toast(t("papers.added_done", { n: num(n) })); reload(); } });
  file.addEventListener("change", () => upload([...file.files]));
  const drop = el("section.panel.drop", { ondragover: (e) => { e.preventDefault(); drop.classList.add("on"); }, ondragleave: () => drop.classList.remove("on"), ondrop: (e) => { e.preventDefault(); drop.classList.remove("on"); upload([...e.dataTransfer.files]); } }, file, el("button.primary", { type: "button", onclick: () => file.click() }, t("papers.add")), el("p.small.muted", { style: "margin-top:10px" }, t("papers.drop", { mb: info.max_mb })));
  const row = (p) => el("tr", el("td", p.kind === "pc" ? p.name : el("a", { href: `#paper/${p.id}` }, p.name), " ", p.draft && el("span.tag.warn", t("papers.draft")), p.source && el("span.small.muted", ` ${t("papers.from", { app: apps.find((a) => a.app === p.source)?.name || p.source })}`)),
    el("td.num", p.used.length ? num(p.used.length) : el("span.muted", t("papers.unused"))), el("td", el("button.quiet", { type: "button", onclick: act(async () => { await put(`${base()}/papers/${p.id}`, { level: p.level === "confidential" ? "internal" : "confidential" }); reload(); }) }, levelTag(p.level))), el("td.small.date", when(p.added)),
    el("td", el("button.quiet.danger", { type: "button", "aria-label": `${t("common.delete")} ${p.name}`, onclick: act(async () => { if (await confirmBox(t("papers.delete_title"), t("papers.delete_text", { name: p.name }), t("common.delete"))) { await api(`${base()}/papers/${p.id}`, { method: "DELETE" }); reload(); } }) }, t("common.delete"))));
  const yes = (v, text) => v === null || v === undefined ? el("span.muted", t("pc.unknown")) : el(`span.${v ? "yes" : "no-good"}`, text), on = (v) => yes(v, t(v ? "pc.on" : "pc.off"));
  const cols = { name: (p) => p.name, os: (p) => el("span.small", `${p.os} ${p.os_version}`), firewall: (p) => on(p.firewall_on), length: (p) => yes(p.min_password === null ? null : p.min_password >= 12, t("pc.length_n", { n: p.min_password })), lock: (p) => yes(p.lockout_threshold === null ? null : p.lockout_threshold > 0 && p.lockout_threshold <= 10, p.lockout_threshold ? t("pc.lock_n", { n: p.lockout_threshold }) : t("pc.off")),
    autorun: (p) => yes(p.autorun_off, t(p.autorun_off ? "pc.off" : "pc.on")), admin: (p) => yes(p.user_is_admin === null ? null : !p.user_is_admin, t(p.user_is_admin ? "pc.yes" : "pc.no")), update: (p) => el("span.small.date", p.last_update ? day(p.last_update) : "–"), av: (p) => yes(p.av_on, `${p.av || ""} ${p.av_on ? "" : t("pc.off")}`), day: (p) => el("span.small.date", day(p.checked)) };
  return el(".stack", { style: "gap:18px" }, el("p.lead", { style: "margin:0" }, named("papers.lead")), drop,
    el("section.panel", papers.length ? el(".scroll", el("table.mid.papers", el("thead", el("tr", ["name", "used", "level", "added"].map((k) => el(k === "used" ? "th.num" : "th", t(`papers.${k}`))), el("th"))), el("tbody", papers.map(row)))) : el("p.empty", t("papers.empty"))),
    el("section.panel", el("h2", t("papers.pc")), el(".stack", el("p", t("papers.pc_text")), el(".row", el("button", { type: "button", disabled: !info.windows, onclick: act(async () => { const p = await post(`${base()}/pc`); toast(t("papers.pc_done", { name: p.name })); reload(); }) }, t("papers.pc_here")), el("button", { type: "button", onclick: () => get("/api/pc_check.zip") }, t("papers.pc_tool"))), !info.windows && el("p.small.muted", t("papers.pc_here_off")), el("p.small.muted", t("papers.pc_tool_text")),
      pcs.length > 0 && el(".scroll", el("table.mid", el("thead", el("tr", Object.keys(cols).map((k) => el("th", t(`pc.${k}`))))), el("tbody", pcs.map((p) => el("tr", Object.values(cols).map((f) => el("td", f(p)))))))))),
    el("section.panel", el("h2", t("papers.apps")), el("p", { style: "margin-bottom:12px" }, t("papers.apps_text")), el(".appcards", apps.map((a) => el("div", el("div", el("b", a.name), el("p.small.muted", a.running ? t(`papers.app_${a.app}`) : t(a.known ? "papers.app_off" : "papers.app_none"))), el("button", { type: "button", disabled: !a.running, onclick: act(async () => { const r = await post(`${base()}/connect`, { app: a.app }); toast(t(r.papers ? "papers.app_done" : "papers.app_zero", { app: r.app, n: num(r.papers) })); reload(); }) }, t("papers.app_run")))))));
}
async function paperPage(arg) {
  const p = await api(`${base()}/papers/${Number(arg)}`);
  return el(".stack", { style: "gap:14px" }, el("a.small", { href: "#papers", onclick: (e) => { if (history.length > 1) { e.preventDefault(); history.back(); } } }, t("check.back")), el("section.panel", el("h2", p.name, " ", levelTag(p.level)), el("pre.text", { style: "max-height:none" }, p.text)));
}

// ---------------------------------------------------------------- the look before it is sent
async function reviewPage() {
  if (!fid) return formsPage();
  const { points, count } = await api(`${form()}/review`), of = (v) => points.filter((p) => p.view === v);
  const text = (p) => { const q = { ...p.params }; if (q.why) q.why = comma(q.why.map(why)); if (q.names) q.names = comma(q.names); if (q.what) q.what = t(`wants.${q.what}`); if (p.code === "other_customer") q.said = t(`state.${q.said}`); for (const k of ["day", "until", "target"]) if (q[k]) q[k] = day(q[k]); return t(`remark.${p.code}`, q); };
  return el(".stack", { style: "gap:18px" }, el("p.lead", { style: "margin:0" }, t("review.lead", { form: formName(current()) })), count.done < count.all / 2 && el(".note.warn", t("review.start", { n: num(count.done), all: num(count.all) })),
    el(".views", VIEWS.map((v) => el("a", { href: "#review", onclick: (e) => { e.preventDefault(); document.getElementById(`v-${v}`).scrollIntoView({ block: "start" }); } }, el("b", t(`view.${v}`)), el("span.small", t(`view.${v}_text`)), el(`span.n${of(v).length ? ".some" : ""}`, num(of(v).length))))),
    VIEWS.map((v) => el(`section#v-${v}.panel`, { style: "scroll-margin-top:80px" }, el(".row.between", el("h2", t(`view.${v}`)), el("span.small.muted", t("review.count", { n: num(of(v).length) }))), of(v).length ? of(v).map((p) => el(".remark", p.n >= 0 ? el("a", { href: itemUrl(p.n) }, p.no) : el("span"), el(`div.${p.level}`, el("p", text(p)), p.n >= 0 && el("p.small.muted.short", pick(p.text))))) : el("p.muted", t("review.none")))),
    el(".row", el("button", { type: "button", onclick: act(async () => { await post(`${form()}/review`); toast(t("review.done_toast")); }) }, t("review.done"))));
}

// ---------------------------------------------------------------- the plan
async function planPage() {
  if (!fid) return formsPage();
  let s = await api(`${form()}/plan`);
  const own = form(), mine = base(), target = el("input", { type: "date" }), hours = el("input", { type: "number", min: .5, max: 200, step: .5, style: "width:7em" }), total = el("div.big"), result = el("div", { style: "margin-top:14px" }), files = el(".row"), order = el("section.stack", { style: "gap:10px" });
  const next = inTurn(() => whenCalm(draw)), change = (path, body) => next(async () => { await put(path, body); s = await api(`${own}/plan`); note.replaceChildren(); }), note = el(".stack");          // a report about the plan before goes
  onDate(target, (v) => act(() => change(own, { due: v }))());
  hours.addEventListener("change", act(() => { const n = Math.min(200, Math.max(.5, Number(hours.value) || 4)); if (Number(hours.value) !== n) hours.value = n; return change(mine, { hours: n }); }));
  /** Everything that is calculated. The two fields stay, because a person may go on typing while they are saved. */
  function draw() {
    const first = new Date(s.start), span = Math.max(1, new Date(s.end) - first), at = (d) => (new Date(d) - first) / span * 100;
    fill(target, s.target); fill(hours, s.per_week);
    total.textContent = t("plan.hours_n", { n: num(s.hours, 1) });
    result.replaceChildren(!s.tasks.length ? el(".note.ok", t("plan.nothing")) : !s.target ? el(".note", t("plan.ends", { end: day(s.end) })) : s.fits ? el(".note.ok", t("plan.fits", { end: day(s.end) })) : el(".note.bad", s.needed_per_week ? t("plan.late", { end: day(s.end), n: num(s.needed_per_week, 1) }) : t("plan.late_past")));
    files.hidden = order.hidden = !s.tasks.length;
    const open = new Set([...order.querySelectorAll("details[open]")].map((x) => x.dataset.product));
    order.replaceChildren(el("h2", t("plan.order")), ...s.tasks.map((g, i) => el("details.task", { "data-product": g.product, open: open.has(g.product) }, el("summary", el("span.n", i + 1), el("div", el("b", t(`product.${g.product}`)), el("p.small.muted", comma([t("plan.questions_n", { n: num(g.items.length) }), t("plan.hours_n", { n: num(g.hours, 1) }), t("plan.dates", { from: day(g.from), to: day(g.due || g.to) }), g.owner].filter(Boolean)))), el(".track", { "aria-hidden": "true" }, el("i", { style: `left:${Math.min(98, at(g.from))}%;width:${Math.max(1.5, at(g.to) - at(g.from))}%` }))),
      g.items.map((n) => { const x = s.rows[n]; return el(".line", el("span"), el("a.lineto", { href: itemUrl(n) }, el("span.no", x.no), el("span", el("span.t", pick(info.titles[x.topic])), el("span.why", comma(x.why.map(why)))), el("span.tags", foundTag(x.status)))); }))));
  }
  const report_ = async () => { const item = { text: "", state: "running", sources: [] }, card = el("article.a"); item.draw = () => card.replaceChildren(...answerParts(item, card).flat().filter(Boolean)); note.replaceChildren(card); item.draw(); await follow(`${own}/plan/report`, (confirmed) => ({ lang, confirmed }), item); item.draw(); };
  files.append(el("button.primary", { type: "button", onclick: () => get(`${own}/plan.docx?lang=${lang}`) }, t("plan.get")), el("button", { type: "button", onclick: () => get(`${own}/clauses.docx?lang=${lang}`) }, t("plan.get_clauses")), el("button", { type: "button", onclick: act(report_) }, t("plan.report")));
  draw();
  return el(".stack", { style: "gap:18px" }, el("p.lead", { style: "margin:0" }, t("plan.lead", { form: formName(current()) })),
    el("section.panel", el(".row", { style: "gap:26px;align-items:flex-end" }, el("label.field", el("span", t("plan.target")), target), el("label.field", el("span", t("plan.per_week")), hours), el("div", el("span.small.muted", t("plan.total")), total)), result, el("p.small.muted", { style: "margin-top:10px" }, t("plan.assumed"))),
    files, note, order);
}

// ---------------------------------------------------------------- handing it over
async function handPage() {
  if (!fid) return formsPage();
  const f = await api(form()), c = f.count, file = f.kind === "file", open = c.all - c.done;
  const sources = el("input", { type: "checkbox", checked: f.sources, onchange: act(async () => { await put(form(), { sources: sources.checked }); toast(t("check.saved")); }) });
  const box = (title, text, path, primary) => el("div", el("div", el("b", title), el("p.small.muted", text)), el(`button${primary ? ".primary" : ""}`, { type: "button", style: "justify-self:start", onclick: () => get(path) }, t("hand.get")));
  return el(".stack", { style: "gap:18px" }, el("p.lead", { style: "margin:0" }, t(file ? "hand.lead" : "hand.lead_basics", { form: formName(f) })), el(open ? ".note.warn" : ".note.ok", open ? t("hand.open", { n: num(open), all: num(c.all) }) : t("hand.all_done")), tiles(c),
    el("section.panel", el("h2", t("hand.files")), file && el("label.row", { style: "margin-bottom:12px" }, sources, el("span", t("hand.sources"))), el(".files", file && box(t("hand.filled", { name: f.name }), t("hand.filled_text"), `${form()}/filled`, true), box(t("hand.overview"), t("hand.overview_text"), `${form()}/overview.xlsx?lang=${lang}`, !file))),
    file && el("section.panel", el("h2", t("hand.sent")), el("p", t("hand.sent_text")), el(".row", { style: "margin-top:10px" }, f.sent ? el("button", { type: "button", onclick: act(async () => { await put(`${form()}/sent`, { sent: false }); await loadForms(); reload(); }) }, t("hand.unsent")) : el("button", { type: "button", onclick: act(async () => { await put(`${form()}/sent`, { sent: true }); await loadForms(); toast(t("hand.sent_done")); reload(); }) }, t("hand.mark_sent")), f.sent && el("span.muted", t("form.sent_on", { day: when(f.sent) })))),
    el("p.small.muted", named("legal.long")));
}

async function settingsExtra() {
  const has = projects.some((p) => p.sample), then = async () => { await loadProjects(); drawBar(); reload(); };
  return [el("section.panel", el("h2", t("sample.title")), el("p.small.muted", { style: "margin-bottom:10px" }, t("sample.long")), el(".row", has && el("button", { type: "button", onclick: act(async () => { await api("/api/samples", { method: "DELETE" }); await then(); }) }, t("sample.remove")), el("button.quiet", { type: "button", onclick: act(async () => { await post("/api/samples"); await then(); }) }, t("sample.restore")))),
    el("section.panel", el("h2", t("source.title")), sourcesNote(), el("p.small.muted", { style: "margin-top:8px" }, named("legal.short"), " ", named("legal.long")))];
}

await loadProjects().catch(() => {});
const app = { name: "", home: "forms", under: { question: "questions", columns: "questions", paper: "papers" }, banner: () => { drawBar(); return bar; }, settings: settingsExtra, menu: [[null, ["forms", "questions", "papers", "review", "plan", "hand"]], ["nav.group_tool", ["models", "savings", "audit", "settings"]]],
  pages: (i) => { info = i; app.name = i.name; return { forms: formsPage, questions: questionsPage, question: questionPage, columns: columnsPage, papers: papersPage, paper: paperPage, review: reviewPage, plan: planPage, hand: handPage }; } };
startApp(app);
