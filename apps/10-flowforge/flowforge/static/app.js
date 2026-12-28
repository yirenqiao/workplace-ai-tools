import { act, api, confirmBox, dialog, el, errorText, has, lang, lines, num, onDate, report, t, toast, when, whenCalm } from "/ui/core.js";
import { reload, startApp } from "/ui/shell.js";
import { confirmSend } from "/ui/ai.js";
import { diagram } from "./diagram.js";

let info;
const drafts = new Map();          // flow -> what the check of an AI draft found; kept until the page is closed
const put = (path, body) => api(path, { method: "PUT", body });
const post = (path, body = {}) => api(path, { method: "POST", body });
const del = (path) => api(path, { method: "DELETE" });
const comma = (list) => list.join(t("common.comma"));
/** "1 notice", "2 notices": a text may have a second form for one. */
const counted = (key, n, more = {}) => t(n === 1 && has(`${key}.1`) ? `${key}.1` : key, { n: num(n), ...more });
const get = (path) => { const a = el("a", { href: path, download: "", hidden: true }); document.body.append(a); a.click(); a.remove(); };
const size = (n) => n >= 1e6 ? `${num(n / 1e6, 1)} MB` : n >= 1000 ? `${num(n / 1000)} KB` : `${num(n)} B`;
const base = (p) => p.split("/").pop();
const sampleTag = (x) => x?.sample ? el("span.tag.plain", t("sample.tag")) : null;

// ---------------------------------------------------------------- words for codes
const field = (step, name) => t(has(`field.${step}.${name}`) ? `field.${step}.${name}` : `field.${name}`);
const top_ = (folder) => folder || t("say.top");
/** {file_month} -> ⟨month of the file⟩ */
const pretty = (text) => String(text).replace(/\{([a-z_]+)(?::([^{}]+))?\}/g, (m, w, a) => has(`token.${w}`) ? `⟨${a ? t("token.sum_of", { column: a }) : t(`token.${w}`)}⟩` : m);
const sentence = (x) => pretty(plainSentence(x));
/** What a step does, in one line, from its settings. */
function plainSentence(x) {
  const v = x.set, q = (k) => v[k] || "?";
  if (x.do === "find") return t("say.find", { folder: top_(v.folder), names: v.names || "*" }) + (v.older ? t("say.older", { n: num(v.older), unit: t(`choice.unit.${v.unit}`) }) : v.newer ? t("say.newer", { n: num(v.newer), unit: t(`choice.unit.${v.unit}`) }) : "") + (v.bigger ? t("say.bigger", { n: num(v.bigger) }) : "") + (v.deep ? t("say.deep") : "");
  if (["move", "copy"].includes(x.do)) return t(`say.${x.do}`, { to: q("to") }) + (v.name ? t("say.as", { name: v.name }) : "");
  if (x.do === "zip") return t("say.zip", { name: q("name") }) + (v.remove ? t("say.zip_remove") : "");
  if (x.do === "keep") { const op = t(`choice.op.${v.op}`).replace(/\s*[（(].*[）)]$/, ""); return ["empty", "not_empty"].includes(v.op) ? t("say.keep_blank", { column: q("column"), op }) : t("say.keep", { column: q("column"), op, value: q("value") }); }
  if (x.do === "dedupe") return v.columns.length ? t("say.dedupe_by", { columns: comma(v.columns) }) : t("say.dedupe");
  if (x.do === "sort") return t(v.down ? "say.sort_down" : "say.sort_up", { column: q("column") }) + (v.top ? t("say.sort_top", { n: num(v.top) }) : "");
  if (x.do === "sum") return t(v.how === "count" ? "say.sum_count" : v.by.length ? "say.sum" : "say.sum_all", { by: comma(v.by) || "?", columns: comma(v.columns) || "?", how: t(`choice.how.${v.how}`) });
  if (x.do === "save") return t(v.split ? "say.save_split" : "say.save", { name: q("name"), split: v.split }) + (v.columns.length ? t("say.save_columns", { columns: comma(v.columns) }) : "") + (v.total ? t("say.save_total") : "");
  if (x.do === "check") return t("say.check", { what: v.what === "total" ? t("say.check_total", { column: q("column") }) : t(`choice.what.${v.what}`), op: t(`choice.op.${v.op}`), n: num(v.n) });
  if (x.do === "note") return (v.text || "?").split("\n")[0];
  if (x.do === "mail") return t("say.mail", { subject: q("subject") });
  return t(`say.${x.do}`, v);
}
const monthDay = (d) => d === 32 ? t("flow.day_last") : t("flow.day_n", { n: num(d) });
function scheduleText(w) {
  if (w.every === "none") return t("when.none");
  if (w.every === "other") return w.cron;
  return t(`when.${w.every}`, { time: comma([w.time, ...w.more]), day: [w.day, ...w.also].map(monthDay).join(t("when.and")), days: comma(w.days.map((d) => t(`day.${d}`))) });
}
const countText = (c, notes) => comma([...["move", "copy", "write", "zip", "trash"].filter((k) => c[k]).map((k) => t(`count.${k}`, { n: num(c[k]) })), notes && counted("count.note", notes)].filter(Boolean)) || t("count.none");
function params(p) {
  const out = { ...p };
  for (const k of ["have", "missing", "extra", "left", "steps"]) if (Array.isArray(out[k])) out[k] = out[k].length ? out[k].map((x) => t("common.quote", { text: x })).join(t("common.comma")) : t("common.nothing");
  if (typeof out.place === "string") { const [f, n] = out.place.split(/:(?=\d+$)/); out.place = f ? t("say.place", { file: f, line: n }) : ""; }
  return out;
}
/** Why it stopped, what can be done, and buttons for what the program can mend by itself. */
function trouble(error, flow, onFix) {
  const code = error.code.replace(/^flow\./, ""), problem = error.code.startsWith("flow."), p = params({ field: error.params.field && flow ? field(flow.steps.find((x) => x.id === error.step)?.do, error.params.field) : "", ...error.params });
  const step = flow?.steps.find((x) => x.id === error.step), help = `fix.${code}`;
  return el(".note.bad.trouble", step && el("p.small", t("error.at", { step: t(`do.${step.do}`) })), el("p", el("b", problem ? t(`problem.${code}`, p) : errorText(code, p))), p.left && error.params.left.length > 0 && el("p", t("error.left", p)), has(help) && el("p", t(help, p)),
    onFix && error.fixes?.length > 0 && el(".row", { style: "margin-top:8px" }, error.fixes.map((x) => el("button.primary", { type: "button", onclick: act(() => onFix(x)) }, t(`mend.${x.code}`, x)))));
}
function mend(flow, x) {
  const next = structuredClone(flow);
  next.steps.find((s) => s.id === x.step).set[x.field] = x.value;
  return next;
}

