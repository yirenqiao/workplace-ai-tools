"""Contradictions between policies.

1. Code picks the pairs that are worth reading: clauses of different documents that are about the same thing and in which
   something differs (an amount, a deadline, who decides, allowed or not). Most pairs never reach the model.
2. The local model reads one pair at a time, after a few worked examples. It copies the two sentences that decide the
   matter, says for which case each of them is, and whether an employee can obey both.
3. Code checks that both sentences really stand there, and whether it can see a difference between them itself (another
   number, another responsible person, allowed or not). A difference that code does not see is only a suspicion.

Every pair is judged once and remembered, so a later run only reads what is new. Without a model, step 1 alone gives a
list of suspicions, and says that they are only that.
"""
from __future__ import annotations

import json
import re

from ai_core import answer, regulation, verify, words_en

from . import comparisons, english, japanese


def rules_for(*texts: str):
    """The module that reads these texts."""
    return english if words_en.is_english("\n".join(texts)) else japanese


def tension(a: str, b: str, loose: bool = False) -> list[str]:
    """What differs between two texts: number | who | allowed | order | way. Empty = nothing that a reader could trip over.

    loose: for whole clauses, where one text may name the same people as the other and more."""
    r = rules_for(a, b)
    return [what for what, found in (("number", r.other_numbers(a, b)), ("who", r.other_actors(a, b, loose)), ("allowed", r.allowed(a, b)), ("order", r.other_order(a, b)), ("way", r.other_way(a, b))) if found]


def candidates(rows: list[dict], similar, limit: int = 0, least: float | None = None) -> list[dict]:
    """[{a, b, score, tension}], the most promising first. rows: valid clauses; similar(i, j) -> 0..1. least: None = as measured for the language."""
    out, rules = [], [rules_for(r["text"]) for r in rows]
    for i, a in enumerate(rows):
        if rules[i].GENERAL.match(a["topic"]):
            continue
        for j in range(i + 1, len(rows)):
            b = rows[j]
            if a["family"] == b["family"] or rules[j] is not rules[i] or rules[j].GENERAL.match(b["topic"]):         # clauses in two languages are not compared
                continue
            score = similar(i, j)
            if score < (rules[i].LEAST if least is None else least):
                continue
            differs = tension(a["text"], b["text"], loose=True)
            if differs or score >= rules[i].CLOSE:
                out.append({"a": a, "b": b, "score": score, "tension": differs})
    out.sort(key=lambda c: -c["score"] - _focus(c["a"], c["b"]))
    return out[:limit] if limit else out


def _focus(a: dict, b: dict) -> float:
    """A long clause with one sentence that says almost the same as a sentence of the other one, but with another number, comes before two clauses on the same subject."""
    r = rules_for(a["text"], b["text"])
    return r.FOCUS and r.FOCUS * max((r.alike(x, y) for x in r.sentences(a["text"]) for y in r.sentences(b["text"]) if tension(x, y)), default=0)


def sure(a: dict, b: dict, score: float) -> bool:
    """Below this similarity, what the model calls a contradiction is often about two different matters."""
    return score >= rules_for(a["text"], b["text"]).SURE


def confirmed(a: dict, b: dict, qa: str, qb: str) -> list[str] | None:
    """What code itself sees as different in these two sentences of two clauses. Empty = it sees nothing; None = it sees why they fit together."""
    r, differs, plain = rules_for(qa, qb), tension(qa, qb), lambda s: regulation.norm(s).casefold()       # noqa: E731
    if plain(a["title"]) in plain(qb) or plain(b["title"]) in plain(qa):
        return None     # "up to four days a week, see section 3 of the Working from Home Policy": it knows the other rule and says how the two fit together
    ia, ib = r.items(a["heading"], qa), r.items(b["heading"], qb)
    if differs == ["number"] and ia and ib and not ia & ib:
        return None     # "kept for six years" and "valid for 30 days"
    return differs


def suspicion(a: dict, b: dict) -> tuple[str, str] | None:
    """Without a model: the two sentences that are most alike, when their numbers differ."""
    r, found = rules_for(a["text"], b["text"]), None
    best = r.ALIKE
    for x in r.sentences(a["text"]):
        for y in r.sentences(b["text"]):
            if (alike := r.alike(x, y)) >= best:
                best, found = alike, (x, y)
    return found if found and "number" in (confirmed(a, b, *found) or ()) else None


