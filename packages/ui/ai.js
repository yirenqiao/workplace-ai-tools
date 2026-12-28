// Screens that every app shares: first-start wizard, status, models, savings, audit log, AI settings.
import { withLinks, act, api, confirmBox, dialog, el, fill, gb, inTurn, lang, money, num, poll, report, setCurrency, t, tidy, toast, when } from "./core.js";

export const levelTag = (level) => el(`span.tag.${level}`, t(`level.${level}`));
const pct = (d) => d.total ? Math.floor((d.done / d.total) * 100) : 0;
const duration = (s) => s >= 3600 ? t("time.hours", { n: num(s / 3600, 1) }) : s >= 60 ? t("time.minutes", { n: num(Math.ceil(s / 60)) }) : t("time.seconds", { n: num(Math.ceil(s)) });

export const reasonText = (r) => t(`reason.${r.code}`, { count: r.count, word: r.word,
  types: (r.types || []).map((x) => t(`pii.${x}`)).join(t("common.comma")) });

// ---------------------------------------------------------------- status
/** The two chips at the top right: which model, and where the text is processed. */
export function statusChips(openModels) {
  const box = el(".row", { "aria-live": "polite" });
  let last = "";
  const draw = (s) => {
    const key = JSON.stringify([s.engine, s.local, s.external, s.setup.state, s.setup.phase]);
    if (key === last) return;
    last = key;
    const starting = s.local.loading || (s.setup.state === "running" && s.setup.phase === "start");
    const model = s.engine === "none" ? t("status.no_ai") : starting ? t("status.loading")
      : s.local.running ? s.local.label : s.engine === "auto" && s.external.ready ? s.external.model : t("status.no_model");
    const place = s.engine === "auto" && s.external.ready ? ["warn", t("status.place_split")] : ["ok", t("status.place_local")];
    box.replaceChildren(
      el("button.tag", { type: "button", onclick: openModels, title: t("status.model_hint") }, `${t("status.model")}: ${model}`),
      el(`span.tag.${place[0]}`, { title: t("status.place_hint") }, place[1]));
  };
  const refresh = async () => draw(await api("/core/status"));
  refresh().catch(() => {});
  poll(box, 3000, refresh);
  return { box, refresh };
}

// ---------------------------------------------------------------- setup progress
const PHASES = ["runtime", "model", "start", "health"];

/** Progress of download -> start -> health check. onDone runs once when it is finished. */
export function setupProgress(onDone) {
  const box = el(".stack");
  let finished = false;
  const step = async () => {
    const s = await api("/core/status");
    const { setup } = s;
    const job = s.downloads.find((d) => d.id === (setup.phase === "runtime" ? "runtime" : setup.model));
    const steps = ["deep", "search"].includes(setup.purpose) ? PHASES.slice(0, 2) : PHASES;
    const at = steps.indexOf(setup.phase);
    const list = el("ol.setup-steps", steps.map((p, i) => {
      const state = setup.state === "done" || i < at ? "done" : i === at ? "now" : "wait";
      return el("li", { className: state, "aria-current": state === "now" ? "step" : null }, t(`setup.phase_${p}`),
        state === "done" ? el("span.small.muted", ` ${t("setup.finished")}`) : null);
    }));
    const parts = [list];
    if (job && ["running", "paused", "verifying"].includes(job.state) && setup.phase !== "start" && setup.phase !== "health") {
      parts.push(el(".stack", { style: "gap:6px" },
        el("progress", { max: 100, value: pct(job), "aria-label": t("setup.download") }),
        el(".row.between.small.num",
          el("span", `${gb(job.done)} / ${gb(job.total)} (${pct(job)}%)`),
          el("span", job.state === "verifying" ? t("setup.verifying") : job.speed ? t("setup.speed", { speed: num(job.speed / 1e6, 1), left: job.eta == null ? "–" : duration(job.eta) }) : "")),
        el(".row", job.state === "paused"
          ? el("button.primary", { type: "button", onclick: act(() => api("/core/setup", { method: "POST", body: { model: setup.model, accept_license: true, lang, purpose: setup.purpose } })) }, t("setup.resume"))
          : el("button", { type: "button", onclick: act(() => api(`/core/downloads/${job.id}/pause`, { method: "POST" })) }, t("setup.pause")),
        el("button.quiet.danger", { type: "button", onclick: act(() => api(`/core/downloads/${job.id}/cancel`, { method: "POST" })) }, t("setup.cancel")))));
    }
    if (setup.phase === "health" && setup.state === "running") {
      const h = await api("/core/health");
      parts.push(el("progress", { max: h.total || 10, value: h.step || 0, "aria-label": t("health.title") }),
        el("p.small.muted", h.task ? t("health.running", { n: (h.step || 0) + 1, total: h.total, task: t(`health.task_${h.task}`) }) : ""));
    }
    if (setup.state === "error") {
      parts.push(el(".note.bad", el("p", withLinks(t(`error.${setup.error.code}`, setup.error.params))), el("p.small", t("setup.error_go_on"))),
        el(".row", el("button.primary", { type: "button", onclick: act(() => api("/core/setup", { method: "POST", body: { model: setup.model, accept_license: true, lang, purpose: setup.purpose } })) }, t("setup.retry"))));
    }
    if (setup.state === "cancelled") parts.push(el("p.muted", t("setup.cancelled")));
    box.replaceChildren(...parts);
    if (setup.state === "done" && !finished) { finished = true; onDone?.(); }
    if (setup.state !== "done") finished = false;
  };
  step().catch(report);
  poll(box, 1000, step);
  return box;
}

