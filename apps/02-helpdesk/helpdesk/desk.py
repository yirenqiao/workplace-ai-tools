"""The help desk itself: inquiries, manuals, emergencies. Plain SQLite, no AI in here.

The state machine and the optimistic lock (every change names the version it was based on) come from
the author's own TeamDesk project (github.com/yirenqiao/1219, 02-fullstack-teamdesk).
"""
from __future__ import annotations

import csv
import io
import json
import re
import sqlite3
import threading
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

from ai_core import sensitivity, verify, words_en
from ai_core.errors import AIError
from ai_core.passages import split
from ai_core.paths import data_dir
from ai_core.textindex import TextIndex

from . import urgent

SAMPLES = Path(__file__).resolve().parent / "sample_data"
CATEGORIES = ("network", "account", "device", "software", "mail", "other")
SECURITY = "security"       # category of every emergency except an outage
# asked = the person is still reading the answer; self = solved without the staff
TRANSITIONS = {"asked": {"self", "new"}, "self": {"asked", "new"}, "new": {"doing", "answered"}, "doing": {"new", "answered"},
               "answered": {"doing", "closed"}, "closed": {"doing"}}
OPEN = ("new", "doing")
MIN_COVERAGE = 0.26
_STEPS = re.compile(r"\bsteps?\b|what to do|手順|対応|すること|步骤", re.I)
WHOLE = 900         # characters; a manual up to this length is read as a whole
LEARN = 30          # so many earlier inquiries help to find a manual

_DB = """
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS people (id INTEGER PRIMARY KEY, name TEXT NOT NULL, dept TEXT NOT NULL, role TEXT NOT NULL, sample INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS tickets (
  id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT NOT NULL, asker INTEGER, text TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
  category TEXT NOT NULL, urgent TEXT NOT NULL DEFAULT '', urgent_by TEXT NOT NULL DEFAULT '', status TEXT NOT NULL,
  staff INTEGER, answer TEXT NOT NULL DEFAULT '', answered TEXT, closed TEXT, manual_id INTEGER, tried_id INTEGER, version INTEGER NOT NULL DEFAULT 1,
  sample INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS tickets_status ON tickets(status);
CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY AUTOINCREMENT, ticket_id INTEGER NOT NULL, ts TEXT NOT NULL, who INTEGER, what TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS events_ticket ON events(ticket_id);
CREATE TABLE IF NOT EXISTS manuals (
  id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, body TEXT NOT NULL, level TEXT NOT NULL, state TEXT NOT NULL,
  created TEXT NOT NULL, reviewed TEXT NOT NULL, made_from TEXT NOT NULL DEFAULT '[]', info TEXT NOT NULL DEFAULT '{}',
  version INTEGER NOT NULL DEFAULT 1, sample INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS revisions (id INTEGER PRIMARY KEY AUTOINCREMENT, manual_id INTEGER NOT NULL, ts TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL);
"""


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _workday(day: datetime) -> datetime:
    return day - timedelta(days=max(0, day.weekday() - 4))


