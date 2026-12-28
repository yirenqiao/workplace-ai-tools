"""Question -> the clauses that are valid on the day in question -> answer with sources.

The model only writes the answer. Which version is valid, whether it will change soon and whether another policy
says something else is found by code and shown next to the answer.
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import date, timedelta

from ai_core import answer, periods, regulation, words_en
from ai_core.core import Core
from ai_core.words_en import MONTH

from . import revisions
from .library import Library
from .search import Search

FEATURE = "ask_rules"
READ = 6            # clauses that the model reads; the paragraphs of English policies are short
ROLE = {"ja": "社内規程の案内係", "en": "the person who answers questions about the policies of this company"}
SHAPE = {"ja": "2文以内で答える。最初の文で、聞かれたこと（数字、できるかどうか、だれに言うか）に答える。前置きは書かない。\n"
               "9. 質問はくだけた言葉、条文はかたい言葉で書かれている。言い方が違っても、同じことを指していれば、その条文で答える（例：「上の人」は所属長、「クルマ」は社用車）。\n"
               "10. 条文にないことを「できません」「必要ありません」と決めつけない。似た条文があっても、聞かれたことそのものが書かれていなければ、5のとおりに書く。",
         "en": "answer in at most 2 sentences. The first sentence answers what was asked: the figure, whether it is allowed, or whom to tell. No introduction.\n"
               "9. People ask in everyday words and policies use formal ones. When both mean the same thing, answer with that clause (\"my boss\" is the line manager, \"a cab\" is a taxi, \"time off\" is leave).\n"
               "10. Do not say \"you cannot\" or \"you do not need to\" when no clause says so. If the clauses only deal with something similar and not with what was asked, follow rule 5: write those words and nothing about the similar matter.\n"
               "11. If a guide and a policy give different figures for the same thing, give the figure of the policy first, then say what the guide says."}

# a month without a year: the tense says whether the last or the next one is meant
_PAST = re.compile(r"\b(?:was|were|did|had|got|went|stayed|travell?ed|drove|flew|came|took|used|paid|bought|spent|booked|claimed|could we|back (?:in|then))\b", re.I)
_LATER = re.compile(r"\b(?:will|going to|(?:i|we|he|she|they)'(?:m|re|ll|s) (?:\w+ing|be)|(?:am|are|is|having) \w+ing|is having|shall|plan(?:ning)?|book(?:ing)?|upcoming|want|would like|can i|may i)\b", re.I)
_MONTH = re.compile(rf"\b(?:(?P<which>last|next|this|in|since|from|for|by|until|before|after|during|of)\s+)?(?:(?:early|late|mid)[ -])?(?P<month>{MONTH})\b(?!\s*\d)(?:,?\s+(?:of\s+)?(?P<year>last year|next year|this year))?")
_SEASON = {"spring": 4, "summer": 7, "autumn": 10, "winter": 12}


def _english(q: str, today: date, fiscal: int) -> tuple[date, str] | None:
    """The first day of a month that ai_core.periods does not read, because it looks for periods in the past: "next April", "a trip in March", "the new financial year"."""
    if m := re.search(r"\b(?:the )?(?:next|new|coming) (?:financial|fiscal|business) year\b", q, re.I):
        return date(periods.fiscal_year(today, fiscal) + 1, fiscal, 1), m.group()
    if m := re.search(r"\bnext month\b", q, re.I):
        return periods.add_months(today, 1), m.group()
    if m := re.search(r"\b(?:in|since|last|next) (?:the )?(?P<season>spring|summer|autumn|winter)(?: of)? (?P<year>20\d\d)\b", q, re.I):
        return date(int(m["year"]), _SEASON[m["season"].lower()], 1), m.group()
    for m in _MONTH.finditer(q):
        month, which, year = words_en.month(m["month"]), (m["which"] or "").lower(), (m["year"] or "").lower()
        if not which and not year:
            continue
        past, later = which == "last" or which != "next" and bool(_PAST.search(q)), which == "next" or bool(_LATER.search(q))
        if year:
            y = today.year + {"last": -1, "next": 1, "this": 0}[year.split()[0]]
        elif past:
            y = today.year - (month > today.month or month == today.month and which == "last")
        elif later:
            y = today.year + (month < today.month or month == today.month and which == "next")
        else:           # "the hotel limit in March": nothing says which March, so the rules of today
            y, month = today.year, today.month
        return date(y, month, 1), m.group()
    if m := re.search(r"\bnext year\b", q, re.I):
        return date(today.year + 1, 1, 1), m.group()
    if m := re.search(r"\b(?P<n>an?|one|two|three|four|five) years? ago\b", q, re.I):
        return date(today.year - {"two": 2, "three": 3, "four": 4, "five": 5}.get(m["n"].lower(), 1), today.month, 1), m.group()
    return None


def day_of(question: str, today: date, fiscal: int = 4) -> tuple[str, str]:
    """(day whose rules apply, the words that say so). "I travelled last December" needs the policy of that time."""
    # "in may 2025": without a capital letter the two are verbs everywhere else
    q = question = re.sub(r"\b(?:may|march)(?= 20\d\d\b)|(?<=\bin )(?:may|march)\b(?!\s+(?:i|we|be)\b)", lambda m: m.group().title(), regulation.norm(question))
    dated = words_en.is_english(q) and re.search(rf"\b{MONTH},? 20\d\d\b", q)
    if words_en.is_english(q) and not dated and (named := _english(q, today, fiscal)):
        start, words = named
        end = periods.add_months(start, 1)
        return (today if start <= today < end else start if start > today else end - timedelta(days=1)).isoformat(), "" if start <= today < end else words
    if m := re.search(r"来年度|明年度|下一?年度|下个年度", q):
        return date(periods.fiscal_year(today, fiscal) + 1, fiscal, 1).isoformat(), m.group()
    if (m := re.search(r"(?:来年|明年)の?(\d{1,2})月", q)) and 1 <= int(m[1]) <= 12:
        return date(today.year + 1, int(m[1]), 1).isoformat(), m.group()
    if m := re.search(r"来月|下个?月", q):
        return periods.add_months(today, 1).isoformat(), m.group()
    if m := re.search(r"来年|明年", q):
        return date(today.year + 1, 1, 1).isoformat(), m.group()
    found = periods.find(question, today, fiscal)
    if not found:
        return today.isoformat(), ""
    start, end = date.fromisoformat(found["start"]), date.fromisoformat(found["end"])
    if start <= today < end:
        return today.isoformat(), ""
    return (start if start > today else end - timedelta(days=1)).isoformat(), found["words"]


class Ask:
    def __init__(self, core: Core, library: Library, search: Search, checks):
        self.core, self.library, self.search, self.checks = core, library, search, checks

    def notices(self, hits: list[dict], dept: str, day: str) -> list[dict]:
        """What code knows about the clauses that were found. n = number of the source."""
        out, today = [], self.library.today().isoformat()
        everything = self.library.visible(dept)
        now = {d["family"]: d for d in self.library.in_force(dept, today)}
        for n, h in enumerate(hits, 1):
            coming = min((d for d in everything if d["family"] == h["family"] and not d["withdrawn"] and d["effective"] > max(day, today)), key=lambda d: d["effective"], default=None)
            if coming and day >= today and (other := self._same_clause(h, coming)) is not None and other["text"] != h["text"]:
                out.append({"code": "coming", "n": n, "date": coming["effective"], "words": revisions.words(h["text"], other["text"]), "doc": coming["title"], "version": coming["version"], "doc_id": coming["id"]})
            if day < today:
                current = now.get(h["family"])
                if current is None:
                    out.append({"code": "ended", "n": n, "doc": h["title"]})
                elif current["id"] != h["doc_id"] and (other := self._same_clause(h, current)) is not None and other["text"] != h["text"]:
                    out.append({"code": "changed_since", "n": n, "date": current["effective"], "words": revisions.words(h["text"], other["text"]), "doc_id": current["id"]})
            for f in self.checks.conflicts_of(h["sha"], dept) if day == today else []:
                out.append({"code": "conflict", "n": n, **f})
        return out

    def _same_clause(self, row: dict, doc: dict) -> dict | None:
        old = self.search.rows([self.library.get(row["doc_id"])])
        for a, b in revisions.pair(old, self.search.rows([doc])):
            if a and b and a["clause"] == row["clause"]:
                return b
        return None

    def stream(self, question: str, dept: str, day: str = "", lang: str = "en", confirmed: bool = False) -> Iterator[dict]:
        today = self.library.today()
        words = ""
        if not day:
            day, words = day_of(question, today, self.core.settings["fiscal_start"])
        docs = self.library.in_force(dept, day)
        wanted = question if self.core.embedder.available() else answer.same_language(self.core.gateway, question, [r["text"] for r in self.search.rows(docs)])
        found = self.search.run(wanted, docs, READ)
        hits = found["hits"]
        yield {"type": "valid", "day": day, "words": words, "today": day == today.isoformat(), "by": found["by"], "problem": found["problem"], "docs": len(docs)}
        last, dropped = None, False
        extra = "" if day == today.isoformat() else answer.said({"ja": f"\n（【資料】は、質問の時点である {day} に有効な規程です。この日のこととして答えてください。）", "en": f"\n(The sources are the rules valid on {day}, the time the question is about. Answer for that day.)"}, lang)
        nearest = "" if len(hits) < 2 or found["by"] != "meaning" else answer.said({"ja": "\n（[1] が、質問にいちばん近い条文です。[1] に答えがあるかを、先に確かめてください。）", "en": "\n([1] is the clause nearest to the question. Check first whether [1] has the answer.)"}, lang)
        for event in answer.stream(self.core.gateway, hits, question + extra + nearest, FEATURE, lang=lang, role=ROLE, shape=SHAPE,
                                   keep=("doc_id", "clause", "no", "number", "page", "effective", "title"), local_only=any(h["level"] == "confidential" for h in hits), confirmed=confirmed, max_tokens=400):
            last, dropped = event["type"], bool(event.get("dropped"))
            yield event
            if last == "sources":
                yield {"type": "notices", "notices": self.notices(hits, dept, day)}
        if last == "not_found" and not dropped and day == today.isoformat():
            self.library.miss(dept, question)
        ended = self._ended(question, dept, day, hits)
        if ended:
            yield ended

    def _ended(self, question: str, dept: str, day: str, hits: list[dict]) -> dict | None:
        """A document that is over fits better than everything that is valid: say so instead of being silent about it."""
        everything = self.library.visible(dept)
        over = [d for d in everything if d["expires"] and d["expires"] < day and not d["withdrawn"]]
        if not over or not self.core.embedder.available():
            return None
        best = self.search.run(question, over, 1)["hits"]
        if best and best[0]["score"] > (hits[0]["score"] if hits else 0) + .01:
            d = next(x for x in over if x["id"] == best[0]["doc_id"])
            return {"type": "ended", "doc": d["title"], "doc_id": d["id"], "expires": d["expires"], "heading": best[0]["heading"]}
        return None
