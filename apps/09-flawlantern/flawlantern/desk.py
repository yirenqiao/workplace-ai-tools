"""Remembers what was tried in the practice shop and what became of it, and keeps the reports of scanners with the decisions of people."""
from __future__ import annotations

import datetime as dt
import difflib
import gzip
import hashlib
import inspect
import json
import sqlite3
import threading
import time
from collections import Counter
from contextlib import closing
from pathlib import Path

from ai_core.errors import AIError
from ai_core.paths import data_dir

from . import checks, shop, triage, zap
from .kinds import kind_of, rank
from .lab import Lab
from .range import Range
from .watch import Sentinel, simple

SAMPLES = Path(__file__).resolve().parent / "sample_data"
PATIENCE = 45.0          # seconds that BreachLantern may take before the small check answers in its place
FIELDS = ("company", "tester", "period")
_DB = """
CREATE TABLE IF NOT EXISTS lessons (code TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reports (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, source TEXT NOT NULL, sha TEXT NOT NULL, added TEXT NOT NULL, about TEXT NOT NULL, summary TEXT NOT NULL DEFAULT '', raw BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS decisions (report INTEGER NOT NULL, key TEXT NOT NULL, verdict TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '', opinion TEXT NOT NULL DEFAULT '', at TEXT NOT NULL, PRIMARY KEY (report, key));
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
"""


def now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def pair(code: str) -> list[list[str]]:
    """The repair as it stands in the program: [" " | "-" | "+", line]."""
    weak, fixed = (inspect.getsource(getattr(shop, f"{code}_{x}")).replace(f"{code}_{x}", code).rstrip().split("\n") for x in ("weak", "fixed"))
    return [[x[0], x[2:]] for x in difflib.ndiff(weak, fixed) if x[0] in " -+"]


