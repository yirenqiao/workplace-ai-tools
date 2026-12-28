"""Question -> passages -> answer with sources -> check by code."""
from __future__ import annotations

import re
import uuid
from collections.abc import Iterator

from ai_core import answer
from ai_core.core import Core

from .documents import Documents

FEATURE = "ask"
# Follow-up questions are only searchable together with the question before them.
_FOLLOW_UP = re.compile(r"^(?:それ|その|これ|この|あれ|じゃあ|では|ほかに|他に)|那(?:么|个|呢)|这个|\b(?:it|that|those|these)\b", re.I)


def ask(core: Core, docs: Documents, question: str, lang: str = "ja", history: list[dict] | None = None,
        use_docs: bool = True, confirmed: bool = False, local_only: bool = False,
        max_level: str = "confidential", feature: str = FEATURE) -> Iterator[dict]:
    """Events: start, then those of ai_core.answer.stream."""
    history = [m for m in (history or []) if m.get("role") in ("user", "assistant")][-4:]
    yield {"type": "start", "id": uuid.uuid4().hex}

    if not use_docs:
        messages = [{"role": "system", "content": "あなたは日本企業の事務を手伝うアシスタントです。"
                     f"{answer.LANGUAGE.get(lang, answer.LANGUAGE['ja'])} で、簡潔に答えてください。わからないことは、わからないと書いてください。"}]
        messages += history + [{"role": "user", "content": question}]
        yield from core.gateway.run(messages, "write", confirmed=confirmed, local_only=local_only, max_tokens=900)
        return

    query = question
    if history and (_FOLLOW_UP.search(question) or len(question.strip()) <= 6):   # 「それはいつまで？」「東京は？」
        previous = [m["content"] for m in history if m["role"] == "user"]
        query = f"{previous[-1]} {question}" if previous else question
    hits = docs.search(query, max_level=max_level)
    if not hits and lang != "ja" and core.gateway.local_ready():
        hits = docs.search(answer.to_japanese(core.gateway, query), max_level=max_level)
    yield from answer.stream(core.gateway, hits, question, feature, lang=lang, history=history, confirmed=confirmed,
                             local_only=local_only)
