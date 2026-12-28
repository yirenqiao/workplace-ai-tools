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

from ai_core import i18n, sensitivity
from ai_core.errors import AIError
from ai_core.paths import data_dir

from . import roles, values

LOCALES = Path(__file__).resolve().parent / "locales"
QUERY_SECONDS, MAX_RESULT = 15, 5000
USUAL = tuple(f"own:{key}" for key in ("gross_profit", "gross_margin", "average_price", "order_value", "sales_per_customer"))         # called in the locale files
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


def metrics_for(columns: list[dict], table: str = "") -> list[dict]:
    """What can be measured without anybody defining anything. a, b: {agg, column}; ratio = a / b, diff = a - b, margin = (a - b) / a.

    format: money (whole pounds), price (with pence), number, percent. The usual figures of a trading company have no name here but only
    an id, own:gross_profit; what they are called is in the locale files."""
    out, numbers, found = [], [c["name"] for c in columns if c["kind"] == "number"], roles.of(columns, table)
    main, units = found.get("sales") or found.get("spend"), {c["name"]: c.get("unit") for c in columns}
    for name in sorted(numbers, key=lambda n: (n != main, not roles.is_money(n))):
        if roles.role(name, "number") not in ("price", "share") and units[name] != "%":       # nobody adds up prices or rates
            out.append({"id": f"sum:{name}", "kind": "agg", "a": {"agg": "sum", "column": name}, "format": "money" if roles.is_money(name) else "number"})
    out.append({"id": "count", "kind": "agg", "a": {"agg": "count", "column": ""}, "format": "number"})
    for name in numbers:
        out.append({"id": f"avg:{name}", "kind": "agg", "a": {"agg": "avg", "column": name}, "format": "percent" if units.get(name) == "%" else "price" if roles.is_money(name) else "number"})
    for c in columns:
        if c["kind"] == "text":
            out.append({"id": f"distinct:{c['name']}", "kind": "agg", "a": {"agg": "distinct", "column": c["name"]}, "format": "number"})

    def own(key: str, kind: str, a: tuple, b: tuple, form: str) -> None:
        if all(column in [c["name"] for c in columns] for _, column in (a, b)):
            out.append({"id": f"own:{key}", "kind": kind, "a": {"agg": a[0], "column": a[1]}, "b": {"agg": b[0], "column": b[1]}, "format": form})
    sales, cost, profit = found.get("sales"), found.get("cost"), found.get("profit")
    if profit:
        own("gross_margin", "ratio", ("sum", profit), ("sum", sales), "percent")
    else:
        own("gross_profit", "diff", ("sum", sales), ("sum", cost), "money")
        own("gross_margin", "margin", ("sum", sales), ("sum", cost), "percent")
    own("average_price", "ratio", ("sum", sales), ("sum", found.get("units")), "price")
    own("order_value", "ratio", ("sum", sales), ("distinct", found.get("order")), "price")
    own("sales_per_customer", "ratio", ("sum", sales), ("distinct", found.get("customer")), "price")
    return out


def inside(name: str, lang: str) -> str:
    """The name of a column in the middle of an English sentence: "net amount", but "VAT"."""
    return name[:1].lower() + name[1:] if lang == "en" and re.match(r"[A-Z][a-z]", name) else name


def _many(name: str) -> str:
    """"Customer" -> "customers", "Sales person" -> "sales people", "Order no." -> "orders": for "Number of ..." in English."""
    word = re.sub(r"\s*\b(?:no|number|id|code|ref|reference)\b\.?$", "", name, flags=re.I) or name
    word = inside(word, "en")
    if re.search(r"[^a-z]$", word):
        return word
    return re.sub(r"person$", "people", word) if word.endswith("person") else re.sub(r"(?<=[^aeiou])y$", "ie", re.sub(r"(s|x|ch|sh)$", r"\1e", word)) + "s"


def names(item: dict, lang: str = "en") -> dict[str, str]:
    """metric id -> what it is called on the screen, in the files, and to the model"""
    texts, out, units = i18n.bundle(lang, LOCALES), {}, {c["name"]: f" ({c['unit']})" for c in item["columns"] if c.get("unit", "%") != "%"}
    orders, spend = (roles.of(item["columns"], item["name"]).get(k) for k in ("order", "spend"))
    for m in item["metrics"]:
        agg, column = m["a"]["agg"], m["a"]["column"]
        if agg == "distinct" and m["kind"] == "agg" and column == orders:
            out[m["id"]] = texts["metric.orders"]
            continue
        if agg == "sum" and column == spend and re.fullmatch(r"(?:net |total )?(?:amount|value|total|sum)|金額", column, re.I):         # "Total amount" of what?
            out[m["id"]] = texts["metric.spend"]
            continue
        if lang == "en" and column and not roles.is_japanese(column):
            column = _many(column) if agg == "distinct" else inside(column, lang)
        out[m["id"]] = m.get("name") or texts.get(f"metric.{m['id'][4:]}" if m["id"].startswith("own:") else f"metric.{agg}", "{name}").replace("{name}", column) + units.get(m["a"]["column"], "")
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
            self.add(item["name"], item["columns"], item["rows"], {"fixes": {}, "totals": [], "notes": [], "currency": item["currency"]}, sample=True)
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
        """The first version knew no other money than yen and wrote no currency down."""
        info = {"currency": "JPY", **json.loads(row["info"])}
        return {**dict(row), "columns": json.loads(row["columns"]), "metrics": json.loads(row["metrics"].replace('"format": "yen"', '"format": "money"')), "info": info}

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
        name = re.sub(r"[\x00-\x1f\"]", "", name).strip()[:60] or "Table"
        taken = {s["name"].lower() for s in self.list()}
        base, n = name, 2
        while name.lower() in taken or name.lower().startswith("sqlite"):
            name, n = f"{base}_{n}", n + 1
        level = sensitivity.classify(" ".join([name, *(c["name"] for c in columns), *(str(v) for r in rows[:200] for v in r if isinstance(v, str))]), floor="internal")["level"]
        with self._lock:
            self._write(name, columns, rows, create=True)
            with self._open() as db:
                set_id = db.execute("INSERT INTO sets (name,level,columns,metrics,info,rows,added,sample) VALUES (?,?,?,?,?,?,?,?)",
                                    (name, level, json.dumps(columns, ensure_ascii=False), json.dumps(metrics_for(columns, name), ensure_ascii=False),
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

    def update(self, set_id: int, level: str | None = None, metrics: list[dict] | None = None, currency: str | None = None) -> dict:
        item = self.get(set_id)
        if currency is not None and currency not in values.SIGNS:
            raise AIError("bad_setting", name="currency")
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
            db.execute("UPDATE sets SET level=?, metrics=?, info=? WHERE id=?", (level or item["level"], json.dumps(metrics if metrics is not None else item["metrics"], ensure_ascii=False),
                                                                                 json.dumps({**item["info"], "currency": currency or item["info"]["currency"]}, ensure_ascii=False), set_id))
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
            db.execute("INSERT INTO saved (name,set_id,plan,added) VALUES (?,?,?,?)", (name.strip()[:120] or "Question", set_id, json.dumps(plan, ensure_ascii=False), now()))
            db.commit()
        return self.saved()

    def unsave(self, saved_id: int) -> list[dict]:
        with self._open() as db:
            db.execute("DELETE FROM saved WHERE id=?", (saved_id,))
            db.commit()
        return self.saved()