class Desk:
    def __init__(self, folder: Path | None = None):
        self.folder = folder or data_dir() / "flawlantern"
        self.folder.mkdir(parents=True, exist_ok=True)
        self._lock, self._work = threading.RLock(), threading.RLock()
        self._cache: dict[int, tuple[dict, list]] = {}
        with self._open() as db:
            db.executescript(_DB)
            db.commit()
        self.range = Range(self.folder / "range")
        self.sentinel = Sentinel(self.range.log)
        self.lab = Lab(lambda raw: self.add("OWASP Juice Shop", raw, "lab"))
        if not self.meta("samples"):
            self.load_samples()

    # -- storage
    def _open(self):
        db = sqlite3.connect(self.folder / "flawlantern.db", timeout=10)
        db.row_factory = sqlite3.Row
        return closing(db)

    def _all(self, sql: str, args: tuple = ()) -> list[dict]:
        with self._open() as db:
            return [dict(r) for r in db.execute(sql, args)]

    def _do(self, sql: str, args: tuple = ()) -> int:
        with self._lock, self._open() as db:
            cur = db.execute(sql, args)
            db.commit()
            return cur.lastrowid

    def meta(self, key: str, value: str | None = None) -> str:
        if value is not None:
            self._do("INSERT OR REPLACE INTO meta VALUES (?,?)", (key, value))
            return value
        r = self._all("SELECT v FROM meta WHERE k=?", (key,))
        return r[0]["v"] if r else ""

    def company(self, values: dict | None = None) -> dict:
        with self._lock:
            have = json.loads(self.meta("company") or "{}")
            if values is not None:
                have |= {k: str(v).strip()[:200] for k, v in values.items() if k in FIELDS}
                self.meta("company", json.dumps(have, ensure_ascii=False))
        return {k: have.get(k, "") for k in FIELDS}

    def close(self) -> None:
        self.lab.close()
        self.range.stop()

    # -- the practice shop ---------------------------------------------------------------------------------------------
    def _lesson(self, code: str, data: dict | None = None) -> dict:
        if code not in checks.CHECKS:
            raise AIError("lesson_missing")
        if data is not None:
            self._do("INSERT OR REPLACE INTO lessons VALUES (?,?)", (code, json.dumps(data, ensure_ascii=False)))
            return data
        r = self._all("SELECT data FROM lessons WHERE code=?", (code,))
        return json.loads(r[0]["data"]) if r else {"fixed": False, "first": None, "again": None}

    def _ready(self, fixed: set[str]) -> None:
        """The shop runs, with exactly these holes closed."""
        if not self.range.alive() or self.range.fixed != fixed:
            self.range.start(fixed)
            if self.range._lines() < 50:
                checks.ordinary_day(self.range)

    def fixed(self) -> set[str]:
        return {c for c in checks.CHECKS if self._lesson(c)["fixed"]}

    def _visitor(self) -> str:
        n = int(self.meta("visitor") or 0)
        self.meta("visitor", str(n + 1))
        return f"198.18.{n // 254 % 256}.{n % 254 + 1}"          # another one for each try: so every try has a judgement of its own

    def watched(self, on: bool) -> None:
        with self._work:
            if on:          # an empty log would be refused, and a watch needs some ordinary customers to compare with
                self._ready(self.fixed())
                self.sentinel.begin()
            else:
                self.sentinel.end()

    def attack(self, code: str) -> dict:
        """The check of one hole. Before the repair it is the first try, afterwards the test of the repair."""
        with self._work:
            d = self._lesson(code)
            self._ready(self.fixed())
            got = checks.attack(self.range, code, self._visitor())
            got["done"] = time.time()
            if d["fixed"]:
                got["works"] = checks.still_works(self.range, code, "192.0.2.60")
            d["again" if d["fixed"] else "first"] = got
            if not d["fixed"]:
                d["again"] = None
            self._lesson(code, d)
        return self.lesson(code)

    def repair(self, code: str, on: bool) -> dict:
        with self._work:
            d = self._lesson(code)
            if d["fixed"] != on:
                d["fixed"], d["again"] = on, None
                self._lesson(code, d)
                self._ready(self.fixed())
        return self.lesson(code)

    def attack_all(self) -> None:
        for code in checks.CHECKS:
            if not self._lesson(code)["fixed"]:
                self.attack(code)

    def restart(self) -> None:
        """All holes open again, nothing tried yet. The log stays: a log is never rewritten."""
        with self._work:
            self._do("DELETE FROM lessons")
            self._ready(set())

    def _look(self, code: str, d: dict) -> dict:
        """Asks the watch about tries that have no judgement yet."""
        changed = False
        for part in ("first", "again"):
            t = d[part]
            if not t or t.get("watch") or not checks.CHECKS[code].logged:
                continue
            got, late = None, time.time() - t["done"] > PATIENCE
            on = self.sentinel.status() == "on"
            if on and not late:
                try:
                    got = self.sentinel.judged(t["visitor"], t["last_line"], {s["path"].partition("?")[0] for s in t["steps"]})
                except AIError:
                    on = False
            if got is None and (not on or late):
                got = simple(self.range.log, t["visitor"], t["at"]) | {"late": on and late}
            if got:
                t["watch"], changed = got | {"seconds": round(time.time() - t["done"], 1)}, True
        if changed:
            with self._work:          # what was tried in the meantime must not be overwritten
                fresh = self._lesson(code)
                for part in ("first", "again"):
                    if fresh[part] and d[part] and fresh[part]["visitor"] == d[part]["visitor"] and d[part].get("watch"):
                        fresh[part]["watch"] = d[part]["watch"]
                return self._lesson(code, fresh)
        return d

    @staticmethod
    def sight(code: str, t: dict | None) -> str:
        """What a watch saw of a try that got through: all, only the attack, nothing. A setting is no attack, so it leaves nothing to see."""
        if not checks.CHECKS[code].logged:
            return "nothing_to_see"
        if not t or not t.get("watch"):
            return ""
        got = t["watch"]["got"]
        return "blind" if got == "none" else "through" if got in ("yes", "maybe") else "tried"

    def lesson(self, code: str) -> dict:
        d = self._look(code, self._lesson(code))
        out = {"code": code, "logged": checks.CHECKS[code].logged, "fixed": d["fixed"], "base": rank(code, "sure")["base"], "diff": pair(code)}
        for part in ("first", "again"):
            t = d[part]
            out[part] = t and {**{k: v for k, v in t.items() if k != "last_line"}, "sight": self.sight(code, t), "log": self.range.log_line(t["last_line"])}
        return out

    def lessons(self) -> list[dict]:
        out = []
        for code in checks.CHECKS:
            d = self._look(code, self._lesson(code))
            out.append({"code": code, "logged": checks.CHECKS[code].logged, "fixed": d["fixed"], "base": rank(code, "sure")["base"], "through": d["first"] and d["first"]["through"], "sight": self.sight(code, d["first"]), "again": d["again"] and {"through": d["again"]["through"], "works": d["again"].get("works")}, "by": (d["first"] or {}).get("watch", {}).get("by", "")})
        return out

    # -- reports of scanners ----------------------------------------------------------------------------------------------
    def load_samples(self) -> None:
        for r in self._all("SELECT id FROM reports WHERE source LIKE 'sample%'"):
            self.remove(r["id"])
        for source, name in (("sample_shop", shop.NAME), ("sample_juice", "OWASP Juice Shop")):
            path = SAMPLES / f"{source}.json.gz"
            if path.exists():
                self.add(name, gzip.decompress(path.read_bytes()), source)
        self.meta("samples", "1")

    def remove_samples(self) -> None:
        for r in self._all("SELECT id FROM reports WHERE source LIKE 'sample%'"):
            self.remove(r["id"])

    def add(self, name: str, raw: bytes, source: str = "upload") -> int:
        about, cases = zap.read(raw)
        about |= {"places": len(cases), "alerts": len({c.ref for c in cases})}
        sha = hashlib.sha256(raw).hexdigest()
        if source == "upload" and self._all("SELECT id FROM reports WHERE sha=? AND source='upload'", (sha,)):
            raise AIError("report_twice")
        return self._do("INSERT INTO reports (name,source,sha,added,about,raw) VALUES (?,?,?,?,?,?)", (name.strip()[:120] or "report", source, sha, now(), json.dumps(about, ensure_ascii=False), gzip.compress(raw, 5)))

    def remove(self, rid: int) -> None:
        self._row(rid)
        self._do("DELETE FROM reports WHERE id=?", (rid,))
        self._do("DELETE FROM decisions WHERE report=?", (rid,))
        self._cache.pop(rid, None)

    def _row(self, rid: int) -> dict:
        r = self._all("SELECT id, name, source, sha, added, about, summary FROM reports WHERE id=?", (rid,))
        if not r:
            raise AIError("report_missing")
        return {**r[0], "about": json.loads(r[0]["about"])}

    def reports(self) -> list[dict]:
        out = []
        for r in self._all("SELECT id FROM reports ORDER BY id"):
            d = self.report(r["id"])
            out.append({k: d[k] for k in ("id", "name", "source", "added", "about", "counts")})
        return out

    def _groups(self, rid: int) -> list[dict]:
        """One entry for each alert and judgement: the same alert can be right on one page and wrong on another."""
        if rid not in self._cache:
            _, cases = zap.read(gzip.decompress(self._all("SELECT raw FROM reports WHERE id=?", (rid,))[0]["raw"]))
            groups: dict[tuple, dict] = {}
            for c in cases:
                v = triage.judge(c)
                key = hashlib.sha1(f"{c.ref}|{c.name}|{v.verdict}".encode()).hexdigest()[:10]
                g = groups.setdefault((c.ref, c.name, v.verdict), {"key": key, "plugin": c.plugin, "name": c.name, "risk": c.risk, "cwe": c.cwe, "kind": kind_of(c.plugin, c.cwe), "verdict": v.verdict, "source": "zap", "places": []})
                g["places"].append({"id": c.id, "method": c.method, "uri": c.uri[:600], "param": c.param, "attack": c.attack[:400], "status": c.status, "reason": v.reason, "params": v.params, "quote": v.quote, "answer": c.body[:6000], "other": c.other[:600]})
            for g in groups.values():
                g["reason"] = Counter(p["reason"] for p in g["places"]).most_common(1)[0][0]
                g["count"] = len(g["places"])
                g["places"] = g["places"][:60]
            self._cache[rid] = list(groups.values())
        return self._cache[rid]

    def report(self, rid: int, full: bool = False) -> dict:
        row = self._row(rid)
        said = {r["key"]: r for r in self._all("SELECT * FROM decisions WHERE report=?", (rid,))}
        own = {c: self._lesson(c) for c in checks.CHECKS} if row["source"] == "sample_shop" else {}
        found = [dict(g) for g in self._groups(rid)]
        there = {g["kind"] for g in found if g["verdict"] in ("sure", "likely")}
        for code, d in own.items():          # what only the checks of this app found
            if d["first"] and d["first"]["through"] and code not in there:
                t = d["first"]
                found.append({"key": f"own-{code}", "plugin": "", "name": "", "risk": 3, "cwe": "", "kind": code, "verdict": "sure", "source": "own", "reason": "tried_here", "count": 1,
                              "places": [{"id": code, "method": s["method"], "uri": s["path"], "param": "", "attack": "", "status": s["status"], "reason": "tried_here", "params": {}, "quote": t["proof"], "answer": s["answer"], "other": ""} for s in t["steps"][-1:]]})
        for g in found:
            s = said.get(g["key"], {})
            g["said"], g["note"], g["opinion"] = s.get("verdict", ""), s.get("note", ""), json.loads(s["opinion"]) if s.get("opinion") else None
            g["final"] = g["said"] or g["verdict"]
            d = own.get(g["kind"]) if g["final"] in ("sure", "likely") else None
            g["lesson"] = d and d["first"] and {"through": d["first"]["through"], "sight": self.sight(g["kind"], d["first"]), "repaired": bool(d["fixed"] and d["again"] and not d["again"]["through"])}
            g["rank"] = rank(g["kind"], g["final"], bool(g["lesson"] and g["lesson"]["sight"] == "blind"), g["risk"])
            if g["lesson"] and g["lesson"]["repaired"]:
                g["rank"] |= {"when": "done"}
            if not full:
                g["places"] = [{k: v for k, v in p.items() if k != "answer"} for p in g["places"]]
        order = {"now": 0, "month": 1, "later": 2, "done": 3, "none": 4}
        found.sort(key=lambda g: (order[g["rank"]["when"]], -g["rank"]["score"], g["name"]))
        counts = {"places": sum(g["count"] for g in found if g["source"] == "zap"), "alerts": len({g["name"] for g in found if g["source"] == "zap"}), "real": sum(g["final"] in ("sure", "likely") for g in found), "unsure": sum(g["final"] == "unsure" for g in found), "false": sum(g["final"] == "false" for g in found), "notice": sum(g["final"] == "notice" for g in found), "own": sum(g["source"] == "own" for g in found),
                  "false_places": sum(g["count"] for g in found if g["final"] == "false"), **{w: sum(g["rank"]["when"] == w for g in found) for w in order}}
        return {**{k: row[k] for k in ("id", "name", "source", "sha", "added", "about", "summary")}, "findings": found, "counts": counts}

    def finding(self, rid: int, key: str) -> dict:
        g = next((g for g in self.report(rid, full=True)["findings"] if g["key"] == key), None)
        if g is None:
            raise AIError("finding_missing")
        return g

    def decide(self, rid: int, key: str, verdict: str | None = None, note: str | None = None, opinion: dict | None = None) -> dict:
        self.finding(rid, key)
        if verdict not in (None, "", "likely", "false", "unsure", "notice"):
            raise AIError("bad_input", field="verdict")
        with self._lock:
            r = (self._all("SELECT * FROM decisions WHERE report=? AND key=?", (rid, key)) or [{"verdict": "", "note": "", "opinion": ""}])[0]
            self._do("INSERT OR REPLACE INTO decisions VALUES (?,?,?,?,?,?)", (rid, key, r["verdict"] if verdict is None else verdict, r["note"] if note is None else note.strip()[:1000], r["opinion"] if opinion is None else json.dumps(opinion, ensure_ascii=False), now()))
        return self.finding(rid, key)

    def summary(self, rid: int, text: str) -> None:
        self._row(rid)
        self._do("UPDATE reports SET summary=? WHERE id=?", (text[:6000], rid))