# ---------------------------------------------------------------- the model reads one pair
_SYSTEM = {
    "ja": "あなたは社内規程の点検係です。2つの文書から1つずつ条文を受け取り、食い違いを調べ、JSONだけを出力します。\n"
          "1. a_rule と b_rule：相手の条文と同じことを決めている文にいちばん近い1文を、それぞれの条文から一字一句そのまま書き写す。\n"
          "2. a_case と b_case：それぞれの文について、だれが、どの場面で、何をするときのことかを、英語8語以内で書く。\n"
          "3. same_case：1つの同じ出来事が両方の文に当てはまるときだけ yes（同じ行動、同じ物、同じ人）。話題が近くても、手順、物、人、場面が違うときは no。\n"
          "4. both：社員が両方の文を同時に守れるとき、またはどちらが優先されるかが書いてあるときは yes。一方を守るともう一方を破ることになるときは no。同じことについて数字（金額、期限、回数、大きさ）が違うときは、厳しいほうに合わせられる場合でも no。\n"
          "5. difference：2つの文の違いを1文で書く。{language}で書く。\n"
          "6. topic：何についての決まりかを短い名詞で書く。{language}で書く。",
    "en": "You check the policies of a company for contradictions. You get one clause from each of two documents and write only JSON.\n"
          "1. a_rule and b_rule: from each clause copy, word for word, the one sentence that comes closest to deciding the same matter as the other clause.\n"
          "2. a_case and b_case: for each of the two sentences, in at most 8 words, who does what in which situation.\n"
          "3. same_case: \"yes\" only if one and the same event can fall under both sentences: the same action, the same thing, the same people. \"no\" if they are about different steps, things, people or situations, even when the subject is related.\n"
          "4. both: \"yes\" if an employee can obey both sentences at once, or if one of them says when it gives way to the other. \"no\" if obeying one of them means breaking the other. "
          "Different figures for the same thing (an amount, a time limit, how often, from which size) always mean \"no\", even if somebody could keep to the stricter one.\n"
          "5. difference: say in one sentence how the two sentences differ. Write it in {language}.\n"
          "6. topic: what the rule is about, as a short noun. Write it in {language}."}
_TEXT, _YES_NO = {"type": "string"}, {"type": "string", "enum": ["yes", "no"]}
_FIELDS = {"a_rule": _TEXT, "b_rule": _TEXT, "a_case": _TEXT, "b_case": _TEXT, "same_case": _YES_NO, "both": _YES_NO, "difference": _TEXT, "topic": _TEXT}
_SCHEMA = {"type": "object", "additionalProperties": False, "required": list(_FIELDS), "properties": _FIELDS}


def _topic(text: str, a: dict, b: dict) -> str:
    """A noun for the heading. The model sometimes writes a sentence, or the name of one of the documents."""
    text = re.sub(r"(?:について)?(?:の(?:こと|違い))?(?:です|である)?[。.]*$", "", re.sub(r"^(?:The )?(?:topic|rule|matter) is (?:about )?", "", text.strip()))
    text = text[:1].upper() + text[1:]
    return text[:60] if text and regulation.norm(text).casefold() not in (regulation.norm(x["title"]).casefold() for x in (a, b)) else a["topic"] or b["topic"]


def _as_written(quote: str, text: str) -> str:
    """The quote as it stands in the clause. When the model has changed a word, the sentence that it meant; "" when nobody wrote anything like it."""
    if verify.quote_exists(quote, text):
        return quote
    r = rules_for(text)
    found = [max(r.sentences(text), key=lambda s: r.alike(q, s), default="") for q in r.sentences(quote)]
    return found[0] if found and all(s and r.alike(q, s) >= .75 for q, s in zip(r.sentences(quote), found)) else ""


def judge(core, a: dict, b: dict, lang: str = "en") -> dict:
    """{conflict, seen, a_quote, b_quote, topic, why, exact, model}. seen: the model speaks of one and the same case, and code can see the difference as well.
    The prompt is Japanese only when the reader wants Japanese."""
    system = answer.said(_SYSTEM, lang).replace("{language}", answer.LANGUAGE.get(lang, "English"))
    asked = comparisons.pair(*((f"{r['title']}, {r['heading']}", r["text"]) for r in (a, b)))
    level = max((a["level"], b["level"]), key=("public", "internal", "confidential").index)
    raw, info = core.gateway.text([{"role": "system", "content": system}, *comparisons.messages(lang), {"role": "user", "content": asked}], "conflict", floor=level, local_only=True, max_tokens=420, temperature=0, schema=_SCHEMA)
    try:
        v = json.loads(raw)
    except ValueError:
        v = dict.fromkeys(_FIELDS, "")
    if verify.quote_exists(v["a_rule"], b["text"]) and verify.quote_exists(v["b_rule"], a["text"]):
        v["a_rule"], v["b_rule"] = v["b_rule"], v["a_rule"]        # right sentences, wrong places
    qa, qb = _as_written(v["a_rule"], a["text"]), _as_written(v["b_rule"], b["text"])
    differs = confirmed(a, b, qa, qb) if qa and qb else None
    named = lambda m: f"「{(a if m[1] == 'A' else b)['title']}」" if lang == "ja" else f"“{(a if m[1] == 'A' else b)['title']}”"     # noqa: E731
    return {"conflict": v["both"] == "no" and differs is not None and (bool(differs) or rules_for(qa, qb).CLOSE < 1), "seen": bool(differs) and v["same_case"] == "yes", "exact": bool(qa and qb), "a_quote": qa, "b_quote": qb,
            "topic": _topic(v["topic"], a, b), "why": re.sub(r"(?:条文|\b(?:[Cc]lause|CLAUSE|条款))\s*([AB])\b", named, v["difference"])[:240], "model": info.get("model", "")}
