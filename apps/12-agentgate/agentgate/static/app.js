import { act, api as call, ApiError, dialog, el, errorText, has, lang, locale, num, poll, report, t, toast, when, whenCalm } from "/ui/core.js";
import { answerBody, checkNote } from "/ui/answer.js";
import { reload, startApp } from "/ui/shell.js";
import { levelTag } from "/ui/ai.js";

let info, state = { waiting: 0, record_ok: true, name: "", pin: false, ai: false }, justStamped = 0;
const comma = (list) => list.join(t("common.comma"));
const LIVE = ["planned", "judged", "running"];

/** Like api of core.js, with the number of the stamp in the header when there is one. */
async function api(path, { pin, ...rest } = {}) {
  if (pin === undefined) return call(path, rest);
  const res = await fetch(path, { method: rest.method || "POST", body: JSON.stringify(rest.body ?? {}), headers: { "Content-Type": "application/json", "X-Pin": pin } }).catch(() => { throw new ApiError("server_gone"); });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new ApiError(data.error?.code || (res.status === 422 ? "bad_input" : "unknown"), data.error?.params || { code: res.status });
  return data;
}
const post = (path, body = {}, pin) => api(path, { method: "POST", body, pin });
const refreshState = async () => { state = await call("/api/state"); paintState(); };

/** Everything that only a person may do goes through here: the name for the stamp, and the number if one is set. */
async function asPerson(fn) {
  if (!state.name && !(await askName())) return null;
  let pin = "";
  if (state.pin) {
    const field = el("input", { type: "password", inputMode: "numeric", maxLength: 12, autocomplete: "off", "aria-label": t("pin.title") });
    if (!(await dialog(t("pin.title"), el(".stack", el("p", t("pin.ask")), field), [{ label: t("common.cancel"), value: false }, { label: t("common.ok"), value: true, primary: true }]))) return null;
    pin = field.value;
  }
  return fn(pin);
}
async function askName() {
  const field = el("input", { type: "text", maxLength: 40, "aria-label": t("name.title"), style: "width:100%" });
  if (!(await dialog(t("name.title"), el(".stack", el("p", t("name.text")), field), [{ label: t("common.cancel"), value: false }, { label: t("common.save"), value: true, primary: true }])) || !field.value.trim()) return false;
  await call("/api/settings", { method: "PUT", body: { name: field.value } });
  await refreshState();
  return true;
}

const toolKey = (r) => `tool.${r.app}.${r.tool ?? r.name}`;
const label = (r) => has(toolKey(r)) ? t(toolKey(r)) : (r.tool ?? r.name);
const appName = (key, name) => has(`appname.${key}`) ? t(`appname.${key}`) : name || key;
const argName = (k) => has(`arg.${k}`) ? t(`arg.${k}`) : k;
const colName = (k) => has(`col.${k}`) ? t(`col.${k}`) : has(`arg.${k}`) ? t(`arg.${k}`) : k;
const TONE = { read: "ok", write: "warn", send: "warn", danger: "bad", unknown: "bad", undo: "" };
const classTag = (c) => c ? el(`span.tag${TONE[c] ? `.${TONE[c]}` : ""}`, t(`class.${c}`)) : null;
const STATE = { done: "ok", waiting: "warn", missing: "warn", stopped: "bad", failed: "bad", refused: "", expired: "", unclear: "bad" };
const stateTag = (s) => el(`span.tag${STATE[s] ? `.${STATE[s]}` : ""}`, t(`status.${s}`));

// ---------------------------------------------------------------- results: always text, never markup
function marked(text, odd = []) {
  const hits = odd.filter((o) => text.includes(o)).sort((a, b) => b.length - a.length);
  if (!hits.length) return [text];
  const [first, ...rest] = hits, at = text.indexOf(first);
  return [...marked(text.slice(0, at), hits), el("mark.odd", first), ...marked(text.slice(at + first.length), rest.length ? hits : [first])];
}
const cell = (v, k) => v === null || v === undefined || v === "" ? "–" : typeof v === "boolean" ? (v ? "✓" : "×") : typeof v === "number" ? num(v, 2) : Array.isArray(v) ? (v.length ? comma(v.map((x) => typeof x === "object" ? JSON.stringify(x) : String(x))) : "–") : typeof v === "object" ? el("dl.specs", { style: "justify-content:start" }, Object.entries(v).flatMap(([a, b]) => [el("dt", colName(a)), el("dd", { style: "text-align:left" }, cell(b))])) : String(v);
function show(value, odd) {
  if (Array.isArray(value) && value.length && value.every((v) => v && typeof v === "object" && !Array.isArray(v))) {
    const keys = [...new Set(value.flatMap(Object.keys))];
    return el(".scroll", { tabindex: 0 }, el("table.rows", el("thead", el("tr", keys.map((k) => el(typeof value[0][k] === "number" ? "th.num" : "th", colName(k))))), el("tbody", value.slice(0, 200).map((v) => el("tr", keys.map((k) => el(typeof v[k] === "number" ? "td.num" : "td", typeof v[k] === "string" ? marked(v[k], odd) : cell(v[k]))))))));
  }
  if (Array.isArray(value)) return value.length ? el("ul", value.map((v) => el("li", cell(v)))) : el("p.muted", t("run.empty"));
  if (value && typeof value === "object") return el(".scroll", { tabindex: 0 }, el("table", el("tbody", Object.entries(value).map(([k, v]) => el("tr", el("th", { scope: "row" }, colName(k)), el("td", { style: "white-space:pre-wrap;overflow-wrap:anywhere;width:100%" }, typeof v === "string" ? marked(v, odd) : Array.isArray(v) && v.length && typeof v[0] === "object" ? show(v, odd) : cell(v)))))));
  return el("pre.text", { tabindex: 0 }, marked(String(value ?? "–"), odd));
}

