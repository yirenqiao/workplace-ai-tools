import { act, api, confirmBox, day, el, errorText, lines, num, onDate, poll, report, t, toast, when, yen } from "/ui/core.js";
import { reload, startApp } from "/ui/shell.js";

let info, filter = "all";
const HEAD = ["issuer", "reg_no", "number", "date", "due", "recipient", "total"], CELLS = ["name", "qty", "unit", "price", "amount", "rate"], BANK = ["bank", "branch", "kind", "number", "holder"];
const put = (path, body) => api(path, { method: "PUT", body });
const post = (path, body = {}) => api(path, { method: "POST", body });
const comma = (list) => list.join(t("common.comma"));
const get = (path) => { const a = el("a", { href: path, download: "", hidden: true }); document.body.append(a); a.click(); a.remove(); };
const money = (v) => v === null || v === undefined || v === "" ? "" : num(v, 2);
const KINDS = { "請求書": "invoice", "納品書": "delivery", "注文書": "order", "領収書": "receipt", "レシート": "slip", "見積書": "quote", "不明": "unknown" };
const kindName = (k) => t(`type.${KINDS[k] || "unknown"}`);
const shown = (kind, v) => v === null || v === undefined ? "" : kind === "type" ? kindName(v) : ["date", "due"].includes(kind) ? day(v) : typeof v === "number" ? money(v) : String(v);

/** The time that a person really spends on a paper: counted while the page is open and something happens. */
const clock = { left: 0, last: Date.now(), take() { const s = this.left; this.left = 0; return s; } };
for (const e of ["pointerdown", "pointermove", "keydown", "wheel"]) addEventListener(e, () => { clock.last = Date.now(); }, { passive: true });
setInterval(() => { if (!document.hidden && Date.now() - clock.last < 60000) clock.left++; }, 1000);

const why = (x) => x.why.map((w) => t(x.kind === "tax" && w === "sum_differs" ? "why.tax_differs" : `why.${w}`, w === "fixed" ? { read: typeof x.read === "object" && x.read ? comma(Object.values(x.read).map(money)) : shown(x.kind, x.read) } : {}));
function finding(f) {
  const p = { ...f.params };
  for (const k of ["base", "tax", "right", "total", "sum", "amount", "price"]) if (typeof p[k] === "number") p[k] = k === "price" ? money(p[k]) : yen(p[k]);
  if (typeof p.diff === "number") p.diff = yen(Math.abs(p.diff));
  for (const k of ["date", "due"]) if (p[k]) p[k] = day(p[k]);
  if (p.old) p.old = `…${String(p.old).slice(-3)}`;
  return t(`finding.${f.code}`, p);
}

// ---------------------------------------------------------------- the parts that read letters
function readingCard() {
  const box = el("section.panel");
  const draw = (r) => {
    const d = r.download, busy = d && ["running", "verifying"].includes(d.state);
    box.replaceChildren(...[el("h2", t("reading.title")), el("p", t("reading.text", { mb: num(r.mb) })), d?.error && el(".note.bad", errorText(d.error.code, d.error.params)),
      busy ? el(".progress", el("progress", { max: d.total, value: d.done }), el("span.small.muted", `${num(d.done / 1e6)} / ${num(d.total / 1e6)} MB`)) : el("button.primary", { type: "button", style: "margin-top:12px", onclick: act(async () => { draw(await post("/api/reading")); }) }, t("reading.get"))].filter(Boolean));
  };
  draw(info.reading);
  poll(box, 1000, async () => { const r = await api("/api/reading"); if (r.ready) { info.reading = r; reload(); return; } if (r.download) draw(r); });
  return box;
}

// ---------------------------------------------------------------- all papers
const alarm = (p) => p.findings?.some((f) => f.level === "bad");
const stateTag = (p) => p.state === "error" ? el("span.tag.bad", t("state.error")) : p.state !== "read" ? el("span.tag.plain", t(`state.${p.state}`)) : p.done ? el("span.tag.ok", t("state.done")) : p.looks ? el("span.tag.warn", t("state.looks", { n: num(p.looks) })) : alarm(p) ? el("span.tag.bad", t("state.warn")) : el("span.tag.ok.soft", t("state.sure"));
const GROUPS = { all: () => true, looks: (p) => p.state === "read" && !p.done && p.looks > 0, sure: (p) => p.state === "read" && !p.done && !p.looks && !alarm(p), warn: (p) => p.findings?.length > 0, done: (p) => p.done };

