import { act, api, confirmBox, day, dialog, el, errorText, fill, inTurn, lang, lines, locale, num, onDate, poll, report, t, toast, when, whenCalm } from "/ui/core.js";
import { reload, startApp } from "/ui/shell.js";

let info, links = {};
const here = () => `?lang=${lang}`;          // the papers, the advice and the deadlines follow the language of the page
const put = (path, body) => api(path, { method: "PUT", body });
const post = (path, body = {}) => api(path, { method: "POST", body });
const comma = (list) => list.join(t("common.comma"));
const get = (path) => { const a = el("a", { href: path, download: "", hidden: true }); document.body.append(a); a.click(); a.remove(); };
/** Times of the logs are shown as they stand there, in the zone of the logs, not in the zone of this browser: they have to match the papers. */
const at = (iso) => when(iso.slice(0, 19)), clock = (iso) => new Intl.DateTimeFormat(locale(), { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" }).format(new Date(iso.slice(0, 19)));
const got = (i) => t(i.kind === "exposed_file" && i.got === "yes" ? "got.taken" : `got.${i.got}`);
const TONE = { yes: "bad", maybe: "bad", watch: "warn", no: "ok" };
const URGENT = (i) => ["yes", "maybe"].includes(i.got);
function size(n) {
  let v = Number(n || 0), u = 0;
  while (v >= 1000 && u < 3) { v /= 1000; u++; }
  return `${num(v, u && v < 100 ? 1 : 0)} ${["B", "KB", "MB", "GB"][u]}`;
}
const cats = (list) => list?.length ? comma(list.map((c) => t(`cat.${c}`))) : t("cat.none");
const SECRET = /(^|\s)(-p)(?!ath)(\S+)|((?:password|passwd|pwd|pass|secret|token|api_?key)\s*[=:]\s*)(\S+)|(\/user:\S+\s+)(\S+)|(\bnet1?(?:\.exe)?\s+user\s+\S+\s+)(?!\/)(\S+)|(:\/\/[^:/\s]+:)([^@/\s]+)(?=@)/gi;
const hide = (cmd) => cmd.replace(SECRET, (_m, a, b, _c, d, _e, f, _g, h, _i, j) => `${d ?? f ?? h ?? j ?? `${a}${b}`}****`);

/** A step of the story in the language of the page. The codes and values come from the server, the words from the language file. */
function sentence(s) {
  const p = { ...s.params }, code = s.code;
  if (code === "cmd") return t("step.cmd", { deed: t(`deed.${p.deed}`), cmd: hide(p.cmd).slice(0, 200) });
  if (p.cats) p.cats = cats(p.cats);
  if (p.cat) p.cat = t(`cat.${p.cat}`);
  if (p.bytes !== undefined) p.bytes = size(p.bytes);
  if (p.size !== undefined) p.size = p.size >= 0 ? size(p.size) : "–";
  for (const k of ["n", "users"]) if (typeof p[k] === "number") p[k] = num(p[k]);
  for (const k of ["user", "host", "ip", "name", "group", "as", "path", "to", "port", "text", "file"]) p[k] ??= "–";
  return t(`step.${code}`, p);
}
function proof([code, params]) {
  const p = { ...params };
  if (p.cat) p.cat = t(`cat.${p.cat}`);
  if (typeof p.size === "number") p.size = size(p.size);
  if (typeof p.n === "number") p.n = num(p.n);
  if (lang === "en" && "hour" in p) p.hour = String(p.hour).padStart(2, "0");
  return t(`${["log4shell", "clock"].includes(code) ? "unknown" : "proof"}.${code}`, p);
}
const from = (n) => t(n === 1 ? "watch.from_one" : "watch.from", { n: num(n) });
const gotTag = (i) => el(`span.tag.${TONE[i.got]}`, got(i));

// ---------------------------------------------------------------- today
async function watchPage() {
  const box = el(".stack", { style: "gap:18px" }), head = el(".stack"), tiles = el(".tiles"), list = el(".stack", { style: "gap:14px" }), rest = el(".stack");
  let last = "";
  const draw = async () => {
    const d = await api("/api/incidents"), busy = ["waiting", "running", "idle"].includes(d.state.state), key = JSON.stringify([d, busy]);
    if (key === last) return;
    last = key;
    const all = d.incidents.filter((i) => i.state !== "harmless"), now = all.filter(URGENT), look = all.filter((i) => i.got === "watch"), no = all.filter((i) => i.got === "no"), open = now.filter((i) => i.state !== "closed");
    head.replaceChildren(...[el("p.lead", { style: "margin:0" }, t("watch.lead")), busy && el(".note", t("watch.reading")), d.state.state === "error" && el(".note.bad", t("watch.failed")), d.sample && el("p.small.muted", el("span.tag.plain", t("sample.tag")), " ", t("sample.long"))].filter(Boolean));
    tiles.replaceChildren(
      el(`.tile${open.length ? ".alarm" : ""}`, el("span.small.muted", t("watch.t_now")), el("b", t("watch.cases", { n: num(open.length) })), el("span.small.muted", open.length ? comma([...new Set(open.map(got))]) : t("watch.fine"))),
      el(".tile", el("span.small.muted", t("watch.t_look")), el("b", t("watch.cases", { n: num(look.length) })), el("span.small.muted", t("got.watch"))),
      el(".tile", el("span.small.muted", t("watch.t_no")), el("b", from(no.reduce((n, i) => n + i.addresses, 0))), el("span.small.muted", t("got.no"))),
      el(".tile", el("span.small.muted", t("watch.t_lines")), el("b", num(d.totals.lines || 0)), el("span.small.muted", d.totals.last ? t("watch.until", { when: at(d.totals.last) }) : "–")));
    const card = (i) => el(`a.case.${TONE[i.got]}`, { href: `#case/${i.key}` }, el(".row.between", el(".row", gotTag(i), el("b.name", t(`kind.${i.kind}`))), el(".row", i.state !== "new" && el("span.tag.plain", t(`state.${i.state}`)), el("span.small.muted", at(i.entry?.time || i.start)))),
      i.entry && el("p", sentence(i.entry)), el("ul.why", i.reasons.slice(0, 3).map((r) => el("li", proof(r)))),
      el("p.small.muted", comma([i.deeds > 0 && t("watch.deeds", { n: num(i.deeds) }), t("watch.lines", { n: num(i.lines) })].filter(Boolean))));
    const small = (i) => el("a.case.small-case", { href: `#case/${i.key}` }, el(".row.between", el(".row", gotTag(i), el("b", t(`kind.${i.kind}`)), el("span.small.muted", from(i.addresses))), el("span.small.muted", t("watch.lines", { n: num(i.lines) }))), i.got === "watch" && el("p.small", proof(i.reasons[0])));
    list.replaceChildren(...[!d.totals.files && !busy ? el("section.panel.empty", el("p", t("watch.none")), el("a.button.primary", { href: "#logs" }, t("logs.add"))) : null, now.length > 0 && el("h2", t("watch.t_now")), ...now.map(card), look.length > 0 && el("h2", t("watch.t_look")), ...look.map(small), no.length > 0 && el("h2", t("watch.t_no")), ...no.map(small)].filter(Boolean));
    const judged = d.incidents.filter((i) => i.state === "harmless");
    rest.replaceChildren(...[
      (d.calm.length > 0 || judged.length > 0) && el("details.panel", { open: true }, el("summary", el("b", t("watch.calm", { n: num(d.calm.length + judged.length) }))), el("ul.why", { style: "margin-top:10px" }, judged.map((i) => el("li", el("a", { href: `#case/${i.key}` }, `${t(`kind.${i.kind}`)}${t("common.colon")}${t("state.harmless")}`))),
        d.calm.map((c) => el("li", t(`calm.${c.code}`, { ...c.params, n: num(c.params.n || 0) }), " ", el("button.quiet.small", { type: "button", onclick: act(() => showLines(c.log, c.line)) }, at(c.time)))))),
      d.totals.files > 0 && el("section.panel", el(".row.between", el("div", el("b", d.reviewed ? t("watch.reviewed", { when: when(d.reviewed.at) }) : t("watch.review")), el("p.small.muted", t("watch.review_text"))), el("button.primary", { type: "button", onclick: act(async () => { await post("/api/review"); last = ""; await draw(); }) }, t("watch.review"))), reviews(d.reviewed))].filter(Boolean));
  };
  box.append(head, tiles, list, rest);
  await draw();
  poll(box, 1500, draw);
  return box;
}
function reviews(any) {
  if (!any) return null;
  const list = el("ul.why"), d = el("details", { style: "margin-top:10px" }, el("summary.small", t("watch.reviews")), list);
  d.addEventListener("toggle", act(async () => { if (d.open) list.replaceChildren(...(await api("/api/reviews")).map((r) => el("li", `${when(r.at)}${t("common.colon")}${t("watch.review_row", { lines: num(r.lines), now: num((r.counts.yes || 0) + (r.counts.maybe || 0)), no: num(r.counts.no || 0) })}`))); }));
  return d;
}

/** The line itself, with the lines around it: nobody has to believe the program. */
async function showLines(log, at) {
  const names = Object.fromEntries((await api("/api/logs")).logs.map((l) => [l.id, l.name])), d = await api(`/api/logs/${log}/lines?at=${at}&around=4`);
  const box = el("dialog.wide", { "aria-label": t("case.source") });
  const close = () => { box.close(); box.remove(); };
  box.append(el(".stack", el(".row.between", el("h2", t("case.line", { file: names[log] || "?", line: num(at) })), el("button", { type: "button", onclick: close }, t("common.close"))), el(".loglines", d.lines.map((x, n) => el(`.l${d.first + n === at ? ".on" : ""}`, el("i", String(d.first + n)), el("code", x || " "))))));
  box.addEventListener("cancel", (e) => { e.preventDefault(); close(); });
  document.body.append(box);
  box.showModal();
  box.querySelector(".on")?.scrollIntoView({ block: "nearest" });
}

// ---------------------------------------------------------------- one incident
async function casePage(key) {
  let d;
  try { d = await api(`/api/incidents/${key}${here()}`); } catch (e) { if (e.code !== "case_missing") throw e; return el(".stack", el("section.panel.empty", el("p", t("case.gone")), el("a.button", { href: "#watch" }, t("case.back")))); }
  links = d.links;
  const box = el(".stack", { style: "gap:16px" }), side = el(".stack", { style: "gap:16px" }), story = el("section.panel"), under = el(".stack", { style: "gap:16px" }), top = el("section.panel");
  let grave = d.incident.steps.filter((s) => s.weight >= 4).length > 0;
  // one save after the other, and the fields stay where they are: only what stands around them is drawn anew
  const next = inTurn(), change = (call) => next(async () => { d = await call(); whenCalm(drawSide); });
  const send = async (body) => { await change(() => put(`/api/incidents/${key}${here()}`, body)); if (body.state) drawTop(); if (body.facts && "personal" in body.facts) drawFacts(); };
  const free = el("input", { type: "text", maxLength: 300, "aria-label": t("case.act_free"), placeholder: t("case.act_free") }), time = el("input", { type: "datetime-local", max: "9999-12-31T23:59", "aria-label": t("case.act_at") });
  const actsBox = el("section.panel"), acts = el("div"), factsBox = el("section.panel");

  function drawTop() {
    const i = d.incident, state = el("select", { "aria-label": t("case.state") }, info.states.map((s) => el("option", { value: s, selected: s === d.case.state }, t(`state.${s}`))));
    state.addEventListener("change", act(() => send({ state: state.value })));
    const known = i.who[0] && el("button.quiet.small", { type: "button", onclick: act(async () => { const note = el("input", { type: "text", maxLength: 100, "aria-label": t("case.known_note") }); if (await dialog(t("case.known"), el(".stack", el("p", t("case.known_text", { ip: i.who[0] })), el("label.field", el("span", t("case.known_note")), note)), [{ label: t("common.cancel"), value: false }, { label: t("logs.known_add"), value: true, primary: true }])) { await post("/api/known", { ip: i.who[0], note: note.value }); location.hash = "#watch"; } }) }, t("case.known"));
    const cell = (label, ...value) => el(".cell", el("span.small.muted", label), ...value);
    top.replaceChildren(el(".row.between", el(".row", gotTag(i), el("b.big-name", t(`kind.${i.kind}`))), el("label.row.small", t("case.state"), state)),
      el(".cells", i.entry ? cell(t("case.entry"), el("b", clock(i.entry.time))) : cell(t("case.first"), el("b", clock(i.start))), cell(t("case.last"), el("b", clock(i.end))), i.accounts.length > 0 && cell(t("case.accounts"), el("b", comma(i.accounts.slice(0, 6)))), i.hosts.length > 0 && cell(t("case.hosts"), el("b", comma(i.hosts.slice(0, 5)))),
        cell(t("case.who"), el("b.addr", i.who.length ? comma(i.who.slice(0, 4)) : "–"), i.addresses > 4 && el("span.small.muted", t("case.more", { n: num(i.addresses - 4) })), URGENT(i) || i.addresses === 1 ? known : null)),
      el("h3", t("watch.why")), el("ul.why", i.reasons.map((r) => el("li", proof(r)))), ...(i.unknown.map((r) => el(".note.warn", proof(r)))), ...(i.got === "maybe" ? [el(".note.warn", t("case.ask_first"))] : []));
  }
  function drawStory() {
    const i = d.incident, rows = i.steps.filter((s) => !grave || s.weight >= 4 || s.code === "tries" || s.code === "looked_for_holes");
    story.replaceChildren(el(".row.between", el("h2", t("case.story")), i.steps.some((s) => s.weight >= 4) && el(".seg", [true, false].map((v) => el("button", { type: "button", "aria-pressed": String(grave === v), onclick: () => { grave = v; drawStory(); } }, `${t(v ? "case.grave" : "case.all")}`)))),
      rows.length ? el("ol.story", rows.slice(0, 300).map((s) => {
        const n = i.steps.indexOf(s), answer = el("div");
        return el(`li${s === i.steps.find((x) => i.entry && x.log === i.entry.log && x.line === i.entry.line) ? ".entry" : ""}${s.weight >= 8 ? ".heavy" : ""}`, el("time", clock(s.time)), el("div", el("p", sentence(s), s.count > 1 && !["tries", "looked_for_holes", "browsed"].includes(s.code) && el("b", ` ${t("case.times", { n: num(s.count) })}`)),
          el(".row.acts", el("button.quiet.small", { type: "button", onclick: act(() => showLines(s.log, s.line)) }, t("case.line", { file: d.logs[s.log] || "?", line: num(s.line) })), el("button.quiet.small", { type: "button", onclick: act(() => explain(n, answer)) }, t("case.explain"))), answer));
      })) : el("p.muted", t("case.none")));
  }
  async function explain(n, answer) {
    answer.replaceChildren(el("p.small.muted", t("common.loading")));
    for await (const e of lines(`/api/incidents/${key}/explain`, { step: n, lang })) {
      if (e.type === "error") answer.replaceChildren(el(".note.warn.small", errorText(e.code, e.params)));
      if (e.type === "result") answer.replaceChildren(e.dropped ? el(".note.bad.small", t("case.dropped")) : el(".note.small", ["tried", "matters", "look"].map((k) => el("p", el("b", `${t(`case.${k}`)}${t("common.colon")}`), e[k])), el("p.muted", t("case.ai_note"), " ", e.model)));
    }
  }
  function drawSide() {
    const i = d.incident, done = new Set(d.case.acts.map((a) => a.code)), f = d.case.facts;
    drawActs();
    const todo = el("section.panel", el("h2", t("case.todo")), el("p.small.muted", t("case.todo_text")), el("ol.todo", d.todo.map((x) => el(`li${done.has(x.code) ? ".done" : ""}`, el("div", el("b", t(`act.${x.code}`)), el("p.small.muted", t(`act.${x.code}_why`)), links[x.code] && el("a.small", { href: links[x.code], target: "_blank", rel: "noopener noreferrer" }, new URL(links[x.code]).host)),
      done.has(x.code) ? el("span.tag.ok", t("case.did")) : el("button", { type: "button", "aria-label": `${t(`act.${x.code}`)} ${t("case.did")}`, onclick: act(async () => { await change(() => post(`/api/incidents/${key}/acts${here()}`, { code: x.code })); }) }, t("case.did"))))));
    const due = el("section.panel", el("h2", t(`due.title_${d.law}`)), d.deadlines ? el(".stack", d.law === "japan" ? dueJapan(d.deadlines) : dueUk(d.deadlines), el("p.small.muted", t(`due.note_${d.law}`))) : el("p.small.muted", t(f.personal === "no" ? "due.no" : "due.ask")));
    const files = el("section.panel", el("h2", t("case.papers")), el("p.small.muted", t("case.papers_text")), el(".row", { style: "margin-top:10px" }, ["tech", "boss", "customer", "form"].map((k) => el("a.button", { href: `#paper/${key}-${k}` }, t(`paper.${k}`)))),
      el(".file-row", el("div", el("b", t("case.evidence")), el("p.small.muted", t("case.evidence_text"))), el("button", { type: "button", onclick: () => get(`/api/incidents/${key}/evidence.zip${here()}`) }, t("common.download"))),
      el(".file-row", el("b", t("case.csv")), el("button", { type: "button", onclick: () => get(`/api/incidents/${key}/timeline.csv${here()}`) }, t("common.download"))),
      i.who.length > 0 && el(".file-row", el("div", el("b", t("case.block")), el("p.small.muted", t("case.block_text"))), el(".row", [["plain", "txt"], ["nginx", "nginx"], ["windows", "Windows"]].map(([k, name]) => el("button", { type: "button", onclick: () => get(`/api/incidents/${key}/block/${k}${here()}`) }, name)))));
    side.replaceChildren(...(URGENT(i) ? [files, due, todo] : [todo, files]));
  }
  function drawActs() {
    acts.replaceChildren(d.case.acts.length ? el("ul.acts-list", d.case.acts.map((a) => el("li", el("span.small.muted", when(a.at)), " ", a.code === "other" ? a.note : t(`act.${a.code}`), el("button.quiet.danger", { type: "button", "aria-label": `${t(`act.${a.code}`)} ${t("common.delete")}`, onclick: act(async () => { await change(() => api(`/api/incidents/${key}/acts/${a.id}${here()}`, { method: "DELETE" })); }) }, "×")))) : el("p.small.muted", t("case.acts_none")));
  }
  function drawFacts() {
    const f = d.case.facts;
    for (const [k, input] of Object.entries(facts)) fill(input, f[k]);
    for (const x of leaked) x.hidden = !["yes", "unsure"].includes(f.personal);
    hints.hidden = !d.hints.length || ["yes", "no"].includes(f.personal);
  }
  actsBox.append(el("h2", t("case.acts")), acts,
    el(".row", { style: "margin-top:10px" }, free, time, el("button", { type: "button", onclick: act(async () => { if (!free.value.trim()) { free.focus(); return; } const body = { code: "other", note: free.value, at: time.value }; free.value = time.value = ""; await change(() => post(`/api/incidents/${key}/acts${here()}`, body)); }) }, t("case.act_add"))));
  const facts = {};
  const field = (k, input) => { facts[k] = input; input.setAttribute("aria-label", t(`fact.${k}`)); const store = act(async () => { await send({ facts: { [k]: input.value } }); toast(t("case.saved")); }); if (input.type === "datetime-local") onDate(input, () => store()); else input.addEventListener("change", store); return el("label.field", el("span", t(`fact.${k}`)), input); };
  const text = (k, more = {}) => field(k, el("input", { type: "text", maxLength: 300, ...more })), pick = (k, values, group) => field(k, el("select", {}, values.map((v) => el("option", { value: v }, t(`${group}${v}`)))));
  const leaked = d.law === "japan" ? [text("data"), text("people"), text("number", { inputMode: "numeric" })] : [pick("risk", ["", "unlikely", "likely", "high"], "fact.risk_"), text("data"), text("people"), text("records"), text("effects")], hints = el(".note.warn", { style: "margin-bottom:10px" }, t("case.hints", { list: comma(d.hints.map((h) => h === "DB" ? t("case.hint_db") : h)) }));
  factsBox.append(el("h2", t("case.facts")), el("p.small.muted", { style: "margin-bottom:10px" }, t("case.facts_text")), hints, el(".stack", field("noticed", el("input", { type: "datetime-local" })), pick("personal", ["", "yes", "unsure", "no"], "fact.personal_"), leaked, text("systems"), text("business"), text("cause"), pick("expert", ["", "done", "planned", "thinking", "none"], "plan."), pick("public", ["", "done", "planned", "thinking", "none"], "plan."), text("next")));
  drawTop(); drawStory(); drawFacts(); drawSide();
  under.append(...(URGENT(d.incident) ? [factsBox, actsBox] : [actsBox]));
  box.append(el("a.small", { href: "#watch" }, t("case.back")), top, el(".desk", el(".stack", { style: "gap:16px" }, story, under), side));
  return box;
}

/** Hours by the clock, because the law counts hours. The deadline carries its own zone, so another clock on this PC changes nothing. */
function dueUk(x) {
  const hours = Math.floor((new Date(x.ico) - Date.now()) / 36e5);
  return [x.risk === "unlikely" ? el("p", t("due.unlikely")) : el(".row.between", el("b", t("due.ico", { when: at(x.ico) })), el(`span.tag.${hours < 0 ? "bad" : hours < 24 ? "warn" : "ok"}`, hours < 0 ? t("due.over") : t("due.hours", { n: num(hours) }))),
    x.risk !== "unlikely" && el(x.risk === "high" ? "b" : "p", t(x.risk === "high" ? "due.people_high" : "due.people"))].filter(Boolean);
}
function dueJapan(x) {
  const left = (iso) => Math.round((new Date(`${iso}T00:00`) - new Date(new Date().toDateString())) / 864e5), rest = (iso) => el(`span.tag.${left(iso) < 0 ? "bad" : left(iso) < 4 ? "warn" : "ok"}`, left(iso) < 0 ? t("due.over") : t("due.left", { n: num(left(iso)) }));
  return [el(".row.between", el("b", t("due.first", { from: day(x.first3), to: day(x.first5) })), rest(x.first5)), el(".row.between", el("b", t("due.full", { date: day(x.full) })), rest(x.full))];
}

// ---------------------------------------------------------------- four papers from one set of facts
async function paperPage(arg) {
  const [key, kind = "boss"] = (arg || "").split("-"), box = el(".stack", { style: "gap:16px" });
  const d = await api(`/api/incidents/${key}${here()}`), body = el(".stack", { style: "gap:14px" });
  let p = await api(`/api/incidents/${key}/papers/${kind}${here()}`);
  links = d.links;
  const word = () => get(`/api/incidents/${key}/papers/${kind}/word${here()}`);
  // the text and the name stay in the page: what is typed while something is saved, or has not been saved yet, must not be lost
  const text = el("textarea.paper-text", { lang: p.lang, "aria-label": p.title }), name = el("input", { type: "text", maxLength: 60, "aria-label": t("paper.approve_name"), placeholder: t("paper.approve_name") });
  const note = el("div"), next = inTurn(() => whenCalm(draw)), edited = el("p.small.muted", t("paper.edited")), check = el("section.panel"), approved = el("section.panel"), take = el("button", { type: "button", onclick: word }, t("paper.word"));
  function draw() {
    if (typeof p.body !== "string") {
      body.replaceChildren(...[el(".row", el("button.primary", { type: "button", onclick: word }, t("paper.word")), kind === "form" && el("a", { href: links.form, target: "_blank", rel: "noopener noreferrer" }, t("paper.form_link"))), kind === "form" && el("p.small.muted", t("paper.form_text")),
        el("section.panel.paper", { lang: p.lang }, p.body.map((b) => b.h ? el("h3", b.h) : b.p ? el("p.small", b.p) : b.ul ? el("ul", b.ul.map((x) => el("li", x))) : el(".scroll", el(`table${b.head.length ? "" : ".heads"}`, b.head.length > 0 && el("thead", el("tr", b.head.map((h) => el("th", h)))), el("tbody", b.rows.map((r) => el("tr", r.map((c) => el("td", c)))))))))].filter(Boolean));
      return;
    }
    fill(text, p.body);
    edited.hidden = reset.hidden = !p.changed;
    check.replaceChildren(el("h2", t("paper.check")), p.checks.length ? el("ul.checks", p.checks.map((c) => el("li", t(`check.${c.code}`, c)))) : el(".note.ok", t("paper.check_ok")), el("p.small.muted", { style: "margin-top:8px" }, t("paper.check_saved")));
    approved.hidden = kind !== "customer" || !p.approved; ask.hidden = kind !== "customer" || !!p.approved; take.disabled = kind === "customer" && !p.approved;
    approved.replaceChildren(el(".note.ok", t("paper.approved", { name: p.approved })));
  }
  const reset = el("button.quiet", { type: "button", onclick: act(() => next(async () => { p = await api(`/api/incidents/${key}/papers/${kind}${here()}`, { method: "DELETE" }); text.value = p.body; note.replaceChildren(); })) }, t("paper.reset"));
  // what the person has read is what stands on the page, so that is stored before it is approved
  const ask = el("section.panel", el(".stack", el("b", t("paper.approve")), el("p.small.muted", t("paper.approve_need")), el(".row", name, el("button", { type: "button", onclick: act(async () => { if (!name.value.trim()) { name.focus(); return; } const facts = { customer: name.value }, seen = text.value; await next(async () => { if (seen !== p.body) await put(`/api/incidents/${key}/papers/${kind}${here()}`, { text: seen }); await put(`/api/incidents/${key}${here()}`, { facts }); p = await api(`/api/incidents/${key}/papers/${kind}${here()}`); }); }) }, t("paper.approve_do")))));
  if (typeof p.body === "string") {
    text.rows = Math.min(34, p.body.split("\n").length + 2);
    const save = act(async () => { const typed = text.value; await next(async () => { p = await put(`/api/incidents/${key}/papers/${kind}${here()}`, { text: typed }); }); toast(t("case.saved")); });
    const polish = act(async () => {
      note.replaceChildren(el("p.muted", t("common.loading")));
      for await (const e of lines(`/api/incidents/${key}/papers/${kind}/polish`, { draft: text.value, lang })) {
        if (e.type === "error") note.replaceChildren(el(".note.warn", errorText(e.code, e.params)));
        if (e.type !== "result") continue;
        const bad = [e.missing.length && t("paper.missing", { list: comma(e.missing) }), e.new_numbers.length && t("paper.new_numbers", { list: comma(e.new_numbers) }), e.firmer.length && t("paper.firmer", { list: comma(e.firmer) })].filter(Boolean);
        note.replaceChildren(el("section.panel", el(".row.between", el("b", t("paper.polished")), el("span.small.muted", e.model)), el("pre.text", { lang: p.lang }, e.text), bad.length ? el(".note.bad", bad.map((x) => el("p", x))) : el(".note.ok", t("paper.same")), el(".row", { style: "margin-top:10px" }, el("button", { type: "button", onclick: () => { text.value = e.text; note.replaceChildren(); text.focus(); } }, t("paper.use")), el("button.quiet", { type: "button", onclick: () => note.replaceChildren() }, t("paper.drop")))));
      }
    });
    body.append(edited, el(".paper-desk", el(".stack", text, el(".row", el("button.primary", { type: "button", onclick: save }, t("paper.save")), el("button", { type: "button", onclick: polish }, t("paper.polish")), reset), el("p.small.muted", t("paper.headings", { mark: p.head })), note), el(".stack", check, approved, ask, take)));
  }
  draw();
  box.append(el("a.small", { href: `#case/${key}` }, t("paper.back", { name: t(`kind.${d.incident.kind}`) })), el("p.lead", { style: "margin:0" }, t("paper.lead"), lang === p.lang ? "" : ` ${t("paper.language")}`),
    el(".seg", ["tech", "boss", "customer", "form"].map((k) => el("a.button", { href: `#paper/${key}-${k}`, "aria-current": k === kind ? "page" : null }, t(`paper.${k}`)))), body);
  return box;
}

// ---------------------------------------------------------------- files
/** British time with its summer time first, then every full hour. */
const zones = (chosen) => ["uk", ...Array.from({ length: 27 }, (_, n) => n - 12).map((h) => `${h < 0 ? "-" : "+"}${String(Math.abs(h)).padStart(2, "0")}:00`)].map((z) => el("option", { value: z, selected: z === chosen }, z === "uk" ? t("logs.zone_uk") : `UTC${z}`));
async function logsPage() {
  const box = el(".stack", { style: "gap:18px" }), table = el("section.panel"), known = el("section.panel");
  const file = el("input", { type: "file", multiple: true, hidden: true });
  const upload = act(async (files) => { let n = 0; for (const f of files) { const form = new FormData(); form.append("file", f); form.append("modified", f.lastModified || 0); try { await api("/api/logs", { method: "POST", form }); n++; } catch (e) { toast(`${f.name}${t("common.colon")}${errorText(e.code, e.params)}`); await new Promise((r) => setTimeout(r, 2200)); } } file.value = ""; if (n) toast(t("logs.added", { n: num(n) })); await draw(); });
  file.addEventListener("change", () => upload([...file.files]));
  const drop = el("section.panel.drop", { ondragover: (e) => { e.preventDefault(); drop.classList.add("on"); }, ondragleave: () => drop.classList.remove("on"), ondrop: (e) => { e.preventDefault(); drop.classList.remove("on"); upload([...e.dataTransfer.files]); } }, file, el("button.primary", { type: "button", onclick: () => file.click() }, t("logs.add")), el("p.small.muted", { style: "margin-top:8px" }, t("logs.drop", { mb: num(info.max_mb) })), el("p.small.muted", t("logs.kinds")));
  let last = "";
    async function draw() {
    const d = await api("/api/logs"), key = JSON.stringify([d.logs, d.known, d.state.state]);
    if (key === last) return;
    last = key;
    table.replaceChildren(d.logs.length ? el(".scroll", el("table.logs", el("thead", el("tr", el("th", t("logs.name")), el("th", t("logs.kind")), el("th", t("logs.span")), el("th.num", t("logs.read")), el("th", t("logs.zone")), el("th"))), el("tbody", d.logs.map((l) => {
      const i = l.info, zone = i.clock === "own" ? el("span.small", t("logs.zone_own")) : el("select", { "aria-label": `${l.name} ${t("logs.zone")}`, onchange: act(async (e) => { await put(`/api/logs/${l.id}`, { zone: e.target.value }); await draw(); }) }, zones(l.zone || d.zone));
      return el("tr", el("td", el("b.file", l.name), l.sample && el("span.small.muted", ` ${t("sample.tag")}`), l.watch && el("span.tag.ok", t("logs.watching")), el("p.hash", { title: l.sha }, `${t("logs.hash")} ${l.sha.slice(0, 16)}…`), l.error && el(".note.bad.small", errorText(l.error.code, l.error.params))), el("td", i.format ? t(`format.${i.format}`) : "–"),
        el("td", i.first ? el("span", at(i.first), " – ", at(i.last)) : "–", i.gaps?.length > 0 && el("details", el("summary.small.warn-text", t("logs.gap", { n: num(i.gaps.length) })), i.gaps.map(([a, b]) => el("p.small", t("logs.gap_row", { from: at(a), to: at(b) }))))),
        el("td.num", num((i.events || 0) + (i.skipped || 0)), i.unread > 0 && el("p.small.warn-text", t("logs.unread", { n: num(i.unread) }))), el("td", zone), el("td", el("button.quiet.danger", { type: "button", "aria-label": `${l.name} ${t("common.delete")}`, onclick: act(async () => { if (await confirmBox(t("logs.remove_title"), t("logs.remove_text", { name: l.name }), t("common.delete"))) { await api(`/api/logs/${l.id}`, { method: "DELETE" }); await draw(); } }) }, t("common.delete"))));
    })))) : el("p.empty", t("logs.empty")));
    addresses.replaceChildren(d.known.length ? el("ul.acts-list", d.known.map((k) => el("li", el("b", k.ip), ` ${k.note}`, el("button.quiet", { type: "button", "aria-label": `${k.ip} ${t("logs.known_drop")}`, onclick: act(async () => { await api(`/api/known/${encodeURIComponent(k.ip)}`, { method: "DELETE" }); await draw(); }) }, t("logs.known_drop"))))) : el("p.small", { style: "margin-top:8px" }, t("logs.known_none")));
  }
  // drawn once: the files above change by themselves while a person is typing here
  const ip = el("input", { type: "text", maxLength: 45, "aria-label": t("logs.known_ip"), placeholder: t("logs.known_ip") }), note = el("input", { type: "text", maxLength: 100, "aria-label": t("case.known_note"), placeholder: t("case.known_note") }), addresses = el("div");
  known.append(el("h2", t("logs.known")), el("p.small.muted", t("logs.known_text")), addresses,
    el(".row", { style: "margin-top:10px" }, ip, note, el("button", { type: "button", onclick: act(async () => { const typed = [ip, note].map((f) => [f, f.value]); await post("/api/known", { ip: ip.value, note: note.value }); for (const [f, v] of typed) if (f.value === v) f.value = ""; last = ""; await draw(); }) }, t("logs.known_add"))));
  const path = el("input", { type: "text", maxLength: 500, "aria-label": t("logs.watch_path"), placeholder: info.windows ? "C:\\nginx\\logs\\access.log" : "/var/log/nginx/access.log", style: "flex:1 1 18em" });
  const more = el(".files", el("div", el("div", el("b", t("logs.watch")), el("p.small.muted", t("logs.watch_text"))), el(".row", path, el("button", { type: "button", onclick: act(async () => { await post("/api/watch", { path: path.value }); path.value = ""; await draw(); }) }, t("logs.watch_start")))),
    el("div", el("div", el("b", t("logs.pc")), el("p.small.muted", t("logs.pc_text"))), el("button", { type: "button", style: "justify-self:start", onclick: act(async () => { await post("/api/this_pc"); toast(t("logs.added", { n: num(1) })); await draw(); }) }, t("logs.pc_do"))));
  await draw();
  box.append(el("p.lead", { style: "margin:0" }, t("logs.lead")), drop, table, el("section.panel", more), known);
  poll(box, 2000, draw);
  return box;
}

// ---------------------------------------------------------------- settings
async function settingsExtra() {
  const c = await api("/api/company"), d = await api("/api/logs"), has = d.logs.some((l) => l.sample);
  const fields = info.company.filter((k) => !["customers", lang === "ja" ? "ico" : "corporate"].includes(k)).map((k) => { const f = el("input", { type: "text", value: c[k], maxLength: 200 }); f.addEventListener("change", act(async () => { await put("/api/company", { [k]: f.value }); toast(t("case.saved")); })); return el("label.field", el("span", t(`company.${k}`)), f); });
  const zone = el("select", { onchange: act(async () => { await put("/api/zone", { zone: zone.value }); toast(t("case.saved")); }) }, zones(d.zone));
  return [el("section.panel", el("h2", t("company.title")), el(".pair", fields)),
    el("section.panel", el("label.field", el("span", t("logs.zone")), zone), el("p.small.muted", t("logs.zone_text"))),
    el("section.panel", el("h2", t("sample.title")), el("p.small.muted", { style: "margin-bottom:10px" }, t("sample.long")), el(".row", has && el("button", { type: "button", onclick: act(async () => { await api("/api/samples", { method: "DELETE" }); reload(); }) }, t("sample.remove")), el("button.quiet", { type: "button", onclick: act(async () => { await post("/api/samples"); toast(t("sample.back")); location.hash = "#watch"; }) }, t("sample.reset"))))];
}

addEventListener("error", (e) => report(e.error || e));
startApp({ name: "LogSentinel AI", home: "watch", under: { case: "watch", paper: "watch" }, settings: settingsExtra, menu: [[null, ["watch", "logs"]], ["nav.group_tool", ["models", "savings", "audit", "settings"]]],
  pages: (i) => { info = i; return { watch: watchPage, case: casePage, paper: paperPage, logs: logsPage }; } });
