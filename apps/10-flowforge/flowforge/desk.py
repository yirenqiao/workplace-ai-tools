"""Remembers folders, flows and runs, watches the clock, and keeps the three gates: rehearsed, looked at, agreed to."""
from __future__ import annotations

import datetime as dt
import json
import shutil
import sqlite3
import threading
import traceback
from contextlib import closing
from pathlib import Path

from ai_core.errors import AIError
from ai_core.paths import data_dir

from . import apply, engine, rehearse, samples, words
from . import flow as flows
from .cron import Cron, simple
from .space import Space

KEEP_DAYS = 30          # how long copies stay, and with them the way back
_DB = """
CREATE TABLE IF NOT EXISTS folders (id INTEGER PRIMARY KEY AUTOINCREMENT, path TEXT NOT NULL UNIQUE, sample TEXT NOT NULL DEFAULT '', added TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS flows (id INTEGER PRIMARY KEY AUTOINCREMENT, folder INTEGER NOT NULL, flow TEXT NOT NULL, lang TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 0, minutes INTEGER, rehearsed TEXT NOT NULL DEFAULT '', checked TEXT NOT NULL DEFAULT '', sample TEXT NOT NULL DEFAULT '', updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS runs (id INTEGER PRIMARY KEY AUTOINCREMENT, flow_id INTEGER NOT NULL, folder INTEGER NOT NULL, path TEXT NOT NULL, lang TEXT NOT NULL, by TEXT NOT NULL, at TEXT NOT NULL, state TEXT NOT NULL, flow TEXT NOT NULL, result TEXT NOT NULL, digest TEXT NOT NULL, error TEXT NOT NULL DEFAULT '', finished TEXT NOT NULL DEFAULT '', undone TEXT NOT NULL DEFAULT '', leftover TEXT NOT NULL DEFAULT '[]', kept INTEGER NOT NULL DEFAULT 0, sample TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
"""


def clock() -> dt.datetime:
    return dt.datetime.now().replace(microsecond=0)


