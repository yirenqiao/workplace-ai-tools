"""The record. Every line contains the fingerprint of the line before it, so a line that is changed, taken out or put in shows.

A chain alone does not notice when its last lines are cut off. So the newest fingerprint is also kept in a second file, and a
person can write it down ("receipt number") and compare it later. Who can rewrite the database, the second file and the notes on
paper can still cheat: nothing on one PC can prevent that.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
from contextlib import closing
from datetime import datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS ledger (seq INTEGER PRIMARY KEY, at TEXT NOT NULL, kind TEXT NOT NULL, request INTEGER, data TEXT NOT NULL,
  prev TEXT NOT NULL, hash TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS ledger_no_change BEFORE UPDATE ON ledger BEGIN SELECT RAISE(ABORT, 'the record is append-only'); END;
CREATE TRIGGER IF NOT EXISTS ledger_no_delete BEFORE DELETE ON ledger BEGIN SELECT RAISE(ABORT, 'the record is append-only'); END;
"""
START = "0" * 64


def canonical(data) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha(data) -> str:
    return hashlib.sha256((data if isinstance(data, str) else canonical(data)).encode("utf-8", "surrogatepass")).hexdigest()


def line_hash(seq: int, at: str, kind: str, request: int | None, data: str, prev: str) -> str:
    return sha([seq, at, kind, request, data, prev])


class Ledger:
    def __init__(self, path: Path):
        self.path, self.head_path = path, path.with_name("record-head.json")
        self._lock = threading.RLock()
        with self._open() as db:
            db.executescript(SCHEMA)

    def _open(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        return closing(db)

    def add(self, kind: str, request: int | None = None, **data) -> dict:
        with self._lock, self._open() as db:
            db.execute("BEGIN IMMEDIATE")
            last = db.execute("SELECT seq, hash FROM ledger ORDER BY seq DESC LIMIT 1").fetchone()
            seq, prev = (last["seq"] + 1, last["hash"]) if last else (1, START)
            at, text = datetime.now().isoformat(timespec="milliseconds"), canonical(data)
            row = {"seq": seq, "at": at, "kind": kind, "request": request, "data": text, "prev": prev, "hash": line_hash(seq, at, kind, request, text, prev)}
            db.execute("INSERT INTO ledger VALUES (:seq,:at,:kind,:request,:data,:prev,:hash)", row)
            db.commit()
            self._write_head(seq, row["hash"])
        return row

    def _write_head(self, seq: int, value: str) -> None:
        tmp = self.head_path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"seq": seq, "hash": value}), encoding="utf-8")
        os.replace(tmp, self.head_path)

    def rows(self, limit: int = 200, before: int | None = None, request: int | None = None) -> list[dict]:
        where, args = ["1=1"], []
        if before:
            where.append("seq < ?")
            args.append(before)
        if request is not None:
            where.append("request = ?")
            args.append(request)
        with self._open() as db:
            found = db.execute(f"SELECT * FROM ledger WHERE {' AND '.join(where)} ORDER BY seq DESC LIMIT ?", (*args, limit)).fetchall()
        return [{**dict(r), "data": json.loads(r["data"])} for r in found]

    def head(self) -> dict | None:
        try:
            data = json.loads(self.head_path.read_text(encoding="utf-8"))
            return {"seq": int(data["seq"]), "hash": str(data["hash"])}
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def check(self, contents: dict[int, dict] | None = None) -> dict:
        """Goes through the whole chain. ``contents``: request number -> fingerprints of what is stored about it now."""
        broken, prev, expected, last, said, resealed = [], START, 1, None, {}, set()

        def bad(seq: int, what: str, proof: str) -> None:
            broken.append({"seq": seq, "what": what, "key": f"{seq}:{what}:{proof[:16]}"})
        with self._lock:
            with self._open() as db:
                rows = [dict(r) for r in db.execute("SELECT * FROM ledger ORDER BY seq")]
            head = self.head()
        for r in rows:
            real = line_hash(r["seq"], r["at"], r["kind"], r["request"], r["data"], r["prev"])
            if real != r["hash"]:
                bad(r["seq"], "changed", real)
            if r["seq"] != expected or r["prev"] != prev:
                bad(r["seq"], "gap", r["prev"] + str(expected))
            prev, expected, last = r["hash"], r["seq"] + 1, r
            try:
                data = json.loads(r["data"])
            except ValueError:
                continue
            if r["kind"] == "resealed":
                resealed |= set(data.get("keys", []))
            if r["request"] is not None:
                said.setdefault(r["request"], {}).update({k: (v, r["seq"]) for k, v in data.items() if k in ("args_hash", "result_hash")})
        by_seq = {r["seq"]: r["hash"] for r in rows}
        if head and by_seq.get(head["seq"]) != head["hash"]:
            bad(head["seq"], "tail", head["hash"] + str(len(rows)))
        for number, now in (contents or {}).items():
            for name, (value, seq) in said.get(number, {}).items():
                if now.get(name) != value:
                    bad(seq, "content", str(now.get(name)))
        for number, known in said.items():
            if contents is not None and number not in contents:
                bad(next(iter(known.values()))[1], "content", "gone")
        fresh = [b for b in broken if b["key"] not in resealed]
        return {"ok": not fresh, "count": len(rows), "broken": broken, "open": fresh, "no_head": bool(rows) and head is None,
                "receipt": self.receipt(last), "last": last["at"] if last else ""}

    @staticmethod
    def receipt(row: dict | None) -> str:
        return f"{row['seq']}-{row['hash'][:16]}" if row else ""

    def compare(self, receipt: str) -> bool:
        """Does the line that somebody wrote down earlier still stand in the record as it was?"""
        number, _, start = receipt.strip().lower().partition("-")
        if not number.isdigit() or len(start) != 16 or len(number) > 12:
            return False
        with self._open() as db:
            r = db.execute("SELECT * FROM ledger WHERE seq=?", (int(number),)).fetchone()
        return bool(r) and r["hash"][:16] == start and line_hash(r["seq"], r["at"], r["kind"], r["request"], r["data"], r["prev"]) == r["hash"]

    def reseal(self, name: str, note: str, contents: dict[int, dict]) -> dict:
        """A person has seen what does not fit. It stays visible for ever; the record goes on from here."""
        found = self.check(contents)["open"]
        return self.add("resealed", None, name=name, note=note, keys=[b["key"] for b in found], places=[[b["seq"], b["what"]] for b in found])