async function papersPage() {
  if (!info.reading.ready) info.reading = await api("/api/reading");
  const box = el(".stack", { style: "gap:18px" });
  const file = el("input", { type: "file", multiple: true, accept: ".pdf,.jpg,.jpeg,.png,.tif,.tiff,.webp,.bmp", hidden: true });
  const upload = act(async (files) => { let n = 0; for (const f of files) { const form = new FormData(); form.append("file", f); try { await api("/api/papers", { method: "POST", form }); n++; } catch (e) { toast(`${f.name}${t("common.colon")}${errorText(e.code, e.params)}`); await new Promise((r) => setTimeout(r, 1800)); } } file.value = ""; if (n) toast(t("papers.added", { n: num(n) })); filter = "all"; await draw(); });
  file.addEventListener("change", () => upload([...file.files]));
  const drop = el("section.panel.drop", { ondragover: (e) => { e.preventDefault(); drop.classList.add("on"); }, ondragleave: () => drop.classList.remove("on"), ondrop: (e) => { e.preventDefault(); drop.classList.remove("on"); upload([...e.dataTransfer.files]); } }, file,
    el("button.primary", { type: "button", onclick: () => file.click() }, t("papers.add")), el("p.small.muted", { style: "margin-top:8px" }, t("papers.drop", { mb: num(info.max_mb) })));
  const tiles = el(".tiles"), seg = el(".seg"), list = el("section.panel"), more = el("div");
  let last = "";
  const draw = async () => {
    const data = await api("/api/papers"), key = JSON.stringify([data, filter]);
    if (key === last) return;
    last = key;
    const all = data.papers, read = all.filter((p) => p.state === "read"), looks = read.filter((p) => !p.done).reduce((n, p) => n + p.looks, 0), fields = read.reduce((n, p) => n + p.fields, 0), left = all.filter((p) => ["waiting", "reading"].includes(p.state)).length;
    const easy = read.filter((p) => GROUPS.sure(p) && !p.findings.some((f) => f.code !== "reg_missing"));
    tiles.replaceChildren(
      el("a.tile", { href: "#todo" }, el("span.small.muted", t("papers.t_looks")), el(`b${looks ? ".attn" : ""}`, t("papers.places", { n: num(looks) })), el("span.small.muted", t("papers.t_of", { n: num(fields) }))),
      el(".tile", el("span.small.muted", t("papers.t_sure")), el("b", t("papers.sheets", { n: num(read.filter(GROUPS.sure).length) })), easy.length > 0 && el("button", { type: "button", style: "justify-self:start", onclick: act(async () => { const r = await post("/api/done", { seconds: clock.take() }); toast(t("papers.finished", { n: num(r.done.length) })); await draw(); }) }, t("papers.finish_all", { n: num(easy.length) }))),
      el(".tile", el("span.small.muted", left ? t("papers.t_reading") : t("papers.t_done")), el("b", left ? t("papers.left", { n: num(left) }) : t("papers.sheets", { n: num(read.filter((p) => p.done).length) })), left ? el("span.small.muted", data.progress.pages > 1 ? t("papers.page", { n: num(data.progress.page + 1 > data.progress.pages ? data.progress.pages : data.progress.page + 1), of: num(data.progress.pages) }) : t("papers.reading_text")) : el("a.small", { href: "#savings" }, t("nav.savings"))));
    seg.replaceChildren(...Object.keys(GROUPS).map((k) => el("button", { type: "button", "aria-pressed": String(filter === k), onclick: () => { filter = k; last = ""; draw(); } }, `${t(`papers.f_${k}`)} ${num(all.filter(GROUPS[k]).length)}`)));
    const rows = all.filter(GROUPS[filter]);
    list.replaceChildren(rows.length ? el(".scroll", el("table.mid.papers", el("thead", el("tr", ["paper", "issuer", "date"].map((k) => el("th", t(`papers.${k}`))), el("th.num", t("papers.total")), el("th", t("papers.state")), el("th", t("papers.notes")))),
      el("tbody", rows.map((p) => el(`tr${alarm(p) ? ".alarm" : ""}`, el("td", p.type ? el("a", { href: `#paper/${p.id}` }, kindName(p.type)) : el("span", p.name), p.sample && el("span.small.muted", ` ${t("sample.tag")}`), el("br"), p.type && el("span.small.muted.file", p.name)),
        el("td", p.issuer || "–"), el("td.date", p.date ? day(p.date) : "–"), el("td.num", p.total === null || p.total === undefined ? "–" : yen(p.total)), el("td", stateTag(p), p.error && el("p.small", errorText(p.error.code, p.error.params))),
        el("td.small", (p.findings || []).map((f) => el(`p.mark.${f.level}`, t(`short.${f.code}`))))))))) : el("p.empty", t(all.length ? "papers.none_here" : "papers.empty")));
  };
  if (!info.reading.ready) box.append(readingCard());
  box.append(el("p.lead", { style: "margin:0" }, t("papers.lead")), drop, tiles, seg, list, more);
  await draw();
  poll(box, 1200, draw);
  return box;
}

