import { act, api, confirmBox, dialog, el, errorText, lang, lines, num, report, t, toast, when, whenCalm } from "/ui/core.js";
import { startApp } from "/ui/shell.js";

let info;
const post = (path, body = {}) => api(path, { method: "POST", body });
const get = (path) => { const a = el("a", { href: path, download: "", hidden: true }); document.body.append(a); a.click(); a.remove(); };
/** Puts new contents into an element. Parts that are switched off (false, null) are left out; the browser would write "false". */
const fill = (node, ...parts) => node.replaceChildren(...parts.flat().filter((x) => x || x === 0));
const q = () => `?lang=${encodeURIComponent(lang)}`;

// ---------------------------------------------------------------- the articles
async function storiesPage() {
  const list = await api("/api/stories"), pick = el("input", { type: "file", accept: ".xlsx,.xlsm,.csv,.tsv", hidden: true });
  const send = async (file) => { if (!file) return; if (file.size > info.max_mb * 1024 ** 2) { toast(errorText("doc_too_big", { mb: info.max_mb })); return; } const form = new FormData(); form.append("file", file); const { id } = await api("/api/sources", { method: "POST", form }); location.hash = `#read/${id}`; };
  pick.addEventListener("change", act(async () => { const f = pick.files[0]; pick.value = ""; await send(f); }));
  const drop = el(".drop", el("h2", t("home.drop")), el("p.muted", t("home.drop_text")), el("button.primary", { type: "button", onclick: () => pick.click() }, t("home.choose")), pick);
  for (const x of ["dragenter", "dragover"]) drop.addEventListener(x, (e) => { e.preventDefault(); drop.classList.add("over"); });
  for (const x of ["dragleave", "drop"]) drop.addEventListener(x, () => drop.classList.remove("over"));
  drop.addEventListener("drop", (e) => { e.preventDefault(); act(() => send(e.dataTransfer.files[0]))(); });
  return el(".stack", { style: "gap:18px" }, el("p.lead", { style: "margin:0" }, t("home.lead")), drop,
    el("section.panel", el("h2", t("home.samples")), el(".trio", info.samples.map((s) => el(".card", el("div", el("b", t(`home.sample.${s}`)), el("p.small.muted", t(`home.sample.${s}_text`))), el("button", { type: "button", "aria-label": `${t(`home.sample.${s}`)} ${t("home.try")}`, onclick: act(async () => { const { id } = await post(`/api/samples/${s}`); location.hash = `#read/${id}`; }) }, t("home.try")))))),
    el("section.panel", el("h2", t("home.stories")), list.length ? el("ul.works", list.map((s) => el("li", el("div", el("a", { href: `#story/${s.id}` }, s.title), el("p.small.muted", [s.sample && t("common.sample"), s.file, t("home.chapters", { n: num(s.chapters) }), when(s.changed)].filter(Boolean).join(t("home.dot")))),
      el("button.quiet.danger", { type: "button", "aria-label": `${s.title} ${t("common.delete")}`, onclick: act(async () => { if (await confirmBox(t("home.delete"), t("home.delete_text", { title: s.title }), t("common.delete"))) { await api(`/api/stories/${s.id}`, { method: "DELETE" }); dispatchEvent(new HashChangeEvent("hashchange")); } }) }, t("common.delete"))))) : el("p.empty", t("home.empty"))));
}

