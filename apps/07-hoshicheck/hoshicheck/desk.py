"""What is kept: the companies, their papers, the questionnaires of the customers, and the answers that people confirmed.

What the program finds out is worked out again from the papers whenever they change; it is never stored as if somebody had said it.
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
from ai_core.textindex import tokenize

from . import APP, asked, draft, forms, pcs, reading, topics
from .judge import YEAR, Material

SAMPLES = Path(__file__).resolve().parent / "sample_data"
STATES = ("", "yes", "partly", "no", "out")
_DB = """
CREATE TABLE IF NOT EXISTS projects (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, sample INTEGER NOT NULL DEFAULT 0, added TEXT NOT NULL, base TEXT NOT NULL DEFAULT '', hours REAL NOT NULL DEFAULT 4);
CREATE TABLE IF NOT EXISTS papers (id INTEGER PRIMARY KEY AUTOINCREMENT, project INTEGER NOT NULL, name TEXT NOT NULL, kind TEXT NOT NULL, level TEXT NOT NULL, added TEXT NOT NULL, sha TEXT NOT NULL, size INTEGER NOT NULL, text TEXT NOT NULL, source TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS papers_of ON papers (project);
CREATE TABLE IF NOT EXISTS forms (id INTEGER PRIMARY KEY AUTOINCREMENT, project INTEGER NOT NULL, kind TEXT NOT NULL, name TEXT NOT NULL, customer TEXT NOT NULL DEFAULT '', due TEXT NOT NULL DEFAULT '', sources INTEGER NOT NULL DEFAULT 1, added TEXT NOT NULL, sent TEXT NOT NULL DEFAULT '',
  file TEXT NOT NULL DEFAULT '', layout TEXT NOT NULL DEFAULT '{}', items TEXT NOT NULL DEFAULT '[]');
CREATE TABLE IF NOT EXISTS answers (form INTEGER NOT NULL, item TEXT NOT NULL, state TEXT NOT NULL DEFAULT '', choice TEXT NOT NULL DEFAULT '', text TEXT NOT NULL DEFAULT '', memo TEXT NOT NULL DEFAULT '', owner TEXT NOT NULL DEFAULT '', due TEXT NOT NULL DEFAULT '',
  hint TEXT NOT NULL DEFAULT '', basis TEXT NOT NULL DEFAULT '[]', at TEXT NOT NULL, PRIMARY KEY (form, item));
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
"""
EMPTY = {"state": "", "choice": "", "text": "", "memo": "", "owner": "", "due": "", "hint": None, "basis": [], "at": ""}
BASICS = "basics"


def now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def _a_day(value: str) -> str:
    if value:
        try:
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                raise ValueError
            dt.date.fromisoformat(value)
        except ValueError as exc:
            raise AIError("bad_input") from exc
    return value


class Desk:
    def __init__(self, folder: Path | None = None):
        self.folder = folder or data_dir() / APP
        self.folder.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._cache: OrderedDict = OrderedDict()
        with self._open() as db:
            db.executescript(_DB)
            first = db.execute("SELECT 1 FROM meta WHERE k='samples'").fetchone() is None
        if first and (SAMPLES / "project.json").is_file():
            self.load_samples()

    def _open(self):
        db = sqlite3.connect(self.folder / f"{APP}-2.db", timeout=10)          # the first version of this program kept other things in another file
        db.row_factory = sqlite3.Row
        return closing(db)

    # -- samples --------------------------------------------------------------------------------------------------
    def load_samples(self) -> None:
        self.remove_samples()
        info = json.loads((SAMPLES / "project.json").read_text(encoding="utf-8"))
        pid = self.new_project(info["name"], sample=True)["id"]
        self.change_project(pid, {k: info[k] for k in ("base", "hours")})
        for path in sorted((SAMPLES / "files").iterdir()):
            self.add_paper(pid, path.name, path.read_bytes())
        for f in info["forms"]:
            form = self.add_form(pid, f["file"], (SAMPLES / "questionnaires" / f["file"]).read_bytes())
            self.change_form(form["id"], {k: f[k] for k in ("customer", "due") if k in f})
            self._said(form["id"], f.get("answers", {}), f.get("sent", ""))
        self._said(self.basics(pid)["id"], info.get("basics", {}), "")
        with self._open() as db:
            db.execute("INSERT OR REPLACE INTO meta VALUES ('samples','1')")
            db.commit()

    def _said(self, fid: int, answers: dict, sent: str) -> None:
        """The answers of the sample, on the days on which they are told to have been given."""
        for item in self.items(fid):
            if a := answers.get(item["no"]) or answers.get(item["key"]):
                self.answer(fid, item["n"], {k: v for k, v in a.items() if k not in ("at", "basis")})
                with self._open() as db:
                    papers = {p["name"]: p["sha"] for p in self.papers(self.form(fid)["project"])}
                    basis = [{**b, "sha": papers.get(b["name"], "") if b["sha"] == "now" else b["sha"]} for b in a.get("basis", [])]
                    if "at" in a:
                        db.execute("UPDATE answers SET at=?, basis=? WHERE form=? AND item=?", (a["at"], json.dumps(basis, ensure_ascii=False), fid, item["key"]))
                    db.commit()
        if sent:
            with self._open() as db:
                db.execute("UPDATE forms SET sent=?, added=? WHERE id=?", (sent, sent, fid))
                db.commit()

    def remove_samples(self) -> None:
        for p in self.projects():
            if p["sample"]:
                self.delete_project(p["id"])

    # -- companies ----------------------------------------------------------------------------------------------------
    def projects(self) -> list[dict]:
        with self._open() as db:
            return [{**dict(r), "sample": bool(r["sample"])} for r in db.execute("SELECT * FROM projects ORDER BY sample, id DESC")]

    def project(self, pid: int) -> dict:
        with self._open() as db:
            r = db.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
        if r is None:
            raise AIError("project_missing")
        return {**dict(r), "sample": bool(r["sample"])}

    def new_project(self, name: str, sample: bool = False) -> dict:
        name = name.strip()[:80]
        if not name:
            raise AIError("bad_input")
        with self._lock, self._open() as db:
            pid = db.execute("INSERT INTO projects (name,sample,added) VALUES (?,?,?)", (name, int(sample), now())).lastrowid
            db.execute("INSERT INTO forms (project,kind,name,added) VALUES (?,?,?,?)", (pid, BASICS, "", now()))
            db.commit()
        return self.project(pid)

    def change_project(self, pid: int, changes: dict) -> dict:
        with self._lock:
            self.project(pid)
            new = {}
            if (changes.get("name") or "").strip():
                new["name"] = changes["name"].strip()[:80]
            if "base" in changes:
                new["base"] = _a_day(changes["base"])
            if changes.get("hours") is not None:
                new["hours"] = min(200.0, max(.5, float(changes["hours"])))
            if new:
                with self._open() as db:
                    db.execute(f"UPDATE projects SET {','.join(k + '=?' for k in new)} WHERE id=?", (*new.values(), pid))
                    db.commit()
            return self.project(pid)

    def delete_project(self, pid: int) -> None:
        self.project(pid)
        with self._lock, self._open() as db:
            db.execute("DELETE FROM answers WHERE form IN (SELECT id FROM forms WHERE project=?)", (pid,))
            for table in ("papers", "forms"):
                db.execute(f"DELETE FROM {table} WHERE project=?", (pid,))
            db.execute("DELETE FROM projects WHERE id=?", (pid,))
            db.commit()
        shutil.rmtree(self.folder / "files" / str(int(pid)), ignore_errors=True)

    def day(self, pid: int) -> dt.date:
        """The day from which "in the last year" is counted: today, or the day that was set."""
        base = self.project(pid)["base"]
        return dt.date.fromisoformat(base) if base else dt.date.today()

    # -- papers ---------------------------------------------------------------------------------------------------------
    def _keep(self, pid: int, name: str, raw: bytes) -> None:
        folder = self.folder / "files" / str(int(pid))
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(raw)

    @staticmethod
    def _clean(name: str) -> str:
        return Path(name.replace("\\", "/")).name.strip()[:120] or "file.txt"

    def add_paper(self, pid: int, name: str, raw: bytes, source: str = "") -> dict:
        self.project(pid)
        name = self._clean(name)
        if len(raw) > MAX_BYTES:
            raise AIError("doc_too_big", mb=MAX_BYTES // 1024 ** 2)
        if name.lower().endswith(".json"):
            kind, text, level = "pc", json.dumps(pcs.parse(raw), ensure_ascii=False), "internal"
            name = f"PC check {json.loads(text)['name']}"
        else:
            if Path(name).suffix.lower() not in SUFFIXES:
                raise AIError("doc_type", types=" ".join((*SUFFIXES, ".json")))
            kind, text = "paper", read_file(name, raw)
            level = "confidential" if sensitivity.classify(text[:20000], "internal")["level"] == "confidential" else "internal"
        with self._lock, self._open() as db:
            db.execute("DELETE FROM papers WHERE project=? AND name=? AND source=?", (pid, name, source))        # the same name: the newer one counts
            paper = db.execute("INSERT INTO papers (project,name,kind,level,added,sha,size,text,source) VALUES (?,?,?,?,?,?,?,?,?)", (pid, name, kind, level, now(), hashlib.sha256(raw).hexdigest(), len(raw), text, source)).lastrowid
            db.commit()
        self._keep(pid, f"{paper}{Path(name).suffix.lower() if kind == 'paper' else '.json'}", raw)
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

    # -- questionnaires ----------------------------------------------------------------------------------------------------
    @staticmethod
    def _form(r: sqlite3.Row) -> dict:
        return {**dict(r), "sources": bool(r["sources"]), "layout": json.loads(r["layout"]), "items": json.loads(r["items"])}

    def forms(self, pid: int) -> list[dict]:
        """The self-check first, then the questionnaires, the newest on top."""
        with self._open() as db:
            return [self._form(r) for r in db.execute("SELECT * FROM forms WHERE project=? ORDER BY kind<>'basics', sent<>'', id DESC", (pid,))]

    def form(self, fid: int) -> dict:
        with self._open() as db:
            r = db.execute("SELECT * FROM forms WHERE id=?", (fid,)).fetchone()
        if r is None:
            raise AIError("form_missing")
        return self._form(r)

    def basics(self, pid: int) -> dict:
        return next(f for f in self.forms(pid) if f["kind"] == BASICS)

    def add_form(self, pid: int, name: str, raw: bytes) -> dict:
        self.project(pid)
        name = self._clean(name)
        if len(raw) > MAX_BYTES:
            raise AIError("doc_too_big", mb=MAX_BYTES // 1024 ** 2)
        read = forms.read(name, raw)
        with self._lock, self._open() as db:
            fid = db.execute("INSERT INTO forms (project,kind,name,customer,added,layout,items) VALUES (?,?,?,?,?,?,?)",
                             (pid, "file", name, "", now(), json.dumps(read["layout"], ensure_ascii=False), json.dumps(read["items"], ensure_ascii=False))).lastrowid
            file = f"form{fid}{Path(name).suffix.lower()}"
            db.execute("UPDATE forms SET file=? WHERE id=?", (file, fid))
            db.commit()
        self._keep(pid, file, raw)
        return self.form(fid)

    def original(self, form: dict) -> bytes:
        try:
            return (self.folder / "files" / str(form["project"]) / form["file"]).read_bytes()
        except OSError as exc:
            raise AIError("form_missing") from exc

    def change_form(self, fid: int, changes: dict) -> dict:
        with self._lock:
            form, new = self.form(fid), {}
            if "customer" in changes:
                new["customer"] = str(changes["customer"]).strip()[:120]
            if "due" in changes:
                new["due"] = _a_day(changes["due"])
            if "sources" in changes:
                new["sources"] = int(bool(changes["sources"]))
            if "layout" in changes:          # a person has corrected the columns; answers stay with their question
                if form["kind"] != "file":
                    raise AIError("bad_input")
                try:
                    own = {str(s): {k: int(v[k]) for k in ("question", "answer", "comment", "first", "last")} for s, v in changes["layout"].items() if v}
                except (KeyError, TypeError, ValueError) as exc:
                    raise AIError("bad_input") from exc
                if any(v["answer"] in (v["question"], v["comment"]) or v["question"] == v["comment"] for v in own.values()):          # an answer must never go over a question
                    raise AIError("bad_input")
                read = forms.read(form["name"], self.original(form), own)
                new.update(layout=json.dumps(read["layout"], ensure_ascii=False), items=json.dumps(read["items"], ensure_ascii=False))
            if new:
                with self._open() as db:
                    db.execute(f"UPDATE forms SET {','.join(k + '=?' for k in new)} WHERE id=?", (*new.values(), fid))
                    db.commit()
            return self.form(fid)

    def delete_form(self, fid: int) -> None:
        form = self.form(fid)
        if form["kind"] == BASICS:
            raise AIError("bad_input")
        with self._lock, self._open() as db:
            db.execute("DELETE FROM answers WHERE form=?", (fid,))
            db.execute("DELETE FROM forms WHERE id=?", (fid,))
            db.commit()
        (self.folder / "files" / str(form["project"]) / form["file"]).unlink(missing_ok=True)

    def handed_over(self, fid: int, sent: bool) -> dict:
        with self._lock, self._open() as db:
            db.execute("UPDATE forms SET sent=? WHERE id=?", (now() if sent else "", fid))
            db.commit()
        return self.form(fid)

    def items(self, fid: int) -> list[dict]:
        """The questions: "n" is the place in the list, "key" the place in the file (or the topic of the self-check)."""
        form = self.form(fid)
        if form["kind"] == BASICS:
            names = {f["id"]: f["name"] for f in topics.data()["functions"]}
            return [{"n": n, "key": x["id"], "no": x["number"], "section": names[x["function"]], "text": x["ask"], "choices": [], "topic": x["id"]} for n, x in enumerate(topics.items().values())]
        return [{"n": n, "key": x["at"], **x} for n, x in enumerate(form["items"])]

    def item(self, fid: int, n: int) -> dict:
        items = self.items(fid)
        if not 0 <= n < len(items):
            raise AIError("item_missing")
        return items[n]

    # -- what the papers say ------------------------------------------------------------------------------------------------
    def _state(self, pid: int) -> tuple:
        with self._open() as db:
            return pid, self.day(pid), tuple(tuple(r) for r in db.execute("SELECT id, sha, level FROM papers WHERE project=? ORDER BY id", (pid,)))

    def _once(self, key: tuple, make):
        with self._lock:
            if key not in self._cache:
                self._cache[key] = make()
            self._cache.move_to_end(key)
            while len(self._cache) > 40:
                self._cache.popitem(last=False)
            return self._cache[key]

    def material(self, pid: int) -> Material:
        state = self._state(pid)

        def make() -> Material:
            papers, rows = [], self.papers(pid, text=True)
            for r in rows:
                if r["kind"] == "paper":
                    p = reading.read(str(r["id"]), r["name"], r["text"], r["source"])
                    p.level = r["level"]
                    papers.append(p)
            return Material(papers, state[1], [json.loads(r["text"]) for r in rows if r["kind"] == "pc"])
        return self._once(("material", *state), make)

    def seal(self, pid: int) -> str:
        """Changes with every paper and with the day of the check. What the model read before that does not count any more."""
        return hashlib.sha256(repr(self._state(pid)).encode()).hexdigest()[:16]

    def findings(self, fid: int, rules_only: bool = False) -> list[dict]:
        """For every question what the rules and, where it has read the same papers, the model found, with a draft and what was answered before."""
        form = self.form(fid)
        pid, state = form["project"], self._state(form["project"])
        m = self.material(pid)
        finder = self._once(("finder", *state), lambda: asked.Finder(m))
        judged = self._once(("judged", *state), dict)

        def make() -> list[dict]:
            out = []
            for x in self.items(fid):
                if form["kind"] == BASICS:
                    about = {"topic": x["topic"], "second": "", "open": True, "wants": ""}
                    if x["topic"] not in judged:
                        judged[x["topic"]] = asked.specs.judge(x["topic"], m)
                    found = asked.second_sign(x["text"]["en"], about, judged[x["topic"]], finder)
                else:
                    about = asked.understand(x["text"])
                    found = asked.answer(x["text"], about, m, finder, judged)
                out.append({**found, **about, "draft": draft.make(x, about, found, m)})
            return out
        key = (fid, json.dumps(form["layout"], sort_keys=True), *state)
        found = self._once(("findings", *key), make)
        with self._open() as db:
            read = () if rules_only else tuple((r["item"], r["hint"]) for r in db.execute("SELECT item, hint FROM answers WHERE form=? AND hint<>'' ORDER BY item", (fid,)))
        if read:
            key = *key, hash(read)
            found = self._once(("read", *key), lambda: self._with_model(form, found, {k: json.loads(h) for k, h in read}, m))
        if form["kind"] == BASICS:
            return self._once(("alone", *key), lambda: [{**f, "before": None} for f in found])
        with self._open() as db:          # earlier answers change when somebody confirms something
            stamp = tuple(db.execute("SELECT count(*), max(at) FROM answers WHERE state<>'' AND form<>? AND form IN (SELECT id FROM forms WHERE project=?)", (fid, pid)).fetchone())
        return self._once(("before", *key, stamp), lambda: self._with_before(form, found))

    def _with_model(self, form: dict, found: list[dict], hints: dict[str, dict], m: Material) -> list[dict]:
        seal, out = self.seal(form["project"]), []
        for x, f in zip(self.items(form["id"]), found):
            hint = hints.get(x["key"])
            if hint and hint["of"] == seal:
                f = asked.with_model(f, hint, m)
                f = {**f, "draft": draft.make(x, f, f, m)}
            out.append(f)
        return out

    # -- answers ----------------------------------------------------------------------------------------------------------------
    def answers(self, fid: int) -> dict[str, dict]:
        with self._open() as db:
            return {r["item"]: {**dict(r), "hint": json.loads(r["hint"]) if r["hint"] else None, "basis": json.loads(r["basis"])} for r in db.execute("SELECT * FROM answers WHERE form=?", (fid,))}

    def answer(self, fid: int, n: int, changes: dict) -> dict:
        """What a person says about one question. Two changes at the same moment are both kept."""
        with self._lock:
            item = self.item(fid, n)
            old = self.answers(fid).get(item["key"]) or EMPTY
            if changes.get("state", "") not in STATES or changes.get("choice") and changes["choice"] not in item["choices"]:
                raise AIError("bad_input")
            if "due" in changes:
                _a_day(changes["due"])
            new = {k: str(changes[k])[:size] if k in changes else old[k] for k, size in (("state", 6), ("choice", 200), ("text", 6000), ("memo", 2000), ("owner", 80), ("due", 10))}
            hint, basis = changes["hint"] if "hint" in changes else old["hint"], old["basis"]
            if changes.get("state"):          # confirmed now: what it rests on is noted, so that a later change can be seen
                found = self.findings(fid)[n]
                papers = {str(p["id"]): p for p in self.papers(self.form(fid)["project"])}
                basis = [{"name": papers[e["doc"]]["name"], "sha": papers[e["doc"]]["sha"], "label": e["label"], "quote": e["quote"], "day": e["day"]} for e in found["evidence"] if e["doc"] in papers and e["need"] != "concern"][:4]
            with self._open() as db:
                db.execute("INSERT OR REPLACE INTO answers (form,item,state,choice,text,memo,owner,due,hint,basis,at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                           (fid, item["key"], new["state"], new["choice"], new["text"], new["memo"], new["owner"], new["due"], json.dumps(hint, ensure_ascii=False) if hint else "", json.dumps(basis, ensure_ascii=False), now()))
                db.commit()
        return self.answers(fid)[item["key"]]

    # -- answers that were given before ---------------------------------------------------------------------------------------------
    def _library(self, pid: int) -> list[dict]:
        """Every confirmed answer to a customer, the newest first."""
        out = []
        for f in self.forms(pid):
            if f["kind"] == "file":
                said, items = self.answers(f["id"]), {x["at"]: x for x in f["items"]}
                out += [{**a, "form": f["id"], "customer": f["customer"] or f["name"], "question": items[k]["text"], "topic": asked.understand(items[k]["text"])["topic"], "words": frozenset(tokenize(items[k]["text"]))} for k, a in said.items() if a["state"] and k in items]
        return sorted(out, key=lambda a: a["at"], reverse=True)

    def _with_before(self, form: dict, found: list[dict]) -> list[dict]:
        """The answer to a like question of another customer, and what has changed since then."""
        library, out = [a for a in self._library(form["project"]) if a["form"] != form["id"]], []
        for item, f in zip(self.items(form["id"]), found):
            words, best = frozenset(tokenize(item["text"])), None
            for a in library:
                like = len(words & a["words"]) / (len(words | a["words"]) or 1) + (.45 if f["topic"] and f["topic"] == a["topic"] else 0)
                if like >= .6 and (best is None or like > best[0] + .1):
                    best = like, a
            out.append({**f, "before": {**{k: best[1][k] for k in ("form", "customer", "question", "state", "text", "at", "basis")}, "stale": self.stale(form["project"], best[1])} if best else None})
        return out

    def stale(self, pid: int, a: dict) -> list[list]:
        """Why an earlier answer has to be confirmed again: [[code, params]], empty when everything still stands."""
        papers, out, base = {p["name"]: p for p in self.papers(pid)}, [], self.day(pid)
        texts = self._once(("texts", *self._state(pid)), lambda: {p.name: reading.norm(p.text) for p in self.material(pid).papers})
        for b in a["basis"]:
            now_ = papers.get(b["name"])
            if now_ is None:
                out.append(["gone", {"paper": b["name"]}])
            elif now_["sha"] != b["sha"]:
                there = all(x in texts.get(b["name"], "") for x in re.split(r" / (?:[^:/]+: )?|: | \| ", reading.norm(b["quote"]).rstrip("…")) if len(x) > 3)
                out.append(["changed_same" if there else "changed", {"paper": b["name"]}])
            if b["day"] and (base - dt.date.fromisoformat(b["day"])).days > YEAR:
                out.append(["old", {"paper": b["name"], "day": b["day"]}])
        if a["at"] and (base - dt.date.fromisoformat(a["at"][:10])).days > YEAR:
            out.append(["answered_long_ago", {"day": a["at"][:10]}])
        return [x for i, x in enumerate(out) if x not in out[:i]]