// ---------------------------------------------------------------- only what is uncertain, over all papers
const digits = (v) => String(v).normalize("NFKC").replace(/[,\s¥円]/g, "").replace(/^[▲△−]/, "-");
function editor(x) {
  const input = (kind, value) => kind === "type" ? el("select", { "data-k": kind, "aria-label": t("field.type") }, info.kinds.map((k) => el("option", { value: k, selected: k === value }, kindName(k))))
    : el("input", { "data-k": kind, "aria-label": t(`field.${kind}`), type: ["date", "due"].includes(kind) ? "date" : "text", max: ["date", "due"].includes(kind) ? "9999-12-31" : null, inputMode: ["total", "base", "tax", "qty", "price", "amount"].includes(kind) ? "decimal" : "text", value: ["date", "due"].includes(kind) ? value || "" : typeof value === "number" ? money(value) : value ?? "", maxLength: 200, lang: "ja" });
  if (x.kind === "tax") return el(".pair", ["base", "tax"].map((k) => el("label.field", el("span", t(`field.${k}`)), input(k, x.value[k]))));
  if (x.kind === "item") return el(".pair.item", CELLS.slice(0, 5).map((k) => el(`label.field.f-${k}`, el("span", t(`field.${k}`)), input(k, x.value[k]))));
  return el("label.field", el("span", t(`field.${x.kind}`)), input(x.kind, x.value));
}
function readEditor(x, box) {
  const v = Object.fromEntries([...box.querySelectorAll("[data-k]")].map((f) => [f.dataset.k, f.value.trim()]));
  if (x.kind === "tax") return { base: digits(v.base), tax: digits(v.tax) };
  if (x.kind === "item") return { ...Object.fromEntries(CELLS.slice(0, 5).map((k) => [k, ["name", "unit"].includes(k) ? v[k] : digits(v[k])])), rate: x.value.rate ?? "" };
  return x.kind === "total" ? digits(v[x.kind]) : v[x.kind];
}
const label = (x) => x.kind === "tax" ? t("field.tax_of", { rate: x.rate }) : x.kind === "item" ? t("field.item_n", { n: num(Number(x.key.slice(5)) + 1) }) : t(`field.${x.kind}`);
const crop = (pid, x, around = 1) => `/api/papers/${pid}/crop/${x.page}?x0=${x.box[0]}&y0=${x.box[1]}&x1=${x.box[2]}&y1=${x.box[3]}&around=${around}`;

async function todoPage() {
  const all = await api("/api/todo"), box = el(".stack", { style: "gap:18px" }), lead = el("p.lead", { style: "margin:0" }, t("todo.lead"));
  let at = 0, handled = 0, busy = false;          // busy: Enter pressed twice must not pass over a place that nobody saw
  const draw = () => {
    if (at >= all.length) { box.replaceChildren(lead, el("section.panel.empty", el("p", { style: "font-size:1.15rem;font-weight:700" }, t(!all.length ? "todo.nothing" : handled < all.length ? "todo.some_left" : "todo.all_seen", { n: num(all.length - handled) })), el("p.muted", t("todo.next")), handled < all.length && el("button", { type: "button", onclick: () => reload() }, t("todo.see_left")), " ", el("a.button.primary", { href: "#papers" }, t("nav.papers")))); return; }
    const x = all[at], edit = editor(x), before = JSON.stringify(readEditor(x, edit));
    const next = act(async () => {
      if (busy) return;
      busy = true;
      try {
        const now = readEditor(x, edit), same = JSON.stringify(now) === before;
        await put(`/api/papers/${x.paper}`, { ...(same && x.value !== null ? { right: [x.key] } : { values: { [x.key]: { value: now } } }), seconds: clock.take() });
      } finally { busy = false; }
      at++; handled++; draw();
    });
    const form = el("form.look", { onsubmit: (e) => { e.preventDefault(); next(e); }, onkeydown: (e) => { if (e.key === "Enter" && e.repeat) e.preventDefault(); } },
      el(".row.between", el("div", el("b.big", label(x)), el("span.muted", `　${x.issuer || t("papers.no_issuer")}${t("common.comma")}${kindName(x.type)}`)), el("span.muted", t("todo.count", { n: num(at + 1), of: num(all.length) }))),
      x.box ? el("a.shot", { href: `#paper/${x.paper}` }, el("img", { src: crop(x.paper, x, x.kind === "item" ? .5 : 1), alt: t("todo.picture") })) : el("p.note.warn", t("todo.no_place")),
      el("ul.reasons", why(x).map((w) => el("li", w))), edit,
      el(".row", el("button.primary", { type: "submit" }, t("todo.ok")), el("button", { type: "button", onclick: () => { if (!busy) { at++; draw(); } } }, t("todo.later")), el("a", { href: `#paper/${x.paper}` }, t("todo.open")), el("span.small.muted", t("todo.enter"))));
    box.replaceChildren(lead, el("progress", { max: all.length, value: at, "aria-label": t("todo.count", { n: num(at + 1), of: num(all.length) }) }), el("section.panel", form));
    requestAnimationFrame(() => { const f = form.querySelector("[data-k]"); f?.focus({ preventScroll: true }); if (f?.select) f.select(); });
  };
  draw();
  return box;
}

