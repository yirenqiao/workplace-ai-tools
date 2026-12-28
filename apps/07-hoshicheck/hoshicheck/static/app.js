import { act, api, confirmBox, day, dialog, el, errorText, fill, inTurn, lang, lines, num, onDate, poll, report, t, toast, when, whenCalm, withLinks } from "/ui/core.js";
import { confirmSend, levelTag } from "/ui/ai.js";
import { answerParts, follow, routeLine } from "/ui/answer.js";
import { reload, startApp } from "/ui/shell.js";

let info, projects = [], pid = 0, filter = "all";
const VIEWS = ["complete", "exact", "timely", "consistent"];
const comma = (list) => list.join(t("common.comma"));
const title = (x) => x[lang] || x.ja || "";
const base = () => `/api/projects/${pid}`;
const put = (path, body) => api(path, { method: "PUT", body });
const post = (path, body = {}) => api(path, { method: "POST", body });
const checkUrl = (key) => `#check/${encodeURIComponent(key)}`;
const project = () => projects.find((p) => p.id === pid);
const HANDBOOK = "https://www.ipa.go.jp/security/scs/requirements-criteria.html";
const get = (path) => { const a = el("a", { href: path, download: "", hidden: true }); document.body.append(a); a.click(); a.remove(); };

/** Codes from the server become sentences here, so that every language has its own. */
function why([code, params]) {
  const p = { ...params };
  if (p.items) p.items = comma(p.items.map((i) => t(`need.${i}`)));
  if (p.groups) p.groups = comma(p.groups.map((g) => t(`people.${g}`)));
  if (p.things) p.things = comma(p.things.map((x) => t(`things.${x}`)));
  if (p.names) p.names = comma(p.names);
  if (p.day) p.day = day(p.day);
  return t(`why.${code}`, p);
}
const foundTag = (s) => el(`span.tag.${{ met: "ok", partly: "warn", none: "none" }[s]}`, t(`found.${s}`));
const stateTag = (s) => el(`span.tag.${{ ok: "ok", ng: "bad", out: "plain", "": "plain" }[s]}`, t(`state.${s || "none"}`));
const share = (list, key, names) => { const all = list.length || 1; return el(".meter", { "aria-hidden": "true" }, names.map((n) => { const c = list.filter((x) => x[key] === n).length; return c ? el(`i.${n}`, { style: `width:${c / all * 100}%` }) : null; })); };
const legend = (list) => el(".key", ["met", "partly", "none"].map((s) => el("span", el(`i.${s}`), `${t(`found.${s}`)} ${num(list.filter((c) => c.found === s).length)}`)));

// ---------------------------------------------------------------- which assessment
async function loadProjects() {
  projects = await api("/api/projects");
  let kept = 0;
  try { kept = Number(localStorage.getItem("hoshi-project")); } catch { /* private mode */ }
  pid = projects.some((p) => p.id === pid) ? pid : projects.some((p) => p.id === kept) ? kept : projects[0]?.id || 0;
}
const choose = (id) => { pid = id; try { localStorage.setItem("hoshi-project", String(id)); } catch { /* private mode */ } };
async function newProject() {
  const name = el("input", { type: "text", maxLength: 80 });
  if (await dialog(t("project.new"), el(".stack", el("p", t("project.new_text")), el("label.field", el("span", t("project.name")), name)), [{ label: t("common.cancel"), value: false }, { label: t("common.save"), value: true, primary: true }])) {
    if (!name.value.trim()) return;
    const p = await post("/api/projects", { name: name.value });
    choose(p.id); await loadProjects(); drawBar(); location.hash = "#papers"; reload();
  }
}
async function editProject() {
  const p = await api(base()), name = el("input", { type: "text", value: p.name, maxLength: 80 }), on = el("input", { type: "date", value: p.base });
  const done = await dialog(t("project.edit"), el(".stack", el("label.field", el("span", t("project.name")), name), el("label.field", el("span", t("project.day")), on), el("p.small.muted", t("project.day_help"))),
    [{ label: t("common.delete"), value: "delete", danger: true }, { label: t("common.cancel"), value: false }, { label: t("common.save"), value: true, primary: true }]);
  if (done === "delete") { if (await confirmBox(t("project.delete_title"), t("project.delete_text", { name: p.name }), t("common.delete"))) { await api(base(), { method: "DELETE" }); pid = 0; await loadProjects(); } } else if (done) await put(base(), { name: name.value, base: on.value });
  if (done) { await loadProjects(); drawBar(); reload(); }
}
const bar = el(".bar");
function drawBar() {
  const p = project();
  bar.replaceChildren(...[el("b", t("project.label")), el("select", { "aria-label": t("project.label"), onchange: (e) => { choose(Number(e.target.value)); drawBar(); reload(); } }, projects.map((x) => el("option", { value: x.id, selected: x.id === pid }, x.name))), p?.sample && el("span.tag.warn", t("sample.tag")),
    p && el("button.quiet", { type: "button", onclick: act(editProject) }, t("project.edit")), el("button.quiet", { type: "button", onclick: act(newProject) }, t("project.new"))].filter(Boolean));
}