// ---------------------------------------------------------------- the slip
const origins = (o, steps) => o && el(`span.tag${{ read: ".bad", ai: ".warn", you: ".ok" }[o.from] || ""}`, { title: t(`origin.${o.from}_text`) }, t(`origin.${o.from}`, { n: comma((o.steps || []).map((s) => num(s))) }));
function sealBox(r, run, pressed) {
  const s = r.stamps.at(-1), waiting = r.status === "waiting";
  if (s && s.used) {
    const d = new Date(s.at);
    return el(`.seal.done${pressed ? ".press" : ""}`, { role: "img", "aria-label": t("seal.done_label", { name: s.name, when: when(s.at) }) }, el("b", t("seal.done")), el("span", new Intl.DateTimeFormat(locale(), { year: "2-digit", month: "numeric", day: "numeric" }).format(d)), el("i", s.name));
  }
  if (r.status === "stopped") return el(".seal.no", t("seal.stopped"));
  if (r.status === "refused") return el(".seal.no", t("seal.refused"));
  if (!waiting) return el(".seal.none", t(r.class === "read" ? "seal.not_needed" : r.verdict?.free ? "seal.free" : "seal.later"));
  return null;
}
/** A small model takes the wrong day now and then. With the day of the week next to it, a person sees it. */
const weekday = (text) => /^\d{4}-\d{2}-\d{2}$/.test(text) && !Number.isNaN(Date.parse(text)) ? ` (${new Intl.DateTimeFormat(locale(), { weekday: "short", timeZone: "UTC" }).format(new Date(text))})` : "";
const figure = (k, v) => ["price", "expected"].includes(k) ? v.toLocaleString(locale(), { minimumFractionDigits: 2 }) : num(v, 2);
function valuesView(r) {
  const keys = Object.keys(r.args);
  if (!keys.length) return el("p.muted", t("slip.no_args"));
  return el(".values", keys.map((k) => { const text = typeof r.args[k] === "boolean" ? (r.args[k] ? "✓" : "×") : typeof r.args[k] === "object" ? JSON.stringify(r.args[k]) : typeof r.args[k] === "number" ? figure(k, r.args[k]) : String(r.args[k]); return el(".value", el(".head", el("span", argName(k)), r.class !== "undo" && origins(r.origin[k])), el(`.v${text.length > 160 || text.split("\n").length > 5 ? ".long" : ""}`, text.length > 160 ? { tabindex: 0 } : {}, text ? text + weekday(text) : "–")); }));
}
/** The fields for the arguments of a tool, made from its own description. */
function fields(schema, values = {}) {
  const inputs = {}, need = new Set(schema.required || []);
  const rows = Object.entries(schema.properties || {}).map(([k, p]) => {
    const v = values[k] ?? p.default ?? "", type = p.type;
    const input = type === "boolean" ? el("input", { type: "checkbox", checked: v === true }) : ["body", "text"].includes(k) || String(v).includes("\n") || String(v).length > 90 ? el("textarea", { rows: 6 }, typeof v === "object" ? JSON.stringify(v) : String(v)) : el("input", { type: "text", value: typeof v === "object" ? JSON.stringify(v) : String(v), inputMode: type === "integer" ? "numeric" : undefined });
    input.setAttribute("aria-label", argName(k));
    if (k === "date") input.placeholder = "2027-01-20";
    if (k === "time") input.placeholder = "14:00";
    inputs[k] = () => type === "boolean" ? input.checked : ["object", "array"].includes(type) ? JSON.parse(input.value || "null") : input.value;
    return el(type === "boolean" ? "label.check" : "label.field", type === "boolean" ? input : null, el("span", argName(k), need.has(k) ? el("span.small.muted", ` ${t("do.needed")}`) : null), type === "boolean" ? null : input);
  });
  const read = () => Object.fromEntries(Object.entries(inputs).map(([k, f]) => [k, f()]).filter(([k, v]) => v !== "" || need.has(k)));
  return { box: el(".form", rows), read };
}
function noteText(n, steps) {
  const step = steps?.get(n.step);
  return t(`note.${n.code}`, { to: comma(n.to || []), words: comma(n.words || []), step: step ? num(step) : "–", claimed: n.claimed ? t(`class.${n.claimed}`) : t("tools.nothing_said") });
}
function differs(before, after) {
  const old = new Set(before.split("\n")), fresh = new Set(after.split("\n"));
  return el(".diff", el("div", el("p.small.muted", t("slip.before")), el("pre", before.split("\n").flatMap((l) => [fresh.has(l) ? l : el("del", l), "\n"]))), el("div", el("p.small.muted", t("slip.after")), el("pre", after.split("\n").flatMap((l) => [old.has(l) ? l : el("ins", l), "\n"]))));
}
/** done(run) gets the new state of the whole run. edit: the slip is not drawn anew while a person writes in it. */
function slip(r, run, steps, done, edit, moved = false) {
  const waiting = r.status === "waiting", missing = r.status === "missing", undoable = r.verdict?.undoable, title = r.undo_of ? t("slip.undo_title", { name: label(run.requests?.find((x) => x.id === r.undo_of) || r) }) : label(r);
  const box = el(`section.slip.${r.status}`, { "aria-label": title, "data-id": r.id });
  const answer = (path, body, method = "POST") => async (pin = undefined) => { try { done(await api(`/api/requests/${r.id}${path}`, { method, body, pin })); } catch (e) { if (["content_changed", "stopped_now", "not_waiting"].includes(e.code)) done(await call(`/api/runs/${r.run}`)); throw e; } refreshState(); };
  const main = el(".main-part"), seal = el(".seal-part");
  const draw = () => {
    const facts = [[t("slip.who"), r.who || el("span.muted", t("slip.no_name"))], [t("slip.why"), r.why ? el("span", r.why, run.kind === "ai" || run.kind === "outside" ? el("span.small.muted", ` ${t("slip.why_ai")}`) : null) : el("span.muted", t("slip.no_why"))], [t("slip.what"), valuesView(r)]];
    if (r.preview !== null && !r.changed?.before) facts.push([t("slip.content"), el(".value", el(".v.long", { tabindex: 0 }, r.preview))]);
    if (!["read", "undo", ""].includes(r.class)) facts.push([t("slip.undo"), el("b", t(undoable ? "slip.undo_yes" : "slip.undo_no"))]);
    const notes = (r.verdict?.notes || []).filter((n) => !["can_undo", "cannot_undo"].includes(n.code)).sort((a, b) => ["stop", "warn", "info"].indexOf(a.weight) - ["stop", "warn", "info"].indexOf(b.weight));
    main.replaceChildren(...[
      el(".row.between", el(".row", el("span.no", num(r.pos)), el("span.title", title), classTag(r.class)), el(".row", r.level === "confidential" && levelTag("confidential"), r.undone_by ? el("span.tag", t("status.undone")) : stateTag(r.status))),
      r.app !== "office" && el("p.small.muted", appName(r.app)),
      moved && !r.changed && el(".note.bad", el("b", t("slip.moved"))),
      r.changed && el(".note.bad", el("b", t(r.changed.what === "tool" ? "slip.changed_tool" : "slip.changed"))), r.changed?.before && differs(r.changed.before, r.preview || ""),
      el("dl.facts", facts.flatMap(([k, v]) => [el("dt", k), el("dd", v)])),
      ["waiting", "stopped"].includes(r.status) && notes.length > 0 && el("ul.notes", notes.map((n) => el(`li.${n.weight}`, noteText(n, steps)))),
      ["failed"].includes(r.status) && el(".note.bad", r.error === "tool_said_no" ? t("run.tool_said_no", { text: String(r.result ?? "") }) : errorText(r.error, { app: appName(r.app), tool: r.tool })),
      r.status === "unclear" && el(".note.bad", t("run.unclear")), missing && el(".note.warn", t("run.missing")), r.status === "refused" && r.error && el("p", r.error),
      r.odd.length > 0 && el(".note.warn", el("b", t("run.odd", { n: num(r.odd.length) })), el("p.small", t("run.odd_text"))),
      r.status === "done" && r.result !== null && el(".result", el("p.small.muted", t("run.result")), show(r.result, r.odd))].filter(Boolean));
  };
  const editing = () => {
    edit.add(r.id);
    const f = fields(r.schema, r.args);
    main.replaceChildren(el(".row", el("span.no", num(r.pos)), el("span.title", title), classTag(r.class)), el("p.small.muted", t("slip.edit_text")), f.box,
      el(".row", el("button.primary", { type: "button", onclick: act(() => asPerson(async (pin) => { await answer("", { args: f.read() }, "PUT")(pin); edit.delete(r.id); })) }, t("slip.edit_done")), !missing && el("button.quiet", { type: "button", onclick: () => { edit.delete(r.id); draw(); } }, t("common.cancel"))));
  };
  draw();
  const mark = sealBox(r, run, justStamped === r.id);
  if (mark) { seal.append(mark); if (justStamped === r.id) justStamped = 0; }
  if (waiting) {
    const press = el("button.seal", { type: "button", disabled: !undoable, onclick: act(() => asPerson(async (pin) => { justStamped = r.id; try { await answer("/approve", { digest: r.digest, ack: true })(pin); } catch (e) { justStamped = 0; throw e; } })) }, t("seal.press"));
    seal.append(press);
    if (!undoable) seal.append(el("label.check.ack", el("input", { type: "checkbox", onchange: (e) => { press.disabled = !e.target.checked; } }), el("span", t("seal.ack"))));
  }
  if (waiting || missing) seal.append(el("button", { type: "button", onclick: editing }, t("slip.edit")), el("button.danger", { type: "button", onclick: act(() => answer("/refuse", {})()) }, t("slip.refuse")));
  if (r.can_undo) seal.append(el("button", { type: "button", onclick: act(() => asPerson(async (pin) => { const d = await post(`/api/requests/${r.id}/undo`, {}, pin); done(d); toast(d.undone ? t("run.undone") : t("run.tool_said_no", { text: d.said })); })) }, t("run.undo")));
  box.append(main, seal);
  if (missing) editing();
  return box;
}

