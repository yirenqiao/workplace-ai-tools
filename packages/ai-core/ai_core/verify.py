"""Checks an AI answer against its sources. Plain code, no model involved.

* citations: every [n] must point to a passage that was really given to the model
* numbers:   every number in the answer must appear in the passages (or in the question)
* quotes:    a quotation must exist in the source word for word
* sentences: the words of a sentence must (mostly) occur in the passage that it cites
"""
from __future__ import annotations

import re
import unicodedata
from decimal import Decimal, InvalidOperation

from . import words_en

_CITE = re.compile(r"[\[［【](\d{1,2})[\]］】]")
_NUMBER = re.compile(r"(?<![A-Za-z\d.])\d{1,3}(?:,\d{3})+(?:\.\d+)?|(?<![A-Za-z\d.])\d+(?:\.\d+)?")
_LIST_MARK = re.compile(r"(?m)^\s*(?:\d{1,2}[.)．）、]|[①-⑳])\s*")
_KANJI_UNIT = {"千": 1_000, "万": 10_000, "億": 100_000_000, "亿": 100_000_000}
_EN_UNIT = re.compile(r"\s?(thousand|million|billion)\b|(k|m|bn)\b(?!\w)", re.I)
_EN_TIMES = {"thousand": 10 ** 3, "k": 10 ** 3, "million": 10 ** 6, "m": 10 ** 6, "billion": 10 ** 9, "bn": 10 ** 9}
_SPACE = re.compile(r"\s+")
SUPPORTED = 0.55     # real answers had 0.75 and more, an invented one 0.33


def _norm(text: str) -> str:
    return unicodedata.normalize("NFKC", text)


def numbers(text: str) -> list[tuple[str, Decimal]]:
    """(as written, value). 「1万2,000円」 -> 12000; 「1.5万」 -> 15000; "£1.5 million" -> 1500000; "£20k" -> 20000."""
    text = _norm(text)
    out, pos = [], 0
    while m := _NUMBER.search(text, pos):
        start, end = m.span()
        value, pos = Decimal(m.group().replace(",", "")), end
        if end < len(text) and text[end] in _KANJI_UNIT:
            value *= _KANJI_UNIT[text[end]]
            end += 1
            rest = _NUMBER.match(text, end)
            if rest:
                try:
                    value += Decimal(rest.group().replace(",", ""))
                    end = rest.end()
                except InvalidOperation:
                    pass
            pos = end
        elif (m := _EN_UNIT.match(text, end)) and (m[1] or start and text[start - 1] in "£$€"):
            value *= _EN_TIMES[(m[1] or m[2]).lower()]
            pos = end = m.end()
        out.append((text[start:end], value))
    return out


def check_numbers(answer: str, sources: list[str], question: str = "") -> list[dict]:
    """Numbers of the answer that are found nowhere in the sources."""
    known = {value for text in [*sources, question] for _, value in numbers(text)}
    known |= {Decimal(n) for text in [*sources, question] for _, n, _ in words_en.number_words(_norm(text))}        # "within two weeks" also supports "2 weeks"
    # 「29,420千円」 is right when the table says 29,420 under the heading 「千円」
    units = {factor for unit, factor in _KANJI_UNIT.items() if any(f"{unit}円" in text or f"{unit}日元" in text for text in sources)}
    body = _LIST_MARK.sub("", _CITE.sub("", _norm(answer)))
    missing, seen = [], set()
    for written, value in numbers(body):
        if value not in known and written not in seen and not any(value / factor in known for factor in units):
            seen.add(written)
            missing.append({"number": written})
    for written, value, counted in words_en.number_words(body):          # "three days" that stand nowhere. "one of them" says nothing.
        if counted and value > 1 and Decimal(value) not in known and written.lower() not in seen:
            seen.add(written.lower())
            missing.append({"number": written})
    return missing


def check_citations(answer: str, count: int) -> dict:
    used = [int(n) for n in _CITE.findall(_norm(answer))]
    return {"used": sorted({n for n in used if 1 <= n <= count}),
            "invalid": sorted({n for n in used if not 1 <= n <= count})}


def _marks(text: str) -> str:
    """Word writes ’ and –, a model writes ' and -."""
    return _norm(text).translate({0x2018: "'", 0x2019: "'", 0x201C: '"', 0x201D: '"', 0x2010: "-", 0x2011: "-", 0x2013: "-", 0x2014: "-", 0x2212: "-"})


def quote_exists(quote: str, source: str) -> bool:
    """True when the quote is in the source. Only spaces and character width may differ."""
    q = _SPACE.sub("", _marks(quote)).strip("「」『』\"'…。.")
    return len(q) >= 4 and q in _SPACE.sub("", _marks(source))


