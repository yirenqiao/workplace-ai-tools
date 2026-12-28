import { act, api, confirmBox, day, dialog, el, errorText, fill, inTurn, lang, locale, num, poll, report, t, tidy, toast, when, withLinks } from "/ui/core.js";
import { levelTag } from "/ui/ai.js";
import { answerParts, follow, sourceList, usageText } from "/ui/answer.js";
import { bars, columns } from "/ui/charts.js";
import { reload, startApp } from "/ui/shell.js";

let info, people = [];
const talk = [];            // the inquiries of this browser tab, newest last
let typed = "";             // what stands in the field but was not sent yet; it survives another language and another page
const remember = (key, value) => { try { if (value === undefined) return Number(localStorage.getItem(key)) || null; localStorage.setItem(key, value); } catch { /* private mode */ } return value; };
const who = (role) => { const list = people.filter((p) => p.role === role); return (list.find((p) => p.id === remember(`helpdesk.${role}`)) || list[0])?.id ?? null; };
const personSelect = (role, label, changed) => el("label.row.small", { style: "gap:8px" }, el("span", label), el("select", { onchange: (e) => { remember(`helpdesk.${role}`, e.target.value); changed?.(); } },
  people.filter((p) => p.role === role).map((p) => el("option", { value: p.id, selected: p.id === who(role) }, p.dept ? `${p.name} (${p.dept})` : p.name))));
const changed = async (request) => { const result = await request; dispatchEvent(new Event("desk-changed")); return result; };
const post = (path, body = {}) => changed(api(path, { method: "POST", body }));
const put = (path, body) => changed(api(path, { method: "PUT", body }));
const STATE = { asked: "plain", self: "ok", new: "warn", doing: "plain", answered: "ok", closed: "ok" };
const stateTag = (s) => el(`span.tag.${STATE[s]}`, t(`state.${s}`));
const kindTag = (k) => el("span.tag.bad", t(`kind.${k}`));
const sampleNote = () => info.samples && el("p.small.muted", el("span.tag.warn", t("sample.tag")), ` ${t("sample.text")}`);
/** The text of a draft without source numbers, and without the sentences that no source supports. */
const usable = (text, check) => {
  const bare = (x) => x.normalize("NFKC").replace(/\[\d+\]/g, "").replace(/^\s*\d{1,2}[.)]\s/, "").replace(/[\s\u3002\u30fb.-]/g, "");
  const bad = new Set((check?.unsupported || []).map(bare));
  return tidy(text).replace(/\s?\[\d+\]/g, "").split(/(?<=\u3002|\n|[.!?] )/).filter((x) => !bad.has(bare(x))).join("").trim();
};
const lines = (text) => text.split("\n").map((x) => x.trim()).filter(Boolean);

// ---------------------------------------------------------------- an emergency: fixed card, no AI
const pick = (list) => list[lang]?.length ? list[lang] : list.en;
const basedOn = (card) => el("p.small.muted", t("cards.sources"), " ", card.sources.map((s, i) => [i ? ", " : "", el("a", { href: s.url, target: "_blank", rel: "noopener" }, s.name)]));
function alarmCard(kind, card, extra) {
  return el("article.alarm", { role: "alert" },
    el("header", el("h2", t(`kind.${kind}_title`)), el("p", t("alarm.no_ai"))),
    el(".stack",
      el(".phone", el("span", card.contact.name), el("b", card.contact.phone), card.contact.night && el("span", t("alarm.night", { night: card.contact.night }))),
      el(".two", el("div", el("h3", t("alarm.steps")), el("ol", pick(card.steps).map((x) => el("li", x)))), el("div", el("h3", t("alarm.tell")), el("ul", pick(card.tell).map((x) => el("li", x))))),
      extra));
}