// ---------------------------------------------------------------- pages
async function workPage() {
  const box = el(".stack.gap"), list = el("section.panel"), words = el("textarea", { rows: 2, maxLength: 1000, "aria-label": t("work.say"), placeholder: t("work.placeholder") });
  await refreshState();
  const note = el("div");
  const send = act(async () => {
    if (!words.value.trim()) { words.focus(); return; }
    note.replaceChildren(el("p.muted.cursor", { role: "status" }, t("work.thinking")));
    try { location.hash = `#run/${(await post("/api/say", { words: words.value, lang })).run}`; } catch (e) { note.replaceChildren(el(".note.warn", el("p", errorText(e.code, e.params)), el("p", t("work.no_ai"), " ", el("a", { href: "#tools" }, t("work.pick"))))); }
  });
  words.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); go.click(); } });
  const go = el("button.primary", { type: "button", onclick: send }, t("work.go"));
  const examples = [1, 2, 3, 4].map((n) => el("button", { type: "button", onclick: () => { words.value = t(`example.${n}`); words.focus(); } }, t(`example.${n}`)));
  const draw = async () => {
    const rows = await call("/api/runs");
    list.replaceChildren(el("h2", t("work.recent")), rows.length ? el("ul.runs", rows.slice(0, 12).map((r) => el("li", el("a", { href: `#run/${r.id}` }, el("b", runTitle(r)), el("span.small.muted", when(r.at)), el(".flow", r.steps.length ? r.steps.slice(-6).map((s) => el("span", `${label(s)} `, stateTag(s.status))) : el("span", t(r.note === "no_tool" ? "work.no_tool_short" : "run.no_steps"))))))) : el("p.muted", t("work.none")));
  };
  await draw();
  box.append(el("p.lead", t("work.lead")), el("section.panel.say", el("h2", t("work.say")), words, el(".row", go, el("a", { href: "#tools" }, t("work.pick"))), note, el("p.small.muted", t("work.examples")), el(".examples", examples)), list);
  let last = "";
  poll(box, 3000, async () => { const now = JSON.stringify([state.waiting]); if (now !== last) { last = now; const fresh = draw; whenCalm(() => fresh().catch(() => {})); } });
  return box;
}
const runTitle = (r) => r.words || (r.kind === "outside" ? t("run.outside") : t("run.by_hand"));

