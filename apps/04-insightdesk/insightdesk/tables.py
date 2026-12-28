"""The data sets: storing them, what can be measured in them, and a connection on which nothing can be changed.

The rules of the read-only connection come from the author's own InsightDesk project (github.com/yirenqiao/1219).
"""
from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from ai_core import sensitivity
from ai_core.errors import AIError
from ai_core.paths import data_dir

QUERY_SECONDS, MAX_RESULT = 15, 5000
_NOT_ADDED = re.compile(r"単価|(?<!原)価格?$|率|割合|平均|年齢|時給|気温|温度|price|rate|ratio|age", re.I)
_MONEY = re.compile(r"金額|売上|売り上げ|原価|粗利|利益|費用|経費|支払|単価|価格|予算|目標|給与|円|amount|sales|price|cost|profit|revenue", re.I)
_MAIN = re.compile(r"^(?:売上(?:金額|高|額)?|金額|受注(?:金額|額)|費用|支払(?:金額|額)|amount|sales|revenue)$", re.I)
_BAD_FUNCTIONS = {"load_extension", "readfile", "writefile", "edit", "fts3_tokenizer", "zipfile", "fsdir", "sqlite_dbpage"}

_DB = """
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sets (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE, level TEXT NOT NULL, columns TEXT NOT NULL,
  metrics TEXT NOT NULL, info TEXT NOT NULL, rows INTEGER NOT NULL, added TEXT NOT NULL, sample INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS saved (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, set_id INTEGER NOT NULL, plan TEXT NOT NULL, added TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reports (id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT NOT NULL, set_id INTEGER, month TEXT NOT NULL, state TEXT NOT NULL,
  confirmed INTEGER NOT NULL DEFAULT 0, data TEXT NOT NULL);
"""


def q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def literal(value) -> str:
    if isinstance(value, bool) or value is None:
        return "NULL"
    if isinstance(value, (int, float)):
        return repr(value)
    return "'" + str(value).replace("'", "''") + "'"


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def metrics_for(columns: list[dict]) -> list[dict]:
    """What can be measured without anybody defining anything. a, b: {agg, column}; ratio = a / b, diff = a - b,
    margin = (a - b) / a."""
    out, by_name = [], {c["name"]: c for c in columns}
    numbers = [c["name"] for c in columns if c["kind"] == "number"]

    def fmt(name: str) -> str:
        return "yen" if _MONEY.search(name) else "number"
    for name in sorted(numbers, key=lambda n: (not _MAIN.search(n), not _MONEY.search(n))):
        if not _NOT_ADDED.search(name):
            out.append({"id": f"sum:{name}", "kind": "agg", "a": {"agg": "sum", "column": name}, "format": fmt(name)})
    out.append({"id": "count", "kind": "agg", "a": {"agg": "count", "column": ""}, "format": "number"})
    for name in numbers:
        out.append({"id": f"avg:{name}", "kind": "agg", "a": {"agg": "avg", "column": name}, "format": fmt(name)})
    for c in columns:
        if c["kind"] == "text":
            out.append({"id": f"distinct:{c['name']}", "kind": "agg", "a": {"agg": "distinct", "column": c["name"]}, "format": "number"})

    def first(pattern: str, kind: str = "number") -> str | None:
        return next((n for n, c in by_name.items() if c["kind"] == kind and re.search(pattern, n)), None)
    sales, cost, profit = first(r"^(?:売上(?:金額|高|額)?|金額)$"), first(r"原価|仕入"), first(r"粗利|利益(?!率)")
    amount, customer = first(r"数量|個数"), first(r"顧客|得意先|取引先|お客", "text")

    def add(name: str, kind: str, a: tuple, b: tuple, form: str) -> None:
        out.append({"id": f"own:{name}", "name": name, "kind": kind, "a": {"agg": a[0], "column": a[1]}, "b": {"agg": b[0], "column": b[1]}, "format": form})
    if sales and cost and not profit:
        add("粗利", "diff", ("sum", sales), ("sum", cost), "yen")
        add("粗利率", "margin", ("sum", sales), ("sum", cost), "percent")
    if sales and profit:
        add("粗利率" if "粗利" in profit else "利益率", "ratio", ("sum", profit), ("sum", sales), "percent")
    if sales and amount:
        add("平均単価", "ratio", ("sum", sales), ("sum", amount), "yen")
    if sales and customer:
        add("客単価", "ratio", ("sum", sales), ("distinct", customer), "yen")
    return out