# Words of comparing and referring. They say nothing about the content, so they need no support.
_GENERIC = re.compile(r"資料|文書|内容|記載|場合|必要|以下|以上|以内|方法|違(?=[いうっ])|異(?=な)|両方|一方|それぞれ|手順|次(?=の)")
_UNIT = re.compile(r"[\u3005\u3400-\u9fff]+|[\u30a1-\u30fa\u30fc]{2,}|[a-z0-9]+")
_KANA = re.compile(r"[\u3041-\u3096]")


def _units(text: str) -> set[str]:
    out = set()
    for run in _UNIT.findall(_GENERIC.sub(" ", _NUMBER.sub(" ", _norm(text))).lower()):       # numbers have their own check
        out |= {run} if run[0] < "\u3400" and run[0] != "\u3005" or len(run) == 1 else {a + b for a, b in zip(run, run[1:])}
    return out


# 「提出しなくてよい」 when the source only says 「提出する」: all words are there, and it is still the opposite
_EXEMPT = re.compile(r"なくても?(?:よい|よく|いい|良い|かまわ|かまい|構わ|構い|大丈夫|済)|不要|必要(?:は|が)?(?:な[いく]|ありません)|(?:いり|要り)ません|求めな|要しな|免除")
_NO = re.compile(r"ません|ない(?:です)?$|不可|禁止")
# what a "no" can be read from: a prohibition, or a limit. 「承認がないとき」 is only a condition
_LIMIT = re.compile(r"ません|ない(?!とき|時|場合|者|人|日)|なく(?!な)|不可|禁止|禁ず|限[りる]|のみ|だけ|のは|以上|以内|以下|未満|まで|対象")


def _bare_no(sentence: str, source: str) -> bool:
    """「持ち出しはできません」 when the source only says how to do it: a "no" that nobody wrote."""
    return not numbers(sentence) and bool(_NO.search(sentence)) and not _LIMIT.search(_norm(source))


def support(sentence: str, source: str, question: str = "") -> float:
    """Share of the content words of a sentence that the source contains. Low = probably made up.

    Words that were only taken over from the question (「去年の12月の出張では」) count as one unknown word together. But a
    sentence that has nothing else is judged by all its words: 「会社の車は借りられません」 repeats the question and invents the rest."""
    words, known = _units(sentence), _SPACE.sub("", _norm(source)).lower()
    asked = {w for w in words if w not in known and w in _units(question)}
    if words - asked and (sum(len(w) > 1 and w in known for w in words) >= 2 or numbers(_norm(sentence))):
        return sum(w in known for w in words) / (len(words - asked) + bool(asked))
    return sum(w in known for w in words) / len(words) if words else 1.0


# ---- the same for English. The words are compared by their stems, and paraphrases are freer, so the limit is lower.
SUPPORTED_EN = 0.5
SUPPORTED_WITH_NUMBER = 0.33        # the figure of the sentence stands in the source that it cites: "You may lift a box weighing up to 25 kg" for "Do not lift more than 25 kg"
_GENERIC_EN = frozenset(words_en.stem(w) for w in "source document text section clause paragraph policy guide rule case need needed required require must according state stated say says answer question "
                        "information detail details following first second then next also however both different differ disagree contradict conflict specific amount depend include including make take use using within less than at least most only per each "
                        "because since therefore cannot everyone everybody anyone anybody someone somebody nobody limit maximum general allowed".split())
_NUMBERS_EN = frozenset(words_en.stem(w) for w in [*words_en.SMALL, *words_en.TENS])          # numbers have their own check
_EXEMPT_EN = re.compile(r"\b(?:(?:do|does|did|is|are|will)(?: not|n't) (?:need|have to|required?|necessary|be needed)|needn't|need not|no (?:need|approval|permission|receipt|form)\b[^.]{0,30}|not (?:required|necessary|needed)|without (?:any )?(?:approval|permission|asking|a receipt|receipts)|exempt|optional)\b", re.I)
_NO_EN = re.compile(r"\b(?:cannot|can't|can not|may not|must not|mustn't|not (?:allowed|permitted|possible|paid|covered|reimbursed|accepted|eligible)|prohibited|forbidden|never)\b", re.I)
_LIMIT_EN = re.compile(r"\b(?:not?|never|cannot|only|prohibited|forbidden|except|unless|other than|up to|at most|maximum|limit(?:ed)?|within|before|until|at least|minimum|no later|more than|less than|over|under|once)\b|n't\b", re.I)


