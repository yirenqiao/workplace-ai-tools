import { act, api, confirmBox, currency, day, el, gb, lang, locale, money, num, report, t, tidy, toast, when, whenCalm } from "/ui/core.js";
import { refreshStatus, reload, startApp } from "/ui/shell.js";
import { answerBody, answerParts, follow, sourceList } from "/ui/answer.js";
import { levelTag, setupProgress, startSetup } from "/ui/ai.js";

let info;
const put = (path, body) => api(path, { method: "PUT", body });
const post = (path, body = {}) => api(path, { method: "POST", body });
const drop = (path) => api(path, { method: "DELETE" });
const comma = (list) => list.join(t("common.comma"));
/** One answer costs less than a penny: then with two digits that count. */
const cost = (v) => v > 0 && v < .1 ? new Intl.NumberFormat(locale(), { style: "currency", currency, currencyDisplay: "narrowSymbol", maximumSignificantDigits: 2 }).format(v) : money(v);
const tag = (tone, ...text) => el(`span.tag.${tone}`, ...text);
const sample = () => tag("plain", t("sample.tag"));
const dollars = (v) => `$${num(v, 3)}`;
const appName = (id) => t(`app_name.${id}`);
const ago = (iso) => { const n = Math.round((new Date(new Date().toDateString()) - new Date(new Date(iso).toDateString())) / 864e5); return n < 1 ? t("ago.today") : n === 1 ? t("ago.yesterday") : t("ago.days", { n: num(n) }); };
/** The words that are only in one of the two questions are marked: whole words, and in Japanese and Chinese also a few characters. */
function marked(text, words) {
  const found = words.filter((w) => w && text.toLowerCase().includes(w.toLowerCase())).sort((a, b) => b.length - a.length);
  if (!found.length) return [text];
  const any = new RegExp(`(${found.map((w) => { const plain = w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); return /^\w.*\w$|^\w$/.test(w) ? `\\b${plain}\\b` : plain; }).join("|")})`, "gi");
  return text.split(any).map((p, i) => i % 2 ? el("mark.diff", p) : p);
}
const why = (r) => t(r.kind === "near" ? "held.near" : `held.${r.how}`);
const spare = (e) => e.spare ? t(`engine.${e.spare}`) : "";

