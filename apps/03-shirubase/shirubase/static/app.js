import { act, api, confirmBox, day, dialog, el, errorText, fill, gb, inTurn, lang, num, poll, t, toast, when, whenCalm } from "/ui/core.js";
import { levelTag, startSetup, setupProgress } from "/ui/ai.js";
import { answerBody, follow, routeLine, usageText } from "/ui/answer.js";
import { refreshStatus, reload, startApp } from "/ui/shell.js";

let info, me;
const talk = [];            // the questions of this browser tab; not saved anywhere
const post = (path, body = {}) => api(path, { method: "POST", body });
const put = (path, body) => api(path, { method: "PUT", body });
const as = (path) => `${path}${path.includes("?") ? "&" : "?"}me=${me.id}`;
const comma = (list) => list.join(t("common.comma"));

// ---------------------------------------------------------------- who is looking
function choose(id) {
  me = info.people.find((p) => p.id === id) || info.people[0];
  try { localStorage.setItem("shirubase.me", me.id); } catch { /* private mode */ }
}
let drawWho = () => {};
/** Stays on every page: what is shown depends on this choice. */
function whoBar() {
  const tag = el("span.tag.ok", t("me.keeper")), select = el("select", { onchange: (e) => { choose(Number(e.target.value)); talk.length = 0; tag.hidden = !me.keeper; reload(); } });
  drawWho = () => { tag.hidden = !me.keeper; select.replaceChildren(...info.people.map((p) => el("option", { value: p.id, selected: p.id === me.id }, `${p.name} (${p.dept})`))); };
  drawWho();
  return el(".who", el("label.row", { style: "gap:8px" }, el("b", t("me.label")), select), tag, el("span.small.muted", t("me.hint")));
}

// ---------------------------------------------------------------- clauses
/** The text with the sentence that matters marked. */
function marked(text, quote) {
  const plain = (s) => s.replace(/\s/g, "");
  if (!quote) return [text];
  let at = text.indexOf(quote);
  if (at < 0) {        // the model may have joined two lines
    const start = text.split("").findIndex((_, i) => plain(text.slice(i)).startsWith(plain(quote).slice(0, 12)));
    if (start < 0) return [text];
    let end = start;
    while (end < text.length && plain(text.slice(start, end)).length < plain(quote).length) end += 1;
    return [text.slice(0, start), el("mark", text.slice(start, end)), text.slice(end)];
  }
  return [text.slice(0, at), el("mark", quote), text.slice(at + quote.length)];
}
const clauseCard = (c, { quote = c.quote, other = false, n = 0 } = {}) => el(`.clause${other ? ".other" : ""}`, n ? { "data-n": n } : {},
  el(".head", n ? el("span.cite", String(n)) : null, el("a", { href: `#docs/${c.doc_id}:${c.clause}` }, el("b", c.doc)), el("b", c.heading), c.effective && el("span.small.muted", t("ask.valid_from", { date: day(c.effective) }))),
  el("p.text", marked(c.text, quote)));
const diffText = (words) => el("p.text", words.map((w) => w.op === "same" ? w.text : el(w.op === "add" ? "ins" : "del", w.text)));