// ---------------------------------------------------------------- all checks
async function checksPage() {
  if (!pid) return el(".stack", el("p.lead", t("home.lead", { checks: num(info.sheet.checks) })), el("button.primary", { type: "button", style: "justify-self:start", onclick: act(newProject) }, t("project.new")));
  const p = await api(base()), all = p.areas.flatMap((a) => a.reqs.flatMap((r) => r.checks)), decided = all.filter((c) => c.state).length;
  const list = el(".stack", { style: "gap:10px" }), shown = { all: () => true, open: (c) => !c.state, gap: (c) => c.found !== "met" };
  const seg = el(".seg", Object.keys(shown).map((k) => el("button", { type: "button", "data-f": k, onclick: () => { filter = k; draw(); } }, `${t(`home.filter_${k}`)} ${num(all.filter(shown[k]).length)}`)));
  const draw = () => {
    seg.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.f === filter)));
    const rows = p.areas.flatMap((a) => a.reqs.map((r) => ({ ...r, checks: r.checks.filter(shown[filter]) }))).filter((r) => r.checks.length);
    list.replaceChildren(...(rows.length ? rows.map((r) => el("details.req", { open: filter !== "all" && rows.length < 12 }, el("summary", el("span.no", r.no), el("b", r.name), share(r.checks, "found", ["met", "partly", "none"])), r.checks.map(line))) : [el("p.empty", t("home.nothing"))]));
  };
  draw();
  const reading = el("div");
  const papers = el(".tile", el("span.small.muted", t("home.papers")), el("b", t("home.papers_n", { n: num(p.papers) })), el("a", { href: "#papers" }, t("home.add_papers")));
  return el(".stack", { style: "gap:18px" }, el("p.lead", { style: "margin:0" }, t("home.lead", { checks: num(all.length) })), !p.papers && el(".note.warn", t("home.no_papers")),
    el(".tiles", el(".tile", el("span.small.muted", t("home.evidence")), share(all, "found", ["met", "partly", "none"]), legend(all), el("span.small.muted", t("home.careful"))), el(".tile", el("span.small.muted", t("home.decided")), el("b", t("home.of", { n: num(decided), all: num(all.length) })), share(all, "state", ["ok", "ng", "out"])), papers),
    el("section.panel", el("h2", t("home.areas")), el(".areas", p.areas.map((a) => { const c = a.reqs.flatMap((r) => r.checks); return el("div", el("span", a.name), share(c, "found", ["met", "partly", "none"]), el("span.num", `${t("found.met")} ${num(c.filter((x) => x.found === "met").length)} / ${num(c.length)}`)); }))),
    p.papers > 0 && el("section.panel", el(".row.between", el("div", { style: "flex:1;min-width:260px" }, el("button", { type: "button", onclick: act(async () => { const r = await post(`${base()}/accept`); toast(t("home.filled", { n: num(r.filled) })); reload(); }) }, t("home.fill")), el("p.small.muted", { style: "margin-top:6px" }, t("home.fill_text"))),
      el("div", { style: "flex:1;min-width:260px" }, readOpen(reading), el("p.small.muted", { style: "margin-top:6px" }, t("home.read_text")))), reading),
    el("section.stack", { style: "gap:10px" }, el(".row.between", el("h2", t("home.list")), seg), list), el("p.small.muted", t("legal.short")));
}
const line = (c) => el("a.line", { href: checkUrl(c.key) }, el("span.no", c.key), el("span", el("span.t", title(c.title) || c.met), c.found !== "met" && c.why.length > 0 && el("span.why", { style: "display:block" }, comma(c.why.map(why)))), el("span.tags", c.hint && el("span.tag", t("home.ai_found")), c.answered && c.asks > 0 && el("span.tag", t("home.answered")), foundTag(c.found), c.state && stateTag(c.state)));
function readOpen(box) {
  const button = el("button", { type: "button" }, t("home.read_open"));
  const show = (s) => {
    if (s.project !== pid || s.state === "idle") { box.replaceChildren(); return; }
    const text = { running: () => t("home.reading", { done: num(s.done), total: num(s.total), found: num(s.found) }), done: () => t("home.read_done", { found: num(s.found) }), stopped: () => t("home.read_stopped", { done: num(s.done), total: num(s.total) }), error: () => errorText(s.error.code, s.error.params) }[s.state]();
    box.replaceChildren(el(".note", { style: "margin-top:14px" }, el(".row.between", el("span", text), s.state === "running" && el("button", { type: "button", onclick: act(async () => { await api("/api/reading", { method: "DELETE" }); }) }, t("home.stop"))), s.state === "running" && el("progress", { max: s.total || 1, value: s.done, style: "margin-top:8px" })));
  };
  const watch = () => poll(box, 2500, async () => { const s = await api("/api/reading"); show(s); });
  button.onclick = act(async () => { show(await post(`${base()}/read`)); watch(); });
  api("/api/reading").then((s) => { show(s); if (s.state === "running") watch(); }).catch(report);
  return button;
}