// ---------------------------------------------------------------- the flows
const STATE = { waiting: "warn", done: "ok", failed: "bad", error: "bad", undone: "plain", dropped: "plain", nothing: "plain", running: "warn" };
const stateTag = (r) => el(`span.tag.${STATE[r.state] || "plain"}`, t(`state.${r.state}`));
async function flowsPage() {
  const d = await api(`/api/home?lang=${lang}`), box = el(".stack", { style: "gap:18px" });
  const folder = (id) => d.folders.find((f) => f.id === id);
  const card = (f) => {
    const on = f.flow.schedule && el("label.check.small", el("input", { type: "checkbox", checked: f.active, onchange: act(async (e) => { try { await put(`/api/flows/${f.id}`, { active: e.target.checked }); } finally { reload(); } }) }), t("flows.active"));
    return el("section.panel.flow-card", { "data-flow": f.id }, el(".row.between", el(".row", el("a.name", { href: `#flow/${f.id}` }, f.flow.name || t("flow.unnamed")), sampleTag(f)), el(`span.tag.${f.problems.length ? "bad" : f.rehearsed ? "ok" : "plain"}`, t(f.problems.length ? "flows.problems" : f.rehearsed ? "flows.rehearsed" : "flows.not_rehearsed"))),
      el(".chips", f.flow.steps.map((x) => el(`span.chip${x.when === "else" ? ".else" : ""}`, t(`do.${x.do}`)))),
      el(".row.between.small.muted", el("span", t("flows.in", { folder: folder(f.folder)?.name || "?" }), " · ", scheduleText(f.when), f.next && ` · ${t("flows.next", { when: when(f.next) })}`), on));
  };
  box.append(...[
    el(".row.between", el("p.lead", { style: "margin:0" }, t("flows.lead")), el("a.button.go", { href: "#make" }, t("nav.make"))),
    d.recovered > 0 && el(".note.warn", t("flows.recovered")),
    d.waiting.length > 0 && el("section.panel.waiting", el("h2", t("flows.waiting", { n: num(d.waiting.length) })), d.waiting.map((r) => el(".line", el("div", el("b", r.name), " ", sampleTag(r), el("p.small.muted", `${t(`by.${r.by}`)} ${when(r.at)} · ${countText(r.counts, r.notes.length)}`)), el("a.button", { href: `#run/${r.id}` }, t("flows.look"))))),
    d.flows.length ? el(".cards", d.flows.map(card)) : el("section.panel.empty", el("p", t("flows.none")), el("a.button", { href: "#make" }, t("nav.make"))),
    d.recent.length > 0 && el("section.panel", el("h2", t("flows.recent")), d.recent.map((r) => el(".line", el("div", el(".row", stateTag(r), el("a", { href: `#run/${r.id}` }, r.name), el("span.small.muted", when(r.finished || r.at))), r.state === "done" && r.notes.map((n) => el("p.notice", n.text)), r.error && el("p.small", errorText(r.error.code.replace(/^flow\./, ""), params(r.error.params)))))))].filter(Boolean));
  return box;
}