// ---------------------------------------------------------------- asking
function noticeBox(n) {
  if (n.code === "conflict") {
    const o = n.other, first = n.first.side ? (n.first.side === "b" ? o.title : n.title) : "";
    return el(".notice", el("b", t("notice.conflict", { topic: n.topic })), clauseCard(o, { other: true }), el("p.small", t(`notice.first_${n.first.why}`, { doc: first })));
  }
  if (n.code === "ended") return el(".notice.info", t("notice.ended", { doc: n.doc }));
  return el(".notice.info", el("b", t(`notice.${n.code}`, { date: day(n.date) })), el(".clause.other", diffText(n.words)));
}
function answerCard(item) {
  const card = el("article.a");
  item.draw = () => {
    const parts = [], v = item.valid, cites = item.check?.citations?.length ? item.check.citations : item.state === "running" ? [] : [1];
    if (v) parts.push(el(".valid.small", el(`span.tag.state-${v.today ? "current" : "coming"}`, v.today ? t("state.current") : day(v.day)), el("span", t(v.today ? "ask.valid_today" : v.day < info.today ? "ask.valid_then" : "ask.valid_later", { day: day(v.day) })), v.words && el("span.muted", t("ask.from_words", { words: v.words }))));
    if (item.route) parts.push(routeLine(item.route));
    if (item.state === "failed") parts.push(el(".note.bad", errorText(item.error.code, item.error.params)));
    else if (item.state === "not_found") parts.push(el(".body", t(item.dropped ? "ask.not_sure" : "ask.no_answer")), item.sources.length > 0 && el("p.small.muted", t(item.dropped ? "ask.not_sure_text" : "ask.no_answer_text")));
    else if (item.state === "no_ai") parts.push(el(".note.warn", t("ask.no_ai", { reason: errorText(item.error.code, item.error.params) })));
    else parts.push(el(`.body${item.state === "running" ? ".cursor" : ""}`, item.text ? answerBody(item.text, item.check?.unknown_numbers, (n) => card.querySelector(`.clause[data-n="${n}"]`)?.scrollIntoView({ block: "center" })) : el("span.muted", t("ask.reading"))));
    if (item.over) parts.push(el(".note.warn", el("a", { href: `#docs/${item.over.doc_id}` }, t("notice.over", { doc: item.over.doc, date: day(item.over.expires) }))));
    if (item.check) parts.push(item.check.ok ? el(".note.ok.small", t(item.check.sentences ? "ask.checked" : "ask.checked_numbers")) : el(".note.bad.small", t("ask.unchecked", { what: comma([
      item.check.unknown_numbers.length && t("ask.un_numbers", { list: comma(item.check.unknown_numbers.map((u) => u.number)) }), (item.check.invalid_citations.length || !item.check.citations.length) && t("ask.un_cites"),
      item.check.unsupported?.length && t("ask.un_sentences", { list: item.check.unsupported.join(" ") })].filter(Boolean)) })));
    const answered = item.state === "done", used = answered ? item.sources.filter((s) => cites.includes(s.n)) : [], rest = item.sources.filter((s) => !used.includes(s));
    if (used.length) parts.push(el("h3.small.muted", t("ask.the_clauses")), used.map((s) => clauseCard(s, { n: s.n })));
    if (item.state !== "running") for (const n of item.notices.filter((x, i, all) => answered && cites.includes(x.n) && (x.code !== "conflict" || all.findIndex((y) => y.code === "conflict" && (y.key === x.key || y.other.clause === x.other.clause) && cites.includes(y.n)) === i))) parts.push(      // both sides may be cited, or two paragraphs that the same clause contradicts
      noticeBox({ ...n, title: item.sources[n.n - 1]?.title }));
    if (["not_found", "no_ai"].includes(item.state)) parts.push(rest.slice(0, 3).map((s) => clauseCard(s, { other: true })));
    else if (rest.length && item.state !== "failed") parts.push(el("details", el("summary.small", t("ask.nearest")), el(".stack", { style: "margin-top:10px" }, rest.map((s) => clauseCard(s, { n: s.n, other: true })))));
    if (v?.by === "words" && item.state !== "running") parts.push(el("p.small.muted", t("ask.by_words"), " ", v.problem ? errorText(v.problem) : ""));
    if (item.stopped) parts.push(el(".note.warn.small", t("ask.stopped")));
    if (["done", "no_ai"].includes(item.state)) parts.push(el(".row.between", el("button", { type: "button", "aria-pressed": String(!!item.useful), onclick: act(async () => { const r = await post("/api/useful", { id: item.id, useful: !item.useful }); item.useful = r.useful; item.draw(); toast(t(r.useful ? "ask.useful_on" : "ask.useful_off", { n: num(r.minutes) })); }) }, t("ask.useful")), el("span.small.muted.num", usageText(item.usage))));
    card.replaceChildren(...parts.flat().filter(Boolean));
  };
  item.draw();
  return card;
}
async function askPage() {
  const status = await api("/core/status");
  const list = el(".talk"), input = el("textarea", { rows: 2, maxLength: 500, placeholder: t("ask.placeholder"), "aria-label": t("ask.placeholder"), required: true });
  const date = el("input", { type: "date", "aria-label": t("ask.day") }), send = el("button.primary", { type: "submit" }, t("ask.send")), stop = el("button", { type: "button", hidden: true }, t("ask.stop"));
  const clear = el("button.quiet", { type: "button", onclick: () => { talk.length = 0; reload(); } }, t("ask.clear"));
  const intro = el("section.panel", el("h2", t("ask.intro")), el("p.muted", { style: "margin-bottom:12px" }, t("ask.intro_text")), el(".examples", [1, 2, 3, 4].map((n) => el("button", { type: "button", onclick: () => run(t(`ask.example_${n}`)) }, t(`ask.example_${n}`)))));
  const paint = () => { list.replaceChildren(...(talk.length ? talk.flatMap((i) => [el(".q", i.question), i.card]) : [intro])); clear.hidden = !talk.length; };
  async function run(question) {
    const item = { question, sources: [], notices: [], text: "", state: "running" };
    item.card = answerCard(item); talk.push(item); paint();
    item.card.scrollIntoView({ block: "start" });
    const control = new AbortController();
    stop.onclick = () => control.abort();
    send.disabled = true; stop.hidden = false;
    try {
      await follow("/api/ask", (confirmed) => ({ question: question.replace(/[（(][^（）()]*[）)]$/, ""), me: me.id, day: date.value, lang, confirmed }), item, control.signal,
        { valid: (e) => { item.valid = e; }, notices: (e) => { item.notices = e.notices; }, checked: (e) => { item.check = e; item.state = "done"; }, ended: (e) => { item.over = e; } });
    } catch (e) { item.state = "failed"; item.error = e; } finally { send.disabled = false; stop.hidden = true; item.draw(); }
  }
  const form = el("form", { onsubmit: (e) => { e.preventDefault(); const q = input.value.trim(); if (q && !send.disabled) { input.value = ""; run(q); } } }, input,
    el(".row.between", el("label.row.small", { style: "gap:8px" }, el("span", t("ask.day")), date, el("span.muted", t("ask.day_auto"))), el(".row", clear, stop, send)));
  input.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); } });
  date.addEventListener("change", () => { date.nextSibling.hidden = !!date.value; });
  talk.forEach((i) => i.draw());
  paint();
  return el(".stack", { style: "gap:16px" }, list, el(".talk", el(".composer", form), !status.search.ready && status.engine !== "none" && await searchOffer(), sampleNote()));
}
const sampleNote = () => info.samples && el("p.small.muted", el("span.tag.warn", t("sample.tag")), ` ${t("sample.text")}`);