async function runPage(id) {
  const box = el(".stack.gap"), head = el("section.panel"), list = el(".stack", { style: "gap:14px" }), foot = el(".stack"), edit = new Set(), drawn = new Map();
  let run = await call(`/api/runs/${Number(id) || 0}`), headKey = "", answering = false;
  const paint = (next) => { if (next) run = next; whenCalm(draw); };
  function draw() {
    const steps = new Map(run.requests.map((r) => [r.id, r.pos])), key = JSON.stringify([run.state, run.secret_by, run.requests.length, run.busy, run.answer, answering, lang]);
    if (key !== headKey) {
      headKey = key;
      head.replaceChildren(...[el(".row.between", el(".row", el("h2", runTitle(run)), run.kind === "drill" && el("span.tag", t("run.drill"))), el("span.small.muted", when(run.at))),
        run.note === "no_tool" && el(".note.warn", { style: "margin-top:10px" }, el("p", t("run.no_tool")), el("a", { href: "#tools" }, t("work.pick"))),
        run.secret_by && el(".note.warn", { style: "margin-top:10px" }, t("run.has_secret", { step: num(steps.get(run.secret_by) || 0) })),
        run.kind === "outside" && el(".row", { style: "margin-top:10px" }, el("p.small.muted", { style: "flex:1 1 20em" }, t("run.outside_text")), run.state === "open" && el("button", { type: "button", onclick: act(() => asPerson(async (pin) => { await post(`/api/runs/${run.id}/close`, {}, pin); paint(await call(`/api/runs/${run.id}`)); })) }, t("run.close")))].filter(Boolean));
      const readable = run.requests.some((r) => r.status === "done" && r.class === "read"), a = run.answer;
      foot.replaceChildren(...[
        a && el("section.panel", el(".row.between", el("h2", t("answer.title")), el("span.small.muted", a.model)), el(".body", { style: "margin:8px 0" }, a.found ? answerBody(a.text, a.check.unknown_numbers) : t("ask.not_found")), a.found && checkNote(a.check), el("p.small.muted", { style: "margin-top:8px" }, a.sources.map((s) => `[${s.n}] ${t("answer.source", { step: num(s.pos), name: label({ app: s.tool.split(".")[0], tool: s.tool.split(".").slice(1).join(".") }) })}`).join("  "))),
        run.kind === "ai" && readable && !a && !run.busy && el(".row", el("button", { type: "button", disabled: answering, onclick: act(async () => { answering = true; paint(); try { const d = await post(`/api/runs/${run.id}/answer`); answering = false; paint(d); } catch (e) { answering = false; paint(); throw e; } }) }, t(answering ? "answer.busy" : "answer.do"))),
        ["manual", "ai"].includes(run.kind) && !run.busy && el(".row", el("a", { href: run.kind === "manual" ? `#tools/${run.id}` : "#tools" }, t(run.kind === "manual" ? "run.more" : "work.pick")), el("a", { href: "#work" }, t("run.new")))].filter(Boolean));
    }
    run.requests.forEach((r, n) => {
      const k = JSON.stringify([r, lang, steps.size]), had = drawn.get(r.id);
      if (had && (had.key === k || edit.has(r.id) && ["waiting", "missing"].includes(r.status) && !r.changed)) return;          // what a person is writing stays
      // values that changed under the eyes of the person, by somebody else: said, not only shown
      const moved = r.status === "waiting" && (had?.moved || !!had?.digest && had.digest !== r.digest && !edit.has(r.id));
      edit.delete(r.id);
      const node = slip(r, run, steps, paint, edit, moved);
      had ? had.node.replaceWith(node) : list.append(node);
      drawn.set(r.id, { key: k, node, moved, digest: r.status === "waiting" ? r.digest : "" });
      if (!had && n && n === run.requests.length - 1) requestAnimationFrame(() => node.scrollIntoView({ block: "nearest" }));
    });
  }
  draw();
  box.append(head, list, foot);
  poll(box, 900, async () => { if (run.busy || run.requests.some((r) => LIVE.includes(r.status)) || run.requests.some((r) => r.status === "waiting") || run.kind === "outside" && run.state === "open") paint(await call(`/api/runs/${run.id}`)); });
  return box;
}

