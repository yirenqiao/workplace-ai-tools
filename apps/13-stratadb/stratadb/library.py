"""The texts that StrataDB itself answers from. Every change of a text takes the answers that came from it out of use."""
from __future__ import annotations

import json
from datetime import datetime

from ai_core import passages
from ai_core.embed import similarity
from ai_core.errors import AIError
from ai_core.textindex import TextIndex

from .memory import Memory, _new_id, _now, passage_id

READERS = ("all", "hr")          # who may read a text
PEOPLE = {"staff": {"all"}, "hr": {"all", "hr"}}          # as whom a person asks
READ = 4


class Library:
    def __init__(self, memory: Memory, core):
        self.memory, self.core = memory, core

    def docs(self) -> list[dict]:
        return sorted((json.loads(v) for _, v in self.memory.store.scan(b"d:")), key=lambda d: d["title"])

    def doc(self, did: str) -> dict:
        raw = self.memory.store.get(f"d:{did}".encode())
        if not raw:
            raise AIError("doc_missing")
        return json.loads(raw)

    @staticmethod
    def rows(d: dict) -> list[dict]:
        level = "confidential" if d["readers"] == "hr" else "internal"
        return [{"id": passage_id(d["title"], p["heading"], p["text"]), "doc_id": d["id"], "doc": d["title"], "heading": p["heading"], "text": p["text"], "level": level} for p in passages.split(d["text"])]

    def save(self, title: str, text: str, readers: str, did: str = "", when: datetime | None = None, sample: bool = False) -> dict:
        title, text = title.strip(), text.replace("\r\n", "\n").strip()
        if not title or not text or readers not in READERS:
            raise AIError("bad_input")
        old = self.doc(did) if did else None
        d = {"id": did or _new_id(), "title": title, "text": text, "readers": readers, "at": (when or _now()).isoformat(), "sample": sample}
        new = {r["id"]: r for r in self.rows(d)}
        if not new:
            raise AIError("doc_empty")
        self.memory._put([(f"d:{d['id']}", d), *self.memory._first_seen(list(new.values()), when or _now())])
        gone = {r["id"] for r in self.rows(old)} if old and (old["title"], old["text"]) != (title, text) else set()
        return {"doc": d, "outdated": self.memory.outdate(gone) if gone else 0}

    def remove(self, did: str) -> int:
        d = self.doc(did)
        self.memory._put([(f"d:{did}", None)])
        return self.memory.outdate({r["id"] for r in self.rows(d)}, "source_gone")

    def readable(self, person: str) -> list[dict]:
        may = PEOPLE.get(person, PEOPLE["staff"])
        return [r for d in self.docs() if d["readers"] in may for r in self.rows(d)]

    def search(self, question: str, rows: list[dict], lang: str) -> list[dict]:
        """By meaning when the search model is there, otherwise by words. Only among what this person may read."""
        if not rows:
            return []
        words = {h["index"]: h for h in TextIndex([r["text"] for r in rows], [f"{r['doc']} {r['heading']}" for r in rows]).search(question, 20)}
        if self.core.embedder.available():
            try:
                have = {r["id"]: self.memory.store.get(f"w:{r['id']}".encode()) for r in rows}
                new = [r for r in rows if not have[r["id"]]]
                if new:
                    made = self.core.embedder.documents([(r["doc"], f"{r['heading']}\n{r['text']}") for r in new])
                    self.memory._put([(f"w:{r['id']}", v.tobytes(), 400) for r, v in zip(new, made, strict=True)])
                    have |= {r["id"]: v.tobytes() for r, v in zip(new, made, strict=True)}
                from array import array
                q = self.core.embedder.query(question)
                scored = sorted(((similarity(q, array("f", have[r["id"]])) + .04 * words.get(i, {"coverage": 0})["coverage"], i) for i, r in enumerate(rows)), reverse=True)
                best = scored[0][0]
                return [rows[i] for s, i in scored[:READ] if s >= best - .12]
            except AIError:
                pass
        return [rows[i] for i, h in list(words.items())[:READ] if h["coverage"] >= .25]