// ---------------------------------------------------------------- how much was saved
async function homePage() {
  const d = await api("/api/overview"), s = d.saved, top = Math.max(...s.days.map((x) => x.amount), .0001);
  const formula = el("details.panel", el("summary", el("b", t("home.formula"))), el(".stack", { style: "margin-top:10px" },
    el("p.formula", t("home.formula_text", { rate: num(s.rate, 3), currency: s.currency })),
    s.rows.length ? el(".scroll", el("table.mid", el("thead", el("tr", [["home.app"], ["home.model"], ["home.count", 1], ["home.in", 1], ["home.out", 1], ["home.price", 1], ["home.saved", 1]].map(([k, n]) => el(n ? "th.num" : "th", t(k))))), el("tbody", s.rows.map((r) => el("tr", el("td", appName(r.app)), el("td", r.model),
      el("td.num", num(r.count)), el("td.num", num(r.in)), el("td.num", num(r.out)), el("td.num", `${dollars(r.price.in)} / ${dollars(r.price.out)}`), el("td.num", el("b", cost(r.amount))))), el("tr", el("td", { colSpan: 6 }, el("b", t("home.total"))), el("td.num", el("b", cost(s.amount))))))) : null,
    s.rows[0] && el("p.small", t("home.example", { in: num(s.rows[0].in), out: num(s.rows[0].out), pin: num(s.rows[0].price.in, 3), pout: num(s.rows[0].price.out, 3), rate: num(s.rate, 3), saved: cost(s.rows[0].amount) })),
    s.rows.some((r) => r.guessed) && el("p.small.muted", t("home.guessed")), el("p.small.muted", t("home.rules")), el(".row", el("a.button", { href: "#connect" }, t("home.change")), s.rows.length > 0 && el("a.button", { href: `/api/saved.csv?lang=${lang}`, download: "" }, t("home.csv")))));
  const chart = el("div", el(".daybars", { role: "img", "aria-label": t("home.chart") }, s.days.map((x) => el(`i${x.amount ? "" : ".none"}`, { style: `height:${Math.max(1, x.amount / top * 100)}%`, title: `${day(x.day)}${t("common.colon")}${cost(x.amount)}` }))), el(".axis.small.muted", el("span", day(s.from)), el("span", t("home.chart")), el("span", day(s.to))));
  const held = d.held.filter((r) => r.kind !== "near").slice(0, 8);
  return el(".stack", { style: "gap:18px" }, el("p.lead", { style: "margin:0" }, t("home.lead"), " ", d.sample && sample()),
    el("section.panel", el(".hero", el("div", el("h2", t("home.title")), el(".amount", cost(s.amount)), el("p.small.muted", t("home.period", { from: day(s.from), to: day(s.to) }))), chart)),
    formula,
    el("section.panel", el(".facts", el("div", el("span.small.muted", t("home.hits")), el("b", t(s.hits === 1 ? "home.times_one" : "home.times", { n: num(s.hits) })), el("span.small.muted", t("home.of", { n: num(s.asked), p: num(s.asked ? s.hits / s.asked * 100 : 0) }))),
      el("div", el("span.small.muted", t("home.waited")), el("b", t(s.waited < 90 ? "home.seconds" : "home.minutes", { n: num(s.waited < 90 ? s.waited : s.waited / 60) })), el("span.small.muted", t("home.waited_text"))),
      el("div", el("span.small.muted", t("home.local")), el("b", t(s.local_hits === 1 ? "home.times_one" : "home.times", { n: num(s.local_hits) })), el("span.small.muted", t("home.local_text"))))),
    Object.keys(s.unknown).length > 0 && el(".note.warn", t("home.unknown", { models: comma(Object.keys(s.unknown)) }), " ", el("a", { href: "#connect" }, t("home.change"))),
    el("section.panel", el("h2", t("held.title")), el("p.small.muted", { style: "margin-bottom:8px" }, t("held.text")), held.length ? el("ul.held", held.map(heldRow)) : el("p.muted", t("held.none"))),
    el("p.small.muted", t("engine.line", { n: num(d.memory.ok), engine: t(`engine.${d.memory.engine.kind}`) }), spare(d.memory.engine) && ` ${spare(d.memory.engine)}`));
}
function heldRow(r) {
  const [old, now] = r.differs?.length ? r.differs : [[], []];
  return el("li", el("div", tag("warn", why(r)), el("p.small.muted", `${when(r.at)} ${appName(r.app)}`)), r.question ? el("div", el("p", t("held.asked"), t("common.colon"), marked(r.question, now)), el("p.muted", t("held.old"), t("common.colon"), marked(r.old || "", old))) : el("p.muted", t("held.secret")));
}

