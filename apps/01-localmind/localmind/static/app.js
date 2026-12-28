import { act, api, confirmBox, day, dialog, el, errorText, lang, num, poll, report, t, tidy, toast, when, gb } from "/ui/core.js";
import { duration, levelTag, startSetup } from "/ui/ai.js";
import { answerBody, answerParts, follow, sourceList, usageText } from "/ui/answer.js";
import { reload, startApp } from "/ui/shell.js";

let info;
const thread = [];            // the conversation of this browser tab; it is not saved anywhere

// ---------------------------------------------------------------- questions
function answerCard(item) {
  const card = el("article.a", { "aria-live": "off" });
  item.draw = () => {
    const parts = answerParts(item, card);
    if (item.state === "done" && !item.sources.length) parts.push(el(".note.small", t("ask.no_docs_note")));
    if (item.sources.length && ["done", "running"].includes(item.state)) parts.push(sourceList(item.sources));
    if (item.state === "done") {
      const useful = el("button", { type: "button", "aria-pressed": String(!!item.useful), onclick: act(async () => {
        const r = await api("/api/useful", { method: "POST", body: { id: item.id, useful: !item.useful } });
        item.useful = r.useful;
        item.draw();
        toast(t(r.useful ? "ask.useful_on" : "ask.useful_off", { n: num(r.minutes, 1) }));
      }) }, t("ask.useful"));
      parts.push(el(".row.between", el(".row", useful, el("button.quiet", { type: "button", onclick: act(async () => { await navigator.clipboard.writeText(tidy(item.text)); toast(t("common.copied")); }) }, t("common.copy"))),
        el("span.small.muted.num", usageText(item.usage))));
    }
    const open = card.querySelector(".sources")?.open;
    card.replaceChildren(...parts);
    if (open) card.querySelector(".sources").open = true;
  };
  item.draw();
  return card;
}

async function askPage() {
  const docs = await api("/api/docs");
  const list = el(".thread");
  const useDocs = el("input", { type: "checkbox", checked: true });
  const input = el("textarea", { rows: 2, maxLength: 4000, placeholder: t("ask.placeholder"), "aria-label": t("ask.placeholder"), required: true });
  const send = el("button.primary", { type: "submit" }, t("ask.send"));
  const stop = el("button", { type: "button", hidden: true }, t("ask.stop"));
  const intro = el("section.panel", el("h2", t("ask.intro")), el("p.muted", { style: "margin-bottom:12px" }, t("ask.intro_text")),
    el(".examples", ["1", "2", "3", "4"].map((n) => el("button", { type: "button", onclick: () => run(t(`ask.example_${n}`)) }, t(`ask.example_${n}`)))));
  const clear = el("button", { type: "button", onclick: () => { thread.length = 0; reload(); } }, t("ask.clear"));
  const paint = () => { list.replaceChildren(...(thread.length ? thread.flatMap((i) => [el(".q", i.question), i.card]) : [intro])); clear.hidden = !thread.length; };
  thread.forEach((i) => i.draw());      // the language may have changed since

  async function run(question) {
    const item = { question, sources: [], text: "", state: "running" };
    item.card = answerCard(item); thread.push(item); paint();
    // The input box stays at the bottom of the window: keep the growing answer above it, with the question in sight, until the reader scrolls.
    let mine = true;
    const letGo = () => { mine = false; }, moves = ["wheel", "touchmove", "pointerdown"], keep = () => {
      const under = item.card.getBoundingClientRect().bottom + 12 - form.parentElement.getBoundingClientRect().top, room = item.card.previousElementSibling?.getBoundingClientRect().top - 84;
      if (mine && under > 0 && room > 0) scrollBy(0, Math.min(under, room));
    }, size = new ResizeObserver(keep);
    for (const m of moves) addEventListener(m, letGo, { once: true, passive: true });
    size.observe(item.card);
    const control = new AbortController();
    stop.onclick = () => control.abort();
    send.disabled = true; stop.hidden = false;
    const history = thread.filter((i) => i !== item && i.state === "done").slice(-2).flatMap((i) => [{ role: "user", content: i.question }, { role: "assistant", content: i.text.replace(/\[\d+\]/g, "") }]);
    const use_docs = useDocs.checked;
    try { await follow("/api/ask", (confirmed) => ({ question, lang, history, use_docs, confirmed }), item, control.signal); }
    catch (e) { item.state = "failed"; item.error = e; }
    finally { send.disabled = false; stop.hidden = true; item.draw(); setTimeout(() => { size.disconnect(); for (const m of moves) removeEventListener(m, letGo); }, 300); }
  }
  const form = el("form", { onsubmit: (e) => { e.preventDefault(); const q = input.value.trim(); if (q && !send.disabled) { input.value = ""; run(q); } } },
    input, el(".row.between", el("label.check.small", useDocs, el("span", t("ask.use_docs"))), el(".row", stop, send)));
  input.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); } });
  paint();
  return el(".ask", el("div", list, el(".composer", form)),
    el("aside.stack", el("section.panel", el("h2", t("ask.docs_title", { n: docs.length })),
      docs.length ? el("ul.small", { style: "padding-left:0;list-style:none;display:grid;gap:8px" }, docs.slice(0, 8).map((d) => el("li", el("span", { style: "overflow-wrap:anywhere" }, d.name, " "), levelTag(d.level)))) : el("p.muted.small", t("docs.empty")),
      docs.some((d) => d.sample) && el("p.small.muted", { style: "margin-top:10px" }, el("span.tag.warn", t("docs.fictional")), ` ${t("docs.fictional_text")}`),
      el("p", { style: "margin-top:10px" }, el("a", { href: "#docs" }, t("ask.docs_link")))),
    clear));
}

