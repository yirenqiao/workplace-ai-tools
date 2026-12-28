"""The workbooks that were handed in, what was found out about them, and the comparisons.

The files stay as they came, in a folder of their own per macro. Everything the program finds out can be worked out again
from the file; only what people wrote (notes, answers about the rules) and the comparisons are kept in the database.
"""
from __future__ import annotations

import datetime as dt
import json
import shutil
import sqlite3
import threading
import zipfile
from contextlib import closing
from pathlib import Path

from ai_core import sensitivity
from ai_core.errors import AIError
from ai_core.files import MAX_BYTES, check_zip
from ai_core.paths import data_dir

from . import extract
from .vba_runtime import REGIONS

SAMPLES = Path(__file__).resolve().parent / "sample_data"
SAMPLE_FILES = ("Monthly sales summary.xlsm", "Invoices.xlsm", "Membership list.xlsm")
RECORDED = {"after": "Monthly sales summary - after the run.xlsx", "rewritten": "Monthly sales summary - rewritten.xlsx"}          # both belong to the first sample
SAMPLE_DAY = "2026-12-01"
NOTES = ("purpose", "owner", "when", "contact", "memo")
_DB = """
CREATE TABLE IF NOT EXISTS macros (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, file TEXT NOT NULL, level TEXT NOT NULL DEFAULT 'internal', added TEXT NOT NULL, sample INTEGER NOT NULL DEFAULT 0,
  allowed INTEGER NOT NULL DEFAULT 0, notes TEXT NOT NULL DEFAULT '{}', rules TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS runs (id INTEGER PRIMARY KEY AUTOINCREMENT, macro INTEGER NOT NULL, at TEXT NOT NULL, entry TEXT NOT NULL, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
"""


def now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


