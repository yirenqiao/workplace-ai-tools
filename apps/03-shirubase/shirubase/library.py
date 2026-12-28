"""The library: documents with their versions, and who may see them.

Two rules hold everywhere:
* A document is only ever looked at through ``visible(dept)``. Search, answers, checks and counts get the ids from there,
  so a document of another department cannot show up anywhere, not even as a number.
* Which version is valid is decided by dates, not by file names: the latest one that has begun and has not expired.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

from ai_core import regulation, sensitivity
from ai_core.errors import AIError
from ai_core.files import MAX_BYTES, SUFFIXES, read_file
from ai_core.paths import data_dir
from ai_core.periods import fiscal_year


SAMPLES = Path(__file__).resolve().parent / "sample_data"
MAX_FILES = 3000
_DB = """
CREATE TABLE IF NOT EXISTS docs (id INTEGER PRIMARY KEY AUTOINCREMENT, family TEXT NOT NULL, title TEXT NOT NULL, number TEXT NOT NULL, owner TEXT NOT NULL,
  version TEXT NOT NULL, effective TEXT NOT NULL, expires TEXT NOT NULL, review TEXT NOT NULL, revised TEXT NOT NULL, scope TEXT, level TEXT NOT NULL,
  file TEXT NOT NULL, folder INTEGER, sha TEXT NOT NULL, text TEXT NOT NULL, added TEXT NOT NULL, sample INTEGER NOT NULL DEFAULT 0, withdrawn INTEGER NOT NULL DEFAULT 0, by_hand TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS clauses (id INTEGER PRIMARY KEY AUTOINCREMENT, doc INTEGER NOT NULL, ord INTEGER NOT NULL, no TEXT NOT NULL, heading TEXT NOT NULL,
  chapter TEXT NOT NULL, page INTEGER NOT NULL, text TEXT NOT NULL, sha TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS clause_doc ON clauses(doc);
CREATE TABLE IF NOT EXISTS people (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, dept TEXT NOT NULL, keeper INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS folders (id INTEGER PRIMARY KEY AUTOINCREMENT, path TEXT NOT NULL UNIQUE, last TEXT NOT NULL DEFAULT '', result TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS findings (key TEXT PRIMARY KEY, state TEXT NOT NULL DEFAULT 'open', note TEXT NOT NULL DEFAULT '', who TEXT NOT NULL DEFAULT '', updated TEXT NOT NULL DEFAULT '', data TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS judged (key TEXT PRIMARY KEY, model TEXT NOT NULL, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS vectors (sha TEXT NOT NULL, model TEXT NOT NULL, v BLOB NOT NULL, PRIMARY KEY (sha, model));
CREATE TABLE IF NOT EXISTS missed (id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, dept TEXT NOT NULL, question TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
"""
PEOPLE = [("Aisha Khan", "Sales", 0), ("Tom Baker", "Operations", 0), ("Karen Whitfield", "HR", 1), ("Priya Nair", "Finance", 1), ("Daniel Marsh", "IT", 1)]
EDITABLE = ("title", "number", "owner", "version", "effective", "expires", "review")


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def sha(*parts: str) -> str:
    return hashlib.sha256("\x00".join(parts).encode()).hexdigest()[:32]


def _family(title: str) -> str:
    """What the versions of one document have in common when it has no number."""
    return regulation.norm(regulation.base_title(title)).casefold()


def fill_years(text: str, today: date) -> str:
    """The samples stay up to date: {Y} is the first calendar year of the current business year."""
    return re.sub(r"\{Y([+-]\d+)?\}", lambda m: str(fiscal_year(today, 4) + int(m[1] or 0)), text)


class Library:
    def __init__(self, path: Path | None = None, today=date.today):
        self.path, self.today = path or data_dir() / "shirubase.db", today
        self._lock = threading.RLock()
        self.changed = 0            # grows with every change; caches compare it
        with self._open() as db:
            db.executescript(_DB)
            first = db.execute("SELECT 1 FROM meta WHERE k='samples'").fetchone() is None
        if first:
            self.load_samples()

    def _open(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        return closing(db)

    # -- samples --------------------------------------------------------------------------------------
    def load_samples(self) -> None:
        with self._open() as db:
            db.execute("DELETE FROM clauses WHERE doc IN (SELECT id FROM docs WHERE sample=1)")
            db.execute("DELETE FROM docs WHERE sample=1")
            if not db.execute("SELECT 1 FROM people").fetchone():
                db.executemany("INSERT INTO people (name,dept,keeper) VALUES (?,?,?)", PEOPLE)
            db.execute("INSERT OR REPLACE INTO meta VALUES ('samples','1')")
            db.commit()
        for file in sorted(SAMPLES.glob("*/*.md")):
            self.add(file.name, fill_years(file.read_text("utf-8"), self.today()).encode(), dept=None, sample=True)

    def remove_samples(self) -> None:
        with self._lock, self._open() as db:
            db.execute("DELETE FROM clauses WHERE doc IN (SELECT id FROM docs WHERE sample=1)")
            db.execute("DELETE FROM docs WHERE sample=1")
            db.commit()
            self.changed += 1

    def reset(self) -> None:
        with self._lock, self._open() as db:
            for table in ("docs", "clauses", "people", "folders", "findings", "judged", "missed"):
                db.execute(f"DELETE FROM {table}")
            db.execute("DELETE FROM sqlite_sequence WHERE name='people'")       # the browser remembers who is looking
            db.commit()
        self.load_samples()

    # -- people -------------------------------------------------------------------------------------------
    def people(self) -> list[dict]:
        with self._open() as db:
            return [{**dict(r), "keeper": bool(r["keeper"])} for r in db.execute("SELECT * FROM people ORDER BY id")]

    def person(self, person_id: int) -> dict:
        found = next((p for p in self.people() if p["id"] == person_id), None)
        if not found:
            raise AIError("person_missing")
        return found

    def add_person(self, name: str, dept: str, keeper: bool) -> list[dict]:
        if not name.strip() or not dept.strip():
            raise AIError("bad_input")
        with self._open() as db:
            db.execute("INSERT INTO people (name,dept,keeper) VALUES (?,?,?)", (name.strip()[:60], dept.strip()[:40], int(keeper)))
            db.commit()
        return self.people()

    def remove_person(self, person_id: int) -> list[dict]:
        if len(self.people()) <= 1:
            raise AIError("person_last")
        with self._open() as db:
            db.execute("DELETE FROM people WHERE id=?", (person_id,))
            db.commit()
        return self.people()

    def depts(self) -> list[str]:
        out = [p["dept"] for p in self.people()]
        with self._open() as db:
            for r in db.execute("SELECT DISTINCT scope FROM docs WHERE scope IS NOT NULL"):
                out += json.loads(r["scope"])
        return list(dict.fromkeys(d for d in out if d))

    # -- adding ------------------------------------------------------------------------------------------
    def add(self, name: str, raw: bytes, dept: str | None = None, sample: bool = False, folder: int | None = None, replaces: int | None = None) -> dict:
        """dept: the department that brings the file. When the text does not say who may see it, only they can."""
        name = name.replace("\\", "/")[-300:]
        text = read_file(Path(name).name, raw)
        digest = hashlib.sha256(raw).hexdigest()
        info = regulation.parse(text, Path(name).stem)
        scope = info["scope"] if info["scope"] != [] else ([dept] if dept else [])
        level = info["level"] or sensitivity.classify("", floor="internal")["level"]
        if level != "confidential" and scope is not None and sensitivity.classify(text, floor="internal")["level"] == "confidential":
            level = "confidential"      # limited to some departments and full of confidential words
        with self._lock, self._open() as db:
            same = db.execute("SELECT id FROM docs WHERE sha=? AND file=?", (digest, name)).fetchone() or (None if folder else db.execute("SELECT id FROM docs WHERE sha=?", (digest,)).fetchone())
            if same and same["id"] != replaces:
                raise AIError("doc_duplicate")
            hand = "{}"
            if replaces:
                hand = db.execute("SELECT by_hand FROM docs WHERE id=?", (replaces,)).fetchone()["by_hand"]
                db.execute("DELETE FROM clauses WHERE doc=?", (replaces,))
                db.execute("DELETE FROM docs WHERE id=?", (replaces,))
            values = {k: info[k] for k in EDITABLE + ("revised",)} | {k: v for k, v in json.loads(hand).items() if k in EDITABLE}
            family = values["number"] or _family(values["title"])
            doc_id = db.execute(f"INSERT INTO docs ({'id,' if replaces else ''}family,title,number,owner,version,effective,expires,review,revised,scope,level,file,folder,sha,text,added,sample,by_hand) "
                                f"VALUES ({'?,' if replaces else ''}?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                                ([replaces] if replaces else []) + [family, *(values[k] for k in ("title", "number", "owner", "version", "effective", "expires", "review", "revised")),
                                                                    None if scope is None else json.dumps(scope, ensure_ascii=False), level, name, folder, digest, text, now(), int(sample), hand]).lastrowid
            db.executemany("INSERT INTO clauses (doc,ord,no,heading,chapter,page,text,sha) VALUES (?,?,?,?,?,?,?,?)",
                           [(doc_id, i, c["no"], c["heading"], c["chapter"], c["page"], c["text"], sha(values["title"], c["heading"], c["text"])) for i, c in enumerate(info["clauses"])])
            db.commit()
            self.changed += 1
        return self.get(doc_id)

    def update(self, doc_id: int, changes: dict) -> dict:
        """What the program read wrongly is corrected by hand, and stays corrected when the file is read again."""
        doc = self.get(doc_id)
        clean = {}
        for k, v in changes.items():
            if k in ("effective", "expires", "review"):
                if v and not re.fullmatch(r"\d{4}-\d\d-\d\d", v):
                    raise AIError("bad_input")
                clean[k] = v or ""
            elif k in EDITABLE:
                clean[k] = str(v).strip()[:120]
        with self._lock, self._open() as db:
            hand = json.loads(db.execute("SELECT by_hand FROM docs WHERE id=?", (doc_id,)).fetchone()["by_hand"]) | clean
            for k, v in clean.items():
                db.execute(f"UPDATE docs SET {k}=? WHERE id=?", (v, doc_id))
            if "scope" in changes:
                scope = changes["scope"]
                db.execute("UPDATE docs SET scope=? WHERE id=?", (None if scope is None else json.dumps([str(s)[:40] for s in scope], ensure_ascii=False), doc_id))
            if changes.get("level") in sensitivity.LEVELS:
                db.execute("UPDATE docs SET level=? WHERE id=?", (changes["level"], doc_id))
            if "withdrawn" in changes:
                db.execute("UPDATE docs SET withdrawn=? WHERE id=?", (int(bool(changes["withdrawn"])), doc_id))
            title, number = clean.get("title", doc["title"]), clean.get("number", doc["number"])
            db.execute("UPDATE docs SET family=?, by_hand=? WHERE id=?", (number or _family(title), json.dumps(hand, ensure_ascii=False), doc_id))
            db.commit()
            self.changed += 1
        return self.get(doc_id)

    def delete(self, doc_id: int) -> None:
        with self._lock, self._open() as db:
            db.execute("DELETE FROM clauses WHERE doc=?", (doc_id,))
            db.execute("DELETE FROM docs WHERE id=?", (doc_id,))
            db.commit()
            self.changed += 1

    # -- reading -----------------------------------------------------------------------------------------
    def all(self) -> list[dict]:
        """Every document, without its text. Only for the program itself; what people see goes through visible()."""
        with self._open() as db:
            rows = [dict(r) for r in db.execute("SELECT id,family,title,number,owner,version,effective,expires,review,revised,scope,level,file,folder,added,sample,withdrawn,length(text) AS chars FROM docs ORDER BY id")]
        for r in rows:
            r["scope"] = None if r["scope"] is None else json.loads(r["scope"])
            r["sample"], r["withdrawn"] = bool(r["sample"]), bool(r["withdrawn"])
        return rows

    def visible(self, dept: str) -> list[dict]:
        return [d for d in self.all() if d["scope"] is None or dept in d["scope"]]

    def get(self, doc_id: int) -> dict:
        found = next((d for d in self.all() if d["id"] == doc_id), None)
        if not found:
            raise AIError("doc_missing")
        return found

    def seen_by(self, doc_id: int, dept: str) -> dict:
        """The same answer for "does not exist" and "not for you"."""
        found = next((d for d in self.visible(dept) if d["id"] == doc_id), None)
        if not found:
            raise AIError("doc_missing")
        return found

    def text(self, doc_id: int) -> str:
        with self._open() as db:
            return db.execute("SELECT text FROM docs WHERE id=?", (doc_id,)).fetchone()["text"]

    def clauses(self, doc_ids: list[int]) -> list[dict]:
        """Clauses of these documents, in reading order."""
        if not doc_ids:
            return []
        with self._open() as db:
            marks = ",".join("?" * len(doc_ids))
            return [dict(r) for r in db.execute(f"SELECT * FROM clauses WHERE doc IN ({marks}) ORDER BY doc, ord", doc_ids)]

    # -- versions ------------------------------------------------------------------------------------------
    def in_force(self, dept: str, day: str | None = None) -> list[dict]:
        """What this department may read and what is valid on that day. Validity is decided before the access rule: when the
        newest version is closed to somebody, the version before must not look valid to them."""
        seen = {d["id"] for d in self.visible(dept)}
        return [d for d in self.valid_at(self.all(), day or self.today().isoformat()) if d["id"] in seen]

    @staticmethod
    def valid_at(docs: list[dict], day: str) -> list[dict]:
        """Of each document the version that is in force on that day. Without any date it counts as valid."""
        best: dict[str, dict] = {}
        for d in docs:
            if d["withdrawn"] or d["effective"] > day:
                continue
            old = best.get(d["family"])
            if old is None or (d["effective"], d["revised"], d["id"]) > (old["effective"], old["revised"], old["id"]):
                best[d["family"]] = d
        return [d for d in best.values() if not d["expires"] or d["expires"] >= day]

    def states(self, docs: list[dict]) -> dict[int, str]:
        """current | old | coming | expired | withdrawn, for each document id"""
        today = self.today().isoformat()
        current = {d["id"] for d in self.valid_at(docs, today)}
        newest: dict[str, str] = {}
        for d in docs:
            if not d["withdrawn"] and d["effective"] <= today:
                newest[d["family"]] = max(newest.get(d["family"], ""), d["effective"])
        return {d["id"]: "withdrawn" if d["withdrawn"] else "current" if d["id"] in current else "coming" if d["effective"] > today else
                "expired" if d["expires"] and d["expires"] < today and d["effective"] == newest.get(d["family"]) else "old" for d in docs}

    # -- folders ----------------------------------------------------------------------------------------------
    def folders(self) -> list[dict]:
        with self._open() as db:
            return [{**dict(r), "result": json.loads(r["result"])} for r in db.execute("SELECT * FROM folders ORDER BY id")]

    def add_folder(self, path: str, dept: str | None = None) -> dict:
        folder = Path(path.strip().strip('"')).expanduser()
        try:
            if not folder.is_absolute() or not folder.is_dir():
                raise AIError("folder_missing")
            folder = folder.resolve()
            if folder == Path(folder.anchor) or folder == Path.home() or data_dir().resolve().is_relative_to(folder):
                raise AIError("folder_wide")
        except OSError as exc:
            raise AIError("folder_missing") from exc
        with self._open() as db:
            db.execute("INSERT OR IGNORE INTO folders (path) VALUES (?)", (str(folder),))
            db.commit()
            folder_id = db.execute("SELECT id FROM folders WHERE path=?", (str(folder),)).fetchone()["id"]
        return self.sync(folder_id, dept)

    def remove_folder(self, folder_id: int) -> None:
        with self._lock, self._open() as db:
            db.execute("DELETE FROM clauses WHERE doc IN (SELECT id FROM docs WHERE folder=?)", (folder_id,))
            db.execute("DELETE FROM docs WHERE folder=?", (folder_id,))
            db.execute("DELETE FROM folders WHERE id=?", (folder_id,))
            db.commit()
            self.changed += 1

    def sync(self, folder_id: int, dept: str | None = None) -> dict:
        """Reads what is new or changed in the folder. The files themselves are never changed.

        A sub-folder with the name of a department belongs to this department, unless the text says something else. When neither
        says who may read a document, only the department of the person who reads the folder (``dept``) can."""
        row = next((f for f in self.folders() if f["id"] == folder_id), None)
        if row is None:
            raise AIError("folder_missing")
        root = Path(row["path"])
        if not root.is_dir():
            raise AIError("folder_missing")
        known = {d["file"]: d for d in self.all() if d["folder"] == folder_id}
        with self._open() as db:
            shas = {r["file"]: r["sha"] for r in db.execute("SELECT file, sha FROM docs WHERE folder=?", (folder_id,))}
        depts, result, seen = self.depts(), {"added": 0, "updated": 0, "removed": 0, "same": 0, "failed": []}, set()
        files = sorted(p for p in root.rglob("*") if p.suffix.lower() in SUFFIXES and not p.name.startswith(("~$", ".")) and p.is_file())
        for path in files[:MAX_FILES]:
            name = path.relative_to(root).as_posix()
            seen.add(name)
            try:
                if path.stat().st_size > MAX_BYTES:
                    raise AIError("doc_too_big", mb=MAX_BYTES // 1024 ** 2)
                raw = path.read_bytes()
                if shas.get(name) == hashlib.sha256(raw).hexdigest():
                    result["same"] += 1
                    continue
                self.add(name, raw, dept=next((p for p in Path(name).parts[:-1] if p in depts), dept), folder=folder_id, replaces=known[name]["id"] if name in known else None)
                result["updated" if name in known else "added"] += 1
            except AIError as exc:
                result["failed"].append({"file": name, **exc.as_dict()})
            except OSError:
                result["failed"].append({"file": name, "code": "file_unreadable", "params": {}})
        for name, d in known.items():
            if name not in seen:
                self.delete(d["id"])
                result["removed"] += 1
        with self._open() as db:
            db.execute("UPDATE folders SET last=?, result=? WHERE id=?", (now(), json.dumps(result, ensure_ascii=False), folder_id))
            db.commit()
        return next(f for f in self.folders() if f["id"] == folder_id)

    # -- questions without an answer ----------------------------------------------------------------------------
    def miss(self, dept: str, question: str) -> None:
        with self._open() as db:
            db.execute("INSERT INTO missed (at,dept,question) VALUES (?,?,?)", (now(), dept, question[:300]))
            db.execute("DELETE FROM missed WHERE id <= (SELECT MAX(id) FROM missed) - 500")
            db.commit()

    def missed(self) -> list[dict]:
        with self._open() as db:
            return [dict(r) for r in db.execute("SELECT question, COUNT(*) AS n, MAX(at) AS at, GROUP_CONCAT(DISTINCT dept) AS depts FROM missed GROUP BY question ORDER BY n DESC, at DESC LIMIT 50")]
