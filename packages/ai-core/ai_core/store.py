"""Audit log and savings meter, in one small SQLite file.

The audit log never contains the text itself: only when, what for, where it was processed,
how confidential it was, and a keyed hash. The hash uses a random key that stays on this PC,
so nobody can guess a short text by hashing candidates.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
import threading
from contextlib import closing
from datetime import datetime
from pathlib import Path

from .paths import data_dir

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, app TEXT NOT NULL, feature TEXT NOT NULL,
  destination TEXT NOT NULL, model TEXT NOT NULL, level TEXT NOT NULL, masked INTEGER NOT NULL,
  hash TEXT NOT NULL, seconds REAL, result TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS savings (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, app TEXT NOT NULL, feature TEXT NOT NULL,
  count INTEGER NOT NULL, minutes REAL NOT NULL, ref TEXT, UNIQUE(app, feature, ref));
"""


class Store:
    def __init__(self, path: Path | None = None):
        self.path = path or data_dir() / "ai-core.db"
        self._lock = threading.Lock()
        with self._open() as db:
            db.executescript(_SCHEMA)
            db.execute("INSERT OR IGNORE INTO meta VALUES ('hash_key', ?)", (secrets.token_hex(32),))
            db.commit()
            self._key = bytes.fromhex(db.execute("SELECT v FROM meta WHERE k='hash_key'").fetchone()[0])

    def _open(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        return closing(db)

    # -- audit ---------------------------------------------------------------
    def audit(self, app: str, feature: str, destination: str, model: str, level: str, masked: int, text: str,
              seconds: float | None, result: str = "ok") -> None:
        digest = hmac.new(self._key, text.encode("utf-8"), hashlib.sha256).hexdigest()[:16]
        with self._lock, self._open() as db:
            db.execute("INSERT INTO audit (ts,app,feature,destination,model,level,masked,hash,seconds,result) "
                       "VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (datetime.now().isoformat(timespec="seconds"), app, feature, destination, model, level,
                        masked, digest, seconds, result))
            db.commit()

    def audit_rows(self, limit: int = 200) -> list[dict]:
        with self._open() as db:
            return [dict(r) for r in db.execute("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,))]

    def audit_summary(self) -> dict:
        with self._open() as db:
            return {r[0]: r[1] for r in db.execute("SELECT destination, COUNT(*) FROM audit GROUP BY destination")}

    # -- savings ---------------------------------------------------------------
    def add_saving(self, app: str, feature: str, minutes: float, ref: str | None = None, count: int = 1) -> bool:
        """Records time saved. The same ``ref`` counts only once."""
        with self._lock, self._open() as db:
            cur = db.execute("INSERT OR IGNORE INTO savings (ts,app,feature,count,minutes,ref) VALUES (?,?,?,?,?,?)",
                             (datetime.now().isoformat(timespec="seconds"), app, feature, count, minutes, ref))
            db.commit()
            return cur.rowcount == 1

    def remove_saving(self, app: str, feature: str, ref: str) -> None:
        with self._lock, self._open() as db:
            db.execute("DELETE FROM savings WHERE app=? AND feature=? AND ref=?", (app, feature, ref))
            db.commit()

    def savings(self, month: str, hourly_wage: float) -> dict:
        """Total of one month (YYYY-MM). money = count x minutes / 60 x hourly wage."""
        with self._open() as db:
            rows = [dict(r) for r in db.execute(
                "SELECT app, feature, SUM(count) AS count, SUM(count*minutes) AS total_minutes FROM savings "
                "WHERE substr(ts,1,7)=? GROUP BY app, feature ORDER BY total_minutes DESC", (month,))]
            days = [dict(r) for r in db.execute(
                "SELECT substr(ts,1,10) AS day, SUM(count*minutes) AS minutes FROM savings "
                "WHERE substr(ts,1,7)=? GROUP BY day ORDER BY day", (month,))]
        for row in rows:
            row["money"] = round(row["total_minutes"] / 60 * hourly_wage, 2)
        minutes = sum(r["total_minutes"] for r in rows)
        return {"month": month, "minutes": minutes, "money": round(minutes / 60 * hourly_wage, 2),
                "hourly_wage": hourly_wage, "rows": rows, "days": days}