/** The small model that finds clauses by their meaning. */
async function searchOffer() {
  const [model] = await api("/core/search-models"), status = await api("/core/status"), box = el("section.panel");
  const draw = (busy) => box.replaceChildren(el("h2", t("search.title")), el("p.small.muted", { style: "margin-bottom:10px" }, t("search.lead")),
    busy ? setupProgress(async () => { await post("/api/search/prepare"); refreshStatus(); reload(); }) : status.engine === "none" ? el("p", t("search.off")) : status.search.ready ? el("p", el("span.tag.ok", t("search.on", { label: model.label })))
      : el(".stack", el("p.small", t("search.offer", { label: model.label, size: gb(model.size) }), " ", el("a", { href: model.license_url, target: "_blank", rel: "noopener" }, model.license)),
        el(".row", el("button.primary", { type: "button", onclick: act(async () => { await startSetup(model, "search"); draw(true); }) }, model.installed ? t("models.use") : t("search.get")))));
  draw(status.setup.purpose === "search" && ["running", "paused", "error"].includes(status.setup.state));
  return box;
}

// ---------------------------------------------------------------- documents
const stateTag = (state) => el(`span.tag.state-${state}`, t(`state.${state}`));
/** "5" alone would be hard to understand; 「第5版」 already says what it is. */
const versionText = (v) => /^\d/.test(v) ? t("docs.version_n", { n: v }) : v;
const scopeText = (s) => s === null ? t("docs.everybody") : s.length ? comma(s) : t("docs.nobody");
const span = (d) => [d.effective ? t("docs.since", { from: day(d.effective) }) : t("docs.no_date"), d.expires && t("docs.until", { to: day(d.expires) })].filter(Boolean).join(" ");
async function docsPage(id) {
  if (id) return docPage(...id.split(":").map(Number));
  const docs = await api(as("/api/docs"));
  const file = el("input", { type: "file", multiple: true, accept: ".docx,.pdf,.xlsx,.md,.txt,.csv", hidden: true });
  const upload = act(async (files) => { for (const f of files) { try { const form = new FormData(); form.append("file", f); const d = await api(as("/api/docs"), { method: "POST", form }); toast(t("docs.added", { title: d.title })); } catch (e) { toast(`${f.name}: ${errorText(e.code, e.params)}`); await new Promise((r) => setTimeout(r, 1500)); } } reload(); });
  file.addEventListener("change", () => upload([...file.files]));
  const filter = el("input", { type: "text", placeholder: t("docs.search"), "aria-label": t("docs.search") }), old = el("input", { type: "checkbox" }), body = el("tbody");
  const draw = () => {
    const q = filter.value.trim().toLowerCase();
    body.replaceChildren(...docs.filter((d) => (old.checked || ["current", "coming"].includes(d.state)) && (!q || `${d.number} ${d.title}`.toLowerCase().includes(q))).map((d) => el("tr", el("td", { style: "white-space:nowrap" }, d.number || "–"), el("td", el("a", { href: `#docs/${d.id}` }, d.title), d.level === "confidential" ? [" ", levelTag(d.level)] : null),
      el("td", d.version || "–"), el("td", stateTag(d.state)), el("td.small", { style: "white-space:nowrap" }, span(d)), el("td", d.owner || "–"), el("td.small", scopeText(d.scope)))));
  };
  filter.addEventListener("input", draw); old.addEventListener("change", draw); draw();
  return el(".stack", { style: "gap:16px" }, el("p.lead", { style: "margin:0" }, t("docs.lead")),
    el("section.panel", el(".row.between", { style: "margin-bottom:10px" }, filter, el("label.check.small", old, el("span", t("docs.show_old")))), docs.length ? el(".scroll", el("table.mid", el("thead", el("tr", ["number", "title", "version", "state", "valid", "owner", "scope"].map((k) => el("th", t(`docs.${k}`))))), body)) : el("p.empty", t("docs.empty"))),
    me.keeper ? [el(".both", el("section.panel", { ondragover: (e) => e.preventDefault(), ondrop: (e) => { e.preventDefault(); upload([...e.dataTransfer.files]); } }, el("h2", t("docs.add")), el("p.small.muted", { style: "margin-bottom:10px" }, t("docs.drop", { mb: info.max_mb })), file, el("button.primary", { type: "button", onclick: () => file.click() }, t("docs.add"))),
      el("section.panel", el("h2", t("docs.practice")), el("p.small.muted", { style: "margin-bottom:10px" }, t("docs.practice_text")), el(".row", el("button", { type: "button", onclick: act(async () => { const d = await post(as("/api/practice")); toast(t("docs.added", { title: d.title })); location.hash = `#docs/${d.id}`; }) }, t("docs.practice")), el("a.small", { href: "/api/practice.docx", download: "practice.docx" }, t("docs.practice_file"))))), await folderPanel()] : el("p.small.muted", t("docs.keeper_only")), sampleNote());
}
async function folderPanel() {
  const folders = await api(as("/api/folders")), path = el("input", { type: "text", placeholder: "C:\\Policies", "aria-label": t("folder.path"), style: "flex:1;min-width:220px" });
  const result = (r) => el(".stack", { style: "gap:4px" }, el("p.small", t("folder.result", r)), r.failed?.length > 0 && el("details", el("summary.small", t("folder.failed", { n: r.failed.length })), el("ul.small", r.failed.map((f) => el("li", `${f.file}: ${errorText(f.code, f.params)}`)))));
  return el("section.panel", el("h2", t("folder.title")), el("p.small.muted", { style: "margin-bottom:10px" }, t("folder.text")),
    folders.map((f) => el(".stack", { style: "gap:4px;margin-bottom:12px" }, el(".row.between", el("span", { style: "font-family:var(--mono);overflow-wrap:anywhere" }, f.path), el(".row", { style: "gap:4px" }, f.last && el("span.small.muted", when(f.last)), el("button", { type: "button", onclick: act(async () => { await post(as(`/api/folders/${f.id}/sync`)); reload(); }) }, t("folder.sync")),
      el("button.quiet.danger", { type: "button", onclick: act(async () => { if (await confirmBox(t("folder.remove_title"), t("folder.remove_text"), t("folder.remove"))) { await api(as(`/api/folders/${f.id}`), { method: "DELETE" }); reload(); } }) }, t("folder.remove")))), f.last && result(f.result))),
    el(".row", path, el("button", { type: "button", onclick: act(async () => { if (path.value.trim()) { await post(as("/api/folders"), { path: path.value.trim() }); reload(); } }) }, t("folder.add"))));
}
async function docPage(id, clause) {
  const [d, c] = await Promise.all([api(as(`/api/docs/${id}`)), api(as(`/api/docs/${id}/changes`))]);
  let chapter = null;
  const book = el(".book", d.clauses.map((x) => [x.chapter && x.chapter !== chapter && (chapter = x.chapter, el("h3", x.chapter)), el(`.clause${x.clause === clause ? ".on" : ""}`, { "data-clause": x.clause }, el(".head", el("b", x.heading), x.page > 0 && el("span.small.muted", `p.${x.page}`)), el("p.text", x.text))]));
  if (clause) setTimeout(() => book.querySelector(".on")?.scrollIntoView({ block: "center" }), 50);
  const change = (x) => el(".clause.other", el(".head", el("span.tag", t(`doc.kind_${x.kind}`)), el("b", (x.new || x.old).heading), x.kind === "moved" && el("span.small.muted", `${x.old.no} → ${x.new.no}`)), x.kind === "changed" ? diffText(x.words) : x.kind === "added" ? el("p.text", el("ins", x.new.text)) : x.kind === "removed" ? el("p.text", el("del", x.old.text)) : null);
  return el(".stack", { style: "gap:16px" }, el("a", { href: "#docs" }, t("doc.back")),
    el("section.panel", el(".row.between", el("h2", { style: "font-size:1.35rem" }, d.title), el(".row", d.level === "confidential" && levelTag(d.level), stateTag(d.state))),
      el("dl.specs", [["docs.number", d.number], ["docs.version", d.version], ["docs.valid", span(d)], ["doc.review", d.review && day(d.review)], ["docs.owner", d.owner], ["docs.scope", scopeText(d.scope)], ["doc.file", d.file]].filter(([, v]) => v).flatMap(([k, v]) => [el("dt", t(k)), el("dd", { style: "overflow-wrap:anywhere" }, v)])),
      me.keeper && el(".row", { style: "margin-top:12px" }, el("button", { type: "button", onclick: act(() => editDoc(d)) }, t("doc.edit")), el("button.quiet", { type: "button", onclick: act(async () => { await put(as(`/api/docs/${id}`), { withdrawn: !d.withdrawn }); reload(); }) }, t(d.withdrawn ? "doc.restore" : "doc.withdraw")),
        el("button.quiet.danger", { type: "button", onclick: act(async () => { if (await confirmBox(t("doc.delete_title"), t("doc.delete_text", { title: d.title }), t("common.delete"))) { await api(as(`/api/docs/${id}`), { method: "DELETE" }); location.hash = "#docs"; } }) }, t("common.delete")))),
    d.versions.length > 1 && el("section.panel", el("h2", t("doc.versions")), el(".versions", d.versions.map((v) => el("a", { href: `#docs/${v.id}`, "aria-current": v.id === d.id ? "page" : null }, versionText(v.version) || day(v.effective), " ", el("span.small.muted", v.effective && t("docs.since", { from: day(v.effective) })), " ", stateTag(v.state))))),
    c.old && el("section.panel", el("h2", t("doc.changes", { version: versionText(c.old.version) || day(c.old.effective) })), c.changes.length ? el(".stack", { style: "gap:14px" }, c.changes.map(change)) : el("p.muted", t("doc.changes_zero"))),
    c.old && c.changes.length > 0 && el("section.panel", el("h2", t("doc.impact")), c.impact.length ? el(".stack", { style: "gap:14px" }, c.impact.map((x) => el(".stack", { style: "gap:6px" }, el("p", x.why === "reference" ? t("doc.impact_reference", { words: x.words, about: x.about }) : t("doc.impact_old_value", { values: comma(x.values), about: x.about })), clauseCard(x.clause, { other: true, quote: x.words || "" }))),
      me.keeper && el(".row", el("button", { type: "button", onclick: act(async () => { const r = await post(as(`/api/docs/${id}/reviewed`)); toast(t("doc.reviewed_done", { n: num(r.minutes) })); }) }, t("doc.reviewed")))) : el("p.muted", t("doc.impact_none"))),
    el("section.panel", el("h2", t("doc.clauses", { n: d.clauses.length })), book));
}
async function editDoc(d) {
  const text = (k) => el("input", { type: "text", value: d[k], maxLength: 120, name: k }), date = (k) => el("input", { type: "date", value: d[k], name: k });
  const everybody = el("input", { type: "checkbox", checked: d.scope === null }), boxes = info.depts.map((x) => el("input", { type: "checkbox", value: x, checked: !!d.scope?.includes(x) }));
  const level = el("select", ["public", "internal", "confidential"].map((l) => el("option", { value: l, selected: l === d.level }, t(`level.${l}`))));
  const fields = { title: text("title"), number: text("number"), version: text("version"), owner: text("owner"), effective: date("effective"), expires: date("expires"), review: date("review") };
  const label = { title: "docs.title", number: "docs.number", version: "docs.version", owner: "docs.owner", effective: "doc.effective", expires: "doc.expires", review: "doc.review" };
  const yes = await dialog(t("doc.edit"), el(".stack", el("p.small.muted", t("doc.edit_text")), Object.entries(fields).map(([k, i]) => el("label.field", el("span", t(label[k])), i)), el("label.field", el("span", t("doc.level")), level),
    el("fieldset", el("legend", t("docs.scope")), el("label.check", everybody, el("span", t("docs.everybody"))), boxes.map((b) => el("label.check", b, el("span", b.value))))), [{ label: t("common.cancel"), value: false }, { label: t("common.save"), value: true, primary: true }]);
  if (!yes) return;
  await put(as(`/api/docs/${d.id}`), { ...Object.fromEntries(Object.entries(fields).map(([k, i]) => [k, i.value])), level: level.value, ...(everybody.checked ? { everybody: true } : { scope: boxes.filter((b) => b.checked).map((b) => b.value) }) });
  toast(t("common.saved")); reload();
}