// ---------------------------------------------------------------- one check
async function checkPage(arg) {
  const key = decodeURIComponent(arg || ""), c = await api(`${base()}/checks/${encodeURIComponent(key)}`), a = c.answer, s = info.sheet;
  const save = async (body) => { Object.assign(a, await put(`${base()}/checks/${encodeURIComponent(key)}`, body)); };
  const move = el(".row", c.before && el("a", { href: checkUrl(c.before) }, `← ${t("check.before")}`), c.after && el("a", { href: checkUrl(c.after) }, `${t("check.after")} →`));
  return el(".stack", { style: "gap:16px" }, el(".row.between", el("a.small", { href: "#checks" }, t("check.back")), move),
    el("div", el("p.small.muted", `${c.key}　${c.area} ＞ ${c.req_name}`), el("h2", { style: "font-size:1.35rem" }, title(c.title) || c.met)),
    el(".cols", el(".stack", { style: "gap:16px" }, foundPanel(c), aiPanel(c, key)), el(".stack", { style: "gap:16px" }, decidePanel(c, a, save), templatePanel(c, key),
      el("section.panel.official", el("h2", t("check.official")), el("p.small.muted", t("check.official_note", { title: s.title, version: s.version })), el("dl", { lang: "ja", style: "margin:0" }, [["criterion", c.criterion], ["met", c.met], ["how", c.how]].flatMap(([k, v]) => [el("dt", t(`check.${k}`)), el("dd", v)])),
        el("p", { style: "margin-top:12px" }, el("a", { href: HANDBOOK, target: "_blank", rel: "noopener" }, t("check.handbook")))))));
}
function proof(e, kind = "") {
  if (e.source === "pc") return el(`.proof${e.ok < e.of ? ".against" : ""}`, el("blockquote", t("check.pcs", { ok: num(e.ok), of: num(e.of) })), e.ok < e.of && el("p.small", t("check.pcs_not", { names: e.quote })), el(".from", el("span.tag", t("kindof.pc"))));
  const need = e.need && e.need !== "concern" ? e.need.split(",").filter((n) => n).map((n) => t(`need.${n}`)) : [];
  return el(`.proof${kind || (e.need === "concern" ? ".against" : "")}`, el("blockquote", { lang: "ja" }, e.quote || e.text), el(".from", el("a", { href: `#paper/${e.doc || e.doc_id}`, title: t("check.view_paper") }, e.name), e.label && el("span", e.label), e.kind && el("span.tag", t(`kindof.${e.kind}`)), e.day && el("span", t("check.day", { day: day(e.day) })), need.length > 0 && el("span.muted", comma(need))));
}
function foundPanel(c) {
  const f = c.found, good = f.evidence.filter((e) => e.need !== "concern"), bad = f.evidence.filter((e) => e.need === "concern");
  return el("section.panel", el("h2", t("check.found")), el(".stack", el(`.verdict.${f.status}`, t(`found.${f.status}_long`)),
    f.why.length > 0 && el("div", el("h3", t("check.missing")), el("ul.miss", f.why.map((w) => el("li", why(w))))),
    bad.length > 0 && el(".stack", { style: "gap:8px" }, el("h3", t("check.concern")), bad.map((e) => proof(e))),
    good.length > 0 && el(".stack", { style: "gap:8px" }, el("h3", t("check.proof")), good.map((e) => proof(e))),
    !f.evidence.length && el("p.muted", t("check.nothing"))));
}
function aiPanel(c, key) {
  const box = el(".stack"), button = el("button", { type: "button" }, t("check.ai"));
  const show = (h) => box.replaceChildren(...[h.quotes.length ? el("h3", t("check.ai_found")) : el("p", t("check.ai_none")), ...h.quotes.map((q) => proof(q, ".ai")), h.missing.length > 0 && el("div", el("h3", t("check.ai_missing")), el("ul.miss", { lang: "ja" }, h.missing.map((x) => el("li", x)))), h.dropped > 0 && el("p.small.muted", t("check.ai_dropped", { n: num(h.dropped) })), h.model && el("p.small.muted", h.model)].filter(Boolean));
  if (c.answer.hint) show(c.answer.hint);
  const run = async (confirmed) => {
    let route = null;
    for await (const e of lines(`${base()}/checks/${encodeURIComponent(key)}/read`, { lang, confirmed })) {
      if (e.type === "confirm") { if (await confirmSend(e)) await run(true); else box.replaceChildren(el(".note.warn", errorText("not_sent"))); return; }
      if (e.type === "route") { route = e; box.replaceChildren(routeLine(e), el("p.muted", t("check.ai_reading"))); }
      if (e.type === "hint") { show(e.hint); if (route) box.prepend(routeLine(route)); }
      if (e.type === "error") box.replaceChildren(el(".note.warn", t("check.ai_no", { reason: errorText(e.code, e.params) })));
    }
  };
  button.onclick = act(() => run(false));
  return el("section.panel", el("h2", "AI"), el(".stack", el("p.small.muted", t("check.ai_text")), el(".row", button), box));
}
function decidePanel(c, a, save) {
  const reason = el("textarea", { rows: 2, maxLength: 1000 }, a.reason), why_ = el(".stack", { hidden: a.state !== "out" }, el(".note.small", c.condition ? t("check.condition", { text: c.condition }) : t("check.condition_none")), el("label.field", el("span", t("check.reason")), reason));
  const buttons = el(".decide", ["ok", "ng", "out"].map((s) => el(`button.${s}`, { type: "button", "data-s": s, "aria-pressed": String(a.state === s), onclick: act(async () => { await save({ state: a.state === s ? "" : s }); draw(); toast(t("check.saved")); }) }, t(`state.${s}`))));
  const draw = () => { buttons.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.s === a.state))); why_.hidden = a.state !== "out"; asks.hidden = a.state === "out"; };
  const fields = c.questions.map((q) => {
    const box = el("textarea", { rows: 3, maxLength: 4000, lang: "ja" }, a.answers[q.row] || ""), draft = c.drafts[q.row], keep = act(async () => { await save({ answers: { [q.row]: box.value } }); toast(t("check.saved")); });
    box.addEventListener("change", keep);
    return el(".stack", { style: "gap:6px" }, el("p", { lang: "ja", style: "white-space:pre-line" }, q.text), box, draft ? el(".draft", el("span.small.muted", `${t("check.draft")}${t("common.colon")}`), el("br"), draft, el("div", { style: "margin-top:6px" }, el("button", { type: "button", onclick: () => { box.value = draft; keep(); } }, t("check.use_draft")))) : el("p.small.muted", t("check.no_draft")));
  });
  const asks = el(".stack", { style: "gap:14px" }, el("h3", t("check.answer")), fields.length ? fields : el("p.muted", t("check.no_question")));
  const more = { memo: el("textarea", { rows: 2, maxLength: 2000 }, a.memo), owner: el("input", { type: "text", maxLength: 80, value: a.owner }), due: el("input", { type: "date", value: a.due }) };
  for (const [k, f] of Object.entries({ reason, ...more })) { const store = act(async () => { await save({ [k]: f.value }); toast(t("check.saved")); }); if (f.type === "date") onDate(f, () => store()); else f.addEventListener("change", store); }
  draw();
  return el("section.panel", el("h2", t("check.decide")), el(".stack", { style: "gap:14px" }, el("p.small.muted", t("check.decide_help")), buttons, why_, asks, el(".three", el("label.field", el("span", t("check.owner")), more.owner), el("label.field", el("span", t("check.due")), more.due)), el("label.field", el("span", t("check.memo")), more.memo)));
}
function templatePanel(c, key) {
  if (!c.template || c.found.status === "met") return null;
  const box = el(".stack"), button = el("button", { type: "button" }, t("check.fit"));
  button.onclick = act(async () => {
    const item = { text: "", state: "running" };
    item.draw = () => box.replaceChildren(...[item.route && routeLine(item.route), item.error ? el(".note.warn", t("check.ai_no", { reason: errorText(item.error.code, item.error.params) })) : el("div", el("h3", t("check.fitted")), el(".clause", { lang: "ja", style: "margin-top:6px" }, item.text || t("check.ai_reading"))),
      item.check?.unknown_numbers.length > 0 && el(".note.bad.small", t("check.fitted_numbers", { numbers: comma(item.check.unknown_numbers.map((n) => n.number)) })), item.check?.filled.length > 0 && el(".note.warn.small", t("check.fitted_holes", { items: comma(item.check.filled) }))].filter(Boolean));
    await follow(`${base()}/checks/${encodeURIComponent(key)}/clause`, (confirmed) => ({ lang, confirmed }), item, undefined, { checked: (e) => { item.check = e; item.state = "done"; } });
  });
  return el("section.panel", el("h2", t("check.template")), el(".stack", el(".clause", { lang: "ja" }, c.template), el("p.small.muted", t("check.template_help")), el(".row", el("button", { type: "button", onclick: act(async () => { await navigator.clipboard.writeText(c.template); toast(t("common.copied")); }) }, t("common.copy")), button), box));
}

