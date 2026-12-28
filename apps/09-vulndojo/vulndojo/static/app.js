import { act, api, confirmBox, el, errorText, lang, lines, num, poll, report, t, toast, when, whenCalm } from "/ui/core.js";
import { reload, startApp } from "/ui/shell.js";

let info;
const put = (path, body) => api(path, { method: "PUT", body });
const post = (path, body = {}) => api(path, { method: "POST", body });
const comma = (list) => list.join(t("common.comma"));
const get = (path) => { const a = el("a", { href: path, download: "", hidden: true }); document.body.append(a); a.click(); a.remove(); };
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const readable = (path) => { try { return decodeURIComponent(path.replaceAll("+", " ")); } catch { return path; } };
const because = (p) => t(`reason.${p.reason}`, p.params);
const nameOf = (g) => g.kind === "other" ? g.name : t(`kind.${g.kind}`);
const SIGHT = { through: "ok", tried: "warn", blind: "bad", nothing_to_see: "plain", "": "plain" };
const WHEN = { now: "bad", month: "warn", later: "plain", done: "ok", none: "plain" };
const VERDICT = { sure: "bad", likely: "warn", unsure: "plain", false: "ok", notice: "plain" };

// ---------------------------------------------------------------- the watch
function sentinelPanel(status, change) {
  const button = (key, method) => el("button", { type: "button", onclick: act(async () => { await api("/api/sentinel", { method }); await change(); }) }, t(key));
  return el(`section.panel.watcher.${status}`, el(".row.between", el(".row", el(`i.lamp.${status}`), el("b", t("sentinel.title"))), status === "ready" ? button("sentinel.begin", "POST") : status === "on" ? button("sentinel.end", "DELETE") : null),
    el("p.small", t(`sentinel.${status}`)), el("p.small.muted", status === "off" ? t("sentinel.how", { port: String(info.sentinel_port) }) : status === "ready" ? t("sentinel.adds") : ""));
}

// ---------------------------------------------------------------- the ten holes
async function dojoPage() {
  const box = el(".stack", { style: "gap:18px" }), watcher = el("div"), tiles = el(".tiles"), list = el(".holes"), buttons = el(".row.between");
  let last = "";
  const draw = async (d) => {
    d ??= await api("/api/dojo");
    const key = JSON.stringify(d);
    if (key === last) return;
    last = key;
    whenCalm(() => {
      const L = d.lessons, all = L.length, through = L.filter((x) => x.through), logged = through.filter((x) => x.logged), seen = logged.filter((x) => ["through", "tried"].includes(x.sight)), blind = logged.filter((x) => x.sight === "blind"), done = L.filter((x) => x.again && !x.again.through);
      watcher.replaceChildren(sentinelPanel(d.sentinel, draw));
      const tile = (key_, n, of, tone = "") => el(`.tile${tone}`, el("span.small.muted", t(key_)), el("b", t("dojo.of", { n: num(n), all: num(of) })));
      tiles.replaceChildren(tile("dojo.t_through", through.length, all), tile("dojo.t_seen", seen.length, logged.length), tile("dojo.t_blind", blind.length, logged.length, blind.length ? ".alarm" : ""), tile("dojo.t_fixed", done.length, all));
      const cell = (label, tone, text) => el("span.step", el("small", t(label)), el(`span.tag.${tone}`, text));
      const first = L.every((x) => x.through === null);
      list.replaceChildren(...L.map((x, n) => el("a.hole", { href: `#lesson/${x.code}` }, el("span.no", String(n + 1)), el("span.name", el("b", t(`kind.${x.code}`)), first && n === 0 && el("span.tag.warn", t("dojo.start_here"))),
        x.through === null ? el("span.small.muted.steps", t("dojo.none")) : el("span.steps", cell("dojo.attack", x.through ? "bad" : "ok", t(x.through ? "dojo.through" : "dojo.stopped")), cell("dojo.watch", SIGHT[x.sight], x.sight === "nothing_to_see" ? "–" : t(x.sight === "blind" ? "dojo.t_blind" : x.sight ? "dojo.seen" : "sight.wait")),
          cell("dojo.repair", x.fixed ? "ok" : "plain", t(x.again && !x.again.through ? "dojo.retested" : x.fixed ? "dojo.repaired" : "dojo.open"))))));
    });
  };
  buttons.append(el("button.primary", { type: "button", onclick: act(async () => { await draw(await post("/api/dojo/all")); }) }, t("dojo.all")),
    el("button.quiet", { type: "button", onclick: act(async () => { if (await confirmBox(t("dojo.restart"), t("dojo.restart_text"), t("dojo.restart_do"))) await draw(await post("/api/dojo/restart")); }) }, t("dojo.restart")));
  await draw();
  box.append(el("p.lead", { style: "margin:0" }, t("dojo.lead")), el(".note.ok", el("b", t("dojo.shop")), " ", el("span.tag.plain", t("sample.tag")), el("p.small", t("dojo.safe"))), watcher, tiles, buttons, list);
  poll(box, 2000, draw);
  return box;
}

