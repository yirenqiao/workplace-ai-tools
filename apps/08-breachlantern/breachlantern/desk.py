"""Keeps the log files as they came (with their fingerprints), runs the analysis over all of them, and remembers what people decided.

The files are never changed. The analysis can be repeated at any time and gives the same result; decisions of people are kept apart from it.
"""
from __future__ import annotations

import datetime as dt
import gzip
import hashlib
import ipaddress
import json
import re
import shutil
import sqlite3
import threading
import traceback
from contextlib import closing
from pathlib import Path

from ai_core.errors import AIError
from ai_core.paths import data_dir

from . import judge, read
from .judge import ORDER, Analysis, Incident, Step

SAMPLES = Path(__file__).resolve().parent / "sample_data"
MAX_UPLOAD = 100 * 1024 ** 2
STATES = ("new", "working", "closed", "harmless")
_DB = """
CREATE TABLE IF NOT EXISTS logs (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, sha TEXT NOT NULL, size INTEGER NOT NULL, added TEXT NOT NULL, sample INTEGER NOT NULL DEFAULT 0, watch TEXT NOT NULL DEFAULT '', zone TEXT NOT NULL DEFAULT '', year INTEGER, info TEXT NOT NULL DEFAULT '{}', error TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS cases (key TEXT PRIMARY KEY, state TEXT NOT NULL DEFAULT 'new', note TEXT NOT NULL DEFAULT '', facts TEXT NOT NULL DEFAULT '{}', reports TEXT NOT NULL DEFAULT '{}', updated TEXT NOT NULL, seen TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS acts (id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT NOT NULL, at TEXT NOT NULL, code TEXT NOT NULL, note TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS known (ip TEXT PRIMARY KEY, note TEXT NOT NULL DEFAULT '', added TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reviews (id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, lines INTEGER NOT NULL, files INTEGER NOT NULL, counts TEXT NOT NULL, until TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
"""
COMPANY = ("name", "address", "department", "person", "phone", "mail", "customers", "corporate", "ico")


def now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def zone_of(text: str) -> dt.tzinfo:
    """"uk" (or nothing): British time with its summer time. Else a fixed difference such as +09:00."""
    if text in ("", "uk"):
        return read.UK
    m = re.fullmatch(r"([+-])(\d{2}):(\d{2})", text)
    if not m or int(m[2]) > 14 or int(m[3]) > 59:
        raise AIError("bad_input", field="zone")
    return dt.timezone((-1 if m[1] == "-" else 1) * dt.timedelta(hours=int(m[2]), minutes=int(m[3])))