// ---------------------------------------------------------------- documents
async function docsPage() {
  const docs = await api("/api/docs");
  const file = el("input", { type: "file", multiple: true, accept: ".md,.txt,.csv,.pdf,.docx,.xlsx", hidden: true });
  const upload = async (files) => {
    let ok = 0;
    for (const f of files) {
      try { const form = new FormData(); form.append("file", f); await api("/api/docs", { method: "POST", form }); ok += 1; }
      catch (e) { toast(`${f.name}: ${errorText(e.code, e.params)}`); await new Promise((r) => setTimeout(r, 1500)); }
    }
    if (ok) toast(t("docs.added", { n: ok }));
    reload();
  };
  file.addEventListener("change", () => upload([...file.files]));
  const drop = el("section.panel", { ondragover: (e) => e.preventDefault(), ondrop: (e) => { e.preventDefault(); upload([...e.dataTransfer.files]); } },
    el(".row.between", el("div", el("h2", t("docs.add_title")), el("p.small.muted", t("docs.add_text", { mb: info.max_mb }))), el(".row", file, el("button.primary", { type: "button", onclick: () => file.click() }, t("docs.add")))));
  const level = (d) => el("select", { "aria-label": `${t("docs.level")}: ${d.name}`, onchange: act(async (e) => { await api(`/api/docs/${d.id}`, { method: "PUT", body: { level: e.target.value } }); toast(t("common.saved")); }) },
    ["public", "internal", "confidential"].map((l) => el("option", { value: l, selected: d.level === l }, t(`level.${l}`))));
  return el(".stack", { style: "gap:16px" }, el("p.lead", { style: "margin:0" }, t("docs.lead")), drop,
    el("section.panel", docs.length ? el(".scroll", el("table.mid",
      el("thead", el("tr", ["name", "level", "chars", "date", "action"].map((k) => el(`th${k === "chars" ? ".num" : ""}`, t(`docs.${k}`))))),
      el("tbody", docs.map((d) => el("tr",
        el("td", el("button.quiet", { type: "button", style: "text-align:left;padding:0", onclick: act(async () => { const full = await api(`/api/docs/${d.id}`); await dialog(d.name, el("pre.text", { tabindex: 0 }, full.text), [{ label: t("common.close"), value: true, primary: true }]); }) }, d.name), d.sample ? el("span.tag.warn", { style: "margin-left:8px" }, t("docs.fictional")) : null),
        el("td", level(d)), el("td.num", num(d.chars)), el("td.date", when(d.added)),
        el("td", el("button.quiet.danger", { type: "button", onclick: act(async () => { if (await confirmBox(t("docs.delete_title"), t("docs.delete_text", { name: d.name }), t("docs.delete"))) { await api(`/api/docs/${d.id}`, { method: "DELETE" }); reload(); } }) }, t("docs.delete")))))))) : el("p.empty", t("docs.empty")),
    el(".row", { style: "margin-top:12px" }, el("button.quiet", { type: "button", onclick: act(async () => { await api("/api/docs/samples", { method: "POST" }); reload(); }) }, t("docs.samples")))),
    el("p.small.muted", t("docs.level_text")));
}

