"""The memory: which old answer may be given to whom, and what that saved.

An answer is given again only when all of this holds. Whatever is in doubt goes to the AI once more.

1. the question is literally the same, or a vector proposes it and match.py finds no difference at all
2. "last month" and the like still mean the same days
3. everything that the old answer quotes is still there, word for word, and the person who asks now may read it
4. nothing that the person's search finds now is newer than the answer
5. it belongs to the same app, or both apps share; a confidential answer never leaves its app
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from ai_core import sensitivity
from ai_core.errors import AIError

from . import APP, costs, match
from .store import open_store

HIT = .88               # below this a vector does not even propose a question
ASK = .95               # nearer than this, and only words differ: a person may decide
LOG_DAYS = 400
DEFAULTS = {"days": 90, "rates": {}, "prices": {}}          # rates: {currency: what the user says one US dollar costs}
APPS = {"localmind": "LocalMind", "helpdesk": "HelpDesk AI", "shirubase": "ShiruBase", "macrorescue": "MacroRescue", "answerlantern": "AnswerLantern"}          # those that answer from texts through ai-core
LEVELS = sensitivity.LEVELS


def sha(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()[:32]


def passage_id(doc: str, heading: str, text: str) -> str:
    return sha(doc, heading, text)


def _now() -> datetime:
    return datetime.now().replace(microsecond=0)


def _new_id() -> str:
    return f"{int(time.time() * 1000):013d}{secrets.token_hex(3)}"


class Memory:
    def __init__(self, folder: Path, embed=None, sync: bool = True, engine: str = "", fiscal: int = 4, currency=lambda: "GBP"):
        """embed(text) -> vector, or None while there is no model for it; currency() -> the one of the settings"""
        self.folder, self._embed, self.fiscal, self.currency = folder, embed or (lambda _t: None), fiscal, currency
        self._lock = threading.RLock()
        self.store, self.spare = open_store(folder, sync, engine)
        for name, value in (("settings", DEFAULTS), ("apps", {})):
            if self._meta(name) is None:
                self._put([(f"m:{name}", value)])

    # -- small things ------------------------------------------------------------------------------------------------
    def _meta(self, name: str):
        raw = self.store.get(f"m:{name}".encode())
        return json.loads(raw) if raw else None

    def _put(self, rows: list[tuple]) -> None:
        """[(key, value | None[, days until it is forgotten])], all in one step"""
        ops = []
        for key, value, *days in rows:
            data = value if value is None or isinstance(value, bytes) else json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            ops.append((key.encode("utf-8"), data, int((time.time() + days[0] * 86400) * 1000) if days and days[0] else 0))
        self.store.write(ops)

    def settings(self, changes: dict | None = None) -> dict:
        with self._lock:
            s = DEFAULTS | (self._meta("settings") or {})
            if changes:
                s |= changes
                self._put([("m:settings", s)])
            return s

    def rate(self) -> float:
        """What one US dollar costs in the currency of the settings."""
        return self.settings()["rates"].get(self.currency()) or costs.RATES.get(self.currency(), 1)

    # -- which apps take part -------------------------------------------------------------------------------------------
    def apps(self) -> dict:
        have = self._meta("apps") or {}
        return {a: {"on": a == APP, "share": False, "confidential": a == APP} | {k: v for k, v in have.get(a, {}).items() if k != "key"} for a in (APP, *APPS)}

    def connect(self, app: str, on: bool, share: bool, confidential: bool) -> dict:
        if app not in APPS:
            raise AIError("app_unknown")
        with self._lock:
            have = self._meta("apps") or {}
            old = have.get(app, {})
            have[app] = {"on": on, "share": share, "confidential": confidential, "key": old.get("key") or secrets.token_urlsafe(24)}
            self._put([("m:apps", have)])
        return self.apps()

    def keys(self) -> dict[str, str]:
        return {a: x["key"] for a, x in (self._meta("apps") or {}).items() if x.get("on")}

    def app_of(self, key: str) -> str:
        """An app cannot claim to be another one: its name comes from its key."""
        for app, k in self.keys().items():
            if secrets.compare_digest(k, key):
                return app
        raise AIError("memory_key")

    def announce(self, path: Path, url: str) -> None:
        """The other apps find the memory through this file. It holds only the apps that a person switched on."""
        if not self.keys():
            path.unlink(missing_ok=True)
            return
        tmp = path.with_suffix(".tmp")
        with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            json.dump({"url": url, "keys": self.keys()}, f)
        for wait in (0, .05, .2, .5):          # Windows: another app may be reading it just now
            time.sleep(wait)
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if sys.platform != "win32":
                    raise

    # -- entries ---------------------------------------------------------------------------------------------------------
    def entry(self, eid: str) -> dict:
        raw = self.store.get(f"e:{eid}".encode())
        if not raw:
            raise AIError("entry_missing")
        return json.loads(raw)

    def entries(self) -> list[dict]:
        return sorted((json.loads(v) for _, v in self.store.scan(b"e:")), key=lambda e: e["asked_at"], reverse=True)

    @staticmethod
    def _exact(e: dict, question: str) -> str:
        return f"x:{sha(e['context'], e['lang'], match.normal(question))}:{e['id']}"

    @staticmethod
    def _vector_key(e: dict) -> str:
        return f"v:{e['context']}:{e['lang']}:{e['id']}"

    def _save(self, e: dict, more: list[tuple] = ()) -> None:
        self._put([(f"e:{e['id']}", e, self._left(e)), *more])

    def _left(self, e: dict) -> float:
        return max(.0001, (datetime.fromisoformat(e["until"]) - datetime.now()).total_seconds() / 86400) if e.get("until") else 0

    def remember(self, app: str, question: str, text: str, *, lang: str, context: str, sources: list[dict], seen: list[dict], cited: list[int], level: str = "public", model: str = "", place: str = "local",
                 tokens_in: int = 0, tokens_out: int = 0, seconds: float = 0, replaces: str = "", when: datetime | None = None, sample: bool = False, counted: bool = True) -> str | None:
        """sources / seen: [{"id": passage_id, "level", ...}]; cited: numbers of the sources that the answer names. Returns None when it is better forgotten."""
        vector = self._embed(question) if self.apps().get(app, {}).get("on") and question.strip() else None
        with self._lock:
            how = self.apps().get(app)
            level = max((level, sensitivity.classify(f"{question}\n{text}")["level"], *(s["level"] for s in seen)), key=LEVELS.index)
            if not how or not how["on"] or level == "confidential" and not how["confidential"] or not question.strip() or not text.strip():
                return None
            when = when or _now()
            lang = match.language(question, lang)
            days = self.settings()["days"]
            e = {"id": _new_id(), "app": app, "context": context, "lang": lang, "question": question.strip(), "also": [], "text": text, "asked_at": when.isoformat(), "level": level, "model": model, "place": place,
                 "in": tokens_in, "out": tokens_out, "counted": counted, "seconds": round(seconds, 1), "sources": sources, "cited": cited, "seen": [{"id": s["id"], "level": s["level"]} for s in seen],
                 "until": (when + timedelta(days=days)).isoformat() if days else "", "state": "ok", "sample": sample}
            gone: list[tuple] = []
            for old in self._same_question(e):
                if old["app"] == app and self._secrets(old) <= {x["id"] for x in seen}:          # one question, one answer: the newer one. But an answer for HR is not replaced by what somebody else was told.
                    gone += self._drop(old)
            if replaces:
                try:
                    old = self.entry(replaces)
                    if old["app"] == app and old["id"] not in {k[0][2:] for k in gone}:
                        gone += self._drop(old)
                except AIError:
                    pass
            left = self._left(e)
            rows = [(f"e:{e['id']}", e, left), (self._exact(e, question), e["id"].encode(), left)]
            if vector is not None:
                rows.append((self._vector_key(e), vector.tobytes(), left))
            self._put(gone + rows + self._first_seen(seen, when))
            return e["id"]

    def _same_question(self, e: dict) -> list[dict]:
        out = []
        for _, eid in self.store.scan(f"x:{sha(e['context'], e['lang'], match.normal(e['question']))}:".encode()):
            try:
                out.append(self.entry(eid.decode()))
            except AIError:
                pass
        return sorted(out, key=lambda x: x["asked_at"], reverse=True)

    @staticmethod
    def _secrets(e: dict) -> set[str]:
        return {x["id"] for x in e["seen"] if x["level"] == "confidential"}

    def _drop(self, e: dict) -> list[tuple]:
        return [(f"e:{e['id']}", None), (self._vector_key(e), None), *((self._exact(e, q), None) for q in (e["question"], *e["also"]))]

    def forget(self, eid: str, app: str = "") -> None:
        with self._lock:
            e = self.entry(eid)
            if app and e["app"] != app and not (self.apps()[e["app"]]["share"] and self.apps()[app]["share"]):
                raise AIError("entry_missing")
            self._put(self._drop(e))

    def _first_seen(self, passages: list[dict], when: datetime) -> list[tuple]:
        return [(f"p:{p['id']}", when.isoformat().encode()) for p in passages if not self.store.get(f"p:{p['id']}".encode())]

    def add_missing_vectors(self) -> int:
        """Answers that were remembered while there was no search model. A few at a time, in the background."""
        n = 0
        for e in self.entries():
            if e["state"] == "ok" and not self.store.get(self._vector_key(e).encode()):
                vector = self._embed(e["question"])
                if vector is None:
                    break
                with self._lock:
                    if self.store.get(f"e:{e['id']}".encode()):
                        self._put([(self._vector_key(e), vector.tobytes(), self._left(e))])
                        n += 1
        return n

    # -- looking up --------------------------------------------------------------------------------------------------------
    def _may(self, e: dict, app: str, now: list[dict], shown: list[dict]) -> str:
        """"" when this answer may be given to this app with these texts; otherwise the reason."""
        if e["state"] != "ok":
            return "source_changed"
        apps = self.apps()
        if not apps[e["app"]]["on"]:
            return "no_access"
        if e["app"] != app and (not (apps[e["app"]]["share"] and apps[app]["share"]) or e["level"] == "confidential"):
            return "no_access"
        have = {p["id"] for p in now}
        quoted = {e["sources"][n - 1]["id"] for n in e["cited"] if 0 < n <= len(e["sources"])}
        if any(s["level"] == "confidential" and s["id"] not in have for s in e["seen"]):          # may not read it, or it is gone: both look the same from outside
            return "no_access"
        if not quoted <= have:
            return "source_changed"
        known = {s["id"] for s in e["seen"]}
        for p in shown:
            if p["id"] not in known:
                if p["level"] == "confidential" and not self._secrets(e):          # made for somebody who may read less
                    return "source_new"
                first = self.store.get(f"p:{p['id']}".encode())
                if not first or first.decode() > e["asked_at"]:
                    return "source_new"
        return ""

    def lookup(self, app: str, question: str, *, lang: str, context: str, now: list[dict], shown: list[dict] | None = None, today: datetime | None = None, level: str = "public") -> dict:
        """now: every text that the asker may read at this moment (or that the search found); shown: what the AI would get to read.

        {"kind": "hit", "how": "exact" | "same", "entry"} | {"kind": "near", "entry", "differs"} | {"kind": "none"}
        The reason of a "none" goes only into the log of this app, never to the asker: it could tell that a secret answer exists."""
        started, today, shown = time.perf_counter(), today or _now(), now if shown is None else shown
        vector = self._embed(question) if self.apps().get(app, {}).get("on") else None
        with self._lock:
            how = self.apps().get(app)
            if not how or not how["on"]:
                return {"kind": "none"}
            lang = match.language(question, lang)
            probe = {"context": context, "lang": lang, "question": question}
            mine = match.read(question, lang, today.date(), self.fiscal)
            tried: set[str] = set()
            blocked: list[tuple[str, dict, list]] = []

            def result(kind: str, how: str = "", e: dict | None = None, score: float = 1, differs: list | None = None) -> dict:
                self._note_new(shown, today)
                log = self._log(app, question, kind, how, e, score, differs or [], time.perf_counter() - started, today, level)
                return {"kind": kind, "how": how, "entry": e, "differs": differs or [], "log": log, "score": round(score, 3)}

            for e in self._same_question(probe):
                tried.add(e["id"])
                asked = match.read(e["question"], lang, datetime.fromisoformat(e["asked_at"]).date(), self.fiscal)
                reason = self._may(e, app, now, shown) or ("time" if asked["times"] != mine["times"] else "")
                if not reason:
                    return result("hit", "exact", e)
                blocked.append((reason, e, []))
            near = None
            if vector is not None:
                for key, score in self.store.nearest(f"v:{context}:{lang}:".encode(), vector, 12):
                    eid = key.decode().rsplit(":", 1)[1]
                    if score < HIT:
                        break
                    if eid in tried:
                        continue
                    try:
                        e = self.entry(eid)
                    except AIError:
                        continue
                    c = match.compare(match.read(e["question"], lang, datetime.fromisoformat(e["asked_at"]).date(), self.fiscal), mine)
                    reason = self._may(e, app, now, shown)
                    if c["same"] and not reason:
                        return result("hit", "same", e, score)
                    if not reason and not c["hard"] and score >= ASK and max(map(len, c["words"])) <= 2 and near is None:
                        near = (e, score, c["words"])
                    if score >= ASK:
                        blocked.append((reason or (c["hard"] or c["soft"] or ["words"])[0], e, c["words"]))
            if near:
                return result("near", "", near[0], near[1], near[2])
            if blocked:
                reason, e, words = blocked[0]
                result("none", reason, e, 1, words)
                return {"kind": "none"}
            result("none")
            return {"kind": "none"}

    def _note_new(self, shown: list[dict], when: datetime) -> None:
        rows = self._first_seen(shown, when)
        if rows:
            self._put(rows)

    def same(self, eid: str, question: str, app: str, *, lang: str, now: list[dict], shown: list[dict], log: str = "", today: datetime | None = None) -> dict:
        """A person said that both questions ask for the same. Only this very wording is learnt, never a rule."""
        with self._lock:
            e, today = self.entry(eid), today or _now()
            mine = match.read(question, e["lang"], today.date(), self.fiscal)
            asked = match.read(e["question"], e["lang"], datetime.fromisoformat(e["asked_at"]).date(), self.fiscal)
            if self._may(e, app, now, shown) or match.language(question, lang) != e["lang"] or match.compare(asked, mine)["hard"]:
                raise AIError("entry_missing")
            if e["app"] == app and question.strip() not in e["also"]:
                e["also"] = [*e["also"], question.strip()][-20:]
                self._save(e, [(self._exact(e, question), e["id"].encode(), self._left(e))])
            if log:
                self._drop_log(log)
            return {"kind": "hit", "how": "person", "entry": e, "log": self._log(app, question, "hit", "person", e, 1, [], 0, today, e["level"]), "score": 1}

    # -- texts that change ---------------------------------------------------------------------------------------------------
    def outdate(self, ids: set[str], reason: str = "source_changed") -> int:
        """These texts are gone or different now: no answer that has seen them is given again."""
        n = 0
        with self._lock:
            for e in self.entries():
                if e["state"] == "ok" and any(s["id"] in ids for s in e["seen"]):
                    self._save(e | {"state": "stale", "stale_at": _now().isoformat(), "stale_why": reason}, [(self._vector_key(e), None)])
                    n += 1
        return n

    # -- what happened ---------------------------------------------------------------------------------------------------------
    @staticmethod
    def _log_key(when: datetime, tail: str) -> str:
        return f"l:{9_999_999_999_999 - int(when.timestamp() * 1000):013d}{tail}"          # the newest comes first

    def _log(self, app: str, question: str, kind: str, how: str, e: dict | None, score: float, differs: list, seconds: float, when: datetime, level: str) -> str:
        secret = "confidential" in (level, e["level"] if e else "", sensitivity.classify(question)["level"]) or how == "no_access"
        row = {"at": when.isoformat(), "app": app, "kind": kind, "how": how, "score": round(score, 3), "question": "" if secret else question[:300], "ms": round(seconds * 1000, 1)}
        if e:
            row |= {"entry": e["id"], "old": "" if secret else e["question"][:300], "asked_at": e["asked_at"], "differs": [] if secret else differs, "sample": e["sample"]}
            if kind == "hit":
                row |= {"model": e["model"], "place": e["place"], "in": e["in"], "out": e["out"], "counted": e["counted"], "waited": e["seconds"]}
        key = self._log_key(when, secrets.token_hex(3))
        self._put([(key, row, LOG_DAYS)])
        return key[2:]

    def _drop_log(self, log: str) -> None:
        self._put([(f"l:{log}", None)])

    def rejected(self, log: str) -> None:
        """The person asked again: this answer saved nothing."""
        with self._lock:
            raw = self.store.get(f"l:{log}".encode())
            if raw:
                self._put([(f"l:{log}", json.loads(raw) | {"kind": "again"}, LOG_DAYS)])

    def log(self, limit: int = 200, kinds: tuple = ()) -> list[dict]:
        rows = [json.loads(v) | {"id": k[2:].decode()} for k, v in self.store.scan(b"l:", 0 if kinds else limit)]
        return [r for r in rows if not kinds or r["kind"] in kinds][:limit]

    # -- money --------------------------------------------------------------------------------------------------------------------
    def saved(self, days: int = 30, now: datetime | None = None) -> dict:
        """Only answers that once came from a commercial API count as saved money. The local model costs nothing, so it saves only waiting."""
        now = now or _now()
        first, own, rate = (now - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0), self.settings()["prices"], self.rate()
        rows, per_day, unknown = {}, {(first + timedelta(days=i)).strftime("%Y-%m-%d"): 0.0 for i in range(days)}, {}
        total = {"hits": 0, "asked": 0, "amount": 0.0, "waited": 0.0, "local_hits": 0, "again": 0, "near": 0}
        for k, v in self.store.scan(b"l:"):
            r = json.loads(v)
            if r["at"] < first.isoformat():
                break
            if r["at"] > now.isoformat():
                continue
            total["asked"] += 1
            if r["kind"] in ("again", "near"):
                total[r["kind"]] += 1
            if r["kind"] != "hit":
                continue
            total["hits"] += 1
            total["waited"] += max(0, r["waited"] - r["ms"] / 1000)
            if r["place"] != "external":
                total["local_hits"] += 1
                continue
            p = costs.price(r["model"], r["at"][:10], own)
            if not p:
                unknown[r["model"]] = unknown.get(r["model"], 0) + 1
                continue
            row = rows.setdefault((r["app"], r["model"], p["in"], p["out"]), {"app": r["app"], "model": r["model"], "price": p, "count": 0, "in": 0, "out": 0, "guessed": 0, "amount": 0.0})
            money = costs.amount(r["in"], r["out"], p, rate)
            row["count"] += 1
            row["in"] += r["in"]
            row["out"] += r["out"]
            row["guessed"] += not r["counted"]
            row["amount"] += money
            per_day[r["at"][:10]] = per_day.get(r["at"][:10], 0) + money
        out = sorted(rows.values(), key=lambda x: -x["amount"])
        for row in out:
            row["amount"] = round(row["amount"], 2)
        return total | {"amount": round(sum(r["amount"] for r in out), 2), "waited": round(total["waited"]), "rows": out, "days": [{"day": d, "amount": round(x, 4)} for d, x in sorted(per_day.items())], "unknown": unknown, "rate": rate, "currency": self.currency(), "from": first.date().isoformat(), "to": now.date().isoformat(), "checked": costs.TABLE["checked"]}

    def summary(self) -> dict:
        all_ = self.entries()
        return {"entries": len(all_), "ok": sum(e["state"] == "ok" for e in all_), "stale": sum(e["state"] == "stale" for e in all_), "sample": any(e["sample"] for e in all_), "engine": self.store.stats() | {"spare": self.spare}}

    # -- care -----------------------------------------------------------------------------------------------------------------------
    def remove_samples(self) -> None:
        with self._lock:
            rows = [x for e in self.entries() if e["sample"] for x in self._drop(e)]
            rows += [(k.decode(), None) for k, v in self.store.scan(b"l:") if json.loads(v).get("sample")]
            if rows:
                self._put(rows)

    def clear(self) -> None:
        with self._lock:
            rows = [(k.decode(), None) for prefix in (b"e:", b"x:", b"v:", b"l:") for k, _ in self.store.scan(prefix)]
            if rows:
                self._put(rows)

    def backup(self) -> dict:
        dest = self.folder / "backup" / _now().strftime("%Y%m%d-%H%M%S")
        dest.parent.mkdir(parents=True, exist_ok=True)
        return self.store.backup(dest) | {"path": str(dest)}

    def close(self) -> None:
        self.store.close()