function modelCard(m, role, start) {
  return el("section.model-card", { className: `model-card ${role === "best" ? "best" : ""}` },
    el(".row.between", el("h3", m.label), el(`span.tag${role === "best" ? ".ok" : ""}`, t(`setup.role_${role}`))),
    el("dl.specs",
      el("dt", t("models.size")), el("dd.num", gb(m.size)),
      el("dt", t("models.memory")), el("dd.num", `${num(m.need_gb, 1)} GB`),
      el("dt", t("models.speed")), el("dd.num", t(m.measured_tps ? "models.tps_measured" : "models.tps_estimated", { n: num(m.tps, 1) })),
      el("dt", t("models.license")), el("dd", el("a", { href: m.license_url, target: "_blank", rel: "noopener" }, m.license))),
    el(`button${role === "best" ? ".primary" : ""}`, { type: "button", onclick: act(() => start(m)) },
      m.installed ? t("setup.use_installed") : t("setup.download_size", { size: gb(m.size) })));
}

export async function startSetup(model, purpose = "fast") {
  await api("/core/setup", { method: "POST", body: { model: model.id, accept_license: true, lang, purpose } });
}

/** First start: look at the PC, recommend, choose. */
export function wizard(done) {
  const box = el(".wizard.stack");
  const head = (n, title, lead) => [el("p.small.muted", t("setup.step", { n })), el("h1", title), lead ? el("p.muted", lead) : null];
  const finish = async (engine) => { await api("/core/settings", { method: "PUT", body: { setup_done: true, ...(engine ? { engine } : {}) } }); done(engine); };

  const one = async () => {
    box.replaceChildren(...head(1, t("setup.check_title"), t("setup.check_lead")), el("progress", { "aria-label": t("setup.check_title") }));
    const hw = await api("/core/hardware?refresh=true");
    box.replaceChildren(...head(1, t("setup.check_title"), t("setup.check_done")), el(".panel", hardwareTable(hw)),
      el(".row", el("button.primary", { type: "button", onclick: act(two) }, t("setup.see_recommend")),
        el("button.quiet", { type: "button", onclick: act(() => finish("none")) }, t("setup.without_ai"))));
  };
  const two = async () => {
    box.replaceChildren(...head(2, t("setup.thinking")), el("progress", { "aria-label": t("setup.thinking") }));
    const r = await api("/core/recommend");
    if (!r.best) {
      box.replaceChildren(...head(2, t("setup.too_small_title"), t("setup.too_small")), others());
      return;
    }
    const start = async (m) => { await startSetup(m); three(m); };
    box.replaceChildren(...head(2, t("setup.recommend_title", { model: r.best.label }), reason(r)),
      el(".model-cards", modelCard(r.best, "best", start), r.light && modelCard(r.light, "light", start), r.strong && modelCard(r.strong, "strong", start)),
      el("p.small.muted", t("setup.token_note")), el("p.small.muted", t("setup.consent")), others());
  };
  const others = () => el(".row", el("button", { type: "button", onclick: act(() => finish("auto")) }, t("setup.use_api")),
    el("button", { type: "button", onclick: act(() => finish("none")) }, t("setup.without_ai")));
  const three = (m) => {
    const later = el(".row", el("button.quiet", { type: "button", onclick: act(() => finish(null)) }, t("setup.background")));
    const ready = () => {
      later.remove();
      box.querySelector("h1").textContent = t("setup.ready_title", { model: m.label });
      box.append(healthSummary(m.id), el(".row", el("button.primary", { type: "button", onclick: act(() => finish(null)) }, t("setup.open_app"))));
    };
    box.replaceChildren(...head(3, t("setup.prepare_title", { model: m.label }), t("setup.prepare_lead")), setupProgress(ready), later);
  };
  one().catch(report);
  return box;
}