class Desk:
    def __init__(self, path: Path | None = None):
        self.path = path or data_dir() / "helpdesk.db"
        self._lock = threading.RLock()
        self._index: dict[bool, tuple[TextIndex, list[dict]]] = {}
        self._past: tuple[TextIndex, list[dict]] | None = None
        self.rev = 0            # grows with every change, so that open windows know when to reload
        with self._open() as db:
            db.execute("PRAGMA journal_mode = WAL")
            db.executescript(_DB)
            first = db.execute("SELECT 1 FROM meta WHERE k='samples'").fetchone() is None
        if first:
            self.load_samples()

    def _open(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        return closing(db)

    def _changed(self) -> None:
        self._index, self._past = {}, None
        self.rev += 1

    # -- samples -----------------------------------------------------------------
    def load_samples(self) -> None:
        """Eight fictional weeks. The dates count back from today, so the charts always look current."""
        today = datetime.now()
        people = json.loads((SAMPLES / "people.json").read_text(encoding="utf-8"))
        days = json.loads((SAMPLES / "manual_days.json").read_text(encoding="utf-8"))
        with self._lock, self._open() as db:
            self._drop_samples(db)
            names = {}
            for role, rows in people.items():
                for name, dept in rows:
                    names[name] = db.execute("INSERT INTO people (name,dept,role,sample) VALUES (?,?,?,1)", (name, dept, role)).lastrowid
            manuals = {}
            for file in sorted((SAMPLES / "manuals").glob("*.md")):
                title, body = parse_manual(file.read_text(encoding="utf-8"))
                ts = _workday(today - timedelta(days=days[file.stem])).isoformat(timespec="seconds")
                manuals[file.stem] = db.execute("INSERT INTO manuals (title,body,level,state,created,reviewed,sample) VALUES (?,?,'internal','public',?,?,1)",
                                                (title, body, ts, ts)).lastrowid
            for line in (SAMPLES / "tickets.txt").read_text(encoding="utf-8").splitlines():
                if not line or line.startswith("#"):
                    continue
                ago, at, asker, category, status, staff, manual, text, answer = line.split("|")
                hour, minute = map(int, at.split(":"))
                created = (today - timedelta(minutes=minute) if ago == "0" else
                           _workday(today - timedelta(days=int(ago))).replace(hour=hour, minute=minute, second=0))
                kind = category if category in urgent.KINDS else ""
                answered = (created + timedelta(minutes=8 if kind else 95)).isoformat(timespec="seconds") if answer else None
                stamp = created.isoformat(timespec="seconds")
                tid = db.execute("INSERT INTO tickets (created,asker,text,category,urgent,urgent_by,status,staff,answer,answered,closed,manual_id,tried_id,sample) "
                                 "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,1)",
                                 (stamp, names[asker], text, SECURITY if kind else category, kind, "rule" if kind else "", status, names.get(staff), answer,
                                  answered, answered if status == "closed" else None, *((None, manuals.get(manual)) if status == "new" else (manuals.get(manual), None)))).lastrowid
                for what, when, who in (("created", stamp, asker), ("answered", answered, staff), ("closed", answered if status == "closed" else None, asker)):
                    if when:
                        db.execute("INSERT INTO events (ticket_id,ts,who,what) VALUES (?,?,?,?)", (tid, when, names.get(who), what))
            db.execute("INSERT OR REPLACE INTO meta VALUES ('samples', '1')")
            db.commit()
            self._changed()

    @staticmethod
    def _drop_samples(db) -> None:
        db.execute("DELETE FROM events WHERE ticket_id IN (SELECT id FROM tickets WHERE sample=1)")
        for table in ("tickets", "manuals", "people"):
            db.execute(f"DELETE FROM {table} WHERE sample=1")

    def remove_samples(self) -> None:
        """For real use. Someone has to be able to ask and to answer, so two empty names stay."""
        with self._lock, self._open() as db:
            self._drop_samples(db)
            for role in ("staff", "employee"):
                if not db.execute("SELECT 1 FROM people WHERE role=?", (role,)).fetchone():
                    db.execute("INSERT INTO people (name,dept,role) VALUES (?,'',?)", ({"staff": "Help desk", "employee": "Employee"}[role], role))
            db.commit()
            self._changed()

    def reset(self) -> None:
        """Everything back to the first start, for the next demonstration. The own emergency contacts stay."""
        with self._lock, self._open() as db:
            for table in ("tickets", "events", "manuals", "revisions", "people"):
                db.execute(f"DELETE FROM {table}")
            db.execute("DELETE FROM sqlite_sequence")
            db.commit()
        self.load_samples()

    def has_samples(self) -> bool:
        with self._open() as db:
            return db.execute("SELECT 1 FROM people WHERE sample=1").fetchone() is not None

    # -- people --------------------------------------------------------------------
    def people(self) -> list[dict]:
        with self._open() as db:
            return [dict(r) for r in db.execute("SELECT id,name,dept,role FROM people ORDER BY role DESC, id")]

    def add_person(self, name: str, dept: str, role: str) -> list[dict]:
        if role not in ("staff", "employee") or not name.strip():
            raise AIError("bad_input")
        with self._lock, self._open() as db:
            db.execute("INSERT INTO people (name,dept,role) VALUES (?,?,?)", (name.strip()[:60], dept.strip()[:60], role))
            db.commit()
            self._changed()
        return self.people()

    # -- emergency cards --------------------------------------------------------------
    def cards(self) -> dict:
        """The texts of the cards are written by people. Edited cards replace the built-in ones."""
        with self._open() as db:
            row = db.execute("SELECT v FROM meta WHERE k='cards'").fetchone()
        edited = json.loads(row[0]) if row else {}
        return {kind: {"words": [], **card, **edited.get(kind, {})} for kind, card in urgent.CARDS.items()}

    def save_card(self, kind: str, card: dict) -> dict:
        if kind not in urgent.CARDS:
            raise AIError("bad_input")
        with self._lock, self._open() as db:
            row = db.execute("SELECT v FROM meta WHERE k='cards'").fetchone()
            edited = json.loads(row[0]) if row else {}
            edited[kind] = card
            db.execute("INSERT OR REPLACE INTO meta VALUES ('cards', ?)", (json.dumps(edited, ensure_ascii=False),))
            db.commit()
            self.rev += 1
        return self.cards()[kind]

    def find_urgent(self, text: str) -> dict | None:
        return urgent.find(text, {kind: card["words"] for kind, card in self.cards().items()})

    # -- tickets -----------------------------------------------------------------------
    _SELECT = ("SELECT t.*, a.name AS asker_name, a.dept AS asker_dept, s.name AS staff_name, m.title AS manual_title FROM tickets t "
               "LEFT JOIN people a ON a.id=t.asker LEFT JOIN people s ON s.id=t.staff LEFT JOIN manuals m ON m.id=t.manual_id ")

    def create(self, text: str, asker: int | None, category: str) -> dict:
        with self._lock, self._open() as db:
            tid = db.execute("INSERT INTO tickets (created,asker,text,category,status) VALUES (?,?,?,?,'asked')", (now(), asker, text, category)).lastrowid
            self._log(db, tid, asker, "created")
            db.commit()
            self.rev += 1
        return self.ticket(tid)

    @staticmethod
    def _log(db, ticket_id: int, who: int | None, what: str, detail: str = "") -> None:
        db.execute("INSERT INTO events (ticket_id,ts,who,what,detail) VALUES (?,?,?,?,?)", (ticket_id, now(), who, what, detail))

    def ticket(self, ticket_id: int) -> dict:
        with self._open() as db:
            row = db.execute(self._SELECT + "WHERE t.id=?", (ticket_id,)).fetchone()
            if row is None:
                raise AIError("ticket_missing")
            events = [dict(r) for r in db.execute("SELECT e.ts,e.what,e.detail,p.name FROM events e LEFT JOIN people p ON p.id=e.who WHERE ticket_id=? ORDER BY e.id", (ticket_id,))]
        return {**dict(row), "events": events}

    def tickets(self, view: str = "open", query: str = "", asker: int | None = None, limit: int = 300) -> list[dict]:
        where, args = ["1=1"], []
        if view == "open":
            where.append("t.status IN ('new','doing')")
        elif view == "answered":
            where.append("t.status IN ('answered','closed')")
        elif view == "self":
            where.append("t.status IN ('self','asked')")
        if asker is not None:
            where.append("t.asker=?")
            args.append(asker)
        for word in query.split()[:5]:
            where.append("(instr(lower(t.text||' '||t.answer||' '||t.note), lower(?))>0 OR a.name LIKE '%'||?||'%')")
            args += [word, word]
        with self._open() as db:
            return [dict(r) for r in db.execute(
                self._SELECT + f"WHERE {' AND '.join(where)} ORDER BY (t.urgent!='' AND t.status IN ('new','doing')) DESC, t.created DESC LIMIT ?", (*args, limit))]

    def update(self, ticket_id: int, who: int | None = None, version: int | None = None, **changes) -> dict:
        """Changes a ticket. A stale ``version`` is refused, so two people cannot overwrite each other."""
        with self._lock, self._open() as db:
            row = db.execute("SELECT * FROM tickets WHERE id=?", (ticket_id,)).fetchone()
            if row is None:
                raise AIError("ticket_missing")
            if version is not None and version != row["version"]:
                raise AIError("ticket_changed")
            changes = {k: v for k, v in changes.items() if v != row[k]}
            status = changes.get("status")
            if status and status not in TRANSITIONS[row["status"]]:
                raise AIError("ticket_state")
            if changes.get("category", "other") not in (*CATEGORIES, SECURITY) or changes.get("urgent", "") not in ("", *urgent.KINDS):
                raise AIError("bad_input")
            if status == "answered" and not (changes.get("answer") or row["answer"]).strip():
                raise AIError("answer_empty")
            if status == "answered":
                changes["answered"] = now()
            elif status == "closed":
                changes["closed"] = now()
            elif status:
                changes["closed"] = None
            if not changes:
                return self.ticket(ticket_id)
            db.execute(f"UPDATE tickets SET {','.join(k + '=?' for k in changes)}, version=version+1 WHERE id=?", (*changes.values(), ticket_id))
            # one line of history per action: the alarm says it all, and who starts the work also takes it over
            quiet = {"category", "status"} if changes.get("urgent") else {"staff"} if status and changes.get("staff") == who else set()
            for key in ("status", "staff", "category", "urgent"):
                if key in changes and key not in quiet:
                    self._log(db, ticket_id, who, changes[key] if key == "status" else key, "" if key == "status" else str(changes[key] or ""))
            db.commit()
            self._changed()
        return self.ticket(ticket_id)

    def note(self, ticket_id: int, who: int | None, what: str, detail: str = "") -> None:
        with self._lock, self._open() as db:
            self._log(db, ticket_id, who, what, detail)
            db.commit()
            self.rev += 1

    def set_calm(self, ticket_id: int, who: int | None) -> None:
        """Only a person can call an alarm off, and only while nobody has taken it."""
        with self._lock, self._open() as db:
            changed = db.execute("UPDATE tickets SET urgent='',urgent_by='',status='asked',category='other',version=version+1 WHERE id=? AND status='new' AND urgent!=''", (ticket_id,)).rowcount
            if not changed:
                raise AIError("ticket_state")
            self._log(db, ticket_id, who, "calm")
            db.commit()
            self._changed()

    def delete(self, ticket_id: int) -> None:
        with self._lock, self._open() as db:
            db.execute("DELETE FROM events WHERE ticket_id=?", (ticket_id,))
            db.execute("DELETE FROM tickets WHERE id=?", (ticket_id,))
            db.commit()
            self._changed()

    def pulse(self) -> dict:
        """What every open window asks for all the time: has anything changed, is there an emergency?"""
        with self._open() as db:
            waiting = [dict(r) for r in db.execute(self._SELECT + "WHERE t.urgent!='' AND t.status='new' ORDER BY t.created DESC")]
            fresh = db.execute("SELECT COUNT(*) FROM tickets WHERE status='new'").fetchone()[0]
        return {"rev": self.rev, "new": fresh, "urgent": [{k: t[k] for k in ("id", "text", "urgent", "created", "asker_name")} for t in waiting]}

    def csv(self, head: list[str]) -> str:
        """All tickets for a spreadsheet, under the names of the columns in the language of the screen. Cells that a spreadsheet would run as a formula get a leading quote."""
        out = io.StringIO()
        sheet = csv.writer(out)
        sheet.writerow(head)
        for t in self.tickets("all", limit=100_000):
            row = [t["id"], t["created"], t["asker_name"], t["asker_dept"], t["category"], t["urgent"], t["status"], t["staff_name"], t["text"], t["note"], t["answer"], t["answered"], t["manual_title"]]
            sheet.writerow([f"'{c}" if isinstance(c, str) and re.match(r"\s*[=+\-@\t\r]", c) else c for c in row])
        return "\ufeff" + out.getvalue()

    # -- manuals ------------------------------------------------------------------------
    def manuals(self) -> list[dict]:
        with self._open() as db:
            return [dict(r) for r in db.execute(
                "SELECT m.id,m.title,m.level,m.state,m.created,m.reviewed,m.version,m.sample,m.made_from,"
                " (SELECT COUNT(*) FROM tickets t WHERE t.manual_id=m.id AND t.status='self') AS solved,"
                " (SELECT COUNT(*) FROM tickets t WHERE t.tried_id=m.id) AS failed "
                "FROM manuals m ORDER BY m.state='draft' DESC, solved DESC, m.id")]

    def manual(self, manual_id: int) -> dict:
        with self._open() as db:
            row = db.execute("SELECT * FROM manuals WHERE id=?", (manual_id,)).fetchone()
            if row is None:
                raise AIError("manual_missing")
            revisions = [dict(r) for r in db.execute("SELECT id,ts,title FROM revisions WHERE manual_id=? ORDER BY id DESC LIMIT 20", (manual_id,))]
        return {**dict(row), "made_from": json.loads(row["made_from"]), "info": json.loads(row["info"]), "revisions": revisions}

    def published(self) -> list[str]:
        """The full texts of the manuals in use."""
        with self._open() as db:
            return [f"{r['title']}\n{r['body']}" for r in db.execute("SELECT title,body FROM manuals WHERE state='public' ORDER BY id")]

    def add_manual(self, title: str, body: str, state: str = "public", made_from: list[int] | None = None, info: dict | None = None) -> dict:
        title, body = _clean(title, body)
        level = sensitivity.classify(f"{title}\n{body}", floor="internal")["level"]
        with self._lock, self._open() as db:
            mid = db.execute("INSERT INTO manuals (title,body,level,state,created,reviewed,made_from,info) VALUES (?,?,?,?,?,?,?,?)",
                             (title, body, level, state, now(), now(), json.dumps(made_from or []), json.dumps(info or {}, ensure_ascii=False))).lastrowid
            db.commit()
            self._changed()
        return self.manual(mid)

    def save_manual(self, manual_id: int, version: int, title: str | None = None, body: str | None = None, state: str | None = None, level: str | None = None) -> dict:
        """Every text change keeps the text before it, so it can be brought back."""
        old = self.manual(manual_id)
        if version != old["version"]:
            raise AIError("ticket_changed")
        title, body = _clean(title or old["title"], old["body"] if body is None else body)
        if state not in (None, "draft", "public") or level not in (None, *sensitivity.LEVELS):
            raise AIError("bad_input")
        with self._lock, self._open() as db:
            if (title, body) != (old["title"], old["body"]) and old["state"] == "public":
                db.execute("INSERT INTO revisions (manual_id,ts,title,body) VALUES (?,?,?,?)", (manual_id, now(), old["title"], old["body"]))
            db.execute("UPDATE manuals SET title=?,body=?,state=?,level=?,reviewed=?,version=version+1 WHERE id=?",
                       (title, body, state or old["state"], level or old["level"], now(), manual_id))
            db.commit()
            self._changed()
        return self.manual(manual_id)

    def restore(self, manual_id: int, revision_id: int) -> dict:
        with self._open() as db:
            row = db.execute("SELECT * FROM revisions WHERE id=? AND manual_id=?", (revision_id, manual_id)).fetchone()
        if row is None:
            raise AIError("manual_missing")
        return self.save_manual(manual_id, self.manual(manual_id)["version"], row["title"], row["body"])

    def delete_manual(self, manual_id: int) -> None:
        with self._lock, self._open() as db:
            db.execute("DELETE FROM manuals WHERE id=?", (manual_id,))
            db.execute("DELETE FROM revisions WHERE manual_id=?", (manual_id,))
            for column in ("manual_id", "tried_id"):
                db.execute(f"UPDATE tickets SET {column}=NULL WHERE {column}=?", (manual_id,))
            db.commit()
            self._changed()

    def publish(self, manual_id: int, version: int, title: str, body: str, merge_into: int | None = None) -> dict:
        """Draft -> manual. The tickets it was made from are linked, and their questions are searched again as a test."""
        draft = self.manual(manual_id)
        if merge_into:
            if version != draft["version"]:
                raise AIError("ticket_changed")
            target = self.manual(merge_into)
            title, body = _clean(title, body)
            done = self.save_manual(merge_into, target["version"], body=f"{target['body']}\n## {title}\n" + re.sub(r"(?m)^##\s+(.+)$", r"\1:", body))
            self.delete_manual(manual_id)
        else:
            done = self.save_manual(manual_id, version, title, body, "public")
        with self._lock, self._open() as db:
            for tid in draft["made_from"]:
                db.execute("UPDATE tickets SET manual_id=?, version=version+1 WHERE id=?", (done["id"], tid))
                self._log(db, tid, None, "manual", done["title"])
            db.commit()
            self._changed()
        asked = [self.ticket(tid)["text"] for tid in draft["made_from"]]
        found = sum(1 for q in asked if (self.search(q, 1, learned=False) or [{}])[0].get("manual_id") == done["id"])
        return {**done, "trial": {"asked": len(asked), "found": found}}

    # -- search -----------------------------------------------------------------------------
    def search(self, query: str, top_k: int = 4, max_level: str = "confidential", learned: bool = True, least: float = MIN_COVERAGE) -> list[dict]:
        """Passages of the published manuals.

        learned: a manual is also found by the words that people used when it solved their problem. These words
        are only in the index in memory, never in a result."""
        with self._lock:
            if learned not in self._index:
                with self._open() as db:
                    rows = [dict(r) for r in db.execute("SELECT id,title,body,level FROM manuals WHERE state='public' ORDER BY id")]
                    asked: dict[int, list[str]] = {}
                    if learned:
                        for r in db.execute("SELECT manual_id,text FROM tickets WHERE manual_id IS NOT NULL AND urgent='' AND status IN ('self','answered','closed') ORDER BY id DESC LIMIT 5000"):
                            asked.setdefault(r["manual_id"], []).append(r["text"])
                parts, texts = [], []
                for m in rows:
                    own = split(m["body"])
                    steps = next((i for i, p in enumerate(own) if _STEPS.search(p["heading"])), 0)
                    for i, p in enumerate(own):
                        parts.append({"manual_id": m["id"], "doc": m["title"], "level": m["level"], **p})
                        texts.append(p["text"] + ("\n" + "\n".join(asked.get(m["id"], [])[:LEARN]) if i == steps else ""))
                self._index[learned] = TextIndex(texts, [f"{p['doc']} {p['heading']}" for p in parts]), parts
            index, parts = self._index[learned]
        return _strong(index, parts, query, top_k, lambda p: sensitivity.LEVELS.index(p["level"]) <= sensitivity.LEVELS.index(max_level), least)

    def material(self, hits: list[dict], limit: int = 2) -> list[dict]:
        """What the model gets to read. A short manual is read as a whole: the list of symptoms shows whether it fits,
        the steps are the answer. Of a long one, the passages that were found and the steps are read."""
        out: list[dict] = []
        best: dict[int, float] = {}
        for h in hits:
            best[h["manual_id"]] = max(best.get(h["manual_id"], 0), h["score"])
        for mid, score in sorted(best.items(), key=lambda x: -x[1])[:limit]:
            if score < max(best.values()) * 0.6:
                continue
            m = self.manual(mid)
            head = {"manual_id": mid, "doc": m["title"], "level": m["level"]}
            if len(m["body"]) <= WHOLE:
                out.append({**head, "heading": "", "text": re.sub(r"(?m)^#{1,3}\s*(.+)$", r"\1:", m["body"])})
                continue
            passages = [{"heading": h["heading"], "text": h["text"]} for h in hits if h["manual_id"] == mid]
            steps = [p for p in split(m["body"]) if _STEPS.search(p["heading"]) and p not in passages]
            out += [{**head, **p} for p in (passages[:2] + steps[:2])[:3]]
        return out

    def similar(self, query: str, skip: int | None = None, top_k: int = 3) -> list[dict]:
        """Answers that the staff gave to similar questions before."""
        with self._lock:
            if self._past is None:
                with self._open() as db:
                    rows = [dict(r) for r in db.execute(self._SELECT + "WHERE t.answer!='' AND t.status IN ('answered','closed') AND t.urgent='' ORDER BY t.id DESC LIMIT 3000")]
                parts = [{"ticket_id": t["id"], "manual_id": None, "doc": f"#{t['id']}", "heading": t["text"], "text": t["answer"], "created": t["created"],
                          "staff": t["staff_name"], "level": sensitivity.classify(f"{t['text']}\n{t['answer']}", floor="internal")["level"]} for t in rows]
                self._past = TextIndex([f"{p['heading']}\n{p['text']}" for p in parts], [""] * len(parts)), parts
            index, parts = self._past
        return _strong(index, parts, query, top_k, lambda p: p["ticket_id"] != skip)


def shared(line: str, source: str) -> float:
    """Share of the content words of a line that the source has as well."""
    return (verify.support_en if words_en.is_english(line) else verify.support)(line, source)


def _strong(index: TextIndex, parts: list[dict], query: str, top_k: int, allowed, least: float = MIN_COVERAGE) -> list[dict]:
    hits = [dict(parts[h["index"]], score=h["score"], coverage=h["coverage"]) for h in index.search(query, top_k * 5) if allowed(parts[h["index"]])]
    best = hits[0]["score"] if hits else 0
    return [h for h in hits if h["coverage"] >= least and h["score"] >= best * 0.4][:top_k]


def _clean(title: str, body: str) -> tuple[str, str]:
    title, body = re.sub(r"\s+", " ", title).strip()[:120], body.replace("\r\n", "\n").strip()
    if not title or len(body) < 5:
        raise AIError("manual_empty")
    if len(body) > 200_000:
        raise AIError("doc_too_big", mb=0.2)
    return title, body


def parse_manual(text: str) -> tuple[str, str]:
    """"# title" + the rest. Without a heading, the first line is the title."""
    lines = text.strip().splitlines()
    title = re.sub(r"^#+\s*", "", lines[0]).strip() if lines else ""
    return title, "\n".join(lines[1:]).strip()
