"""A question: the memory first, then the AI. What the AI says is remembered only when the check by code finds nothing wrong."""
from __future__ import annotations

import re
import time
from collections.abc import Iterator
from datetime import datetime

from ai_core import answer
from ai_core.errors import AIError

from . import APP, costs, match
from .library import PEOPLE, Library
from .memory import Memory, _now, sha

SHAPE = {"ja": "3文以内で答える。最初の文で、聞かれたことに答える。前置きは書かない。", "en": "answer in at most 3 sentences. The first sentence answers the question. No introduction."}


def context(lang: str) -> str:
    """Answers made under other instructions are other answers."""
    return sha(APP, "ask", answer.said(SHAPE, lang), lang)


def card(found: dict, memory: Memory) -> dict:
    """What the page shows: the old answer with its day and the question that was asked then."""
    e = found["entry"]
    saved = None
    if e["place"] == "external" and (p := costs.price(e["model"], e["asked_at"][:10], memory.settings()["prices"])):
        saved = round(costs.amount(e["in"], e["out"], p, memory.rate()), 4)
    return {k: e[k] for k in ("id", "text", "question", "asked_at", "model", "place", "level", "sources", "cited", "sample", "in", "out")} | {"how": found["how"], "log": found["log"], "saved": saved, "seconds": e["seconds"]}


def dated(question: str, lang: str, now: datetime) -> str:
    """The model does not know what "this month" is. The day is only named when the question needs it: a number in the question counts as known in the check of the answer."""
    times = [t for t in match.read(question, match.language(question, lang), now.date())["times"] if not t.startswith("now")]
    if not times:
        return question
    day = any(re.search(r"\d{4}-\d\d-\d\d", t) for t in times)
    return question + {"ja": f"（今{'日' if day else '月'}は{now.year}年{now.month}月{f'{now.day}日' if day else ''}です。）", "zh": f"（今天是{now.year}年{now.month}月{now.day}日。）" if day else f"（现在是{now.year}年{now.month}月。）"}.get(
        lang, f" (Today is {now.day} {now:%B %Y}.)" if day else f" (It is {now:%B %Y} now.)")


def stream(core, memory: Memory, library: Library, question: str, lang: str = "en", person: str = "staff", mode: str = "", replaces: str = "", log: str = "", confirmed: bool = False) -> Iterator[dict]:
    """Events: memory | near | (those of ai_core.answer.stream) and at the end remembered. mode: "" | "again" (the old answer is not wanted) | "new" (not the same question)"""
    person = person if person in PEOPLE else "staff"
    rows = library.readable(person)
    hits = library.search(question, rows)
    if not mode and not confirmed:
        found = memory.lookup(APP, question, lang=lang, context=context(lang), now=rows, shown=hits)
        if found["kind"] == "hit":
            yield {"type": "memory", **card(found, memory)}
            return
        if found["kind"] == "near":
            e = found["entry"]
            yield {"type": "near", "id": e["id"], "question": e["question"], "asked_at": e["asked_at"], "differs": found["differs"], "log": found["log"]}
            return
    elif mode == "again" and log and not confirmed:
        memory.rejected(log)
    if not hits and core.gateway.local_ready() and (words := answer.same_language(core.gateway, question, [r["text"] for r in rows])) != question:          # asked in another language than that of the texts
        hits = library.search(words, rows)
    text, route, usage, started = "", {}, {}, time.perf_counter()
    for event in answer.stream(core.gateway, hits, dated(question, lang, _now()), "ask_memory", lang=lang, shape=SHAPE, keep=("doc_id", "id"), confirmed=confirmed):
        kind = event["type"]
        if kind == "delta":
            text += event["text"]
        elif kind == "route":
            route = event
        elif kind == "fallback":
            text, route = "", {**route, "destination": event["destination"], "model": event["model"]}
        elif kind == "usage":
            usage = event
        yield event
        if kind == "checked" and event["ok"]:
            counted = bool(usage.get("prompt_tokens") and usage.get("completion_tokens"))
            sources = [{k: h[k] for k in ("id", "doc_id", "doc", "heading", "text", "level")} for h in hits]
            try:
                eid = memory.remember(APP, question, text, lang=lang, context=context(lang), sources=sources, seen=sources, cited=event["citations"], level=route.get("level", "internal"), model=route.get("model", ""), place=route.get("destination", "local"),
                                      tokens_in=usage.get("prompt_tokens") or costs.tokens(answer.rules(lang, shape=SHAPE) + answer.context(hits) + question), tokens_out=usage.get("completion_tokens") or costs.tokens(text), counted=counted,
                                      seconds=time.perf_counter() - started, replaces=replaces)
            except AIError:
                eid = None
            yield {"type": "remembered", "id": eid}