class Shelf:
    def __init__(self, folder: Path | None = None):
        self.folder = folder or data_dir() / "macrorescue"
        self.folder.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        with self._open() as db:
            db.executescript(_DB)
            if "region" not in {r["name"] for r in db.execute("PRAGMA table_info(macros)")}:          # '' = as the code suggests
                db.execute("ALTER TABLE macros ADD COLUMN region TEXT NOT NULL DEFAULT ''")
            first = db.execute("SELECT 1 FROM meta WHERE k='samples'").fetchone() is None
        if first:
            self.load_samples()

    def _open(self):
        db = sqlite3.connect(self.folder / "macrorescue.db", timeout=10)
        db.row_factory = sqlite3.Row
        return closing(db)

    def place(self, macro_id: int) -> Path:
        return self.folder / "files" / str(int(macro_id))

    # -- samples ------------------------------------------------------------------------------------------------
    def load_samples(self) -> None:
        self.remove_samples()
        for name in SAMPLE_FILES:
            self.add(name, (SAMPLES / name).read_bytes(), sample=True)
        with self._open() as db:
            db.execute("INSERT OR REPLACE INTO meta VALUES ('samples','1')")
            db.commit()

    def remove_samples(self) -> None:
        for m in self.all():
            if m["sample"]:
                self.delete(m["id"])

    # -- macros ---------------------------------------------------------------------------------------------------
    def add(self, name: str, raw: bytes, sample: bool = False) -> dict:
        name = Path(name.replace("\\", "/")).name.strip() or "macro.xlsm"
        kind = Path(name).suffix.lower()
        if kind not in extract.KINDS:
            raise AIError("macro_type", kinds=" ".join(sorted(extract.KINDS)))
        if len(raw) > MAX_BYTES:
            raise AIError("doc_too_big", mb=MAX_BYTES // 1024 ** 2)
        if raw[:2] == b"PK":
            try:
                check_zip(raw)
            except zipfile.BadZipFile as exc:
                raise AIError("macro_broken") from exc
        with self._lock, self._open() as db:
            macro_id = db.execute("INSERT INTO macros (title,file,added,sample,allowed) VALUES (?,?,?,?,?)", (Path(name).stem, "source" + kind, now(), int(sample), int(sample))).lastrowid
            folder = self.place(macro_id)
            shutil.rmtree(folder, ignore_errors=True)
            folder.mkdir(parents=True)
            (folder / f"source{kind}").write_bytes(raw)
            try:
                found = extract.read(folder / f"source{kind}")
            except extract.MacroFileError as exc:
                shutil.rmtree(folder, ignore_errors=True)
                raise AIError(f"macro_{exc.code}") from exc
            db.execute("UPDATE macros SET allowed=? WHERE id=?", (int(sample or not found.locked), macro_id))
            db.commit()
        return self.get(macro_id)

    def _row(self, r: sqlite3.Row) -> dict:
        return {**dict(r), "sample": bool(r["sample"]), "allowed": bool(r["allowed"]), "notes": json.loads(r["notes"]), "rules": json.loads(r["rules"])}

    def all(self) -> list[dict]:
        with self._open() as db:
            return [self._row(r) for r in db.execute("SELECT * FROM macros ORDER BY sample, CASE sample WHEN 1 THEN id ELSE -id END")]

    def get(self, macro_id: int) -> dict:
        with self._open() as db:
            r = db.execute("SELECT * FROM macros WHERE id=?", (macro_id,)).fetchone()
        if r is None:
            raise AIError("macro_missing")
        return self._row(r)

    def source(self, macro_id: int) -> Path:
        return self.place(macro_id) / self.get(macro_id)["file"]

    def update(self, macro_id: int, changes: dict) -> dict:
        with self._lock:            # two answers at the same moment: both are kept
            return self._update(macro_id, changes)

    def _update(self, macro_id: int, changes: dict) -> dict:
        m = self.get(macro_id)
        new = {}
        if "title" in changes:
            new["title"] = changes["title"].strip()[:120] or m["title"]
        if "level" in changes:
            if changes["level"] not in sensitivity.LEVELS or changes["level"] == "public":
                raise AIError("bad_input")
            new["level"] = changes["level"]
        if "region" in changes:
            if changes["region"] not in REGIONS:
                raise AIError("bad_input")
            new["region"] = changes["region"]
        if changes.get("allowed"):
            new["allowed"] = 1
        if "notes" in changes:
            new["notes"] = json.dumps({**m["notes"], **{k: str(v)[:3000] for k, v in changes["notes"].items() if k in NOTES}}, ensure_ascii=False)
        if "rule" in changes:
            r = changes["rule"]
            if r["state"] not in ("", "valid", "old", "ask"):
                raise AIError("bad_input")
            m["rules"][r["key"][:32]] = {"state": r["state"], "memo": r["memo"][:500]}
            new["rules"] = json.dumps(m["rules"], ensure_ascii=False)
        if new:
            with self._open() as db:
                db.execute(f"UPDATE macros SET {','.join(k + '=?' for k in new)} WHERE id=?", (*new.values(), macro_id))
                db.commit()
        return self.get(macro_id)

    def delete(self, macro_id: int) -> None:
        self.get(macro_id)
        with self._lock, self._open() as db:
            db.execute("DELETE FROM runs WHERE macro=?", (macro_id,))
            db.execute("DELETE FROM macros WHERE id=?", (macro_id,))
            db.commit()
        shutil.rmtree(self.place(macro_id), ignore_errors=True)

    # -- comparisons ------------------------------------------------------------------------------------------------
    def new_run(self, macro_id: int, entry: str) -> tuple[int, Path]:
        with self._lock, self._open() as db:
            run_id = db.execute("INSERT INTO runs (macro,at,entry,data) VALUES (?,?,?,'{}')", (macro_id, now(), entry)).lastrowid
            db.commit()
        folder = self.place(macro_id) / f"run{run_id}"
        folder.mkdir(parents=True, exist_ok=True)
        return run_id, folder

    def save_run(self, run_id: int, data: dict) -> None:
        with self._lock, self._open() as db:
            db.execute("UPDATE runs SET data=? WHERE id=?", (json.dumps(data, ensure_ascii=False), run_id))
            db.commit()

    def drop_run(self, macro_id: int, run_id: int) -> None:
        with self._lock, self._open() as db:
            db.execute("DELETE FROM runs WHERE id=? AND macro=?", (run_id, macro_id))
            db.commit()
        shutil.rmtree(self.place(macro_id) / f"run{run_id}", ignore_errors=True)

    def runs(self, macro_id: int) -> list[dict]:
        with self._open() as db:
            return [{"id": r["id"], "at": r["at"], "entry": r["entry"], **json.loads(r["data"])} for r in db.execute("SELECT * FROM runs WHERE macro=? AND data<>'{}' ORDER BY id DESC", (macro_id,))]

    def run_file(self, macro_id: int, run_id: int, which: str) -> Path:
        self.get(macro_id)
        path = self.place(macro_id) / f"run{int(run_id)}" / f"{which}.xlsx"
        if which not in ("old", "new", "before") or not path.is_file():
            raise AIError("macro_missing")
        return path