const reason = (r) => [t(`recommend.${r.reason}`, { budget: num(r.budget_gb, 1), need: num(r.best.need_gb, 1), tps: num(r.best.tps, 1) }),
  r.best.llmfit ? t("recommend.llmfit", { verdict: r.best.llmfit }) : ""].join(" ");

function hardwareTable(hw) {
  const rows = [["os", hw.os], ["cpu", `${hw.cpu} (${t("hw.cores", { n: hw.cores })})`],
    ["ram", t("hw.ram_value", { total: num(hw.ram_gb, 1), free: num(hw.ram_free_gb, 1) })],
    ["gpu", hw.gpus.length ? hw.gpus.map((g) => `${g.name} (${num(g.vram_gb, 1)} GB)`).join(", ") : t("hw.no_gpu")],
    ["disk", t(hw.disk.read_measured ? "hw.disk_value" : "hw.disk_value_write", { free: num(hw.disk_free_gb), read: num(hw.disk.read_mbps ?? 0), write: num(hw.disk.write_mbps ?? 0) })]];
  return el(".scroll", el("table", el("tbody", rows.map(([k, v]) => el("tr", el("th", { scope: "row" }, t(`hw.${k}`)), el("td", v))))));
}

function healthSummary(modelId) {
  const box = el("div");
  api("/core/health").then((h) => { const r = h.results[modelId]; if (r) box.append(healthResult(r)); }).catch(() => {});
  return box;
}

function healthResult(r) {
  const good = ["good", "usable"].includes(r.verdict);
  return el(".stack", { style: "gap:8px" },
    el(`.note.${good ? "ok" : "warn"}`, el("p", el("b", t("health.result", { score: r.score, total: r.total, tps: num(r.tps, 1) }))), el("p", t(`health.verdict_${r.verdict}`))),
    el("details", el("summary", t("health.details")), el(".scroll", el("table.mid",
      el("thead", el("tr", ["task", "passed", "answer"].map((k) => el("th", t(`health.col_${k}`))))),
      el("tbody", r.details.map((d) => el("tr", el("td", t(`health.task_${d.task}`)),
        el("td", el(`span.tag.${d.passed ? "ok" : "bad"}`, t(d.passed ? "health.pass" : "health.fail"))), el("td.small", { style: "white-space:pre-wrap" }, d.answer))))))),
    el("p.small.muted", t("health.measured_at", { time: when(r.at) })));
}

