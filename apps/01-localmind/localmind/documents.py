"""Documents: storing them, splitting them into passages, searching them."""
from __future__ import annotations

import hashlib
import sqlite3
import threading
from contextlib import closing
from datetime import datetime
from pathlib import Path

from ai_core import sensitivity
from ai_core.errors import AIError
from ai_core.files import MAX_BYTES, SUFFIXES, read_file
from ai_core.passages import split
from ai_core.paths import data_dir
from ai_core.textindex import TextIndex

SAMPLES = Path(__file__).resolve().parent / "sample_data"
MIN_COVERAGE = 0.30     # below this share of the question's words the documents do not cover it

_DB = """
CREATE TABLE IF NOT EXISTS docs (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, level TEXT NOT NULL,
  text TEXT NOT NULL, sha TEXT NOT NULL UNIQUE, added TEXT NOT NULL, sample INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
"""


class Documents:
    def __init__(self, path: Path | None = None):
        self.path = path or data_dir() / "localmind.db"
        self._lock = threading.RLock()
        self._index: TextIndex | None = None
        self._passages: list[dict] = []
        with self._open() as db:
            db.executescript(_DB)
            first = db.execute("SELECT 1 FROM meta WHERE k='samples'").fetchone() is None
        if first:
            self.load_samples()

    def _open(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        return closing(db)

    def load_samples(self) -> None:
        for file in sorted(SAMPLES.iterdir()):
            if file.suffix in SUFFIXES:
                try:
                    self.add(file.name, file.read_bytes(), sample=True)
                except AIError as exc:
                    if exc.code != "doc_duplicate":
                        raise
        with self._open() as db:
            db.execute("INSERT OR REPLACE INTO meta VALUES ('samples', '1')")
            db.commit()

    # -- changes ---------------------------------------------------------------
    def add(self, name: str, raw: bytes, level: str | None = None, sample: bool = False) -> dict:
        """The level is proposed by rules; the user can change it afterwards."""
        name = Path(name.replace("\\", "/")).name[:200] or "document"
        text = read_file(name, raw)
        if level not in sensitivity.LEVELS:
            level = sensitivity.classify(f"{name}\n{text}", floor="internal")["level"]
        sha = hashlib.sha256(raw).hexdigest()
        with self._lock, self._open() as db:
            try:
                cur = db.execute("INSERT INTO docs (name,level,text,sha,added,sample) VALUES (?,?,?,?,?,?)",
                                 (name, level, text, sha, datetime.now().isoformat(timespec="seconds"), int(sample)))
                db.commit()
            except sqlite3.IntegrityError as exc:
                raise AIError("doc_duplicate") from exc
            self._index = None
            return self.get(cur.lastrowid)

    def set_level(self, doc_id: int, level: str) -> dict:
        if level not in sensitivity.LEVELS:
            raise AIError("bad_setting", name="level")
        with self._lock, self._open() as db:
            db.execute("UPDATE docs SET level=? WHERE id=?", (level, doc_id))
            db.commit()
            self._index = None
        return self.get(doc_id)

    def delete(self, doc_id: int) -> None:
        with self._lock, self._open() as db:
            db.execute("DELETE FROM docs WHERE id=?", (doc_id,))
            db.commit()
            self._index = None

    # -- reading ----------------------------------------------------------------
    def list(self) -> list[dict]:
        with self._open() as db:
            return [dict(r) for r in db.execute(
                "SELECT id,name,level,length(text) AS chars,added,sample FROM docs ORDER BY id")]

    def get(self, doc_id: int, full: bool = False) -> dict:
        with self._open() as db:
            row = db.execute("SELECT * FROM docs WHERE id=?", (doc_id,)).fetchone()
        if row is None:
            raise AIError("doc_missing")
        doc = dict(row)
        doc["chars"] = len(doc["text"])
        if not full:
            doc.pop("text")
        return doc

    def passages(self) -> list[dict]:
        self._build()
        return self._passages

    def _build(self) -> TextIndex:
        with self._lock:
            if self._index is None:
                with self._open() as db:
                    docs = [dict(r) for r in db.execute("SELECT id,name,level,text FROM docs ORDER BY id")]
                self._passages = [{"doc_id": d["id"], "doc": d["name"], "level": d["level"], **p}
                                  for d in docs for p in split(d["text"])]
                self._index = TextIndex([p["text"] for p in self._passages],
                                        [f"{Path(p['doc']).stem} {p['heading']}" for p in self._passages])
            return self._index

    def search(self, query: str, top_k: int = 4, max_level: str = "confidential", least: float = MIN_COVERAGE) -> list[dict]:
        with self._lock:
            index = self._build()
            hits = index.search(query, top_k * 4)
            limit = sensitivity.LEVELS.index(max_level)
            out = [dict(self._passages[h["index"]], score=h["score"], coverage=h["coverage"]) for h in hits
                   if sensitivity.LEVELS.index(self._passages[h["index"]]["level"]) <= limit]
        best = out[0]["score"] if out else 0
        # weak hits are left out: they cost reading time and tempt small models into wrong answers
        return [p for p in out if p["coverage"] >= least and p["score"] >= best * 0.35][:top_k]