// ---------------------------------------------------------------- papers
async function papersPage() {
  if (!pid) return checksPage();
  const { papers, apps, pcs } = await api(`${base()}/papers`);
  const file = el("input", { type: "file", multiple: true, accept: ".docx,.xlsx,.pdf,.csv,.txt,.md,.json", hidden: true });
  const upload = act(async (files) => { let n = 0; for (const f of files) { const form = new FormData(); form.append("file", f); try { await api(`${base()}/papers`, { method: "POST", form }); n++; } catch (e) { toast(`${f.name}${t("common.colon")}${errorText(e.code, e.params)}`); await new Promise((r) => setTimeout(r, 1800)); } } if (n) { toast(t("papers.added_done", { n: num(n) })); reload(); } });
  file.addEventListener("change", () => upload([...file.files]));
  const drop = el("section.panel.drop", { ondragover: (e) => { e.preventDefault(); drop.classList.add("on"); }, ondragleave: () => drop.classList.remove("on"), ondrop: (e) => { e.preventDefault(); drop.classList.remove("on"); upload([...e.dataTransfer.files]); } }, file, el("button.primary", { type: "button", onclick: () => file.click() }, t("papers.add")), el("p.small.muted", { style: "margin-top:10px" }, t("papers.drop", { mb: info.max_mb })));
  const row = (p) => el("tr", el("td", p.kind === "pc" ? p.name : el("a", { href: `#paper/${p.id}` }, p.name), " ", p.draft && el("span.tag.warn", t("papers.draft")), p.source && el("span.small.muted", ` ${t("papers.from", { app: apps.find((a) => a.app === p.source)?.name || p.source })}`)),
    el("td.num", p.used.length ? el("details", el("summary", t("papers.used_n", { n: num(p.used.length) })), el("div", { style: "text-align:left;max-width:22em;white-space:normal" }, p.used.map((k) => [el("a", { href: checkUrl(k) }, k), " "]))) : el("span.muted", t("papers.unused"))),
    el("td", el("button.quiet", { type: "button", onclick: act(async () => { await put(`${base()}/papers/${p.id}`, { level: p.level === "confidential" ? "internal" : "confidential" }); reload(); }) }, levelTag(p.level))), el("td.small.date", when(p.added)),
    el("td", el("button.quiet.danger", { type: "button", "aria-label": `${t("common.delete")} ${p.name}`, onclick: act(async () => { if (await confirmBox(t("papers.delete_title"), t("papers.delete_text", { name: p.name }), t("common.delete"))) { await api(`${base()}/papers/${p.id}`, { method: "DELETE" }); reload(); } }) }, t("common.delete"))));
  const yes = (v, text) => v === null || v === undefined ? el("span.muted", t("pc.unknown")) : el(`span.${v ? "yes" : "no-good"}`, text);
  return el(".stack", { style: "gap:18px" }, el("p.lead", { style: "margin:0" }, t("papers.lead")), drop,
    el("section.panel", papers.length ? el(".scroll", el("table.mid.papers", el("thead", el("tr", ["name", "used", "level", "added"].map((k) => el(k === "used" ? "th.num" : "th", t(`papers.${k}`))), el("th"))), el("tbody", papers.map(row)))) : el("p.empty", t("papers.empty"))),
    el("section.panel", el("h2", t("papers.pc")), el(".stack", el("p", t("papers.pc_text")), el(".row", el("button", { type: "button", disabled: !info.windows, onclick: act(async () => { const p = await post(`${base()}/pc`); toast(t("papers.pc_done", { name: p.name })); reload(); }) }, t("papers.pc_here")), el("button", { type: "button", onclick: () => get("/api/pc_check.zip") }, t("papers.pc_tool"))), !info.windows && el("p.small.muted", t("papers.pc_here_off")), el("p.small.muted", t("papers.pc_tool_text")),
      pcs.length > 0 && el(".scroll", el("table.mid", el("thead", el("tr", ["name", "os", "lock", "length", "av", "autorun", "update", "day"].map((k) => el("th", t(`pc.${k}`))))), el("tbody", pcs.map((p) => el("tr", el("td", p.name), el("td.small", `${p.os} ${p.os_version}`), el("td", yes(p.lockout_threshold === null ? null : p.lockout_threshold > 0 && p.lockout_threshold <= 10, p.lockout_threshold ? t("pc.lock_n", { n: p.lockout_threshold }) : t("pc.off"))),
        el("td", yes(p.min_password === null ? null : p.min_password >= 8, t("pc.length_n", { n: p.min_password }))), el("td", yes(p.av_on, `${p.av || ""} ${p.av_on ? "" : t("pc.off")}`)), el("td", yes(p.autorun_off, t(p.autorun_off ? "pc.off" : "pc.on"))), el("td.small.date", p.last_update ? day(p.last_update) : "–"), el("td.small.date", day(p.checked)))))))) ),
    el("section.panel", el("h2", t("papers.apps")), el("p", { style: "margin-bottom:12px" }, t("papers.apps_text")), el(".appcards", apps.map((a) => el("div", el("div", el("b", a.name), el("p.small.muted", a.running ? t(`papers.app_${a.app}`) : t(a.known ? "papers.app_off" : "papers.app_none"))), el("button", { type: "button", disabled: !a.running, onclick: act(async () => { const r = await post(`${base()}/connect`, { app: a.app }); toast(t(r.papers ? "papers.app_done" : "papers.app_zero", { app: r.app, n: num(r.papers) })); reload(); }) }, t("papers.app_run")))))));
}
async function paperPage(arg) {
  const p = await api(`${base()}/papers/${Number(arg)}`);
  return el(".stack", { style: "gap:14px" }, el("a.small", { href: "#papers", onclick: (e) => { if (history.length > 1) { e.preventDefault(); history.back(); } } }, t("check.back")), el("section.panel", el("h2", p.name, " ", levelTag(p.level)), el("pre.text", { lang: "ja", style: "max-height:none" }, p.text)));
}