// ---------------------------------------------------------------- models page
export async function modelsPage(refreshStatus) {
  const box = el(".stack", { style: "gap:16px" });
  const draw = async () => {
    const [hw, rec, st, health] = await Promise.all([api("/core/hardware"), api("/core/recommend"), api("/core/status"), api("/core/health")]);
    const begin = async (m, purpose) => { await startSetup(m, purpose); await draw(); refreshStatus(); };
    const active = !["idle", "done"].includes(st.setup.state) || st.health_busy;
    const current = health.results[st.local.model];
    const row = (m) => {
      const inUse = st.local.running && st.local.model === m.id;
      const actions = [];
      if (inUse) actions.push(el("span.tag.ok", t("models.in_use")));
      else if (m.installed && m.fits) actions.push(el("button", { type: "button", disabled: active, onclick: act(() => begin(m, "fast")) }, t("models.use")));
      else if (!m.installed && (m.fits || (rec.deep && rec.deep.id === m.id))) actions.push(el("button", { type: "button", disabled: active || !m.disk_ok, onclick: act(() => begin(m, m.fits ? "fast" : "deep")) }, t("models.download")));
      if (m.installed) actions.push(el("button.quiet.danger", { type: "button", disabled: active, onclick: act(async () => {
        if (await confirmBox(t("models.delete_title"), t("models.delete_text", { model: m.label, size: gb(m.size) }), t("models.delete"))) { await api(`/core/models/${m.id}`, { method: "DELETE" }); await draw(); refreshStatus(); }
      }) }, t("models.delete")));
      const roles = [rec.best?.id === m.id && el("span.tag.ok", t("setup.role_best")), rec.deep?.id === m.id && el("span.tag", t("models.for_deep"))];
      return el("tr", el("td", el("b", m.label), el(".row", { style: "gap:6px" }, roles)), el("td.num", gb(m.size)), el("td.num", `${num(m.need_gb, 1)} GB`),
        el("td.num", num(m.tps, 1), m.measured_tps ? "" : el("span.small.muted", ` ${t("models.estimated_short")}`)),
        el("td", health.results[m.id] ? t("models.score", { score: health.results[m.id].score, total: health.results[m.id].total }) : "–"),
        el("td", el("a", { href: m.license_url, target: "_blank", rel: "noopener" }, m.license)),
        el("td", m.fits || m.installed ? el(".row", { style: "gap:4px" }, actions) : rec.deep?.id === m.id ? el(".row", actions) : el("span.small.muted", t("models.too_big"))));
    };
    box.replaceChildren(...[
      active && el("section.panel", el("h2", t("setup.progress_title")), setupProgress(async () => { await draw(); refreshStatus(); })),
      el("section.panel", el("h2", t("models.pc")), hardwareTable(hw)),
      rec.best && el("section.panel", el("h2", t("setup.recommend_title", { model: rec.best.label })), el("p", reason(rec))),
      el("section.panel", el("h2", t("models.list")), el(".scroll", el("table.mid",
        el("thead", el("tr", ["name", "size", "memory", "speed_col", "health", "license", "action"].map((k) => el(`th${["size", "memory", "speed_col"].includes(k) ? ".num" : ""}`, t(`models.${k}`))))),
        el("tbody", rec.all.map(row)))), el("p.small.muted", { style: "margin-top:10px" }, t("models.note"))),
      el("section.panel", el(".row.between", el("h2", t("health.title")),
        el("button", { type: "button", disabled: !st.local.running || active, onclick: act(async () => { await api(`/core/health?lang=${lang}`, { method: "POST" }); await draw(); }) }, t("health.start"))),
      el("p.muted", { style: "margin-bottom:12px" }, t("health.lead")),
      st.health_busy ? healthProgress(draw) : current ? healthResult(current) : el("p.muted", t(st.local.running ? "health.none" : "health.no_model"))),
    ].filter(Boolean));
  };
  await draw();
  return box;
}

function healthProgress(done) {
  const box = el(".stack", el("progress"));
  poll(box, 1000, async () => {
    const h = await api("/core/health");
    if (h.state !== "running") { await done(); return; }
    box.replaceChildren(el("progress", { max: h.total, value: h.step, "aria-label": t("health.title") }),
      el("p.small.muted", t("health.running", { n: h.step + 1, total: h.total, task: t(`health.task_${h.task || "summary"}`) })));
  });
  return box;
}