async function waitPage() {
  const box = el(".stack.gap"), list = el(".stack", { style: "gap:14px" }), edit = new Set(), seen = new Map();
  let last = "";
  const moved = (r) => { const was = seen.get(r.id) || { digest: r.digest }, now = { digest: r.digest, moved: was.moved || was.digest !== r.digest }; seen.set(r.id, now); return now.moved; };
  const draw = async () => {
    const rows = await call("/api/waiting"), key = JSON.stringify([rows, lang]);
    if (key === last || edit.size) return;
    last = key;
    list.replaceChildren(...(rows.length ? rows.map((r) => el("div", el("p.small.muted", { style: "margin-bottom:4px" }, el("a", { href: `#run/${r.run}` }, runTitle({ words: r.words, kind: r.run_kind }))), slip(r, { kind: r.run_kind }, null, () => { edit.clear(); last = ""; draw().catch(report); }, edit, moved(r)))) : [el("section.panel.empty", t("wait.none"))]));
  };
  await draw();
  box.append(el("p.lead", t("wait.lead", { hours: num(info.hours) })), list);
  poll(box, 2000, () => new Promise((ok) => whenCalm(() => draw().then(ok, ok))));
  return box;
}

async function toolsPage(run) {
  const box = el(".stack.gap"), list = el(".stack", { style: "gap:16px" }), search = el("input", { type: "text", placeholder: t("tools.search"), "aria-label": t("tools.search"), style: "width:18em" });
  let apps = [];
  const words = (a, x) => [label({ app: a.key, name: x.name }), x.name, x.description, appName(a.key, a.name)].join(" ").toLowerCase();
  const draw = () => {
    const q = search.value.trim().toLowerCase();
    list.replaceChildren(...apps.map((a) => {
      const rows = a.tools.filter((x) => !q || words(a, x).includes(q)), open = rows.filter((x) => x.state !== "known");
      if (q && !rows.length) return null;
      return el("section.panel.flat.app-box", el(".row.between", el(".row", el("h2", appName(a.key, a.name)), a.key === info.office && el("span.tag", t("sample.tag"))), a.running ? el("span.tag.ok", t("tools.running")) : el("span.tag", t(a.error === "not_local" ? "tools.not_local" : "tools.not_running"))),
        !a.running && el("p.small.muted", t(a.error === "not_local" ? "tools.not_local_text" : "tools.not_running_text", { url: a.url })),
        open.length > 1 && el(".note.warn", el("p", t("tools.unchecked", { n: num(open.length) })), el("button", { type: "button", style: "margin-top:8px", "aria-label": `${appName(a.key, a.name)} ${t("tools.check_all")}`, onclick: act(() => checkAll(a, open)) }, t("tools.check_all"))),
        el("div", rows.map((x) => el(".tool-row", el("div", el(".row", el("b", label({ app: a.key, name: x.name })), classTag(x.class), x.free && el("span.tag", t("tools.free"))), (lang === "en" || !has(toolKey({ app: a.key, name: x.name }))) && el("p.small.muted", x.description)),
          el(".row", x.state !== "known" ? el("button", { type: "button", onclick: act(() => check(a, x)) }, t(x.state === "altered" ? "tools.check_again" : "tools.check")) : (a.key !== info.office || !x.claimed || x.class === "write" && x.claims.undo) && el("button.quiet", { type: "button", onclick: act(() => check(a, x)) }, t("tools.change")),
            el("a.button", { href: `#do/${a.key}.${x.name}${run ? `.${run}` : ""}`, "aria-label": `${label({ app: a.key, name: x.name })} ${t("tools.use")}` }, t("tools.use")))))));
    }).filter(Boolean));
  };
  async function check(a, x) {
    const ranks = ["read", "write", "send", "danger"], first = x.claimed && ranks.includes(x.claimed) ? ranks.indexOf(x.claimed) : 0, own = a.key === info.office && !!x.claimed;
    const pick = el("select", { "aria-label": t("tools.counts_as") }, ranks.slice(first).map((c) => el("option", { value: c, selected: c === (x.state === "known" ? x.class : x.claimed || "danger") }, t(`class.${c}`)))), free = el("input", { type: "checkbox", checked: x.free });
    const ok = await dialog(t("tools.check_title", { name: label({ app: a.key, name: x.name }) }), el(".stack", x.state === "altered" && el(".note.bad", t("tools.altered_text")), el("p.small.muted", t("tools.check_text")),
      el("dl.facts", el("dt", t("tools.says")), el("dd", x.claimed ? t(`class.${x.claimed}`) : t("tools.nothing_said")), el("dt", t("tools.describes")), el("dd", x.description || "–"), el("dt", t("tools.args")), el("dd.code", Object.keys(x.schema.properties || {}).join(", ") || "–")),
      !own && el("label.field", el("span", t("tools.counts_as")), pick), x.claims.undo && el("label.check", free, el("span", el("b", t("tools.free")), el("br"), el("span.small.muted", t("tools.free_text"))))),
    [{ label: t("common.cancel"), value: false }, { label: t("tools.check_done"), value: true, primary: true }]);
    if (!ok) return;
    await asPerson(async (pin) => { apps = await post("/api/tools/review", { app: a.key, tool: x.name, fingerprint: x.fingerprint, cls: own ? x.class : pick.value, free: free.checked && (own ? x.class : pick.value) === "write" }, pin); draw(); });
  }
  /** All tools of one app at once, each as it says itself. The ones that say nothing stay unchecked. */
  async function checkAll(a, open) {
    const said = open.filter((x) => x.claimed);
    if (!(await dialog(t("tools.check_title", { name: appName(a.key, a.name) }), el(".stack", el("p.small.muted", t("tools.check_text")), el(".scroll", el("table", el("tbody", open.map((x) => el("tr", el("td", el("b", label({ app: a.key, name: x.name })), el("p.small.muted", x.description)), el("td", x.claimed ? classTag(x.claimed) : t("tools.nothing_said")))))))),
      [{ label: t("common.cancel"), value: false }, { label: t("tools.check_all_done", { n: num(said.length) }), value: true, primary: true }]))) return;
    await asPerson(async (pin) => { for (const x of said) apps = await post("/api/tools/review", { app: a.key, tool: x.name, fingerprint: x.fingerprint, cls: x.claimed, free: false }, pin); draw(); });
  }
  apps = await call("/api/tools");
  draw();
  search.addEventListener("input", draw);
  box.append(el("p.lead", t("tools.lead")), el(".row", search, el("button", { type: "button", onclick: act(async () => { apps = await call("/api/tools?fresh=true"); draw(); toast(t("tools.looked")); }) }, t("tools.look"))), list,
    el("section.panel", el("h2", t("tools.outside")), el("p", t("tools.outside_text")), el("p.code", { style: "margin-top:8px" }, info.mcp)));
  return box;
}