// ---------------------------------------------------------------- from words, or from a template
function folderSelect(folders, chosen) {
  return el("select", { "aria-label": t("flow.folder") }, folders.map((f) => el("option", { value: f.id, selected: f.id === chosen }, f.sample ? f.name : f.path)));
}
async function makePage() {
  const [home, templates] = await Promise.all([api(`/api/home?lang=${lang}`), api(`/api/templates?lang=${lang}`)]);
  const text = el("textarea.wish", { rows: 4, maxLength: 1500, "aria-label": t("make.text"), placeholder: t("make.placeholder") }), folder = folderSelect(home.folders), out = el(".stack", { "aria-live": "polite" });
  const create = async (flow, remarks) => {
    const f = await post("/api/flows", { flow, folder: Number(folder.value), lang });
    if (remarks) drafts.set(f.id, remarks);
    location.hash = `#flow/${f.id}`;
  };
  const useTemplate = (x) => { const s = home.folders.find((f) => f.sample); if (s && !text.value.trim()) folder.value = s.id; return create(x.flow); };
  const near = async () => { const best = await post("/api/near", { text: text.value, lang }); return best.filter((x, i) => !i || x.score > .12).map((x) => templates.find((y) => y.name === x.name)); };
  async function draft(confirmed = false) {
    if (!text.value.trim()) { text.focus(); return; }
    const chips = el(".chips"), state = el("p.muted.cursor", t("make.reading"));
    let again = false;
    out.replaceChildren(el("section.panel", state, chips));
    out.scrollIntoView({ block: "nearest" });
    for await (const e of lines("/api/draft", { text: text.value, folder: Number(folder.value), lang, confirmed })) {
      if (e.type === "route") state.textContent = t("make.writing", { model: e.model });
      if (e.type === "step") { state.textContent = t("make.steps"); chips.append(el("span.chip", t(`do.${e.do}`))); }
      if (e.type === "again") { state.textContent = t("make.again"); chips.replaceChildren(); }
      if (e.type === "confirm") { if (await confirmSend(e)) again = true; else out.replaceChildren(el(".note", t("error.not_sent"))); }
      if (e.type === "result") { await create(e.flow, { ...e.remarks, model: e.model }); return; }
      if (e.type === "error") {
        const some = await near();
        out.replaceChildren(el("section.panel", el(".note.warn", el("p", errorText(e.code, e.params)), el("p", t("make.no_ai"))), el(".cards", { style: "margin-top:14px" }, some.map(card))));
        out.scrollIntoView({ block: "nearest" });
      }
    }
    if (again) await draft(true);
  }
  const card = (x) => el("button.template", { type: "button", onclick: act(() => useTemplate(x)) }, el("b", x.flow.name), el(".chips", x.flow.steps.map((s) => el(`span.chip${s.when === "else" ? ".else" : ""}`, t(`do.${s.do}`)))), el("span.small.muted", x.flow.say));
  const file = el("input", { type: "file", accept: ".json", hidden: true, onchange: act(async () => { const f = file.files[0]; file.value = ""; if (!f) return; let flow; try { flow = JSON.parse(await f.text()); } catch { toast(t("error.flow_broken")); return; } await create(flow); }) });
  return el(".stack", { style: "gap:18px" }, el("section.panel", el(".stack", el("label.field", el("span", t("make.text")), text),
    el(".examples", el("span.small.muted", t("make.examples")), templates.slice(0, 4).map((x) => el("button.quiet.small", { type: "button", onclick: () => { text.value = x.flow.say; const s = home.folders.find((f) => f.sample); if (s) folder.value = s.id; text.focus(); } }, x.flow.say))),
    el(".row.between", el("label.row.small", t("flow.folder"), folder), el("button.primary", { type: "button", onclick: act(() => draft()) }, t("make.go"))), el("p.small.muted", t("make.sent")))),
    out, el("h2", t("make.templates")), el("p.muted", t("make.templates_text")), el(".cards", templates.map(card)),
    el(".row", el("button", { type: "button", onclick: act(() => create({ name: t("flow.unnamed"), steps: [{ id: "s1", do: "find" }] })) }, t("make.empty")), file, el("button.quiet", { type: "button", onclick: () => file.click() }, t("make.file"))));
}