// ---------------------------------------------------------------- asking
let last = { question: "", person: "staff" };
async function askPage(arg) {
  if (info.people.includes(arg)) last.person = arg;
  const box = el(".stack", { style: "gap:16px" }), out = el(".stack"), d = await api("/api/overview"), tries = d.sample ? await api(`/api/tries?lang=${lang}`) : [];
  const text = el("textarea", { rows: 2, maxLength: 1000, "aria-label": t("ask.question"), placeholder: t("ask.placeholder") }, last.question);
  const person = el("select", { "aria-label": t("ask.person") }, info.people.map((p) => el("option", { value: p, selected: p === last.person }, t(`person.${p}`))));
  const button = el("button.primary", { type: "button" }, t("ask.send"));
  let running;
  const run = async (mode = "", more = {}) => {
    const question = text.value.trim();
    if (!question) { text.focus(); return; }
    last = { question, person: person.value };
    running?.abort();
    const mine = running = new AbortController(), card = el("article.a");
    out.replaceChildren(card);
    const item = { state: "running", text: "", sources: [], draw() { if (!mine.signal.aborted && !item.taken) whenCalm(() => card.replaceChildren(...answerParts(item, card), ...foot())); } };
    const foot = () => [item.sources.length > 0 && item.state !== "running" && sourceList(item.sources), item.remembered !== undefined && el("p.small.muted", t(item.remembered ? "ask.remembered" : "ask.not_kept"))].filter(Boolean);
    const take = (node) => { item.taken = true; out.replaceChildren(node); node.scrollIntoView({ block: "nearest" }); };
    item.draw();
    try {
      await follow("/api/ask", (confirmed) => ({ question, lang, person: person.value, mode, confirmed, ...more }), item, mine.signal, {
        memory: (e) => take(oldCard(e, run, question)), near: (e) => take(nearCard(e, question, run, take)), remembered: (e) => { item.remembered = e.id; } });
      item.draw();
      if (!item.taken && !mine.signal.aborted) card.scrollIntoView({ block: "nearest" });
    } catch (e) { report(e); }
  };
  const go = act(() => run());
  button.addEventListener("click", go);
  text.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); run().catch(report); } });
  text.addEventListener("input", () => box.querySelectorAll(".tries [aria-current=true]").forEach((b) => b.setAttribute("aria-current", "false")));
  person.addEventListener("change", () => { last.person = person.value; running?.abort(); out.replaceChildren(); });
  box.append(el("p.lead", { style: "margin:0" }, t("ask.lead")), ...[!d.search && el(".note.warn", t("ask.no_search"), " ", el("a", { href: "#settings" }, t("ask.get_search")))].filter(Boolean),
    el("section.panel.stack", el("label.row.small", t("ask.person"), person, el("span.muted", t("ask.person_text"))), el(".ask-form", text, button),
      ...(tries.length ? [el("p.small.muted", t("ask.tries"), " ", sample()), el(".tries", tries.map((x) => el("button", { type: "button", onclick: (e) => { box.querySelectorAll(".tries button").forEach((b) => b.setAttribute("aria-current", String(b === e.currentTarget))); text.value = x.question; person.value = x.person; run().catch(report); } }, el("span", t(`try.${x.about}`)), x.question)))] : [])), out);
  return box;
}
function oldCard(e, run, question) {
  const card = el("article.a.old");
  const sources = e.sources.map((s, i) => ({ ...s, n: i + 1 }));
  const useful = el("button", { type: "button", onclick: act(async () => { await post(`/api/useful/${e.log}`); useful.setAttribute("aria-pressed", "true"); toast(t("ask.useful_done")); }) }, t("ask.useful"));
  card.append(el(".row.between", el(".row", tag("ok", t("ask.from_memory")), levelTag(e.level), e.sample && sample()), el("span.small.muted", t(`how.${e.how}`))),
    el(".body", answerBody(e.text, [], (n) => { const x = card.querySelector(`.source[data-n="${n}"]`); if (x) { x.parentElement.open = true; card.querySelectorAll(".source").forEach((s) => s.classList.toggle("on", s === x)); x.scrollIntoView({ block: "nearest" }); } })),
    el("dl.was", el("dt", t("ask.day")), el("dd", el("b", when(e.asked_at)), ` ${t("ask.day_ago", { ago: ago(e.asked_at) })}`), el("dt", t("ask.first")), el("dd", e.question), e.question !== question ? [el("dt", t("ask.now")), el("dd", question)] : null, el("dt", t("ask.cost")), el("dd", e.saved === null ? t(e.place === "local" ? "ask.cost_local" : "ask.cost_unknown", { model: e.model, zero: money(0) }) : [el("b", cost(e.saved)), ` ${t("ask.cost_text", { model: e.model, s: num(e.seconds, 1) })}`])),
    sourceList(sources), el(".row", el("button", { type: "button", onclick: act(() => run("again", { replaces: e.id, log: e.log })) }, t("ask.again")), useful));
  return card;
}
function nearCard(e, question, run, take) {
  const [old, now] = e.differs;
  return el("article.a.near", el("b", t("near.title")), el("p.small.muted", t("near.text")),
    el(".pair", el("div", el("span.small.muted", t("near.old", { day: day(e.asked_at.slice(0, 10)) })), el("p", marked(e.question, old))), el("div", el("span.small.muted", t("near.now")), el("p", marked(question, now)))),
    el(".row", el("button.primary", { type: "button", onclick: act(() => run("new", { log: e.log })) }, t("near.no")), el("button", { type: "button", onclick: act(async () => take(oldCard(await post(`/api/entries/${e.id}/same`, { question, lang, person: last.person, log: e.log }), run, question))) }, t("near.yes"))));
}