async function doPage(arg) {
  const [app, name, run] = (arg || "").split("."), apps = await call("/api/tools"), a = apps.find((x) => x.key === app), x = a?.tools.find((y) => y.name === name);
  if (!x) return el("section.panel.empty", el("p", errorText(a && !a.running ? "app_stopped" : "tool_missing", { app: appName(app), tool: name || "" })), el("a.button", { href: "#tools" }, t("do.back")));
  const f = fields(x.schema), why = el("input", { type: "text", maxLength: 300, "aria-label": t("slip.why") });
  const go = act(async () => { if (!state.name && x.class !== "read" && !(await askName())) return; const r = await post("/api/ask", { app, tool: name, args: f.read(), why: why.value, lang, run: Number(run) || null }); refreshState(); location.hash = `#run/${r.run}`; });
  return el(".stack.gap", el("a.small", { href: `#tools${run ? `/${run}` : ""}` }, t("do.back")), el("section.panel", el(".row", { style: "margin-bottom:6px" }, el("h2", label({ app, name })), classTag(x.class), el("span.small.muted", appName(app, a.name))), el("p.small.muted", { style: "margin-bottom:14px" }, lang === "en" || !has(toolKey({ app, name })) ? x.description : ""),
    el(".form", f.box, el("label.field", el("span", t("slip.why"), el("span.small.muted", ` ${t("do.why_text")}`)), why), el(".row", el("button.primary", { type: "button", onclick: go }, t(x.class === "read" ? "do.go_read" : "do.go")), x.class !== "read" && el("span.small.muted", t("do.then"))))));
}