// ---------------------------------------------------------------- the person with a problem
function talkCard(item) {
  const card = el("article.a");
  const send = async () => {
    const note = el("textarea", { rows: 3, maxLength: 4000, placeholder: t("ask.note_hint") });
    if (!await dialog(t("ask.send_title"), el(".stack", el("p", t("ask.send_text")), el("label.field", el("span", t("ask.note")), note)), [{ label: t("common.cancel"), value: false }, { label: t("ask.send"), value: true, primary: true }])) return;
    await post(`/api/tickets/${item.id}/send`, { note: note.value });
    item.outcome = "sent"; item.draw();
  };
  item.draw = () => {
    if (item.alarm) {
      const a = item.alarm;
      card.className = "";
      card.replaceChildren(alarmCard(a.kind, a.card, [
        el(".note.ok", el("p", t("alarm.told", { time: when(a.at), id: a.id })), el("p.small", a.by === "ai" ? t("alarm.by_ai") : t("alarm.by_rule", { word: a.word }))),
        el(".row", el("button.primary", { type: "button", disabled: item.called, onclick: act(async () => { await post(`/api/tickets/${a.id}/called`); item.called = true; item.draw(); }) }, t(item.called ? "alarm.called_done" : "alarm.called")),
          !item.called && el("button.quiet", { type: "button", onclick: act(async () => { await post(`/api/tickets/${a.id}/calm`); item.alarm = null; item.state = "running"; item.draw(); await ask(item, { ticket: a.id, calm: true }); }) }, t("alarm.calm")))]));
      return;
    }
    card.className = "a";
    const parts = [];
    if (item.nearest) parts.push(el("p.small", `${t("ask.nearest")} `, el("a", { href: `#manuals/${item.nearest.manual_id}` }, item.nearest.title), item.triage && el("span.muted", ` ${t("ask.category", { name: t(`cat.${item.triage.category}`) })}`)));
    else if (item.triage) parts.push(el("p.small.muted", t("ask.category", { name: t(`cat.${item.triage.category}`) })));
    if (item.nearest && item.state === "running" && !item.text) parts.push(el(".early", el("p.small.muted", t("ask.early")), rendered(item.nearest.body)));
    parts.push(...answerParts(item, card));
    if (item.state === "not_found" && item.sources.length) parts.push(el("p.small", t("ask.maybe"), [...new Map(item.sources.map((x) => [x.manual_id, x.doc]))].map(([id, name]) => [" ", el("a", { href: `#manuals/${id}` }, name)])));
    if (item.sources.length && ["done", "running"].includes(item.state)) parts.push(sourceList(item.sources));
    if (item.state !== "running") parts.push(el(".outcome.stack",
      item.outcome === "sent" ? el(".note.ok", t("ask.sent", { id: item.id }), " ", el("a", { href: "#mine" }, t("ask.sent_link")))
        : item.outcome === "self" ? el(".row.between", el(".note.ok", t("ask.solved_done", { n: num(item.minutes, 1) })), el("button.quiet", { type: "button", onclick: act(async () => { await post(`/api/tickets/${item.id}/solved`, { solved: false }); item.outcome = null; item.draw(); }) }, t("ask.solved_undo")))
          : el(".row", item.state !== "not_found" && item.state !== "failed" && el("button.primary", { type: "button", onclick: act(async () => { const r = await post(`/api/tickets/${item.id}/solved`, { solved: true }); item.minutes = r.minutes; item.outcome = "self"; item.draw(); }) }, t("ask.solved")),
            el(`button${item.state === "not_found" ? ".primary" : ""}`, { type: "button", onclick: act(send) }, t(item.state === "not_found" ? "ask.send" : "ask.not_solved")), el("span.small.muted.num", usageText(item.usage)))));
    const open = card.querySelector(".sources")?.open;
    card.replaceChildren(...parts);
    if (open) card.querySelector(".sources").open = true;
  };
  item.draw();
  return card;
}
/** Sends the text; ``more`` continues a ticket that exists already. */
async function ask(item, more = {}) {
  Object.assign(item, { sources: [], text: "", state: "running", check: null, route: null });
  item.draw();
  try {
    await follow("/api/consult", (confirmed) => ({ text: item.question, asker: item.asker, lang, confirmed, ...more, ...(item.id ? { ticket: item.id } : {}) }), item, item.control?.signal,
      { urgent: (e) => { item.alarm = e; item.state = "alarm"; dispatchEvent(new Event("desk-changed")); }, nearest: (e) => { item.nearest = e; }, triage: (e) => { item.triage = e; } });
  } catch (e) { item.state = "failed"; item.error = e; }
  item.draw();
}
async function askPage() {
  const cards = await api("/api/cards");
  people = await api("/api/people");
  const list = el(".stack", { style: "gap:16px" });
  const input = el("textarea", { rows: 3, maxLength: 4000, placeholder: t("ask.placeholder"), "aria-label": t("ask.placeholder"), required: true, value: typed, oninput: () => { typed = input.value; } });
  const send = el("button.primary", { type: "submit" }, t("ask.ask"));
  const intro = el("section.panel", el("h2", t("ask.intro")), el("p.muted", { style: "margin-bottom:12px" }, t("ask.intro_text")),
    el(".examples", ["1", "2", "3", "4"].map((n) => t(`ask.example_${n}`)).map((x) => el("button", { type: "button", onclick: () => run(x.replace(/\s*[(\uff08].*[)\uff09]$/, "")) }, x))));
  const clear = el("button.quiet", { type: "button", onclick: () => { talk.length = 0; reload(); } }, t("ask.clear"));
  const paint = () => { list.replaceChildren(...(talk.length ? talk.flatMap((i) => [el(".q", i.question), i.card]) : [intro])); clear.hidden = !talk.length; };
  talk.forEach((i) => i.draw());      // the language may have changed since
  async function run(question) {
    const item = { question, asker: who("employee"), sources: [], text: "", state: "running" };
    item.card = talkCard(item); talk.push(item); paint();
    send.disabled = true;
    await ask(item);
    send.disabled = false;
  }
  const form = el("form.composer", { onsubmit: (e) => { e.preventDefault(); const q = input.value.trim(); if (q && !send.disabled) { typed = input.value = ""; run(q); } } },
    input, el(".row.between", personSelect("employee", t("ask.person")), el(".row", clear, send)));
  input.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); } });
  paint();
  return el(".talk", list, form, el(".note.bad", el("b", t("alarm.always")), ` ${cards.lost.contact.name} `, el("b", { style: "white-space:nowrap" }, cards.lost.contact.phone), cards.lost.contact.night && ` / ${t("alarm.night", { night: cards.lost.contact.night })}`, el("br"), el("b", t("alarm.danger")), " ", el("b", cards.danger.contact.phone)), sampleNote());
}