// ---------------------------------------------------------------- one hole: attack, notice, repair, attack again, on one screen
const picture = (t_, title) => t_?.page ? el("iframe.screen", { sandbox: "", srcdoc: t_.page, title, tabIndex: -1 }) : t_?.headers?.length ? el("pre.screen.text", t_.headers.map(([k, v]) => `${k}: ${v}`).join("\n")) : el(".screen.empty", "–");

async function lessonPage(code) {
  let d = await api(`/api/dojo/${code}`), playing = false, shown = "";
  const box = el(".stack", { style: "gap:16px" }), top = el("section.panel"), four = el(".four"), under = el(".stack", { style: "gap:16px" });
  const call = async (what, body) => { d = await post(`/api/dojo/${code}/${what}`, body); draw(); };
  const look = async () => { d = await api(`/api/dojo/${code}`); draw(); };
  const pending = () => [d.first, d.again].some((x) => x && d.logged && !x.watch);

  function result(x) {
    const s = x.steps.at(-1), form = Object.entries(s.form);
    return [el(`p.verdict.${x.through ? "bad" : "ok"}`, t(x.through ? "lesson.r_through" : "lesson.r_stopped")),
      el("p.label", t("lesson.sent")), el("code.box", `${s.method} ${readable(s.path)}`, form.length > 0 && `\n${form.map(([k, v]) => `${k}=${v}`).join("&")}`), x.requests > 1 && el("p.small.muted", t("lesson.requests", { n: num(x.requests) })),
      x.through && [el("p.label", t("lesson.proof")), el("code.box.hit", x.proof), x.proof.includes("DOJO-") && el("p.small.muted", t("lesson.marker"))]];
  }
  function watched(x) {
    if (!d.logged) return [el("p.verdict.plain", "–"), el("p.small", t("sight.nothing_to_see"))];
    if (!x.watch) return [el("p.verdict.plain.busy", t("lesson.waiting")), el("p.small.muted", t("lesson.waiting_long"))];
    const w = x.watch, good = x.through ? w.got === "yes" || w.got === "maybe" : w.got !== "none";
    return [el(`p.verdict.${!x.through ? "ok" : w.got === "none" ? "bad" : good ? "ok" : "warn"}`, t(`got.${w.got}`)), x.through && el("p.small", t(`sight.${x.sight}`)), el("p.small.muted", w.by === "simple" ? el("span.tag.warn", t("sentinel.simple")) : `LogSentinel AI　${t("lesson.took", { n: num(w.seconds, 1) })}`),
      w.late && el("p.small.muted", t("sentinel.late")), w.url && el("a.small", { href: w.url, target: "_blank", rel: "noopener" }, t("lesson.open_there")), el("p.label", t("lesson.logline")), el("code.box.log", x.log)];
  }
  function draw() {
    const key = JSON.stringify([d, playing]);
    if (key === shown) return;
    shown = key;
    whenCalm(() => {
      const a = d.first, b = d.again, busy = playing;
      const button = (key_, what, body, primary) => el(`button${primary ? ".primary" : ""}`, { type: "button", disabled: busy, onclick: act(() => call(what, body)) }, t(key_));
      top.replaceChildren(el(".row.between", el("div", { style: "flex:1 1 24em" }, el("b.big-name", t(`kind.${code}`)), el("p", el("span.muted", `${t("lesson.harm")}${t("common.colon")}`), t(`harm.${code}`))), el("button.primary.play", { type: "button", disabled: busy, onclick: act(play) }, t(playing ? "lesson.playing" : "lesson.play"))));
      const stage = (n, title, state, ...body) => el(`section.panel.stage.${state}`, el(".stage-head", el("i", String(n)), el("h2", title)), ...body.flat(3).filter(Boolean));
      four.replaceChildren(
        stage(1, t("lesson.s1"), a ? a.through ? "bad" : "ok" : "next", a ? result(a) : null, !d.fixed && button("lesson.do1", "attack", {}, !a)),
        stage(2, t("lesson.s2"), !a ? "idle" : "done", a ? watched(a) : el("p.small.muted", t("lesson.first"))),
        stage(3, t("lesson.s3"), d.fixed ? "ok" : a ? "next" : "idle", el("p.small", t(`repair.${code}`)), d.fixed ? [el("p.verdict.ok", t("lesson.fixed_now")), button("lesson.undo3", "repair", { on: false })] : a ? button("lesson.do3", "repair", { on: true }, true) : null,
          (a || d.fixed) && el("details", { open: true }, el("summary.small", t("lesson.diff")), el("pre.diff", d.diff.map(([sign, line]) => el(`span.${{ "-": "minus", "+": "plus" }[sign] || "same"}`, `${sign} ${line}\n`))))),
        stage(4, t("lesson.s4"), b ? b.through ? "bad" : "ok" : d.fixed ? "next" : "idle", b ? [result(b), b.works !== undefined && el(`p.small.${b.works ? "good" : "warn-text"}`, t(b.works ? "lesson.works" : "lesson.broken")), el("p.label", t("dojo.watch")), watched(b).slice(0, b.watch ? 3 : 2)] : el("p.small.muted", t("lesson.repair_first")), d.fixed && button("lesson.do4", "attack", {}, !b)));
      const said = b && !b.through ? "v_done" : a?.through && ["blind", "tried", "through"].includes(a.sight) ? `v_${a.sight}` : "";
      under.replaceChildren(...[said && el(`.note.${said === "v_done" ? "ok" : "warn"}`, el("b", t(`lesson.${said}`)), a?.through && said === "v_done" && a.sight === "blind" && ` ${t("lesson.v_blind")}`),
        a && el("section.panel", el("h2", t("lesson.screens")), el(".pair", el("figure", el("figcaption.small", t("lesson.before")), picture(a, t("lesson.before"))), el("figure", el("figcaption.small", t("lesson.after")), picture(b, t("lesson.after")))), el("p.small.muted", t("lesson.visitor", { ip: a.visitor })))].filter(Boolean));
    });
  }
  /** All four steps after each other. Every step waits for the one before, and the screen stays long enough to be read. */
  async function play() {
    playing = true;
    const alive = () => box.isConnected, settle = async () => { while (alive() && pending()) { await wait(700); await look(); } };
    try {
      if (d.fixed) await call("repair", { on: false });
      for (const [what, body] of [["attack", {}], ["repair", { on: true }], ["attack", {}]]) { if (!alive()) return; await call(what, body); await settle(); await wait(1200); }
    } finally { playing = false; if (alive()) draw(); }
  }
  draw();
  box.append(el("a.small", { href: "#dojo" }, t("lesson.back")), top, four, under);
  poll(box, 1000, async () => { if (!playing && pending()) await look(); });
  return box;
}