class Desk:
    def __init__(self, folder: Path | None = None):
        self.folder = folder or data_dir() / "breachlantern"
        (self.folder / "logs").mkdir(parents=True, exist_ok=True)
        self._lock, self._run = threading.RLock(), threading.Lock()
        self._wake, self._stop, self._thread = threading.Event(), threading.Event(), None
        self.state: dict = {"state": "idle", "at": ""}
        self.incidents: dict[str, dict] = {}
        self.totals: dict = {}
        self.calm: list[dict] = []
        self._texts: dict[int, list[str]] = {}
        with self._open() as db:
            db.executescript(_DB)
            db.commit()
            first = db.execute("SELECT 1 FROM meta WHERE k='samples'").fetchone() is None
        if first:
            self.load_samples()

    def _open(self):
        db = sqlite3.connect(self.folder / "breachlantern.db", timeout=10)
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
        have = json.loads(self.meta("company") or "{}")
        if values is not None:
            have |= {k: str(v).strip()[:300] for k, v in values.items() if k in COMPANY}
            self.meta("company", json.dumps(have, ensure_ascii=False))
        return {k: have.get(k, "") for k in COMPANY}

    # -- samples ----------------------------------------------------------------------------------------------------
    def load_samples(self) -> None:
        self.remove_samples(quiet=True)
        about = json.loads((SAMPLES / "samples.json").read_text(encoding="utf-8"))
        for f in about["files"]:
            self.add(f["name"], (SAMPLES / "files" / f["name"]).read_bytes(), zone=about["zone"], year=about["year"], sample=True)
        if not self.company()["name"]:
            self.company(about["company"])
        self.meta("samples", "1")
        self.refresh()

    def remove_samples(self, quiet: bool = False) -> None:
        about = json.loads((SAMPLES / "samples.json").read_text(encoding="utf-8"))
        for r in self._all("SELECT id FROM logs WHERE sample=1"):
            self.remove(r["id"], quiet=True)
        if self.company()["name"] == about["company"]["name"]:
            self.meta("company", "{}")
        if not quiet:
            self.refresh()

    # -- files ------------------------------------------------------------------------------------------------------
    def logs(self) -> list[dict]:
        out = []
        for r in self._all("SELECT * FROM logs ORDER BY id"):
            out.append({k: r[k] for k in ("id", "name", "sha", "size", "added", "watch", "zone", "year")} | {"sample": bool(r["sample"]), "info": json.loads(r["info"]), "error": json.loads(r["error"]) if r["error"] else None})
        return out

    def _place(self, lid: int) -> Path:
        return self.folder / "logs" / f"{int(lid)}.log.gz"

    def add(self, name: str, raw: bytes, zone: str = "", year: int | None = None, sample: bool = False, watch: str = "") -> int:
        name = Path(name.replace("\\", "/")).name.strip()[:200] or "log.txt"
        if len(raw) > MAX_UPLOAD:
            raise AIError("log_too_big", mb=MAX_UPLOAD // 1024 ** 2)
        if zone:
            zone_of(zone)
        sha = hashlib.sha256(raw).hexdigest()
        if not watch and self._all("SELECT id FROM logs WHERE sha=? AND watch=''", (sha,)):
            raise AIError("log_twice", name=name)
        read.read(0, name, raw, zone_of(zone), year)          # says at once if it cannot be read
        lid = self._do("INSERT INTO logs (name,sha,size,added,sample,watch,zone,year) VALUES (?,?,?,?,?,?,?,?)", (name, sha, len(raw), now(), int(sample), watch, zone, year))
        with gzip.open(self._place(lid), "wb", 5) as f:
            f.write(raw)
        return lid

    def original(self, lid: int) -> tuple[str, bytes]:
        r = self._all("SELECT name FROM logs WHERE id=?", (lid,))
        if not r or not self._place(lid).exists():
            raise AIError("log_missing")
        with gzip.open(self._place(lid)) as f:
            return r[0]["name"], f.read()

    def remove(self, lid: int, quiet: bool = False) -> None:
        if not self._all("SELECT id FROM logs WHERE id=?", (lid,)):
            raise AIError("log_missing")
        self._do("DELETE FROM logs WHERE id=?", (lid,))
        self._place(lid).unlink(missing_ok=True)
        self._texts.pop(lid, None)
        if not quiet:
            self.refresh()

    def set_zone(self, lid: int, zone: str) -> None:
        zone_of(zone)
        self._do("UPDATE logs SET zone=? WHERE id=?", (zone, lid))
        self.refresh()

    def set_default_zone(self, zone: str) -> None:
        """For lines that name no zone, and for every time that is shown."""
        zone_of(zone)
        self.meta("zone", zone)
        self.refresh()

    def lines(self, lid: int, at: int, around: int = 3) -> dict:
        """The lines around a place, exactly as they stand in the file."""
        if lid not in self._texts:
            _, raw = self.original(lid)
            text = read.whole(raw)
            if len(self._texts) > 6:
                self._texts.pop(next(iter(self._texts)))
            self._texts[lid] = text.split("\n")
        all_ = self._texts[lid]
        around = max(0, min(around, 60))
        if not 1 <= at <= len(all_):
            raise AIError("log_missing")
        first = max(1, at - around)
        end = min(len(all_), at + around)
        if all_[at - 1].lstrip().startswith("<Event"):          # a Windows record spans several lines
            end = next((n for n in range(at, min(len(all_), at + 80) + 1) if "</Event>" in all_[n - 1]), end)
        return {"first": first, "at": at, "lines": [x.rstrip("\r")[:3000] for x in all_[first - 1:end]]}

    # -- watching -----------------------------------------------------------------------------------------------------
    def watch(self, path: str, zone: str = "") -> int:
        p = Path(path.strip().strip('"'))
        if path.strip().startswith(("\\\\", "//")) or not p.is_absolute() or not p.is_file():
            raise AIError("watch_missing")
        if self._all("SELECT id FROM logs WHERE watch=?", (str(p),)):
            raise AIError("log_twice", name=p.name)
        if p.stat().st_size > MAX_UPLOAD:
            raise AIError("log_too_big", mb=MAX_UPLOAD // 1024 ** 2)
        lid = self.add(p.name, p.read_bytes(), zone, watch=str(p))
        self.refresh()
        return lid

    def _look(self) -> bool:
        """Has one of the watched files grown? What was read before stays, also when the file was rotated or emptied."""
        changed = False
        for r in self._all("SELECT * FROM logs WHERE watch<>''"):
            p = Path(r["watch"])
            try:
                raw = p.read_bytes() if p.stat().st_size <= MAX_UPLOAD else b""
            except OSError:
                continue
            if not raw or hashlib.sha256(raw).hexdigest() == r["sha"]:
                continue
            with gzip.open(self._place(r["id"])) as f:
                old = f.read()
            if not raw.startswith(old[:4096]) or len(raw) < len(old):          # a new file under the old name
                raw_all = old + (b"" if old.endswith(b"\n") else b"\n") + raw if len(old) + len(raw) <= MAX_UPLOAD else raw
            else:
                raw_all = raw
            tmp = self._place(r["id"]).with_suffix(".new")
            with gzip.open(tmp, "wb", 5) as f:
                f.write(raw_all)
            tmp.replace(self._place(r["id"]))
            self._texts.pop(r["id"], None)
            self._do("UPDATE logs SET sha=?, size=? WHERE id=?", (hashlib.sha256(raw).hexdigest(), len(raw_all), r["id"]))
            changed = True
        return changed

    # -- analysis -----------------------------------------------------------------------------------------------------
    def start(self) -> None:
        if self._thread is None or not self._thread.is_alive():
            self._stop.clear()
            self._thread = threading.Thread(target=self._work, name="breachlantern", daemon=True)
            self._thread.start()

    def close(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=30)

    def refresh(self) -> None:
        self.state = {**self.state, "state": "waiting"}
        self._wake.set()

    def _work(self) -> None:
        self._safe()
        while not self._stop.is_set():
            woke = self._wake.wait(5.0)
            self._wake.clear()
            if self._stop.is_set():
                break
            try:
                if woke or self._look():
                    self._safe()
            except Exception:          # a watched file on a drive that disappeared must not end the watch
                traceback.print_exc()

    def _safe(self) -> None:
        try:
            self.analyse()
        except Exception:
            traceback.print_exc()
            self.state = {"state": "error", "at": now()}

    def analyse(self) -> None:
        with self._run:
            self.state = {**self.state, "state": "running"}
            names, ids, events = [], [], []
            rows = self._all("SELECT * FROM logs ORDER BY id")
            for r in rows:
                try:
                    name, raw = self.original(r["id"])
                    s, found = read.read(len(names), name, raw, zone_of(r["zone"] or self.meta("zone")), r["year"])
                except AIError as exc:
                    self._do("UPDATE logs SET error=? WHERE id=?", (json.dumps(exc.as_dict(), ensure_ascii=False), r["id"]))
                    continue
                names.append(name)
                ids.append(r["id"])
                events += found
                info = {"format": s.format, "lines": s.lines, "events": s.events, "skipped": s.skipped, "unread": s.unread, "long": s.long, "samples": s.samples, "first": s.first.isoformat(), "last": s.last.isoformat(), "clock": s.clock, "year": s.year, "gaps": [[a.isoformat(), b.isoformat()] for a, b in s.gaps]}
                self._do("UPDATE logs SET info=?, error='' WHERE id=?", (json.dumps(info), r["id"]))
            zone = zone_of(self.meta("zone"))
            a = Analysis(names, events, {k["ip"] for k in self.known()}, zone)
            out = {}
            for i in a.incidents:
                d = plain(i, ids, zone)
                while d["key"] in out:
                    d["key"] += "x"
                out[d["key"]] = d
            infos = [x["info"] for x in self.logs() if x["info"]]
            self.totals = {"lines": sum(x.get("lines", 0) for x in infos), "files": len(ids), "left_out": a.left_out, "first": min((x["first"] for x in infos), default=""), "last": max((x["last"] for x in infos), default=""), "odd_lines": sum(i["lines"] for i in out.values()), "addresses": sum(i["addresses"] for i in out.values())}
            self.incidents = out
            self.calm = [{"code": c["code"], "time": c["time"].astimezone(zone).isoformat(), "log": ids[c["file"]], "line": c["line"], "params": c["params"]} for c in a.calm[:100]]
            self.state = {"state": "done", "at": now()}

    # -- what people decide ------------------------------------------------------------------------------------------------
    def review(self) -> dict:
        """A person says: I have looked at today's result. The list of these entries shows that the logs are really looked at."""
        c = {g: sum(i["got"] == g for i in self.incidents.values()) for g in ORDER}
        self._do("INSERT INTO reviews (at,lines,files,counts,until) VALUES (?,?,?,?,?)", (now(), self.totals.get("lines", 0), self.totals.get("files", 0), json.dumps(c), self.totals.get("last", "")))
        return self.reviews()[0]

    def reviews(self) -> list[dict]:
        return [{**r, "counts": json.loads(r["counts"])} for r in self._all("SELECT * FROM reviews ORDER BY id DESC LIMIT 400")]

    def known(self) -> list[dict]:
        return self._all("SELECT * FROM known ORDER BY ip")

    def set_known(self, ip: str, note: str) -> None:
        try:
            good = str(ipaddress.ip_address(ip.strip()))
        except ValueError as exc:
            raise AIError("bad_input", field="ip") from exc
        self._do("INSERT OR REPLACE INTO known VALUES (?,?,?)", (good, note.strip()[:200], now()))
        self.refresh()

    def drop_known(self, ip: str) -> None:
        self._do("DELETE FROM known WHERE ip=?", (ip,))
        self.refresh()

    def incident(self, key: str) -> dict:
        if key not in self.incidents:
            raise AIError("case_missing")
        return self.incidents[key]

    def case(self, key: str) -> dict:
        r = self._all("SELECT * FROM cases WHERE key=?", (key,))
        r = r[0] if r else {"key": key, "state": "new", "note": "", "facts": "{}", "reports": "{}", "updated": "", "seen": ""}
        return {**r, "facts": json.loads(r["facts"]), "reports": json.loads(r["reports"]), "acts": self._all("SELECT id, at, code, note FROM acts WHERE key=? ORDER BY at, id", (key,))}

    def change(self, key: str, state: str | None = None, note: str | None = None, facts: dict | None = None, reports: dict | None = None, seen: bool = False) -> dict:
        self.incident(key)
        with self._lock:
            c = self.case(key)
            if state is not None:
                if state not in STATES:
                    raise AIError("bad_input", field="state")
                c["state"] = state
            if note is not None:
                c["note"] = note.strip()[:2000]
            if facts:
                c["facts"] |= {k: v for k, v in facts.items() if k in FACTS}
            if reports:
                c["reports"] |= reports
            if seen and not c["seen"]:
                c["seen"] = now()
            self._do("INSERT OR REPLACE INTO cases VALUES (?,?,?,?,?,?,?)", (key, c["state"], c["note"], json.dumps(c["facts"], ensure_ascii=False), json.dumps(c["reports"], ensure_ascii=False), now(), c["seen"]))
        return self.case(key)

    def act(self, key: str, code: str, note: str = "", at: str = "") -> dict:
        """Something that was done about it, with the time: this list becomes part of every report."""
        self.incident(key)
        if at:
            try:
                at = dt.datetime.fromisoformat(at).isoformat(timespec="minutes")
            except ValueError as exc:
                raise AIError("bad_input", field="at") from exc
        self._do("INSERT INTO acts (key,at,code,note) VALUES (?,?,?,?)", (key, at or dt.datetime.now().isoformat(timespec="minutes"), code[:40], note.strip()[:500]))
        return self.case(key)

    def unact(self, key: str, aid: int) -> dict:
        self._do("DELETE FROM acts WHERE key=? AND id=?", (key, aid))
        return self.case(key)


# what only people know, and what the reports need
FACTS = ("noticed", "personal", "risk", "people", "records", "effects", "data", "systems", "business", "cause", "expert", "public", "next", "customer", "customer_lang", "card", "number")


def plain(i: Incident, ids: list[int], zone) -> dict:
    """An incident as JSON, with the numbers of the stored files."""
    def step(s: Step) -> dict:
        return {"time": s.time.astimezone(zone).isoformat(), "end": s.end.astimezone(zone).isoformat() if s.end else None, "code": s.code, "log": ids[s.file], "line": s.line, "params": s.params, "weight": s.weight, "count": s.count}
    if i.entry is not None:
        seed = f"{i.kind}|{i.entry.time.isoformat()}|{i.entry.params.get('ip') or (i.who or [''])[0]}|{i.entry.params.get('user', '')}"
    else:
        seed = f"group|{i.kind}"
    return {"key": hashlib.sha1(seed.encode()).hexdigest()[:12], "got": i.got, "kind": i.kind, "who": i.who[:200], "addresses": i.addresses, "accounts": i.accounts[:20], "start": i.start.astimezone(zone).isoformat(), "end": i.end.astimezone(zone).isoformat(), "steps": [step(s) for s in i.steps[:600]], "cut": max(0, len(i.steps) - 600),
            "reasons": [[c, p] for c, p in i.reasons], "unknown": [[c, p] for c, p in i.unknown], "entry": step(i.entry) if i.entry else None, "lines": i.lines, "hosts": i.hosts, "kinds": i.kinds, "agents": i.agents, "order": ORDER[i.got]}


def wipe(folder: Path) -> None:
    shutil.rmtree(folder, ignore_errors=True)


__all__ = ["Desk", "judge"]