def _units_en(text: str) -> set[str]:
    body = _NUMBER.sub(" ", words_en.joined(_marks(text))).lower()
    return {words_en.stem(w.removesuffix("'s")) for w in re.findall(r"[a-z][a-z0-9]*(?:'[a-z]+)?", body) if len(w) > 2 and w.split("'")[0] not in words_en.STOP} - _GENERIC_EN - _NUMBERS_EN


def support_en(sentence: str, source: str, question: str = "") -> float:
    """Share of the content words of an English sentence that its source contains, counted as in ``support``."""
    words, known = _units_en(sentence), _units_en(source)
    known |= {x for w in known for x in words_en.RELATED.get(w, ())}
    asked = {w for w in words if w not in known and w in _units_en(question)}
    if words - asked and (sum(w in known for w in words) >= 2 or numbers(_norm(sentence))):
        return sum(w in known for w in words) / (len(words - asked) + bool(asked))
    return sum(w in known for w in words) / len(words) if words else 1.0


def _figures(text: str) -> set[Decimal]:
    return {value for _, value in numbers(text)} | {Decimal(n) for _, n, counted in words_en.number_words(_norm(text)) if counted}


def _check_english(body: str, sources: list[str], question: str) -> dict:
    judged, bad, short = 0, [], []
    for part in re.split(r"\n+|(?<=[.!?])(?!\s*\[)\s+(?=[A-Z\"'(])|(?<=\])\s*[.;]?\s+(?=[A-Z\"'(•-])|(?<=\])[.;]?\s*$", body):
        cited = [sources[int(n) - 1] for n in _CITE.findall(part) if 1 <= int(n) <= len(sources)]
        text, source = _CITE.sub("", part).strip(" .•·-*"), "\n".join(cited or sources)
        units = _units_en(text)
        if len(units) < 2:
            if units:
                short.append((text, source))
            continue
        judged += 1
        no = not numbers(text) and _NO_EN.search(text) and not _LIMIT_EN.search(_norm(source))
        figures = _figures(text)
        backed = bool(figures) and figures <= _figures(source)
        weak = support_en(text, source, question) < (SUPPORTED_WITH_NUMBER if backed else SUPPORTED_EN) and not (backed and units <= _units_en(question))       # "The budget is £8 per person" only repeats the question around the figure
        if no or weak or _EXEMPT_EN.search(_marks(text)) and not re.search(r"\b(?:not?|without|unless|except|exempt|optional|only)\b|n't\b", _marks(source), re.I):
            bad.append(text)
    if not judged and len(short) == 1 and not numbers(short[0][0]):
        judged, bad = 1, [short[0][0]] if support_en(*short[0]) < SUPPORTED_EN else []
    return {"sentences": judged, "unsupported": bad}


def check_sentences(answer: str, sources: list[str], question: str = "") -> dict:
    """{"sentences": n, "unsupported": [text]}. Words can only be compared within one language."""
    body = _LIST_MARK.sub("", _norm(answer))
    if words_en.is_english(_CITE.sub("", body)) and sources and all(words_en.is_english(s) for s in sources):
        return _check_english(body, sources, question)
    if not _KANA.search(body) or not any(_KANA.search(s) for s in sources):
        return {"sentences": 0, "unsupported": []}
    judged, bad, short = 0, [], []
    for part in re.split(r"\n+|(?<=。)(?!\s*\[)|(?<=\])\s*。", body):
        cited = [sources[int(n) - 1] for n in _CITE.findall(part) if 1 <= int(n) <= len(sources)]
        text = _CITE.sub("", part).strip(" 。・-")
        if len(_units(text)) < 3:       # too short to judge by its words
            if _units(text):
                short.append((text, "\n".join(cited or sources)))
            continue
        judged += 1
        source = "\n".join(cited or sources)
        if _bare_no(text, source) or support(text, source, question) < SUPPORTED or _EXEMPT.search(text) and not _EXEMPT.search(_norm(source)):
            bad.append(text)
    if not judged and len(short) == 1 and not numbers(short[0][0]):       # the whole answer is one short sentence without a number to check
        judged, bad = 1, [short[0][0]] if support(*short[0]) < SUPPORTED or _bare_no(*short[0]) else []
    return {"sentences": judged, "unsupported": bad}


def check_answer(answer: str, sources: list[str], question: str = "") -> dict:
    cites = check_citations(answer, len(sources))
    missing = check_numbers(answer, sources, question)
    words = check_sentences(answer, sources, question)
    return {**words, "citations": cites["used"], "invalid_citations": cites["invalid"], "unknown_numbers": missing,
            "checked_numbers": len(numbers(_LIST_MARK.sub("", _CITE.sub("", _norm(answer))))),
            "ok": bool(cites["used"]) and not cites["invalid"] and not missing and not words["unsupported"]}