// ---------------------------------------------------------------- savings
export async function savingsPage(defaults) {
  const month = el("input", { type: "month", value: new Date().toLocaleDateString("sv").slice(0, 7), "aria-label": t("savings.month") });
  const settings = await api("/core/settings"), figures = el("div"), formula = el("section.panel");
  const wage = el("input", { type: "number", min: 0, step: "any", value: settings.hourly_wage, style: "width:9em" });
  const coin = el("select", ["GBP", "USD", "EUR", "JPY", "CNY", "AUD", "CAD", "NZD", "INR", "SGD", "HKD", "CHF"].map((c) => el("option", { value: c, selected: c === settings.currency }, c)));
  setCurrency(settings.currency);
  const minutes = Object.fromEntries(Object.entries(defaults).map(([k, v]) => [k, el("input", { type: "number", min: 0, step: 1, value: settings.minutes[k] ?? v, style: "width:7em" })]));
  let s;
  const load = async () => { s = await api(`/core/savings?month=${month.value}`); };
  const draw = () => {          // only the figures: the fields stay, because a person may go on typing while they are saved
    const most = Math.max(...s.days.map((d) => d.minutes), 1);
    figures.replaceChildren(
      el(".row", { style: "gap:40px;margin:10px 0 6px;align-items:flex-end" },
        el("div", el("p.muted.small", t("savings.time")), el("p.big", t("savings.hours", { n: num(s.minutes / 60, 1) }))),
        el("div", el("p.muted.small", t("savings.money")), el("p.big", money(s.money)))),
      el("p.small.muted", t("savings.rule")),
      s.days.length ? el("figure", { style: "margin-top:16px" }, el(".bars", { role: "img", "aria-label": t("savings.per_day") }, s.days.map((d) =>
        el(".bar", { title: `${d.day}: ${num(d.minutes)} ${t("unit.min")}` }, el("span.num.small", num(d.minutes)), el("i", { style: `height:${Math.max(4, (d.minutes / most) * 90)}px` }), el("span.num.small.muted", d.day.slice(8))))),
      el("figcaption.small.muted", t("savings.per_day"))) : el("p.empty", t("savings.empty")));
    formula.hidden = !s.rows.length;
    formula.replaceChildren(el("h2", t("savings.formula")), el(".scroll", el("table.mid",
      el("thead", el("tr", el("th", t("savings.feature")), el("th.num", t("savings.count")), el("th.num", t("savings.minutes_total")), el("th.num", t("savings.money_col")))),
      el("tbody", s.rows.map((r) => el("tr", el("td", t(`feature.${r.feature}`)), el("td.num", num(r.count)), el("td.num", num(r.total_minutes)), el("td.num", money(r.money))))))),
    el("p.small.muted.num", { style: "margin-top:10px" }, t("savings.calc", { minutes: num(s.minutes), wage: money(s.hourly_wage), money: money(s.money) })));
  };
  const next = inTurn(draw);
  month.addEventListener("change", act(() => next(load)));
  await load(); draw();
  return el(".stack", { style: "gap:16px" },
    el("section.panel", el(".row.between", el("h2", t("savings.title")), month), figures), formula,
    el("section.panel", el("h2", t("savings.assumptions")), el("p.muted.small", { style: "margin-bottom:12px" }, t("savings.assumptions_lead")),
      el(".row", { style: "gap:24px;align-items:flex-end" },
        el("label.field", el("span", t("savings.wage")), wage), el("label.field", el("span", t("savings.currency")), coin),
        Object.entries(minutes).map(([k, input]) => el("label.field", el("span", t(`savings.minutes_${k}`)), input)),
        el("button.primary", { type: "button", onclick: act(async () => {
          for (const f of [wage, ...Object.values(minutes)]) f.value ||= 0;
          const body = { currency: coin.value, hourly_wage: Number(wage.value), minutes: Object.fromEntries(Object.entries(minutes).map(([k, i]) => [k, Number(i.value)])) };
          await next(async () => { await api("/core/settings", { method: "PUT", body }); setCurrency(coin.value); await load(); });
          toast(t("common.saved"));
        }) }, t("common.save")))));
}