// ---------------------------------------------------------------- one flow
async function flowPage(arg) {
  let f;
  try { f = await api(`/api/flows/${arg}`); } catch (e) { if (e.code !== "flow_missing") throw e; return el("section.panel.empty", el("p", t("flow.gone")), el("a.button", { href: "#flows" }, t("flow.back"))); }
  const [folders, look] = await Promise.all([api(`/api/folders?lang=${lang}`), api(`/api/folders/${f.folder}/look`).catch(() => ({ folders: [], heads: [], files: [], count: 0 }))]);
  const flow = f.flow, remarks = drafts.get(f.id), byId = (id) => flow.steps.find((x) => x.id === id);
  let chosen = flow.steps[0]?.id, queue = Promise.resolve(), saves = 0, rehearsal = null;
  const picture = el(".scroll.canvas"), editor = el("section.panel.editor"), notes = el(".stack"), gates = el("section.panel.gates"), result = el(".stack", { style: "gap:16px" }), plan = el("span.small.muted");

  // one save after the other; the answer never redraws the field that a person is typing in
  function save(body = { flow }) {
    saves++;
    const sent = structuredClone(body);
    queue = queue.catch(() => {}).then(async () => { try { f = { ...await put(`/api/flows/${f.id}`, sent), flow }; } finally { saves--; } if (!saves) whenCalm(() => { drawPicture(); drawGates(); }); });
    return queue;
  }
  // leaving a field and pressing something else are one movement: nothing is drawn anew before the button is let go
  function change(fn, whole) {
    fn();
    rehearsal = null;
    whenCalm(() => { result.replaceChildren(); drawPicture(); if (whole) drawEditor(); });
    save().catch(report);
  }
  const pick = (id) => { chosen = id; drawPicture(); drawEditor(); };

  function drawPicture() {
    const bad = new Set(f.problems.map((p) => p.step)), left = picture.scrollLeft;
    picture.replaceChildren(flow.steps.length ? diagram(flow.steps, (x) => ({ title: t(`do.${x.do}`), text: sentence(x), selected: x.id === chosen, tone: bad.has(x.id) ? "bad" : "", tag: remarks?.guessed.includes(x.id) ? t("flow.guessed") : "", tagTone: "warn", onclick: () => pick(x.id) }), picture.clientWidth || 480) : el("p.empty", t("problem.no_steps")));
    picture.scrollLeft = left;
  }
  const list = (id, values) => el("datalist", { id }, values.map((v) => el("option", { value: v })));
  function input(x, name, spec) {
    const v = x.set[name], label = field(x.do, name), set = (value) => change(() => { x.set[name] = value; }), aria = { "aria-label": label };
    if (spec.kind === "bool") return el("label.check", el("input", { type: "checkbox", checked: v, onchange: (e) => set(e.target.checked) }), label);
    let node;
    if (spec.kind === "choice") node = el("select", { ...aria, onchange: (e) => change(() => { x.set[name] = e.target.value; }, ["op", "what", "how"].includes(name)) }, spec.choices.filter((c) => !(x.do === "check" && name === "op") || [">=", "<="].includes(c)).map((c) => el("option", { value: c, selected: c === v }, t(`choice.${name}.${c}`))));
    else if (spec.kind === "text") node = el("textarea", { ...aria, rows: 5, maxLength: 4000, onchange: (e) => set(e.target.value) }, v);
    else if (["int", "number"].includes(spec.kind)) node = el("input", { ...aria, type: "number", value: v ?? "", min: spec.kind === "int" ? 1 : undefined, step: spec.kind === "int" ? 1 : "any", onchange: (e) => set(e.target.value === "" ? (spec.kind === "int" ? null : 0) : Number(e.target.value)) });
    else if (spec.kind === "columns") node = el("input", { ...aria, type: "text", value: comma(v), list: "heads", maxLength: 300, onchange: (e) => set(e.target.value.split(/[、,，;；]/).map((c) => c.trim()).filter(Boolean)) });
    else node = el("input", { ...aria, type: "text", value: v, maxLength: 300, list: ["folder", "place"].includes(spec.kind) ? "folders" : spec.kind === "column" ? "heads" : null, onchange: (e) => set(e.target.value) });
    const words = { name: ["rename", "move", "copy"].includes(x.do) ? ["{today}", "{yyyymmdd}", "{name}", "{n}", "{file_date}"] : ["{today}", "{yyyymmdd}", "{last_yyyymm}", "{last_month_name}"], place: ["{file_month}", "{file_month_name}", "{file_year}", "{today}", "{ext}"], text: x.do === "mail" || x.do === "note" ? ["{count}", "{table}", "{list}", "{made}"] : [] }[spec.kind] || [];
    const chips = words.length > 0 && el(".tokens", words.map((w) => el("button.token", { type: "button", title: w, onclick: () => { const at = node.selectionStart ?? node.value.length; node.setRangeText(w, at, node.selectionEnd ?? at, "end"); node.dispatchEvent(new Event("change")); node.focus(); } }, t(`token.${w.slice(1, -1)}`))));
    return el("label.field", el("span", label), node, has(`hint.${x.do}.${name}`) && el("span.small.muted", t(`hint.${x.do}.${name}`)), chips);
  }
  const hidden = (x, name) => name === "unit" && !x.set.older && !x.set.newer || x.do === "check" && name === "column" && x.set.what !== "total" || x.do === "keep" && name === "value" && ["empty", "not_empty"].includes(x.set.op) || x.do === "sum" && x.set.how === "count" && ["columns", "odd"].includes(name);
  function drawEditor() {
    const x = byId(chosen);
    if (!x) { editor.replaceChildren(el("h2", t("flow.add_first")), el(".row", adder(null))); return; }
    const from = x.from ? el("p.small.quote", t("flow.from"), " ", el("q", x.from)) : remarks?.guessed.includes(x.id) ? el(".note.warn.small", t("flow.guessed_text")) : null;
    const wrong = f.problems.filter((p) => p.step === x.id), names = Object.entries(info.spec[x.do]), basic = names.filter(([k]) => !["clash", "gaps", "odd", "mark", "unit"].includes(k) || k === "unit"), more = names.filter(([k]) => ["clash", "gaps", "odd", "mark"].includes(k));
    const others = flow.steps.filter((y) => y.id !== x.id), checks = x.after.some((a) => byId(a)?.do === "check");
    editor.replaceChildren(...[el(".row.between", el("h2", t(`do.${x.do}`)), el("button.quiet.danger", { type: "button", onclick: () => change(() => remove(x), true) }, t("common.delete"))), el("p.small.muted", t(`do.${x.do}_help`)), from,
      wrong.map((p) => el(".note.bad.small", t(`problem.${p.code}`, params({ ...p, field: p.field ? field(x.do, p.field) : "" })))),
      el(".stack.fields", basic.filter(([k]) => !hidden(x, k)).map(([k, spec]) => input(x, k, spec))),
      more.filter(([k]) => !hidden(x, k)).length > 0 && el("details", el("summary.small", t("flow.more")), el(".stack", more.filter(([k]) => !hidden(x, k)).map(([k, spec]) => input(x, k, spec)))),
      others.length > 0 && el("details", el("summary.small", t("flow.after")), el(".stack", { style: "gap:6px" }, others.map((y) => el("label.check.small", el("input", { type: "checkbox", checked: x.after.includes(y.id), onchange: (e) => change(() => { x.after = e.target.checked ? [...x.after, y.id] : x.after.filter((a) => a !== y.id); if (!x.after.some((a) => byId(a)?.do === "check")) x.when = "ok"; }, true) }), `${t(`do.${y.do}`)}${t("common.colon")}${sentence(y)}`)))),
      checks && el("label.field", el("span", t("flow.way")), el("select", { "aria-label": t("flow.way"), onchange: (e) => change(() => { x.when = e.target.value; }) }, ["ok", "else"].map((w) => el("option", { value: w, selected: x.when === w }, t(`way.${w}_long`))))),
      el(".add", el("b.small", t("flow.add")), el(".row", adder(x)))].flat().filter(Boolean));
  }
  function adder(x) {
    const kind = el("select", { "aria-label": t("flow.add") }, Object.keys(info.spec).map((d) => el("option", { value: d }, t(`do.${d}`))));
    return [kind, el("button", { type: "button", onclick: () => {
      const id = `s${Math.max(0, ...flow.steps.map((s) => Number(s.id.slice(1)) || 0)) + 1}`, set = Object.fromEntries(Object.entries(info.spec[kind.value]).map(([k, v]) => [k, v.kind === "bool" ? false : v.kind === "columns" ? [] : v.kind === "int" ? null : v.kind === "number" ? 1 : v.kind === "choice" ? { clash: "number", unit: "day", op: kind.value === "check" ? ">=" : "=" }[k] ?? v.choices[0] : k === "names" ? "*" : ""]));
      change(() => {
        const step = { id, do: kind.value, after: x ? [x.id] : [], when: "ok", set, from: "" };
        // between this step and the one that follows it, unless the way forks here
        if (x && x.do !== "check") for (const y of flow.steps) if (y.after.includes(x.id)) y.after = y.after.map((a) => a === x.id ? id : a);
        flow.steps.splice(x ? flow.steps.indexOf(x) + 1 : 0, 0, step);
        chosen = id;
      }, true);
    } }, t("flow.add_do"))];
  }
  function remove(x) {
    for (const y of flow.steps) if (y.after.includes(x.id)) { y.after = [...new Set(y.after.flatMap((a) => a === x.id ? x.after : [a]))]; if (x.do === "check") y.when = "ok"; }
    flow.steps.splice(flow.steps.indexOf(x), 1);
    chosen = (x.after.map(byId).find(Boolean) || flow.steps[0])?.id;
  }

  // -- the three gates
  function drawGates() {
    const wrong = f.problems.length;
    const gate = (n, name, text, button, done) => el(`.gate${done ? ".done" : ""}`, el("span.no", done ? "✓" : String(n)), el("div", el("b", t(name)), el("p.small.muted", t(text))), button);
    gates.replaceChildren(gate(1, "gate.rehearse", "gate.rehearse_text", el(`button${f.rehearsed ? "" : ".primary"}`, { type: "button", disabled: wrong > 0, onclick: act(async (e) => { const b = e.currentTarget; b.textContent = t("gate.rehearsing"); await queue; rehearsal = await post(`/api/flows/${f.id}/rehearse`); f = { ...await api(`/api/flows/${f.id}`), flow }; drawGates(); drawRehearsal(); }) }, t(f.rehearsed ? "gate.rehearse_again" : "gate.rehearse_do")), f.rehearsed),
      gate(2, "gate.look", "gate.look_text", el(`button${f.rehearsed ? ".primary" : ""}`, { type: "button", disabled: !f.rehearsed || wrong > 0, onclick: act(async () => { await queue; const r = await post(`/api/flows/${f.id}/preview`); location.hash = `#run/${r.id}`; }) }, t("gate.look_do"))),
      gate(3, "gate.agree", "gate.agree_text"));
    active.disabled = !flow.schedule || !f.rehearsed;
    active.checked = f.active;
    plan.textContent = f.active && f.next ? t("flows.next", { when: when(f.next) }) : !flow.schedule ? "" : f.rehearsed ? t("flow.off") : t("flow.rehearse_first");
    notes.replaceChildren(...[wrong > 0 && el(".note.bad", el("b", counted("flow.wrong", wrong)), el("ul", f.problems.map((p) => el("li", p.step ? el("button.quiet.small", { type: "button", onclick: () => pick(p.step) }, `${t(`do.${byId(p.step)?.do || "find"}`)}${t("common.colon")}${t(`problem.${p.code}`, params({ ...p, field: p.field ? field(byId(p.step)?.do, p.field) : "" }))}`) : t(`problem.${p.code}`))))),
      remarks && el(`.note${remarks.guessed.length || remarks.cannot.length || remarks.open.length ? ".warn" : ".ok"}.draft`, el("b", t("draft.title", { model: remarks.model })), el("ul", el("li", remarks.guessed.length ? counted("draft.guessed", remarks.guessed.length) : t("draft.all_quoted")), remarks.cannot.map((c) => el("li", t("draft.cannot", { text: c }))), remarks.open.map((c) => el("li", t("draft.open", { text: c }))), remarks.odd.length > 0 && el("li", t("draft.odd"))))].filter(Boolean));
  }
  const fix = async (x) => { Object.assign(flow, mend(flow, x)); chosen = x.step; drawPicture(); drawEditor(); await save(); rehearsal = await post(`/api/flows/${f.id}/rehearse`); f = { ...await api(`/api/flows/${f.id}`), flow }; drawGates(); drawRehearsal(); toast(t("flow.mended")); };
  function drawRehearsal() {
    if (!rehearsal) { result.replaceChildren(); return; }
    const r = rehearsal.result, before = new Set(rehearsal.before), after = new Set(rehearsal.after), moved = new Map(r.deeds.filter((d) => d.from && d.to && d.do === "move").map((d) => [d.to, d.from]));
    const files = (all, other, gone) => el("ul.files", all.map((n) => el(`li${other.has(n) ? "" : gone ? ".gone" : ".new"}`, n, !gone && moved.has(n) && el("span.small.muted", ` ← ${base(moved.get(n))}`))));
    const days = rehearsal.days.map((d) => el("tr", el("td", t(`day_of.${d.code}`)), el("td", el(`span.tag.${d.state === "error" ? "bad" : d.own.length ? "warn" : "ok"}`, t(d.state === "error" ? "outcome.stops" : d.state === "nothing" ? "outcome.nothing" : d.state === "other_way" ? "outcome.other_way" : "outcome.runs")), " ",
      d.own.length ? t("outcome.own", { names: comma(d.own) }) : d.error ? errorText(d.error.code.replace(/^flow\./, ""), params(d.error.params)) : d.names.length && d.code !== "no_files" ? t("outcome.names", { names: comma(d.names.map(base)) }) : t(d.state === "nothing" ? "outcome.nothing_text" : "outcome.as_planned")),
      el("td", d.error && d.error.fixes.map((x) => el("button.quiet.small", { type: "button", onclick: act(() => fix(x)) }, t(`mend.${x.code}`, x))))));
    result.replaceChildren(el("section.panel.rehearsal", el(".row.between", el("h2", t("reh.title")), el("span.tag.plain", t("reh.made_up"))), el("p.small.muted", t(rehearsal.like ? "reh.text_like" : "reh.text")),
      r.error ? trouble(r.error, flow, fix) : el(".stack", el(".pair", el("div", el("h3", t("reh.before")), files(rehearsal.before, after, true)), el("div", el("h3", t("reh.after")), files(rehearsal.after, before, false))),
        r.deeds.filter((d) => d.table).slice(0, 3).map((d) => el("div", el("h3", d.to), tableView(d.table))), r.notes.length > 0 && el("div", el("h3", t("do.note")), r.notes.map((n) => el("p.notice", n.text))),
        el(`.note.${rehearsal.undone ? "ok" : "bad"}`, t(rehearsal.undone ? "reh.undone" : "reh.not_undone")),
        days.length > 0 && el("div", el("h3", t("reh.days")), el("p.small.muted", t("reh.days_text")), el(".scroll", el("table.days", el("tbody", days))))),
      rehearsal.ok && el(".row", { style: "margin-top:14px;justify-content:flex-end" }, el("button.primary", { type: "button", onclick: () => gates.querySelectorAll("button")[1].click() }, t("gate.look_do")))));
    result.scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  }

  // -- the head: name, folder, time
  const name = el("input.flow-name", { type: "text", value: flow.name, maxLength: 80, "aria-label": t("flow.name"), onchange: act(async () => { flow.name = name.value; await save(); }) });
  const folder = folderSelect(folders, f.folder);
  folder.addEventListener("change", act(async () => { await save({ folder: Number(folder.value) }); reload(); }));
  const w = { ...f.when }, active = el("input", { type: "checkbox", onchange: act(async () => { try { await save({ active: active.checked }); } finally { drawGates(); } }) });
  const every = el("select", { "aria-label": t("flow.when") }, ["none", "day", "weekday", "week", "month", "month_end", "month_work", ...(w.every === "other" ? ["other"] : [])].map((e) => el("option", { value: e, selected: e === w.every }, t(`every.${e}`)))), rest = el("span.row");
  const setTime = act(async () => { const s = await post("/api/schedule", w); flow.schedule = s.cron; await save(); });
  function drawTime() {
    const time = el("input", { type: "time", value: w.time, max: "23:59", "aria-label": t("flow.time") });
    onDate(time, (v) => { if (v) { w.time = v; setTime(); } });
    const again = w.more.map((m, i) => { const x = el("input", { type: "time", value: m, max: "23:59", "aria-label": t("flow.time_more") }); onDate(x, (v) => { w.more = w.more.map((y, j) => j === i ? v : y).filter(Boolean); drawTime(); setTime(); }); return x; });
    const later = () => { const [h, m] = [w.time, ...w.more].sort().at(-1).split(":"); w.more = [...w.more, `${String((Number(h) + 4) % 24).padStart(2, "0")}:${m}`]; drawTime(); setTime(); };
    rest.replaceChildren(...[w.every === "week" && el(".days-pick", [1, 2, 3, 4, 5, 6, 0].map((d) => el("button.small", { type: "button", "aria-pressed": String(w.days.includes(d)), "aria-label": t(`day.${d}`), onclick: () => { const days = w.days.includes(d) ? w.days.filter((x) => x !== d) : [...w.days, d]; if (days.length) { w.days = days; drawTime(); setTime(); } } }, t(`day.${d}`)))),
      ...(w.every === "month" ? [w.day, ...w.also].map((d, i) => el("select", { "aria-label": t("flow.day"), onchange: (e) => { const all = [w.day, ...w.also]; all[i] = Number(e.target.value); [w.day, ...w.also] = [...new Set(all)].sort((a, b) => a - b); drawTime(); setTime(); } }, Array.from({ length: 32 }, (_, k) => el("option", { value: k + 1, selected: d === k + 1 }, monthDay(k + 1))))) : []), ...(["none", "other"].includes(w.every) ? [] : [time, ...again, w.more.length < 5 && el("button.quiet.small", { type: "button", onclick: later }, t("flow.time_add"))])].filter(Boolean));
  }
  every.addEventListener("change", () => { w.every = every.value; drawTime(); setTime(); });
  const minutes = el("input", { type: "number", min: 0, max: 1440, value: f.minutes ?? info.minutes.flow_run, "aria-label": t("flow.minutes"), style: "width:6em", onchange: act(async () => { await save({ minutes: Number(minutes.value) || 0 }); toast(t("common.saved")); }) });
  drawTime(); drawPicture(); drawEditor(); drawGates();
  return el(".stack", { style: "gap:16px" }, list("folders", look.folders), list("heads", look.heads), el(".row.between", el("a.small", { href: "#flows" }, t("flow.back")), el(".row", f.sample && sampleTag(f), el("button.quiet.small", { type: "button", onclick: () => get(`/api/flows/${f.id}/file`) }, t("flow.file")), el("button.quiet.danger.small", { type: "button", onclick: act(async () => { if (await confirmBox(t("flow.remove"), t("flow.remove_text", { name: flow.name }), t("common.delete"))) { await del(`/api/flows/${f.id}`); location.hash = "#flows"; } }) }, t("flow.remove")))),
    el("section.panel.head", name, el(".row", el("label.row.small", t("flow.folder"), folder)), el(".row", el("label.row.small", t("flow.when"), every), rest, el("label.check.small", active, t("flows.active")), plan), flow.say && el("p.small.quote", t("flow.say"), " ", el("q", flow.say))),
    notes, el(".bench", el("section.panel", el("h2", t("flow.picture")), picture), editor), gates, result, el("details.panel", el("summary.small", t("flow.minutes")), el(".row", minutes, el("span.small.muted", t("flow.minutes_text")))));
}
function tableView(x) {
  return el("div", el(".scroll", el("table.mini", el("thead", el("tr", x.heads.map((h) => el("th", h)))), el("tbody", x.rows.map((r) => el("tr", r.map((c) => el(`td${/^-?[\d,.]+$/.test(c) ? ".num" : ""}`, /^-?\d{4,}(\.\d+)?$/.test(c) && !c.startsWith("0") ? c.replace(/^-?\d+/, (n) => num(Number(n))) : c))))))), el("p.small.muted", x.count > x.rows.length ? t("table.first", { n: num(x.count), shown: num(x.rows.length) }) : counted("table.rows", x.count)));
}