// ---------------------------------------------------------------- what is remembered
const seenAs = () => el("label.row.small", t("person.view"), el("select", { "aria-label": t("person.view"), onchange: (e) => { last.person = e.target.value; reload(); } }, info.people.map((p) => el("option", { value: p, selected: p === last.person }, t(`person.${p}`)))));
const hiddenNote = (n) => n > 0 && el("p.small.muted", t("person.hidden", { n: num(n) }));
async function entriesPage() {
  const { rows: all, hidden } = await api(`/api/entries?person=${last.person}`), list = el("section.panel"), search = el("input", { type: "text", maxLength: 100, "aria-label": t("entries.search"), placeholder: t("entries.search") });
  let show = "ok";
  const draw = () => {
    const q = search.value.trim().toLowerCase(), rows = all.filter((e) => (e.state === "ok") === (show === "ok") && (!q || `${e.question}${e.text}${e.also.join("")}`.toLowerCase().includes(q)));
    list.replaceChildren(...(rows.length ? rows.slice(0, 200).map((e) => el(`.item${e.state === "ok" ? "" : ".out"}`, el(".row.between", el(".row", el("b.q", e.question), levelTag(e.level), e.sample && sample()), el("button.quiet.danger", { type: "button", "aria-label": `${e.question} ${t("entries.forget")}`, onclick: act(async () => { await drop(`/api/entries/${e.id}`); all.splice(all.indexOf(e), 1); draw(); }) }, t("entries.forget"))),
      e.state !== "ok" && el(".note.bad.small", t(`entries.${e.stale_why}`, { day: day(e.stale_at.slice(0, 10)) })), el("p", tidy(e.text)), e.also.length > 0 && el("p.small", t("entries.also"), t("common.colon"), e.also.join(" / ")),
      el("p.small.muted", comma([appName(e.app), when(e.asked_at), e.model, t("entries.used", { n: num(e.used) }), ...e.sources.filter((s) => s.doc).slice(0, 2).map((s) => `${s.doc}${s.heading ? ` ${s.heading}` : ""}`), e.until && e.state === "ok" ? t("entries.until", { day: day(e.until.slice(0, 10)) }) : ""].filter(Boolean))))) : [el("p.empty", t("entries.none"))]));
    seg.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.show === show)));
  };
  const count = (s) => all.filter((e) => (e.state === "ok") === (s === "ok")).length;
  const seg = el(".row", ["ok", "out"].map((s) => el("button", { type: "button", "data-show": s, onclick: () => { show = s; draw(); } }, t(`entries.${s}`, { n: num(count(s)) }))));
  search.addEventListener("input", draw);
  draw();
  return el(".stack", { style: "gap:16px" }, el("p.lead", { style: "margin:0" }, t("entries.lead")), el(".row.between", seg, el(".row", seenAs(), search)), list, hiddenNote(hidden),
    all.length > 0 && el("div", el("button.danger", { type: "button", onclick: act(async () => { if (await confirmBox(t("entries.clear"), t("entries.clear_text"), t("entries.clear"))) { await drop("/api/entries"); reload(); } }) }, t("entries.clear"))));
}

// ---------------------------------------------------------------- texts
async function docsPage() {
  const { rows: docs, hidden } = await api(`/api/docs?person=${last.person}`), box = el(".stack", { style: "gap:16px" }), list = el(".stack");
  function editor(d) {
    const title = el("input", { type: "text", maxLength: 120, value: d?.title || "" }), text = el("textarea", { rows: 12 }, d?.text || ""), readers = el("select", {}, info.readers.map((r) => el("option", { value: r, selected: r === (d?.readers || "all") }, t(`readers.${r}`))));
    const save = act(async () => {
      const r = d ? await put(`/api/docs/${d.id}`, { title: title.value, text: text.value, readers: readers.value }) : await post("/api/docs", { title: title.value, text: text.value, readers: readers.value });
      toast(r.outdated ? t("docs.saved_out", { n: num(r.outdated) }) : t("common.saved"));
      reload();
    });
    return el("section.panel.stack", el(".pair", { style: "border:0" }, el("label.field", el("span", t("docs.title")), title), el("label.field", el("span", t("docs.readers")), readers)), el("label.field", el("span", t("docs.text")), text, el("small", t("docs.hint"))), d?.answers > 0 && el(".note.warn", t("docs.warn", { n: num(d.answers) })),
      el(".row", el("button.primary", { type: "button", onclick: save }, t("common.save")), el("button.quiet", { type: "button", onclick: () => draw() }, t("common.cancel"))));
  }
  const draw = () => list.replaceChildren(...(docs.length ? docs.map((d) => {
    const row = el("section.panel", el(".row.between", el(".row", el("b", d.title), tag(d.readers === "hr" ? "confidential" : "internal", t(`readers.${d.readers}`)), d.sample && sample()), el(".row", el("button", { type: "button", "aria-label": `${d.title} ${t("docs.edit")}`, onclick: () => { draw(); [...list.children][docs.indexOf(d)].replaceWith(editor(d)); } }, t("docs.edit")),
      el("button.quiet.danger", { type: "button", "aria-label": `${d.title} ${t("common.delete")}`, onclick: act(async () => { if (await confirmBox(t("docs.remove"), t("docs.remove_text", { name: d.title, n: num(d.answers) }), t("common.delete"))) { const r = await drop(`/api/docs/${d.id}`); toast(t("docs.saved_out", { n: num(r.outdated) })); reload(); } }) }, t("common.delete")))),
      el("p.small.muted", comma([t("docs.at", { at: when(d.at) }), t("docs.answers", { n: num(d.answers) })])), el("details", el("summary.small", t("docs.show")), el("pre.text", d.text)));
    return row;
  }) : [el("section.panel.empty", t("docs.none"))]));
  const add = el("div", el("button", { type: "button", onclick: () => { add.replaceChildren(editor(null)); } }, t("docs.add")));
  draw();
  box.append(el("p.lead", { style: "margin:0" }, t("docs.lead")), seenAs(), list, ...[hiddenNote(hidden)].filter(Boolean), add);
  return box;
}

