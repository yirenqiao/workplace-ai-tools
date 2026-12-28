"""Everything in the library that somebody should look at. Contradictions, references that lead nowhere, documents
that are over or were never reviewed. A person only gets what concerns documents that they may see."""
from __future__ import annotations

import json
import threading
from datetime import date, timedelta

from ai_core import regulation, words_en
from ai_core.core import Core
from ai_core.embed import similarity
from ai_core.errors import AIError

from . import conflicts, references
from .library import Library, now, sha
from .search import Search

STATES = ("open", "working", "fixed", "fine")        # fine = looked at, no problem
SOON = 60
MOST = 60           # pairs that are read in one run. In the companies used for tuning, 41 of the 42 contradictions that can be found were among them


class Checks:
    def __init__(self, core: Core, library: Library, search: Search):
        self.core, self.library, self.search = core, library, search
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.progress: dict = {"state": "idle"}
        self._chosen: tuple = (None, [])

    # -- contradictions ------------------------------------------------------------------------------------------
    def _rows(self) -> list[dict]:
        return self.search.rows(self.library.valid_at(self.library.all(), self.library.today().isoformat()))

    def pairs(self, rows: list[dict]) -> list[dict]:
        """The pairs worth reading, from all valid documents. Only the program sees this list. It is chosen anew when a document or the day has changed."""
        key = (self.library.changed, self.library.today(), self.core.embedder.available())
        if self._chosen[0] != key:
            self._chosen = key, self._choose(rows)
        return self._chosen[1]

    def _choose(self, rows: list[dict]) -> list[dict]:
        if self.core.embedder.available():
            vectors = self.search.vectors(rows)
            v = [vectors[r["sha"]] for r in rows]
            return conflicts.candidates(rows, lambda i, j: similarity(v[i], v[j]), MOST)
        from ai_core.textindex import TextIndex
        index = TextIndex([r["text"] for r in rows], [r["topic"] for r in rows])
        near: dict[tuple[int, int], float] = {}
        for i, r in enumerate(rows):
            hits = index.search(f"{r['topic']} {r['text']}", 9)
            top = hits[0]["score"] if hits else 1
            for h in hits:
                if h["index"] != i:
                    key = (min(i, h["index"]), max(i, h["index"]))
                    near[key] = max(near.get(key, 0), h["score"] / top)
        return conflicts.candidates(rows, lambda i, j: near.get((i, j), 0), MOST // 2, .30)

    @staticmethod
    def key(a: dict, b: dict) -> str:
        return sha("conflict", *sorted((a["sha"], b["sha"])))

    def _judged(self) -> dict[str, dict]:
        with self.library._open() as db:
            return {r["key"]: {**json.loads(r["data"]), "model": r["model"]} for r in db.execute("SELECT * FROM judged")}

    def busy(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def stop(self) -> None:
        self._stop.set()

    def wait(self, timeout: float | None = None) -> None:
        if self._thread:
            self._thread.join(timeout)

    def start(self, lang: str = "en") -> None:
        """Reads the pairs that nobody has judged yet."""
        if self.busy():
            raise AIError("check_busy")
        if not self.core.gateway.local_ready():
            raise AIError("model_loading" if self.core.runtime.loading else "check_no_model")
        self._stop.clear()
        self.progress = {"state": "running", "done": 0, "total": 0, "found": 0}
        self._thread = threading.Thread(target=self._run, args=(lang,), daemon=True)
        self._thread.start()

    def _run(self, lang: str) -> None:
        try:
            known = self._judged()
            todo = [c for c in self.pairs(self._rows()) if self.key(c["a"], c["b"]) not in known]
            self.progress.update(total=len(todo))
            for n, c in enumerate(todo):
                if self._stop.is_set():
                    self.progress.update(state="stopped")
                    return
                result = conflicts.judge(self.core, c["a"], c["b"], lang)
                result["sure"] = result["seen"] and (conflicts.sure(c["a"], c["b"], c["score"]) or not self.core.embedder.available())
                with self.library._open() as db:
                    db.execute("INSERT OR REPLACE INTO judged VALUES (?,?,?)", (self.key(c["a"], c["b"]), result.pop("model"), json.dumps(result, ensure_ascii=False)))
                    db.commit()
                self.progress.update(done=n + 1, found=self.progress["found"] + (result["conflict"] and result["exact"] and result["sure"]))
            with self.library._open() as db:
                db.execute("INSERT OR REPLACE INTO meta VALUES ('checked', ?)", (now(),))
                db.commit()
            self.progress.update(state="done")
        except AIError as exc:
            self.progress.update(state="error", error=exc.as_dict())
        except Exception:  # noqa: BLE001 - a thread must not die silently
            self.progress.update(state="error", error={"code": "check_failed", "params": {}})

    # -- the list -------------------------------------------------------------------------------------------------
    def _states(self) -> dict[str, dict]:
        with self.library._open() as db:
            return {r["key"]: dict(r) for r in db.execute("SELECT key,state,note,who,updated FROM findings")}

    @staticmethod
    def _side(r: dict, quote: str = "") -> dict:
        return {k: r[k] for k in ("doc", "doc_id", "title", "no", "heading", "text", "effective", "clause", "number")} | {"quote": quote}

    @staticmethod
    def first(a: dict, b: dict) -> dict:
        """Which of the two normally goes first. A hint with its reason, not a decision."""
        ra, rb = regulation.rank(a["title"]), regulation.rank(b["title"])
        if ra and rb and ra != rb:
            return {"side": "a" if ra > rb else "b", "why": "rank"}
        if a["effective"] and b["effective"] and a["effective"] != b["effective"]:
            return {"side": "a" if a["effective"] > b["effective"] else "b", "why": "newer"}
        return {"side": "", "why": "same"}

    def findings(self, dept: str) -> dict:
        docs = self.library.visible(dept)
        everything, today = self.library.all(), self.library.today()
        current = [d for d in self.library.valid_at(everything, today.isoformat()) if d["id"] in {x["id"] for x in docs}]
        rows, judged, states = self.search.rows(current), self._judged(), self._states()
        found, unread = [], 0
        ready = self._ready()
        pairs = self._visible_pairs(rows) if ready else []
        for c in pairs:
            a, b, key = c["a"], c["b"], self.key(c["a"], c["b"])
            v = judged.get(key)
            swap = self.first(a, b)["side"] == "b"      # the one that normally goes first stands on the left
            if v is None:
                unread += 1
                quotes = None if self.core.gateway.local_ready() or self.core.runtime.loading else conflicts.suspicion(a, b)
                if quotes:
                    (x, qa), (y, qb) = ((b, quotes[1]), (a, quotes[0])) if swap else ((a, quotes[0]), (b, quotes[1]))
                    found.append({"kind": "suspect", "key": key, "a": self._side(x, qa), "b": self._side(y, qb), "first": self.first(x, y), "topic": a["topic"] or b["topic"], "why": ""})
            elif v["conflict"] and v["exact"]:
                # the judgement may have been made with the two in the other order
                qa, qb = v["a_quote"], v["b_quote"]
                if regulation.norm(qa) not in regulation.norm(a["text"]):
                    qa, qb = qb, qa
                (x, qa), (y, qb) = ((b, qb), (a, qa)) if swap else ((a, qa), (b, qb))
                found.append({"kind": "conflict" if v["sure"] else "suspect", "key": key, "a": self._side(x, qa), "b": self._side(y, qb), "first": self.first(x, y), "topic": v["topic"], "why": v["why"]})
        found += self._references(rows, docs, current)
        found += self._dates(docs, everything, today)
        for f in found:
            f |= {"state": "open", "note": "", "who": "", "updated": ""} | {k: v for k, v in states.get(f["key"], {}).items() if k != "key"}
        order = {"conflict": 0, "reference": 1, "suspect": 2, "expired": 3, "review": 4, "review_soon": 5, "no_scope": 6, "no_date": 7, "twice": 8}
        found.sort(key=lambda f: (f["state"] in ("fixed", "fine"), order[f["kind"]]))
        with self.library._open() as db:
            checked = db.execute("SELECT v FROM meta WHERE k='checked'").fetchone()
        return {"findings": found, "unread": unread, "read": len(pairs) - unread, "clauses": len(rows), "docs": len(current), "ready": ready, "checked": checked["v"] if checked else ""}

    def _ready(self) -> bool:
        """False while the meaning of the clauses is still being calculated. That work goes on in the background."""
        if not self.core.embedder.available():
            return True
        vectors = self.search.vectors([], make=False)
        if all(r["sha"] in vectors for r in self._rows()):
            return True
        self.search.prepare()
        return False

    def _visible_pairs(self, rows: list[dict]) -> list[dict]:
        """Pairs in which this person may see both sides. The rest is not even counted."""
        ids = {r["clause"] for r in rows}
        return [c for c in self.pairs(self._rows()) if c["a"]["clause"] in ids and c["b"]["clause"] in ids]

    def conflicts_of(self, clause_sha: str, dept: str) -> list[dict]:
        """Confirmed contradictions of one clause, for the answer page."""
        out, judged = [], {k: v for k, v in self._judged().items() if v["conflict"] and v["exact"] and v["sure"]}
        if not judged:
            return out
        rows = self.search.rows(self.library.in_force(dept))
        me = next((r for r in rows if r["sha"] == clause_sha), None)
        states = self._states()
        for r in rows if me else []:
            key = self.key(me, r)
            if r["clause"] != me["clause"] and key in judged and states.get(key, {}).get("state", "open") not in ("fixed", "fine"):
                v = judged[key]
                mine = regulation.norm(v["a_quote"]) in regulation.norm(me["text"])
                out.append({"key": key, "topic": v["topic"], "other": self._side(r, v["b_quote"] if mine else v["a_quote"]), "first": self.first(me, r)})
        return out

    def _similar(self, text: str, rows: list[dict]) -> dict | None:
        if not rows:
            return None
        if self.core.embedder.available():
            try:
                vectors, q = self.search.vectors(rows), self.core.embedder.query(text)
                best = max(rows, key=lambda r: similarity(q, vectors[r["sha"]]))
                return best if similarity(q, vectors[best["sha"]]) > .7 else None
            except AIError:
                pass
        from ai_core.textindex import TextIndex
        hit = TextIndex([r["text"] for r in rows], [f"{r['title']} {r['topic']}" for r in rows]).search(text, 1)
        return rows[hit[0]["index"]] if hit and hit[0]["coverage"] > .3 else None

    def _references(self, rows: list[dict], docs: list[dict], current: list[dict]) -> list[dict]:
        cache: dict[int, list[dict]] = {}

        def clauses_of(doc_id: int) -> list[dict]:
            if doc_id not in cache:
                cache[doc_id] = self.search.rows([d for d in docs if d["id"] == doc_id])
            return cache[doc_id]
        out = []
        for f in references.check(rows, docs, current, clauses_of, self._similar):
            s = f["suggestion"]
            no = f"section {f['no']}" if f["no"][:1].isdigit() and words_en.is_english(f["title"]) else f["no"]
            out.append({"kind": "reference", "code": f["code"], "key": sha("reference", f["from"]["sha"], f["title"], f["no"]), "a": self._side(f["from"], f["words"]), "title": f["title"], "no": no, "target": f.get("target", ""),
                        "was": f["was"]["heading"] if f.get("was") else "", "is": f["is"]["heading"] if f.get("is") else "", "suggestion": self._side(s) if s else None})
        return out

    def _dates(self, docs: list[dict], everything: list[dict], today: date) -> list[dict]:
        out, states = [], self.library.states(everything)
        seen: dict[tuple, int] = {}
        for d in docs:
            doc = {k: d[k] for k in ("id", "title", "version", "number", "owner", "effective", "expires", "review", "file")}
            state = states[d["id"]]
            if state == "expired":
                out.append({"kind": "expired", "key": sha("expired", d["family"], d["expires"]), "doc": doc})
            if state != "current":
                continue
            if d["review"] and d["review"] < (today + timedelta(days=SOON)).isoformat():
                out.append({"kind": "review" if d["review"] < today.isoformat() else "review_soon", "key": sha("review", d["family"], d["review"]), "doc": doc})
            if d["scope"] == [] or d["scope"] is not None and not d["scope"]:
                out.append({"kind": "no_scope", "key": sha("scope", str(d["id"])), "doc": doc})
            if not d["effective"]:
                out.append({"kind": "no_date", "key": sha("date", str(d["id"])), "doc": doc})
        for d in docs:
            k = (d["family"], d["effective"], d["revised"])
            if not d["withdrawn"] and d["effective"] and k in seen and seen[k] != d["id"]:
                out.append({"kind": "twice", "key": sha("twice", *map(str, sorted((seen[k], d["id"])))), "doc": {k2: d[k2] for k2 in ("id", "title", "version", "number", "owner", "effective", "expires", "review", "file")}, "other": seen[k]})
            seen.setdefault(k, d["id"])
        return out

    def set_state(self, key: str, state: str, note: str, who: str, dept: str) -> dict:
        found = next((f for f in self.findings(dept)["findings"] if f["key"] == key), None)
        if found is None or state not in STATES:
            raise AIError("finding_missing")
        with self.library._open() as db:
            db.execute("INSERT OR REPLACE INTO findings (key,state,note,who,updated,data) VALUES (?,?,?,?,?,?)", (key, state, note.strip()[:500], who[:60], now(), json.dumps({"kind": found["kind"]})))
            db.commit()
        return {**found, "state": state, "note": note.strip()[:500], "who": who, "updated": now()}