// ---------------------------------------------------------------- how the file was read
async function readPage(arg) {
  const [sid] = String(arg ?? "").split("-"), box = el(".stack", { style: "gap:16px" });
  let look = await post(`/api/sources/${sid}/look`, { lang });
  const again = async (sheet, config) => { look = await post(`/api/sources/${sid}/look`, { sheet, config, lang }); draw(); };
  const choose = (label, options, value, done) => el("label.field", el("span", label), el("select", { onchange: act((e) => done(e.target.value)) }, options.map(([v, text]) => el("option", { value: v, selected: String(v) === String(value) }, text))));
  function draw() {
    const c = look.config, cols = look.columns, named = (n) => cols.find((x) => x.col === n)?.name ?? "";
    const change = (part) => again(look.sheet, { ...structuredClone(c), ...part }), main = c.measures[look.main], shown = look.measures[look.main];
    const texts = cols.filter((x) => x.kind === "text"), wide = c.layout !== "long";
    const role = (x) => c.time.includes(x.col) ? "time" : c.dims.includes(x.col) ? "group" : wide && x.kind === "number" ? "value" : c.measures.some((m) => m.col === x.col) ? "value" : "unused";
    const notes = [...look.totals.map((x) => t(x.wrong.length ? "read.total_wrong" : x.result ? "read.result" : "read.total", { row: x.row, label: x.label, column: x.wrong[0]?.column, written: x.wrong.length ? num(x.wrong[0].written, 2) : "", added: x.wrong.length ? num(x.wrong[0].added, 2) : "" })),
      ...Object.entries(look.fixes).filter(([k]) => k !== "total").map(([k, v]) => t(`read.fix.${k}`, { n: num(v.count), example: v.examples[0] ?? "" })), ...look.blanks.map((b) => t("read.blank", { column: b.column, n: num(b.count) })), ...look.cube_notes.map((x) => t(`read.note.${x.code}`, { period: x.period, until: x.until, group: x.group }))];
    const name = el("input", { type: "text", value: main.name || shown.name, maxLength: 60 }), unit = el("input", { type: "text", value: main.unit, maxLength: 12, placeholder: t("read.unit_none") });
    const measure = (part) => change({ measures: c.measures.map((m, i) => i === look.main ? { ...m, ...part } : m) });
    name.addEventListener("change", act(() => measure({ name: name.value }))); unit.addEventListener("change", act(() => measure({ unit: unit.value })));
    fill(box, el("p.lead", { style: "margin:0" }, t("read.lead")),
      el("section.panel", el(".row.between", el("h2", { style: "margin:0;overflow-wrap:anywhere" }, look.source.name), el(".row", look.source.sample && el("span.tag", t("common.sample")), el(`span.tag.${look.source.level}`, t(`read.level.${look.source.level}`)))),
        look.sheets.length > 1 && el("div", { style: "max-width:22em;margin-top:10px" }, choose(t("read.sheet"), look.sheets.map((s, i) => [i, s]), look.sheet, (v) => again(Number(v), null))),
        el("p.small.muted", { style: "margin:10px 0 6px" }, t("read.preview", { n: num(look.rows) })),
        el(".scroll", { tabindex: 0 }, el("table.reading", el("thead", el("tr", el("th"), cols.map((x) => el("th", el("small", `${x.letter} · ${t(`read.role.${role(x)}`)}`), x.name, x.unit && ` (${x.unit})`)))), el("tbody", look.preview.map((r) => el("tr", el("th.at", num(r.row)), r.cells.map((v) => el(`td${typeof v === "number" ? ".num" : ""}`, v === null ? "" : typeof v === "number" ? num(v, 4) : v)))))))),
      el("section.panel", el("h2", t("read.meaning")), el(".roles",
        look.measures.length > 1 && choose(t("read.main"), look.measures.map((m, i) => [i, m.name]), look.main, (v) => change({ main: Number(v) })),
        !shown.count && el("label.field", el("span", t("read.name")), name), !shown.count && el("label.field", el("span", t("read.unit")), unit),
        !shown.count && choose(t("read.agg"), ["sum", "mean", "last"].map((a) => [a, t(`read.agg.${a}`)]), main.agg, (v) => measure({ agg: v })),
        c.layout === "long" && texts.length > 0 && choose(t("read.group"), [["", t("read.group_none")], ...texts.map((x) => [x.col, x.name])], c.dims[0] ?? "", (v) => change({ dims: v === "" ? [] : [Number(v), ...c.dims.filter((d) => d !== Number(v))].slice(0, 3) })),
        c.layout !== "periods" && cols.filter((x) => x.kind === "number").length >= 3 && c.time.length > 0 && choose(t("read.layout"), [["long", t("read.layout.long")], ["groups", t("read.layout.groups")]], c.layout, (v) => again(look.sheet, v === "long" ? { ...c, layout: "long", main: 0, measures: cols.filter((x) => x.kind === "number").slice(0, 6).map((x) => ({ col: x.col, name: x.name, unit: x.unit || look.unit, agg: "sum" })) } : { ...c, layout: "groups", dims: [], main: 0, measures: [{ col: -2, name: look.title.slice(0, 40), unit: main.unit || look.unit, agg: "sum" }] }))),
        el("p", { style: "margin-top:14px" }, t(look.times.n ? "read.summary" : "read.summary_still", { measure: shown.name, n: num(look.times.n), first: look.times.first, last: look.times.last, cells: num(look.cells), groups: look.dims.map((d) => t("read.groups", { name: d.name, n: num(d.n) })).join(t("common.comma")) || t("read.group_none") }))),
      notes.length > 0 && el("section.panel", el("h2", t("read.repaired")), el("p.small.muted", { style: "margin-bottom:6px" }, t("read.repaired_text")), el("ul.facts", notes.map((x) => el("li", x)))),
      el(".row", el("button.primary", { type: "button", onclick: act(async () => { const { id } = await post("/api/stories", { source: Number(sid), sheet: look.sheet, config: look.config, lang }); location.hash = `#story/${id}`; }) }, t("read.make")), el("span.small.muted", t("read.make_text"))));
  }
  draw();
  return box;
}