// ---------------------------------------------------------------- findings
let only = "";
function findingBody(f) {
  if (f.kind === "conflict" || f.kind === "suspect") {
    const first = f.first.side ? f[f.first.side].title : "";
    return [f.why && el("p", f.why), el(".both", clauseCard(f.a), clauseCard(f.b)), el("p.small.muted", t(`notice.first_${f.first.why}`, { doc: first }))];
  }
  if (f.kind === "reference") return [el("p", t(`checks.ref_${f.code}`, { title: f.target || f.title, no: f.no, was: f.was, is: f.is })), clauseCard(f.a, { other: true }), f.suggestion && el("p", t("checks.ref_suggest", { doc: f.suggestion.title, clause: f.suggestion.heading }))];
  const d = f.doc;
  return [el("p", t(`checks.${f.kind}_text`, { date: f.kind === "expired" ? day(d.expires) : d.review ? day(d.review) : "", owner: d.owner || "–" }))];
}
const findingTitle = (f) => f.kind === "conflict" || f.kind === "suspect" ? f.topic : f.kind === "reference" ? `${f.a.title}, ${f.a.heading}` : `${f.doc.title}${f.doc.version ? ` (${versionText(f.doc.version)})` : ""}`;
/** The card stays in the page as long as its finding is there: a person may be writing the note while something else is saved or found. */
function findingCard(save) {
  let f;
  const note = el("input", { type: "text", maxLength: 500, placeholder: t("checks.note"), "aria-label": t("checks.note"), style: "flex:1;min-width:180px" });
  const state = el("select", { "aria-label": t("checks.state") }, ["open", "working", "fixed", "fine"].map((s) => el("option", { value: s }, t(`checks.state_${s}`))));
  const store = act(() => save(f, { state: state.value, note: note.value }));
  state.addEventListener("change", store); note.addEventListener("change", store);
  const updated = el("span.small.muted"), foot = me.keeper ? el(".row", state, note, updated) : el("p.small.muted"), card = el("article.finding", foot);
  card.show = (now) => {
    f = now;
    fill(state, f.state); fill(note, f.note);
    updated.hidden = !f.updated;
    if (f.updated) updated.textContent = t("checks.updated", { who: f.who, time: when(f.updated) });
    if (!me.keeper) { foot.textContent = f.note; foot.hidden = !f.note; }
    card.classList.toggle("closed", ["fixed", "fine"].includes(f.state));
    for (const x of [...card.children]) if (x !== foot) x.remove();
    foot.before(...[el(".row.between", el(".row", el(`span.tag.kind-${f.kind}`, t(`checks.kind_${f.kind}`)), el("h3", f.doc ? el("a", { href: `#docs/${f.doc.id}` }, findingTitle(f)) : findingTitle(f))), !me.keeper && el("span.tag", t(`checks.state_${f.state}`))), findingBody(f)].flat().filter(Boolean));
  };
  return card;
}
/** Puts the cards into this order. The one in which a person is typing is never moved: that would end the typing. */
function arrange(box, cards) {
  const n = cards.findIndex((c) => c.parentNode === box && c.contains(document.activeElement));
  for (const x of [...box.children]) if (!cards.includes(x)) x.remove();
  if (n < 0) { box.append(...cards); return; }
  cards[n].before(...cards.slice(0, n)); cards[n].after(...cards.slice(n + 1));
}
async function checksPage() {
  let r, s;
  const load = async () => { [r, s] = await Promise.all([api(as("/api/checks")), api("/api/search/status")]); };
  const next = inTurn(() => whenCalm(draw)), cards = new Map(), open = (f) => !["fixed", "fine"].includes(f.state);
  const save = (f, body) => next(async () => {
    const done = await put(as(`/api/checks/${f.key}`), body);
    toast(done.state === "fixed" && ["conflict", "suspect", "reference"].includes(f.kind) ? t("checks.settled", { n: num(info.minutes.settled) }) : t("common.saved"));
    await load();
  });
  const run = el("section.panel"), count = el("h2"), kindsBox = el(".row", { role: "group", style: "gap:6px" }), list = el(".stack", { style: "gap:12px" }), none = el("p.empty", t("checks.none")), missed = el("div");
  const drawRun = (p) => run.replaceChildren(...[p.state === "running" ? el(".stack", el("p", t("checks.running", { done: num(p.done), total: num(p.total), found: num(p.found) })), el("progress", { max: p.total || 1, value: p.done, "aria-label": t("checks.kind_conflict") }), el(".row", el("button", { type: "button", onclick: act(async () => { await post(as("/api/checks/stop")); }) }, t("checks.stop"))))
    : s.busy || !r.ready ? el("p", t("checks.preparing", { done: num(s.done), total: num(s.total) })) : r.unread ? el(".stack", el("p.small.muted", t("checks.run_text")), me.keeper ? el(".row", el("button.primary", { type: "button", onclick: act(() => next(async () => { await post(as(`/api/checks/start?lang=${lang}`)); await load(); })) }, t("checks.run", { n: num(r.unread) }))) : el("p.small.muted", t("checks.keeper_only")), p.state === "error" && el(".note.bad", errorText(p.error.code, p.error.params)))
      : el("p", r.checked ? t("checks.done", { n: num(r.read), time: when(r.checked) }) : t("checks.done", { n: num(r.read), time: "–" })), r.findings.some((f) => f.kind === "suspect") && el("p.small.muted", { style: "margin-top:8px" }, t(r.findings.some((f) => f.kind === "suspect" && f.why) ? "checks.unsure_note" : "checks.suspect_note"))].filter(Boolean));
  function draw() {
    const kinds = [...new Set(r.findings.map((f) => f.kind))], held = kindsBox.contains(document.activeElement);
    if (!kinds.includes(only)) only = "";
    drawRun(r.progress);
    count.textContent = t("checks.found", { n: num(r.findings.filter(open).length) });
    kindsBox.replaceChildren(...["", ...kinds].map((k) => el("button.small", { type: "button", "aria-pressed": String(k === only), onclick: () => { only = k; draw(); } }, k ? `${t(`checks.kind_${k}`)} ${r.findings.filter((f) => f.kind === k && open(f)).length}` : t("checks.all"))));
    if (held) kindsBox.querySelector("[aria-pressed=true]").focus({ preventScroll: true });
    for (const f of r.findings) { if (!cards.has(f.key)) cards.set(f.key, findingCard(save)); cards.get(f.key).show(f); }
    arrange(list, r.findings.filter((f) => !only || f.kind === only).map((f) => cards.get(f.key)));
    list.hidden = !r.findings.length; none.hidden = r.findings.length > 0;
    if (me.keeper) missed.replaceChildren(r.missed.length ? el("ul", r.missed.slice(0, 12).map((m) => el("li", m.question, el("span.small.muted", ` · ${t("checks.times", { n: num(m.n) })} · ${m.depts.replaceAll(",", ", ")}`)))) : el("p.muted.small", t("checks.missed_none")));
  }
  await load(); draw();
  poll(run, 2500, async () => {
    if (r.progress.state !== "running" && !s.busy && r.ready) return;
    const p = await api("/api/checks/progress"), q = await api("/api/search/status");
    if ((p.state !== "running" || !r.ready) && !q.busy || (p.found ?? 0) > (r.progress.found ?? 0)) await next(load); else drawRun(p);
  });
  return el(".stack", { style: "gap:16px;max-width:1000px" }, el("p.lead", { style: "margin:0" }, t("checks.lead")), run, el(".row.between", count, kindsBox), list, none,
    me.keeper && el("section.panel", el("h2", t("checks.missed")), el("p.small.muted", { style: "margin-bottom:8px" }, t("checks.missed_text")), missed), sampleNote());
}