// ---------------------------------------------------------------- the other apps, and prices
async function connectPage() {
  const { apps } = await api("/api/apps"), p = await api("/api/prices"), table = el("section.panel"), prices = el("section.panel.stack");
  let queue = Promise.resolve();
  const saveApp = (a) => (queue = queue.catch(() => {}).then(async () => { await put(`/api/apps/${a.id}`, { on: a.on, share: a.share, confidential: a.confidential }); toast(t("common.saved")); }));
  const box = (a, k) => { const c = el("input", { type: "checkbox", checked: a[k], disabled: a.id === "stratadb" || k !== "on" && !a.on, onchange: act(async () => { a[k] = c.checked; const rest = [...table.querySelectorAll(`[data-app="${a.id}"]`)]; if (k === "on") rest.forEach((x) => { if (x !== c) x.disabled = !a.on; }); await saveApp(a); }) }); c.dataset.app = a.id; return el("label", c, el("span.small", t(`connect.${k}`))); };
  table.append(el("h2", t("connect.title")), el("p.small.muted", { style: "margin-bottom:8px" }, t("connect.text")), el("table.switches", el("thead", el("tr", el("th", t("home.app")), el("th", t("connect.on")), el("th", t("connect.share")), el("th", t("connect.confidential")))), el("tbody", apps.map((a) => el("tr", el("td", el("b", appName(a.id))), ["on", "share", "confidential"].map((k) => el("td", box(a, k)))))),), el("ul.small.muted", { style: "margin-top:10px" }, ["on", "share", "confidential"].map((k) => el("li", t(`connect.${k}_text`)))));
  const setting = (key, value, label, min, max, step, more) => { const f = el("input", { type: "number", value, min, max, step }); f.addEventListener("change", act(async () => { if (!f.checkValidity() || f.value === "") { f.value = p[key]; return; } p[key] = (await put("/api/prices", { [key]: Number(f.value) }))[key]; toast(t("common.saved")); })); return el("label.field", el("span", t(label, more)), f, el("small", t(`${label}_text`, more))); };
  const drawPrices = (open = false) => {
    const own = el(".row", ...["model", "price_in", "price_out"].map((k) => el("input", k === "model" ? { type: "text", maxLength: 100, "aria-label": t("prices.model"), placeholder: t("prices.model"), value: Object.keys(p.unknown)[0] || "" } : { type: "number", min: 0, max: 10000, step: .001, "aria-label": t(`prices.${k}`), placeholder: t(`prices.${k}`) })));
    own.append(el("button", { type: "button", onclick: act(async () => { const [m, a, b] = own.querySelectorAll("input"); if (!m.value.trim() || a.value === "" || b.value === "") { [m, a, b].find((x) => !x.value.trim()).focus(); return; } Object.assign(p, await put("/api/prices", { model: m.value, price_in: Number(a.value), price_out: Number(b.value) })); drawPrices(true); }) }, t("prices.add")));
    prices.replaceChildren(el("h2", t("prices.title")), el(".pair", setting("rate", p.rate, "prices.rate", .0001, 10000, "any", { currency: p.currency }), setting("days", p.days, "prices.days", 0, 3650, 1)),
      el("details", { open }, el("summary", t("prices.table", { day: day(p.table.checked) })), el(".scroll", el("table.price", el("thead", el("tr", el("th", t("home.model")), el("th.num", t("prices.price_in")), el("th.num", t("prices.price_out")), el("th"))), el("tbody",
        Object.entries(p.own).map(([m, x]) => el("tr", el("td", m, " ", tag("plain", t("prices.own"))), el("td.num", num(x.in, 3)), el("td.num", num(x.out, 3)), el("td", el("button.quiet.danger", { type: "button", "aria-label": `${m} ${t("common.delete")}`, onclick: act(async () => { Object.assign(p, await put("/api/prices", { model: m })); drawPrices(true); }) }, t("common.delete"))))),
        p.table.models.map((m) => el("tr", el("td", m.id), el("td.num", num(m.in, 3)), el("td.num", num(m.out, 3)), el("td", m.later && el("span.small.muted", t("prices.later", { day: day(m.later.day), in: num(m.later.in, 3), out: num(m.later.out, 3) })))))))), el("p.small.muted", t("prices.source"), " ", Object.entries(p.table.sources).map(([k, u]) => [el("a", { href: u, target: "_blank", rel: "noopener noreferrer" }, new URL(u).host), " "]))),
      el("h3", t("prices.own_title")), el("p.small.muted", t("prices.own_text")), own);
  };
  drawPrices();
  return el(".stack", { style: "gap:16px" }, el("p.lead", { style: "margin:0" }, t("connect.lead")), table, prices);
}