// ---------------------------------------------------------------- the look of the person who confirms
async function reviewPage() {
  if (!pid) return checksPage();
  const { points, decided, checks } = await api(`${base()}/review`), of = (v) => points.filter((p) => p.view === v);
  const text = (p) => { const q = { ...p.params }; if (q.why) q.why = comma(q.why.map(why)); if (q.names) q.names = comma(q.names); for (const k of ["day", "until", "target"]) if (q[k]) q[k] = day(q[k]); return t(`remark.${p.code}`, q); };
  const go = (p) => p.key ? el("a", { href: checkUrl(p.key) }, p.key) : p.code === "scope_empty" ? el("a", { href: "#hand" }, t("nav.hand")) : el("span");
  return el(".stack", { style: "gap:18px" }, el("p.lead", { style: "margin:0" }, t("review.lead")), decided < checks / 2 && el(".note.warn", t("review.start", { n: num(decided), all: num(checks) })),
    el(".views", VIEWS.map((v) => el("a", { href: `#review`, onclick: (e) => { e.preventDefault(); document.getElementById(`v-${v}`).scrollIntoView({ block: "start" }); } }, el("b", t(`view.${v}`)), el("span.small", t(`view.${v}_text`)), el(`span.n${of(v).length ? ".some" : ""}`, num(of(v).length))))),
    VIEWS.map((v) => el(`section#v-${v}.panel`, { style: "scroll-margin-top:80px" }, el(".row.between", el("h2", t(`view.${v}`)), el("span.small.muted", t("review.count", { n: num(of(v).length) }))), of(v).length ? of(v).map((p) => el(".remark", go(p), el(`p.${p.level}`, text(p)))) : el("p.muted", t("review.none")))),
    el(".row", el("button", { type: "button", onclick: act(async () => { await api(`${base()}/review`, { method: "POST" }); toast(t("review.done_toast")); }) }, t("review.done"))), el("p.small.muted", t("review.source")));
}