// ---------------------------------------------------------------- settings
async function settingsExtra() {
  const again = () => location.reload();          // the choice of people at the top is drawn anew
  const name = el("input", { type: "text", maxLength: 60 }), dept = el("input", { type: "text", maxLength: 40 }), keeper = el("input", { type: "checkbox" }), rows = el("tbody");
  /** Only the people are drawn anew: other settings on this page may not be saved yet. */
  const changed = async () => { const before = me.id; Object.assign(info, await api("/api/info")); choose(before); if (me.id !== before) talk.length = 0; drawWho(); draw(); };
  const draw = () => rows.replaceChildren(...info.people.map((p) => el("tr", el("td", p.name), el("td", p.dept), el("td", p.keeper && el("span.tag.ok", t("me.keeper"))), el("td", el("button.quiet.danger", { type: "button", onclick: act(async () => { await api(`/api/people/${p.id}`, { method: "DELETE" }); await changed(); }) }, t("common.delete"))))));
  const add = async () => {
    const typed = [name, dept].map((f) => [f, f.value]);
    await post("/api/people", { name: name.value, dept: dept.value, keeper: keeper.checked });
    for (const [f, v] of typed) if (f.value === v) f.value = "";
    keeper.checked = false; await changed();
  };
  draw();
  return el(".stack", { style: "gap:16px" }, await searchOffer(),
    el("section.panel", el("h2", t("people.title")), el("p.small.muted", { style: "margin-bottom:8px" }, t("people.text")), el(".scroll", el("table.mid", rows)),
      el(".row", { style: "margin-top:12px;align-items:flex-end" }, el("label.field", el("span", t("people.name")), name), el("label.field", el("span", t("people.dept")), dept), el("label.check", keeper, el("span", t("people.keeper"))), el("button", { type: "button", onclick: act(add) }, t("people.add")))),
    el("section.panel", el("h2", t("sample.title")), el("p.small.muted", { style: "margin-bottom:10px" }, t("sample.long")), el(".row", info.samples && el("button", { type: "button", onclick: act(async () => { await api("/api/samples", { method: "DELETE" }); await again(); }) }, t("sample.remove")), el("button.quiet", { type: "button", onclick: act(async () => { await post("/api/samples"); await again(); }) }, t("sample.restore")),
      el("button.quiet.danger", { type: "button", onclick: act(async () => { if (await confirmBox(t("sample.reset_title"), t("sample.reset_text"), t("sample.reset"))) { await post("/api/samples?reset=true"); await again(); } }) }, t("sample.reset")))));
}

startApp({ name: "ShiruBase", home: "ask", settings: settingsExtra, banner: whoBar, menu: [[null, ["ask", "docs", "checks", "models", "savings", "audit", "settings"]]],
  pages: (i) => { info = i; let saved = 0; try { saved = Number(localStorage.getItem("shirubase.me")); } catch { /* private mode */ } choose(saved); return { ask: askPage, docs: docsPage, checks: checksPage }; } });
