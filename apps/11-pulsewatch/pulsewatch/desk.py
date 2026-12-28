"""Looks at the systems at their intervals, writes down what changed by itself, and opens and ends the outages.

When something counts as stopped (several failures in a row), when it is over, and what flapping is, follows the author's earlier project
PulseWatch (github.com/yirenqiao/1219). New here: the changes, several systems in one outage, and the question what came first.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import sqlite3
import threading
import time
import traceback
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
from pathlib import Path

import psutil

from ai_core.errors import AIError
from ai_core.paths import data_dir

from . import cause, check
from .shop import SCENES, Shop

SAMPLES = Path(__file__).resolve().parent / "sample_data" / "samples.json"
TYPES = ("http", "tcp", "beat")
LEAST = {"this_pc": 5, "inside": 30, "outside": 60}          # seconds between two looks at one address
MOST, KEEP, HOUR = 50, 2000, 3600
SLOW_ROW, FLAPS, FLAP_WINDOW, TOGETHER = 3, 6, 1800, 900
FACTS = ("affect", "people", "noticed", "fix", "prevent", "contact", "next", "writer", "public")
_DB = """
CREATE TABLE IF NOT EXISTS monitors (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, kind TEXT NOT NULL, target TEXT NOT NULL DEFAULT '', system TEXT NOT NULL DEFAULT '', needs TEXT NOT NULL DEFAULT '[]', every INTEGER NOT NULL DEFAULT 60, timeout INTEGER NOT NULL DEFAULT 10,
 slow_ms INTEGER NOT NULL DEFAULT 0, keyword TEXT NOT NULL DEFAULT '', retries INTEGER NOT NULL DEFAULT 1, files TEXT NOT NULL DEFAULT '[]', token TEXT NOT NULL DEFAULT '', paused INTEGER NOT NULL DEFAULT 0, demo TEXT NOT NULL DEFAULT '', state TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS checks (id INTEGER PRIMARY KEY AUTOINCREMENT, mid INTEGER NOT NULL, at REAL NOT NULL, status TEXT NOT NULL, ms INTEGER NOT NULL, symptom TEXT NOT NULL DEFAULT '', code INTEGER NOT NULL DEFAULT 0, text TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS checks_at ON checks (mid, at);
CREATE TABLE IF NOT EXISTS hours (mid INTEGER NOT NULL, hour INTEGER NOT NULL, n INTEGER NOT NULL, down INTEGER NOT NULL, slow INTEGER NOT NULL, ms INTEGER NOT NULL, top INTEGER NOT NULL, PRIMARY KEY (mid, hour));
CREATE TABLE IF NOT EXISTS changes (id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, kind TEXT NOT NULL, mid INTEGER NOT NULL DEFAULT 0, target TEXT NOT NULL DEFAULT '', code TEXT NOT NULL DEFAULT '', params TEXT NOT NULL DEFAULT '{}', text TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT 'person', sample INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS changes_at ON changes (at);
CREATE TABLE IF NOT EXISTS incidents (id INTEGER PRIMARY KEY AUTOINCREMENT, start REAL NOT NULL, told REAL NOT NULL, end REAL, members TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'open', facts TEXT NOT NULL DEFAULT '{}', cause TEXT NOT NULL DEFAULT '{}', reports TEXT NOT NULL DEFAULT '{}', sample INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS acts (id INTEGER PRIMARY KEY AUTOINCREMENT, iid INTEGER NOT NULL, at REAL NOT NULL, code TEXT NOT NULL, note TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
"""
_SECRET = re.compile(r"(?i)pass|pwd|secret|token|key|credential|秘密|暗証|パスワード")


def when_ts(text: str) -> float:
    return datetime.fromisoformat(text).timestamp()


def say(x, lang: str = "ja") -> str:
    """Sample texts exist in every language, those of people only as they were written."""
    return x if isinstance(x, str) else str((x or {}).get(lang) or (x or {}).get("ja") or "")


def _text(value: str):
    """A stored text: plain, or JSON with one text per language."""
    if value.startswith('{"ja"'):
        try:
            return json.loads(value)
        except ValueError:
            pass
    return value


def _flat(data, front: str = "") -> dict[str, str]:
    if isinstance(data, dict):
        return {k: v for name, x in data.items() for k, v in _flat(x, f"{front}.{name}" if front else str(name)).items()}
    if isinstance(data, list):
        return {k: v for n, x in enumerate(data) for k, v in _flat(x, f"{front}[{n}]").items()}
    return {front: str(data)}


def read_settings(path: Path) -> dict:
    """The settings of a file as name and value; values that look like secrets only as a fingerprint."""
    raw = path.read_bytes()[:512 * 1024]
    text = raw.decode("utf-8", "replace")
    try:
        pairs = _flat(json.loads(text))
    except ValueError:
        pairs, part = {}, ""
        for line in text.splitlines():
            line = line.strip()
            if m := re.fullmatch(r"\[([^\]]+)\]", line):
                part = m[1] + "."
            elif m := re.match(r"([A-Za-z_][\w.\-/ ]{0,80}?)\s*[=:]\s*(.*)$|([a-z_]{2,40})\s+([^;{}]+);$", line):
                pairs[part + (m[1] or m[3])] = m[2] if m[1] else m[4]
    mark = lambda v: hashlib.sha256(v.encode()).hexdigest()[:10]          # noqa: E731
    return {"print": hashlib.sha256(raw).hexdigest(), "at": path.stat().st_mtime, "pairs": {k[:80]: ["****" if _SECRET.search(k) else check.clean(v, 80), mark(v)] for k, v in list(pairs.items())[:400]}}


def compare(old: dict, new: dict) -> list[dict]:
    a, b = old["pairs"], new["pairs"]
    return [{"key": k, "from": a[k][0] if k in a else None, "to": b[k][0] if k in b else None} for k in (*a, *(k for k in b if k not in a)) if a.get(k) != b.get(k)][:20]


class Desk:
    def __init__(self, folder: Path | None = None):
        self.folder = folder or data_dir() / "pulsewatch"
        self.folder.mkdir(parents=True, exist_ok=True)
        self._lock, self._stop, self._wake = threading.RLock(), threading.Event(), threading.Event()
        self._thread, self._pool, self._busy = None, None, set()
        self.told = []          # told: called with every new stop and every end
        self.seen: dict[int, dict] = {}          # what a system said about itself last time
        self.due: dict[int, float] = {}
        self._disk_at = 0.0
        self.righted: list[float] = []
        with self._open() as db:
            db.executescript(_DB)
            db.commit()
        self.shop = Shop(self.folder / "shop", self._demo_beat)
        self.states: dict[int, dict] = {m["id"]: json.loads(m["state"]) for m in self._all("SELECT id, state FROM monitors")}
        if self.meta("samples") == "":
            self.load_samples()

    # -- storage ---------------------------------------------------------------------------------------------------------
    def _open(self):
        db = sqlite3.connect(self.folder / "pulsewatch.db", timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=NORMAL")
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

    # -- what is watched ------------------------------------------------------------------------------------------------------
    def monitors(self) -> list[dict]:
        out = []
        for m in self._all("SELECT * FROM monitors ORDER BY id"):
            s = self.states.get(m["id"], {})
            out.append({**m, "name": _text(m["name"]), "system": _text(m["system"]), "needs": json.loads(m["needs"]), "files": json.loads(m["files"]), "paused": bool(m["paused"]), "state": s, "target": self.shop.address(m["demo"]) if m["demo"] in self.shop.ports else m["target"]})
        return out

    def monitor(self, mid: int) -> dict:
        m = next((m for m in self.monitors() if m["id"] == mid), None)
        if not m:
            raise AIError("monitor_missing")
        return m

    def _tested(self, d: dict, mid: int = 0) -> dict:
        """The wishes of a person, within the limits: ordinary looks, not too often, at places that make sense."""
        kind, name = d.get("kind"), str(d.get("name", "")).strip()[:80]
        if kind not in TYPES:
            raise AIError("bad_input", field="kind")
        if not name:
            raise AIError("name_missing")
        if any(say(m["name"]) == name and m["id"] != mid for m in self.monitors()):
            raise AIError("name_twice", name=name)
        target, least, where = str(d.get("target", "")).strip()[:500], 60, ""
        if kind != "beat":
            host, port = check.split(kind, target)
            try:
                where = check.place(check.resolve(host, port))
            except OSError:          # not known at the moment: treated like a place outside
                where = "outside"
            least = LEAST[where]
            if where != "this_pc" and not d.get("mine"):
                raise AIError("not_confirmed")
        else:
            target = ""
        every = int(d.get("every") or 60)
        if every < least:
            raise AIError("too_often", least=least)
        ids = {m["id"] for m in self.monitors()}
        files = [str(x).strip().strip('"')[:400] for x in d.get("files", []) if str(x).strip()][:10]
        for f in files:
            p = Path(f)
            if f.startswith(("\\\\", "//")) or not p.is_absolute() or not p.is_file():
                raise AIError("file_missing", name=p.name or f)
        return {"name": name, "kind": kind, "target": target, "system": str(d.get("system", "")).strip()[:80], "needs": json.dumps([n for n in d.get("needs", []) if n in ids and n != mid]), "every": min(every, 86400), "timeout": max(1, min(int(d.get("timeout") or 10), 30)),
                "slow_ms": max(0, min(int(d.get("slow_ms") or 0), 60000)), "keyword": str(d.get("keyword", "")).strip()[:200], "retries": max(0, min(int(1 if d.get("retries") is None else d["retries"]), 10)), "files": json.dumps(files)}

    def save(self, d: dict, mid: int = 0) -> int:
        with self._lock:
            if mid and self.monitor(mid)["demo"]:
                raise AIError("sample_fixed")
            if not mid and len(self.monitors()) >= MOST:
                raise AIError("too_many", n=MOST)
            v = self._tested(d, mid)
            if mid:
                self._do(f"UPDATE monitors SET {','.join(k + '=?' for k in v)} WHERE id=?", (*v.values(), mid))
                self.seen.pop(mid, None)
            else:
                v["token"] = secrets.token_urlsafe(18) if v["kind"] == "beat" else ""
                mid = self._do(f"INSERT INTO monitors ({','.join(v)}) VALUES ({','.join('?' * len(v))})", tuple(v.values()))
                self.states[mid] = {}
        self.due[mid] = 0
        self._wake.set()
        return mid

    def pause(self, mid: int, on: bool) -> None:
        self.monitor(mid)
        self._do("UPDATE monitors SET paused=? WHERE id=?", (int(on), mid))
        self.states[mid] = {"since": time.time()}          # what was before says nothing about the time after a pause
        self.seen.pop(mid, None)
        if on:
            self._leave(mid, time.time())
        self.due[mid] = 0
        self._wake.set()

    def remove(self, mid: int) -> None:
        if self.monitor(mid)["demo"]:
            raise AIError("sample_fixed")
        self._gone(mid)

    def _gone(self, mid: int) -> None:
        with self._lock:
            self._leave(mid, time.time())
            for sql in ("DELETE FROM monitors WHERE id=?", "DELETE FROM checks WHERE mid=?", "DELETE FROM hours WHERE mid=?"):
                self._do(sql, (mid,))
            self.states.pop(mid, None)
            self.seen.pop(mid, None)

    # -- looking ----------------------------------------------------------------------------------------------------------------
    def start(self) -> None:
        self._stop.clear()
        if self.meta("samples") == "1":
            self.shop.start()
        now = time.time()
        self.righted.append(now)          # the little shop begins anew with every start
        for m in self.monitors():
            s = self.states.setdefault(m["id"], {})
            if s.get("last") and now - s["last"] > max(120, 3 * m["every"]):          # the program was closed: nobody knows what happened meanwhile
                self.states[m["id"]] = {k: v for k, v in s.items() if k in ("status", "since")} | {"blind": s["last"], "since": now}
            if m["demo"]:
                self.states[m["id"]].pop("cert", None)          # the little shop makes itself new papers at every start
            if m["kind"] == "beat":
                self.states[m["id"]]["beat"] = now          # a job gets the full time again
        self._pool = ThreadPoolExecutor(8, thread_name_prefix="look")
        self._thread = threading.Thread(target=self._loop, name="pulsewatch", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=10)
        if self._pool:
            self._pool.shutdown(wait=True, cancel_futures=True)
        for mid in list(self.states):
            self._keep_state(mid)
        self.shop.close()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick(time.time())
            except Exception:          # one odd entry must not end the watch over all others
                traceback.print_exc()
            self._wake.wait(.25)
            self._wake.clear()

    def tick(self, now: float) -> None:
        for m in self.monitors():
            if m["paused"] or m["id"] in self._busy or self.due.get(m["id"], 0) > now:
                continue
            self.due[m["id"]] = now + (2 if m["kind"] == "beat" else m["every"])
            self._busy.add(m["id"])
            self._pool.submit(self._look, m) if self._pool else self._look(m)
        if now - self._disk_at > 60:
            self._disk_at = now
            self._own_disk(now)

    def _look(self, m: dict) -> None:
        try:
            at = time.time()
            if m["kind"] == "beat":
                s = self.states.setdefault(m["id"], {})
                last = s.setdefault("beat", at)
                late = at - last > m["every"] + m["timeout"]
                if not late and not s.get("fresh"):
                    return          # nothing new to write down
                s["fresh"] = False
                r = check.Result("down", "beat_missing") if late else check.Result("up")
            else:
                r = check.look(m["kind"], m["target"], m["timeout"], m["slow_ms"], m["keyword"], self.shop.ca_file if m["demo"] == "web" else "")
            if not self._stop.is_set():
                self.take(m, r, at)
        except Exception:
            traceback.print_exc()
        finally:
            self._busy.discard(m["id"])

    def take(self, m: dict, r: check.Result, at: float) -> None:
        """One result: written down, compared with before, and perhaps the beginning or the end of an outage."""
        with self._lock:
            if m["id"] not in self.states:
                return          # deleted in the meantime
            self._note(m, r, at)
            self._do("INSERT INTO checks (mid,at,status,ms,symptom,code,text) VALUES (?,?,?,?,?,?,?)", (m["id"], at, r.status, r.ms, r.symptom, r.code, r.text))
            hour, down, slow = int(at // HOUR), int(r.status == "down"), int(r.status == "slow")
            self._do("INSERT INTO hours VALUES (?,?,1,?,?,?,?) ON CONFLICT(mid,hour) DO UPDATE SET n=n+1, down=down+excluded.down, slow=slow+excluded.slow, ms=ms+excluded.ms, top=max(top,excluded.top)", (m["id"], hour, down, slow, r.ms, r.ms))
            s = self.states[m["id"]]
            s["looks"] = s.get("looks", 0) + 1
            if s["looks"] % 200 == 0:
                self._do("DELETE FROM checks WHERE mid=? AND id < (SELECT id FROM checks WHERE mid=? ORDER BY id DESC LIMIT 1 OFFSET ?)", (m["id"], m["id"], KEEP))
                self._keep_state(m["id"])
            s |= {"last": at, "ms": r.ms, "symptom": r.symptom, "code": r.code, "text": r.text}
            if r.cert:
                s["cert"] = r.cert
            was = s.get("status", "")
            if r.status == "down":
                s["slows"] = 0
                if not s.get("fails"):
                    s["first"] = at
                s["fails"] = s.get("fails", 0) + 1
                if was != "down" and s["fails"] > m["retries"]:
                    self._turn(m, s, "down", s["first"], at, r)
            elif r.status == "slow":
                s["fails"] = 0
                if not s.get("slows"):
                    s["first_slow"] = at
                s["slows"] = s.get("slows", 0) + 1
                if was != "slow" and s["slows"] >= SLOW_ROW:
                    self._turn(m, s, "slow", s["first_slow"], at, r)
            else:
                s["fails"] = s["slows"] = 0
                if was != "up":
                    self._turn(m, s, "up", at, at, r)

    def _turn(self, m: dict, s: dict, status: str, since: float, at: float, r: check.Result) -> None:
        was = s.get("status", "")
        s |= {"status": status, "since": since}
        turns = [t for t in s.get("turns", []) if at - t < FLAP_WINDOW] + ([at] if was else [])
        s["turns"], s["flapping"] = turns[-20:], len(turns) >= FLAPS
        self._keep_state(m["id"])
        if status == "up":
            self._end(m["id"], at)
        else:
            self._begin(m, status, since, at, r)

    def _keep_state(self, mid: int) -> None:
        self._do("UPDATE monitors SET state=? WHERE id=?", (json.dumps(self.states.get(mid, {}), ensure_ascii=False), mid))

    def beat(self, token: str) -> None:
        m = next((m for m in self._all("SELECT id FROM monitors WHERE kind='beat' AND token<>'' AND token=?", (token,))), None)
        if not m:
            raise AIError("beat_unknown")
        self._beat(m["id"])

    def _beat(self, mid: int) -> None:
        self.states.setdefault(mid, {}).update(beat=time.time(), fresh=True)
        self.due[mid] = 0

    def _demo_beat(self) -> None:
        for m in self._all("SELECT id FROM monitors WHERE demo='job'"):
            self._beat(m["id"])

    # -- changes that are noticed without anybody writing them down ---------------------------------------------------------------
    def add_change(self, kind: str, at: float, mid: int = 0, target: str = "", code: str = "", params: dict | None = None, text: str = "", source: str = "auto", sample: bool = False) -> int:
        return self._do("INSERT INTO changes (at,kind,mid,target,code,params,text,source,sample) VALUES (?,?,?,?,?,?,?,?,?)", (at, kind, mid, target, code, json.dumps(params or {}, ensure_ascii=False), text, source, int(sample)))

    def _note(self, m: dict, r: check.Result, at: float) -> None:
        old, new, demo = self.seen.get(m["id"]), {**self.seen.get(m["id"], {})}, bool(m["demo"])

        def write(kind: str, code: str, when: float = at, **params) -> None:
            self.add_change(kind, when, m["id"], code=code, params=params, sample=demo)
        f = r.facts
        if "version" in f:
            if old and old.get("version") and old["version"] != f["version"]:
                write("deploy", "version", max(old["at"], at - m["every"] * 1.5), **{"from": old["version"], "to": f["version"], "until": at})          # some time between the last look and this one
            new["version"] = f["version"]
        if "disk" in f:
            self._level(old, new, f["disk"], write)
        if "traffic" in f:
            seen: deque = new.setdefault("rush", deque(maxlen=40))
            usual = sorted(seen)[len(seen) // 2] if len(seen) >= 5 else None
            if usual is not None and not new.get("crowded") and f["traffic"] >= max(3 * usual, usual + 100):
                new["crowded"] = usual
                write("traffic", "traffic", **{"from": round(usual), "to": round(f["traffic"])})
            elif new.get("crowded") is not None and f["traffic"] < max(1.5 * new["crowded"], new["crowded"] + 60):
                write("traffic", "traffic_down", to=round(f["traffic"]))
                new["crowded"] = None
            if new.get("crowded") is None:
                seen.append(f["traffic"])
        if r.cert:
            last = (old or {}).get("cert") or self.states[m["id"]].get("cert")
            if last and abs(last - r.cert) > 1:
                write("cert", "cert_new", until=r.cert)
                new["warned"] = None
            days = (r.cert - at) / 86400
            step = next((d for d in (0, 1, 3, 7, 14) if days <= d), None)
            if step is not None and (new.get("warned") is None or step < new["warned"]):
                write("cert", "cert_over" if step == 0 else "cert_soon", min(r.cert, at) if step == 0 else at, days=max(0, round(days)), until=r.cert)
                new["warned"] = step
            new["cert"] = r.cert
        for name in [str(self.shop.settings_file)] if m["demo"] == "web" else m["files"]:
            try:
                now = read_settings(Path(name))
            except OSError:
                continue
            before = new.setdefault("files", {}).get(name)
            if before and before["print"] != now["print"]:
                for d in compare(before, now) or [None]:
                    write("config", "setting" if d else "file", min(at, max(now["at"], old["at"] if old else 0)), file=Path(name).name, **(d or {}))
            new["files"][name] = now
        new["at"] = at
        self.seen[m["id"]] = new

    def _level(self, old: dict | None, new: dict, used: float, write) -> None:
        """A disk that passes 80, 90, 95 and 100 percent on its way up, and that has room again."""
        step = max((s for s in (80, 90, 95, 100) if used >= s), default=0)
        last = new.get("step")
        if last is not None and step > last:
            write("disk", "disk", percent=round(used, 1))
        elif last and step < last and used < last - 5:
            write("disk", "disk_down", percent=round(used, 1))
        elif last and step < last:
            step = last
        new["step"] = step

    def _own_disk(self, now: float) -> None:
        new = self.seen.setdefault(0, {})
        try:
            used = psutil.disk_usage(str(self.folder)).percent
        except OSError:
            return
        self._level(None, new, used, lambda kind, code, when=now, **p: self.add_change(kind, when, 0, code=f"own_{code}", params=p))

    def changes(self, since: float = 0, until: float = 9e12, limit: int = 500) -> list[dict]:
        names = {m["id"]: m["name"] for m in self.monitors()}
        rows = self._all("SELECT * FROM changes WHERE at BETWEEN ? AND ? ORDER BY at DESC, id DESC LIMIT ?", (since, until, limit))
        return [{**r, "params": json.loads(r["params"]), "text": _text(r["text"]), "target": names.get(r["mid"]) or _text(r["target"]), "sample": bool(r["sample"])} for r in rows]

    def write_change(self, kind: str, text: str, target: str = "", at: float | None = None, source: str = "person") -> int:
        if kind not in cause.KINDS:
            raise AIError("bad_input", field="kind")
        if not text.strip():
            raise AIError("text_missing")
        now = time.time()
        if at is not None and not 0 < at <= now + 300:
            raise AIError("bad_input", field="at")
        m = next((m for m in self.monitors() if target and target in ([m["name"]] if isinstance(m["name"], str) else m["name"].values())), None)
        return self.add_change(kind, at or now, m["id"] if m else 0, "" if m else target.strip()[:80], text=check.clean(text, 500), source=source, sample=bool(m and m["demo"]))

    def drop_change(self, cid: int) -> None:
        if not self._all("SELECT id FROM changes WHERE id=? AND source<>'auto'", (cid,)):
            raise AIError("change_missing")
        self._do("DELETE FROM changes WHERE id=?", (cid,))

    # -- outages ----------------------------------------------------------------------------------------------------------------------
    def _open_ones(self) -> list[dict]:
        return self._all("SELECT * FROM incidents WHERE end IS NULL ORDER BY id")

    def _begin(self, m: dict, status: str, since: float, at: float, r: check.Result) -> None:
        me = {"mid": m["id"], "name": m["name"], "start": since, "end": None, "status": status, "symptom": r.symptom, "text": r.text, "code": r.code, "ms": r.ms}
        ids = {x["id"]: x for x in self.monitors()}
        for i in self._open_ones():
            members = json.loads(i["members"])
            mine = next((x for x in members if x["mid"] == m["id"]), None)
            if mine and mine["end"] is None:          # from slow to stopped, or the other way round
                mine |= {k: me[k] for k in ("status", "symptom", "text", "code", "ms")}
            elif mine and at - mine["end"] < FLAP_WINDOW:
                mine |= {"end": None}
            elif not mine and since - i["start"] < TOGETHER and any(self._related(ids.get(x["mid"]), m) for x in members):
                members.append(me)
            else:
                continue
            self._do("UPDATE incidents SET members=?, start=min(start,?) WHERE id=?", (json.dumps(members, ensure_ascii=False), since, i["id"]))
            return
        back = self._all("SELECT * FROM incidents WHERE end IS NOT NULL AND state<>'closed' AND sample=0 AND end<=? ORDER BY id DESC LIMIT 1", (since,))
        if back and since - back[0]["end"] < 3 * m["every"] and any(x["mid"] == m["id"] for x in json.loads(back[0]["members"])):          # it only seemed to be over
            members = json.loads(back[0]["members"])
            next(x for x in members if x["mid"] == m["id"])["end"] = None
            self._do("UPDATE incidents SET end=NULL, state='open', members=? WHERE id=?", (json.dumps(members, ensure_ascii=False), back[0]["id"]))
            return
        iid = self._do("INSERT INTO incidents (start,told,members,sample) VALUES (?,?,?,0)", (since, at, json.dumps([me], ensure_ascii=False)))
        self._tell("stop", iid, m, since, at, r.symptom)

    @staticmethod
    def _related(a: dict | None, b: dict) -> bool:
        return bool(a) and (a["id"] in b["needs"] or b["id"] in a["needs"] or bool(say(a["system"])) and say(a["system"]) == say(b["system"]))

    def _end(self, mid: int, at: float) -> None:
        self._leave(mid, at, True)

    def _leave(self, mid: int, at: float, healed: bool = False) -> None:
        for i in self._open_ones():
            members = json.loads(i["members"])
            mine = next((x for x in members if x["mid"] == mid and x["end"] is None), None)
            if not mine:
                continue
            mine["end"] = at
            over = all(x["end"] for x in members)
            self._do("UPDATE incidents SET members=?, end=?, state=? WHERE id=?", (json.dumps(members, ensure_ascii=False), at if over else None, "ended" if over and i["state"] == "open" else i["state"], i["id"]))
            if over and healed:
                m = next((m for m in self.monitors() if m["id"] == members[0]["mid"]), None)
                if m:
                    self._tell("back", i["id"], m, i["start"], at, "")

    def _tell(self, what: str, iid: int, m: dict, start: float, at: float, symptom: str) -> None:
        for call in self.told:
            threading.Thread(target=call, args=({"what": what, "id": iid, "name": m["name"], "start": start, "at": at, "symptom": symptom, "sample": bool(m["demo"])},), daemon=True).start()

    def incidents(self) -> list[dict]:
        out = []
        for r in self._all("SELECT * FROM incidents ORDER BY start DESC LIMIT 500"):
            out.append({**r, "members": [{**x, "text": _text(x["text"]) if isinstance(x["text"], str) else x["text"]} for x in json.loads(r["members"])], "facts": json.loads(r["facts"]), "cause": json.loads(r["cause"]), "reports": json.loads(r["reports"]), "sample": bool(r["sample"])})
        return out

    def incident(self, iid: int) -> dict:
        i = next((i for i in self.incidents() if i["id"] == iid), None)
        if not i:
            raise AIError("incident_missing")
        return {**i, "acts": self._all("SELECT id, at, code, note FROM acts WHERE iid=? ORDER BY at, id", (iid,))}

    def edit(self, iid: int, facts: dict | None = None, reports: dict | None = None, cause_: dict | None = None, state: str | None = None) -> dict:
        with self._lock:
            i = self.incident(iid)
            if i["sample"]:
                raise AIError("sample_fixed")
            if facts:
                i["facts"] |= {k: str(v).strip()[:1000] for k, v in facts.items() if k in FACTS}
            if reports:
                i["reports"] |= reports
            if cause_ is not None:
                i["cause"] = cause_
            if state == "closed" and i["end"] is None:
                raise AIError("still_stopped")
            if state in ("closed", "ended") and i["end"] is not None:
                i["state"] = state
            self._do("UPDATE incidents SET facts=?, reports=?, cause=?, state=? WHERE id=?", (json.dumps(i["facts"], ensure_ascii=False), json.dumps(i["reports"], ensure_ascii=False), json.dumps(i["cause"], ensure_ascii=False), i["state"], iid))
        return self.incident(iid)

    def act(self, iid: int, code: str, note: str = "", at: float | None = None) -> None:
        self.incident(iid)
        self._do("INSERT INTO acts (iid,at,code,note) VALUES (?,?,?,?)", (iid, at or time.time(), code[:40], check.clean(note, 500)))

    def unact(self, iid: int, aid: int) -> None:
        self._do("DELETE FROM acts WHERE iid=? AND id=?", (iid, aid))

    def forget(self, iid: int) -> None:
        if self.incident(iid)["end"] is None:
            raise AIError("still_stopped")
        self._do("DELETE FROM incidents WHERE id=?", (iid,))
        self._do("DELETE FROM acts WHERE iid=?", (iid,))

    # -- the question what came first -----------------------------------------------------------------------------------------------------
    def past(self, before: int = 0, start: float = 9e12) -> list[dict]:
        """Outages whose cause a person has confirmed."""
        out = []
        for i in self.incidents():
            if i["id"] == before or i["start"] >= start or not i["cause"].get("confirmed"):
                continue
            x, c = i["members"][0], i["cause"]
            out.append({"id": i["id"], "service": say(x["name"]), "symptom": x["symptom"], "text": say(x["text"]), "cause_kind": c.get("kind", ""), "cause": say(c.get("text", "")), "fix": say(i["facts"].get("fix", "")), "start": i["start"], "minutes": round(((i["end"] or i["start"]) - i["start"]) / 60, 1), "raw": i})
        return out

    def look_back(self, iid: int, words) -> dict:
        """What changed before this outage. words(change) gives the Japanese sentence of a change: the rules read words, too."""
        i, monitors = self.incident(iid), {m["id"]: m for m in self.monitors()}
        depends = {say(m["name"]): [say(monitors[n]["name"]) for n in m["needs"] if n in monitors] for m in monitors.values()}
        members = i["members"]
        chain = [members[0]]          # from the one that was noticed first to the one that everything hangs on
        while True:
            m = monitors.get(chain[-1]["mid"])
            deeper = [x for x in members if m and x["mid"] in m["needs"] and x not in chain and x["start"] - chain[-1]["start"] < 180]
            if not deeper:
                break
            chain.append(min(deeper, key=lambda x: x["start"]))
        root, start = chain[-1], min(x["start"] for x in chain)
        rows = [r for r in self.changes(start - cause.DAYS * 86400, (i["end"] or time.time()) + 1, 2000) if not r["sample"] or monitors.get(root["mid"], {}).get("demo")]
        if monitors.get(root["mid"], {}).get("demo"):          # what the buttons did before the last "put it right" belongs to another story
            fresh = max((t for t in self.righted if t < start), default=0)
            rows = [r for r in rows if r["source"] != "auto" or r["at"] > fresh + 4]
        rows += self._others_down(root, start, monitors)
        feed, every = [], monitors.get(root["mid"], {}).get("every", 60)
        after = min(cause.AFTER, 2.5 * every)
        for r in rows:
            if r["at"] > start + after or r["code"].endswith("_down") and r["code"] != "needed_down":          # room on the disk again: good news is no cause
                continue
            undone = self._undone(r, rows)
            feed.append({"id": r["id"], "at": r["at"], "kind": r["kind"], "target": say(r["target"]), "text": words(r), "fine": self._fine(root["mid"], max(r["at"], r["params"].get("until", 0) if r["code"] == "version" else 0), start)} | ({"undone_at": undone, "cured": i["end"] if i["end"] and 0 <= i["end"] - undone < 180 and undone >= start else None} if undone else {}))
        failure = {"service": say(root["name"]), "started_at": start, "symptom": root["symptom"], "text": say(root["text"])}
        past = self.past(iid, i["start"])
        result = cause.judge(failure, feed, depends, past, after)
        by = {r["id"]: r for r in rows}
        for c in result["candidates"]:
            c["change"] = by[c["id"]]
        chosen = i["cause"].get("id")
        top = next((c for c in result["candidates"] if c["id"] == chosen), None) or (result["candidates"][0] if result["found"] else None)
        kind = i["cause"].get("kind") or (top["kind"] if top else "")
        alike = cause.similar(failure | {"changed": words(top["change"]) if top else ""}, past, kind)
        known = {p["id"]: p for p in past}
        return {**result, "root": root, "chain": chain, "start": start, "own_line": self._own_line(members, monitors), "similar": [{**s, "case": known[s["id"]]["raw"]} for s in alike], "after": sorted((r for r in rows if r["at"] > start and r["id"] not in {c["id"] for c in result["candidates"] if c["minutes"] > -.01}), key=lambda r: r["at"])}

    def _others_down(self, root: dict, start: float, monitors: dict) -> list[dict]:
        """Another watched system that this one needs had stopped shortly before."""
        needs, out = monitors.get(root["mid"], {}).get("needs", []), []
        for i in self.incidents():
            for x in i["members"]:
                if x["mid"] in needs and x["mid"] != root["mid"] and x["start"] <= start + cause.AFTER and (x["end"] is None or x["end"] > start):
                    out.append({"id": -i["id"] * 1000 - x["mid"], "at": x["start"], "kind": "depend", "mid": x["mid"], "target": x["name"], "code": "needed_down", "params": {"symptom": x["symptom"]}, "text": "", "source": "auto", "sample": i["sample"]})
        return out

    def _fine(self, mid: int, since: float, start: float) -> int:
        """How many looks after a change were still all right?"""
        return self._all("SELECT COUNT(*) AS n FROM checks WHERE mid=? AND at>? AND at<? AND status='up'", (mid, since + .3, start))[0]["n"]

    @staticmethod
    def _undone(r: dict, rows: list[dict]) -> float | None:
        """When was this change taken back? Only for what can be compared: values, versions, levels."""
        for x in sorted(rows, key=lambda x: x["at"]):
            if x["at"] <= r["at"] or x["mid"] != r["mid"] or x["source"] != "auto" or r["source"] != "auto":
                continue
            p, q = r["params"], x["params"]
            if (r["code"] == x["code"] in ("version", "setting") and p.get("key") == q.get("key") and p.get("file") == q.get("file") and p.get("from") == q.get("to") and p.get("from") != "****"
                    or (r["code"], x["code"]) in (("disk", "disk_down"), ("traffic", "traffic_down"), ("cert_over", "cert_new"), ("cert_soon", "cert_new"))):
                return x["at"]
        return None

    @staticmethod
    def _own_line(members: list[dict], monitors: dict) -> bool:
        """Everything outside this PC failed at once: then it is probably the line of this PC."""
        outside = [m["id"] for m in monitors.values() if m["kind"] == "http" and not re.match(r"https?://(?:127\.|localhost|\[::1\])", m["target"])]
        down = {x["mid"] for x in members if x["symptom"] in ("timeout", "dns_failed", "connect_failed")}
        return len(outside) >= 2 and set(outside) <= down

    # -- for the pages ------------------------------------------------------------------------------------------------------------------------
    def bars(self, mid: int, hours: int = 48) -> list[dict | None]:
        now = int(time.time() // HOUR)
        have = {r["hour"]: r for r in self._all("SELECT * FROM hours WHERE mid=? AND hour>?", (mid, now - hours))}
        return [{k: r[k] for k in ("n", "down", "slow")} | {"ms": round(r["ms"] / r["n"]), "hour": h * HOUR} if (r := have.get(h)) else None for h in range(now - hours + 1, now + 1)]

    def trace(self, mid: int, since: float, until: float, most: int = 240) -> list[dict]:
        rows = self._all("SELECT at, status, ms FROM checks WHERE mid=? AND at BETWEEN ? AND ? ORDER BY at", (mid, since, until))
        return rows[:: max(1, len(rows) // most)]

    # -- sample ----------------------------------------------------------------------------------------------------------------------------------
    def load_samples(self) -> None:
        with self._lock:
            self.remove_samples()
            data, now = json.loads(SAMPLES.read_text(encoding="utf-8")), time.time()
            raw = lambda x: json.dumps(x, ensure_ascii=False) if isinstance(x, dict) else x          # noqa: E731
            ids = {}
            for m in data["monitors"]:
                ids[m["demo"]] = self._do("INSERT INTO monitors (name,kind,system,needs,every,timeout,slow_ms,retries,demo) VALUES (?,?,?,?,?,?,?,?,?)", (raw(m["name"]), m["kind"], raw(data["system"]), json.dumps([ids[n] for n in m["needs"]]), m["every"], m["timeout"], m["slow_ms"], 1, m["demo"]))
                self.states[ids[m["demo"]]] = {}
            names = {m["demo"]: m["name"] for m in data["monitors"]}

            def ago(p: dict) -> float:
                return datetime.fromtimestamp(now - p["days"] * 86400).replace(hour=p["hour"], minute=p["minute"], second=0, microsecond=0).timestamp()
            for p in data["past"]:
                start = ago(p)
                x = {"mid": ids[p["demo"]], "name": names[p["demo"]], "start": start, "end": start + p["minutes"] * 60, "status": "slow" if p["symptom"] == "slow" else "down", "symptom": p["symptom"], "text": p["error"], "code": 0, "ms": 0}
                self._do("INSERT INTO incidents (start,told,end,members,state,facts,cause,sample) VALUES (?,?,?,?,'closed',?,?,1)", (start, start + 60, x["end"], json.dumps([x], ensure_ascii=False), json.dumps({"fix": p["fix"], "prevent": p["prevent"]}, ensure_ascii=False), json.dumps({"confirmed": True, "kind": p["kind"], "text": p["cause"]}, ensure_ascii=False)))
            for c in data["changes"]:
                self.add_change(c["kind"], ago(c), ids.get(c["demo"], 0), text=raw(c["text"]), source="person", sample=True)
            hour = int(now // HOUR)
            for m in data["monitors"]:          # two days before today, drawn by the program and marked as invented like everything else
                for h in range(1, 48):
                    n = HOUR // m["every"]
                    bad = m["demo"] in ("web", "job") and h == 31
                    ms = 0 if m["kind"] == "beat" else m["usual"] + (h * 7919 + len(m["demo"])) % max(2, m["usual"] // 4)
                    self._do("INSERT OR REPLACE INTO hours VALUES (?,?,?,?,?,?,?)", (ids[m["demo"]], hour - h, n, n // 6 if bad else 0, 0, ms * n, ms * 2))
            self.meta("samples", "1")
        if self._thread:
            self.shop.start()
            self._wake.set()

    def remove_samples(self) -> None:
        with self._lock:
            demo = [m["id"] for m in self._all("SELECT id FROM monitors WHERE demo<>''")]
            self.meta("samples", "0")
            self.shop.close()
            for i in self.incidents():
                if i["sample"] or i["members"] and all(x["mid"] in demo for x in i["members"]):
                    self._do("DELETE FROM incidents WHERE id=?", (i["id"],))
                    self._do("DELETE FROM acts WHERE iid=?", (i["id"],))
            for mid in demo:
                self._gone(mid)
            self._do("DELETE FROM changes WHERE sample=1")

    def play(self, scene: str) -> None:
        if self.meta("samples") != "1":
            raise AIError("sample_gone")
        if scene == "restore" or self.shop.scene:
            self.righted.append(time.time())
            for m in self._all("SELECT id FROM monitors WHERE demo<>''"):          # pressing buttons is no flapping
                self.states.get(m["id"], {}).pop("turns", None)
        if scene == "restore":
            self.shop.restore()
        elif scene in SCENES:
            self.shop.play(scene)
        else:
            raise AIError("bad_input", field="scene")

