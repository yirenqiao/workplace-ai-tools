"""The papers that were handed in: the files as they came, what was read from them, what people corrected, and what is known about suppliers.

Reading runs in one background thread, one paper after the other. What was read is never overwritten by a correction: both are kept,
so that it stays visible what the program got wrong. Everything lies in one folder on this PC.
"""
from __future__ import annotations

import datetime as dt
import difflib
import hashlib
import io
import json
import re
import shutil
import sqlite3
import threading
import traceback
from contextlib import closing
from pathlib import Path

from PIL import Image

from ai_core.errors import AIError
from ai_core.files import MAX_BYTES
from ai_core.paths import data_dir

from . import check, countries, fields, match, models, page
from .fields import bare
from .words import amounts, date_order, dates, number, pieces, tidy

SAMPLES = Path(__file__).resolve().parent / "sample_data"
KINDS = ("invoice", "credit", "delivery", "order", "receipt", "slip", "quote", "proforma", "statement", "unknown")
HEAD = ("issuer", "country", "reg_no", "number", "date", "due", "po", "recipient", "currency", "total")
CELLS = ("name", "qty", "unit", "price", "amount", "rate")
BANK = ("bank", "holder", "iban", "bic", "sort_code", "bsb", "routing", "number")
VERSION = 2          # 1 kept whole yen and read Japanese papers
_DB = """
CREATE TABLE IF NOT EXISTS papers (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, file TEXT NOT NULL, sha TEXT NOT NULL, pages TEXT NOT NULL DEFAULT '', added TEXT NOT NULL, sample INTEGER NOT NULL DEFAULT 0,
  state TEXT NOT NULL DEFAULT 'waiting', error TEXT NOT NULL DEFAULT '', result TEXT NOT NULL DEFAULT '', edits TEXT NOT NULL DEFAULT '{}', done TEXT NOT NULL DEFAULT '', seconds REAL NOT NULL DEFAULT 0,
  account TEXT NOT NULL DEFAULT '', vkey TEXT NOT NULL DEFAULT '', who TEXT NOT NULL DEFAULT '', number TEXT NOT NULL DEFAULT '', po TEXT NOT NULL DEFAULT '', day TEXT NOT NULL DEFAULT '', currency TEXT NOT NULL DEFAULT '', total INTEGER, bank TEXT NOT NULL DEFAULT '', kind TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS vendors (vkey TEXT PRIMARY KEY, name TEXT NOT NULL, reg_no TEXT NOT NULL DEFAULT '', hints TEXT NOT NULL DEFAULT '{}', account TEXT NOT NULL DEFAULT '', banks TEXT NOT NULL DEFAULT '[]', updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
"""


def now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def _role(o: dict, x: dict, po: str | None, supplier: str | None) -> str | None:
    """What a paper is for the comparison. Its title is not always read or understood: then the number of the order, the prices and the two names say it."""
    if o["kind"] in ("order", "delivery"):
        return o["kind"]
    priced = any((i["cells"].get(k) or {}).get("value") is not None for i in x["items"] for k in ("price", "amount"))
    if not x["items"] or o["kind"] in ("proforma", "quote"):
        return None
    to = (x["fields"].get("recipient") or {}).get("value")
    if po and match.same_number(o["number"], po) and not o["po"] and to and supplier and alike(to, supplier) > .8:
        return "order"
    return "delivery" if not priced and o["total"] is None and (o["kind"] == "unknown" or po and match.same_number(o["po"], po)) else None


def _same_items(a: dict, b: dict) -> bool:
    x, y = ([(bare((i["cells"].get("name") or {}).get("value")), (i["cells"].get("qty") or {}).get("value")) for i in r["items"]] for r in (a, b))
    return bool(x) and x == y


def alike(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, bare(a), bare(b)).ratio() if a and b else 0.


class _Reader:
    """The reading models are loaded when the first picture needs them. A PDF that carries its own letters is read without them."""
    def __init__(self, make):
        self._make, self._real = make, None

    def __getattr__(self, name):
        if self._real is None:
            if self._make is models.reader and not models.ready():
                raise AIError("reader_missing")
            self._real = self._make()
        return getattr(self._real, name)


