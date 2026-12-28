"""One inquiry, from the first sentence to an answer. An emergency stops everything else."""
from __future__ import annotations

from collections.abc import Iterator

from ai_core import answer
from ai_core.core import Core

from . import triage
from .desk import SECURITY, Desk

NEAR = 0.45      # below this share of the words a manual is not called "close"
ROLE = "社内の問い合わせ窓口の担当者"
STEPS = "【こんなとき】が相談に近い資料を選び、その【手順】を、困っている人がそのまま実行できるように答える。症状はくり返さない。手順は「1. 」のような番号つきで1行に1つ、5つ以内で書く。各行の終わりに資料の番号を付ける。前置きは書かない。"


def alarm(desk: Desk, ticket: dict, kind: str, by: str, word: str = "") -> dict:
    """Straight to the staff. The card was written by people."""
    ticket = desk.update(ticket["id"], ticket["asker"], status="new", urgent=kind, urgent_by=by, category="network" if kind == "outage" else SECURITY)
    return {"type": "urgent", "id": ticket["id"], "kind": kind, "by": by, "word": word, "card": desk.cards()[kind], "at": ticket["created"]}


def consult(core: Core, desk: Desk, text: str, asker: int | None, lang: str = "ja", ticket_id: int | None = None,
            calm: bool = False, confirmed: bool = False) -> Iterator[dict]:
    """Events: start, urgent | nearest, triage, then those of ai_core.answer.stream.

    calm: the person said that it is not an emergency after all. confirmed: the text may be sent outside.
    """
    if ticket_id:
        ticket = desk.ticket(ticket_id)
        text = ticket["text"]
    else:
        ticket = desk.create(text, asker, triage.by_rules(text))
    yield {"type": "start", "id": ticket["id"]}

    found = None if calm else desk.find_urgent(text)
    if found:
        yield alarm(desk, ticket, found["kind"], "rule", found["word"])
        return

    hits = desk.search(text)
    if hits and hits[0]["coverage"] >= NEAR:        # shown at once, long before the model has read anything
        yield {"type": "nearest", "manual_id": hits[0]["manual_id"], "title": hits[0]["doc"], "body": desk.manual(hits[0]["manual_id"])["body"]}
    if not confirmed:
        seen = triage.by_model(core.gateway, text)
        if seen and seen["urgent"] and not calm:
            yield alarm(desk, ticket, seen["urgent"], "ai")
            return
        by_model = bool(seen) and ticket["category"] == "other"      # the rules are right more often when they find a word at all
        if by_model:
            ticket = desk.update(ticket["id"], category=seen["category"])
        yield {"type": "triage", "category": ticket["category"], "by": "ai" if by_model else "rule"}

    if (not hits or hits[0]["coverage"] < NEAR) and core.gateway.local_ready():
        # other words for the same thing, from the model on this PC; the best of both searches is read
        words = answer.to_japanese(core.gateway, text)
        known = {(h["manual_id"], h["heading"]) for h in hits[:2]}
        hits = hits[:2] + [h for h in desk.search(words, 3) if (h["manual_id"], h["heading"]) not in known]
    hits = desk.material(hits)
    if hits:
        desk.update(ticket["id"], manual_id=hits[0]["manual_id"])
    for event in answer.stream(core.gateway, hits, text, "consult", lang=lang, role=ROLE, shape=STEPS, keep=("manual_id",), confirmed=confirmed):
        if event["type"] == "checked" and event["citations"]:       # the manual that the answer really used
            desk.update(ticket["id"], manual_id=hits[event["citations"][0] - 1]["manual_id"])
        elif event["type"] == "not_found":
            desk.update(ticket["id"], manual_id=None)
        yield event


def reply(core: Core, desk: Desk, ticket_id: int, lang: str = "ja", confirmed: bool = False) -> Iterator[dict]:
    """Draft of a reply for the staff, from the manuals and from what colleagues answered before."""
    ticket = desk.ticket(ticket_id)
    if ticket["urgent"]:
        yield {"type": "no_ai", "code": "urgent_no_ai", "params": {}, "partial": False}
        return
    question = "\n".join(filter(None, [ticket["text"], ticket["note"]]))
    hits = desk.material(desk.search(question, 3), 1) + [{**h, "text": f"相談：{h['heading']}\n回答：{h['text']}", "heading": ""} for h in desk.similar(question, ticket_id, 2)]
    yield from answer.stream(core.gateway, hits, question, "reply", lang=lang, role=ROLE,
                             shape="相談した人への返信を書く。あいさつは書かず、相談した人がすることだけを、1文か2文で具体的に書く。過去の回答が使えるときは使う。資料についての説明は書かない。", keep=("manual_id",), confirmed=confirmed)