// ---------------------------------------------------------------- what would move, and what has moved
async function runPage(arg) {
  let r;
  try { r = await api(`/api/runs/${arg}`); } catch (e) { if (e.code !== "run_missing") throw e; return el("section.panel.empty", el("p", t("run.gone")), el("a.button", { href: "#runs" }, t("nav.runs"))); }
  const box = el(".stack", { style: "gap:16px" });
  const run = async (call) => { try { r = await call(); } catch (e) { report(e); r = await api(`/api/runs/${r.id}`); if (e.code === "plan_changed") r.changed = true; } draw(); scrollTo(0, 0); };
  const agree = act(async () => {
    if (!await dialog(t("run.agree"), el(".stack", el("p", t("run.agree_text", { folder: r.path })), el("p.big-count", countText(r.counts, r.notes.length)), el("p.small.muted", t("run.agree_undo", { n: num(info.keep_days) }))), [{ label: t("common.cancel"), value: false }, { label: t("run.go"), value: true, primary: true }])) return;
    await run(() => post(`/api/runs/${r.id}/approve`, { digest: r.digest }));
  });
  const undo = act(async () => { if (await confirmBox(t("run.undo"), t("run.undo_text"), t("run.undo"), false)) await run(() => post(`/api/runs/${r.id}/undo`)); });
  const again = async () => { const n = await post(`/api/flows/${r.flow_id}/preview`); location.hash = `#run/${n.id}`; };
  const fix = async (x) => { const f = await api(`/api/flows/${r.flow_id}`); await put(`/api/flows/${r.flow_id}`, { flow: mend(f.flow, x) }); const reh = await post(`/api/flows/${r.flow_id}/rehearse`); if (!reh.ok) { location.hash = `#flow/${r.flow_id}`; return; } toast(t("flow.mended")); await again(); };
  const row = (d) => {
    const more = d.table ? tableView(d.table) : d.inside ? el("ul.files", d.inside.slice(0, 100).map((i) => el("li", i[1]))) : d.text !== undefined ? el("pre.text", d.mail?.to ? `${d.mail.to}\n${d.text}` : d.text) : null;
    return el("tr", el("td", el(`span.tag.${d.do === "trash" ? "bad" : d.over ? "warn" : "plain"}`, t(d.over ? "deed.replace" : `deed.${d.do}`))), el("td.path", d.from ? [el("span", d.from), el("span.small.muted", ` ${size(d.size)}`)] : d.inside ? counted("run.from_files", d.inside.length) : t(d.mail ? "run.new_mail" : d.table ? "run.new_table" : "run.new_text")), el("td.arrow", d.to ? "→" : ""), el("td.path", d.to ? el("b", d.to) : el("span.muted", t("deed.away")), more && el("details", { open: r.result.deeds.length < 6 && (!!d.table || !!d.mail) }, el("summary.small", t("run.contents")), more)));
  };
  function draw() {
    const steps = r.flow.steps, deeds = r.result.deeds, still = steps.filter((x) => x.do === "find").map((x) => r.result.steps[x.id]).filter((s) => s?.left);
    const headline = { waiting: "run.waiting", done: "run.done", undone: "run.undone", failed: "run.failed", error: "run.error", nothing: "run.nothing", dropped: "run.dropped", replaced: "run.replaced", running: "run.running" }[r.state];
    const left = [...new Set(still.flatMap((s) => s.left))].filter((n) => !deeds.some((d) => d.from === n));
    const buttons = () => el(".row.verdict", el("button.primary", { type: "button", onclick: agree }, t("run.go")), el("button", { type: "button", onclick: act(() => run(() => post(`/api/runs/${r.id}/drop`))) }, t("run.drop")), el("span.small.muted", t("run.nothing_yet")));
    const tone = { done: "ok", undone: "ok", failed: "bad", error: "bad", waiting: "warn" }[r.state];
    box.replaceChildren(...[el(".row.between", el("a.small", { href: `#flow/${r.flow_id}` }, t("run.to_flow", { name: r.name })), sampleTag(r)),
      r.changed && el(".note.bad", el("b", errorText("plan_changed")), el("p", t("fix.plan_changed"))),
      el(`section.panel.verdict-box${tone ? `.${tone}` : ""}`, el(".row.between", el("h2.headline", t(headline)), el(".row", stateTag(r), el("span.small.muted", when(r.finished || r.at)))), el("p.big-count", countText(r.counts, r.notes.length)), el("p.small.muted.path", r.path),
        r.error && trouble(r.error, r.flow, ["error"].includes(r.state) ? fix : null), r.state === "waiting" && buttons(),
        r.state === "done" && el(".row.verdict", el("button", { type: "button", disabled: !r.kept, onclick: undo }, t("run.undo")), el("span.small.muted", t(r.kept ? "run.undo_until" : "run.undo_gone", { n: num(info.keep_days) }))),
        r.state === "undone" && (r.left.length ? el(".note.warn", el("b", t("run.left")), el("ul", r.left.map((x) => el("li", t(`left.${x.code}`, x), x.kept && el("p.small.muted.path", t("run.copy_at", { path: x.kept })))))) : el("p", t("run.as_before"))),
        ["error", "nothing", "failed", "dropped"].includes(r.state) && el(".row.verdict", el("button", { type: "button", onclick: act(again) }, t("run.look_again")))),
      r.notes.length > 0 && el("section.panel", el("h2", t(r.state === "done" ? "run.notices" : "run.notices_would")), r.notes.map((n) => el("p.notice", n.text))),
      deeds.length > 0 && el("section.panel", el("h2", t(r.state === "done" ? "run.moved" : "run.would_move")), steps.map((x) => [x, deeds.filter((d) => d.step === x.id)]).filter(([, l]) => l.length).map(([x, l]) => el(".deeds", el("h3", ["mail", "note"].includes(x.do) ? t(`do.${x.do}`) : `${t(`do.${x.do}`)}${t("common.colon")}${sentence(x)}`), el(".scroll", el("table.deed-table", el("tbody", l.slice(0, 200).map(row)))), l.length > 200 && el("p.small", t("run.more", { n: num(l.length - 200) })))),
        r.state === "waiting" && deeds.length > 6 && buttons()),
      left.length > 0 && el("details.panel", el("summary", t("run.untouched", { n: num(left.length) })), el("ul.files", left.slice(0, 100).map((n) => el("li", n)))),
      Object.keys(r.result.steps).length > 0 && el("section.panel", el("h2", t("run.steps")), el(".scroll.canvas", diagram(steps, (x) => { const s = r.result.steps[x.id] || {}; return { title: t(`do.${x.do}`), text: seen(x, s), tone: { done: "good", error: "bad", skipped: "off", wait: "off", idle: "off" }[s.state] || "", tag: s.state === "done" ? "" : t(`step.${s.state || "wait"}`), tagTone: s.state === "error" ? "bad" : "plain" }; }, 940)))].filter(Boolean));
  }
  function seen(x, s) {
    if (!["done", "idle"].includes(s.state)) return sentence(x);
    if (x.do === "find") return t("seen.find", { n: num(s.n), of: num(s.of) });
    if (x.do === "read") return counted("seen.read", s.n, { rows: num(s.rows || 0) }) + (s.notes || []).map(([, p]) => counted("seen.totals", p.n)).join("");
    if (["keep", "dedupe", "sort", "sum"].includes(x.do)) return t("seen.rows", { n: num(s.n), of: num(s.of || 0) });
    if (x.do === "check") return t(s.holds ? "seen.holds" : "seen.not", { n: num(Number(s.n)), limit: num(Number(s.limit)), op: t(`choice.op.${s.op}`) });
    return t("seen.n", { n: num(s.n || 0) });
  }
  draw();
  return box;
}

