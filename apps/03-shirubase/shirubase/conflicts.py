"""Contradictions between policies.

1. Code picks the pairs that are worth reading: clauses of different documents that are about the same thing and in which
   something differs (an amount, a deadline, who decides, allowed or not). Most pairs never reach the model.
2. The local model reads one pair at a time and copies the two sentences that do not fit together.
3. Code checks that both sentences really stand there, and that it can see a difference between them itself (another
   number, another responsible person, allowed or not). Without that, nothing is shown as a finding: in the measurements
   this removed most of the wrong ones and none of the right ones.

Every pair is judged once and remembered, so a later run only reads what is new. Without a model, step 1 alone gives a
list of suspicions, and says that they are only that.
"""
from __future__ import annotations

import json
import re

from ai_core import answer, regulation, verify, words_en

from . import english, japanese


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
RELATIONS = {
    "ja": ("同じことについて、違う決まりを書いている", "同じ内容を、別の言い方で書いている", "片方が、もう片方より詳しく書いているだけ", "対象の人、物、場面が違う", "片方が、例外または相手の規程に従う内容"),
    "en": ("different rules for the same matter", "the same rule in other words", "one only gives more detail than the other", "about different people, things or situations", "one is a stated exception or follows the other document")}
_SYSTEM = {
    "ja": "あなたは社内規程の点検係です。2つの条文を比べ、JSONだけを出力します。\n"
          "1. a_rule と b_rule：同じことを決めている1文を、それぞれの条文から一字一句そのまま書き写す。\n"
          "2. difference：2つの文の違いを1文で書く。日本語で書く。\n"
          "3. relation：2つの文の関係を選ぶ。\n"
          "   「{0}」：金額、期限、回数、年齢、担当者、順番、できるかどうかが違い、社員がどちらに従えばよいか分からない。\n"
          "   「{3}」：パートと正社員、国内と海外、別の書類や別の物など、当てはまる相手が重ならない。\n"
          "   「{4}」：「ただし」「〜の場合を除く」「〜規程による」などで、使い分けが条文から分かる。\n"
          "4. topic：何についての決まりかを短い名詞で書く。日本語で書く。",
    "en": "You check the policies of a company. Compare two clauses and write only JSON.\n"
          "1. a_rule and b_rule: from each clause copy, word for word, the one sentence that decides the same matter.\n"
          "2. difference: say in one sentence how the two sentences differ. Write it in {language}.\n"
          "3. relation: choose how the two sentences relate.\n"
          "   \"{0}\": amount, deadline, frequency, person in charge, order of steps, or whether something is allowed differs, and an employee cannot tell which one to follow.\n"
          "   \"{3}\": part-time and full-time staff, home and abroad, another kind of document or thing: the two never apply to the same case.\n"
          "   \"{4}\": words such as \"unless\", \"except\" or \"as set out in\" say when which one applies.\n"
          "4. topic: what the rule is about, as a short noun. Write it in {language}."}


def _schema(relations: tuple[str, ...]) -> dict:
    text = {"type": "string"}
    return {"type": "object", "additionalProperties": False, "required": ["a_rule", "b_rule", "difference", "relation", "topic"],
            "properties": {"a_rule": text, "b_rule": text, "difference": text, "relation": {"type": "string", "enum": list(relations)}, "topic": text}}


def _topic(text: str, a: dict, b: dict) -> str:
    """A noun for the heading. The model sometimes writes a sentence, or the name of one of the documents."""
    text = re.sub(r"(?:について)?(?:の(?:こと|違い))?(?:です|である)?[。.]*$", "", re.sub(r"^(?:The )?(?:topic|rule|matter) is (?:about )?", "", text.strip()))
    text = text[:1].upper() + text[1:]
    return text[:60] if text and regulation.norm(text).casefold() not in (regulation.norm(x["title"]).casefold() for x in (a, b)) else a["topic"] or b["topic"]


def judge(core, a: dict, b: dict, lang: str = "en") -> dict:
    """{conflict, seen, a_quote, b_quote, topic, why, exact, model}. seen: code can see the difference as well. The prompt is Japanese only when the reader wants Japanese."""
    relations, clause = RELATIONS["ja" if lang == "ja" else "en"], answer.said({"ja": "【条文{}】", "en": "CLAUSE {}: "}, lang)
    system = answer.said(_SYSTEM, lang)
    for name, value in (("language", answer.LANGUAGE.get(lang, "English")), *enumerate(relations)):
        system = system.replace(f"{{{name}}}", value)
    user = "\n\n".join(f"{clause.format(x)}{r['title']}, {r['heading']}\n{r['text']}" for x, r in (("A", a), ("B", b)))
    level = max((a["level"], b["level"]), key=("public", "internal", "confidential").index)
    raw, info = core.gateway.text([{"role": "system", "content": system}, {"role": "user", "content": user}], "conflict", floor=level, local_only=True, max_tokens=380, temperature=0, schema=_schema(relations))
    try:
        v = json.loads(raw)
    except ValueError:
        return {"conflict": False, "seen": False, "exact": False, "a_quote": "", "b_quote": "", "topic": "", "why": "", "relation": 1, "model": info.get("model", "")}
    if verify.quote_exists(v["a_rule"], b["text"]) and verify.quote_exists(v["b_rule"], a["text"]):
        v["a_rule"], v["b_rule"] = v["b_rule"], v["a_rule"]        # right sentences, wrong places
    exact = verify.quote_exists(v["a_rule"], a["text"]) and verify.quote_exists(v["b_rule"], b["text"])
    differs, named = confirmed(a, b, v["a_rule"], v["b_rule"]), lambda m: f"「{(a if m[1] == 'A' else b)['title']}」" if lang == "ja" else f"“{(a if m[1] == 'A' else b)['title']}”"     # noqa: E731
    visible = rules_for(a["text"], b["text"]).CLOSE < 1        # in English a difference that code does not see still counts as a suspicion
    return {"conflict": v["relation"] == relations[0] and differs is not None and (bool(differs) or visible), "seen": bool(differs), "relation": relations.index(v["relation"]), "exact": exact, "a_quote": v["a_rule"], "b_quote": v["b_rule"],
            "topic": _topic(v["topic"], a, b), "why": re.sub(r"(?:条文|\b(?:[Cc]lause|CLAUSE|条款))\s*([AB])\b", named, v["difference"])[:240], "model": info.get("model", "")}