async function minePage() {
  people = await api("/api/people");
  const rows = await api(`/api/tickets?view=all&asker=${who("employee")}`);
  return el(".stack", { style: "gap:16px;max-width:860px" }, el(".row.between", el("p.lead", { style: "margin:0" }, t("mine.lead")), personSelect("employee", t("ask.person"), reload)),
    rows.length ? rows.map((x) => el("article.panel", { style: "margin:0" }, el(".row.between", el(".row", stateTag(x.status), x.urgent && kindTag(x.urgent), el("span.small.muted", `#${x.id} · ${when(x.created)}`)), x.staff_name && el("span.small.muted", t("mine.staff", { name: x.staff_name }))),
      el("p.words", { style: "margin-top:8px" }, x.text), x.note && el("p.small.muted", x.note),
      x.answer && el(".note.ok", { style: "margin-top:10px" }, el("p.words", x.answer)),
      x.status === "answered" && el(".row", { style: "margin-top:12px" }, el("button.primary", { type: "button", onclick: act(async () => { await put(`/api/tickets/${x.id}`, { version: x.version, who: x.asker, status: "closed" }); reload(); }) }, t("mine.close")),
        el("button", { type: "button", onclick: act(async () => { await put(`/api/tickets/${x.id}`, { version: x.version, who: x.asker, status: "doing" }); toast(t("mine.reopened")); reload(); }) }, t("mine.reopen"))))) : el("p.empty", t("mine.empty")));
}

// ---------------------------------------------------------------- the staff
let view = "open", words = "";
async function inboxPage(id) {
  people = await api("/api/people");
  if (id) return ticketPage(Number(id));
  const box = el("div");
  let { rev } = await api("/api/pulse");        // before the first list, so that nothing in between is missed
  const draw = async () => {
    const rows = await api(`/api/tickets?view=${view}&q=${encodeURIComponent(words)}`);
    tabs.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.view === view)));
    box.replaceChildren(rows.length ? el(".scroll", el("table.mid", el("thead", el("tr", ["no", "text", "asker", "category", "state", "staff", "created"].map((k) => el("th", t(`inbox.${k}`))))),
      el("tbody", rows.map((x) => el(`tr${x.urgent && ["new", "doing"].includes(x.status) ? ".hot" : ""}`, el("td.num", `#${x.id}`), el("td.wide", x.urgent && [kindTag(x.urgent), " "], el("a", { href: `#inbox/${x.id}` }, x.text.length > 70 ? `${x.text.slice(0, 70)}…` : x.text)),
        el("td", x.asker_name || t("inbox.outside")), el("td", t(`cat.${x.category}`)), el("td", stateTag(x.status)), el("td", x.staff_name || "–"), el("td.date", when(x.created)))))))
      : el("p.empty", t(words ? "inbox.none" : "inbox.empty")));
  };
  const tabs = el(".tabs", { role: "group", "aria-label": t("inbox.view") }, ["open", "answered", "self", "all"].map((v) => el("button", { type: "button", "data-view": v, onclick: act(async () => { view = v; await draw(); }) }, t(`inbox.view_${v}`))));
  const search = el("input", { type: "text", value: words, placeholder: t("inbox.search"), "aria-label": t("inbox.search"), oninput: () => { words = search.value.trim(); draw().catch(report); } });
  await draw();
  poll(box, 3000, async () => { const p = await api("/api/pulse"); if (p.rev !== rev) { rev = p.rev; await draw(); } });
  return el(".stack", { style: "gap:16px" }, el(".row.between", el("p.lead", { style: "margin:0" }, t("inbox.lead")), personSelect("staff", t("inbox.me"))),
    el("section.panel", el(".row.between", { style: "margin-bottom:12px" }, tabs, el(".row", search, el("a.small", { href: `/api/tickets.csv?lang=${lang}`, download: "tickets.csv" }, t("inbox.csv")))), box), sampleNote());
}