class Tables:
    def __init__(self, path: Path | None = None):
        self.path = path or data_dir() / "insightdesk.db"
        self.data = self.path.with_name(self.path.stem + "-data.db")        # only this file can be reached by a query
        self._lock = threading.RLock()
        self._values: dict[tuple[int, str], list[str]] = {}
        with self._open() as db:
            db.executescript(_DB)
            first = db.execute("SELECT 1 FROM meta WHERE k='samples'").fetchone() is None
        with closing(sqlite3.connect(self.data)) as db:
            db.execute("PRAGMA journal_mode = WAL")
        if first:
            self.load_samples()

    def _open(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        return closing(db)

    # -- samples --------------------------------------------------------------------
    def load_samples(self) -> None:
        from . import samples
        for item in self.list():
            if item["sample"]:
                self.delete(item["id"])
        for item in samples.tables(datetime.now().date()):
            self.add(item["name"], item["columns"], item["rows"], {"fixes": {}, "totals": [], "notes": []}, sample=True)
        with self._open() as db:
            db.execute("INSERT OR REPLACE INTO meta VALUES ('samples', '1')")
            db.commit()

    def reset(self) -> None:
        """Back to the first start, for the next demonstration."""
        for item in self.list():
            self.delete(item["id"])
        with self._open() as db:
            for table in ("saved", "reports", "sqlite_sequence"):
                db.execute(f"DELETE FROM {table}")
            db.execute("DELETE FROM meta WHERE k LIKE 'words:%'")
            db.commit()
        self.load_samples()

    # -- data sets --------------------------------------------------------------------
    @staticmethod
    def _row(row) -> dict:
        return {**dict(row), "columns": json.loads(row["columns"]), "metrics": json.loads(row["metrics"]), "info": json.loads(row["info"])}

    def list(self) -> list[dict]:
        with self._open() as db:
            return [self._row(r) for r in db.execute("SELECT * FROM sets ORDER BY id")]

    def get(self, set_id: int) -> dict:
        with self._open() as db:
            row = db.execute("SELECT * FROM sets WHERE id=?", (set_id,)).fetchone()
        if row is None:
            raise AIError("set_missing")
        return self._row(row)

    def add(self, name: str, columns: list[dict], rows: list[list], info: dict, sample: bool = False) -> dict:
        name = re.sub(r"[\x00-\x1f\"]", "", name).strip()[:60] or "表"
        taken = {s["name"].lower() for s in self.list()}
        base, n = name, 2
        while name.lower() in taken or name.lower().startswith("sqlite"):
            name, n = f"{base}_{n}", n + 1
        level = sensitivity.classify(" ".join([name, *(c["name"] for c in columns), *(str(v) for r in rows[:200] for v in r if isinstance(v, str))]), floor="internal")["level"]
        with self._lock:
            self._write(name, columns, rows, create=True)
            with self._open() as db:
                set_id = db.execute("INSERT INTO sets (name,level,columns,metrics,info,rows,added,sample) VALUES (?,?,?,?,?,?,?,?)",
                                    (name, level, json.dumps(columns, ensure_ascii=False), json.dumps(metrics_for(columns), ensure_ascii=False),
                                     json.dumps(info, ensure_ascii=False), len(rows), now(), int(sample))).lastrowid
                db.commit()
        return self.get(set_id)

    def _write(self, name: str, columns: list[dict], rows: list[list], create: bool) -> None:
        kinds = {"number": "NUMERIC", "date": "TEXT", "text": "TEXT"}
        with closing(sqlite3.connect(self.data, timeout=10)) as db:
            if create:
                db.execute(f"CREATE TABLE {q(name)} ({', '.join(q(c['name']) + ' ' + kinds[c['kind']] for c in columns)})")
            db.executemany(f"INSERT INTO {q(name)} VALUES ({','.join('?' * len(columns))})", rows)
            db.commit()

    def append(self, set_id: int, columns: list[dict], rows: list[list], info: dict) -> dict:
        """The next month. The columns have to be the same; the order may differ."""
        old = self.get(set_id)
        have = {c["name"]: i for i, c in enumerate(columns)}
        if set(have) != {c["name"] for c in old["columns"]} or any(columns[have[c["name"]]]["kind"] != c["kind"] for c in old["columns"]):
            raise AIError("append_columns")
        ordered = [[r[have[c["name"]]] for c in old["columns"]] for r in rows]
        with closing(sqlite3.connect(self.data)) as db:
            known = {tuple(r) for r in db.execute(f"SELECT * FROM {q(old['name'])}")}
        already = sum(tuple(r) in known for r in ordered)
        if already == len(ordered):
            raise AIError("append_twice")
        with self._lock:
            self._write(old["name"], old["columns"], ordered, create=False)
            merged = {**old["info"], "notes": [*([{"code": "already", "count": already}] if already else []), *info.get("notes", [])], "totals": info.get("totals", []), "fixes": info.get("fixes", {})}
            with self._open() as db:
                db.execute("UPDATE sets SET rows=rows+?, info=? WHERE id=?", (len(ordered), json.dumps(merged, ensure_ascii=False), set_id))
                db.commit()
            self._values.clear()
        return self.get(set_id)

    def update(self, set_id: int, level: str | None = None, metrics: list[dict] | None = None) -> dict:
        item = self.get(set_id)
        if level is not None and level not in sensitivity.LEVELS:
            raise AIError("bad_setting", name="level")
        if metrics is not None:
            names = {c["name"] for c in item["columns"]}
            for m in metrics:
                parts = [m.get("a")] + ([m.get("b")] if m.get("kind") != "agg" else [])
                if m.get("kind") not in ("agg", "ratio", "diff", "margin") or any(not isinstance(p, dict) or p.get("agg") not in ("sum", "avg", "count", "distinct", "min", "max")
                                                                      or (p["agg"] != "count" and p.get("column") not in names) for p in parts):
                    raise AIError("bad_input")
        with self._open() as db:
            db.execute("UPDATE sets SET level=?, metrics=? WHERE id=?", (level or item["level"], json.dumps(metrics if metrics is not None else item["metrics"], ensure_ascii=False), set_id))
            db.commit()
        return self.get(set_id)

    def delete(self, set_id: int) -> None:
        item = self.get(set_id)
        with self._lock:
            with closing(sqlite3.connect(self.data, timeout=10)) as db:
                db.execute(f"DROP TABLE IF EXISTS {q(item['name'])}")
                db.commit()
            with self._open() as db:
                for sql in ("DELETE FROM sets WHERE id=?", "DELETE FROM saved WHERE set_id=?"):
                    db.execute(sql, (set_id,))
                db.execute("DELETE FROM meta WHERE k=?", (f"words:{set_id}",))
                db.commit()
            self._values.clear()

    def values(self, item: dict, column: str, limit: int = 3000) -> list[str]:
        """The different words in a text column, most frequent first."""
        key = (item["id"], column)
        if key not in self._values:
            _, rows = self.run(f"SELECT {q(column)}, COUNT(*) FROM {q(item['name'])} WHERE {q(column)} IS NOT NULL GROUP BY 1 ORDER BY 2 DESC LIMIT {limit}", limit)
            self._values[key] = [r[0] for r in rows]
        return self._values[key]

    def preview(self, item: dict, limit: int = 20) -> list[list]:
        return self.run(f"SELECT * FROM {q(item['name'])} LIMIT {int(limit)}")[1]

    # -- queries: read only, one statement, a time limit --------------------------------------------
    def run(self, sql: str, limit: int = MAX_RESULT, seconds: float = QUERY_SECONDS) -> tuple[list[str], list[tuple]]:
        """Runs one SELECT on a connection that cannot change anything, whatever the text says."""
        word = re.match(r"\s*(?:--[^\n]*\n\s*|/\*.*?\*/\s*)*(\w+)", sql or "", re.S)
        if not word or word[1].lower() not in ("select", "with", "values"):
            raise AIError("sql_read_only")
        denied: list[str] = []

        def judge(action, first, second, database, _source):
            if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_RECURSIVE):
                return sqlite3.SQLITE_OK
            if action == sqlite3.SQLITE_READ and not (first or "").lower().startswith(("sqlite_", "pragma_")):
                return sqlite3.SQLITE_OK
            if action == sqlite3.SQLITE_FUNCTION and (second or "").lower() not in _BAD_FUNCTIONS:
                return sqlite3.SQLITE_OK
            denied.append(str(action))
            return sqlite3.SQLITE_DENY
        end = time.monotonic() + seconds
        with closing(sqlite3.connect(f"file:{quote(str(self.data))}?mode=ro", uri=True, timeout=5, isolation_level=None)) as db:
            try:
                db.execute("PRAGMA query_only = ON")
                db.execute("PRAGMA trusted_schema = OFF")
                for name, value in (("SQLITE_LIMIT_ATTACHED", 0), ("SQLITE_LIMIT_LENGTH", 20_000_000), ("SQLITE_LIMIT_SQL_LENGTH", 100_000), ("SQLITE_LIMIT_EXPR_DEPTH", 200)):
                    db.setlimit(getattr(sqlite3, name), value)
                db.set_progress_handler(lambda: time.monotonic() > end, 5000)
                db.set_authorizer(judge)
                cursor = db.execute(sql)
                rows = cursor.fetchmany(limit)
                return [d[0] for d in cursor.description or []], rows
            except (sqlite3.Error, sqlite3.Warning, ValueError) as exc:
                if denied:
                    raise AIError("sql_read_only") from exc
                if "interrupted" in str(exc):
                    raise AIError("sql_slow", seconds=int(seconds)) from exc
                if "one statement" in str(exc):
                    raise AIError("sql_one") from exc
                raise AIError("sql_error", detail=str(exc)[:200]) from exc

    # -- the company's own words ----------------------------------------------------------------------------
    def words(self, set_id: int) -> dict:
        """{word: target} that people have confirmed; these words need no AI any more."""
        with self._open() as db:
            row = db.execute("SELECT v FROM meta WHERE k=?", (f"words:{set_id}",)).fetchone()
        return json.loads(row[0]) if row else {}

    def learn(self, set_id: int, word: str, target: dict | None) -> dict:
        known = self.words(set_id)
        known.pop(word, None)
        if target:
            known[word] = target
        with self._open() as db:
            db.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (f"words:{set_id}", json.dumps(dict(list(known.items())[-500:]), ensure_ascii=False)))
            db.commit()
        return known

    # -- saved questions ---------------------------------------------------------------------------------
    def saved(self) -> list[dict]:
        with self._open() as db:
            return [{**dict(r), "plan": json.loads(r["plan"])} for r in db.execute("SELECT * FROM saved ORDER BY id")]

    def save(self, name: str, set_id: int, plan: dict) -> list[dict]:
        with self._open() as db:
            db.execute("INSERT INTO saved (name,set_id,plan,added) VALUES (?,?,?,?)", (name.strip()[:120] or "集計", set_id, json.dumps(plan, ensure_ascii=False), now()))
            db.commit()
        return self.saved()

    def unsave(self, saved_id: int) -> list[dict]:
        with self._open() as db:
            db.execute("DELETE FROM saved WHERE id=?", (saved_id,))
            db.commit()
        return self.saved()