// ---------------------------------------------------------------- the plan
async function planPage() {
  if (!pid) return checksPage();
  let s = await api(`${base()}/plan`);
  const own = base(), target = el("input", { type: "date" }), hours = el("input", { type: "number", min: .5, max: 200, step: .5, style: "width:7em" }), total = el("div.big"), result = el("div", { style: "margin-top:14px" }), files = el(".row"), order = el("section.stack", { style: "gap:10px" });
  const next = inTurn(() => whenCalm(draw)), change = (body) => next(async () => { await put(own, body); s = await api(`${own}/plan`); note.replaceChildren(); }), note = el(".stack");          // a report about the plan before goes
  onDate(target, (v) => act(() => change({ target: v }))());
  hours.addEventListener("change", act(() => { const n = Math.min(200, Math.max(.5, Number(hours.value) || 4)); if (Number(hours.value) !== n) hours.value = n; return change({ hours: n }); }));
  /** Everything that is calculated. The two fields stay, because a person may go on typing while they are saved. */
  function draw() {
    const first = new Date(s.start), span = Math.max(1, new Date(s.end) - first), at = (d) => (new Date(d) - first) / span * 100;
    fill(target, s.target); fill(hours, s.per_week);
    total.textContent = t("plan.hours_n", { n: num(s.hours, 1) });
    result.replaceChildren(!s.tasks.length ? el(".note.ok", t("plan.nothing")) : !s.target ? el(".note", t("plan.ends", { end: day(s.end) })) : s.fits ? el(".note.ok", t("plan.fits", { end: day(s.end) })) : el(".note.bad", s.needed_per_week ? t("plan.late", { end: day(s.end), n: num(s.needed_per_week, 1) }) : t("plan.late_past")));
    files.hidden = order.hidden = !s.tasks.length;
    const open = new Set([...order.querySelectorAll("details[open]")].map((x) => x.dataset.product));
    order.replaceChildren(el("h2", t("plan.order")), ...s.tasks.map((g, i) => el("details.task", { "data-product": g.product, open: open.has(g.product) }, el("summary", el("span.n", i + 1), el("div", el("b", t(`product.${g.product}`)), el("p.small.muted", comma([t("plan.criteria_n", { n: num(g.criteria) }), t("plan.hours_n", { n: num(g.hours, 1) }), t("plan.dates", { from: day(g.from), to: day(g.due || g.to) }), g.owner].filter(Boolean)))), el(".track", { "aria-hidden": "true" }, el("i", { style: `left:${Math.min(98, at(g.from))}%;width:${Math.max(1.5, at(g.to) - at(g.from))}%` }))),
      g.keys.map((k) => line({ key: k, title: s.titles[k], found: s.status[k], why: s.why[k], state: "", met: k })))));
  }
  const report_ = async () => { const item = { text: "", state: "running", sources: [] }, card = el("article.a"); item.draw = () => card.replaceChildren(...answerParts(item, card).flat().filter(Boolean)); note.replaceChildren(card); item.draw(); await follow(`${base()}/plan/report`, (confirmed) => ({ lang, confirmed }), item); item.draw(); };
  files.append(el("button.primary", { type: "button", onclick: () => get(`${base()}/plan.docx?lang=${lang}`) }, t("plan.get")), el("button", { type: "button", onclick: () => get(`${base()}/clauses.docx?lang=${lang}`) }, t("plan.get_clauses")), el("button", { type: "button", onclick: act(report_) }, t("plan.report")));
  draw();
  return el(".stack", { style: "gap:18px" }, el("p.lead", { style: "margin:0" }, t("plan.lead")),
    el("section.panel", el(".row", { style: "gap:26px;align-items:flex-end" }, el("label.field", el("span", t("plan.target")), target), el("label.field", el("span", t("plan.per_week")), hours), el("div", el("span.small.muted", t("plan.total")), total)), result, el("p.small.muted", { style: "margin-top:10px" }, t("plan.assumed"))),
    files, note, order);
}

