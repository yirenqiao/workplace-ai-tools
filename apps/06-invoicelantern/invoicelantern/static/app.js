import { act, api, confirmBox, day, el, errorText, lang, lines, locale, num, onDate, poll, report, t, toast } from "/ui/core.js";
import { reload, startApp } from "/ui/shell.js";

const NAME = document.title;          // the name of the product stands in index.html only
let info, filter = "all";
const HEAD = ["issuer", "country", "reg_no", "number", "date", "due", "po", "recipient", "currency", "total"], CELLS = ["name", "qty", "unit", "price", "amount", "rate"], BANK = ["bank", "holder", "iban", "bic", "sort_code", "bsb", "routing", "number"];
const MONEY = ["total", "base", "tax", "price", "amount"], CHOICES = { type: () => info.kinds, country: () => Object.keys(info.countries), currency: () => info.currencies };
const put = (path, body) => api(path, { method: "PUT", body });
const post = (path, body = {}) => api(path, { method: "POST", body });
const comma = (list) => list.join(t("common.comma"));
const get = (path) => { const a = el("a", { href: path, download: "", hidden: true }); document.body.append(a); a.click(); a.remove(); };
/** Amounts are counted in cents. With a currency it is written as US$ or A$: a bare $ would not say which one. */
const money = (v, currency) => v === null || v === undefined || v === "" ? "" : new Intl.NumberFormat(locale(), { ...(currency ? { style: "currency", currency } : {}), minimumFractionDigits: 2, maximumFractionDigits: 4 }).format(v / 100);
/** What a person types -> cents, counted in letters and not in floating point: "1,234.56" and "1.234,56" -> 123456, "0.0345" -> 3.45. */
function cents(text) {
  const s = String(text).normalize("NFKC").replace(/[\s'£€$¥₹]|[A-Z]{2,3}\$?/g, "").replace(/^[−–]/, "-"), at = Math.max(s.lastIndexOf("."), s.lastIndexOf(",")), after = s.length - at - 1;
  const decimal = at >= 0 && (after !== 3 || s[at] === "." && s.indexOf(".") === at), whole = (decimal ? s.slice(0, at) : s).replace(/[.,]/g, ""), rest = (decimal ? s.slice(at + 1) : "").padEnd(2, "0");
  return /^-?\d*$/.test(whole) && /^\d*$/.test(rest) && s ? `${whole || "0"}${rest.slice(0, 2)}${rest.length > 2 ? `.${rest.slice(2)}` : ""}` : s;
}
const figure = (text) => String(text).normalize("NFKC").replace(/[,\s%]/g, "").replace(/^[−–]/, "-");
const kindName = (k) => t(`type.${k || "unknown"}`);
const countryName = (code) => { try { return new Intl.DisplayNames([locale()], { type: "region" }).of(code); } catch { return code; } };
const choiceName = (kind, v) => kind === "type" ? kindName(v) : kind === "country" ? countryName(v) : v;
const rateName = (r) => r === "exempt" ? t("field.exempt") : r === null || r === undefined || r === "" ? "–" : `${num(r, 4)}%`;
const shown = (kind, v, currency) => v === null || v === undefined ? "" : kind in CHOICES ? choiceName(kind, v) : ["date", "due"].includes(kind) ? day(v) : MONEY.includes(kind) ? money(v, currency) : typeof v === "number" ? num(v, 4) : String(v);

/** The time that a person really spends on a paper: counted while the page is open and something happens. */
const clock = { left: 0, last: Date.now(), take() { const s = this.left; this.left = 0; return s; } };
for (const e of ["pointerdown", "pointermove", "keydown", "wheel"]) addEventListener(e, () => { clock.last = Date.now(); }, { passive: true });
setInterval(() => { if (!document.hidden && Date.now() - clock.last < 60000) clock.left++; }, 1000);

const why = (x) => x.why.map((w) => t(x.kind === "tax" && w === "sum_differs" ? "why.tax_differs" : `why.${w}`, w === "fixed" ? { read: typeof x.read === "object" && x.read ? comma(Object.values(x.read).map((v) => money(v))) : shown(x.kind, x.read) } : {}));
function finding(f, currency) {
  const p = { ...f.params }, cash = f.code.startsWith("match_") && f.code !== "match_price" ? ["amount"] : ["base", "tax", "right", "total", "sum", "amount", "price", "diff", "ordered", "billed"];
  for (const k of cash) if (typeof p[k] === "number") p[k] = money(k === "diff" ? Math.abs(p[k]) : p[k], currency);
  for (const k of ["qty", "billed", "ordered", "delivered"]) if (typeof p[k] === "number") p[k] = num(p[k], 4);
  for (const k of ["date", "due"]) if (p[k]) p[k] = day(p[k]);
  for (const k of ["old", "new"]) if (p[k]) p[k] = `…${p[k]}`;
  if (p.country) p.country = countryName(p.country);
  if (p.type) p.type = kindName(p.type);
  if (p.fields) p.fields = comma(p.fields.map((k) => t(k === "items" ? "paper.items" : `field.${k}`)));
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
const GROUPS = { all: () => true, looks: (p) => p.state === "read" && !p.done && p.looks > 0, sure: (p) => p.state === "read" && !p.done && !p.looks && !alarm(p), warn: (p) => p.findings?.some((f) => f.level !== "ok"), done: (p) => p.done };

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
    const easy = read.filter((p) => GROUPS.sure(p) && !p.findings.length);
    tiles.replaceChildren(
      el("a.tile", { href: "#todo" }, el("span.small.muted", t("papers.t_looks")), el(`b${looks ? ".attn" : ""}`, t("papers.places", { n: num(looks) })), el("span.small.muted", t("papers.t_of", { n: num(fields) }))),
      el(".tile", el("span.small.muted", t("papers.t_sure")), el("b", t("papers.sheets", { n: num(read.filter(GROUPS.sure).length) })), easy.length > 0 && el("button", { type: "button", style: "justify-self:start", onclick: act(async () => { const r = await post("/api/done", { seconds: clock.take() }); toast(t("papers.finished", { n: num(r.done.length) })); await draw(); }) }, t("papers.finish_all", { n: num(easy.length) }))),
      el(".tile", el("span.small.muted", left ? t("papers.t_reading") : t("papers.t_done")), el("b", left ? t("papers.left", { n: num(left) }) : t("papers.sheets", { n: num(read.filter((p) => p.done).length) })), left ? el("span.small.muted", data.progress.pages > 1 ? t("papers.page", { n: num(data.progress.page + 1 > data.progress.pages ? data.progress.pages : data.progress.page + 1), of: num(data.progress.pages) }) : t("papers.reading_text")) : el("a.small", { href: "#savings" }, t("nav.savings"))));
    seg.replaceChildren(...Object.keys(GROUPS).map((k) => el("button", { type: "button", "aria-pressed": String(filter === k), onclick: () => { filter = k; last = ""; draw(); } }, `${t(`papers.f_${k}`)} ${num(all.filter(GROUPS[k]).length)}`)));
    const rows = all.filter(GROUPS[filter]);
    list.replaceChildren(rows.length ? el(".scroll", el("table.mid.papers", el("thead", el("tr", ["paper", "issuer", "date"].map((k) => el("th", t(`papers.${k}`))), el("th.num", t("papers.total")), el("th", t("papers.state")), el("th", t("papers.notes")))),
      el("tbody", rows.map((p) => el(`tr${alarm(p) ? ".alarm" : ""}`, el("td", p.type ? el("a", { href: `#paper/${p.id}` }, kindName(p.type)) : el("span", p.name), p.sample && el("span.small.muted", ` ${t("sample.tag")}`), el("br"), p.type && el("span.small.muted.file", p.name)),
        el("td", p.issuer || "–"), el("td.date", p.date ? day(p.date) : "–"), el("td.num", p.total === null || p.total === undefined ? "–" : money(p.total, p.currency)), el("td", stateTag(p), p.error && el("p.small", errorText(p.error.code, p.error.params))),
        el("td.small", [...new Map((p.findings || []).map((f) => [f.code, f])).values()].map((f) => el(`p.mark.${f.level}`, t(`short.${f.code}`))))))))) : el("p.empty", t(all.length ? "papers.none_here" : "papers.empty")));
  };
  if (!info.reading.ready) box.append(readingCard());
  box.append(el("p.lead", { style: "margin:0" }, t("papers.lead")), drop, tiles, seg, list, more);
  await draw();
  poll(box, 1200, draw);
  return box;
}

// ---------------------------------------------------------------- only what is uncertain, over all papers
/** One field that can be corrected: a choice, a day, an amount or a text. */
function entry(kind, value, more = {}) {
  if (kind in CHOICES) return el("select", { ...more }, value ? null : el("option", { value: "" }, "–"), CHOICES[kind]().map((k) => el("option", { value: k, selected: k === value }, choiceName(kind, k))));
  const date = ["date", "due"].includes(kind);
  return el("input", { type: date ? "date" : "text", max: date ? "9999-12-31" : null, inputMode: [...MONEY, "qty"].includes(kind) ? "decimal" : "text", value: date ? value || "" : MONEY.includes(kind) ? money(value) : typeof value === "number" ? num(value, 4) : value ?? "", maxLength: 200, ...more });
}
const read = (kind, text) => MONEY.includes(kind) ? text.trim() && cents(text) : ["qty", "rate"].includes(kind) ? figure(text) : text.trim();
const PARTS = { tax: ["base", "tax"], item: CELLS.slice(0, 5) };
function editor(x) {
  const input = (kind, value) => entry(kind, value, { "data-k": kind, "aria-label": t(`field.${kind}`) });
  if (x.kind in PARTS) return el(`.pair${x.kind === "item" ? ".item" : ""}`, PARTS[x.kind].map((k) => el(`label.field.f-${k}`, el("span", t(`field.${k}`)), input(k, x.value[k]))));
  return el("label.field", el("span", t(`field.${x.kind}`)), input(x.kind, x.value));
}
function readEditor(x, box) {
  const v = Object.fromEntries([...box.querySelectorAll("[data-k]")].map((f) => [f.dataset.k, read(f.dataset.k, f.value)]));
  return x.kind === "tax" ? { ...v, name: x.name, rate: x.rate } : x.kind === "item" ? { ...v, rate: x.value.rate ?? "" } : v[x.kind];
}
const label = (x) => x.kind === "tax" ? `${x.name} ${rateName(x.rate)}` : x.kind === "item" ? t("field.item_n", { n: num(Number(x.key.slice(5)) + 1) }) : t(`field.${x.kind}`);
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
      el(".row.between", el("div", el("b.big", label(x)), el("span.muted", ` · ${x.issuer || t("papers.no_issuer")} · ${kindName(x.type)}`)), el("span.muted", t("todo.count", { n: num(at + 1), of: num(all.length) }))),
      x.options?.length > 0 && el(".row.choices", x.options.map((o) => el("button", { type: "button", onclick: () => { edit.querySelector("[data-k]").value = o; form.requestSubmit(); } }, choiceName(x.kind, ["date", "due"].includes(x.kind) ? day(o) : o)))),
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
    for (const x of r.taxes) { mark(`tax.${x.n}`, x.base, x.ok); mark(`tax.${x.n}`, x.tax, x.ok); }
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
    let { value, options } = await post("/api/read_value", { kind: target.kind, text: q.text, paper: pid });
    if (options.length) value = await pick(options);
    if (value === null) { toast(t("paper.no_value", { field: t(`field.${target.kind}`) })); return; }
    if (target.key.startsWith("tax.") || target.key.startsWith("item.")) { const input = form.querySelector(`[data-at="${CSS.escape(`${target.key} ${target.kind}`)}"]`) || target.input; input.value = MONEY.includes(target.kind) ? money(value) : value; input.dispatchEvent(new Event("change")); return; }
    save(target.key, value, { page: q.page, box: q.box });
  }
  const light = (key, on) => sheet.querySelectorAll(`[data-key="${CSS.escape(key)}"]`).forEach((m, n) => { m.classList.toggle("on", on); if (on && !n) { const r = m.getBoundingClientRect(), s = sheet.getBoundingClientRect(); if (r.top < s.top || r.bottom > s.bottom) sheet.scrollTop += r.top - s.top - s.height / 3; } });
  const watch = (input, key, kind) => { input.dataset.at = `${key} ${kind}`; input.addEventListener("focus", () => { target = { key, kind, input }; light(key, true); }); input.addEventListener("blur", () => light(key, false)); return input; };

  // -- the fields
  function field(key, kind, c) {
    const input = entry(kind, c?.value ?? null, { "aria-label": t(`field.${kind}`) });
    if (input.type === "date") onDate(input, (v) => save(key, v));
    else input.addEventListener("change", () => save(key, read(kind, input.value)));
    watch(input, key, kind);
    const open = c && !c.ok, best = ["known_vendor", "shown_before", "check_digit", "form_only", "no_rule", "sum", "items", "twice", "country", "derived"].find((k) => c?.proof?.includes(k));
    const proof = c?.by === "person" ? t("proof.person") : best ? t(`proof.${best === "items" ? "sum" : best}`) : "", options = open && c.others?.length && ["day_or_month", "which_dollar"].some((w) => c.why.includes(w)) ? c.others.map((o) => o.value) : [];
    return el(`.f${open ? ".open" : ""}`, el("span.l", t(`field.${kind}`)), el("div", input, open && el(".ask", el("p.small", why({ ...c, kind }).join(" ")), options.length ? el(".row.choices", options.map((o) => el("button", { type: "button", onclick: () => save(key, o, { page: c.page, box: c.box }) }, choiceName(kind, ["date", "due"].includes(kind) ? day(o) : o)))) : c.value !== null && el("button", { type: "button", onclick: () => right(key) }, t("paper.right")))),
      el("span.small.muted.proof", c?.value !== null && c?.value !== undefined && !open ? proof : ""));
  }
  function taxes() {
    const r = p.record, next = Math.max(-1, ...r.taxes.map((x) => x.n)) + 1, rows = [...r.taxes, { n: next, name: "", rate: null, base: null, tax: null, ok: true, empty: true }];
    return el("table.mid.edit.taxes", el("thead", el("tr", el("th", t("field.tax_name")), el("th", t("field.rate")), el("th.num", t("field.base")), el("th.num", t("field.tax")), el("th"))), el("tbody", rows.map((x, i) => {
      const cell = (k, value) => watch(el(`input${k === "name" ? "" : ".n"}`, { type: "text", inputMode: k === "name" ? "text" : "decimal", "aria-label": `${x.name || i + 1} ${t(`field.${k === "name" ? "tax_name" : k}`)}`, value, maxLength: 20 }), `tax.${x.n}`, k);
      const cells = { name: cell("name", x.name), rate: cell("rate", x.rate === null ? "" : x.rate === "exempt" ? "exempt" : num(x.rate, 4)), base: cell("base", money(x.base?.value)), tax: cell("tax", money(x.tax?.value)) };
      const send = () => { const v = { name: cells.name.value.trim(), rate: cells.rate.value.trim() === "exempt" ? "exempt" : figure(cells.rate.value), base: cells.base.value.trim() && cents(cells.base.value), tax: cells.tax.value.trim() && cents(cells.tax.value) }; if (x.empty && !(v.base && v.tax)) return; save(`tax.${x.n}`, v.base || v.tax ? v : null); };
      Object.values(cells).forEach((c) => c.addEventListener("change", send));
      const seen = {}; for (const k of ["base", "tax"]) if (x[k]?.read !== undefined) seen[k] = x[k].read;
      return [el(`tr${x.ok ? "" : ".open"}`, el("td.c-tax", cells.name), el("td.c-rate", cells.rate), el("td.num", cells.base), el("td.num", cells.tax), el("td.small.muted", x.empty ? "" : t(x.inclusive ? "field.inclusive" : "field.exclusive"))),
        !x.ok && el("tr.open", el("td", { colSpan: 5 }, el(".ask", el("p.small", why({ ...x, kind: "tax", read: seen }).join(" ")), el("button", { type: "button", onclick: () => right(`tax.${x.n}`) }, t("paper.right")))))];
    })));
  }
  function items() {
    const r = p.record, next = Math.max(-1, ...r.items.map((i, n) => i.n ?? n)) + 1, rates = [...new Set([...r.taxes.map((x) => x.rate), ...r.items.map((i) => i.cells.rate?.value)])].filter((x) => x !== null && x !== undefined);
    const row = (i, n) => {
      const key = `item.${i.n ?? n}`, cells = Object.fromEntries(CELLS.map((k) => [k, k === "rate" ? el("select", { "aria-label": `${n + 1} ${t("field.rate")}`, "data-at": `${key} rate` }, ["", ...rates].map((v) => el("option", { value: v, selected: String(i.cells.rate?.value ?? "") === String(v) }, rateName(v)))) : watch(entry(k, i.cells[k]?.value ?? null, { className: ["name", "unit"].includes(k) ? "" : "n", "aria-label": `${n + 1} ${t(`field.${k}`)}`, title: k === "name" ? i.cells[k]?.value || "" : "" }), key, k)]));
      const send = () => { const v = Object.fromEntries(CELLS.map((k) => [k, read(k, cells[k].value)])); if (v.name || v.amount) save(key, v); };
      Object.values(cells).forEach((c) => c.addEventListener("change", send));
      return [el(`tr${i.ok ? "" : ".open"}`, CELLS.map((k) => el(`td.c-${k}`, cells[k])), el("td", n < r.items.length && el("button.quiet.danger", { type: "button", "aria-label": `${n + 1} ${t("common.delete")}`, onclick: () => save(key, null) }, "×"))),
        !i.ok && el("tr.open", el("td", { colSpan: 7 }, el(".ask", el("p.small", why({ why: i.why, kind: "item", read: Object.fromEntries(CELLS.filter((k) => i.cells[k]?.read !== undefined).map((k) => [k, i.cells[k].read])) }).join(" ")), el("button", { type: "button", onclick: () => right(key) }, t("paper.right")))))];
    };
    return el(".scroll", el("table.mid.edit.items", el("thead", el("tr", CELLS.map((k) => el(["qty", "price", "amount"].includes(k) ? "th.num" : "th", t(`field.${k}`))), el("th"))), el("tbody", r.items.map(row), row({ n: next, cells: {}, ok: true }, r.items.length))));
  }
  function bank() {
    const b = p.record.bank, have = BANK.filter((k) => b[k]), rest = BANK.filter((k) => !b[k]), make = (list) => el(".fields", list.map((k) => field(`bank.${k}`, `bank.${k}`, b[k])));
    const r = p.record, seen = r.account === "first" ? el("p.small.muted", t("bank.first")) : r.account === "same" ? el("p.small.good", r.account_date ? t("bank.same", { date: day(r.account_date) }) : "") : null;          // nobody may take silence for a yes
    return el("section.panel", el("h2", t("paper.bank")), have.length > 0 && make(have), seen, el("details", { open: more.bank || r.account === "unread", ontoggle: (e) => { more.bank = e.target.open; } }, el("summary.small", t("paper.more_fields")), make(rest)));
  }
  /** Another account than last time: what to do, step by step, and who confirmed it. */
  function account_changed(f) {
    const said = el("input", { type: "text", maxLength: 160, "data-at": "bank_ok", "aria-label": t("bank.who"), placeholder: t("bank.example") });
    return el("section.panel.stop", el("h2", t("bank.title")), el("p", finding(f)), el("ol", [1, 2, 3, 4].map((n) => el("li", t(`bank.step${n}`)))), f.params.paper && el("p", el("a", { href: `#paper/${f.params.paper}` }, t("paper.other"))),
      el(".row", said, el("button", { type: "button", onclick: act(() => { if (!said.value.trim()) { toast(t("bank.need")); return; } return change({ values: { bank_ok: { value: said.value } } }); }) }, t("bank.confirm"))));
  }
  /** Order, delivery notes and invoice side by side. */
  /** Order, delivery note and invoice side by side. At the top stands how many lines were compared: silence is no "fine". */
  function compared() {
    const m = p.record.match, st = m.state, cur = p.record.fields.currency?.value, n = (v) => v === null || v === undefined ? "–" : num(v, 4), cash = (v) => money(v, cur) || "–";
    const cell = (r, k, v) => el(`td.num${r.wrong.includes(k) ? ".wrong" : ""}`, v), link = (id, text) => el("a", { href: `#paper/${id}` }, text), note = m.notes[0];
    const list = (key, docs) => docs.length > 0 && el("p.small", t(key), " ", docs.map((d, i) => [i > 0 && ", ", link(d.id, d.name)]));
    const top = [];
    if (st) {
      const all = !st.open && st.sum;
      top.push(el("p.lead", t(all ? st.wrong ? "match.differ" : m.order && note ? "match.fit" : m.order ? "match.fit_order" : "match.fit_note" : "match.part", { n: st.lines, done: st.lines - st.open, open: st.open, wrong: st.wrong })));
      if (!all && st.wrong) top.push(el("p", t("match.wrong", { wrong: st.wrong })));
      if (!st.sum) top.push(el("p", t("match.no_sum")));
      if (!m.order) top.push(el("p", t("match.without_order")));
      if (!note) top.push(el("p", t("match.without_note")));
      if (!st.prices) top.push(el("p", t("match.no_prices")));
      if (st.maybe) top.push(el("p.small", t("match.maybe", { n: st.maybe })));
    } else top.push(el("p", m.po ? t("match.nothing", { po: m.po }) : t("match.nothing_no_number")));
    const level = !st ? "warn" : st.wrong ? "bad" : st.open || !st.sum || !m.order || !note || !st.prices ? "warn" : "ok";
    const about = (r) => [r.order_name && !r.open.includes("order_unclear") && el("span.small.muted", link(m.order, t("match.same_order", { name: r.order_name }))), r.note_name && el("span.small.muted", link(note, t("match.same_note", { name: r.note_name }))),
      r.parts && el("span.small.muted", t("match.parts", { n: r.parts })), r.ordered_unit && el("span.small.muted", t("match.unit", { ordered: r.ordered_unit })), r.agreed && el("span.small.muted", link(m.order, t("match.agreed", { text: r.agreed }))),
      ...r.open.map((k) => el("span.small.open", k.startsWith("order") || ["agreed_amount", "currency"].includes(k) ? link(m.order, t(`match.open_${k}`, { name: r.order_name ?? "" })) : k.startsWith("note") ? link(note, t(`match.open_${k}`)) : t(`match.open_${k}`)))].filter(Boolean);
    return el("section.panel", el("h2", t("match.title")), el(`.note.${level}`, { "data-state": level }, top),
      (m.order || note) && el("p.small.muted", m.order && link(m.order, t("type.order")), m.order && note && " · ", m.notes.map((id, i) => [i > 0 && " · ", link(id, t("type.delivery"))])), m.by_goods && el("p.small", t("match.by_goods")),
      list("match.other", m.other), list("match.near", m.near), list("match.left", m.left), m.unread > 0 && (!m.order || !note) && el("p.small", t("match.unread", { n: m.unread })),
      m.rows.length > 0 && el(".scroll", el("table.mid.match", el("thead", el("tr", el("th", t("field.name")), ["ordered", "delivered", "billed", "price_ordered", "price_billed"].map((k) => el("th.num", t(`match.${k}`))))),
        el("tbody", m.rows.flatMap((r) => [el(`tr${about(r).length ? ".with" : ""}`, el(`td${r.wrong.includes("extra") ? ".wrong" : ""}`, r.name || "–"), cell(r, "", n(r.ordered)), cell(r, "", n(r.delivered)), cell(r, r.wrong.includes("delivered") ? "delivered" : "ordered", n(r.billed)), cell(r, "", cash(r.price_ordered)), cell(r, "price", cash(r.price_billed))), about(r).length > 0 && el("tr.about", el("td", { colSpan: 6 }, about(r)))].filter(Boolean))))));
  }
  const answer = el("div"), more = {};
  async function askAI() {
    answer.replaceChildren(el("p.muted", t("ai.reading")));
    for await (const e of lines(`/api/papers/${pid}/find`, {})) {
      if (e.type === "error") answer.replaceChildren(el(".note.warn", t("ai.none", { reason: errorText(e.code, e.params) })));
      if (e.type !== "result") continue;
      const got = Object.entries(e.found);
      answer.replaceChildren(...[got.length ? el("p", { style: "font-weight:700" }, t("ai.found")) : el("p", t(e.asked.length ? "ai.nothing" : "ai.not_needed")), ...got.map(([k, v]) => el(".row.between.hint", el("div", el("span.small.muted", t(`field.${k}`)), el("br"), el("b", shown(k, v.value, p.record.fields.currency?.value)), el("span.small.muted", ` · ${t("ai.line", { text: v.text })}`)), el("button", { type: "button", onclick: () => save(k, v.value, { page: v.page, box: v.box }) }, t("ai.use")))), e.dropped > 0 && el("p.small.muted", t("ai.dropped", { n: num(e.dropped) })), e.model && el("p.small.muted", e.model)].filter(Boolean));
    }
  }
  function account() {
    const f = el("input", { type: "text", list: "accounts", value: p.account, maxLength: 40, "aria-label": t("field.account"), "data-at": "account" }), note = el("span.small.muted");
    f.addEventListener("change", act(async () => { await change({ account: f.value }); }));
    return el(".f", el("span.l", t("field.account")), el(".row", f, el("datalist#accounts", info.accounts.map((a) => el("option", { value: a }))), el("button", { type: "button", onclick: act(async () => { note.textContent = t("ai.reading"); for await (const e of lines(`/api/papers/${pid}/account`, {})) { if (e.type === "error") note.textContent = t("ai.none", { reason: errorText(e.code, e.params) }); if (e.type === "result") { f.value = e.account; await change({ account: e.account }); toast(t(e.by === "vendor" ? "ai.account_vendor" : "ai.account_ai")); } } }) }, t("ai.account")), note));
  }
  let mail = null;
  function letter() {
    if (!p.letter) return mail = null;
    if (mail?.body === p.letter.body) return mail.node;          // what was rewritten in it stays, as long as the figures behind it are the same
    const text = el("textarea", { rows: 15, lang: "en" }, p.letter.body), note = el("div");
    const node = el("details.panel.letter", { open: !!mail?.node.open }, el("summary", el("b", t("mail.title"))), el(".stack", { style: "margin-top:12px" }, el("p.small.muted", t("mail.text")), el("p", el("span.small.muted", t("mail.subject")), el("br"), p.letter.subject), text,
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
  /** Where a person can look the tax number up. */
  const look = () => { const c = info.countries[p.record.fields.country?.value], no = p.record.fields.reg_no?.value; return no && c?.look && el("p.small", { style: "margin-top:8px" }, el("a", { href: c.look, target: "_blank", rel: "noopener" }, t("paper.look_up", { country: countryName(p.record.fields.country.value) }))); };
  function draw() {
    if (down) { behind = true; return; }          // a click that has begun must find its button again
    const r = p.record, active = document.activeElement, stay = hand && [...form.children].find((x) => x.contains(hand)), inside = form.contains(active);
    const place = inside && active.dataset.at, label = inside && active.getAttribute("aria-label"), marked = place && active.type === "text" && [active.selectionStart, active.selectionEnd, active.value.length];
    behind = !!stay;
    picture();
    const parts = {
      state: () => el("section.panel", el(".row.between", el("div", stateTag(p), p.account && el("span.small.muted", ` ${p.account}`)), el("span.small.muted", t(p.done ? "paper.took" : "paper.typed", { min: num(p.typed, 1), sec: num(p.seconds) }))),
        p.done ? el(".row", { style: "margin-top:12px" }, el("button", { type: "button", onclick: act(() => next(async () => { await api(`/api/papers/${pid}/done`, { method: "DELETE" }); return api(`/api/papers/${pid}`); })) }, t("paper.reopen")))
          : el(".row", { style: "margin-top:12px" }, el("button.primary", { type: "button", disabled: p.todo.length > 0, onclick: act(() => next(async () => { await post(`/api/papers/${pid}/done`, { seconds: clock.take() }); toast(t("paper.done_toast")); return api(`/api/papers/${pid}`); })) }, t("paper.finish")), p.todo.length > 0 && el("span.small.muted", t("paper.still", { n: num(p.todo.length) })))),
      bank_changed: () => { const f = r.findings.find((x) => x.code === "bank_changed"); return f && account_changed(f); },
      findings: () => r.findings.some((f) => f.code !== "bank_changed") && el("section.panel", el("h2", t("paper.findings")), r.findings.filter((f) => f.code !== "bank_changed").map((f) => el(`.finding.${f.level}`, el("p", finding(f, r.fields.currency?.value)), f.params.paper && el("a.small", { href: `#paper/${f.params.paper}` }, t("paper.other"))))),
      match: () => r.match && compared(),
      head: () => el("section.panel", el("h2", t("paper.head")), el(".fields", field("type", "type", r.type), HEAD.filter((k) => r.fields[k] || !["due", "po", "recipient"].includes(k) || r.type.value === "invoice").map((k) => field(k, k, r.fields[k]))), look(), el(".row", { style: "margin-top:12px" }, el("button", { type: "button", onclick: act(askAI) }, t("ai.find")), el("span.small.muted", t("paper.point"))), answer),
      taxes: () => el("section.panel", el("h2", t("paper.taxes")), taxes(), r.total_ok && el("p.small.good", t("paper.sums_ok")), el("p.small.muted", { style: "margin-top:8px" }, t("paper.no_advice"))),
      items: () => el("section.panel", el("h2", t("paper.items")), items(), r.items_ok && el("p.small.good", t("paper.items_ok"))),
      bank: () => (["invoice", "proforma", "statement"].includes(r.type.value) || Object.keys(r.bank).length > 0) && bank(),
      account: () => el("section.panel", el(".fields", account())), letter,
      foot: () => el(".row", el("button.quiet", { type: "button", onclick: () => get(`/api/papers/${pid}/file`) }, t("paper.file")), removeButton(p)) };
    const fresh = Object.entries(parts).map(([name, make]) => { if (stay?.dataset.part === name) return stay; const x = make(); if (x) x.dataset.part = name; return x; }).filter(Boolean), n = fresh.indexOf(stay);
    if (stay) {          // everything around it is new, but the field itself never leaves the page: that would end the typing of Japanese or Chinese letters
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

/** Two readings of one day: a person says which. */
const pick = (options) => new Promise((done) => { const box = el("dialog.pick", el("p", t("why.day_or_month")), el(".row", options.map((o) => el("button", { type: "button", onclick: () => { box.returnValue = o; box.close(o); } }, day(o))))); box.addEventListener("close", () => { box.remove(); done(options.includes(box.returnValue) ? box.returnValue : null); }); document.body.append(box); box.showModal(); });

// ---------------------------------------------------------------- handing on
async function outPage() {
  const { papers } = await api("/api/papers"), read = papers.filter((p) => p.state === "read"), months = [...new Set(read.map((p) => (p.date || "").slice(0, 7)).filter(Boolean))].sort().reverse();
  const month = el("select", { "aria-label": t("out.month") }, el("option", { value: "" }, t("out.all")), months.map((m) => el("option", { value: m }, new Intl.DateTimeFormat(locale(), { year: "numeric", month: "long" }).format(new Date(`${m}-01T00:00`))))), state = el("select", { "aria-label": t("out.state") }, el("option", { value: "done" }, t("out.done")), el("option", { value: "all" }, t("out.also_open"))), note = el("p.muted");
  const count = () => read.filter((p) => (!month.value || (p.date || "").startsWith(month.value)) && (state.value === "all" || p.done)).length, cards = el(".files"), programs = el(".files");
  const draw = () => {
    const n = count(); note.textContent = t("out.count", { n: num(n) });
    const card = (k, path, main) => el("div", el("div", el("b", t(`out.${k}`)), el("p.small.muted", t(`out.${k}_text`))), el(main ? "button.primary" : "button", { type: "button", disabled: !n, style: "justify-self:start", onclick: act(async () => { const url = `${path}?month=${month.value}&state=${state.value}&lang=${lang}`; const got = await fetch(url, { method: "GET" }); if (!got.ok) { const e = (await got.json()).error; toast(errorText(e.code, e.params)); return; } get(url); }) }, t("out.get")));
    cards.replaceChildren(card("excel", "/api/export.xlsx", true), card("heads", "/api/export.csv"), card("lines", "/api/export_lines.csv"), card("store", "/api/store.zip"));
    programs.replaceChildren(card("xero", "/api/export/xero.csv"), card("quickbooks", "/api/export/quickbooks.csv"), card("sage50", "/api/export/sage50.csv"));
  };
  month.addEventListener("change", draw); state.addEventListener("change", draw); draw();
  return el(".stack", { style: "gap:18px" }, el("p.lead", { style: "margin:0" }, t("out.lead")), el("section.panel", el(".row", el("label.field", el("span", t("out.month")), month), el("label.field", el("span", t("out.state")), state)), note), el("section.panel", cards), el("section.panel", el("h2", t("out.programs")), el("p.small.muted", { style: "margin-bottom:12px" }, t("out.programs_text")), programs));
}

// ---------------------------------------------------------------- vendors, settings
async function vendorsPage() {
  const all = await api("/api/vendors");
  return el(".stack", { style: "gap:18px" }, el("p.lead", { style: "margin:0" }, t("vendors.lead")), el("section.panel", all.length ? el(".scroll", el("table.mid", el("thead", el("tr", ["name", "reg_no", "account"].map((k) => el("th", t(`field.${k === "name" ? "issuer" : k}`))), el("th", t("vendors.banks")), el("th.num", t("vendors.papers")), el("th", t("vendors.shown")), el("th"))), el("tbody", all.map((v) => el("tr", el("td", v.name), el("td.small", v.reg_no || "–"), el("td", v.account || "–"), el("td.small", v.banks.length ? v.banks.map((b) => el("div", { title: b.said }, `…${b.tail}${b.date ? ` · ${day(b.date)}` : ""}`)) : "–"), el("td.num", num(v.papers)), el("td.small", v.shown.length ? comma(v.shown.map((k) => t(`field.${k}`))) : "–"),
    el("td", el("button.quiet.danger", { type: "button", "aria-label": `${v.name} ${t("vendors.forget")}`, onclick: act(async () => { if (await confirmBox(t("vendors.forget_title"), t("vendors.forget_text", { name: v.name }), t("vendors.forget"))) { await api(`/api/vendors/${encodeURIComponent(v.vkey)}`, { method: "DELETE" }); reload(); } }) }, t("vendors.forget")))))))) : el("p.empty", t("vendors.empty"))));
}
async function settingsExtra() {
  const { papers, own, home } = await api("/api/papers"), has = papers.some((p) => p.sample), names = el("textarea", { rows: 3, placeholder: t("own.example"), "aria-label": t("own.title") }, own.join("\n"));
  const land = el("select", { "aria-label": t("own.home") }, el("option", { value: "" }, t("own.no_home")), Object.keys(info.countries).map((c) => el("option", { value: c, selected: c === home }, countryName(c)))), save = act(async () => { await put("/api/own", { names: names.value.split("\n"), home: land.value }); toast(t("common.saved")); });
  for (const x of [names, land]) x.addEventListener("change", save);
  return [el("section.panel", el("h2", t("own.title")), el("p.small.muted", { style: "margin-bottom:10px" }, t("own.text")), names, el("label.field", { style: "margin-top:14px" }, el("span", t("own.home")), land), el("p.small.muted", { style: "margin-top:6px" }, t("own.home_text"))),
    el("section.panel", el("h2", t("sample.title")), el("p.small.muted", { style: "margin-bottom:10px" }, t("sample.long")), el(".row", has && el("button", { type: "button", onclick: act(async () => { await api("/api/samples", { method: "DELETE" }); reload(); }) }, t("sample.remove")), el("button.quiet", { type: "button", onclick: act(async () => { await post("/api/samples"); toast(t("sample.back")); reload(); }) }, t("sample.reset")))),
    el("section.panel", el("h2", t("reading.title")), el("p.small", t("reading.about")))];
}

addEventListener("error", (e) => report(e.error || e));
startApp({ name: NAME, home: "papers", under: { paper: "papers" }, settings: settingsExtra, menu: [[null, ["papers", "todo", "out", "vendors"]], ["nav.group_tool", ["models", "savings", "audit", "settings"]]],
  pages: (i) => { info = i; return { papers: papersPage, todo: todoPage, paper: paperPage, out: outPage, vendors: vendorsPage }; } });