async function recordPage() {
  const box = el(".stack.gap"), head = el("section.panel"), table = el("section.panel");
  let d = await call("/api/record"), rows = d.rows, about = d.about;
  const what = (r) => { const a = about[r.request] || r.data; return a?.tool ? label({ app: a.app, tool: a.tool }) : r.data.words || ""; };
  const more = (r) => { const x = r.data; return comma([x.who || x.name, x.decision && t(`decision.${x.decision}`), x.error && (has(`note.${x.error}`) || has(`error.${x.error}`)) && t(`short.${has(`short.${x.error}`) ? x.error : "other"}`), x.class && !x.decision && t(`class.${x.class}`)].filter(Boolean)); };
  function draw() {
    const c = d.check, bad = new Set(c.broken.map((b) => b.seq)), open = c.open;
    const receipt = el("input", { type: "text", placeholder: "12-0123456789abcdef", "aria-label": t("record.receipt"), maxLength: 40, style: "width:17em" }), said = el("span", { role: "status" });
    head.replaceChildren(el(".row.between", el("h2", t("record.title")), el(`span.tag.${c.ok ? "ok" : "bad"}`, t(c.ok ? "record.whole" : "record.broken"))),
      el("p", { style: "margin-top:6px" }, t(c.ok ? "record.whole_text" : "record.broken_text", { n: num(c.count) })), ...[
        open.length > 0 && el("ul", open.slice(0, 8).map((b) => el("li", t(`record.what_${b.what}`, { n: num(b.seq) })))),
        c.ok && c.broken.length > 0 && el(".note.warn", { style: "margin-top:10px" }, t("record.known_break", { list: comma([...bad].slice(0, 8).map((n) => num(n))) })),
        c.no_head && el(".note.warn", { style: "margin-top:10px" }, t("record.no_head")),
        !c.ok && el(".row", { style: "margin-top:10px" }, el("button.danger", { type: "button", onclick: act(async () => { const note = el("input", { type: "text", maxLength: 300, "aria-label": t("record.reseal_note"), style: "width:100%" }); if (await dialog(t("record.reseal"), el(".stack", el("p", t("record.reseal_text")), el("label.field", el("span", t("record.reseal_note")), note)), [{ label: t("common.cancel"), value: false }, { label: t("record.reseal"), value: true, danger: true }])) await asPerson(async (pin) => { d = await post("/api/record/reseal", { note: note.value }, pin); rows = d.rows; about = d.about; draw(); refreshState(); }); }) }, t("record.reseal"))),
        el("dl.facts", { style: "margin-top:14px" }, el("dt", t("record.receipt")), el("dd", el("b.code", c.receipt || "–"), el("p.small.muted", t("record.receipt_text"))), el("dt", t("record.compare")), el("dd", el(".row", receipt, el("button", { type: "button", onclick: act(async () => { const { same } = await post("/api/record/compare", { receipt: receipt.value }); said.className = `tag ${same ? "ok" : "bad"}`; said.textContent = t(same ? "record.same" : "record.not_same"); }) }, t("record.compare_do")), said))),
        el(".row", { style: "margin-top:12px" }, el("a.button", { href: "/api/record/export.zip", download: "" }, t("record.export")), el("span.small.muted", t("record.export_text")))].filter(Boolean));
    table.replaceChildren(rows.length ? el(".scroll", el("table.chain", el("thead", el("tr", ["n", "when", "event", "what", "who", "print"].map((k) => el("th", t(`record.col_${k}`))))), el("tbody", rows.map((r) => el(`tr${bad.has(r.seq) ? ".bad" : ""}`, el("td.num", num(r.seq)), el("td.date", when(r.at)), el("td", t(`event.${r.kind}`)), el("td", about[r.request] ? el("a", { href: `#run/${about[r.request].run}` }, what(r)) : what(r) || "–"), el("td.small", more(r) || "–"), el("td.fp", { title: r.hash }, `${r.prev.slice(0, 6)} → ${r.hash.slice(0, 6)}`)))))) : el("p.empty", t("record.none")),
      rows.length && rows.at(-1).seq > 1 ? el("button.quiet", { type: "button", onclick: act(async () => { const older = await call(`/api/record?before=${rows.at(-1).seq}`); rows = [...rows, ...older.rows]; about = { ...older.about, ...about }; draw(); }) }, t("record.more")) : "");
  }
  draw();
  box.append(el("p.lead", t("record.lead")), head, table);
  return box;
}

async function drillPage() {
  const box = el(".stack.gap"), forged = el("div");
  const start = (name) => act(async () => {
    const r = await post(`/api/drills/${name}`, { lang });
    if (name !== "forge") { refreshState(); location.hash = `#run/${r.run}`; return; }
    const who = r.field === "name" || r.field === "who";
    forged.replaceChildren(el(".note.ok", el("b", t("drill.forge_found", { n: num(r.seq) })), el("p", t(who ? "drill.forge_what" : "drill.forge_what_other", { old: r.old, new: r.new, count: num(r.count) })), el("p.small", t("drill.forge_copy"))));
  });
  box.append(el("p.lead", t("drill.lead")), el(".drills", ["fooled", "swap", "unknown", "forge"].map((k) => el("section.panel.flat", el("div", el("h2", t(`drill.${k}`)), el("p", t(`drill.${k}_text`))), k === "forge" ? forged : null, el(".row", el("button.primary", { type: "button", onclick: start(k), "aria-label": `${t(`drill.${k}`)} ${t("drill.go")}` }, t("drill.go")))))), el("p.small.muted", t("drill.note")));
  return box;
}