// ---------------------------------------------------------------- handing it in
async function handPage() {
  if (!pid) return checksPage();
  const [p, scope, sealed] = await Promise.all([api(base()), api("/api/official/scope"), api(`${base()}/sealed`)]), s = info.sheet;
  const about = Object.fromEntries(["company", "address", "unit", "range"].map((k) => [k, k === "range" ? el("textarea", { rows: 2, maxLength: 2000, lang: "ja" }, p.about[k] || "") : el("input", { type: "text", maxLength: 300, value: p.about[k] || "", placeholder: k === "unit" ? t("hand.f_unit_help") : "", lang: "ja" })]));
  for (const [k, f] of Object.entries(about)) f.addEventListener("change", act(async () => { await put(base(), { about: { [k]: f.value } }); toast(t("check.saved")); }));
  const fields = scope.map((q) => { const box = el("textarea", { rows: 2, maxLength: 4000, lang: "ja" }, p.scope[q.no] || ""); box.addEventListener("change", act(async () => { await put(base(), { scope: { [q.no]: box.value } }); toast(t("check.saved")); if (q.no === "1") { p.scope[1] = box.value; ask(); } })); return el("label.field", { "data-q": q.no }, el("span", { style: "font-weight:400;white-space:pre-line", lang: "ja" }, el("b", `${q.no}. `), q.text), box, q.help && el("details", el("summary.small.muted", t("hand.help")), el("p.small.muted", { lang: "ja", style: "white-space:pre-line" }, q.help))); });
  // three questions are only for a part of a company (b) or a group (c)
  const ask = () => { const unit = (p.scope[1] || "").trim().normalize("NFKC").toLowerCase(); fields.forEach((f) => { const q = f.dataset.q; if (q.includes("-")) f.hidden = !(q === "1-1" ? /^b/.test(unit) : /^c/.test(unit)) && !(p.scope[q] || "").trim(); }); };
  ask();
  const pick = (accept, then) => { const f = el("input", { type: "file", accept, hidden: true }); f.addEventListener("change", act(async () => { if (!f.files[0]) return; const form = new FormData(); form.append("file", f.files[0]); await then(form); f.value = ""; })); return f; };
  const answer = el("div"), one = pick(".pdf", async (form) => { await api(`${base()}/sealed`, { method: "POST", form }); toast(t("hand.seal_done")); reload(); }), two = pick(".pdf", async (form) => { const r = await api(`${base()}/sealed/check`, { method: "POST", form }); answer.replaceChildren(r.match ? el(".note.ok", t("hand.seal_same", { name: r.match.name, day: when(r.match.at) })) : el(".note.bad", t("hand.seal_other"))); });
  const version = pick(".xlsx", async (form) => { info.sheet = await api("/api/official", { method: "POST", form }); reload(); });
  return el(".stack", { style: "gap:18px" }, el("p.lead", { style: "margin:0" }, t("hand.lead")),
    el("section.panel", el("h2", t("hand.files")), el(".files", el("div", el("div", el("b", t("hand.sheet")), el("p.small.muted", t("hand.sheet_text"))), el("button.primary", { type: "button", style: "justify-self:start", onclick: () => get(`${base()}/sheet.xlsx`) }, t("hand.get"))), el("div", el("div", el("b", t("hand.evidence")), el("p.small.muted", t("hand.evidence_text"))), el("button", { type: "button", style: "justify-self:start", onclick: () => get(`${base()}/evidence.csv?lang=${lang}`) }, t("hand.get"))))),
    el("section.panel", el("h2", t("hand.company")), el(".three", Object.entries(about).map(([k, f]) => el("label.field", el("span", t(`hand.f_${k}`)), f)))),
    el("section.panel", el(".row.between", el("h2", t("hand.scope")), el("span.small.muted", t("hand.scope_n", { n: num(scope.filter((q) => !q.no.includes("-") && (p.scope[q.no] || "").trim()).length), all: num(scope.filter((q) => !q.no.includes("-")).length) }))), el(".stack", { style: "gap:18px;margin-top:10px" }, fields)),
    el("section.panel", el("h2", t("hand.steps")), el("ol.steps", [1, 2, 3, 4].map((n) => el("li", t(`hand.step_${n}`)))), el("p.small.muted", { style: "margin-top:12px" }, t("hand.steps_source", { day: day(s.checked) }))),
    el("section.panel", el("h2", t("hand.seal")), el(".stack", el("p", t("hand.seal_text")), one, two, el(".row", el("button", { type: "button", onclick: () => one.click() }, t("hand.seal_add")), sealed.length > 0 && el("button", { type: "button", onclick: () => two.click() }, t("hand.seal_check"))), answer,
      sealed.map((x) => el(".row.between", el("div", el("b", x.name), el("span.small.muted", ` ${when(x.at)}`), el("p.sha", x.sha)), el("button.quiet.danger", { type: "button", onclick: act(async () => { await api(`${base()}/sealed/${x.id}`, { method: "DELETE" }); reload(); }) }, t("common.delete")))))),
    el("section.panel", el("h2", t("hand.version")), el(".stack", el("p", t("hand.version_text", { ...s, day: day(s.checked) })), s.own && el(".note.warn", t("hand.version_own", { name: s.own.name, changed: comma(s.own.changed) || t("common.none"), added: comma(s.own.added) || t("common.none"), removed: comma(s.own.removed) || t("common.none") })), version,
      el(".row", el("button", { type: "button", onclick: () => version.click() }, t("hand.version_new")), s.own && el("button", { type: "button", onclick: act(async () => { info.sheet = await api("/api/official", { method: "DELETE" }); reload(); }) }, t("hand.version_back")), el("a", { href: s.page, target: "_blank", rel: "noopener" }, t("hand.version_open"))), el("p.small.muted", t("hand.version_new_text")))), el("p.small.muted", t("legal.long")));
}