// ---------------------------------------------------------------- audit log
export async function auditPage() {
  const { rows, summary } = await api("/core/audit");
  const place = { local: "ok", external: "warn", none: "" };
  return el("section.panel", el("p.muted", { style: "margin-bottom:12px" }, t("audit.lead")),
    el(".row", { style: "gap:32px;margin-bottom:14px" }, ["local", "external", "none"].map((k) => el("div", el("p.small.muted", t(`place.${k}`)), el("p.big", num(summary[k] || 0))))),
    rows.length ? el(".scroll", el("table.mid",
      el("thead", el("tr", ["time", "feature", "place", "model", "level", "result", "hash"].map((k) => el("th", t(`audit.${k}`))))),
      el("tbody", rows.map((r) => el("tr", el("td.date", when(r.ts)), el("td", t(`feature.${r.feature}`)), el("td", el(`span.tag${place[r.destination] ? "." + place[r.destination] : ""}`, t(`place.${r.destination}`))),
        el("td", r.model || "–"), el("td", levelTag(r.level)), el("td.small", r.result === "ok" ? t("audit.ok") : t(`error.${r.result}`)),
        el("td", { style: "font-family:var(--mono)" }, r.hash.slice(0, 8))))))) : el("p.empty", t("audit.empty")));
}

// ---------------------------------------------------------------- AI settings
/** Every choice is saved at once. The fields stay in the page while that goes on: only what stands around them is drawn anew. */
export async function aiSettings(refreshStatus) {
  let s = await api("/core/settings");
  const draws = [], draw = () => draws.forEach((d) => d(s)), next = inTurn(draw), ahead = [];          // ahead: choices that show already, but are not stored yet
  const run = (call) => next(async () => { try { return await call(); } finally { s = Object.assign(await api("/core/settings"), ...ahead); refreshStatus(); } });
  const save = async (body) => {
    ahead.push(body); Object.assign(s, body); draw();
    await run(async () => { try { await api("/core/settings", { method: "PUT", body }); } finally { ahead.splice(ahead.indexOf(body), 1); } });
    toast(t("common.saved"));
  };
  const choice = (type, name, value, text, body, off = () => false) => {
    const input = el("input", { type, name, onchange: act(() => save(body(input.checked))) });
    draws.push(() => { input.checked = type === "radio" ? s[name] === value : s[name]; input.disabled = off(); });
    return el("label.check", input, text);
  };
  const long = (key) => el("span", el("b", t(key)), el("br"), el("span.small.muted", t(`${key}_text`)));
  const page = el(".stack", { style: "gap:16px" },
    el("section.panel", el("h2", t("settings.engine")), el(".stack", ["local", "auto", "none"].map((v) => choice("radio", "engine", v, long(`settings.engine_${v}`), () => ({ engine: v }), () => v === "auto" && s.external_lock)))),
    apiPanel({ draws, run, save, choice }),
    el("section.panel", el("h2", t("settings.guard")), el(".stack",
      choice("checkbox", "external_lock", true, long("settings.lock"), (on) => ({ external_lock: on, ...(on && s.engine === "auto" ? { engine: "local" } : {}) })),
      wordsEditor({ draws, save }))));
  draw();
  return page;
}

function wordsEditor({ draws, save }) {
  const area = el("textarea", { rows: 3, placeholder: t("settings.words_example") });
  draws.push((s) => fill(area, s.extra_confidential.join("\n")));
  return el(".field", el("span", t("settings.words")), el("p.small.muted", t("settings.words_text")), area,
    el(".row", el("button", { type: "button", onclick: act(() => { const words = [...new Set(area.value.split("\n").map((w) => w.trim()).filter(Boolean))]; area.value = words.join("\n"); return save({ extra_confidential: words }); }) }, t("common.save"))));
}