async function ticketPage(id) {
  let x = await api(`/api/tickets/${id}`), usedDraft = false;
  const isOpen = () => ["new", "doing"].includes(x.status);
  // Every change names the version that it was made on, so they go one after the other. The answer stays in its field meanwhile, also when it is only half written.
  const next = inTurn(() => draw()), change = (body) => next(async () => { await put(`/api/tickets/${id}`, { version: x.version, who: who("staff"), ...body }); x = await api(`/api/tickets/${id}`); });
  const area = el("textarea", { rows: 6, maxLength: 20000, "aria-label": t("ticket.answer"), placeholder: t(x.urgent ? "ticket.record_hint" : "ticket.answer_hint") });
  const draftBox = el("div");
  const draft = act(async () => {
    const item = { sources: [], text: "", state: "running" };
    const card = el("article.a", { style: "margin-bottom:12px" });
    item.draw = () => card.replaceChildren(el("h3", t("ticket.draft")), ...answerParts(item, card), item.sources.length ? sourceList(item.sources) : "",
      item.check?.unsupported?.length ? el("p.small.muted", t("ticket.left_out")) : "",
      item.state === "done" ? el(".row", el("button", { type: "button", onclick: () => { area.value = usable(item.text, item.check); usedDraft = true; area.focus(); } }, t("ticket.use_draft")), el("span.small.muted.num", usageText(item.usage))) : "");
    draftBox.replaceChildren(card);
    item.draw();
    try { await follow(`/api/tickets/${id}/reply`, (confirmed) => ({ confirmed }), item, null); } catch (e) { item.state = "failed"; item.error = e; }
    item.draw();
  });
  const send = el("button.primary", { type: "button", onclick: act(async () => {
    const first = isOpen(), staff = who("staff");
    area.value = area.value.trim();
    await change({ staff, answer: area.value, from_draft: usedDraft, ...(first ? { status: "answered" } : {}) });
    usedDraft = false; toast(t(first ? "ticket.sent" : "common.saved"));
  }) });
  const category = el("select", { onchange: act(() => change({ category: category.value })) }, [...info.categories, ...(x.category === "security" ? ["security"] : [])].map((c) => el("option", { value: c }, t(`cat.${c}`))));
  const tags = el(".row"), by = el("span.small.muted"), take = el(`button${x.urgent ? ".primary" : ""}`, { type: "button", onclick: act(() => change({ status: "doing", staff: who("staff") })) }, t("ticket.take"));
  const suggest = el("button", { type: "button", onclick: draft }, t("ticket.make_draft")), manual = el("section.panel"), history = el("ul.history");
  const makeManual = act(async () => { const m = await makeDraft([id]); if (m) location.hash = `#manuals/${m.id}`; });
  const past = (h) => el(".source", el(".row", { style: "gap:8px" }, el("b", el("a", { href: `#inbox/${h.ticket_id}` }, `#${h.ticket_id}`)), el("span.small.muted", `${h.staff || ""} ${when(h.created)}`)), el("p.small.muted", h.heading), el("p", h.text));
  function draw() {
    const open = isOpen();
    tags.replaceChildren(el("h2", `#${x.id}`), stateTag(x.status), ...(x.urgent ? [kindTag(x.urgent)] : []));
    by.textContent = x.staff_name ? t("mine.staff", { name: x.staff_name }) : t("ticket.nobody");
    take.hidden = x.status !== "new"; suggest.hidden = x.urgent || !open;
    fill(category, x.category); fill(area, x.answer);
    send.textContent = t(open ? (x.urgent ? "ticket.finish" : "ticket.send") : "ticket.correct");
    if (!open) draftBox.replaceChildren();
    manual.hidden = open || x.urgent || !x.answer || x.status === "asked";
    manual.replaceChildren(el("h2", t("ticket.manual_title")), ...(x.manual_id ? [el("p", t("ticket.manual_done"), " ", el("a", { href: `#manuals/${x.manual_id}` }, x.manual_title))]
      : [el("p.muted", { style: "margin-bottom:10px" }, t("ticket.manual_text")), el("button.primary", { type: "button", onclick: makeManual }, t("ticket.make_manual"))]));
    history.replaceChildren(...x.events.map((e) => el("li.small", el("span.muted", when(e.ts)), el("span", eventText(e)))));
  }
  draw();
  return el(".stack", { style: "gap:16px" }, el(".row.between", el("a", { href: "#inbox" }, t("ticket.back")), personSelect("staff", t("inbox.me"))),
    el(".desk", el(".stack", { style: "gap:16px" },
      el("section.panel", el(".row.between", { style: "margin-bottom:10px" }, tags, el("span.small.muted", `${x.asker_name || t("inbox.outside")}${x.asker_dept ? ` (${x.asker_dept})` : ""} · ${when(x.created)}`)),
        el("p.words", x.text), x.note && el(".note", { style: "margin-top:10px" }, el("p.small.muted", t("ask.note")), el("p.words", x.note)),
        el(".row", { style: "margin-top:14px" }, el("label.row.small", { style: "gap:8px" }, t("inbox.category"), category), by, take)),
      el("section.panel", el("h2", t(x.urgent ? "ticket.record" : "ticket.answer")),
        x.urgent && el(".note.warn", { style: "margin-bottom:12px" }, t("ticket.urgent_no_ai")),
        draftBox, area, el(".row", { style: "margin-top:12px" }, send, suggest)),
      manual),
    el(".stack", { style: "gap:16px" },
      x.card && el("section.panel", el("h2", t("alarm.shown")), el("h3", t("alarm.steps")), el("ol.small", pick(x.card.steps).map((s) => el("li", s))), el("h3", { style: "margin-top:10px" }, t("alarm.ask")), el("ul.small", pick(x.card.tell).map((s) => el("li", s))), el("h3", { style: "margin-top:10px" }, t("alarm.after")), el("ul.small", pick(x.card.after).map((s) => el("li", withLinks(s)))), el("div", { style: "margin-top:10px" }, basedOn(x.card))),
      !x.urgent && el("section.panel", el("h2", t("ticket.past")), x.similar.length ? x.similar.map(past) : el("p.muted.small", t("ticket.past_none"))),
      !x.urgent && el("section.panel", el("h2", t("ticket.near")), x.near.length ? x.near.map((h) => el(".source", el("b", el("a", { href: `#manuals/${h.manual_id}` }, h.doc)), h.heading && el("span.muted.small", ` ${h.heading}`), el("p.small", h.text))) : el("p.muted.small", t("ticket.near_none"))),
      el("section.panel", el("h2", t("ticket.history")), history,
        el("button.quiet.danger", { type: "button", style: "margin-top:10px", onclick: act(async () => { if (await confirmBox(t("ticket.delete_title"), t("ticket.delete_text"), t("common.delete"))) { await api(`/api/tickets/${id}`, { method: "DELETE" }); location.hash = "#inbox"; } }) }, t("ticket.delete"))))));
}
const eventText = (e) => {
  const detail = e.what === "category" ? t(`cat.${e.detail}`) : e.what === "urgent" ? (e.detail ? t(`kind.${e.detail}`) : "–") : e.what === "staff" ? people.find((p) => String(p.id) === e.detail)?.name ?? "" : e.detail;
  return `${e.name ? `${e.name}${t("common.colon")}` : ""}${t(`event.${e.what}`, { detail })}`;
};

