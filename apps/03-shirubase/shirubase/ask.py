"""Question -> the clauses that are valid on the day in question -> answer with sources.

The model only writes the answer. Which version is valid, whether it will change soon and whether another regulation
says something else is found by code and shown next to the answer.
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import date, timedelta

from ai_core import answer, periods, regulation
from ai_core.core import Core

from . import revisions
from .library import Library
from .search import Search

FEATURE = "ask_rules"
READ = 4            # clauses that the model reads
SHAPE = ("2文以内で答える。最初の文で、聞かれたこと（数字、できるかどうか、だれに言うか）に答える。前置きは書かない。\n"
         "9. 質問はくだけた言葉、条文はかたい言葉で書かれている。言い方が違っても、同じことを指していれば、その条文で答える（例：「上の人」は所属長、「クルマ」は社用車）。\n"
         "10. 条文にないことを「できません」「必要ありません」と決めつけない。似た条文があっても、聞かれたことそのものが書かれていなければ、5のとおりに書く。")


_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_ENGLISH = re.compile(r"\b(last|next|in|since|from)\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?(?:\s+(?:of\s+)?(\d{4}|last year|next year))?\b", re.I)


def _english(q: str, today: date) -> tuple[date, str] | None:
    """「last December」「in March 2025」: the first day of that month"""
    m = _ENGLISH.search(q)
    if not m:
        return None
    month, year = _MONTHS.index(m[2][:3].lower()) + 1, (m[3] or "").lower()
    if year.isdigit():
        y = int(year)
    elif year:
        y = today.year + (1 if year.startswith("next") else -1)
    else:
        y = today.year + (month <= today.month if m[1].lower() == "next" else -(month >= today.month) if m[1].lower() == "last" else 0)
    return date(y, month, 1), m.group()


def day_of(question: str, today: date, fiscal: int = 4) -> tuple[str, str]:
    """(day whose rules apply, the words that say so). 「去年の12月に出張した」 needs the regulation of that time."""
    q = regulation.norm(question)
    if m := re.search(r"来年度|明年度|下一?年度|下个年度|next (?:fiscal|business) year", q, re.I):
        return date(periods.fiscal_year(today, fiscal) + 1, fiscal, 1).isoformat(), m.group()
    if (m := re.search(r"(?:来年|明年)の?(\d{1,2})月", q)) and 1 <= int(m[1]) <= 12:
        return date(today.year + 1, int(m[1]), 1).isoformat(), m.group()
    if m := re.search(r"来月|下个?月|next month", q, re.I):
        return periods.add_months(today, 1).isoformat(), m.group()
    if m := re.search(r"来年|明年|next year", q, re.I):
        return date(today.year + 1, 1, 1).isoformat(), m.group()
    if named := _english(q, today):
        start, words = named
        end = periods.add_months(start, 1)
        return (today if start <= today < end else start if start > today else end - timedelta(days=1)).isoformat(), "" if start <= today < end else words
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

    def stream(self, question: str, dept: str, day: str = "", lang: str = "ja", confirmed: bool = False) -> Iterator[dict]:
        today = self.library.today()
        words = ""
        if not day:
            day, words = day_of(question, today, self.core.settings["fiscal_start"])
        docs = self.library.in_force(dept, day)
        wanted = question
        if lang != "ja" and not re.search(r"[ぁ-んァ-ヶ]", question) and not self.core.embedder.available():
            wanted = answer.to_japanese(self.core.gateway, question)
        found = self.search.run(wanted, docs, READ)
        hits = found["hits"]
        yield {"type": "valid", "day": day, "words": words, "today": day == today.isoformat(), "by": found["by"], "problem": found["problem"], "docs": len(docs)}
        last, dropped = None, False
        extra = "" if day == today.isoformat() else {"ja": f"\n（【資料】は、質問の時点である {day} に有効な規程です。この日のこととして答えてください。）", "zh": f"\n（【資料】是提问所指的{day}有效的规程，请按这一天回答。）", "en": f"\n(The texts are the rules valid on {day}, the time the question is about. Answer for that day.)"}.get(lang, "")
        nearest = "" if len(hits) < 2 or found["by"] != "meaning" else {"ja": "\n（[1] が、質問にいちばん近い条文です。[1] に答えがあるかを、先に確かめてください。）", "zh": "\n（[1]是与问题最接近的条文，请先确认[1]中是否有答案。）", "en": "\n([1] is the clause nearest to the question. Check first whether [1] has the answer.)"}.get(lang, "")
        for event in answer.stream(self.core.gateway, hits, question + extra + nearest, FEATURE, lang=lang, role="社内規程の案内係", shape=SHAPE,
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