// ---------------------------------------------------------------- one paper
async function paperPage(arg) {
  const pid = Number(arg), box = el(".stack", { style: "gap:14px" });
  let p = await api(`/api/papers/${pid}`), target = null;
  if (!p.record) return el(".stack", el("a.small", { href: "#papers" }, t("paper.back")), el("section.panel", el("h2", p.name), stateTag(p), p.error && el(".note.bad", errorText(p.error.code, p.error.params)), el(".row", { style: "margin-top:12px" }, el("button", { type: "button", onclick: act(async () => { await post(`/api/papers/${pid}/again`); location.hash = "#papers"; }) }, t("paper.again")), removeButton(p))));
  const sheet = el(".sheet"), form = el(".stack", { style: "gap:14px" });

  // Every save brings the whole paper back, because one figure changes what is said about the others. The saves run one after the other,
  // only the last answer is drawn, and the part of the form in which a person is typing or choosing is left alone until the field is left.
  let queue = Promise.resolve(), waiting = 0, hand = null, keys = false, down = false, behind = false;
  const next = (call) => { waiting++; return (queue = queue.catch(() => {}).then(async () => { try { p = await call(); } finally { waiting--; } waiting ? behind = true : draw(); })); };
  const picks = (x) => x.matches("select, input[type=date]"), up = () => { down = false; later(); }, later = () => setTimeout(() => { if (behind && !waiting && box.isConnected) draw(); });
  box.addEventListener("pointerdown", (e) => { if (picks(e.target)) { hand = e.target; keys = false; return; } down = true; for (const x of ["pointerup", "pointercancel"]) addEventListener(x, up, { once: true }); });
  box.addEventListener("keydown", (e) => { if (picks(e.target) && !["Tab", "Shift", "Enter", "Escape"].includes(e.key)) { hand = e.target; keys = true; } });
  for (const x of ["input", "compositionstart"]) box.addEventListener(x, (e) => { hand = e.target; });
  box.addEventListener("change", (e) => { if (e.target === hand && !(keys && hand.type === "date")) hand = null; });
  box.addEventListener("focusout", (e) => { if (e.target === hand) hand = null; keys = false; later(); });
  const change = (body) => next(() => put(`/api/papers/${pid}`, { ...body, seconds: clock.take() }));
  const save = (key, value, place) => act(() => change({ values: { [key]: { value, ...place } } }))();
  const right = (key) => act(() => change({ right: [key] }))();

  // -- the picture, with a frame around everything that was read
  function picture() {
    const r = p.record, marks = [];
    const mark = (key, c, ok) => { if (c?.box) marks.push({ key, page: c.page, box: c.box, ok }); };
    for (const k of HEAD) mark(k, r.fields[k], r.fields[k]?.ok);
    for (const x of r.taxes) { mark(`tax.${x.rate}`, x.base, x.ok); mark(`tax.${x.rate}`, x.tax, x.ok); }
    for (const [n, i] of r.items.entries()) mark(`item.${i.n ?? n}`, i, i.ok);
    for (const k of BANK) mark(`bank.${k}`, r.bank[k], r.bank[k]?.ok);
    sheet.replaceChildren(...r.pages.map((g, n) => {
      const at = (b) => `left:${b[0] / g.w * 100}%;top:${b[1] / g.h * 100}%;width:${(b[2] - b[0]) / g.w * 100}%;height:${(b[3] - b[1]) / g.h * 100}%`;
      return el(".page-img", { "data-page": n }, el("img", { src: `/api/papers/${pid}/page/${n}.jpg`, alt: t("paper.picture", { n: num(n + 1) }), width: g.w, height: g.h }),
        r.pieces.filter((q) => q.page === n).map((q) => el("button.piece", { type: "button", tabIndex: -1, style: at(q.box), title: q.text, "aria-label": q.text, onclick: act(() => point(q)) })),
        marks.filter((m) => m.page === n).map((m) => el(`i.frame${m.ok ? "" : ".open"}`, { style: at(m.box), "data-key": m.key })));
    }));
  }
  async function point(q) {          // a click on the paper fills the field that was chosen
    if (p.done) { toast(errorText("paper_done")); return; }
    if (!target) { toast(t("paper.choose_first")); return; }
    const { value } = await post("/api/read_value", { kind: target.kind, text: q.text });
    if (value === null) { toast(t("paper.no_value", { field: t(`field.${target.kind}`) })); return; }
    if (target.key.startsWith("tax.") || target.key.startsWith("item.")) { const input = form.querySelector(`[data-at="${CSS.escape(`${target.key} ${target.kind}`)}"]`) || target.input; input.value = typeof value === "number" ? money(value) : value; input.dispatchEvent(new Event("change")); return; }
    save(target.key, value, { page: q.page, box: q.box });
  }
  const light = (key, on) => sheet.querySelectorAll(`[data-key="${CSS.escape(key)}"]`).forEach((m, n) => { m.classList.toggle("on", on); if (on && !n) { const r = m.getBoundingClientRect(), s = sheet.getBoundingClientRect(); if (r.top < s.top || r.bottom > s.bottom) sheet.scrollTop += r.top - s.top - s.height / 3; } });
  const watch = (input, key, kind) => { input.dataset.at = `${key} ${kind}`; input.addEventListener("focus", () => { target = { key, kind, input }; light(key, true); }); input.addEventListener("blur", () => light(key, false)); return input; };

  // -- the fields
  function field(key, kind, c) {
    const input = kind === "type" ? el("select", { "aria-label": t("field.type") }, info.kinds.map((k) => el("option", { value: k, selected: k === c?.value }, kindName(k))))
      : el("input", { "aria-label": t(`field.${kind}`), type: ["date", "due"].includes(kind) ? "date" : "text", max: ["date", "due"].includes(kind) ? "9999-12-31" : null, inputMode: kind === "total" ? "decimal" : "text", value: ["date", "due"].includes(kind) ? c?.value || "" : typeof c?.value === "number" ? money(c.value) : c?.value ?? "", maxLength: 120, lang: "ja" });
    if (input.type === "date") onDate(input, (v) => save(key, v));
    else input.addEventListener("change", () => save(key, kind === "total" ? digits(input.value) : input.value));
    watch(input, key, kind);
    const open = c && !c.ok, proof = c?.by === "person" ? t("proof.person") : c?.proof?.length ? t(`proof.${c.proof.includes("known_vendor") ? "known_vendor" : c.proof.includes("shown_before") ? "shown_before" : c.proof.includes("check_digit") ? "check_digit" : c.proof.includes("sum") || c.proof.includes("items") ? "sum" : "twice"}`) : "";
    return el(`.f${open ? ".open" : ""}`, el("span.l", t(`field.${kind}`)), el("div", input, open && el(".ask", el("p.small", why({ ...c, kind }).join(" ")), c.value !== null && el("button", { type: "button", onclick: () => right(key) }, t("paper.right")))), el("span.small.muted.proof", c?.value !== null && c?.value !== undefined && !open ? proof : ""));
  }
  function taxes() {
    const r = p.record, rows = [10, 8].map((rate) => r.taxes.find((x) => x.rate === rate) || { rate, base: null, tax: null, ok: true, empty: true });
    return el("table.mid.edit", el("thead", el("tr", el("th", t("field.rate")), el("th.num", t("field.base")), el("th.num", t("field.tax")), el("th"))), el("tbody", rows.map((x) => {
      const cells = ["base", "tax"].map((k) => watch(el("input.n", { type: "text", inputMode: "decimal", "aria-label": `${x.rate}% ${t(`field.${k}`)}`, value: money(x[k]?.value) }), `tax.${x.rate}`, k));
      const send = () => save(`tax.${x.rate}`, cells.every((c) => !c.value.trim()) ? null : { base: digits(cells[0].value), tax: digits(cells[1].value) });
      cells.forEach((c) => c.addEventListener("change", send));
      const read = {}; for (const k of ["base", "tax"]) if (x[k]?.read !== undefined) read[k] = x[k].read;
      return [el(`tr${x.ok ? "" : ".open"}`, el("td", `${x.rate}%`), el("td.num", cells[0]), el("td.num", cells[1]), el("td.small.muted", x.empty ? "" : t(x.inclusive ? "field.inclusive" : "field.exclusive"))),
        !x.ok && el("tr.open", el("td", { colSpan: 4 }, el(".ask", el("p.small", why({ ...x, kind: "tax", read }).join(" ")), el("button", { type: "button", onclick: () => right(`tax.${x.rate}`) }, t("paper.right")))))];
    })));
  }
  function items() {
    const r = p.record, next = Math.max(-1, ...r.items.map((i, n) => i.n ?? n)) + 1;
    const row = (i, n) => {
      const key = `item.${i.n ?? n}`, cells = Object.fromEntries(CELLS.map((k) => [k, k === "rate" ? el("select", { "aria-label": `${n + 1} ${t("field.rate")}`, "data-at": `${key} rate` }, ["", 10, 8, 0].map((v) => el("option", { value: v, selected: String(i.cells.rate?.value ?? "") === String(v) }, v === "" ? "–" : `${v}%`))) : watch(el(["name", "unit"].includes(k) ? "input" : "input.n", { type: "text", "aria-label": `${n + 1} ${t(`field.${k}`)}`, title: k === "name" ? i.cells[k]?.value || "" : "", value: typeof i.cells[k]?.value === "number" ? money(i.cells[k].value) : i.cells[k]?.value ?? "", maxLength: 200, lang: "ja" }), key, k)]));
      const send = () => { const v = Object.fromEntries(CELLS.map((k) => [k, ["qty", "price", "amount"].includes(k) ? digits(cells[k].value) : cells[k].value.trim()])); if (v.name || v.amount) save(key, v); };
      Object.values(cells).forEach((c) => c.addEventListener("change", send));
      return [el(`tr${i.ok ? "" : ".open"}`, CELLS.map((k) => el(`td.c-${k}`, cells[k])), el("td", n < r.items.length && el("button.quiet.danger", { type: "button", "aria-label": `${n + 1} ${t("common.delete")}`, onclick: () => save(key, null) }, "×"))),
        !i.ok && el("tr.open", el("td", { colSpan: 7 }, el(".ask", el("p.small", why({ why: i.why, kind: "item", read: comma(CELLS.filter((k) => i.cells[k]?.read !== undefined).map((k) => money(i.cells[k].read))) }).join(" ")), el("button", { type: "button", onclick: () => right(key) }, t("paper.right")))))];
    };
    return el(".scroll", el("table.mid.edit.items", el("thead", el("tr", CELLS.map((k) => el(["qty", "price", "amount"].includes(k) ? "th.num" : "th", t(`field.${k}`))), el("th"))), el("tbody", r.items.map(row), row({ n: next, cells: {}, ok: true }, r.items.length))));
  }
  const answer = el("div");
  async function askAI() {
    answer.replaceChildren(el("p.muted", t("ai.reading")));
    for await (const e of lines(`/api/papers/${pid}/find`, {})) {
      if (e.type === "error") answer.replaceChildren(el(".note.warn", t("ai.none", { reason: errorText(e.code, e.params) })));
      if (e.type !== "result") continue;
      const got = Object.entries(e.found);
      answer.replaceChildren(...[got.length ? el("p", { style: "font-weight:700" }, t("ai.found")) : el("p", t(e.asked.length ? "ai.nothing" : "ai.not_needed")), ...got.map(([k, v]) => el(".row.between.hint", el("div", el("span.small.muted", t(`field.${k}`)), el("br"), el("b", shown(k, v.value)), el("span.small.muted", `　${t("ai.line", { text: v.text })}`)), el("button", { type: "button", onclick: () => save(k, v.value, { page: v.page, box: v.box }) }, t("ai.use")))), e.dropped > 0 && el("p.small.muted", t("ai.dropped", { n: num(e.dropped) })), e.model && el("p.small.muted", e.model)].filter(Boolean));
    }
  }
  function account() {
    const f = el("input", { type: "text", list: "accounts", value: p.account, maxLength: 40, "aria-label": t("field.account"), "data-at": "account", lang: "ja" }), note = el("span.small.muted");
    f.addEventListener("change", act(async () => { await change({ account: f.value }); }));
    return el(".f", el("span.l", t("field.account")), el(".row", f, el("datalist#accounts", info.accounts.map((a) => el("option", { value: a }))), el("button", { type: "button", onclick: act(async () => { note.textContent = t("ai.reading"); for await (const e of lines(`/api/papers/${pid}/account`, {})) { if (e.type === "error") note.textContent = t("ai.none", { reason: errorText(e.code, e.params) }); if (e.type === "result") { f.value = e.account; await change({ account: e.account }); toast(t(e.by === "vendor" ? "ai.account_vendor" : "ai.account_ai")); } } }) }, t("ai.account")), note));
  }
  let mail = null;
  function letter() {
    if (!p.letter) return mail = null;
    if (mail?.body === p.letter.body) return mail.node;          // what was rewritten in it stays, as long as the figures behind it are the same
    const text = el("textarea", { rows: 15, lang: "ja" }, p.letter.body), note = el("div");
    const node = el("details.panel.letter", { open: !!mail?.node.open }, el("summary", el("b", t("mail.title"))), el(".stack", { style: "margin-top:12px" }, p.letter.phone_first && el(".note.bad", t("mail.phone")), el("p.small.muted", t("mail.text")), el("p", el("span.small.muted", t("mail.subject")), el("br"), p.letter.subject), text,
      el(".row", el("button", { type: "button", onclick: act(async () => { await navigator.clipboard.writeText(text.value); toast(t("common.copied")); }) }, t("common.copy")), el("button", { type: "button", onclick: act(async () => {
        note.replaceChildren(el("p.muted", t("ai.writing")));
        for await (const e of lines(`/api/papers/${pid}/mail`, { draft: text.value })) {
          if (e.type === "error") note.replaceChildren(el(".note.warn", t("ai.none", { reason: errorText(e.code, e.params) })));
          if (e.type === "result") { text.value = e.text; note.replaceChildren(el(`.note.${e.ok ? "ok" : "bad"}`, e.ok ? t("mail.same") : t("mail.differs", { list: comma([...e.new_numbers.map((n) => n.number ?? n), ...e.missing]) }))); }
        }
      }) }, t("mail.ai"))), note));
    mail = { body: p.letter.body, node };
    return node;
  }
  function draw() {
    if (down) { behind = true; return; }          // a click that has begun must find its button again
    const r = p.record, active = document.activeElement, stay = hand && [...form.children].find((x) => x.contains(hand)), inside = form.contains(active);
    const place = inside && active.dataset.at, label = inside && active.getAttribute("aria-label"), marked = place && active.type === "text" && [active.selectionStart, active.selectionEnd, active.value.length];
    behind = !!stay;
    picture();
    const parts = {
      state: () => el("section.panel", el(".row.between", el("div", stateTag(p), p.account && el("span.small.muted", `　${p.account}`)), el("span.small.muted", t(p.done ? "paper.took" : "paper.typed", { min: num(p.typed, 1), sec: num(p.seconds) }))),
        p.done ? el(".row", { style: "margin-top:12px" }, el("button", { type: "button", onclick: act(() => next(async () => { await api(`/api/papers/${pid}/done`, { method: "DELETE" }); return api(`/api/papers/${pid}`); })) }, t("paper.reopen")))
          : el(".row", { style: "margin-top:12px" }, el("button.primary", { type: "button", disabled: p.todo.length > 0, onclick: act(() => next(async () => { await post(`/api/papers/${pid}/done`, { seconds: clock.take() }); toast(t("paper.done_toast")); return api(`/api/papers/${pid}`); })) }, t("paper.finish")), p.todo.length > 0 && el("span.small.muted", t("paper.still", { n: num(p.todo.length) })))),
      findings: () => r.findings.length > 0 && el("section.panel", el("h2", t("paper.findings")), r.findings.map((f) => el(`.finding.${f.level}`, el("p", finding(f)), f.params.paper && el("a.small", { href: `#paper/${f.params.paper}` }, t("paper.other")), f.code === "reg_wrong" || f.code === "reg_missing" ? el("a.small", { href: "https://www.invoice-kohyo.nta.go.jp/", target: "_blank", rel: "noopener" }, t("paper.nta")) : null)), r.share < 100 && el("p.small.muted", { style: "margin-top:8px" }, t("paper.share", { n: r.share }))),
      head: () => el("section.panel", el("h2", t("paper.head")), el(".fields", field("type", "type", r.type), HEAD.filter((k) => r.fields[k] || k !== "due" && k !== "recipient" || ["請求書"].includes(r.type.value)).map((k) => field(k, k, r.fields[k]))), el(".row", { style: "margin-top:12px" }, el("button", { type: "button", onclick: act(askAI) }, t("ai.find")), el("span.small.muted", t("paper.point"))), answer),
      taxes: () => el("section.panel", el("h2", t("paper.taxes")), taxes(), r.total_ok && el("p.small.good", t("paper.sums_ok"))),
      items: () => el("section.panel", el("h2", t("paper.items")), items(), r.items_ok && el("p.small.good", t("paper.items_ok"))),
      bank: () => (r.type.value === "請求書" || Object.keys(r.bank).length > 0) && el("section.panel", el("h2", t("paper.bank")), el(".fields", BANK.map((k) => field(`bank.${k}`, `bank.${k}`, r.bank[k])))),
      account: () => el("section.panel", el(".fields", account())), letter,
      foot: () => el(".row", el("button.quiet", { type: "button", onclick: () => get(`/api/papers/${pid}/file`) }, t("paper.file")), removeButton(p)) };
    const fresh = Object.entries(parts).map(([name, make]) => { if (stay?.dataset.part === name) return stay; const x = make(); if (x) x.dataset.part = name; return x; }).filter(Boolean), n = fresh.indexOf(stay);
    if (stay) {          // everything around it is new, but the field itself never leaves the page: that would end the typing of Japanese letters
      [...form.children].forEach((x) => { if (x !== stay) x.remove(); });
      stay.before(...fresh.slice(0, n)); stay.after(...fresh.slice(n + 1));
    } else form.replaceChildren(...fresh);
    [...form.children].slice(1, -1).forEach((x) => { x.inert = !!p.done; x.classList.toggle("shut", !!p.done); });          // finished figures stay as they are
    if (stay) { if (target?.input === active) light(target.key, true); return; }
    const again = form.contains(active) ? active : place ? form.querySelector(`[data-at="${CSS.escape(place)}"]`) : label ? form.querySelector(`[aria-label="${CSS.escape(label)}"]`) : null;
    again?.focus({ preventScroll: true });
    if (again && marked) marked[0] === 0 && marked[1] === marked[2] ? again.select() : again.setSelectionRange(marked[0], marked[1]);
  }
  draw();
  box.append(el(".row.between", el("a.small", { href: "#papers", onclick: (e) => { if (history.length > 1) { e.preventDefault(); history.back(); } } }, t("paper.back")), el("span.small.muted.file", p.name, p.sample ? ` ${t("sample.tag")}` : "")), el(".desk", sheet, form));
  return box;
}
const removeButton = (p) => el("button.quiet.danger", { type: "button", onclick: act(async () => { if (await confirmBox(t("paper.delete_title"), t("paper.delete_text", { name: p.name }), t("common.delete"))) { await api(`/api/papers/${p.id}`, { method: "DELETE" }); location.hash = "#papers"; } }) }, t("common.delete"));