class Desk:
    def __init__(self, folder: Path | None = None, now=clock):
        self.folder, self.now = folder or data_dir() / "flowforge", now
        self.folder.mkdir(parents=True, exist_ok=True)
        self._lock, self._work = threading.RLock(), threading.Lock()          # one run at a time, whatever the folder
        self._stop, self._thread = threading.Event(), None
        self.on_done = lambda run: None
        with self._open() as db:
            db.executescript(_DB)
            db.commit()
        self.recovered = self._recover()
        shutil.rmtree(self.folder / "rehearsal", ignore_errors=True)

    # -- database -------------------------------------------------------------------------------------------------------
    def _open(self):
        db = sqlite3.connect(self.folder / "flowforge.db", timeout=10)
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

    # -- samples --------------------------------------------------------------------------------------------------------
    def sample_place(self, lang: str) -> Path:
        return self.folder / "samples" / lang / samples.FOLDER

    def ensure_samples(self, lang: str) -> None:
        """The first time a language is used. Whoever removed the sample does not get it back unasked."""
        if not self.meta(f"samples_{lang}"):
            self.load_samples(lang)

    def load_samples(self, lang: str) -> None:
        with self._lock:
            self.remove_samples(lang)
            place = self.sample_place(lang)
            samples.fill(place, self.now())
            fid = self._do("INSERT INTO folders (path,sample,added) VALUES (?,?,?)", (str(place), lang, self.now().isoformat()))
            for name in samples.AT_START:
                self.add_flow(samples.template(name, lang), fid, lang)
            self.meta(f"samples_{lang}", "1")

    def remove_samples(self, lang: str) -> None:
        with self._lock:
            for r in self._all("SELECT id FROM runs WHERE sample=?", (lang,)):
                shutil.rmtree(self._journal(r["id"]), ignore_errors=True)
            for name in ("runs", "flows", "folders"):
                self._do(f"DELETE FROM {name} WHERE sample=?", (lang,))
            for f in self._all("SELECT id FROM folders WHERE path LIKE ?", (str(self.folder / "samples" / lang) + "%",)):
                self._do("DELETE FROM folders WHERE id=?", (f["id"],))
            shutil.rmtree(self.folder / "samples" / lang, ignore_errors=True)
            self.meta(f"samples_{lang}", "0")

    # -- folders --------------------------------------------------------------------------------------------------------
    def folders(self, lang: str = "") -> list[dict]:
        rows = self._all("SELECT * FROM folders WHERE sample='' OR sample=? ORDER BY sample!='', id", (lang,))
        return [r | {"name": Path(r["path"]).name, "there": Path(r["path"]).is_dir(), "flows": len(self._all("SELECT 1 FROM flows WHERE folder=?", (r["id"],)))} for r in rows]

    def folder_row(self, fid: int) -> dict:
        r = self._all("SELECT * FROM folders WHERE id=?", (fid,))
        if not r:
            raise AIError("folder_gone")
        return r[0]

    def space(self, fid: int) -> Space:
        s = Space(self.folder_row(fid)["path"])
        s.there()
        return s

    def add_folder(self, path: str) -> int:
        place = Space.choose(path)
        for f in self._all("SELECT * FROM folders"):
            if Path(f["path"]) == place:
                return f["id"]
        return self._do("INSERT INTO folders (path,added) VALUES (?,?)", (str(place), self.now().isoformat()))

    def remove_folder(self, fid: int) -> None:
        """Takes the permission back. The folder itself is not touched."""
        self.folder_row(fid)
        if self._all("SELECT 1 FROM flows WHERE folder=?", (fid,)):
            raise AIError("folder_in_use")
        self._do("UPDATE runs SET state='dropped' WHERE folder=? AND state='waiting'", (fid,))
        self._do("DELETE FROM folders WHERE id=?", (fid,))

    # -- flows ----------------------------------------------------------------------------------------------------------
    def _flow(self, r: dict) -> dict:
        f = flows.tidy(json.loads(r["flow"]))          # a flow of an earlier version gets the settings that did not exist then
        return {**{k: r[k] for k in ("id", "folder", "lang", "minutes", "sample", "updated")}, "active": bool(r["active"]), "flow": f, "problems": flows.problems(f), "rehearsed": r["rehearsed"] == flows.version(f), "when": simple(f["schedule"]),
                "next": Cron(f["schedule"]).next(self.now()).isoformat() if f["schedule"] and r["active"] else ""}

    def flows(self, lang: str = "") -> list[dict]:
        return [self._flow(r) for r in self._all("SELECT * FROM flows WHERE sample='' OR sample=? ORDER BY sample!='', id DESC", (lang,))]

    def flow(self, fid: int) -> dict:
        r = self._all("SELECT * FROM flows WHERE id=?", (fid,))
        if not r:
            raise AIError("flow_missing")
        return self._flow(r[0])

    def add_flow(self, raw: dict, folder: int, lang: str) -> int:
        """A flow on the sample folder belongs to the sample and goes with it."""
        flow, sample = flows.tidy(raw), self.folder_row(folder)["sample"]
        return self._do("INSERT INTO flows (folder,flow,lang,sample,updated) VALUES (?,?,?,?,?)", (folder, json.dumps(flow, ensure_ascii=False), words.known(lang), sample, self.now().isoformat()))

    def change_flow(self, fid: int, raw: dict | None = None, folder: int | None = None, active: bool | None = None, minutes: int | None = None) -> dict:
        with self._lock:
            old = self.flow(fid)
            if raw is not None:
                new = flows.tidy(raw)
                self._do("UPDATE flows SET flow=?, updated=? WHERE id=?", (json.dumps(new, ensure_ascii=False), self.now().isoformat(), fid))
                if flows.version(new) != flows.version(old["flow"]):          # another flow: what waits was worked out with the old one
                    self._do("UPDATE runs SET state='dropped' WHERE flow_id=? AND state='waiting'", (fid,))
                    if old["active"]:
                        self._do("UPDATE flows SET active=0 WHERE id=?", (fid,))
                if not new["schedule"]:
                    self._do("UPDATE flows SET active=0 WHERE id=?", (fid,))
            if folder is not None and folder != old["folder"]:
                self._do("UPDATE flows SET folder=?, sample=?, rehearsed='', active=0 WHERE id=?", (folder, self.folder_row(folder)["sample"], fid))
                self._do("UPDATE runs SET state='dropped' WHERE flow_id=? AND state='waiting'", (fid,))
            if minutes is not None:
                self._do("UPDATE flows SET minutes=? WHERE id=?", (max(0, min(1440, minutes)), fid))
            if active is not None:
                f = self.flow(fid)
                if active and not f["flow"]["schedule"]:
                    raise AIError("no_schedule")
                if active and not f["rehearsed"]:
                    raise AIError("not_rehearsed")
                self._do("UPDATE flows SET active=?, checked=? WHERE id=?", (int(active), self.now().isoformat(), fid))
            return self.flow(fid)

    def remove_flow(self, fid: int) -> None:
        self.flow(fid)
        self._do("UPDATE runs SET state='dropped' WHERE flow_id=? AND state='waiting'", (fid,))
        self._do("DELETE FROM flows WHERE id=?", (fid,))

    # -- first gate: the rehearsal --------------------------------------------------------------------------------------
    def rehearse(self, fid: int) -> dict:
        f = self.flow(fid)
        try:
            like = rehearse.headings(self.space(f["folder"]), f["flow"], self.now())
        except AIError:          # a folder that is gone is no reason not to rehearse
            like = {}
        out = rehearse.rehearse(f["flow"], self.folder / "rehearsal", self.now(), f["lang"], like)
        if out["ok"]:
            with self._lock:
                if flows.version(self.flow(fid)["flow"]) == flows.version(f["flow"]):
                    self._do("UPDATE flows SET rehearsed=? WHERE id=?", (flows.version(f["flow"]), fid))
        return out | {"like": bool(like)}

    # -- second gate: look at the real folder, touch nothing ------------------------------------------------------------
    def preview(self, fid: int, by: str = "hand") -> int:
        f = self.flow(fid)
        if not f["rehearsed"]:
            raise AIError("not_rehearsed")
        return self._look(f, by)

    def _look(self, f: dict, by: str) -> int:
        now, error = self.now(), None
        path = self.folder_row(f["folder"])["path"]
        try:
            r = engine.Run(f["flow"], self.space(f["folder"]), now, f["lang"]).work()
            public, digest, state, error = r.public(), r.digest(), {"ready": "waiting", "nothing": "nothing", "error": "error"}[r.state], r.error
        except AIError as exc:
            error = {**exc.as_dict(), "step": "", "fixes": []}
            public, digest, state = {"state": "error", "steps": {}, "deeds": [], "notes": [], "seen": 0, "error": error, "digest": ""}, "", "error"
        with self._lock:
            self._do("UPDATE runs SET state='replaced' WHERE flow_id=? AND state='waiting'", (f["id"],))          # the newer look counts
            return self._do("INSERT INTO runs (flow_id,folder,path,lang,by,at,state,flow,result,digest,error,sample) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                            (f["id"], f["folder"], path, f["lang"], by, now.isoformat(), state, json.dumps(f["flow"], ensure_ascii=False), json.dumps(public, ensure_ascii=False), digest, json.dumps(error, ensure_ascii=False) if error else "", f["sample"]))

    # -- runs -----------------------------------------------------------------------------------------------------------
    def _journal(self, rid: int) -> Path:
        return self.folder / "runs" / str(int(rid))

    @staticmethod
    def _run(r: dict, full: bool = True) -> dict:
        result = json.loads(r["result"])
        out = {k: r[k] for k in ("id", "flow_id", "folder", "path", "lang", "by", "at", "state", "digest", "finished", "undone", "sample")} | {"kept": bool(r["kept"]), "error": json.loads(r["error"]) if r["error"] else None, "left": json.loads(r["leftover"]), "name": json.loads(r["flow"])["name"], "notes": result["notes"]}
        counts = {k: sum(d["do"] == k for d in result["deeds"]) for k in ("move", "copy", "write", "zip", "trash")}
        return out | {"counts": counts} | ({"flow": flows.tidy(json.loads(r["flow"])), "result": result} if full else {})

    def runs(self, lang: str = "", limit: int = 100, states: tuple = ()) -> list[dict]:
        some = f" AND state IN ({','.join('?' * len(states))})" if states else " AND state!='replaced'"
        return [self._run(r, False) for r in self._all(f"SELECT * FROM runs WHERE (sample='' OR sample=?){some} ORDER BY id DESC LIMIT ?", (lang, *states, limit))]

    def run(self, rid: int) -> dict:
        r = self._all("SELECT * FROM runs WHERE id=?", (rid,))
        if not r:
            raise AIError("run_missing")
        return self._run(r[0])

    def drop(self, rid: int) -> dict:
        if self.run(rid)["state"] != "waiting":
            raise AIError("run_not_waiting")
        self._do("UPDATE runs SET state='dropped', finished=? WHERE id=? AND state='waiting'", (self.now().isoformat(), rid))
        return self.run(rid)

    def approve(self, rid: int, digest: str) -> dict:
        """Third gate. The same sum is done again with the clock of the look; only when every deed is still the same does it begin."""
        with self._work:
            r = self.run(rid)
            if r["state"] != "waiting":
                raise AIError("run_not_waiting")
            if digest != r["digest"]:
                raise AIError("plan_changed")
            space = self.space(r["folder"])
            if str(space.root) != r["path"]:
                raise AIError("plan_changed")
            again = engine.Run(r["flow"], space, dt.datetime.fromisoformat(r["at"]), r["lang"]).work()
            if again.digest() != digest or again.state != "ready":
                state = {"ready": "waiting", "nothing": "nothing", "error": "error"}[again.state]
                self._do("UPDATE runs SET state=?, result=?, digest=?, error=? WHERE id=?", (state, json.dumps(again.public(), ensure_ascii=False), again.digest(), json.dumps(again.error, ensure_ascii=False) if again.error else "", rid))
                raise AIError("plan_changed")
            self._do("UPDATE runs SET state='running' WHERE id=?", (rid,))
            try:
                apply.run(space, again, self._journal(rid))
            except AIError as exc:
                error = {**exc.as_dict(), "step": "", "fixes": []}
                self._do("UPDATE runs SET state='failed', error=?, finished=?, kept=? WHERE id=?", (json.dumps(error, ensure_ascii=False), self.now().isoformat(), int(bool(exc.params.get("left"))), rid))
                return self.run(rid)
            self._do("UPDATE runs SET state='done', finished=?, kept=1 WHERE id=?", (self.now().isoformat(), rid))
        done = self.run(rid)
        self.on_done(done)
        return done

    def undo(self, rid: int) -> dict:
        with self._work:
            r = self.run(rid)
            if r["state"] != "done" or not r["kept"]:
                raise AIError("cannot_undo")
            if not Path(r["path"]).is_dir():
                raise AIError("folder_not_there", name=r["path"])
            left = apply.take_back(Path(r["path"]), apply.Journal(self._journal(rid)))
            self._do("UPDATE runs SET state='undone', undone=?, leftover=? WHERE id=?", (self.now().isoformat(), json.dumps(left, ensure_ascii=False), rid))
        return self.run(rid)

    def _recover(self) -> int:
        n = 0
        for r in self._all("SELECT id FROM runs WHERE state='running'"):
            left = apply.recover(self._journal(r["id"])) or []
            error = {"code": "power_cut", "params": {"left": [x["name"] for x in left]}, "step": "", "fixes": []}
            self._do("UPDATE runs SET state='failed', error=?, finished=?, leftover=?, kept=? WHERE id=?", (json.dumps(error), self.now().isoformat(), json.dumps(left, ensure_ascii=False), int(bool(left)), r["id"]))
            n += 1
        return n

    def sweep(self) -> None:
        """Copies are not kept for ever."""
        limit = (self.now() - dt.timedelta(days=KEEP_DAYS)).isoformat()
        for r in self._all("SELECT id FROM runs WHERE finished!='' AND finished<? AND kept=1", (limit,)):
            shutil.rmtree(self._journal(r["id"]), ignore_errors=True)
            self._do("UPDATE runs SET kept=0 WHERE id=?", (r["id"],))

    # -- the clock ------------------------------------------------------------------------------------------------------
    def tick(self) -> list[int]:
        """Looks, and leaves the agreeing to a person. What was missed is looked at once."""
        out, now = [], self.now()
        for r in self._all("SELECT * FROM flows WHERE active=1"):
            f = self._flow(r)
            if not f["flow"]["schedule"] or not f["rehearsed"]:
                continue
            since = dt.datetime.fromisoformat(r["checked"]) if r["checked"] else now
            if since > now:          # the clock of the PC was set back
                since = now
            due = Cron(f["flow"]["schedule"]).last(now, max(since, now - dt.timedelta(days=62)))
            self._do("UPDATE flows SET checked=? WHERE id=?", (now.isoformat(), f["id"]))
            if due:
                out.append(self._look(f, "clock"))
        return out

    def start(self) -> None:
        def loop():
            while not self._stop.wait(15):
                try:
                    self.tick()
                except Exception:  # noqa: BLE001 - the clock must go on
                    traceback.print_exc()
        self.sweep()
        self._thread = threading.Thread(target=loop, daemon=True, name="clock")
        self._thread.start()

    def close(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(5)
