// An AI answer with its sources and the result of the check by code. Shared by every app that answers from texts.
import { act, api, el, errorText, lines, num, t, tidy, when } from "./core.js";
import { confirmSend, levelTag, reasonText } from "./ai.js";

/** Text with source numbers as buttons; numbers that are in no source are marked. */
export function answerBody(text, unknown = [], onCite) {
  const nodes = [];
  const bad = unknown.map((u) => u.number.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const pattern = new RegExp(`(\\[\\d{1,2}\\]${bad.length ? `|(?<![\\d,.])(?:${bad.join("|")})(?![\\d])` : ""})`, "g");
  for (const part of tidy(text).split(pattern)) {
    const cite = part.match(/^\[(\d{1,2})\]$/);
    if (cite) nodes.push(el("button.cite", { type: "button", onclick: () => onCite?.(Number(cite[1])), "aria-label": t("ask.show_source", { n: cite[1] }) }, cite[1]));
    else if (bad.length && unknown.some((u) => u.number === part)) nodes.push(el("mark.bad", { title: t("ask.number_unknown") }, part));
    else nodes.push(part);
  }
  return nodes;
}
export function routeLine(r) {
  return el(".route", el(`span.tag.${r.destination === "external" ? "warn" : r.destination === "local" ? "ok" : "plain"}`, t(`place.${r.destination}`)),
    r.model ? el("span", r.model) : null, el("span.small.muted", t("ask.level")), levelTag(r.level),
    el("details", el("summary", t("ask.why")), el(".stack", { style: "gap:4px;padding-top:4px" }, el("p", t(`why.${r.why}`)), el("ul", r.reasons.map((x) => el("li", reasonText(x)))))),
    r.memory && el(".note", { style: "flex:1 1 100%" }, el("p", t("ask.memory", { when: when(r.memory.asked_at), question: r.memory.question })), el("button", { type: "button", style: "margin-top:6px", onclick: act(r.memory.redo) }, t("ask.memory_again"))));
}
export function sourceList(sources) {
  return el("details.sources", { open: false }, el("summary", t("ask.sources", { n: sources.length })), sources.map((s) =>
    el(".source", { "data-n": s.n }, el(".row", { style: "gap:8px" }, el("b", `[${s.n}] ${s.doc}`), s.heading ? el("span.muted", s.heading) : null, levelTag(s.level)), el("p", s.text))));
}
/** Opens and marks one source inside a card. */
export function openSource(card, n) {
  card.querySelectorAll(".source").forEach((s) => s.classList.toggle("on", Number(s.dataset.n) === n));
  const target = card.querySelector(`.source[data-n="${n}"]`);
  if (target) { target.parentElement.open = true; target.scrollIntoView({ block: "nearest", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" }); }
}

/** The parts of an answer card, from the state that ``follow`` keeps. */
export function answerParts(item, card) {
  const parts = [];
  const cite = (n) => openSource(card, n);
  if (item.route) parts.push(routeLine(item.route));
  if (item.fallback) parts.push(el(".note.warn", t("ask.fallback", { reason: errorText(item.fallback.code, item.fallback.params), model: item.fallback.model })));
  if (item.state === "not_found") parts.push(el(".body", t("ask.not_found")), el("p.small.muted", t(item.dropped ? "ask.dropped" : "ask.not_found_help")));
  else if (item.state === "no_ai") {
    parts.push(el(".note.warn", el("p", errorText(item.error.code, item.error.params)), el("p.small", t("ask.no_ai_help"))));
    for (const s of item.sources.slice(0, 2)) parts.push(el(".source", el("b", s.doc), s.heading ? el("span.muted", ` ${s.heading}`) : null, el("p", s.text)));
  } else if (item.state === "failed") parts.push(el(".note.bad", errorText(item.error.code, item.error.params)));
  else parts.push(el(`.body${item.state === "running" ? ".cursor" : ""}`, item.text ? answerBody(item.text, item.check?.unknown_numbers, cite) : el("span.muted", t(item.route ? "ask.reading" : "ask.searching"))));
  if (item.check) parts.push(checkNote(item.check));
  if (item.stopped) parts.push(el(".note.warn.small", t("ask.stopped")));
  return parts;
}
export function checkNote(c) {
  if (c.ok) return el(".note.ok.small", t("ask.check_ok", { cites: c.citations.length, numbers: c.checked_numbers }));
  return el(".note.bad.small", [
    !!c.unknown_numbers.length && el("p", t("ask.check_numbers", { numbers: c.unknown_numbers.map((u) => u.number).join(t("common.comma")) })),
    !!c.invalid_citations.length && el("p", t("ask.check_invalid", { n: c.invalid_citations.join(t("common.comma")) })),
    !!c.unsupported?.length && [el("p", t("ask.check_unsupported")), el("ul", c.unsupported.map((x) => el("li", x)))],
    !c.citations.length && el("p", t("ask.check_no_source"))]);
}
export const usageText = (u) => u ? t("ask.time", { s: num(u.seconds ?? 0, 1), tps: u.tps ? num(u.tps, 1) : "–" }) : "";

/** Runs a question and keeps ``item`` up to date; item.draw() is called after every event.
    ``body(confirmed)`` is the request; ``extra`` handles the events that only this app has. */
export async function follow(path, body, item, signal, extra = {}, confirmed = false) {
  let again = false;
  for await (const e of lines(path, body(confirmed), signal)) {
    if (extra[e.type]) extra[e.type](e);
    else if (e.type === "start") item.id = e.id;
    else if (e.type === "sources") item.sources = e.sources;
    else if (e.type === "route") item.route = e;
    else if (e.type === "memory") {          // an old answer that StrataDB kept: with its day, its question and a way around it
      item.route = { ...item.route, memory: { ...e, redo: async () => {
        await api("/core/memory/forget", { method: "POST", body: { id: e.id, log: e.log } });
        Object.assign(item, { route: null, check: null, usage: null, text: "", state: "running" });
        item.draw();
        await follow(path, body, item, signal, extra);
        item.draw();
      } } };
    }
    else if (e.type === "delta") item.text += e.text;
    else if (e.type === "usage") item.usage = e;
    else if (e.type === "fallback") {       // the label must name the place that really answered
      item.fallback = e; item.text = "";
      item.route = { ...item.route, destination: e.destination, model: e.model, why: "fallback" };
    }
    else if (e.type === "checked") item.check = e;
    else if (e.type === "not_found") { item.state = "not_found"; item.dropped = !!e.dropped; }
    else if (e.type === "no_ai") { item.state = "no_ai"; item.error = e; }
    else if (e.type === "error") { item.state = "failed"; item.error = e; }
    else if (e.type === "confirm") {
      if (await confirmSend(e)) again = true;
      else { item.state = "failed"; item.error = { code: "not_sent" }; }
    }
    item.draw();
  }
  if (again) return follow(path, body, item, signal, extra, true);
  item.stopped = !!signal?.aborted;
  if (item.state === "running") item.state = "done";
}