// ---------------------------------------------------------------- settings
/** The small model that finds questions by their meaning. */
async function searchOffer() {
  const [model] = await api("/core/search-models"), status = await api("/core/status"), box = el("section.panel");
  const draw = (busy) => box.replaceChildren(el("h2", t("search.title")), el("p.small.muted", { style: "margin-bottom:10px" }, t("search.lead")),
    busy ? setupProgress(async () => { await post("/api/prepare"); refreshStatus(); reload(); }) : status.engine === "none" ? el("p", t("search.off")) : status.search.ready ? el("p", tag("ok", t("search.on", { label: model.label })))
      : el(".stack", el("p.small", t("search.offer", { label: model.label, size: gb(model.size) }), " ", el("a", { href: model.license_url, target: "_blank", rel: "noopener" }, model.license)),
        el(".row", el("button.primary", { type: "button", onclick: act(async () => { await startSetup(model, "search"); draw(true); }) }, model.installed ? t("models.use") : t("search.get")))));
  draw(status.setup.purpose === "search" && ["running", "paused", "error"].includes(status.setup.state));
  return box;
}
async function settingsExtra() {
  const d = await api("/api/overview"), e = d.memory.engine, result = el("p.small", { role: "status" });
  return [await searchOffer(), el("section.panel.stack", el("h2", t("engine.title")), el("p", el("b", t(`engine.${e.kind}`)), ` ${t("engine.size", { kb: num(e.bytes / 1000), n: num(d.memory.entries), v: num(e.vectors) })}`), spare(e) && el(".note.warn", spare(e)),
    el(".row", el("button", { type: "button", onclick: act(async () => { const r = await post("/api/verify"); result.textContent = t(r.ok ? "engine.verify_ok" : "engine.verify_bad", { n: num(r.blocks) }); }) }, t("engine.verify")), el("button", { type: "button", onclick: act(async () => { result.textContent = t("engine.backup_ok", { path: (await post("/api/backup")).path }); }) }, t("engine.backup"))), result),
  el("section.panel", el("h2", t("sample.title")), el("p.small.muted", { style: "margin-bottom:10px" }, t("sample.long")), el(".row", d.sample && el("button", { type: "button", onclick: act(async () => { await drop("/api/samples"); reload(); }) }, t("sample.remove")), el("button.quiet", { type: "button", onclick: act(async () => { await post("/api/samples"); toast(t("sample.back")); location.hash = "#home"; }) }, t("sample.reset"))))];
}

addEventListener("error", (e) => report(e.error || e));
startApp({ name: "StrataDB", home: "home", settings: settingsExtra, menu: [[null, ["home", "ask", "entries", "docs", "connect"]], ["nav.group_tool", ["models", "savings", "audit", "settings"]]],
  pages: (i) => { info = i; return { home: homePage, ask: askPage, entries: entriesPage, docs: docsPage, connect: connectPage }; } });