// ---------------------------------------------------------------- night
let watching = null;       // the analysis that was started here: its report opens by itself
async function nightPage(reportId) {
  if (reportId) { watching = null; return reportPage(Number(reportId)); }
  const [state, docs, rec, st] = await Promise.all([api("/api/night"), api("/api/docs"), api("/core/recommend"), api("/core/settings")]);
  const box = el(".stack", { style: "gap:16px" });
  const running = state.progress.state === "running";
  if (watching && !running) { location.hash = `#night/${watching}`; return el("div"); }       // it ended while this page was being drawn
  const deep = rec.all.find((m) => m.id === st.deep_model && m.installed);
  const candidate = rec.deep;
  const boxes = docs.map((d) => el("input", { type: "checkbox", value: d.id, checked: true }));
  const time = el("input", { type: "time", value: state.schedule.at, required: true });
  const on = el("input", { type: "checkbox", checked: state.schedule.enabled });
  const saveTime = act(async () => { await api("/api/night/schedule", { method: "PUT", body: { enabled: on.checked, at: time.value, lang } }); toast(t(on.checked ? "night.scheduled" : "night.unscheduled", { time: time.value })); });
  on.addEventListener("change", saveTime); time.addEventListener("change", saveTime);

  box.append(el("p.lead", { style: "margin:0" }, t("night.lead")));
  if (running) box.append(nightProgress());
  box.append(el(".two",
    el("section.panel", el("h2", t("night.model")),
      deep ? el(".stack", el("p", el("b", deep.label), " ", el("span.tag.ok", t("night.model_ready"))), candidate?.from_ssd && candidate.id === deep.id ? el("p.small.muted", t("night.from_ssd", { size: gb(deep.size), ram: num(rec.budget_gb, 1) })) : null)
        : candidate ? el(".stack", el("p", t("night.model_offer", { model: candidate.label, size: gb(candidate.size) })), candidate.from_ssd ? el("p.small.muted", t("night.from_ssd", { size: gb(candidate.size), ram: num(rec.budget_gb, 1) })) : null,
          el("p.small", `${t("models.license")}: `, el("a", { href: candidate.license_url, target: "_blank", rel: "noopener" }, candidate.license)),
          el(".row", el("button", { type: "button", onclick: act(async () => { await startSetup(candidate, "deep"); location.hash = "#models"; }) }, candidate.installed ? t("setup.use_installed") : t("setup.download_size", { size: gb(candidate.size) }))),
          el("p.small.muted", t("night.model_optional")))
        : el("p.muted", t("night.model_none"))),
    el("section.panel", el("h2", t("night.schedule")), el(".stack", el("label.check", on, el("span", t("night.every_day"))), el("label.row", el("span", t("night.start_time")), time), el("p.small.muted", t("night.schedule_note"))))),
  el("section.panel", el(".row.between", el("h2", t("night.targets")), el("button.primary", { type: "button", disabled: running || !docs.length, onclick: act(async () => {
    const ids = boxes.filter((b) => b.checked).map((b) => Number(b.value));
    if (!ids.length) { toast(t("error.night_no_docs")); return; }
    const { report: id } = await api("/api/night", { method: "POST", body: { lang, docs: ids } });
    const { progress } = await api("/api/night");       // without a model it is finished at once
    if (progress.state === "running") { watching = id; reload(); } else location.hash = `#night/${id}`;
  }) }, t("night.run_now"))),
  docs.length ? el(".docpick", { style: "margin-top:10px" }, docs.map((d, i) => el("label.check", boxes[i], el("span", d.name, " ", levelTag(d.level))))) : el("p.muted", t("docs.empty")),
  el("p.small.muted", { style: "margin-top:10px" }, t("night.always_local"))),
  el("section.panel", el("h2", t("night.reports")), state.reports.length ? el(".scroll", el("table",
    el("thead", el("tr", ["created", "result", "docs", "model_col", "state", "action"].map((k) => el(`th${k === "docs" ? ".num" : ""}`, t(`night.${k}`))))),
    el("tbody", state.reports.map((r) => el("tr", el("td.date", when(r.created)), el("td", el("a", { href: `#night/${r.id}` }, headline(r.counts))), el("td.num", num(r.docs)), el("td", r.model || t("place.none")),
      el("td", el(`span.tag.${{ done: "ok", running: "plain", interrupted: "warn" }[r.state]}`, t(`night.state_${r.state}`))),
      el("td", el(".row", { style: "gap:4px" }, r.state === "interrupted" && el("button", { type: "button", disabled: running, onclick: act(async () => { await api("/api/night", { method: "POST", body: { resume: r.id } }); reload(); }) }, t("night.continue")),
        r.state !== "running" && el("button.quiet.danger", { type: "button", onclick: act(async () => { if (await confirmBox(t("night.delete_title"), t("night.delete_text"), t("docs.delete"))) { await api(`/api/night/${r.id}`, { method: "DELETE" }); reload(); } }) }, t("docs.delete"))))))))) : el("p.empty", t("night.no_reports"))));
  return box;
}
const headline = (c) => t("night.headline", { conflicts: c.conflicts, overdue: c.overdue, totals: c.totals });