// ---------------------------------------------------------------- writing: words on the left, the finished article on the right
async function storyPage(arg) {
  const id = Number(arg), path = `/api/stories/${id}`;
  let view = await api(path + q()), top = 0, queue = Promise.resolve(), open = 0;
  const box = el(".desk", { "data-tab": "write" }), write = el(".write"), state = el(".state", { role: "status", "aria-live": "polite" }), list = el(".write"), issues = new Map(), fields = new Map();
  const frame = el("iframe", { title: t("story.preview"), sandbox: "allow-scripts", src: `${path}/page${q()}` }), glass = el(".glass", frame);
  const tell = (message) => frame.contentWindow?.postMessage(message, "*");
  const heard = (e) => { if (!box.isConnected) { removeEventListener("message", heard); return; } if (e.source === frame.contentWindow && typeof e.data?.top === "number") top = e.data.top; };
  addEventListener("message", heard);
  /** The article is shown as on a real screen and made smaller as a whole; otherwise a narrow preview would show the version for phones. */
  const fit = () => { const phone = glass.classList.contains("phone"), w = glass.clientWidth, k = phone || innerWidth <= 1080 ? 1 : Math.min(1, w / 1180); frame.style.cssText = k < 1 ? `width:${w / k}px;height:${glass.clientHeight / k}px;transform:scale(${k});transform-origin:0 0;flex:none;margin-right:${w - w / k}px` : ""; };
  new ResizeObserver(fit).observe(glass);
  const leaving = (e) => { if (!box.isConnected) removeEventListener("beforeunload", leaving); else if (open) e.preventDefault(); };          // the browser asks before the last words are lost
  addEventListener("beforeunload", leaving);
  const refresh = () => { const at = top; frame.addEventListener("load", () => tell({ top: at }), { once: true }); frame.src = `${path}/page${q()}&at=${Date.now()}`; };

  /** One after the other: a slow save must not overtake the next one. What is being typed is never drawn anew. */
  const save = (key, text) => { open += 1; status(); queue = queue.then(async () => { const got = await api(`${path}/text`, { method: "PUT", body: { key, text, lang } }); took(got); }).catch(report).finally(() => { open -= 1; status(); }); return queue; };
  const took = (got) => { view = got.view; tell({ set: got.set }); for (const [k, draw] of issues) draw(view.blocks[k]); status(); };

  function status() {
    const bad = view.bad;
    state.className = `state${bad ? " bad" : view.unsure ? " open" : ""}`;
    fill(state, ...[el("b", bad ? t("story.bad", { n: num(bad) }) : view.unsure ? t("story.open", { n: num(view.numbers), open: num(view.unsure) }) : t("story.good", { n: num(view.numbers) })), el("span.small", open ? t("story.checking") : [view.own && t("story.own_count", { n: num(view.own) }), view.causes && t("story.cause_count", { n: num(view.causes) })].filter(Boolean).join(t("common.comma"))),
      bad + view.unsure > 0 && el("button.quiet", { type: "button", onclick: () => { const k = Object.keys(view.blocks).find((x) => view.blocks[x][bad ? "bad" : "unsure"].length && fields.has(x) && live(x)); fields.get(k)?.focus(); } }, t("story.next_bad"))].filter(Boolean));
  }
  const live = (key) => !key.startsWith("c") || view.chapters.find((c) => c.id === key.split(".")[0])?.on;

  function block(key, cls, label) {
    const field = el(`textarea${cls}`, { "aria-label": label, value: view.blocks[key].text, rows: Math.max(1, Math.ceil(view.blocks[key].text.length / 26)), maxLength: 1500, lang: view.lang }), told = el("div"), wrap = el(".block", field, told);
    let timer, sent = field.value;
    const go = () => { clearTimeout(timer); if (field.value.trim() && field.value !== sent) { sent = field.value; save(key, sent); } };
    field.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(go, 700); });
    field.addEventListener("blur", () => { if (!field.value.trim()) { field.value = sent; toast(errorText("empty_text")); } go(); });
    field.addEventListener("focus", () => tell({ show: key }));
    const from = (n, label2) => el("button", { type: "button", onclick: act(async () => { const note = el("input", { type: "text", maxLength: 300, style: "width:100%", "aria-label": t("story.own_note") }); if (await dialog(t("story.own_title", { n: n.text }), el(".stack", el("p", t("story.own_text")), el("label.field", el("span", t("story.own_note")), note)), [{ label: t("common.cancel"), value: false }, { label: t("common.save"), value: true, primary: true }]) && note.value.trim()) { await queue; took(await post(`${path}/own`, { key, number: n.text, note: note.value, lang })); } }) }, t(label2));
    const draw = (b) => {
      if (!b) return;
      wrap.classList.toggle("bad", b.bad.length > 0);
      const same = field.value.trim().replace(/\s+/g, " ") === b.text.replace(/\s+/g, " ");
      fill(told, ...b.bad.map((n) => el(".issue", el("span", el("b", n.text), ` ${n.why}`), el(".row",
        n.right && el("button", { type: "button", onclick: () => { if (!same || field.value.slice(n.a, n.b) !== n.text) { go(); return; } field.value = field.value.slice(0, n.a) + n.right + field.value.slice(n.b); go(); } }, t("story.fix", { right: n.right })),
        from(n, "story.own")))),
        ...b.unsure.map((n) => el(".issue.soft", el("span", el("b", n.text), ` ${n.why}`), from(n, "story.checked"))),
        ...b.causes.map((c) => el(".issue.soft", t("story.cause", { text: c }))), ...view.dropped.filter((d) => d.key === key).map((d) => el(".issue.plain", el("span", t("story.dropped")), d.text && el("span", t("story.quote", { text: d.text })), el("span.small", d.why))));
    };
    issues.set(key, draw); fields.set(key, field); draw(view.blocks[key]);
    return wrap;
  }

  /** Waits in the same line as the texts, so that an export right after it has it too. */
  const arrange = (body, redraw = true) => {
    open += 1; status();
    const step = queue.then(async () => { view = await api(path + q(), { method: "PUT", body }); });
    queue = step.catch(() => {}).finally(() => { open -= 1; status(); });
    return step.then(() => { if (redraw) whenCalm(draw); refresh(); });
  };
  function draw() {
    const at = document.activeElement, writing = [...fields].find(([, f]) => f === at)?.[0], typed = at?.value, from = at?.selectionStart, to = at?.selectionEnd;
    issues.clear(); fields.clear();
    const on = view.chapters.filter((c) => c.on), off = view.chapters.filter((c) => !c.on), order = (list2) => [...list2, ...off].map((c) => c.id);
    const move = (i, d) => act(async () => { const l = [...on]; [l[i], l[i + d]] = [l[i + d], l[i]]; await arrange({ order: order(l) }); });
    const small = (name, value, key) => { const f = el("input", { type: "text", value, maxLength: 80 }); f.addEventListener("change", act(() => arrange({ [key]: f.value }, false))); return el("label.field", el("span", name), f); };
    fill(list, el("section.part", el("header", el("span.name", t("story.opening"))), block("title", ".head", t("story.title")), block("lead", "", t("story.lead"))),
      ...on.map((c, i) => el("section.part", el("header", el("span.name", t("story.chapter", { n: num(i + 1), kind: t(`kind.${c.kind}`) })), el(".row", el("button.quiet", { type: "button", disabled: !i, "aria-label": t("story.up", { n: i + 1 }), onclick: move(i, -1) }, "↑"), el("button.quiet", { type: "button", disabled: i === on.length - 1, "aria-label": t("story.down", { n: i + 1 }), onclick: move(i, 1) }, "↓"), el("button.quiet", { type: "button", "aria-label": `${t("story.take_out")} ${i + 1}`, disabled: on.length < 2, onclick: act(() => arrange({ on: { [c.id]: false } })) }, t("story.take_out")))),
        block(`${c.id}.head`, ".head", t("story.heading")), Array.from({ length: c.steps }, (_x, k) => block(`${c.id}.${k}`, "", t("story.step", { n: k + 1 }))))),
      off.length > 0 && el("section.part.off", el("header", el("b", t("story.more"))), off.map((c) => el(".row.between", { style: "flex-wrap:nowrap" }, el("span", view.blocks[`${c.id}.head`].text), el("button", { type: "button", "aria-label": `${t("story.put_in")} ${view.blocks[`${c.id}.head`].text}`, onclick: act(() => arrange({ on: { [c.id]: true }, order: order([...on, c]).filter((k, i, a) => a.indexOf(k) === i) })) }, t("story.put_in"))))),
      el("section.part", el("header", el("span.name", t("story.frame"))), el(".roles", small(t("story.kicker"), view.kicker, "kicker"), small(t("story.author"), view.author, "author"), small(t("story.day"), view.day, "day")),
        el("label.check", el("input", { type: "checkbox", checked: !view.no_rows, onchange: act((e) => arrange({ no_rows: !e.target.checked })) }), el("span", t("story.rows"), el("br"), el("span.small.muted", t("story.rows_text"))))),
      el("section.part", el("header", el("span.name", t("story.again_title"))), el("p.small.muted", t("story.again_text")), el(".row", el("button", { type: "button", onclick: act(async () => { if (await confirmBox(t("story.again_title"), t("story.again_sure"), t("story.again"))) { await queue; view = await post(`${path}/again${q()}`); draw(); refresh(); } }) }, t("story.again")))));
    const again = fields.get(writing);          // somebody went on writing while the order was being saved
    if (again) { again.value = typed; again.focus({ preventScroll: true }); again.setSelectionRange(from, to); again.dispatchEvent(new Event("input")); }
    status();
  }

  const note = el("div");
  const draft = act(async (_e, confirmed = false) => {
    await queue;
    if (!confirmed && !await confirmBox(t("story.ai"), t("story.ai_text"), t("story.ai_go"), false)) return;
    let more = false;
    const locked = [...fields.values()]; for (const f of locked) f.readOnly = true;
    try {
      for await (const e of lines(`${path}/draft`, { lang, confirmed })) {
        if (e.type === "progress") note.replaceChildren(el(".note", { role: "status" }, t("story.ai_at", { n: num(e.at + 1), of: num(e.of) }), el("progress", { max: e.of, value: e.at })));
        else if (e.type === "result") note.replaceChildren(el(".note.ok", { role: "status" }, t("story.ai_done", { model: e.model, kept: num(e.kept), dropped: num(e.dropped) })));
        else if (e.type === "error" && e.code === "needs_confirm") more = true;
        else if (e.type === "error") note.replaceChildren(el(".note.warn", { role: "status" }, `${errorText(e.code, e.params)} ${t("story.ai_stays")}`));
      }
    } catch (e) { note.replaceChildren(el(".note.warn", { role: "status" }, `${errorText(e.code, e.params)} ${t("story.ai_stays")}`)); } finally { for (const f of locked) f.readOnly = false; }
    if (more) { note.replaceChildren(); if (await confirmBox(t("story.ai_out"), t("story.ai_out_text"), t("story.ai_out_go"), false)) await draft(null, true); return; }
    view = await api(path + q()); draw(); refresh();
  });
  const tabs = el(".seg.only-small", ["write", "look"].map((k) => el("button", { type: "button", "aria-pressed": k === "write", onclick: (e) => { box.dataset.tab = k; for (const b of tabs.children) b.setAttribute("aria-pressed", b === e.currentTarget); } }, t(`story.tab.${k}`))));
  const wide = el(".seg.big-only", ["pc", "phone"].map((k) => el("button", { type: "button", "aria-pressed": k === "pc", onclick: (e) => { glass.classList.toggle("phone", k === "phone"); fit(); for (const b of wide.children) b.setAttribute("aria-pressed", b === e.currentTarget); } }, t(`story.wide.${k}`))));
  const out = act(async () => {
    await queue;
    if (view.bad) { const b = Object.keys(view.blocks).filter(live).flatMap((k) => view.blocks[k].bad.map((n) => n.text)); await dialog(t("story.stop"), el(".stack", el("p", t("story.stop_text")), el("p", el("b", b.slice(0, 8).join(t("common.comma"))))), [{ label: t("common.close"), value: true, primary: true }]); return; }
    if (view.causes && !await confirmBox(t("story.export"), t("story.export_cause", { n: num(view.causes) }), t("story.export"), false)) return;
    if (view.unsure && !await confirmBox(t("story.export"), t("story.export_open", { numbers: Object.keys(view.blocks).filter(live).flatMap((k) => view.blocks[k].unsure.map((n) => n.text)).slice(0, 8).join(t("common.comma")) }), t("story.export"), false)) return;
    get(`${path}/export${view.unsure ? "?unsure=1" : ""}`); toast(t("story.exported"));
  });
  draw();
  write.append(state, tabs, el(".row", el("button.primary", { type: "button", onclick: out }, t("story.export")), el("button", { type: "button", onclick: draft }, t("story.ai")), el("button.quiet", { type: "button", onclick: act(async () => { await queue; get(`${path}/numbers.csv${q()}`); }) }, t("story.csv"))), note, list);
  box.append(write, el(".look", el(".row.between", wide, el("span.small.muted", t("story.press"))), glass));
  return box;
}

addEventListener("error", (e) => report(e.error || e));
startApp({ name: "ChartLantern", home: "stories", under: { read: "stories", story: "stories" }, menu: [[null, ["stories"]], ["nav.group_tool", ["models", "savings", "audit", "settings"]]],
  pages: (i) => { info = i; return { stories: storiesPage, read: readPage, story: storyPage }; } });