// ---------------------------------------------------------------- manuals
/** Answer(s) -> draft. The model works for a while on a slow PC, so a dialog says what is going on. */
async function makeDraft(tickets) {
  const wait = el("dialog", { "aria-label": t("draft.making") }, el(".stack", el("h2", t("draft.making")), el("progress"), el("p.small.muted", t("draft.making_text"))));
  wait.addEventListener("cancel", (e) => e.preventDefault());
  document.body.append(wait); wait.showModal();
  try { return await post("/api/manuals/draft", { tickets }); } finally { wait.close(); wait.remove(); }
}
/** The few Markdown signs that manuals use. Everything is inserted as text. */
function rendered(body) {
  const out = [];
  let list = null;
  for (const line of body.split("\n")) {
    const head = line.match(/^#{1,3}\s+(.+)/), step = line.match(/^\s*\d{1,2}[.)\uff0e]\s*(.+)/), dot = line.match(/^\s*[-\u30fb*]\s+(.+)/);
    const kind = step ? "ol" : dot ? "ul" : null;
    if (kind) { if (list?.tagName !== kind.toUpperCase()) out.push(list = el(kind)); list.append(el("li", (step || dot)[1])); continue; }
    list = null;
    if (head) out.push(el("h2", head[1])); else if (line.trim()) out.push(el("p", line));
  }
  return el(".manual", out);
}
async function manualsPage(id) {
  if (id) return manualPage(Number(id));
  const rows = await api("/api/manuals");
  const file = el("input", { type: "file", multiple: true, accept: ".md,.txt,.pdf,.docx,.xlsx,.csv", hidden: true });
  file.addEventListener("change", act(async () => {
    let ok = 0;
    for (const f of file.files) {
      try { const form = new FormData(); form.append("file", f); await api("/api/manuals/file", { method: "POST", form }); ok += 1; } catch (e) { toast(`${f.name}${t("common.colon")}${errorText(e.code, e.params)}`); await new Promise((r) => setTimeout(r, 1500)); }
    }
    if (ok) toast(t("manuals.added", { n: ok }));
    reload();
  }));
  return el(".stack", { style: "gap:16px" }, el("p.lead", { style: "margin:0" }, t("manuals.lead")),
    el("section.panel", el(".row.between", { style: "margin-bottom:12px" }, el("h2", t("manuals.list", { n: rows.length })), el(".row", file, el("button", { type: "button", onclick: () => file.click() }, t("manuals.import")),
      el("button", { type: "button", onclick: () => { location.hash = "#manuals/new"; } }, t("manuals.write")), el("a.small", { href: "/api/manuals.zip", download: "manuals.zip" }, t("manuals.zip")))),
    rows.length ? el(".scroll", el("table.mid", el("thead", el("tr", ["title", "solved", "failed", "level", "reviewed"].map((k) => el(`th${["solved", "failed"].includes(k) ? ".num" : ""}`, t(`manuals.${k}`))))),
      el("tbody", rows.map((m) => el("tr", el("td.wide", m.state === "draft" && [el("span.tag.warn", t("manuals.draft")), " "], el("a", { href: `#manuals/${m.id}` }, m.title)), el("td.num", m.state === "draft" ? "–" : num(m.solved)), el("td.num", m.state === "draft" ? "–" : num(m.failed)), el("td", levelTag(m.level)), el("td.date", day(m.reviewed.slice(0, 10)))))))) : el("p.empty", t("manuals.empty"))), sampleNote());
}
let trial = null;       // result of the test search right after publishing
async function manualPage(id) {
  const isNew = Number.isNaN(id);
  const m = isNew ? { title: "", body: t("manuals.template"), state: "new", version: 0, info: {}, made_from: [], revisions: [], level: "internal" } : await api(`/api/manuals/${id}`);
  const title = el("input.wide", { type: "text", value: m.title, maxLength: 120 });
  const body = el("textarea", { rows: 16, maxLength: 200000 });
  body.value = m.body;
  const editor = (buttons) => el("section.panel", el(".stack", el("label.field", el("span", t("manuals.title")), title), el("label.field", el("span", t("manuals.body")), el("span.small.muted", { style: "font-weight:400" }, t("manuals.body_hint")), body), el(".row", buttons)));
  const back = el("a", { href: "#manuals" }, t("manuals.back"));
  const remove = (label) => el("button.quiet.danger", { type: "button", onclick: act(async () => { if (await confirmBox(t("manuals.delete_title"), t("manuals.delete_text", { name: m.title }), label)) { await api(`/api/manuals/${id}`, { method: "DELETE" }); location.hash = "#manuals"; } }) }, label);
  if (isNew) return el(".stack", { style: "gap:16px;max-width:860px" }, back, editor(el("button.primary", { type: "button", onclick: act(async () => { const r = await post("/api/manuals", { title: title.value, body: body.value }); location.hash = `#manuals/${r.id}`; }) }, t("manuals.publish"))));

  if (m.state === "draft") {
    const i = m.info;
    const publish = (merge) => act(async () => { const r = await post(`/api/manuals/${id}/publish`, { title: title.value, body: body.value, version: m.version, merge_into: merge }); trial = r; if (r.id === id) reload(); else location.hash = `#manuals/${r.id}`; });
    return el(".stack", { style: "gap:16px" }, back, el("p.lead", { style: "margin:0" }, t("draft.lead")),
      el(".desk", el(".stack", { style: "gap:16px" },
        el(`.note.${i.doubtful?.length || i.unknown_numbers?.length ? "warn" : "ok"}`, i.ai ? el("p", t("draft.made_by", { model: i.model })) : el("p", t("draft.made_plain"), i.reason ? ` ${errorText(i.reason.code, i.reason.params)}` : ""),
          i.ai && !i.doubtful.length && !i.unknown_numbers.length && el("p", t("draft.clean")),
          i.doubtful?.length > 0 && [el("p", el("b", t("draft.doubtful"))), el("ul", i.doubtful.map((x) => el("li", x)))],
          i.unknown_numbers?.length > 0 && el("p", t("draft.numbers", { numbers: i.unknown_numbers.map((u) => u.number).join(t("common.comma")) })),
          i.masked > 0 && el("p.small", t("draft.masked", { n: i.masked }))),
        editor([el("button.primary", { type: "button", onclick: publish(null) }, t("draft.publish")), i.near && el("button", { type: "button", onclick: publish(i.near.id) }, t("draft.merge", { name: i.near.title })), remove(t("draft.discard"))]),
        i.near && el("p.small.muted", t("draft.near", { name: i.near.title }))),
      el("section.panel", el("h2", t("draft.source", { n: i.source?.length ?? 0 })), el("p.small.muted", { style: "margin-bottom:10px" }, t("draft.source_text")), (i.source || []).map((s) => el(".source", el("p.small.muted", el("a", { href: `#inbox/${s.id}` }, `#${s.id}`), ` ${s.text}`), el("p", s.answer))))));
  }
  const result = trial?.id === id ? trial : null;
  trial = null;
  const page = el(".stack", { style: "gap:16px;max-width:860px" });
  const show = () => page.replaceChildren(el(".row.between", back, el(".row", el("button", { type: "button", onclick: edit }, t("manuals.edit")), remove(t("common.delete")))),
    result && el(".note.ok", el("p", el("b", t("draft.published"))), result.trial.asked > 0 && el("p", t("draft.trial", { asked: result.trial.asked, found: result.trial.found })), el("p.small", t("ask.useful_on", { n: num(result.minutes, 1) }))),
    el("section.panel", el("h1", { style: "margin-bottom:14px" }, m.title), rendered(m.body)),
    el("section.panel", el(".row", el("label.row.small", { style: "gap:8px" }, t("manuals.level"), el("select", { onchange: act(async (e) => { await put(`/api/manuals/${id}`, { title: m.title, body: m.body, version: m.version, level: e.target.value }); toast(t("common.saved")); reload(); }) }, ["public", "internal", "confidential"].map((l) => el("option", { value: l, selected: l === m.level }, t(`level.${l}`))))),
      el("button", { type: "button", onclick: act(async () => { await put(`/api/manuals/${id}`, { title: m.title, body: m.body, version: m.version }); toast(t("manuals.reviewed_now")); reload(); }) }, t("manuals.review")), el("span.small.muted", `${t("manuals.reviewed")}: ${day(m.reviewed.slice(0, 10))}`)),
    m.made_from.length > 0 && el("p.small.muted", { style: "margin-top:10px" }, t("manuals.made_from"), " ", m.made_from.map((n) => [el("a", { href: `#inbox/${n}` }, `#${n}`), " "])),
    m.revisions.length > 0 && el("details", { style: "margin-top:10px" }, el("summary", t("manuals.revisions", { n: m.revisions.length })), m.revisions.map((r) => el(".row.between.small", el("span", `${when(r.ts)} · ${r.title}`), el("button.quiet", { type: "button", onclick: act(async () => { await post(`/api/manuals/${id}/restore/${r.id}`); toast(t("common.saved")); reload(); }) }, t("manuals.restore")))))));
  const edit = () => page.replaceChildren(back, editor([el("button.primary", { type: "button", onclick: act(async () => { await put(`/api/manuals/${id}`, { title: title.value, body: body.value, version: m.version }); toast(t("common.saved")); reload(); }) }, t("common.save")), el("button", { type: "button", onclick: show }, t("common.cancel"))]));
  show();
  return page;
}

// ---------------------------------------------------------------- fewer inquiries
async function insightPage() {
  const r = await api("/api/insight");
  const short = (iso) => new Intl.DateTimeFormat(locale(), { month: "numeric", day: "numeric" }).format(new Date(`${iso}T00:00`));
  const rate = (weeks) => { const s = weeks.reduce((a, w) => a + w.self, 0), all = s + weeks.reduce((a, w) => a + w.staff, 0); return all ? s / all * 100 : null; };
  const early = rate(r.weeks.slice(0, 4)), late = rate(r.weeks.slice(-4)), top = r.staff[0];
  const pct = (x) => x === null ? "–" : `${num(x)}%`;
  return el(".stack", { style: "gap:16px" }, el("p.lead", { style: "margin:0" }, t("insight.lead")),
    el("section.panel", el(".row.between", el("h2", t("insight.trend")), info.samples && el("span.tag.warn", t("sample.tag"))),
      el(".row", { style: "gap:40px;margin:6px 0 18px;align-items:flex-end" }, el("div", el("p.small.muted", t("insight.early")), el("p.big", pct(early))), el("div", el("p.small.muted", t("insight.late")), el("p.big", pct(late)))),
      columns({ rows: r.weeks.map((w) => ({ label: short(w.start), values: [w.self, w.staff] })), series: [t("insight.self"), t("insight.staff")], label: t("insight.trend_note") })),
    el("section.panel", el("h2", t("insight.repeated")), el("p.small.muted", { style: "margin-bottom:12px" }, t("insight.repeated_text")),
      r.repeated.length ? el(".scroll", el("table.mid", el("thead", el("tr", el("th", t("insight.question")), el("th.num", t("insight.count")), el("th.num", t("insight.minutes")), el("th", t("insight.action")))),
        el("tbody", r.repeated.map((g) => el("tr", el("td.wide", el("details", el("summary", { style: "color:inherit" }, g.question), el("ul.small", g.tickets.map((x) => el("li", el("a", { href: `#inbox/${x.id}` }, `#${x.id}`), ` ${x.text}`))))), el("td.num", num(g.count)), el("td.num", num(g.minutes)),
          el("td", el("button.primary", { type: "button", onclick: act(async () => { const m = await makeDraft(g.tickets.map((x) => x.id)); if (m) location.hash = `#manuals/${m.id}`; }) }, t("ticket.make_manual"))))))) ) : el("p.empty", t("insight.repeated_none"))),
    el(".two", el("section.panel", el("h2", t("insight.load")), r.staff.length ? [bars(r.staff.map((s) => ({ label: s.name, value: s.count, text: t("insight.load_row", { n: num(s.count), share: num(s.share) }) })), t("insight.load")),
      top.share >= 60 && el(".note.warn.small", { style: "margin-top:14px" }, t("insight.load_warn", { name: top.name, share: num(top.share) }))] : el("p.muted", t("insight.load_none"))),
    el("section.panel", el("h2", t("insight.review")), r.review.length ? el("ul", r.review.map((m) => el("li", el("a", { href: `#manuals/${m.id}` }, m.title), el("span.small.muted", ` ${m.old ? t("insight.review_old") : t("insight.review_failed", { n: num(m.failed) })}`)))) : el("p.muted", t("insight.review_none")))));
}

// ---------------------------------------------------------------- emergency contacts
async function cardsPage() {
  const cards = await api("/api/cards");
  const edit = (kind, c) => act(async () => {
    const field = (label, value, rows) => { const i = rows ? el("textarea", { rows }) : el("input.wide", { type: "text" }); i.value = value; return [i, el("label.field", el("span", label), i)]; };
    const [name, a] = field(t("cards.name"), c.contact.name), [phone, b] = field(t("cards.phone"), c.contact.phone), [night, n] = field(t("cards.night"), c.contact.night || "");
    const [steps, s] = field(t("cards.steps"), pick(c.steps).join("\n"), 5), [tell, l] = field(t("cards.tell"), pick(c.tell).join("\n"), 4), [after, f] = field(t("cards.after"), pick(c.after).join("\n"), 5), [extra, w] = field(t("cards.words"), c.words.join("\n"), 3);
    if (!await dialog(t(`kind.${kind}`), el(".stack", a, b, n, s, l, f, w, el("p.small.muted", t("cards.edit_note"))), [{ label: t("common.cancel"), value: false }, { label: t("common.save"), value: true, primary: true }])) return;
    await put(`/api/cards/${kind}`, { contact: { name: name.value.trim(), phone: phone.value.trim(), night: night.value.trim() }, steps: { ...c.steps, [lang]: lines(steps.value) }, tell: { ...c.tell, [lang]: lines(tell.value) }, after: { ...c.after, [lang]: lines(after.value) }, words: lines(extra.value) });
    toast(t("common.saved")); reload();
  });
  return el(".stack", { style: "gap:16px" }, el("p.lead", { style: "margin:0" }, t("cards.lead")),
    Object.entries(cards).map(([kind, c]) => el("section.panel", { style: "margin:0" }, el(".row.between", el("h2", t(`kind.${kind}`)), el("button", { type: "button", onclick: edit(kind, c) }, t("cards.edit"))),
      el("p", { style: "margin:6px 0" }, el("b", `${c.contact.name}: ${c.contact.phone}`), c.contact.night && el("span.muted", ` · ${t("alarm.night", { night: c.contact.night })}`)), el("ol.small", pick(c.steps).map((x) => el("li", x))), basedOn(c))), el("p.small.muted", withLinks(t("cards.licence"))));
}

// ---------------------------------------------------------------- frame
/** Stays above every page until somebody has taken the emergency. */
function siren() {
  const box = el("div");
  const check = async () => {
    const p = await api("/api/pulse");
    const key = p.urgent.map((u) => u.id).join();
    if (key === box.dataset.key) return;
    box.dataset.key = key;
    box.replaceChildren(...(p.urgent.length ? [el(".siren", { role: "alert" }, el("span", el("b", t("siren.text", { n: p.urgent.length })), ` · ${t(`kind.${p.urgent[0].urgent}`)}${t("common.colon")}${p.urgent[0].text.slice(0, 40)}`), el("a", { href: `#inbox/${p.urgent[0].id}` }, t("siren.open")))] : []));
  };
  const now = () => { if (box.isConnected) check().catch(() => {}); else removeEventListener("desk-changed", now); };
  addEventListener("desk-changed", now);
  check().catch(() => {}); poll(box, 3000, check);
  return box;
}
async function settingsExtra() {
  people = await api("/api/people");
  const name = el("input", { type: "text", maxLength: 60 }), dept = el("input", { type: "text", maxLength: 60 }), role = el("select", ["employee", "staff"].map((r) => el("option", { value: r }, t(`people.${r}`)))), all = el("p"), draw = () => { all.textContent = people.map((p) => p.name).join(t("common.comma")); };
  const add = async () => {          // the rest of this page stays: other settings on it may not be saved yet
    const typed = [name, dept].map((f) => [f, f.value]);
    await post("/api/people", { name: name.value, dept: dept.value, role: role.value });
    for (const [f, v] of typed) if (f.value === v) f.value = "";
    people = await api("/api/people"); draw(); toast(t("common.saved"));
  };
  draw();
  return el(".stack", { style: "gap:16px" },
    el("section.panel", el("h2", t("people.title")), el("p.small.muted", { style: "margin-bottom:10px" }, t("people.text")), all,
      el(".row", { style: "margin-top:12px;align-items:flex-end" }, el("label.field", el("span", t("people.name")), name), el("label.field", el("span", t("people.dept")), dept), el("label.field", el("span", t("people.role")), role),
        el("button", { type: "button", onclick: act(add) }, t("people.add")))),
    el("section.panel", el("h2", t("sample.title")), el("p.small.muted", { style: "margin-bottom:10px" }, t("sample.long")), el(".row",
      info.samples && el("button", { type: "button", onclick: act(async () => { if (await confirmBox(t("sample.remove_title"), t("sample.remove_text"), t("sample.remove"))) { await api("/api/samples", { method: "DELETE" }); info.samples = false; talk.length = 0; toast(t("common.saved")); reload(); } }) }, t("sample.remove")),
      el("button.quiet", { type: "button", onclick: act(async () => { await post("/api/samples"); info.samples = true; toast(t("common.saved")); reload(); }) }, t("sample.restore")),
      el("button.quiet.danger", { type: "button", onclick: act(async () => { if (await confirmBox(t("sample.reset_title"), t("sample.reset_text"), t("sample.reset"))) { await post("/api/samples?reset=true"); info.samples = true; talk.length = 0; toast(t("common.saved")); reload(); } }) }, t("sample.reset")))));
}

startApp({ name: "HelpDesk AI", home: "ask", banner: siren, settings: settingsExtra,
  menu: [["menu.employee", ["ask", "mine"]], ["menu.staff", ["inbox", "manuals", "insight", "cards"]], ["menu.ai", ["models", "savings", "audit", "settings"]]],
  pages: (i) => { info = i; return { ask: askPage, mine: minePage, inbox: inboxPage, manuals: manualsPage, insight: insightPage, cards: cardsPage }; } });