// ---------------------------------------------------------------- handing on
async function outPage() {
  const { papers } = await api("/api/papers"), read = papers.filter((p) => p.state === "read"), months = [...new Set(read.map((p) => (p.date || "").slice(0, 7)).filter(Boolean))].sort().reverse();
  const month = el("select", { "aria-label": t("out.month") }, el("option", { value: "" }, t("out.all")), months.map((m) => el("option", { value: m }, new Intl.DateTimeFormat(document.documentElement.lang || "ja", { year: "numeric", month: "long" }).format(new Date(`${m}-01T00:00`))))), state = el("select", { "aria-label": t("out.state") }, el("option", { value: "done" }, t("out.done")), el("option", { value: "all" }, t("out.also_open"))), note = el("p.muted");
  const count = () => read.filter((p) => (!month.value || (p.date || "").startsWith(month.value)) && (state.value === "all" || p.done)).length, cards = el(".files");
  const draw = () => {
    const n = count(); note.textContent = t("out.count", { n: num(n) });
    cards.replaceChildren(...[["excel", "/api/export.xlsx", true], ["heads", "/api/export.csv"], ["lines", "/api/export_lines.csv"], ["store", "/api/store.zip"]].map(([k, path, main]) => el("div", el("div", el("b", t(`out.${k}`)), el("p.small.muted", t(`out.${k}_text`))), el(main ? "button.primary" : "button", { type: "button", disabled: !n, style: "justify-self:start", onclick: () => get(`${path}?month=${month.value}&state=${state.value}`) }, t("out.get")))));
  };
  month.addEventListener("change", draw); state.addEventListener("change", draw); draw();
  return el(".stack", { style: "gap:18px" }, el("p.lead", { style: "margin:0" }, t("out.lead")), el("section.panel", el(".row", el("label.field", el("span", t("out.month")), month), el("label.field", el("span", t("out.state")), state)), note), el("section.panel", cards), el("section.panel", el("h2", t("out.law")), el("p", t("out.law_text")), el("p", { style: "margin-top:8px" }, el("a", { href: "https://www.nta.go.jp/law/joho-zeikaishaku/sonota/jirei/tokusetsu/index.htm", target: "_blank", rel: "noopener" }, t("out.law_link")))));
}

