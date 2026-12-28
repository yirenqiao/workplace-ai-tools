"""Question -> passages -> answer with sources -> check by code."""
from __future__ import annotations

import re
import uuid
from collections.abc import Iterator

from ai_core import answer, words_en
from ai_core.core import Core
from ai_core.sensitivity import LEVELS

from .documents import Documents

FEATURE = "ask"
# Follow-up questions are only searchable together with the question before them: "And in London?", "What if I miss it?"
_FOLLOW_UP = re.compile(r"^(?:and|but|or|so|also|then|ok|what about|how about|what if|same|why)\b|\b(?:it|that|those|these|they|them|this(?! (?:week|month|quarter|year)))\b|"
                        r"^(?:それ|その|これ|この|あれ|じゃあ|では|ほかに|他に)|那(?:么|个|呢)|这个", re.I)
_SYSTEM = {"en": "You are an assistant for office work in a company. Answer briefly in {language}. If you do not know something, say so.",
           "ja": "あなたは会社の事務を手伝うアシスタントです。{language} で、簡潔に答えてください。わからないことは、わからないと書いてください。"}


def _short(question: str) -> bool:
    """「東京は？」, "In London?": too few words to search with"""
    return len(question.split()) <= 3 if words_en.is_english(question) else len(question.strip()) <= 6


def before(question: str, history: list[dict]) -> str:
    """The question that this one goes on from, or nothing."""
    previous = [m["content"] for m in history if m["role"] == "user"]
    return previous[-1] if previous and (_FOLLOW_UP.search(question) or _short(question)) else ""


def _find(docs: Documents, words: str, max_level: str, model: bool) -> list[dict]:
    """A model that reads the passages can say itself that the answer is not there, so it also gets the weaker ones: a right passage often shares only
    one word with the question. They come last, only from under a heading (title and date of a document fit every question a little), and they never make a
    question more confidential than its good passages do."""
    hits = docs.search(words, max_level=max_level)
    if model:
        level = max((h["level"] for h in hits), key=LEVELS.index, default=max_level)
        hits += [h for h in docs.search(words, 5, level, least=0.1) if h not in hits and h["heading"]][:5 - len(hits)]
    return hits


def ask(core: Core, docs: Documents, question: str, lang: str = "en", history: list[dict] | None = None,
        use_docs: bool = True, confirmed: bool = False, local_only: bool = False,
        max_level: str = "confidential", feature: str = FEATURE) -> Iterator[dict]:
    """Events: start, then those of ai_core.answer.stream."""
    history = [m for m in (history or []) if m.get("role") in ("user", "assistant")][-4:]
    yield {"type": "start", "id": uuid.uuid4().hex}

    if not use_docs:
        messages = [{"role": "system", "content": answer.said(_SYSTEM, lang).replace("{language}", answer.LANGUAGE.get(lang, answer.LANGUAGE["en"]))}]
        messages += history + [{"role": "user", "content": question}]
        yield from core.gateway.run(messages, "write", confirmed=confirmed, local_only=local_only, max_tokens=900)
        return

    earlier = before(question, history)
    query = f"{earlier} {question}".strip()
    model = core.gateway.local_ready()
    hits = _find(docs, query, max_level, model)
    if not hits and model:         # the question is in another language than the documents, or uses quite different words
        hits = _find(docs, answer.same_language(core.gateway, query, [p["text"] for p in docs.passages()], always=True), max_level, model)
    if earlier:         # without this, "And online?" after a question about a branch got the answer about the branch once more
        question = answer.said({"en": f'(The question before was: "{earlier}") The new question is: {question}', "ja": f"（前の質問：「{earlier}」）今の質問：{question}"}, lang)
    yield from answer.stream(core.gateway, hits, question, feature, lang=lang, history=history, confirmed=confirmed,
                             local_only=local_only)
