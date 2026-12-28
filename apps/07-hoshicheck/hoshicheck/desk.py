"""What is kept: the self-assessments (one per company or unit), their papers, the decisions people made, and the sealed sheets.

What the program finds out is worked out again from the papers whenever they change; it is never stored as if it were a decision.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import shutil
import sqlite3
import threading
from collections import OrderedDict
from contextlib import closing
from pathlib import Path

from ai_core import sensitivity
from ai_core.errors import AIError
from ai_core.files import MAX_BYTES, SUFFIXES, read_file
from ai_core.paths import data_dir

from . import official, pcs, reading, specs
from .judge import Material

SAMPLES = Path(__file__).resolve().parent / "sample_data"
STATES = ("", "ok", "ng", "out")
_DB = """
CREATE TABLE IF NOT EXISTS projects (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, sample INTEGER NOT NULL DEFAULT 0, added TEXT NOT NULL, base TEXT NOT NULL DEFAULT '', target TEXT NOT NULL DEFAULT '',
  hours REAL NOT NULL DEFAULT 4, about TEXT NOT NULL DEFAULT '{}', scope TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS papers (id INTEGER PRIMARY KEY AUTOINCREMENT, project INTEGER NOT NULL, name TEXT NOT NULL, kind TEXT NOT NULL, level TEXT NOT NULL, added TEXT NOT NULL, sha TEXT NOT NULL, size INTEGER NOT NULL, text TEXT NOT NULL, source TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS papers_of ON papers (project);
CREATE TABLE IF NOT EXISTS answers (project INTEGER NOT NULL, key TEXT NOT NULL, state TEXT NOT NULL DEFAULT '', reason TEXT NOT NULL DEFAULT '', answers TEXT NOT NULL DEFAULT '{}', memo TEXT NOT NULL DEFAULT '', owner TEXT NOT NULL DEFAULT '', due TEXT NOT NULL DEFAULT '',
  hint TEXT NOT NULL DEFAULT '', at TEXT NOT NULL, PRIMARY KEY (project, key));
CREATE TABLE IF NOT EXISTS sealed (id INTEGER PRIMARY KEY AUTOINCREMENT, project INTEGER NOT NULL, name TEXT NOT NULL, sha TEXT NOT NULL, size INTEGER NOT NULL, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
"""
ABOUT = ("company", "address", "unit", "range", "declarer", "note")


def now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


class Desk:
    def __init__(self, folder: Path | None = None):
        self.folder = folder or data_dir() / "hoshicheck"
        self.folder.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._cache: OrderedDict = OrderedDict()
        with self._open() as db:
            db.executescript(_DB)
            first = db.execute("SELECT 1 FROM meta WHERE k='samples'").fetchone() is None
        if first and (SAMPLES / "project.json").is_file():
            self.load_samples()

    def _open(self):
        db = sqlite3.connect(self.folder / "hoshicheck.db", timeout=10)
        db.row_factory = sqlite3.Row
        return closing(db)

    # -- the questions ---------------------------------------------------------------------------------------
    def sheet(self) -> dict:
        """The official sheet: the one that came with the program, or a newer one that the user has read in."""
        own = self.folder / "sheet.xlsx"
        key = ("sheet", own.stat().st_mtime_ns if own.is_file() else 0)
        with self._lock:
            if key not in self._cache:
                self._cache[key] = official.parse(own.read_bytes()) if own.is_file() else official.bundled()
            return self._cache[key]

    def sheet_bytes(self) -> bytes:
        own = self.folder / "sheet.xlsx"
        return own.read_bytes() if own.is_file() else official.SHEET.read_bytes()

    def new_sheet(self, name: str, raw: bytes) -> dict:
        if len(raw) > MAX_BYTES:
            raise AIError("doc_too_big", mb=MAX_BYTES // 1024 ** 2)
        change = official.difference(official.parse(raw))
        (self.folder / "sheet.xlsx").write_bytes(raw)
        with self._lock, self._open() as db:
            db.execute("INSERT OR REPLACE INTO meta VALUES ('sheet', ?)", (json.dumps({"name": name[:120], "at": now(), **change}, ensure_ascii=False),))
            db.commit()
        return self.sheet_info()

    def old_sheet(self) -> dict:
        (self.folder / "sheet.xlsx").unlink(missing_ok=True)
        with self._lock, self._open() as db:
            db.execute("DELETE FROM meta WHERE k='sheet'")
            db.commit()
        return self.sheet_info()

    def sheet_info(self) -> dict:
        with self._open() as db:
            row = db.execute("SELECT v FROM meta WHERE k='sheet'").fetchone()
        s = self.sheet()
        return {**official.SOURCE, "requirements": len({c["req"] for c in s["checks"]}), "criteria": len({c["no"] for c in s["checks"]}), "checks": len(s["checks"]), "questions": sum(len(c["questions"]) for c in s["checks"]), "own": json.loads(row[0]) if row else None}

    # -- samples --------------------------------------------------------------------------------------------------
    def load_samples(self) -> None:
        self.remove_samples()
        info = json.loads((SAMPLES / "project.json").read_text(encoding="utf-8"))
        pid = self.new_project(info["name"], sample=True)["id"]
        self.change_project(pid, {k: info[k] for k in ("base", "target", "hours", "about", "scope") if k in info})
        for path in sorted((SAMPLES / "files").iterdir()):
            self.add_paper(pid, path.name, path.read_bytes())
        for key, value in info.get("answers", {}).items():
            self.answer(pid, key, value)
        with self._open() as db:
            db.execute("INSERT OR REPLACE INTO meta VALUES ('samples','1')")
            db.commit()

    def remove_samples(self) -> None:
        for p in self.projects():
            if p["sample"]:
                self.delete_project(p["id"])

    # -- projects ----------------------------------------------------------------------------------------------------
    @staticmethod
    def _project(r: sqlite3.Row) -> dict:
        return {**dict(r), "sample": bool(r["sample"]), "about": json.loads(r["about"]), "scope": json.loads(r["scope"])}

    def projects(self) -> list[dict]:
        with self._open() as db:
            return [self._project(r) for r in db.execute("SELECT * FROM projects ORDER BY sample, id DESC")]

    def project(self, pid: int) -> dict:
        with self._open() as db:
            r = db.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
        if r is None:
            raise AIError("project_missing")
        return self._project(r)

    def new_project(self, name: str, sample: bool = False) -> dict:
        name = name.strip()[:80]
        if not name:
            raise AIError("bad_input")
        with self._lock, self._open() as db:
            pid = db.execute("INSERT INTO projects (name,sample,added,about) VALUES (?,?,?,?)", (name, int(sample), now(), json.dumps({"company": name}, ensure_ascii=False))).lastrowid
            db.commit()
        return self.project(pid)

    def change_project(self, pid: int, changes: dict) -> dict:
        with self._lock:
            p, new = self.project(pid), {}
            if changes.get("name", "").strip():
                new["name"] = changes["name"].strip()[:80]
            for k in ("base", "target"):
                if k in changes:
                    if changes[k] and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", changes[k]):
                        raise AIError("bad_input")
                    if changes[k]:
                        try:
                            dt.date.fromisoformat(changes[k])
                        except ValueError as exc:
                            raise AIError("bad_input") from exc
                    new[k] = changes[k]
            if changes.get("hours") is not None:
                new["hours"] = min(200.0, max(.5, float(changes["hours"])))
            if "about" in changes:
                new["about"] = json.dumps({**p["about"], **{k: str(v)[:2000] for k, v in changes["about"].items() if k in ABOUT}}, ensure_ascii=False)
            if "scope" in changes:
                known = {q["no"] for q in self.sheet()["scope"]}
                new["scope"] = json.dumps({**p["scope"], **{k: str(v)[:4000] for k, v in changes["scope"].items() if k in known}}, ensure_ascii=False)
            if new:
                with self._open() as db:
                    db.execute(f"UPDATE projects SET {','.join(k + '=?' for k in new)} WHERE id=?", (*new.values(), pid))
                    db.commit()
            return self.project(pid)

    def delete_project(self, pid: int) -> None:
        self.project(pid)
        with self._lock, self._open() as db:
            for table in ("papers", "answers", "sealed"):
                db.execute(f"DELETE FROM {table} WHERE project=?", (pid,))
            db.execute("DELETE FROM projects WHERE id=?", (pid,))
            db.commit()
        shutil.rmtree(self.folder / "files" / str(int(pid)), ignore_errors=True)

    def day(self, pid: int) -> dt.date:
        """The day of the assessment: today, or the day that was set."""
        base = self.project(pid)["base"]
        return dt.date.fromisoformat(base) if base else dt.date.today()

    # -- papers ---------------------------------------------------------------------------------------------------------
    def add_paper(self, pid: int, name: str, raw: bytes, source: str = "") -> dict:
        self.project(pid)
        name = Path(name.replace("\\", "/")).name.strip()[:120] or "file.txt"
        if len(raw) > MAX_BYTES:
            raise AIError("doc_too_big", mb=MAX_BYTES // 1024 ** 2)
        if name.lower().endswith(".json"):
            kind, text, level = "pc", json.dumps(pcs.parse(raw), ensure_ascii=False), "internal"
            name = f"PC点検 {json.loads(text)['name']}"
        else:
            if Path(name).suffix.lower() not in SUFFIXES:
                raise AIError("doc_type", types=" ".join((*SUFFIXES, ".json")))
            kind, text = "paper", read_file(name, raw)
            level = "confidential" if sensitivity.classify(text[:20000], "internal")["level"] == "confidential" else "internal"
        sha = hashlib.sha256(raw).hexdigest()
        with self._lock, self._open() as db:
            db.execute("DELETE FROM papers WHERE project=? AND name=? AND source=?", (pid, name, source))        # the same name: the newer one counts
            paper = db.execute("INSERT INTO papers (project,name,kind,level,added,sha,size,text,source) VALUES (?,?,?,?,?,?,?,?,?)", (pid, name, kind, level, now(), sha, len(raw), text, source)).lastrowid
            db.commit()
        folder = self.folder / "files" / str(int(pid))
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{paper}{Path(name).suffix.lower() if kind == 'paper' else '.json'}").write_bytes(raw)
        return self.paper(pid, paper)

    def papers(self, pid: int, text: bool = False) -> list[dict]:
        with self._open() as db:
            return [dict(r) for r in db.execute(f"SELECT id, project, name, kind, level, added, sha, size, source{', text' if text else ''} FROM papers WHERE project=? ORDER BY kind, source, name", (pid,))]

    def paper(self, pid: int, paper_id: int) -> dict:
        with self._open() as db:
            r = db.execute("SELECT * FROM papers WHERE project=? AND id=?", (pid, paper_id)).fetchone()
        if r is None:
            raise AIError("paper_missing")
        return dict(r)

    def paper_level(self, pid: int, paper_id: int, level: str) -> dict:
        if level not in ("internal", "confidential"):
            raise AIError("bad_input")
        self.paper(pid, paper_id)
        with self._lock, self._open() as db:
            db.execute("UPDATE papers SET level=? WHERE id=?", (level, paper_id))
            db.commit()
        return self.paper(pid, paper_id)

    def delete_paper(self, pid: int, paper_id: int) -> None:
        self.paper(pid, paper_id)
        with self._lock, self._open() as db:
            db.execute("DELETE FROM papers WHERE id=?", (paper_id,))
            db.commit()
        for path in (self.folder / "files" / str(int(pid))).glob(f"{int(paper_id)}.*"):
            path.unlink(missing_ok=True)

    # -- what the papers say ------------------------------------------------------------------------------------------------
    def _state(self, pid: int) -> tuple:
        with self._open() as db:
            return pid, self.day(pid), tuple(tuple(r) for r in db.execute("SELECT id, sha, level FROM papers WHERE project=? ORDER BY id", (pid,)))

    def material(self, pid: int) -> Material:
        key = ("material", *self._state(pid))
        with self._lock:
            if key not in self._cache:
                papers, rows = [], self.papers(pid, text=True)
                for r in rows:
                    if r["kind"] == "paper":
                        p = reading.read(str(r["id"]), r["name"], r["text"], r["source"])
                        p.level = r["level"]
                        papers.append(p)
                self._cache[key] = Material(papers, key[2], [json.loads(r["text"]) for r in rows if r["kind"] == "pc"])
            return self._remember(key)

    def findings(self, pid: int) -> dict[str, dict]:
        """key -> what the rules found in the papers"""
        key = ("findings", *self._state(pid), self.sheet()["sha"])
        with self._lock:
            if key not in self._cache:
                m = self.material(pid)
                self._cache[key] = {c["key"]: specs.judge(c["key"], m) for c in self.sheet()["checks"]}
            return self._remember(key)

    def _remember(self, key):
        self._cache.move_to_end(key)
        while len(self._cache) > 16:
            self._cache.popitem(last=False)
        return self._cache[key]

    # -- decisions ----------------------------------------------------------------------------------------------------------------
    def answers(self, pid: int) -> dict[str, dict]:
        with self._open() as db:
            return {r["key"]: {**dict(r), "answers": json.loads(r["answers"]), "hint": json.loads(r["hint"]) if r["hint"] else None} for r in db.execute("SELECT * FROM answers WHERE project=?", (pid,))}

    def answer(self, pid: int, key: str, changes: dict) -> dict:
        """One decision. Two answers at the same moment are both kept."""
        check = next((c for c in self.sheet()["checks"] if c["key"] == key), None)
        if check is None:
            raise AIError("check_missing")
        with self._lock:
            self.project(pid)
            old = self.answers(pid).get(key) or {"state": "", "reason": "", "answers": {}, "memo": "", "owner": "", "due": "", "hint": None}
            if "state" in changes and changes["state"] not in STATES:
                raise AIError("bad_input")
            if changes.get("due") and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", changes["due"]):
                raise AIError("bad_input")
            new = {k: str(changes[k])[:n] if k in changes else old[k] for k, n in (("state", 5), ("reason", 1000), ("memo", 2000), ("owner", 80), ("due", 10))}
            rows = {str(q["row"]) for q in check["questions"]}
            said = {**old["answers"], **{str(k): str(v)[:4000] for k, v in (changes.get("answers") or {}).items() if str(k) in rows}}
            hint = changes["hint"] if "hint" in changes else old["hint"]
            with self._open() as db:
                db.execute("INSERT OR REPLACE INTO answers (project,key,state,reason,answers,memo,owner,due,hint,at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                           (pid, key, new["state"], new["reason"], json.dumps(said, ensure_ascii=False), new["memo"], new["owner"], new["due"], json.dumps(hint, ensure_ascii=False) if hint else "", now()))
                db.commit()
        return self.answers(pid)[key]

    # -- sealed sheets ----------------------------------------------------------------------------------------------------------------
    def seal(self, pid: int, name: str, raw: bytes) -> dict:
        """The hash of the signed PDF. The scheme asks to keep both; the PDF itself stays where it is."""
        self.project(pid)
        if raw[:5] != b"%PDF-":
            raise AIError("seal_pdf")
        sha = hashlib.sha256(raw).hexdigest()
        with self._lock, self._open() as db:
            if not db.execute("SELECT 1 FROM sealed WHERE project=? AND sha=?", (pid, sha)).fetchone():
                db.execute("INSERT INTO sealed (project,name,sha,size,at) VALUES (?,?,?,?,?)", (pid, name[:200], sha, len(raw), now()))
                db.commit()
        return {"sha": sha, "sealed": self.sealed(pid)}

    def sealed(self, pid: int) -> list[dict]:
        with self._open() as db:
            return [dict(r) for r in db.execute("SELECT id, name, sha, size, at FROM sealed WHERE project=? ORDER BY id DESC", (pid,))]

    def check_seal(self, pid: int, raw: bytes) -> dict:
        sha = hashlib.sha256(raw).hexdigest()
        return {"sha": sha, "match": next((s for s in self.sealed(pid) if s["sha"] == sha), None)}

    def unseal(self, pid: int, seal_id: int) -> None:
        with self._lock, self._open() as db:
            db.execute("DELETE FROM sealed WHERE project=? AND id=?", (pid, seal_id))
            db.commit()