// ---------------------------------------------------------------- vendors, settings
async function vendorsPage() {
  const all = await api("/api/vendors");
  return el(".stack", { style: "gap:18px" }, el("p.lead", { style: "margin:0" }, t("vendors.lead")), el("section.panel", all.length ? el(".scroll", el("table.mid", el("thead", el("tr", ["name", "reg_no", "account"].map((k) => el("th", t(`field.${k === "name" ? "issuer" : k}`))), el("th.num", t("vendors.papers")), el("th", t("vendors.shown")), el("th"))), el("tbody", all.map((v) => el("tr", el("td", v.name), el("td.small", v.reg_no || "–"), el("td", v.account || "–"), el("td.num", num(v.papers)), el("td.small", v.shown.length ? comma(v.shown.map((k) => t(`field.${k}`))) : "–"),
    el("td", el("button.quiet.danger", { type: "button", "aria-label": `${v.name} ${t("vendors.forget")}`, onclick: act(async () => { if (await confirmBox(t("vendors.forget_title"), t("vendors.forget_text", { name: v.name }), t("vendors.forget"))) { await api(`/api/vendors/${encodeURIComponent(v.vkey)}`, { method: "DELETE" }); reload(); } }) }, t("vendors.forget")))))))) : el("p.empty", t("vendors.empty"))));
}
async function settingsExtra() {
  const { papers, own } = await api("/api/papers"), has = papers.some((p) => p.sample), names = el("textarea", { rows: 3, lang: "ja", placeholder: t("own.example") }, own.join("\n"));
  names.addEventListener("change", act(async () => { await put("/api/own", { names: names.value.split("\n") }); toast(t("common.saved")); }));
  return [el("section.panel", el("h2", t("own.title")), el("p.small.muted", { style: "margin-bottom:10px" }, t("own.text")), names),
    el("section.panel", el("h2", t("sample.title")), el("p.small.muted", { style: "margin-bottom:10px" }, t("sample.long")), el(".row", has && el("button", { type: "button", onclick: act(async () => { await api("/api/samples", { method: "DELETE" }); reload(); }) }, t("sample.remove")), el("button.quiet", { type: "button", onclick: act(async () => { await post("/api/samples"); toast(t("sample.back")); reload(); }) }, t("sample.reset")))),
    el("section.panel", el("h2", t("reading.title")), el("p.small", t("reading.about")))];
}

addEventListener("error", (e) => report(e.error || e));
startApp({ name: "KamiZero", home: "papers", under: { paper: "papers" }, settings: settingsExtra, menu: [[null, ["papers", "todo", "out", "vendors"]], ["nav.group_tool", ["models", "savings", "audit", "settings"]]],
  pages: (i) => { info = i; return { papers: papersPage, todo: todoPage, paper: paperPage, out: outPage, vendors: vendorsPage }; } });