async function settingsExtra() {
  const has = projects.some((p) => p.sample), then = async () => { await loadProjects(); drawBar(); reload(); };
  return [el("section.panel", el("h2", t("sample.title")), el("p.small.muted", { style: "margin-bottom:10px" }, t("sample.long")), el(".row", has && el("button", { type: "button", onclick: act(async () => { await api("/api/samples", { method: "DELETE" }); await then(); }) }, t("sample.remove")), el("button.quiet", { type: "button", onclick: act(async () => { await post("/api/samples"); await then(); }) }, t("sample.restore")))),
    el("section.panel", el("h2", t("hand.version")), el("p", withLinks(`${info.sheet.publisher}「${info.sheet.title}」${info.sheet.version}　${info.sheet.page}`)), el("p.small.muted", { style: "margin-top:8px" }, t("legal.short"), " ", t("legal.long")))];
}

await loadProjects().catch(() => {});
startApp({ name: "HoshiCheck", home: "checks", under: { check: "checks", paper: "papers" }, banner: () => { drawBar(); return bar; }, settings: settingsExtra, menu: [[null, ["checks", "papers", "review", "plan", "hand"]], ["nav.group_tool", ["models", "savings", "audit", "settings"]]],
  pages: (i) => { info = i; return { checks: checksPage, check: checkPage, papers: papersPage, paper: paperPage, review: reviewPage, plan: planPage, hand: handPage }; } });