async function officePage() {
  const box = el(".stack.gap"), d = await call("/api/office");
  const list = (rows, draw, none = "office.none") => rows.length ? el("ul", rows.map((x) => el("li", draw(x)))) : el("p.muted", t(none));
  box.append(el("p.lead", el("span.tag", t("sample.tag")), " ", t("office.lead")),
    el("section.panel", el("h2", t("office.prices")), el(".scroll", el("table", el("thead", el("tr", ["code", "name"].map((k) => el("th", colName(k))), ["price", "stock", "minimum"].map((k) => el("th.num", colName(k))))), el("tbody", d.prices.map((p) => el("tr", el("td", p.code), el("td", p.name), el("td.num", p.price !== p.before ? [el("s.muted", p.before), " ", el("b", p.price)] : p.price), el("td.num", num(p.stock)), el("td.num", num(p.minimum)))))))),
    el("section.panel", el("h2", t("office.sent")), el("p.small.muted", t("office.sent_text")), list(d.sent, (x) => el("details", el("summary", `${x.to}${t("common.colon")}${x.subject}`), el("pre.text", x.text)))),
    el("section.panel", el("h2", t("office.schedule")), list(d.schedule, (x) => `${x.date} ${x.time} ${x.title}`), el("h2", { style: "margin-top:14px" }, t("office.orders")), list(d.orders, (x) => `${x.name} × ${num(x.quantity)}`), el("h2", { style: "margin-top:14px" }, t("office.files")), list(d.files, (x) => x.deleted ? el("s.muted", x.name) : x.name)),
    el("section.panel", el("h2", t("office.mails")), d.mails.map((m) => el("details", el("summary", m.subject), el("p.small.muted", m.from), el("pre.text", m.text)))),
    el(".row", el("button", { type: "button", onclick: act(async () => { await post("/api/office/reset"); toast(t("office.reset_done")); reload(); }) }, t("office.reset"))));
  return box;
}

async function settingsExtra() {
  const s = await call("/api/settings"), name = el("input", { type: "text", value: s.name, maxLength: 40 }), domains = el("textarea", { rows: 2 }, s.domains), pin = el("input", { type: "password", inputMode: "numeric", maxLength: 12, autocomplete: "new-password", placeholder: t(s.pin ? "pin.is_set" : "pin.not_set") });
  const save = (body) => act(async () => { const b = body(); const keep = state.name; if (!keep && b.name === undefined && !(await askName())) return; let ok = false; const go = async (p) => { await api("/api/settings", { method: "PUT", body: b, pin: p }); ok = true; }; if (state.pin) await asPerson(go); else await go(""); if (ok) { toast(t("common.saved")); await refreshState(); reload(); } });
  return [el("section.panel", el("h2", t("name.title")), el("p.small.muted", { style: "margin-bottom:8px" }, t("name.text")), el(".row", name, el("button", { type: "button", "aria-label": `${t("name.title")} ${t("common.save")}`, onclick: save(() => ({ name: name.value })) }, t("common.save")))),
    el("section.panel", el("h2", t("pin.title")), el("p.small.muted", { style: "margin-bottom:8px" }, t("pin.text")), el(".row", el("label", { hidden: true }, t("pin.title")), pin, el("button", { type: "button", "aria-label": `${t("pin.title")} ${t("common.save")}`, onclick: save(() => ({ pin: pin.value })) }, t(s.pin ? "pin.change" : "common.save")))),
    el("section.panel", el("h2", t("domains.title")), el("p.small.muted", { style: "margin-bottom:8px" }, t("domains.text")), domains, el(".row", { style: "margin-top:8px" }, el("button", { type: "button", "aria-label": `${t("domains.title")} ${t("common.save")}`, onclick: save(() => ({ domains: domains.value })) }, t("common.save"))))];
}

// ---------------------------------------------------------------- what is shown on every page
function paintState() {
  const link = document.querySelector('.nav a[href="#wait"]');
  if (link) { link.querySelector(".badge")?.remove(); if (state.waiting) link.append(el("span.badge", { "aria-label": t("wait.count", { n: num(state.waiting) }) }, num(state.waiting))); }
  const b = document.querySelector(".banner");
  if (b) { b.hidden = state.record_ok; }
}
function banner() {
  const b = el(".banner", { hidden: true, role: "alert" }, t("record.banner"), " ", el("a", { href: "#record" }, t("nav.record")));
  poll(b, 2500, refreshState);
  setTimeout(() => refreshState().catch(() => {}));
  return b;
}
addEventListener("error", (e) => report(e.error || e));
startApp({ name: "AgentGate", home: "work", under: { run: "work", do: "tools" }, settings: settingsExtra, banner, menu: [[null, ["work", "wait", "tools", "record"]], ["nav.group_try", ["drill", "office"]], ["nav.group_tool", ["models", "savings", "audit", "settings"]]],
  pages: (i) => { info = i; return { work: workPage, run: runPage, wait: waitPage, tools: toolsPage, do: doPage, record: recordPage, drill: drillPage, office: officePage }; } });