// ---------------------------------------------------------------- reports
async function reportsPage() {
  const box = el(".stack", { style: "gap:18px" }), list = el(".stack", { style: "gap:12px" }), lab = el("section.panel"), file = el("input", { type: "file", accept: ".json,application/json", hidden: true });
  let last = "", lastLab = "";
  const upload = act(async (files) => { let id; for (const f of files) { const form = new FormData(); form.append("file", f); ({ id } = await api("/api/reports", { method: "POST", form })); } file.value = ""; if (id) { toast(t("reports.added")); location.hash = `#report/${id}`; } });
  file.addEventListener("change", () => upload([...file.files]));
  const drop = el("section.panel.drop", { ondragover: (e) => { e.preventDefault(); drop.classList.add("on"); }, ondragleave: () => drop.classList.remove("on"), ondrop: (e) => { e.preventDefault(); drop.classList.remove("on"); upload([...e.dataTransfer.files]); } }, file, el("button.primary", { type: "button", onclick: () => file.click() }, t("reports.add")), el("p.small.muted", { style: "margin-top:8px" }, t("reports.drop", { mb: num(info.max_mb) })), el("p.small.muted", t("reports.only_reads")));
  async function draw() {
    const d = await api("/api/reports"), key = JSON.stringify(d);
    if (key === last) return;
    last = key;
    whenCalm(() => list.replaceChildren(...(d.length ? d.map((r) => el(".case", el(".row.between", el("a.row.plainlink", { href: `#report/${r.id}` }, el("b.name", r.name), el("span.tag.plain", t(`source.${r.source}`)), el("span.small.muted", when(r.about.at || r.added))), el("button.quiet.danger", { type: "button", "aria-label": `${r.name} ${t("common.delete")}`, onclick: act(async () => { if (await confirmBox(t("reports.remove_title"), t("reports.remove_text", { name: r.name }), t("common.delete"))) { await api(`/api/reports/${r.id}`, { method: "DELETE" }); await draw(); } }) }, t("common.delete"))),
      el("p.small.muted", `ZAP ${r.about.version}　${t("reports.places", { alerts: num(r.counts.alerts), places: num(r.counts.places) })}`), el(".row", el("span.tag.bad", t("reports.now", { n: num(r.counts.now) })), el("span.tag.warn", t("reports.real", { n: num(r.counts.real - r.counts.done) })), el("span.tag.plain", t("reports.unsure", { n: num(r.counts.unsure) })), el("span.tag.ok", t("reports.false", { n: num(r.counts.false) }))))) : [el("section.panel.empty", t("reports.none"))])));
  }
  async function drawLab() {
    const d = await api("/api/lab"), key = JSON.stringify(d);
    if (key === lastLab) return;
    lastLab = key;
    const steps = ["pull", "shop", "scan", "report"], running = d.state === "running";
    whenCalm(() => lab.replaceChildren(...[el("h2", t("lab.title")), el("p.small", t("lab.text")), d.docker !== "on" ? el(".note", t(`lab.${d.docker}`)) : null, d.docker === "on" && d.missing_gb > 0 && !running && el("p.small.muted", t("lab.get", { gb: num(d.missing_gb, 1) })),
      running && el("ol.lab", steps.map((s) => el(`li${s === d.step ? ".on" : steps.indexOf(s) < steps.indexOf(d.step) ? ".done" : ""}`, t(`lab.${s}`)))), d.state === "done" && el(".note.ok", t("lab.done", { n: num(d.seconds / 60, 1) })), d.state === "failed" && el(".note.bad", errorText(d.error.code, d.error.params)),
      d.docker === "on" && el(".row", { style: "margin-top:10px" }, running ? el("button", { type: "button", onclick: act(async () => { await api("/api/lab", { method: "DELETE" }); await drawLab(); }) }, t("lab.stop")) : el("button", { type: "button", onclick: act(async () => { await post("/api/lab"); await drawLab(); }) }, t("lab.start")), el("span.small.muted", t("lab.time")))].filter(Boolean)));
  }
  await draw();
  drawLab();
  box.append(el("p.lead", { style: "margin:0" }, t("reports.lead")), list, drop, lab);
  poll(box, 3000, async () => { await draw(); await drawLab(); });
  return box;
}