function nightProgress() {
  const box = el("section.panel");
  const draw = async () => {
    const { progress: p } = await api("/api/night");
    if (p.state !== "running") { location.hash = `#night/${p.report}`; return; }
    box.replaceChildren(el(".row.between", el("h2", t("night.running")), el("button", { type: "button", onclick: act(async () => { await api("/api/night/stop", { method: "POST" }); toast(t("night.stopping")); }) }, t("night.stop"))),
      el("progress", { max: p.total, value: p.step, "aria-label": t("night.running") }), el("p.small.muted", t(`night.phase_${p.phase}`, { n: p.step + 1, total: p.total, name: p.name || "" })));
  };
  draw().catch(report); poll(box, 1500, draw);
  return box;
}

const daysLeft = (n) => n ? t(`night.due_${n < 0 ? "overdue" : "left"}${Math.abs(n) === 1 ? "_one" : ""}`, { n: Math.abs(n) }) : t("night.due_today");

async function reportPage(id) {
  const r = await api(`/api/night/${id}`);
  const c = r.counts;
  const quote = (q) => el(".quote", el("span.small.muted", `${q.doc} ${q.heading}`), el("p", tidy(q.quote)));
  const figure = (key, n) => el(`div${n ? ".bad" : ""}`, el("p.small.muted", t(`night.fig_${key}`)), el("p.big", n === null ? "–" : num(n)));
  const bad = r.totals.filter((x) => !x.ok);
  const due = r.due.filter((x) => x.state !== "done").sort((a, b) => a.days - b.days);
  return el(".stack", { style: "gap:16px" },
    el(".row.between.no-print", el("a", { href: "#night" }, t("night.back")), el(".row",
      el("button", { type: "button", onclick: () => print() }, t("night.print")),
      r.state === "done" && el(`button${r.confirmed ? "" : ".primary"}`, { type: "button", "aria-pressed": String(r.confirmed), onclick: act(async () => { await api(`/api/night/${id}`, { method: "PUT", body: { confirmed: !r.confirmed } }); toast(t(r.confirmed ? "ask.useful_off" : "ask.useful_on", { n: num(info.minutes.night * r.docs.length) })); reload(); }) }, t(r.confirmed ? "night.confirmed" : "night.confirm")))),
    el("section.panel", el("h2", t("night.report_title", { date: when(r.created) })),
      el(".figures", figure("conflicts", r.ai ? c.conflicts : null), figure("totals", c.totals), figure("overdue", c.overdue), figure("soon", c.soon)),
      el("p.small.muted", { style: "margin-top:12px" }, r.ai ? t("night.made_by", { docs: r.docs.length, pairs: r.pairs, model: r.model, time: duration(r.seconds) }) + (r.from_ssd ? ` ${t("night.made_from_ssd")}` : "") : t("night.made_without_ai")),
      r.state === "interrupted" && el(".note.warn", t("night.interrupted_note")),
      r.ai_error && el(".note.warn", errorText(r.ai_error.code, r.ai_error.params), " ", !r.ai && t("night.rules_only"))),
    el("section.panel", el("h2", t("night.fig_conflicts")), r.conflicts.length ? r.conflicts.map((x) => el("article.conflict", el(".row.between", el("h3", tidy(x.topic)), el("span.tag.ok", t("night.quote_ok"))), el(".two", quote(x.a), quote(x.b)), el("p", tidy(x.why)))) : el("p.muted", t(r.ai ? "night.none_found" : "night.needs_ai")),
      r.rejected.length ? el("details", { style: "margin-top:12px" }, el("summary", t("night.rejected", { n: r.rejected.length })), el("p.small.muted", t("night.rejected_text")), r.rejected.map((x) => el("article.conflict", el("h3", tidy(x.topic)), el(".two", quote(x.a), quote(x.b))))) : null),
    el("section.panel", el("h2", t("night.fig_totals")), r.totals.length ? el(".scroll", el("table", el("thead", el("tr", ["doc", "column", "written", "computed", "judge"].map((k) => el(`th${["written", "computed"].includes(k) ? ".num" : ""}`, t(`night.${k}`))))),
      el("tbody", [...bad, ...r.totals.filter((x) => x.ok)].map((x) => el("tr", el("td", x.doc), el("td", x.column), el("td.num", num(x.written, 4)), el("td.num", num(x.computed, 4)), el("td", x.ok ? el("span.tag.ok", t("night.match")) : el("span.tag.bad", t("night.mismatch", { n: num(Math.abs(x.difference), 4) })))))))) : el("p.muted", t("night.no_tables")), el("p.small.muted", { style: "margin-top:8px" }, t("night.by_code"))),
    el("section.panel", el("h2", t("night.todo")), due.length ? el(".scroll", el("table", el("thead", el("tr", ["due", "line", "doc"].map((k) => el("th", t(`night.${k}`))))), el("tbody", due.map((x) => el("tr", el("td.date", day(x.due), el("br"), el(`span.tag.${{ overdue: "bad", soon: "warn", open: "plain" }[x.state]}`, daysLeft(x.days))), el("td", x.line), el("td", x.doc)))))) : el("p.muted", t("night.no_todo"))),
    r.summaries.length ? el("section.panel", el("h2", t("night.summaries")), r.summaries.map((s) => el(".source", el("b", s.doc), s.cut ? el("span.tag.warn", { style: "margin-left:8px" }, t("night.cut")) : null, el("p", answerBody(s.summary, s.unknown_numbers)), s.check ? el("p.small", el("b", `${t("night.check_point")}: `), answerBody(s.check, s.unknown_numbers)) : null))) : null);
}

startApp({ name: "LocalMind", home: "ask", menu: [[null, ["ask", "docs", "night", "models", "savings", "audit", "settings"]]],
  pages: (i) => { info = i; return { ask: askPage, docs: docsPage, night: nightPage }; } });