class Tray:
    def __init__(self, folder: Path | None = None, reader=None):
        self.folder = folder or data_dir() / "invoicelantern"
        self.folder.mkdir(parents=True, exist_ok=True)
        self._lock, self._reader, self._later = threading.RLock(), _Reader(reader or models.reader), set()          # _later: papers that wait for the models
        self._wake, self._stop, self._thread = threading.Event(), threading.Event(), None
        self.progress: dict = {}
        with self._open() as db:
            old = db.execute("SELECT 1 FROM sqlite_master WHERE name='papers'").fetchone() is not None and db.execute("PRAGMA user_version").fetchone()[0] < VERSION
            if old:          # the files are kept and read again with the new rules; what was read from them with the old ones is of no use
                kept = [dict(x) for x in db.execute("SELECT name,file,sha,added,id FROM papers WHERE sample=0 AND pages IN ('','0')")]
                db.executescript("DROP TABLE papers; DROP TABLE vendors; DELETE FROM meta WHERE k='samples';")
            db.executescript(_DB)
            if old:
                db.executemany("INSERT INTO papers (name,file,sha,added,id) VALUES (:name,:file,:sha,:added,:id)", kept)
            db.execute(f"PRAGMA user_version={VERSION}")
            db.execute("UPDATE papers SET state='waiting' WHERE state='reading'")          # the program was closed in the middle
            db.commit()
            first = db.execute("SELECT 1 FROM meta WHERE k='samples'").fetchone() is None
        if first:
            self.load_samples()

    def _open(self):
        db = sqlite3.connect(self.folder / "invoicelantern.db", timeout=10)
        db.row_factory = sqlite3.Row
        return closing(db)

    # -- settings of its own --------------------------------------------------------------------------------
    def meta(self, key: str, value: str | None = None) -> str:
        with self._lock, self._open() as db:
            if value is not None:
                db.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (key, value))
                db.commit()
                return value
            r = db.execute("SELECT v FROM meta WHERE k=?", (key,)).fetchone()
        return r["v"] if r else ""

    def own(self) -> list[str]:
        """The names of the company that uses the program: papers that are addressed to somebody else are reported."""
        return [x for x in self.meta("own").split("\n") if x.strip()]

    def home(self) -> str:
        """The country of the own firm, "" as long as nobody has chosen one. It adds hints for papers from that country and the names of its tax rates in the exports."""
        return self.meta("home")

    # -- samples --------------------------------------------------------------------------------------------------
    def load_samples(self) -> None:
        self.remove_samples()
        about = json.loads((SAMPLES / "samples.json").read_text(encoding="utf-8"))
        for name in about["files"]:
            self.add(name, (SAMPLES / "files" / name).read_bytes(), sample=True)
        if not self.own():
            self.meta("own", about["company"])
        self.meta("samples", "1")

    def remove_samples(self) -> None:
        for r in self._rows("sample=1"):
            self.delete(r["id"])
        with self._lock, self._open() as db:
            db.execute("DELETE FROM vendors WHERE vkey NOT IN (SELECT vkey FROM papers)")
            db.commit()
        about = json.loads((SAMPLES / "samples.json").read_text(encoding="utf-8"))
        if self.own() == [about["company"]]:
            self.meta("own", "")

    # -- papers -----------------------------------------------------------------------------------------------------
    def _rows(self, where: str = "1", args: tuple = (), what: str = "*") -> list[dict]:
        with self._open() as db:
            return [dict(r) for r in db.execute(f"SELECT {what} FROM papers WHERE {where} ORDER BY id", args)]

    def row(self, pid: int) -> dict:
        found = self._rows("id=?", (pid,))
        if not found:
            raise AIError("paper_missing")
        return found[0]

    def place(self, pid: int) -> Path:
        return self.folder / "files" / str(int(pid))

    def add(self, name: str, raw: bytes, sample: bool = False) -> int:
        name = Path(name.replace("\\", "/")).name.strip() or "paper.pdf"
        suffix = Path(name).suffix.lower()
        if suffix not in (".pdf", *page.PICTURES):
            raise AIError("doc_type", types="PDF, JPEG, PNG, TIFF, WebP")
        if not raw:
            raise AIError("doc_empty")
        if len(raw) > MAX_BYTES:
            raise AIError("doc_too_big", mb=MAX_BYTES // 1024 ** 2)
        with self._lock, self._open() as db:
            pid = db.execute("INSERT INTO papers (name,file,sha,added,sample) VALUES (?,?,?,?,?)", (name, "source" + suffix, hashlib.sha256(raw).hexdigest(), now(), int(sample))).lastrowid
            folder = self.place(pid)
            shutil.rmtree(folder, ignore_errors=True)
            folder.mkdir(parents=True)
            (folder / ("source" + suffix)).write_bytes(raw)
            db.commit()
        self._wake.set()
        return pid

    def delete(self, pid: int) -> None:
        with self._lock, self._open() as db:
            db.execute("DELETE FROM papers WHERE id=?", (pid,))
            db.commit()
        shutil.rmtree(self.place(pid), ignore_errors=True)

    def source(self, pid: int) -> Path:
        return self.place(pid) / self.row(pid)["file"]

    # -- reading ------------------------------------------------------------------------------------------------------
    def start(self) -> None:
        if self._thread is None or not self._thread.is_alive():
            self._stop.clear()
            self._thread = threading.Thread(target=self._work, name="invoicelantern-reader", daemon=True)
            self._thread.start()

    def close(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=20)

    def _work(self) -> None:
        while not self._stop.is_set():
            if self._later and models.ready():
                self._later.clear()
            waiting = [r for r in self._rows("state='waiting'") if r["id"] not in self._later]
            if not waiting:
                self.progress = {}
                self._wake.wait(1.0)
                self._wake.clear()
                continue
            self.progress = {"id": waiting[0]["id"], "left": len(waiting), "page": 0, "pages": 0}
            self.read(waiting[0]["id"])

    def read(self, pid: int) -> None:
        r = next(iter(self._rows("id=?", (pid,))), None)
        if r is None:          # deleted a moment ago
            return
        self._set(pid, state="reading", error="")
        try:
            def step(n, of):
                self.progress = {**self.progress, "page": n, "pages": of}
            reader = self._reader
            pages = page.load(r["name"], self.source(pid).read_bytes(), reader, step)
            if r["pages"]:          # this paper is one part of a pile that was scanned into one file
                pages = [pages[int(n)] for n in r["pages"].split(",")]
                groups = [list(range(len(pages)))]
            else:
                groups = split(pages)
            self._keep(pid, [pages[n] for n in groups[0]], reader)
            if len(groups) > 1:
                self._set(pid, pages=",".join(map(str, groups[0])))
                for g in groups[1:]:
                    other = self._sibling(r, g)
                    self._keep(other, [pages[n] for n in g], reader)
        except AIError as exc:
            if exc.code == "reader_missing":
                self._later.add(pid)
                self._set(pid, state="waiting")
                return
            self._set(pid, state="error", error=json.dumps(exc.as_dict(), ensure_ascii=False))
        except Exception:          # one strange file must not stop the others
            traceback.print_exc()
            self._set(pid, state="error", error=json.dumps(AIError("doc_broken").as_dict(), ensure_ascii=False))

    def _sibling(self, r: dict, group: list[int]) -> int:
        with self._lock, self._open() as db:
            pid = db.execute("INSERT INTO papers (name,file,sha,pages,added,sample,state) VALUES (?,?,?,?,?,?,'reading')", (r["name"], r["file"], r["sha"], ",".join(map(str, group)), r["added"], r["sample"])).lastrowid
            db.commit()
        self.place(pid).mkdir(parents=True, exist_ok=True)
        shutil.copy(self.place(r["id"]) / r["file"], self.place(pid) / r["file"])
        return pid

    def _keep(self, pid: int, pages: list, reader) -> None:
        folder = self.place(pid)
        for n, p in enumerate(pages):
            p.image.save(folder / f"page-{n}.jpg", quality=86)
        paper = fields.extract(pages, page.peek(pages, reader) if reader else None)
        record = check.judge(paper, check.again(pages, reader) if reader else None, seals={n: p.seals or [] for n, p in enumerate(pages)}, home=self.home())
        for n, t in enumerate(record["taxes"]):
            t["n"] = n
        record["order"] = date_order(paper.pieces) or (countries.COUNTRIES[land].order if (land := (record["fields"].get("country") or {}).get("value")) in countries.COUNTRIES else "")
        record["mark"] = paper.pieces[0].mark if paper.pieces else "."
        record["pages"] = [{"w": p.image.width, "h": p.image.height, "turned": p.turned, "source": p.source} for p in pages]
        record["pieces"] = [{"page": p.page, "box": [round(x) for x in p.box], "text": p.text} for p in paper.pieces]
        self._vendor(record)
        self._set(pid, result=json.dumps(record, ensure_ascii=False), error="")
        self._index(pid)
        self._set(pid, state="read")          # last: from now on it is compared with the others

    def _set(self, pid: int, **values) -> None:
        with self._lock, self._open() as db:
            db.execute(f"UPDATE papers SET {','.join(k + '=?' for k in values)} WHERE id=?", (*values.values(), pid))
            db.commit()

    # -- what is known about a vendor --------------------------------------------------------------------------
    def vendors(self) -> list[dict]:
        with self._open() as db:
            return [{**dict(r), "hints": json.loads(r["hints"]), "banks": json.loads(r["banks"])} for r in db.execute("SELECT v.*, (SELECT COUNT(*) FROM papers p WHERE p.vkey=v.vkey) AS papers FROM vendors v ORDER BY name")]

    def forget(self, vkey: str) -> None:
        with self._lock, self._open() as db:
            db.execute("DELETE FROM vendors WHERE vkey=?", (vkey,))
            db.commit()

    def _known(self, reg: str | None, name: str | None) -> dict | None:
        all_ = self.vendors()
        found = next((v for v in all_ if reg and v["reg_no"] == reg), None)
        return found or next((v for v in all_ if name and alike(v["name"], name) > .9 and not (reg and v["reg_no"])), None)

    def _vendor(self, record: dict) -> None:
        """Fills in what was learned: the name that belongs to the number, and places that a person has shown before."""
        f = record["fields"]
        issuer = f.get("issuer")
        known = self._known(_vkey(f)[1] if (f.get("reg_no") or {}).get("ok") else None, (issuer or {}).get("value"))
        if not known:
            return
        if issuer is None:
            issuer = f["issuer"] = {"value": None, "ok": False, "why": []}
        near = alike(issuer.get("value") or "", known["name"])
        if near > .6 or issuer.get("value") is None or "under_seal" in issuer["why"]:
            if bare(issuer.get("value")) != bare(known["name"]):
                issuer["read"] = issuer.get("value")
            issuer.update(value=known["name"], ok=True, why=[], proof=["known_vendor"])
        for name, hint in known["hints"].items():
            cell = f.get(name)
            if cell and cell.get("ok"):
                continue
            value = _by_hint(record, hint, name)
            if value:
                f[name] = {**value, "ok": True, "why": [], "proof": ["shown_before"], "others": []}

    def _learn(self, r: dict, record: dict) -> None:
        """Called when a person has finished a paper: from now on its bank account is the known one."""
        f = record["fields"]
        name = (f.get("issuer") or {}).get("value")
        if not name or record["type"]["value"] == "order":          # an order carries the own name
            return
        key, reg = _vkey(f)
        old = self._known(reg, name)
        if old and not reg and old["reg_no"]:          # a delivery note without the tax number does not make it unknown
            key, reg = old["vkey"], old["reg_no"]
        hints, banks = dict(old["hints"]) if old else {}, list(old["banks"]) if old else []
        for bank in _all_accounts(record):
            banks = [b for b in banks if b["key"] != bank] + [{"key": bank, "date": (f.get("date") or {}).get("value") or "", "said": (record.get("bank_ok") or {}).get("value") or ""}]
        raw = json.loads(r["result"])
        for k, e in json.loads(r["edits"]).items():
            if k in HEAD and k != "issuer" and e.get("box"):
                hint = _hint(raw["pieces"], e, raw["pages"])
                if hint:
                    hints[k] = hint
        with self._lock, self._open() as db:
            if old and old["vkey"] != key:
                db.execute("DELETE FROM vendors WHERE vkey=?", (old["vkey"],))
            db.execute("INSERT OR REPLACE INTO vendors VALUES (?,?,?,?,?,?,?)", (key, name, reg, json.dumps(hints, ensure_ascii=False), r["account"] or (old or {}).get("account", ""), json.dumps(banks, ensure_ascii=False), now()))
            db.commit()

    # -- what people see ------------------------------------------------------------------------------------------------
    def record(self, r: dict) -> dict | None:
        """What was read, with the corrections of people on top, and everything counted again."""
        if not r["result"]:
            return None
        rec, edits = json.loads(r["result"]), json.loads(r["edits"])
        for key, e in edits.items():
            _apply(rec, key, e)
        rec["items"] = [i for i in rec["items"] if not i.get("gone")]
        if edits:
            check.recheck(rec, self.home())
        self._compare(r, rec)
        return rec

    def _compare(self, r: dict, rec: dict) -> None:
        """Against the other papers of the same supplier, the order and the delivery notes, and the name of the own company."""
        f, kind = rec["fields"], rec["type"]["value"]
        number_, day, total, po, name = ((f.get(k) or {}).get("value") for k in ("number", "date", "total", "po", "issuer"))
        # by the number or by the name: a forged invoice may leave the tax number out
        others = self._rows("(vkey<>'' AND vkey=? OR who<>'' AND who=?) AND id<>?", (r["vkey"], r["who"], r["id"]), "id,name,kind,number,total,day,bank")          # not what was read: that is much
        for o in others:
            same = o["kind"] == kind and (match.same_number(o["number"], number_) and (o["total"] == total or o["day"] == day) or not (number_ and o["number"]) and total is not None and o["day"] == (day or "") and o["total"] == total)
            if same:
                rec["findings"].append({"code": "twice", "level": "bad", "field": None, "params": {"paper": o["id"], "name": o["name"]}})
                break
        if kind != "order":          # an order is our own paper
            self._compare_account(r, rec, others)
        if kind == "invoice":
            self._compare_order(r, rec, po, name, day)
        own, to = self.own(), f.get("recipient")
        if own and to and to.get("value") and kind != "order":
            near = max(alike(x, to["value"]) for x in own)
            if near > .8 or any(bare(to["value"]) in bare(x) for x in own if len(bare(to["value"])) > 5):
                to.update(ok=True, why=[])
            elif kind not in ("receipt", "slip") and to.get("ok"):
                rec["findings"].append({"code": "other_company", "level": "warn", "field": "recipient", "params": {"name": to["value"]}})

    def _compare_order(self, r: dict, rec: dict, po: str | None, name: str | None, day: str | None) -> None:
        """The order and the delivery notes of this invoice: by the number of the order, wherever it stands and however it is written, otherwise by the same goods of the same supplier.
        rec["match"] says in every case what was found: silence must not be taken for "it fits"."""
        rows = self._rows("kind NOT IN ('statement','credit') AND state='read' AND id<>?", (r["id"],))
        plain, role = {}, {}
        for o in rows:
            x = self._plain(o)
            kind = _role(o, x, po, name)
            if kind:
                plain[o["id"]], role[o["id"]] = x, kind
        rows = [o for o in rows if o["id"] in role]
        if not rows and not po:
            return
        texts = [p["text"] for p in rec.get("pieces", [])]

        def said(o):
            return o["number"] if o["kind"] == "order" or role[o["id"]] == "order" and not o["po"] else o["po"]

        def supplier(o) -> float:          # on an order the supplier is the one that it is sent to, but sometimes the two are mixed up
            who = [(plain[o["id"]]["fields"].get(k) or {}).get("value") for k in ("issuer", "recipient")]
            return max((alike(w, name) for w in who if w), default=.7) if name else .7

        def goods(o) -> bool:
            return match.together(rec, plain[o["id"]])

        def link(o) -> dict:
            return {"id": o["id"], "name": o["number"] or o["name"]}
        orders = [o for o in rows if role[o["id"]] == "order"]
        # the number of the order: as it was read, anywhere in the text of the invoice, or with an O that was taken for a 0
        by_number = [o for o in orders if match.same_number(said(o), po)] or [o for o in orders if supplier(o) > .6 and match.mentions(texts, said(o))] or [o for o in orders if match.near_number(said(o), po) and (supplier(o) > .6 or goods(o))]
        by_number += [o for o in orders if not by_number and po and not said(o) and match.mentions([p["text"] for p in plain[o["id"]].get("pieces", [])], po)]
        found = [o for o in by_number if supplier(o) > .6 or goods(o)]
        other = [o["id"] for o in by_number if o not in found]          # the same number, but another supplier: shown, not compared
        by_goods = False
        near = [o for o in rows if not (day and o["day"]) or abs((dt.date.fromisoformat(day) - dt.date.fromisoformat(o["day"])).days) < 120]
        taken = [x["po"] for x in self._rows("kind='invoice' AND id<>?", (r["id"],), "po")]
        numbers = [n for n in (po, *(said(o) for o in found)) if n]

        def free(o) -> bool:          # one that names another order is no candidate
            return not any(match.same_number(said(o), n) for n in taken) and not (numbers and said(o) and difflib.SequenceMatcher(None, said(o), numbers[0]).ratio() < .8 and found)
        if not found:
            same = [o for o in near if role[o["id"]] == "order" and free(o) and supplier(o) > .6 and goods(o)]
            if len(same) == 1:          # with two orders that would fit nobody can say which one it is
                found, by_goods = same, True
                numbers = [n for n in (po, said(same[0])) if n]
        order = max(found, key=lambda o: (o["day"], o["id"]), default=None)
        notes = [o for o in rows if role[o["id"]] == "delivery" and (any(match.same_number(o["po"], n) for n in numbers) or any(match.mentions([p["text"] for p in plain[o["id"]].get("pieces", [])], n) for n in numbers) or match.mentions(texts, o["number"]) or any(match.near_number(o["po"], n) for n in numbers)) and (supplier(o) > .6 or goods(o))]
        if not notes:
            notes = [o for o in near if role[o["id"]] == "delivery" and free(o) and supplier(o) > .6 and goods(o)]
            by_goods = by_goods or bool(notes)
        elif rec["items"]:          # one of several deliveries may lack the number: it counts if its goods are on the invoice and too few of them have come so far
            for o in sorted((o for o in near if role[o["id"]] == "delivery" and o not in notes and not said(o) and supplier(o) > .6 and o["day"] <= (day or "9999")), key=lambda o: o["day"]):
                if match.completes(rec, [plain[x["id"]] for x in notes], plain[o["id"]]):
                    notes.append(o)
                    by_goods = True
        unique: list[dict] = []
        for o in notes:          # the same delivery note, scanned twice, is one delivery
            if not any(o["number"] and match.same_number(o["number"], x["number"]) or not (o["number"] and x["number"]) and o["day"] == x["day"] and _same_items(plain[o["id"]], plain[x["id"]]) for x in unique):
                unique.append(o)
        out = {"rows": [], "order": order["id"] if order else None, "notes": [o["id"] for o in unique], "by_goods": by_goods, "po": po, "state": None,
               "other": [link(o) for o in by_number if o["id"] in other][:4], "near": [link(o) for o in orders if o["id"] not in other and supplier(o) > .6 and o in near and free(o)][:4] if not order else [],
               "left": [link(o) for o in rows if role[o["id"]] == "delivery" and o not in notes and supplier(o) > .6 and o in near and free(o)][:4],          # shown, so that nobody takes "not found" for "not there"
               "unread": len(self._rows("state<>'read' AND id<>?", (r["id"],), "id"))}
        if order or unique:
            got = match.compare(rec, plain[order["id"]] if order else None, [plain[o["id"]] for o in unique])
            out.update(rows=got["rows"], state=got["state"])
            rec["findings"] += got["findings"]
        rec["match"] = out

    def _compare_account(self, r: dict, rec: dict, others: list[dict]) -> None:
        """Is it the account of last time? The answer stands in rec["account"], also when there is nothing to compare: nobody may take silence for a yes."""
        day, bank = (rec["fields"].get("date") or {}).get("value"), _bank_key(rec)
        known = [{"key": b["key"], "date": b["date"], "paper": None} for v in self.vendors() if r["vkey"] and v["vkey"] == r["vkey"] or r["who"] and fields.firm_key(v["name"]) == r["who"] for b in v["banks"]]
        here = [{"key": o["bank"], "date": o["day"], "paper": o["id"]} for o in others if o["bank"] and o["kind"] != "order"]
        if not bank:
            if (known or here) and rec["type"]["value"] in ("invoice", "proforma", "statement", "unknown"):
                last = max(known or here, key=lambda b: (b["date"], b["paper"] or 0))
                rec["account"] = "unread"
                rec["findings"].insert(0, {"code": "bank_unread", "level": "warn", "field": "bank", "params": {"paper": last["paper"], "date": last["date"], "old": last["key"][-4:]}})
            return
        # Known is an account only when a person has finished a paper with it. As long as there is none, the paper that came first and the one with the earliest date
        # are what the others are compared with: two forged invoices with the same account must not confirm each other, and an old date must not help.
        here.append({"key": bank, "date": day or "9999", "paper": r["id"]})
        first = known or [min(here, key=lambda b: b["paper"]), min(here, key=lambda b: (b["date"], b["paper"]))]
        if not known and all(b["paper"] == r["id"] for b in first):
            rec["account"] = "first"
            return
        new = next((a for a in _all_accounts(rec) if not any(_same_account(b["key"], a) for b in (known if known else first[:1]))), "")          # one new account on the paper is enough, whichever was read first
        other = [b for b in first if not _same_account(b["key"], new or bank)] if new or not known else []
        if other:
            last, ok = max(other, key=lambda b: (b["date"], b["paper"] or 0)), rec.get("bank_ok") or {}
            said = ok.get("value") if ok.get("key") == bank else None          # confirmed was this account, not one that was typed in afterwards
            old, now_ = _tails(last["key"], new or bank)
            rec["account"] = "confirmed" if said else "changed"
            rec["findings"].insert(0, {"code": "bank_confirmed" if said else "bank_changed", "level": "ok" if said else "bad", "field": "bank", "params": {"paper": last["paper"], "date": last["date"], "old": old, "new": now_, **({"said": said} if said else {})}})
        elif len(here) > 1 or known:
            last = max((b for b in known or here[:-1] if _same_account(b["key"], bank)), key=lambda b: (not _half(b["key"], bank), b["date"], b["paper"] or 0), default=None)
            rec["account"], rec["account_date"] = "same" if last else "first", last and last["date"]
            if last and _half(last["key"], bank):          # at another bank the same number is another account
                rec["account"] = "unread"
                rec["findings"].insert(0, {"code": "bank_unread", "level": "warn", "field": "bank", "params": {"paper": last["paper"], "date": last["date"], "old": last["key"][-4:]}})
        else:
            rec["account"] = "first"

    def _plain(self, r: dict) -> dict:
        """What was read with the corrections, without looking at other papers."""
        rec = json.loads(r["result"])
        for key, e in json.loads(r["edits"]).items():
            _apply(rec, key, e)
        rec["items"] = [i for i in rec["items"] if not i.get("gone")]
        return rec

    def _index(self, pid: int) -> None:
        rec = self._plain(self.row(pid))
        f = {k: (c or {}).get("value") for k, c in rec["fields"].items()}
        vkey, reg = _vkey(rec["fields"])
        self._set(pid, vkey=vkey, who=self._who(pid, fields.firm_key(f.get("issuer")), vkey, reg), number=str(f.get("number") or ""), po=str(f.get("po") or ""), day=f.get("date") or "", currency=f.get("currency") or "", total=f.get("total"), bank=_bank_key(rec), kind=rec["type"]["value"])

    def _who(self, pid: int, who: str, vkey: str, reg: str) -> str:
        """The name of the supplier as it is written on the papers before. One letter that was read wrong, or a name without its second half, must not make a new supplier:
        its account would be compared with nothing. Two firms with a tax number of their own stay two."""
        if len(who) < 5:
            return who
        with self._open() as db:
            known = {(x["who"], x["reg"]) for x in db.execute("SELECT DISTINCT who, CASE WHEN vkey GLOB '*[0-9][0-9][0-9][0-9][0-9]*' THEN vkey ELSE '' END AS reg FROM papers WHERE who<>'' AND kind<>'order' AND id<>?", (pid,))}
        known |= {(fields.firm_key(v["name"]), v["reg_no"]) for v in self.vendors()}
        if any(w == who or reg and n == reg for w, n in known):
            return next((w for w, n in sorted(known) if reg and n == reg), who)
        def near(w):
            return 1. if min(len(w), len(who)) > 7 and (w.startswith(who) or who.startswith(w)) else difflib.SequenceMatcher(None, w, who).ratio()
        best = max(((near(w), w) for w, n in known if not (reg and n)), default=(0, ""))
        return best[1] if best[0] > .86 else who

    def looks(self, rec: dict) -> list[dict]:
        """The places that a person has to look at, in the order of the paper."""
        out = []

        def add(key, c, kind, **more):
            if c and not c.get("ok"):
                options = [o["value"] for o in c.get("others", [])] if {"day_or_month", "which_dollar"} & set(c.get("why", [])) else []
                out.append({"key": key, "kind": kind, "why": c.get("why", []), "value": c.get("value"), "page": c.get("page"), "box": c.get("box"), "read": c.get("read"), "options": options, **more})
        add("type", rec["type"], "type")
        for k in HEAD:
            add(k, rec["fields"].get(k), k)
        for t in rec["taxes"]:
            if not t["ok"]:
                cells = [c for c in (t["base"], t["tax"]) if c and c.get("box")]
                same = [c for c in cells if c["page"] == cells[0]["page"]]
                box = [min(c["box"][0] for c in same), min(c["box"][1] for c in same), max(c["box"][2] for c in same), max(c["box"][3] for c in same)] if same else None
                out.append({"key": f"tax.{t['n']}", "kind": "tax", "name": t["name"], "rate": t["rate"], "why": t["why"], "value": {"base": (t["base"] or {}).get("value"), "tax": (t["tax"] or {}).get("value")}, "read": {k: t[k]["read"] for k in ("base", "tax") if t[k] and "read" in t[k]}, "page": same[0]["page"] if same else None, "box": box, "options": []})
        for n, i in enumerate(rec["items"]):
            if not i["ok"]:
                out.append({"key": f"item.{i.get('n', n)}", "kind": "item", "why": i["why"], "value": {k: (i["cells"].get(k) or {}).get("value") for k in CELLS}, "page": i["page"], "box": i["box"], "options": []})
        for k in ("iban", "sort_code", "bsb", "routing", "number"):
            add(f"bank.{k}", rec["bank"].get(k), f"bank.{k}")
        return out

    def summary(self, r: dict) -> dict:
        rec = self.record(r)
        out = {k: r[k] for k in ("id", "name", "state", "added", "done", "account")} | {"sample": bool(r["sample"]), "seconds": round(r["seconds"]), "error": json.loads(r["error"]) if r["error"] else None, "part": bool(r["pages"])}
        if rec:
            f = rec["fields"]
            out |= {"type": rec["type"]["value"], "issuer": (f.get("issuer") or {}).get("value"), "date": (f.get("date") or {}).get("value"), "due": (f.get("due") or {}).get("value"), "total": (f.get("total") or {}).get("value"), "currency": (f.get("currency") or {}).get("value"),
                    "looks": len(self.looks(rec)) if not r["done"] else 0, "findings": rec["findings"], "items": len(rec["items"]), "fields": sum(1 for c in f.values() if c.get("value") is not None) + 2 * len(rec["taxes"]) + len(rec["items"]), "source": rec["source"]}
        return out

    def all(self) -> list[dict]:
        return [self.summary(r) for r in self._rows()]

    # -- corrections ------------------------------------------------------------------------------------------------------
    def change(self, pid: int, values: dict, right: list[str], account: str | None = None, seconds: float = 0) -> dict:
        """values: {key: {"value", "page"?, "box"?}} what a person typed or pointed at. right: keys that are right as they are."""
        with self._lock:
            r = self.row(pid)
            if not r["result"]:
                raise AIError("paper_not_read")
            if r["done"]:          # finished figures may have been handed on already
                raise AIError("paper_done")
            edits = json.loads(r["edits"])
            rec = self.record(r)
            for key, e in values.items():
                edits[key] = {**_checked(key, e), "at": now()}
            if "bank_ok" in values:          # it belongs to the account that is there now
                now_ = json.loads(r["result"])
                for key, e in edits.items():
                    _apply(now_, key, e)
                edits["bank_ok"]["key"] = _bank_key(now_)
            for key in right:
                _known_key(key)
                have = next((x for x in self.looks(rec) if x["key"] == key), None)
                if have is not None and not have.get("options"):          # with two possible days "right as it is" says nothing
                    edits.setdefault(key, {"value": have["value"], "same": True, "at": now()})
            more = {"edits": json.dumps(edits, ensure_ascii=False), "seconds": r["seconds"] + max(0., min(float(seconds), 1800.))}
            if account is not None:
                more["account"] = account.strip()[:40]
            self._set(pid, **more)
            self._index(pid)
        return self.row(pid)

    def finish(self, pid: int, seconds: float = 0) -> dict:
        with self._lock:
            r = self.row(pid)
            rec = self.record(r)
            if rec is None:
                raise AIError("paper_not_read")
            if r["done"]:
                return r
            open_ = self.looks(rec)
            if open_:
                raise AIError("still_open", n=len(open_))
            if any(x["code"] == "bank_changed" for x in rec["findings"]):          # the one mistake that cannot be put right afterwards
                raise AIError("bank_open")
            self._set(pid, done=now(), seconds=r["seconds"] + max(0., min(float(seconds), 1800.)))
            self._learn(r, rec)
        return self.row(pid)

    def reopen(self, pid: int) -> dict:
        self.row(pid)
        self._set(pid, done="")
        return self.row(pid)

    # -- pictures --------------------------------------------------------------------------------------------------------------
    def picture(self, pid: int, n: int) -> Path:
        path = self.place(pid) / f"page-{int(n)}.jpg"
        self.row(pid)
        if not path.exists():
            raise AIError("paper_missing")
        return path

    def crop(self, pid: int, n: int, box: list[float], around: float = 1.) -> bytes:
        img = Image.open(self.picture(pid, n)).convert("RGB")
        x0, y0, x1, y1 = box
        h = max(24., y1 - y0)
        area = (max(0, int(x0 - 3.5 * h * around)), max(0, int(y0 - .9 * h * around)), min(img.width, int(x1 + 2.5 * h * around)), min(img.height, int(y1 + .9 * h * around)))
        if area[2] - area[0] < 4 or area[3] - area[1] < 4:
            raise AIError("bad_input", field="box")
        out = io.BytesIO()
        img.crop(area).save(out, "JPEG", quality=88)
        return out.getvalue()


# ---------------------------------------------------------------- piles
def split(pages: list) -> list[list[int]]:
    """A pile of papers that the scanner has put into one PDF: a new paper starts where a page has its own title and another number."""
    if len(pages) < 2:
        return [list(range(len(pages)))]
    groups, last = [], None
    for n, p in enumerate(pages):
        paper = fields.extract([p])
        number, issuer = (paper.fields[k].value if k in paper.fields else None for k in ("number", "issuer"))
        titled = paper.kind.score > 1 and ("total" in paper.fields or number and issuer and "date" in paper.fields)          # a delivery note has no total
        text = " ".join(x.plain for x in paper.pieces[:12] + paper.pieces[-6:])
        later = re.search(r"page ?([2-9]|\d\d) ?(?:of|/) ?(\d{1,2})\b", text, re.I)
        if not groups or titled and not (later and int(later[1]) <= int(later[2])) and (number and number != last[0] or not number and bare(issuer) != bare(last[1])):
            groups.append([n])
            last = (number, issuer)
        else:
            groups[-1].append(n)
    return groups


# ---------------------------------------------------------------- corrections
def _known_key(key: str) -> None:
    if not re.fullmatch(r"type|bank_ok|" + "|".join(HEAD) + r"|(?:tax|item)\.\d{1,3}|bank\.(?:" + "|".join(BANK) + ")", key):
        raise AIError("bad_input", field=key[:40])


def _number(v, key, whole: bool = False):
    """whole: cents. The page turns 1,234.56 into 123456 before it sends it."""
    try:
        n = float(str(v).replace(",", "").strip())
    except ValueError as exc:
        raise AIError("bad_input", field=key) from exc
    if abs(n) > 1e12 or n != n or whole and n != int(n):
        raise AIError("bad_input", field=key)
    return int(n) if n == int(n) else n


def _rate(v, key):
    if v in ("", None):
        return None
    n = "exempt" if v == "exempt" else _number(str(v).rstrip("% "), key)
    if n != "exempt" and not 0 <= n < 100:
        raise AIError("bad_input", field=key)
    return n


def _checked(key: str, e: dict) -> dict:
    """The value of a correction in the form that the program counts with, or an error."""
    _known_key(key)
    v, out = e.get("value"), {}
    if v in ("", None) and not key.startswith(("tax.", "item.")):
        out["value"] = None
    elif key == "type":
        if v not in KINDS:
            raise AIError("bad_input", field=key)
        out["value"] = v
    elif key == "total":
        out["value"] = _number(v, key, True)
    elif key in ("date", "due"):
        try:
            out["value"] = dt.date.fromisoformat(str(v)).isoformat()
        except ValueError as exc:
            raise AIError("bad_input", field=key) from exc
    elif key in ("currency", "country"):
        out["value"] = str(v).strip().upper()
        if out["value"] not in (countries.CURRENCIES if key == "currency" else countries.COUNTRIES):
            raise AIError("bad_input", field=key)
    elif key in ("reg_no", "bank.iban", "bank.bic", "bank.bsb", "bank.routing", "bank.number"):
        out["value"] = countries.tidy(v)[:34]
    elif key.startswith("tax."):
        out["value"] = None if v is None else {"name": str(v.get("name") or "Tax").strip()[:20], "rate": _rate(v.get("rate"), key), **{k: None if v.get(k) in ("", None) else _number(v[k], key, True) for k in ("base", "tax")}}
    elif key.startswith("item."):
        if v is None:
            out["value"] = None
        else:
            out["value"] = {k: (str(v[k]).strip()[:200] if k in ("name", "unit") else _rate(v[k], key) if k == "rate" else _number(v[k], key, k == "amount")) for k in CELLS if v.get(k) not in ("", None)}
    else:
        out["value"] = str(v).strip()[:160]
    if e.get("box") is not None:
        box = [float(x) for x in e["box"]][:4]
        if len(box) != 4:
            raise AIError("bad_input", field="box")
        out |= {"page": int(e.get("page") or 0), "box": box}
    return out


def _apply(rec: dict, key: str, e: dict) -> None:
    def set_(old):
        c = {"value": e["value"], "ok": True, "why": [], "by": "person"} | {k: e[k] for k in ("page", "box") if k in e}
        for k in ("page", "box"):
            if k not in c and old and old.get(k) is not None:
                c[k] = old[k]
        if not e.get("same"):
            c["was"] = (old or {}).get("value")
        return c
    if key == "type":
        rec["type"] = set_(rec["type"])
    elif key == "bank_ok":          # who confirmed the new account, and when
        rec["bank_ok"] = {"value": e["value"], "at": e.get("at"), "key": e.get("key")}
    elif key in HEAD:
        rec["fields"][key] = set_(rec["fields"].get(key))
    elif key.startswith("bank."):
        rec["bank"][key[5:]] = set_(rec["bank"].get(key[5:]))
    elif key.startswith("tax."):
        n = int(key[4:])
        old = next((t for t in rec["taxes"] if t["n"] == n), None)
        if e["value"] is None:
            rec["taxes"] = [t for t in rec["taxes"] if t["n"] != n]
            return
        if old is None:
            old = {"n": n, "inclusive": False, "base": None, "tax": None}
            rec["taxes"].append(old)
        old |= {k: e["value"].get(k) for k in ("name", "rate") if not e.get("same")}          # "right as it is" only says something about the amounts
        for k in ("base", "tax"):
            v = e["value"].get(k)
            if v != (old[k] or {}).get("value"):
                old[k] = {**(old[k] or {}), "value": v, "by": "person"}
        old.update(ok=True, why=[], by="person")
    elif key.startswith("item."):
        n = int(key[5:])
        for i, item in enumerate(rec["items"]):
            item.setdefault("n", i)
        old = next((i for i in rec["items"] if i["n"] == n), None)
        if e["value"] is None:
            if old:
                old["gone"] = True
            return
        if old is None:
            last = rec["items"][-1] if rec["items"] else {"page": 0, "box": [0, 0, 0, 0]}
            old = {"n": n, "cells": {}, "page": last["page"], "box": last["box"]}
            rec["items"].append(old)
        for k in CELLS:
            if k in e["value"]:
                if (old["cells"].get(k) or {}).get("value") != e["value"][k]:
                    old["cells"][k] = {**(old["cells"].get(k) or {}), "value": e["value"][k], "by": "person"}
            elif not e.get("same"):
                old["cells"].pop(k, None)
        old.update(ok=True, why=[], by="person")


def _vkey(f: dict) -> tuple[str, str]:
    """(what a supplier is known by, its tax number if the check digits are right or at least the form fits). Names change more often than numbers."""
    reg, land = (f.get("reg_no") or {}).get("value") or "", (f.get("country") or {}).get("value")
    reg = countries.split(reg)[1] if countries.judge_number(reg, land) in ("right", "form") else ""
    return reg or bare((f.get("issuer") or {}).get("value")), reg


def _bank_key(rec: dict) -> str:
    """The account that the money goes to, whoever it is said to belong to."""
    b = {k: (c or {}).get("value") for k, c in rec["bank"].items()}
    return fields.account_key(b.get("iban"), b.get("sort_code") or b.get("bsb") or b.get("routing"), b.get("number"))


def _all_accounts(rec: dict) -> list[str]:
    """The account of the paper and every other one that is printed on it. What a person has typed counts more than what was read."""
    typed = any((c or {}).get("by") == "person" and "was" in c for c in rec["bank"].values())
    return list(dict.fromkeys(x for x in (_bank_key(rec), *(() if typed else rec.get("accounts", ()))) if x))


def _same_account(a: str, b: str) -> bool:
    """An IBAN is compared with an IBAN and a number with a number. If both papers have both, both have to be the same."""
    same = []
    for x in a.split("+"):
        for y in b.split("+"):
            if ("|" in x) == ("|" in y):
                same.append(x == y or _half(x, y))
    return bool(same) and all(same)


def _half(a: str, b: str) -> bool:
    """The same number, but on one of the papers the code of the bank is missing: probably the same account."""
    return a != b and "|" in a and "|" in b and (a[0] == "|" or b[0] == "|") and a.split("|")[1] == b.split("|")[1]


def _tails(old: str, new: str) -> tuple[str, str]:
    """The last figures of both accounts. If only the bank is another one, its code."""
    a, b = (x.split("+")[-1] for x in (old, new))
    if "|" in a and "|" in b and a.split("|")[1] == b.split("|")[1]:
        return a.split("|")[0], b.split("|")[0]
    return a[-4:], b[-4:]


# ---------------------------------------------------------------- places that a person has shown
def _hint(ps: list[dict], e: dict, sizes: list[dict]) -> dict | None:
    """Remembers where a value stands: behind or below which word, and where on the page."""
    x0, y0, x1, y1 = e["box"]
    h, n = max(1., y1 - y0), e["page"]
    if n >= len(sizes):
        return None
    out = {"x": x0 / sizes[n]["w"], "y": y0 / sizes[n]["h"], "page": n}
    left = [p for p in ps if p["page"] == n and abs((p["box"][1] + p["box"][3]) / 2 - (y0 + y1) / 2) < .6 * h and p["box"][2] <= x0 + .2 * h and re.search(r"[^\W\d]", p["text"])]
    up = [p for p in ps if p["page"] == n and 0 < (y0 + y1) / 2 - (p["box"][1] + p["box"][3]) / 2 < 2.6 * h and min(p["box"][2], x1) - max(p["box"][0], x0) > 0 and re.search(r"[^\W\d]", p["text"])]
    if left:
        out |= {"label": max(left, key=lambda p: p["box"][2])["text"], "how": "right"}
    elif up:
        out |= {"label": max(up, key=lambda p: p["box"][3])["text"], "how": "below"}
    return out


def read_value(kind: str, text: str, order: str = "", mark: str = "."):
    """What a piece of text means for a field, for a person who points at it. A day that can be read in two ways comes back as a list of both."""
    from .ocr import Char
    from .words import Piece
    p = Piece(0, (0, 0, 100 * max(1, len(text)), 100), [Char(c, 1., [], (i + .5) / max(1, len(text))) for i, c in enumerate(text)], "text", mark=mark)
    if kind in ("total", "base", "tax", "amount", "price"):
        got = amounts(p)
        got = [a for a in got if a.money] or got
        return got[-1].value if got else None
    if kind == "qty":
        m = re.search(r"\d[\d.,]*", p.plain)
        got = number(m[0].rstrip(".,"), mark) if m else None
        return tidy(got[0]) if got else None
    if kind in ("date", "due"):
        got = dates(p, order, dt.date.today())
        return None if not got else [got[0].value.isoformat(), got[0].other.isoformat()] if got[0].other else got[0].value.isoformat()
    if kind == "reg_no":
        got = fields._tax_numbers([p]) or fields._tax_numbers([Piece(0, p.box, [Char(c, 1., [], 0.) for c in f"VAT No {text}"], "text")])
        return got[0].value if got else None
    if kind == "currency":
        got = fields._currency([p], None)
        return got.value if got else None
    if kind in ("number", "po"):
        got = fields._read_number(p)
        return got[-1][0] if got else None
    if kind.startswith("bank."):
        got = {"iban": fields._IBAN.search(p.plain), "sort_code": re.search(r"\d{2}[- ]?\d{2}[- ]?\d{2}", p.plain), "bsb": re.search(r"\d{3}[- ]?\d{3}", p.plain), "routing": re.search(r"\d{9}", p.plain), "number": re.search(r"\d[\d -]{4,16}\d", p.plain), "bic": re.search(r"\b[A-Z]{6}[A-Z\d]{2}(?:[A-Z\d]{3})?\b", p.plain)}
        return (countries.tidy(got[kind[5:]][0]) if got[kind[5:]] else None) if kind[5:] in got else fields.clean_name(text) or None
    if kind in ("issuer", "recipient"):
        return fields.clean_name(text) or None
    return text.strip() or None


def _by_hint(record: dict, hint: dict, kind: str) -> dict | None:
    n, ps, sizes = hint.get("page", 0), record["pieces"], record["pages"]
    if n >= len(sizes):
        return None
    here = [p for p in ps if p["page"] == n]
    if hint.get("label"):
        for lab in sorted((p for p in here if alike(p["text"], hint["label"]) > .85), key=lambda p: abs(p["box"][1] / sizes[n]["h"] - hint["y"])):
            x0, y0, x1, y1 = lab["box"]
            h = max(1, y1 - y0)
            if hint["how"] == "right":
                near = sorted((p for p in here if p is not lab and abs((p["box"][1] + p["box"][3]) / 2 - (y0 + y1) / 2) < .7 * h and p["box"][0] >= x1 - .3 * h), key=lambda p: p["box"][0])
            else:
                near = sorted((p for p in here if p is not lab and 0 < p["box"][1] - y0 < 3 * h and min(p["box"][2], x1) - max(p["box"][0], x0) > -h), key=lambda p: p["box"][1])
            for p in near[:2]:
                v = read_value(kind, p["text"], record["order"], record["mark"])
                if v is not None and not isinstance(v, list):
                    return {"value": v, "page": n, "box": p["box"], "text": p["text"]}
        return None
    for p in sorted(here, key=lambda p: abs(p["box"][0] / sizes[n]["w"] - hint["x"]) + abs(p["box"][1] / sizes[n]["h"] - hint["y"]))[:1]:
        if abs(p["box"][0] / sizes[n]["w"] - hint["x"]) + abs(p["box"][1] / sizes[n]["h"] - hint["y"]) < .035:
            v = read_value(kind, p["text"], record["order"], record["mark"])
            if v is not None and not isinstance(v, list):
                return {"value": v, "page": n, "box": p["box"], "text": p["text"]}
    return None


__all__ = ["Tray", "split", "read_value", "bare", "alike", "pieces"]