async function reportPage(id) {
  let d;
  try { d = await api(`/api/reports/${id}`); } catch (e) { if (e.code !== "report_missing") throw e; return el(".stack", el("section.panel.empty", el("p", errorText(e.code)), el("a.button", { href: "#reports" }, t("report.back")))); }
  const box = el(".stack", { style: "gap:16px" }), tiles = el(".tiles"), own = el("div"), groups = el(".stack", { style: "gap:18px" }), open = new Set();
  const fresh = async () => { d = await api(`/api/reports/${id}`); draw(); };

  function card(g) {
    const p = g.places[0], body = el(".finding-body");
    const node = el(`details.finding.${VERDICT[g.final]}`, { open: open.has(g.key) }, el("summary", el("span.row", el(`span.tag.${WHEN[g.rank.when]}`, ["sure", "likely"].includes(g.final) ? t(`when.${g.rank.when}`) : t(`verdict.${g.final}`)), el("b", nameOf(g)), g.rank.score > 0 && el("span.small.muted", t("report.score", { n: num(g.rank.score, 1) }))),
      el("span.small.muted", g.source === "own" ? el("span.tag.plain", t("report.own_tag")) : g.name, " ", t("report.places", { n: num(g.count) }), g.said ? el("span.tag.warn", t("report.said")) : null), el("span.small.reason", because(p))), body);
    const fill = () => {
      if (body.childElementCount) return;
      const note = el("textarea", { rows: 2, maxLength: 1000, lang: "ja", "aria-label": t("report.note") }, g.note), ai = el("div");
      note.addEventListener("change", act(async () => { const now = note.value; const r = await put(`/api/reports/${id}/findings/${g.key}`, { note: now }); g.note = r.note; toast(t("common.saved")); }));
      const opinion = (o) => o && ai.replaceChildren(el(`.note.small${o.found ? "" : ".warn"}`, o.found ? [el("b", t(`report.ai_${o.verdict}`)), el("p", o.why), el("p.muted", t("report.ai_quote")), el("code.box", o.quote)] : el("p", t("report.ai_none")), el("p.muted", t("report.ai_note"), " ", o.model)));
      const decide = (verdict) => act(async () => { await put(`/api/reports/${id}/findings/${g.key}`, { verdict }); await fresh(); });
      const askAi = act(async () => { ai.replaceChildren(el("p.small.muted", t("common.loading"))); for await (const e of lines(`/api/reports/${id}/findings/${g.key}/opinion`, { lang })) { if (e.type === "error") ai.replaceChildren(el(".note.warn.small", errorText(e.code, e.params))); if (e.type === "result") { g.opinion = e; opinion(e); } } });
      body.append(...[["sure", "likely"].includes(g.final) && el("p", t(`harm.${g.kind}`)),
        el("div", el("p.label", t("report.why")), g.places.slice(0, 6).map((x) => el(".place", el("code.where", `${x.method} ${readable(x.uri)}`), el("p.small", because(x)), x.attack && el("p.small.muted", `${t("report.sent")}${t("common.colon")}`, el("code", x.attack.slice(0, 200))), x.quote && el("code.box", x.quote))), g.count > 6 && el("p.small.muted", t("report.more", { n: num(g.count - 6) }))),
        ["sure", "likely"].includes(g.final) && el("div", el("p.label", t("report.repair")), el("p", t(`repair.${g.kind}`)), g.lesson && el("p.small", `${t("dojo.watch")}${t("common.colon")}${t(`sight.${g.lesson.sight || "wait"}`)}`), g.lesson && el("a.small", { href: `#lesson/${g.kind}` }, t("report.to_lesson"))),
        g.rank.score > 0 && el("p.small.muted", t("report.sum", { base: num(g.rank.base, 1), share: num(g.rank.share, 1), blind: num(g.rank.blind, 1), score: num(g.rank.score, 1) }), " ", t("report.sum_note")),
        g.source !== "own" && p.status > 0 && el("details", { ontoggle: act(async (e) => { const pre = e.currentTarget?.querySelector?.("pre"); if (pre && !pre.textContent) pre.textContent = (await api(`/api/reports/${id}/findings/${g.key}`)).places[0].answer; }) }, el("summary.small", t("report.answer")), el("pre.text.answer")),
        g.source !== "own" && el("div", el("p.label", t("report.decide")), el(".row", ["likely", "false", "unsure"].map((v) => el("button", { type: "button", "aria-pressed": String(g.said === v), onclick: decide(v) }, t(`report.d_${v}`))), g.said && el("button.quiet", { type: "button", onclick: decide("") }, t("report.d_back")), g.verdict !== "sure" && el("button.quiet", { type: "button", onclick: askAi }, t("report.ask"))), ai, el("label.field", { style: "margin-top:8px" }, el("span.small", t("report.note")), note))].filter(Boolean));
      opinion(g.opinion);
    };
    node.addEventListener("toggle", () => { if (node.open) { open.add(g.key); fill(); } else open.delete(g.key); });
    if (node.open) fill();
    return node;
  }
  function draw() {
    const c = d.counts, tile = (key, value, note, tone = "") => el(`.tile${tone}`, el("span.small.muted", t(key)), el("b", value), el("span.small.muted", note));
    tiles.replaceChildren(tile("report.t_alerts", t("report.places", { n: num(c.places) }), t("report.kinds", { n: num(c.alerts) })), tile("report.t_false", t("report.places", { n: num(c.false_places) }), t("report.kinds", { n: num(c.false) })), tile("report.t_real", t("report.kinds", { n: num(c.real - c.done) }), t("reports.now", { n: num(c.now) }), c.now ? ".alarm" : ""), tile("report.t_unsure", t("report.kinds", { n: num(c.unsure) }), ""));
    own.replaceChildren(...[d.source === "sample_shop" && (c.own ? el(".note.ok", t("report.own_done", { n: num(c.own) })) : el("section.panel", el(".row.between", el("div", { style: "flex:1 1 26em" }, el("b", t("report.own_title")), el("p.small.muted", t("report.own_text"))), el("button", { type: "button", onclick: act(async () => { await post("/api/dojo/all"); await fresh(); }) }, t("report.own_do")))))].filter(Boolean));
    const part = (key, list, folded) => { const inner = list.length ? list.map(card) : [el("p.small.muted", t("report.empty"))]; return folded ? el("details.part", { open: open.has(key), ontoggle: (e) => { if (e.target.classList.contains("part")) e.target.open ? open.add(key) : open.delete(key); } }, el("summary", el("h2", `${t(key)}${t("common.colon")}${t("report.kinds", { n: num(list.length) })}`)), el(".stack", { style: "margin-top:10px" }, inner)) : el(".stack", el("h2", t(key)), inner); };
    const of = (...v) => d.findings.filter((g) => v.includes(g.final));
    groups.replaceChildren(part("report.g_real", of("sure", "likely")), part("report.g_unsure", of("unsure")), part("report.g_false", of("false"), true), part("report.g_notice", of("notice"), true));
  }
  open.add("report.g_false");
  draw();
  box.append(el("a.small", { href: "#reports" }, t("report.back")), el(".row.between", el(".row", el("b.big-name", d.name), el("span.tag.plain", t(`source.${d.source}`)), el("span.small.muted", `ZAP ${d.about.version}　${when(d.about.at || d.added)}`)), el("a.button.go", { href: `#paper/${id}` }, t("report.write"))), tiles, own, groups);
  return box;
}

