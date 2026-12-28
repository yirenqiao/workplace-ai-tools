"""Finds clauses: by meaning when the search model is installed, by words otherwise.

The access rule comes first. The index of a department is built from its own clauses only, so not even the weight of a
word can tell anything about a document that it may not see.
"""
from __future__ import annotations

import re
import threading
from array import array
from collections import OrderedDict

from ai_core import regulation, words_en
from ai_core.core import Core
from ai_core.embed import similarity
from ai_core.errors import AIError
from ai_core.textindex import TextIndex

from . import references
from .library import Library

WORDS = .04             # what the word search adds to the meaning (0..1): decides between two equally near clauses
NEAR = .10              # clauses that are this much further away than the best one are left out
MIN_COVERAGE = .30
_WHERE = re.compile(r"\b(?:section|clause|paragraph|article|rule|point)\s+(?P<no>\d{1,2}(?:\.\d{1,2})*)|\b(?P<app>(?:appendix|annex|schedule)\s+(?:[a-z]|\d{1,2}))\b|第\s*(?P<ja>[0-9一二三四五六七八九十百]+)\s*条(?:\s*の\s*(?P<sub>[0-9]+))?|(?<![\d.£:])(?P<alone>\d{1,2}\.\d{1,2})(?![\d.]|\s?[ap]m)", re.I)


def named(d: dict) -> str:
    """The document with its version: "Travel and Expenses Policy (version 5)", 「出張旅費規程（第5版）」"""
    if not d["version"]:
        return d["title"]
    return f"{d['title']} ({'version ' if d['version'][0].isdigit() else ''}{d['version']})" if words_en.is_english(d["title"]) else f"{d['title']}（{d['version']}）"


class Search:
    def __init__(self, core: Core, library: Library):
        self.core, self.library = core, library
        self._cache: OrderedDict[tuple, tuple[list[dict], TextIndex]] = OrderedDict()
        self._lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self.progress: dict = {"state": "idle", "done": 0, "total": 0}

    # -- what may be searched ---------------------------------------------------------------------------
    def rows(self, docs: list[dict]) -> list[dict]:
        """Clauses with what is needed to cite them."""
        by_id = {d["id"]: d for d in docs}
        out = []
        for c in self.library.clauses(list(by_id)):
            d = by_id[c["doc"]]
            out.append({"clause": c["id"], "doc_id": d["id"], "doc": named(d), "title": d["title"], "number": d["number"], "family": d["family"],
                        "level": d["level"], "no": c["no"], "heading": regulation.label(c), "topic": c["heading"] or words_en.is_english(c["chapter"]) and c["chapter"].split(" > ")[-1] or "", "chapter": c["chapter"], "page": c["page"], "text": c["text"], "sha": c["sha"], "effective": d["effective"]})
        return out

    def _index(self, docs: list[dict]) -> tuple[list[dict], TextIndex]:
        key = (self.library.changed, tuple(sorted(d["id"] for d in docs)))
        with self._lock:
            if key not in self._cache:
                rows = self.rows(docs)
                self._cache[key] = rows, TextIndex([r["text"] for r in rows], [f"{r['title']} {r['chapter']} {r['topic']}" for r in rows])
                while len(self._cache) > 12:
                    self._cache.popitem(last=False)
            self._cache.move_to_end(key)
            return self._cache[key]

    # -- vectors ------------------------------------------------------------------------------------------------
    def vectors(self, rows: list[dict], make: bool = True) -> dict[str, array]:
        """sha -> vector. Texts that have none yet get one; the same text is never calculated twice."""
        model = self.core.settings["search_model"]
        with self.library._open() as db:
            have = {r["sha"]: array("f", r["v"]) for r in db.execute("SELECT sha, v FROM vectors WHERE model=?", (model,))}
        missing = list({r["sha"]: r for r in rows if r["sha"] not in have}.values())
        if missing and make:
            self.progress.update(done=0, total=len(missing))
            for i in range(0, len(missing), 32):
                part = missing[i:i + 32]
                new = self.core.embedder.documents([(r["title"], f"{r['heading']}\n{r['text']}") for r in part])
                with self.library._open() as db:
                    db.executemany("INSERT OR REPLACE INTO vectors VALUES (?,?,?)", [(r["sha"], model, v.tobytes()) for r, v in zip(part, new)])
                    db.commit()
                have.update({r["sha"]: v for r, v in zip(part, new)})
                self.progress.update(done=min(i + 32, len(missing)), total=len(missing))
        return have

    def prepare(self) -> None:
        """Vectors for everything new, in the background."""
        if not self.core.embedder.available() or self._thread and self._thread.is_alive():
            return

        def work() -> None:
            self.progress = {"state": "running", "done": 0, "total": 0}
            try:
                self.vectors(self.rows(self.library.all()))
                self.progress = {"state": "done", "done": 0, "total": 0}
            except AIError as exc:
                self.progress = {"state": "error", "error": exc.as_dict(), "done": 0, "total": 0}
        self._thread = threading.Thread(target=work, daemon=True)
        self._thread.start()

    def busy(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    # -- search ------------------------------------------------------------------------------------------------------
    def run(self, question: str, docs: list[dict], top: int = 5) -> dict:
        """{"hits": [row + score], "by": "meaning" | "words", "problem": code or ""}; docs: what this person may see and what is valid."""
        rows, index = self._index(docs)
        if not rows:
            return {"hits": [], "by": "words", "problem": ""}
        found = index.search(question, 60)
        best = found[0]["score"] if found else 1
        words = {h["index"]: (h["score"] / best) * h["coverage"] for h in found}
        named = self._named(question, rows)
        problem = ""
        if self.core.embedder.available():
            try:
                vectors, q = self.vectors(rows), self.core.embedder.query(question)
                scored = sorted(((similarity(q, vectors[r["sha"]]) + WORDS * words.get(i, 0) + named.get(i, 0), i) for i, r in enumerate(rows)), reverse=True)
                hits = [dict(rows[i], score=round(s, 4)) for s, i in scored[:top] if s >= scored[0][0] - NEAR]
                return {"hits": hits, "by": "meaning", "problem": ""}
            except AIError as exc:
                problem = exc.code
        scored = sorted([*((h["score"] / best + named.get(h["index"], 0), h["index"], h["coverage"]) for h in found), *((s + 1, i, 1.0) for i, s in named.items() if i not in words and s == 1)], reverse=True)
        hits = [dict(rows[i], score=round(s, 4)) for s, i, coverage in scored if (coverage >= MIN_COVERAGE or i in named) and s >= .35][:top]
        return {"hits": hits, "by": "words", "problem": problem}

    @staticmethod
    def _named(question: str, rows: list[dict]) -> dict[int, float]:
        """"Section 7.2 of the Travel and Expenses Policy" is not a search but an address. "Section 7" is all of its paragraphs."""
        q, out = regulation.norm(question).casefold(), {}
        numbers = {f"第{regulation.number(m['ja'])}条" + (f"の{regulation.number(m['sub'])}" if m["sub"] else "") if m["ja"] else (m["no"] or m["alone"] or m["app"]).title() for m in _WHERE.finditer(q)}
        for i, r in enumerate(rows):
            title = regulation.norm(r["title"]).casefold() in q or r["number"] and regulation.norm(r["number"]).casefold() in q
            if title and any(references.clause(no, [r]) for no in numbers):
                out[i] = 1.0
            elif title and not numbers:
                out[i] = .03
        return out
