"""The gate itself. Every operation, whoever asks for it, takes the same way:

    asked -> judged (pass / wait for a stamp / stop) -> stamped by a person -> carried out once -> recorded

A stamp belongs to one request and to the fingerprint of everything the person saw: tool, arguments, and what would be sent. The
fingerprint is made again from what is really about to be sent; one difference, and the stamp is worth nothing.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import secrets
import sqlite3
import threading
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

from ai_core.errors import AIError

from . import flow, suspect
from .ledger import Ledger, sha
from .office import DOMAIN
from .office import KEY as OFFICE
from .toolbox import Tool, Toolbox, clean

CLASSES = ("read", "write", "send", "danger")
HOURS = 12          # a request that nobody stamped until then is gone
SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS runs (id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, kind TEXT NOT NULL, words TEXT NOT NULL, lang TEXT NOT NULL,
  who TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'open', secret_by INTEGER, odd_by INTEGER, note TEXT NOT NULL DEFAULT '', answer TEXT);
CREATE TABLE IF NOT EXISTS requests (id INTEGER PRIMARY KEY AUTOINCREMENT, run INTEGER NOT NULL, pos INTEGER NOT NULL, app TEXT NOT NULL, tool TEXT NOT NULL,
  raw TEXT NOT NULL, args TEXT NOT NULL, who TEXT NOT NULL, why TEXT NOT NULL, origin TEXT NOT NULL DEFAULT '{}', class TEXT NOT NULL DEFAULT '', status TEXT NOT NULL,
  verdict TEXT NOT NULL DEFAULT '{}', preview TEXT, digest TEXT NOT NULL DEFAULT '', changed TEXT, at TEXT NOT NULL, ended TEXT, result TEXT, level TEXT NOT NULL DEFAULT '',
  odd TEXT NOT NULL DEFAULT '[]', undo TEXT, undo_of INTEGER, undone_by INTEGER, error TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS stamps (id INTEGER PRIMARY KEY AUTOINCREMENT, request INTEGER NOT NULL, digest TEXT NOT NULL, name TEXT NOT NULL, at TEXT NOT NULL, used INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS secret_marks (request INTEGER NOT NULL, mark TEXT NOT NULL, PRIMARY KEY (request, mark));
CREATE INDEX IF NOT EXISTS secret_marks_mark ON secret_marks (mark);
CREATE TABLE IF NOT EXISTS reviews (app TEXT NOT NULL, tool TEXT NOT NULL, fingerprint TEXT NOT NULL, class TEXT NOT NULL, free INTEGER NOT NULL DEFAULT 0, name TEXT NOT NULL, at TEXT NOT NULL,
  PRIMARY KEY (app, tool));
"""
_JSON = ("raw", "args", "origin", "verdict", "result", "odd", "undo", "changed")


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Gate:
    def __init__(self, folder: Path, toolbox: Toolbox, extra=lambda: [], saved=lambda cls, ref: None, names=lambda lang: str):
        self.path, self.box, self.extra, self.saved, self.names = folder / "gate.db", toolbox, extra, saved, names
        self._db_lock, self._locks, self._seen = threading.RLock(), defaultdict(asyncio.Lock), (None, {})
        with self._open() as db:
            db.executescript(SCHEMA)
            db.execute("INSERT OR IGNORE INTO meta VALUES ('key', ?)", (secrets.token_hex(32),))
            db.execute("INSERT OR IGNORE INTO meta VALUES ('domains', ?)", (DOMAIN,))
            db.commit()
        self.ledger = Ledger(self.path)
        self._key = bytes.fromhex(self.meta("key"))
        # the program ended in the middle of a call: nobody knows whether it was carried out, so it is not tried again
        for r in self._rows("SELECT id FROM requests WHERE status='running'"):
            self._set(r["id"], status="unclear", ended=now())
            self.ledger.add("unclear", r["id"])

    # -- storage ---------------------------------------------------------------------------------------------------
    def _open(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        return closing(db)

    def _rows(self, sql: str, args=()) -> list[dict]:
        with self._open() as db:
            return [{k: (json.loads(r[k]) if k in _JSON and r[k] is not None else r[k]) for k in r.keys()} for r in db.execute(sql, args)]

    def _do(self, sql: str, args=()) -> int:
        with self._db_lock, self._open() as db:
            cur = db.execute(sql, args)
            db.commit()
            return cur.lastrowid if sql.startswith("INSERT") else cur.rowcount

    def _set(self, number: int, table: str = "requests", **values) -> None:
        self._do(f"UPDATE {table} SET {', '.join(f'{k}=?' for k in values)} WHERE id=?",
                 (*(json.dumps(v, ensure_ascii=False) if k in _JSON and v is not None else v for k, v in values.items()), number))

    def meta(self, key: str, default: str = "") -> str:
        found = self._rows("SELECT v FROM meta WHERE k=?", (key,))
        return found[0]["v"] if found else default

    def set_meta(self, key: str, value: str) -> None:
        self._do("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, value))

    def request(self, number: int) -> dict:
        found = self._rows("SELECT * FROM requests WHERE id=?", (number,))
        if not found:
            raise AIError("request_missing")
        return found[0]

    def run(self, number: int) -> dict:
        found = self._rows("SELECT * FROM runs WHERE id=?", (number,))
        if not found:
            raise AIError("run_missing")
        return found[0]

    def requests(self, run: int) -> list[dict]:
        return self._rows("SELECT * FROM requests WHERE run=? ORDER BY pos, id", (run,))

    def runs(self, limit: int = 30) -> list[dict]:
        return self._rows("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,))

    def waiting(self) -> list[dict]:
        self.expire()
        return self._rows("SELECT * FROM requests WHERE status='waiting' ORDER BY id")

    def domains(self) -> list[str]:
        return [d for d in self.meta("domains").split("\n") if d]

    # -- the person --------------------------------------------------------------------------------------------------
    def set_pin(self, pin: str) -> None:
        if pin and not (pin.isdigit() and 4 <= len(pin) <= 12):
            raise AIError("bad_pin_form")
        salt = secrets.token_hex(16)
        self.set_meta("pin", f"{salt}:{self._pin_hash(pin, salt)}" if pin else "")
        self.ledger.add("pin_set" if pin else "pin_removed")

    @staticmethod
    def _pin_hash(pin: str, salt: str) -> str:
        return hashlib.scrypt(pin.encode(), salt=bytes.fromhex(salt), n=2 ** 14, r=8, p=1).hex()

    def has_pin(self) -> bool:
        return bool(self.meta("pin"))

    def person(self, pin: str) -> None:
        """An AI that can start programs on this PC could press the button too. It does not know the number."""
        kept = self.meta("pin")
        if not kept:
            return
        until, wrong = self.meta("pin_until"), int(self.meta("pin_wrong", "0"))
        if until > now():
            raise AIError("pin_locked")
        salt, right = kept.split(":")
        if not hmac.compare_digest(self._pin_hash(pin or "", salt), right):
            wrong += 1
            self.set_meta("pin_wrong", str(wrong % 5))
            if wrong >= 5:
                self.set_meta("pin_until", (datetime.now() + timedelta(minutes=5)).isoformat(timespec="seconds"))
            self.ledger.add("pin_wrong")
            raise AIError("pin_wrong")
        self.set_meta("pin_wrong", "0")

    # -- what a tool counts as ------------------------------------------------------------------------------------------
    def reviews(self) -> dict[tuple[str, str], dict]:
        return {(r["app"], r["tool"]): r for r in self._rows("SELECT * FROM reviews")}

    def standing(self, tool: Tool, reviews: dict | None = None) -> dict:
        """{"class", "free", "state"}: ``new`` nobody has looked at it, ``altered`` it is not the tool that was looked at, ``known``."""
        if tool.claimed == "undo":
            return {"class": "undo", "free": False, "state": "known"}
        if tool.app == OFFICE and tool.claimed:          # it is a part of this program
            seen = (self.reviews() if reviews is None else reviews).get((tool.app, tool.name))
            return {"class": tool.claimed, "free": bool(seen and seen["free"] and seen["fingerprint"] == tool.fingerprint), "state": "known"}
        seen = (self.reviews() if reviews is None else reviews).get((tool.app, tool.name))
        if not seen or seen["fingerprint"] != tool.fingerprint:
            return {"class": "unknown", "free": False, "state": "altered" if seen else "new"}
        return {"class": seen["class"], "free": bool(seen["free"]), "state": "known"}

    def review(self, tool: Tool, fingerprint: str, cls: str, free: bool, name: str) -> None:
        if fingerprint != tool.fingerprint:
            raise AIError("tool_changed")
        if cls not in CLASSES or tool.claimed == "undo":
            raise AIError("bad_input", field="class")
        if tool.claimed and CLASSES.index(cls) < CLASSES.index(tool.claimed):          # stricter than it says itself, never milder
            raise AIError("class_too_mild")
        if free and not (cls == "write" and tool.claims.get("undo")):
            raise AIError("free_needs_undo")
        self._do("INSERT OR REPLACE INTO reviews VALUES (?,?,?,?,?,?,?)", (tool.app, tool.name, fingerprint, cls, int(free), name, now()))
        self.ledger.add("tool_reviewed", None, app=tool.app, tool=tool.name, fingerprint=fingerprint, **{"class": cls, "free": free, "name": name})

    # -- the judgement ---------------------------------------------------------------------------------------------------
    def judge(self, tool: Tool, standing: dict, args: dict, preview: str | None, run: dict) -> dict:
        """{"do": pass | stamp | stop, "notes": [...], "undoable"}. Codes only: the words are in the language files."""
        cls, notes = standing["class"], []
        stop = False

        def note(code: str, weight: str = "info", **params) -> None:
            nonlocal stop
            stop = stop or weight == "stop"
            notes.append({"code": code, "weight": weight, **params})
        if cls != "read" and not self.check()["ok"]:
            note("record_broken", "stop")
        if cls == "unknown":
            note("altered" if standing["state"] == "altered" else "unknown", "warn", claimed=tool.claimed)
        if cls in ("send", "unknown"):
            to = tool.claims.get("to")
            away = flow.outside(args.get(to), self.domains()) if to else []
            for k, v in args.items() if to else []:          # a "cc" that the tool did not mention
                if k != to and isinstance(v, (str, list)) and flow.only_addresses(v):
                    away += flow.outside(v, self.domains())
            goes_out = cls == "unknown" or not to or bool(away)
            content = "\n".join([flow.plain(v) for k, v in args.items() if k != to] + ([preview] if preview else []))
            found = flow.level(content, self.extra())
            if goes_out and run["secret_by"]:
                note("after_secret", "stop", step=run["secret_by"])
            if goes_out:
                source = self._copied_from(content)
                if source:
                    note("copied_secret", "stop", step=source)
            if found["secret"]:
                note("has_password", "stop" if goes_out else "warn")
            elif found["level"] == "confidential":
                note("looks_secret", "warn", words=[r.get("word", "") for r in found["reasons"] if r.get("word")][:3])
            if away:
                note("goes_out", "warn", to=away[:5])
            elif to and cls == "send":
                note("stays_in", "info")
            elif cls == "send":
                note("goes_out_somewhere", "warn")
        elif cls in ("write", "danger") and run["secret_by"]:
            note("write_after_secret", "warn", step=run["secret_by"])
        if run["odd_by"] and cls != "read":
            note("odd_before", "warn", step=run["odd_by"])
        undoable = cls in ("write", "send", "danger") and bool(tool.claims.get("undo"))
        if cls not in ("read", "undo"):
            note("can_undo" if undoable else "cannot_undo", "info" if undoable else "warn")
        free = standing["free"] and undoable and cls == "write" and not run["odd_by"] and not run["secret_by"]
        return {"do": "stop" if stop else "pass" if cls == "read" or free else "stamp", "notes": notes, "undoable": undoable, "free": free}

    def _copied_from(self, text: str) -> int | None:
        new = flow.marks(text, self._key)
        if not new:
            return None
        found, marks = defaultdict(set), list(new)
        for i in range(0, len(marks), 800):
            part = marks[i:i + 800]
            for r in self._rows(f"SELECT request, mark FROM secret_marks WHERE mark IN ({','.join('?' * len(part))})", part):
                found[r["request"]].add(r["mark"])
        return next((n for n, m in sorted(found.items()) if flow.copied(new, m)), None)

    @staticmethod
    def seal(number: int, tool: Tool, args: dict, preview: str | None, cls: str) -> str:
        """The fingerprint of exactly what a person is asked to stamp."""
        return sha([number, tool.app, tool.name, tool.fingerprint, args, sha(preview or ""), cls])

    # -- asking ------------------------------------------------------------------------------------------------------------
    def new_run(self, kind: str, words: str, lang: str, who: str) -> int:
        n = self._do("INSERT INTO runs (at,kind,words,lang,who) VALUES (?,?,?,?,?)", (now(), kind, words, lang, who))
        self.ledger.add("run", None, run=n, run_kind=kind, who=who, words_hash=sha(words))
        return n

    def plan(self, run: int, app: str, tool: str, args: dict, who: str, why: str) -> int:
        """Puts a step on the list. Nothing happens yet."""
        pos = (self._rows("SELECT MAX(pos) AS n FROM requests WHERE run=?", (run,))[0]["n"] or 0) + 1
        return self._do("INSERT INTO requests (run,pos,app,tool,raw,args,who,why,status,at) VALUES (?,?,?,?,?,?,?,?,'planned',?)",
                        (run, pos, app, tool, json.dumps(args, ensure_ascii=False), "{}", who, why[:500], now()))

    async def go_on(self, run: int) -> None:
        """Carries out the steps of a run, one after the other, until one has to wait for a person."""
        async with self._locks[run]:
            await self._go_on(run)

    async def ask(self, run: int, app: str, tool: str, args: dict, who: str, why: str) -> dict:
        """One operation by itself, chosen by a person or asked for from outside. It does not wait for others in the same run."""
        async with self._locks[run]:
            number = self.plan(run, app, tool, args, who, why)
            await self._judge_step(number)
        return self.request(number)

    async def _go_on(self, run: int) -> None:
        for step in self.requests(run):
            if step["status"] == "planned":
                await self._judge_step(step["id"])
                step = self.request(step["id"])
            if step["status"] in ("waiting", "missing", "running"):
                return
            if step["status"] in ("refused", "stopped", "failed", "expired", "unclear") and step["undo_of"] is None:
                for rest in self.requests(run):
                    if rest["status"] == "planned":
                        self._set(rest["id"], status="skipped", ended=now())
                return

    async def _judge_step(self, number: int) -> None:
        r = self.request(number)
        run, before = self.run(r["run"]), [x for x in self.requests(r["run"]) if x["pos"] < r["pos"] and x["status"] == "done"]
        try:
            tool = await self.box.get(r["app"], r["tool"])
            if tool.claimed == "undo":          # these run only when a person presses 「取り消す」
                raise AIError("tool_missing")
        except AIError as exc:
            self._end(number, "failed", exc.code)
            return
        try:
            # {{1}} has a meaning only in a list of steps that was made here, never in what a person typed or an outside AI sent
            filled = flow.fill(r["raw"], {x["pos"]: x["result"] for x in before}, self.names(run["lang"])) if run["kind"] == "ai" else r["raw"]
        except flow.RefMissing as exc:
            self._set(number, status="missing", args=r["raw"], error=f"ref_missing:{exc}")
            return
        try:
            args = clean(tool, filled)
        except AIError as exc:
            self._set(number, status="missing", args=filled if isinstance(filled, dict) else {}, error=f"bad_args:{exc.params['fields']}")
            return
        try:
            await self._ask(number, tool, args, run, before)
        except AIError as exc:
            self._end(number, "failed", exc.code)

    async def _ask(self, number: int, tool: Tool, args: dict, run: dict, before: list[dict]) -> None:
        r, standing = self.request(number), self.standing(tool)
        preview = await self._preview(tool, args, run["lang"])
        earlier = [(x["pos"], flow.plain(x["result"])) for x in before]
        origin = {k: flow.origin(v, r["raw"].get(k) if run["kind"] == "ai" else None, run["words"], earlier) for k, v in args.items()} if run["kind"] != "manual" else {k: {"from": "hand", "steps": []} for k in args}
        verdict = self.judge(tool, standing, args, preview, run)
        digest = self.seal(number, tool, args, preview, standing["class"])
        with self._db_lock:          # content and record together, or a check in between would find them different
            self._set(number, args=args, origin=origin, verdict=verdict, preview=preview, digest=digest, status="waiting" if verdict["do"] == "stamp" else "judged", error="", **{"class": standing["class"]})
            self.ledger.add("asked", number, run=run["id"], app=tool.app, tool=tool.name, who=r["who"], why=r["why"], fingerprint=tool.fingerprint, args_hash=sha(args), digest=digest,
                            decision=verdict["do"], notes=[n["code"] for n in verdict["notes"]], **{"class": standing["class"]})
        if verdict["do"] == "stop":
            self._end(number, "stopped", next(n["code"] for n in verdict["notes"] if n["weight"] == "stop"))
        elif verdict["do"] == "pass":
            await self._carry_out(number, tool, args, digest, None)

    async def _preview(self, tool: Tool, args: dict, lang: str) -> str | None:
        """What would be sent, read from the tool itself: 「下書き3を送る」 says nothing about what is in it."""
        name = tool.claims.get("preview")
        if not name:
            return None
        look = await self.box.get(tool.app, name)
        if look.claimed != "read" or look.app != OFFICE and self.standing(look)["class"] != "read":
            raise AIError("preview_not_read", tool=name)
        worked, value = await self.box.call(look, {k: v for k, v in args.items() if k in (look.schema.get("properties") or {})}, lang)
        if not worked:
            raise AIError("preview_failed", tool=name)
        if isinstance(value, dict) and isinstance(value.get("text"), str):
            return "\n".join(str(value[k]) for k in ("name", "subject", "text") if value.get(k))
        return flow.plain(value)

    # -- the stamp ------------------------------------------------------------------------------------------------------------
    def expire(self) -> None:
        limit = (datetime.now() - timedelta(hours=HOURS)).isoformat(timespec="seconds")
        for r in self._rows("SELECT id, run FROM requests WHERE status='waiting' AND at < ?", (limit,)):
            self._end(r["id"], "expired", "expired")
            self._do("UPDATE requests SET status='skipped' WHERE run=? AND status='planned'", (r["run"],))

    async def approve(self, number: int, digest: str, name: str, pin: str = "", ack: bool = False) -> dict:
        """``digest`` is the fingerprint of what stood on the screen of the person who pressed."""
        async with self._locks[self.request(number)["run"]]:
            self.person(pin)
            self.expire()
            r = self.request(number)
            if r["status"] != "waiting":
                raise AIError("not_waiting")
            if not name.strip():
                raise AIError("name_missing")
            run, tool = self.run(r["run"]), await self.box.get(r["app"], r["tool"], fresh=True)
            standing, preview = self.standing(tool), await self._preview(tool, r["args"], run["lang"])
            verdict, fresh = self.judge(tool, standing, r["args"], preview, run), self.seal(number, tool, r["args"], preview, standing["class"])
            if fresh != digest or fresh != r["digest"]:
                same_text = preview == r["preview"]
                self._set(number, verdict=verdict, preview=preview, digest=fresh, changed={"at": now(), "before": None if same_text else r["preview"], "what": "tool" if same_text else "content"}, **{"class": standing["class"]})
                self.ledger.add("changed_before_stamp", number, digest=fresh)
                raise AIError("content_changed")
            if verdict["do"] == "stop":
                self._set(number, verdict=verdict)
                self._end(number, "stopped", next(n["code"] for n in verdict["notes"] if n["weight"] == "stop"))
                raise AIError("stopped_now")
            if not verdict["undoable"] and not ack:
                raise AIError("ack_missing")
            stamp = self.stamp(number, digest, name)
            await self._carry_out(number, tool, r["args"], fresh, stamp)
            await self._go_on(r["run"])
        return self.request(number)

    def stamp(self, number: int, digest: str, name: str) -> int:
        stamp = self._do("INSERT INTO stamps (request,digest,name,at) VALUES (?,?,?,?)", (number, digest, name.strip()[:40], now()))
        self.ledger.add("stamped", number, digest=digest, name=name.strip()[:40])
        return stamp

    def _use(self, stamp: int | None, number: int, digest: str) -> bool:
        """True once, for this request and this content."""
        return self._do("UPDATE stamps SET used=1 WHERE id=? AND request=? AND digest=? AND used=0", (stamp, number, digest)) == 1

    async def refuse(self, number: int, note: str = "") -> dict:
        async with self._locks[self.request(number)["run"]]:
            r = self.request(number)
            if r["status"] not in ("waiting", "missing"):
                raise AIError("not_waiting")
            self._set(number, status="refused", ended=now(), error=note[:300])
            self.ledger.add("refused", number, note=note[:300])
            await self._go_on(r["run"])
        return self.request(number)

    async def edit(self, number: int, args: dict) -> dict:
        """A person changes the content. Whatever was stamped before does not count for it."""
        async with self._locks[self.request(number)["run"]]:
            r = self.request(number)
            if r["status"] not in ("waiting", "missing"):
                raise AIError("not_waiting")
            tool, run = await self.box.get(r["app"], r["tool"]), self.run(r["run"])
            args = clean(tool, args)
            self.ledger.add("edited", number, new_args_hash=sha(args))
            raw = {k: r["raw"][k] if k in r["raw"] and args[k] == r["args"].get(k) else args[k] for k in args}
            self._set(number, raw=raw, changed=None)
            hand = {k for k in args if args[k] != r["args"].get(k)}
            await self._ask(number, tool, args, run, [x for x in self.requests(r["run"]) if x["pos"] < r["pos"] and x["status"] == "done"])
            now_ = self.request(number)
            self._set(number, origin={k: {"from": "hand", "steps": []} if k in hand else v for k, v in now_["origin"].items()})
            await self._go_on(r["run"])
        return self.request(number)

    # -- doing it ---------------------------------------------------------------------------------------------------------------
    async def _carry_out(self, number: int, tool: Tool, args: dict, digest: str, stamp: int | None) -> None:
        r = self.request(number)
        run = self.run(r["run"])
        # what is really about to be sent, against what was judged and stamped
        if self.seal(number, tool, args, r["preview"], r["class"]) != digest or r["args"] != args or r["digest"] != digest:
            raise AIError("content_changed")
        if r["verdict"]["do"] != "pass" and not self._use(stamp, number, digest):
            raise AIError("stamp_missing")
        if self._do("UPDATE requests SET status='running' WHERE id=? AND status IN ('waiting','judged')", (number,)) != 1:
            raise AIError("not_waiting")
        self.ledger.add("started", number, digest=digest, args_hash=sha(args), stamp=stamp)          # before, not after: a crash must not hide it
        try:
            worked, value = await self.box.call(tool, args, run["lang"])
        except Exception:  # noqa: BLE001 - the connection broke: it may have been carried out or not
            self._set(number, status="unclear", ended=now())
            self.ledger.add("unclear", number)
            return
        if not worked:
            with self._db_lock:
                self._set(number, result=value)
                self._end(number, "failed", "tool_said_no", result_hash=sha(value))
            return
        undo = value.pop("undo", None) if isinstance(value, dict) and tool.claims.get("undo") else None
        text = flow.plain(value)
        found = flow.level(text, self.extra(), tool.claims.get("level", ""))
        odd = suspect.find(text) if r["class"] in ("read", "unknown") else []
        if found["level"] == "confidential" and r["class"] in ("read", "unknown"):          # before the result can be seen
            self._mark_secret(number, run, text)
        if odd and not run["odd_by"]:
            self._set(run["id"], "runs", odd_by=number)
        with self._db_lock:
            self._set(number, result=value, level=found["level"], odd=odd, undo=undo if isinstance(undo, dict) else None)
            self._end(number, "done", "", result_hash=sha(value), level=found["level"], odd=len(odd))
        if run["kind"] != "drill":
            self.saved("op_read" if r["class"] == "read" else "op_act", f"request-{number}")

    def _mark_secret(self, number: int, run: dict, text: str) -> None:
        with self._db_lock, self._open() as db:
            db.executemany("INSERT OR IGNORE INTO secret_marks VALUES (?,?)", [(number, m) for m in flow.marks(text[:200_000], self._key)])
            if not run["secret_by"] and run["kind"] != "outside":          # an outside AI does not get the text, so it cannot pass it on
                db.execute("UPDATE runs SET secret_by=? WHERE id=?", (number, run["id"]))
            db.commit()

    def _end(self, number: int, status: str, error: str, **data) -> None:
        self._set(number, status=status, ended=now(), error=error)
        self.ledger.add(status, number, **({"error": error} if error else {}), **data)

    async def undo(self, number: int, name: str, pin: str = "") -> dict:
        """Pressing 「取り消す」 is the stamp for the undoing. Which tool does it was fixed when the tool was reviewed; the result only gives the values."""
        r = self.request(number)
        async with self._locks[r["run"]]:
            self.person(pin)
            r = self.request(number)
            if r["status"] != "done" or not r["undo"] or r["undone_by"]:
                raise AIError("cannot_undo")
            if not name.strip():
                raise AIError("name_missing")
            if not self.check()["ok"]:
                raise AIError("record_broken")
            tool = await self.box.get(r["app"], r["tool"])
            back = await self.box.get(r["app"], tool.claims.get("undo", ""))
            if back.claimed != "undo":
                raise AIError("cannot_undo")
            args = clean(back, r["undo"])
            new = self.plan(r["run"], r["app"], back.name, args, name.strip()[:40], "")
            digest = self.seal(new, back, args, None, "undo")
            self._set(new, args=args, digest=digest, status="waiting", undo_of=number, verdict={"do": "stamp", "notes": [], "undoable": False}, **{"class": "undo"})
            self.ledger.add("asked", new, app=back.app, tool=back.name, who=name.strip()[:40], undo_of=number, args_hash=sha(args), digest=digest, fingerprint=back.fingerprint, **{"class": "undo"})
            await self._carry_out(new, back, args, digest, self.stamp(new, digest, name))
            done = self.request(new)
            if done["status"] == "done":
                self._set(number, undone_by=new)
                self.ledger.add("undone", number, by=new)
        return done

    # -- the record ----------------------------------------------------------------------------------------------------------------
    def contents(self) -> dict[int, dict]:
        """Fingerprints of what is stored now, to compare with what the record says was asked and answered."""
        return {r["id"]: {"args_hash": sha(r["args"]), "result_hash": sha(r["result"])} for r in self._rows("SELECT id, args, result FROM requests")}

    def check(self) -> dict:
        with self._db_lock:
            return self.ledger.check(self.contents())

    def glance(self) -> dict:
        """The same for the page, which asks every few seconds: gone through again only when a file has changed. The gate itself always looks at everything."""
        files = tuple((p.stat().st_mtime_ns, p.stat().st_size) if p.exists() else None for p in (self.path, self.ledger.head_path))
        if self._seen[0] != files:
            self._seen = (files, self.check())
        return self._seen[1]

    def stamps(self, number: int) -> list[dict]:
        return self._rows("SELECT name, at, used, digest FROM stamps WHERE request=? ORDER BY id", (number,))

    def outside_run(self) -> int:
        """All calls from outside share one run until a person closes it: what was read stays known, whatever the client calls itself."""
        found = self._rows("SELECT id FROM runs WHERE kind='outside' AND state='open' ORDER BY id DESC LIMIT 1")
        return found[0]["id"] if found else self.new_run("outside", "", "ja", "MCP")

    def close_run(self, number: int) -> None:
        self._set(number, "runs", state="closed")
        self.ledger.add("run_closed", None, run=number)