// ---------------------------------------------------------------- the report in Japanese
async function paperPage(id) {
  let d = await api(`/api/reports/${id}`);
  const box = el(".stack", { style: "gap:16px" }), left = el(".stack"), company = await api("/api/company");
  let queue = Promise.resolve();          // one save after the other
  const saveField = (k, input) => { queue = queue.catch(() => {}).then(() => put("/api/company", { [k]: input.value })).then(() => toast(t("common.saved")), report); return queue; };
  function draw() {
    const text = el("textarea.paper-text", { rows: 16, maxLength: 6000, lang: "ja", "aria-label": t("paper.summary") }, d.summary || d.draft), note = el("div");
    const polish = act(async () => {
      note.replaceChildren(el("p.muted", t("common.loading")));
      for await (const e of lines(`/api/reports/${id}/polish`, { text: text.value })) {
        if (e.type === "error") note.replaceChildren(el(".note.warn", errorText(e.code, e.params)));
        if (e.type !== "result") continue;
        const bad = [["missing", e.missing], ["new_numbers", e.new_numbers], ["calm", e.calm]].filter(([, list]) => list.length).map(([k, list]) => el("p", t(`paper.${k}`, { list: comma(list) })));
        note.replaceChildren(el("section.panel", el(".row.between", el("b", t("paper.polished")), el("span.small.muted", e.model)), el("pre.text", { lang: "ja" }, e.text), bad.length ? el(".note.bad", bad) : el(".note.ok", t("paper.same")), el(".row", { style: "margin-top:10px" }, el("button", { type: "button", onclick: () => { text.value = e.text; note.replaceChildren(); text.focus(); } }, t("paper.use")), el("button.quiet", { type: "button", onclick: () => note.replaceChildren() }, t("paper.drop")))));
        note.scrollIntoView({ block: "nearest" });
      }
    });
    const store = async (value) => { d = await put(`/api/reports/${id}/summary`, { text: value }); };
    left.replaceChildren(el("h2", t("paper.summary")), text, el(".row", el("button", { type: "button", onclick: act(async () => { await store(text.value); draw(); toast(t("common.saved")); }) }, t("paper.save")), el("button", { type: "button", onclick: polish }, t("paper.polish")), d.summary && el("button.quiet", { type: "button", onclick: act(async () => { await store(""); draw(); }) }, t("paper.reset"))), note);
    word.onclick = act(async () => { if (text.value !== (d.summary || d.draft)) await store(text.value); await queue; get(`/api/reports/${id}/word`); });
  }
  const word = el("button.primary", { type: "button" }, t("paper.word")), c = d.counts;
  const fields = info.fields.map((k) => { const f = el("input", { type: "text", value: company[k], maxLength: 200, lang: "ja" }); f.addEventListener("change", () => saveField(k, f)); return el("label.field", el("span", t(`company.${k}`)), f); });
  draw();
  box.append(el("a.small", { href: `#report/${id}` }, t("paper.back")), el("p.lead", { style: "margin:0" }, t("paper.lead"), lang === "ja" ? "" : ` ${t("paper.ja")}`),
    el(".paper-desk", el("section.panel", left), el(".stack", { style: "gap:16px" }, el("section.panel", el("h2", d.name), word, el("p.label", t("paper.inside")), el("ol.small", ["p1", "p2", "p3", "p4", "p5", "p6"].map((k) => el("li", t(`paper.${k}`, { n: num({ p2: c.real, p4: c.unsure, p5: c.false }[k] ?? 0) }))))), el("section.panel", el("h2", t("paper.who")), el(".stack", fields)))));
  return box;
}

// ---------------------------------------------------------------- settings
async function settingsExtra() {
  const has = (await api("/api/reports")).some((r) => r.source.startsWith("sample"));
  return [el("section.panel", el("h2", t("sample.title")), el("p.small.muted", { style: "margin-bottom:10px" }, t("sample.long")), el(".row", has && el("button", { type: "button", onclick: act(async () => { await api("/api/samples", { method: "DELETE" }); reload(); }) }, t("sample.remove")), el("button.quiet", { type: "button", onclick: act(async () => { await post("/api/samples"); toast(t("sample.back")); location.hash = "#reports"; }) }, t("sample.reset"))))];
}

addEventListener("error", (e) => report(e.error || e));
startApp({ name: "VulnDojo", home: "dojo", under: { lesson: "dojo", report: "reports", paper: "reports" }, settings: settingsExtra, menu: [[null, ["dojo", "reports"]], ["nav.group_tool", ["models", "savings", "audit", "settings"]]],
  pages: (i) => { info = i; return { dojo: dojoPage, lesson: lessonPage, reports: reportsPage, report: reportPage, paper: paperPage }; } });