function apiPanel({ draws, run, save, choice }) {
  const provider = el("select", { onchange: act(() => save({ provider: provider.value, provider_model: "" })) },
    el("option", { value: "" }, t("settings.choose")), ["anthropic", "openai", "gemini", "compatible"].map((p) => el("option", { value: p }, t(`settings.provider_${p}`))));
  const fields = el("div", { style: "display:contents" });          // they belong to one provider, so another choice brings new ones
  const panel = el("section.panel", el("h2", t("settings.api")), el("p.small.muted", { style: "margin-bottom:12px" }, t("settings.api_text")), el(".stack",
    el("label.field", el("span", t("settings.provider")), provider), fields,
    el(".field", { role: "group", "aria-label": t("settings.external_max") }, el("span", t("settings.external_max")), ["public", "internal"].map((v) =>
      choice("radio", "external_max", v, el("span", t(`settings.external_max_${v}`)), () => ({ external_max: v })))),
    el("p.small.muted", t("settings.external_never")),
    choice("checkbox", "confirm_external", true, el("span", t("settings.confirm_external")), (on) => ({ confirm_external: on }))));
  let shown = "", redraw;
  draws.push((s) => {
    panel.hidden = s.engine !== "auto";
    provider.value = s.provider;
    if (shown !== s.provider) { shown = s.provider; const made = shown ? providerFields(shown, run, save) : { nodes: [] }; redraw = made.draw; fields.replaceChildren(...made.nodes); }
    redraw?.(s);
  });
  return panel;
}

function providerFields(name, run, save) {
  const key = el("input", { type: "password", autocomplete: "off", style: "width:24em" });
  const model = el("input", { type: "text", style: "width:20em" });
  const url = el("input", { type: "url", placeholder: "https://llm.example.co.jp/v1", style: "width:24em" });
  const missing = el("p.note.warn.small", t("error.api_model_missing"));
  const remove = el("button.quiet.danger", { type: "button", onclick: act(async () => { await run(() => api(`/core/keys/${name}`, { method: "DELETE" })); toast(t("common.saved")); }) }, t("settings.key_delete"));
  /** What stands in the fields now. The key leaves its field when it has arrived. */
  const store = () => {
    const typed = key.value, body = { provider_model: model.value.trim(), ...(name === "compatible" ? { provider_url: url.value.trim() } : {}) };
    return run(async () => {
      let note = "";
      if (typed.trim()) { note = t((await api(`/core/keys/${name}`, { method: "PUT", body: { key: typed } })).stored === "keystore" ? "settings.key_in_keystore" : "settings.key_in_memory"); if (key.value === typed) key.value = ""; }
      await api("/core/settings", { method: "PUT", body });
      return note;
    });
  };
  return {
    draw: (s) => {
      key.placeholder = t(s.keys[name] ? "settings.key_saved" : "settings.key_enter");
      fill(model, s.provider_model); fill(url, s.provider_url);
      missing.hidden = !s.keys[name] || !!s.provider_model; remove.hidden = !s.keys[name];
    },
    nodes: [
      ...(name === "compatible" ? [el("label.field", el("span", t("settings.url")), url)] : []),
      el("label.field", el("span", t("settings.key")), key),
      el("label.field", el("span", t("settings.model")), model), missing,
      el(".row",
        el("button.primary", { type: "button", onclick: act(async () => { toast(await store() || t("common.saved")); }) }, t("common.save")),
        el("button", { type: "button", onclick: act(async () => {
          await store();
          const { models } = await api("/core/provider-models");
          const pick = el("select", { size: 12, style: "width:100%" }, models.map((m) => el("option", { value: m }, m)));
          pick.value = models.includes(model.value.trim()) ? model.value.trim() : models[0];     // a list box starts with nothing chosen
          const ok = await dialog(t("settings.model_pick"), pick, [{ label: t("common.cancel"), value: false }, { label: t("settings.model_use"), value: true, primary: true }]);
          if (ok && pick.value) { model.value = pick.value; await save({ provider_model: pick.value }); }
        }) }, t("settings.model_list")), remove)],
  };
}

/** Shows exactly what would leave the PC. Resolves true when the user agrees. */
export const confirmSend = (event) => dialog(t("send.title"), el(".stack",
  el("p", t("send.text", { model: event.model })),
  event.masked ? el(".note.ok", t("send.masked", { count: event.masked })) : null,
  el("pre.text", { tabindex: 0 }, event.outgoing.filter((m) => m.role !== "system").map((m) => m.content).join("\n\n----\n\n"))),
[{ label: t("send.no"), value: false }, { label: t("send.yes"), value: true, primary: true }]);

export { duration, lang, tidy };