async function runsPage() {
  const all = await api(`/api/runs?lang=${lang}`);
  return el(".stack", el("p.lead", { style: "margin:0" }, t("runs.lead", { n: num(info.keep_days) })), el("section.panel", all.length ? el(".scroll", el("table", el("thead", el("tr", el("th", t("runs.when")), el("th", t("runs.flow")), el("th", t("runs.state")), el("th", t("runs.what")))), el("tbody", all.map((r) => el("tr", el("td.date", when(r.at)), el("td", el("a", { href: `#run/${r.id}` }, r.name), " ", sampleTag(r)), el("td", stateTag(r)), el("td", countText(r.counts, r.notes.length))))))) : el("p.empty", t("runs.none"))));
}

// ---------------------------------------------------------------- folders
async function foldersPage() {
  const all = await api(`/api/folders?lang=${lang}`), path = el("input", { type: "text", maxLength: 500, "aria-label": t("folders.path"), placeholder: info.windows ? "C:\\Users\\...\\Documents\\..." : "/home/.../documents", style: "flex:1 1 20em" });
  const add = async (p) => { await post("/api/folders", { path: p }); toast(t("folders.added")); reload(); };
  return el(".stack", { style: "gap:18px" }, el("p.lead", { style: "margin:0" }, t("folders.lead")),
    el("section.panel", all.length ? all.map((f) => el(".line", el("div", el(".row", el("b", f.name), sampleTag(f), !f.there && el("span.tag.bad", t("folders.not_there")), el("span.small.muted", counted("folders.flows", f.flows))), el("p.small.muted.path", f.path)), !f.sample && el("button.quiet.danger", { type: "button", "aria-label": `${f.name} ${t("folders.remove")}`, onclick: act(async () => { await del(`/api/folders/${f.id}`); reload(); }) }, t("folders.remove")))) : el("p.empty", t("folders.none"))),
    el("section.panel", el("h2", t("folders.add")), el(".row", el("button", { type: "button", onclick: act(async () => { const p = await browse(); if (p) await add(p); }) }, t("folders.browse")), path, el("button", { type: "button", onclick: act(async () => { if (path.value.trim()) await add(path.value); else path.focus(); }) }, t("folders.add_do"))), el("p.small.muted", { style: "margin-top:10px" }, t("folders.rules"))));
}
/** Choose a folder by clicking. The browser itself does not tell a page where a folder is. */
async function browse() {
  const list = el(".browse"), here = el("p.path.small");
  let at = "";
  const open = act(async (path) => {
    const d = await api(`/api/browse?path=${encodeURIComponent(path)}`);
    at = d.path;
    here.textContent = d.path;
    list.replaceChildren(...[d.up && el("button.quiet", { type: "button", onclick: () => open(d.up) }, `↑ ${t("folders.up")}`), ...d.drives.map((x) => el("button.quiet", { type: "button", onclick: () => open(x) }, x)), ...d.folders.map((x) => el("button.quiet", { type: "button", onclick: () => open(x.path) }, x.name)), !d.folders.length && el("p.muted", t("folders.empty"))].filter(Boolean));
  });
  await open("");
  return await dialog(t("folders.browse"), el(".stack", here, list), [{ label: t("common.cancel"), value: false }, { label: t("folders.choose"), value: true, primary: true }]) ? at : null;
}

// ---------------------------------------------------------------- settings
async function settingsExtra() {
  const there = (await api(`/api/folders?lang=${lang}`)).some((f) => f.sample);
  return [el("section.panel", el("h2", t("sample.title")), el("p.small.muted", { style: "margin-bottom:10px" }, t("sample.long")), el(".row", there && el("button", { type: "button", onclick: act(async () => { await del(`/api/samples?lang=${lang}`); reload(); }) }, t("sample.remove")), el("button.quiet", { type: "button", onclick: act(async () => { await post(`/api/samples?lang=${lang}`); toast(t("sample.back")); location.hash = "#flows"; }) }, t("sample.reset"))))];
}

addEventListener("error", (e) => report(e.error || e));
startApp({ name: "FlowForge AI", home: "flows", under: { flow: "flows", run: "runs" }, settings: settingsExtra, menu: [[null, ["flows", "make", "runs", "folders"]], ["nav.group_tool", ["models", "savings", "audit", "settings"]]],
  pages: (i) => { info = i; return { flows: flowsPage, make: makePage, flow: flowPage, run: runPage, runs: runsPage, folders: foldersPage }; } });
