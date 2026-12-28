"""The papers that were handed in: the files as they came, what was read from them, and what people corrected.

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
import unicodedata
from contextlib import closing
from pathlib import Path

from PIL import Image

from ai_core.errors import AIError
from ai_core.files import MAX_BYTES
from ai_core.paths import data_dir

from . import check, fields, models, page
from .words import dates, good_number, pieces

SAMPLES = Path(__file__).resolve().parent / "sample_data"
KINDS = ("請求書", "納品書", "注文書", "領収書", "レシート", "見積書", "不明")
HEAD = ("issuer", "reg_no", "number", "date", "due", "recipient", "total")
CELLS = ("name", "qty", "unit", "price", "amount", "rate")
_DB = """
CREATE TABLE IF NOT EXISTS papers (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, file TEXT NOT NULL, sha TEXT NOT NULL, pages TEXT NOT NULL DEFAULT '', added TEXT NOT NULL, sample INTEGER NOT NULL DEFAULT 0,
  state TEXT NOT NULL DEFAULT 'waiting', error TEXT NOT NULL DEFAULT '', result TEXT NOT NULL DEFAULT '', edits TEXT NOT NULL DEFAULT '{}', done TEXT NOT NULL DEFAULT '', seconds REAL NOT NULL DEFAULT 0,
  account TEXT NOT NULL DEFAULT '', vkey TEXT NOT NULL DEFAULT '', number TEXT NOT NULL DEFAULT '', day TEXT NOT NULL DEFAULT '', total INTEGER, bank TEXT NOT NULL DEFAULT '', kind TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS vendors (vkey TEXT PRIMARY KEY, name TEXT NOT NULL, reg_no TEXT NOT NULL DEFAULT '', hints TEXT NOT NULL DEFAULT '{}', account TEXT NOT NULL DEFAULT '', updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
"""


def now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def bare(name: str | None) -> str:
    """The same company, however it is written: ㈱, （株） and 株式会社, with or without spaces."""
    t = unicodedata.normalize("NFKC", str(name or "")).replace("(株)", "株式会社").replace("(有)", "有限会社").replace("(同)", "合同会社")
    return re.sub(r"[\s・･\-‐]", "", t).lower()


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
        self.folder = folder or data_dir() / "kamizero"
        self.folder.mkdir(parents=True, exist_ok=True)
        self._lock, self._reader, self._later = threading.RLock(), _Reader(reader or models.reader), set()          # _later: papers that wait for the models
        self._wake, self._stop, self._thread = threading.Event(), threading.Event(), None
        self.progress: dict = {}
        with self._open() as db:
            db.executescript(_DB)
            db.execute("UPDATE papers SET state='waiting' WHERE state='reading'")          # the program was closed in the middle
            db.commit()
            first = db.execute("SELECT 1 FROM meta WHERE k='samples'").fetchone() is None
        if first:
            self.load_samples()

    def _open(self):
        db = sqlite3.connect(self.folder / "kamizero.db", timeout=10)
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
    def _rows(self, where: str = "1", args: tuple = ()) -> list[dict]:
        with self._open() as db:
            return [dict(r) for r in db.execute(f"SELECT * FROM papers WHERE {where} ORDER BY id", args)]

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
            self._thread = threading.Thread(target=self._work, name="kamizero-reader", daemon=True)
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
        r = self.row(pid)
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
        record = check.judge(paper, check.again(pages, reader) if reader else None, seals={n: p.seals or [] for n, p in enumerate(pages)})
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
            return [{**dict(r), "hints": json.loads(r["hints"])} for r in db.execute("SELECT v.*, (SELECT COUNT(*) FROM papers p WHERE p.vkey=v.vkey) AS papers FROM vendors v ORDER BY name")]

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
        reg = f.get("reg_no") or {}
        issuer = f.get("issuer")
        known = self._known(reg.get("value") if reg.get("ok") else None, (issuer or {}).get("value"))
        if not known:
            return
        if issuer is None:
            issuer = f["issuer"] = {"value": None, "ok": False, "why": []}
        near = alike(issuer.get("value") or "", known["name"])
        if near > .45 or issuer.get("value") is None or "under_seal" in issuer["why"]:
            if bare(issuer.get("value")) != bare(known["name"]):
                issuer["read"] = issuer.get("value")
            issuer.update(value=known["name"], ok=True, why=[], proof=["known_vendor"])
        for name, hint in known["hints"].items():
            cell = f.get(name)
            if cell and cell.get("ok"):
                continue
            value = _by_hint(record["pieces"], hint, name, record["pages"])
            if value:
                f[name] = {**value, "ok": True, "why": [], "proof": ["shown_before"], "others": []}

    def _learn(self, r: dict, record: dict) -> None:
        """Called when a person has finished a paper."""
        f = record["fields"]
        name = (f.get("issuer") or {}).get("value")
        if not name:
            return
        reg = (f.get("reg_no") or {}).get("value") or ""
        key = reg if good_number(reg) else bare(name)
        old = self._known(reg, name)
        hints = dict(old["hints"]) if old else {}
        raw = json.loads(r["result"])
        for k, e in json.loads(r["edits"]).items():
            if k in HEAD and k != "issuer" and e.get("box"):
                hint = _hint(raw["pieces"], e, raw["pages"])
                if hint:
                    hints[k] = hint
        with self._lock, self._open() as db:
            if old and old["vkey"] != key:
                db.execute("DELETE FROM vendors WHERE vkey=?", (old["vkey"],))
            db.execute("INSERT OR REPLACE INTO vendors VALUES (?,?,?,?,?,?)", (key, name, reg if good_number(reg) else "", json.dumps(hints, ensure_ascii=False), r["account"] or (old or {}).get("account", ""), now()))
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
            check.recheck(rec)
        self._compare(r, rec)
        return rec

    def _compare(self, r: dict, rec: dict) -> None:
        """Against the other papers of the same vendor, and against the name of the own company."""
        f = rec["fields"]
        others = [o for o in self._rows("vkey=? AND vkey<>'' AND id<>?", (r["vkey"], r["id"]))] if r["vkey"] else []
        number, day, total = (str((f.get(k) or {}).get("value") or "") for k in ("number", "date", "total"))
        for o in others:
            same = o["kind"] == rec["type"]["value"] and (number and o["number"] == number and str(o["total"]) == total or not number and total and o["day"] == day and str(o["total"]) == total)
            if same:
                rec["findings"].append({"code": "twice", "level": "bad", "field": None, "params": {"paper": o["id"], "name": o["name"]}})
                break
        bank = _bank_key(rec)
        before = [o for o in others if o["bank"] and o["day"] and o["day"] <= (day or "9999") and o["bank"] != bank]
        if bank and before and not any(o["bank"] == bank and o["day"] <= (day or "9999") for o in others):
            last = max(before, key=lambda o: o["day"])
            rec["findings"].append({"code": "bank_changed", "level": "bad", "field": "bank", "params": {"paper": last["id"], "date": last["day"], "old": last["bank"].split("|")[-1]}})
        own, to = self.own(), f.get("recipient")
        if own and to and to.get("value"):
            near = max(alike(x, to["value"]) for x in own)
            if near > .8 or any(bare(to["value"]) in bare(x) for x in own if len(bare(to["value"])) > 3):
                to.update(ok=True, why=[])
            elif rec["type"]["value"] not in ("レシート",) and to.get("ok"):
                rec["findings"].append({"code": "other_company", "level": "warn", "field": "recipient", "params": {"name": to["value"]}})

    def _index(self, pid: int) -> None:
        r = self.row(pid)
        rec = self.record(r)
        f = rec["fields"]
        reg, name = (f.get("reg_no") or {}).get("value") or "", (f.get("issuer") or {}).get("value")
        total = (f.get("total") or {}).get("value")
        self._set(pid, vkey=reg if good_number(reg) else bare(name), number=str((f.get("number") or {}).get("value") or ""), day=(f.get("date") or {}).get("value") or "", total=int(total) if total is not None else None, bank=_bank_key(rec), kind=rec["type"]["value"])

    def looks(self, rec: dict) -> list[dict]:
        """The places that a person has to look at, in the order of the paper."""
        out = []

        def add(key, c, kind, **more):
            if c and not c.get("ok"):
                out.append({"key": key, "kind": kind, "why": c.get("why", []), "value": c.get("value"), "page": c.get("page"), "box": c.get("box"), "read": c.get("read"), **more})
        add("type", rec["type"], "type")
        for k in HEAD:
            add(k, rec["fields"].get(k), k)
        for t in rec["taxes"]:
            if not t["ok"]:
                cells = [c for c in (t["base"], t["tax"]) if c and c.get("box")]
                same = [c for c in cells if c["page"] == cells[0]["page"]]
                box = [min(c["box"][0] for c in same), min(c["box"][1] for c in same), max(c["box"][2] for c in same), max(c["box"][3] for c in same)] if same else None
                out.append({"key": f"tax.{t['rate']}", "kind": "tax", "rate": t["rate"], "why": t["why"], "value": {"base": (t["base"] or {}).get("value"), "tax": (t["tax"] or {}).get("value")}, "read": {k: t[k]["read"] for k in ("base", "tax") if t[k] and "read" in t[k]}, "page": same[0]["page"] if same else None, "box": box})
        for n, i in enumerate(rec["items"]):
            if not i["ok"]:
                out.append({"key": f"item.{i.get('n', n)}", "kind": "item", "why": i["why"], "value": {k: (i["cells"].get(k) or {}).get("value") for k in CELLS}, "page": i["page"], "box": i["box"]})
        for k in ("bank", "branch", "number"):
            add(f"bank.{k}", rec["bank"].get(k), f"bank.{k}")
        return out

    def summary(self, r: dict) -> dict:
        rec = self.record(r)
        out = {k: r[k] for k in ("id", "name", "state", "added", "done", "account")} | {"sample": bool(r["sample"]), "seconds": round(r["seconds"]), "error": json.loads(r["error"]) if r["error"] else None, "part": bool(r["pages"])}
        if rec:
            f = rec["fields"]
            out |= {"type": rec["type"]["value"], "issuer": (f.get("issuer") or {}).get("value"), "date": (f.get("date") or {}).get("value"), "due": (f.get("due") or {}).get("value"), "total": (f.get("total") or {}).get("value"),
                    "looks": len(self.looks(rec)) if not r["done"] else 0, "findings": rec["findings"], "items": len(rec["items"]), "fields": sum(1 for c in f.values() if c.get("value") is not None) + 2 * len(rec["taxes"]) + len(rec["items"]), "source": rec["source"], "share": rec["share"]}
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
            for key in right:
                _known_key(key)
                have = next((x for x in self.looks(rec) if x["key"] == key), None)
                if have is not None:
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
        titled = paper.kind.score > 1 and "total" in paper.fields
        text = "".join(x.plain for x in paper.pieces[:12] + paper.pieces[-6:])
        later = re.search(r"(?<!\d)([2-9])/(\d{1,2})(?!\d|/)", text)          # 「2/3」
        if not groups or titled and not (later and int(later[1]) <= int(later[2])) and (number and number != last[0] or not number and bare(issuer) != bare(last[1])):
            groups.append([n])
            last = (number, issuer)
        else:
            groups[-1].append(n)
    return groups


# ---------------------------------------------------------------- corrections
def _known_key(key: str) -> None:
    if not re.fullmatch(r"type|" + "|".join(HEAD) + r"|tax\.(?:10|8)|item\.\d{1,3}|bank\.(?:bank|branch|kind|number|holder)", key):
        raise AIError("bad_input", field=key[:40])


def _whole(v, key):
    try:
        n = float(str(v).replace(",", "").replace("¥", "").replace("￥", "").replace("円", "").replace("▲", "-").replace("△", "-").strip())
    except ValueError as exc:
        raise AIError("bad_input", field=key) from exc
    if abs(n) > 1e11 or n != n:
        raise AIError("bad_input", field=key)
    return int(n) if n == int(n) else n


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
        out["value"] = int(_whole(v, key))
    elif key in ("date", "due"):
        try:
            out["value"] = dt.date.fromisoformat(str(v)).isoformat()
        except ValueError as exc:
            raise AIError("bad_input", field=key) from exc
    elif key == "reg_no":
        out["value"] = re.sub(r"[\s-]", "", unicodedata.normalize("NFKC", str(v))).upper()[:20]
    elif key.startswith("tax."):
        out["value"] = None if v is None else {k: None if v.get(k) in ("", None) else int(_whole(v[k], key)) for k in ("base", "tax")}
    elif key.startswith("item."):
        if v is None:
            out["value"] = None
        else:
            out["value"] = {k: (str(v[k]).strip()[:200] if k in ("name", "unit") else _whole(v[k], key)) for k in CELLS if v.get(k) not in ("", None)}
    else:
        out["value"] = str(v).strip()[:120]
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
    elif key in HEAD:
        rec["fields"][key] = set_(rec["fields"].get(key))
    elif key.startswith("bank."):
        rec["bank"][key[5:]] = set_(rec["bank"].get(key[5:]))
    elif key.startswith("tax."):
        rate = int(key[4:])
        old = next((t for t in rec["taxes"] if t["rate"] == rate), None)
        if e["value"] is None:
            rec["taxes"] = [t for t in rec["taxes"] if t["rate"] != rate]
            return
        if old is None:
            old = {"rate": rate, "inclusive": False, "base": None, "tax": None}
            rec["taxes"].append(old)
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


def _bank_key(rec: dict) -> str:
    b = {k: (c or {}).get("value") for k, c in rec["bank"].items()}
    return f"{bare(b.get('bank'))}|{bare(b.get('branch'))}|{b['number']}" if b.get("number") else ""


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


def read_value(kind: str, text: str):
    """What a piece of text means for a field, for a person who points at it."""
    from .ocr import Char
    from .words import Piece, amounts, kanji_amount, reg_numbers
    p = Piece(0, (0, 0, 100 * max(1, len(text)), 100), [Char(c, 1., [], (i + .5) / max(1, len(text))) for i, c in enumerate(text)], "text")
    if kind in ("total", "base", "tax", "amount", "price", "qty"):
        got = amounts(p)
        if not got and kanji_amount(p.plain) is not None:
            return kanji_amount(p.plain)
        return None if not got else int(got[-1].value) if got[-1].value == int(got[-1].value) else got[-1].value
    if kind in ("date", "due"):
        got = dates(p, dt.date.today().year, dt.date.today().month)
        return got[0][0].isoformat() if got else None
    if kind == "reg_no":
        got = reg_numbers(p)
        return got[0][0] if got else None
    if kind == "number":
        m = re.search(r"(?:No\.?|NO\.?|番号|注番|#)[:：]?\s*(.+)$", p.plain)
        return (m[1] if m else p.plain).strip(":：") or None
    if kind in ("issuer", "recipient"):
        return fields._clean_name(text) or None
    return text.strip() or None


def _by_hint(ps: list[dict], hint: dict, kind: str, sizes: list[dict]) -> dict | None:
    n = hint.get("page", 0)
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
                v = read_value(kind, p["text"])
                if v is not None:
                    return {"value": v, "page": n, "box": p["box"], "text": p["text"]}
        return None
    for p in sorted(here, key=lambda p: abs(p["box"][0] / sizes[n]["w"] - hint["x"]) + abs(p["box"][1] / sizes[n]["h"] - hint["y"]))[:1]:
        if abs(p["box"][0] / sizes[n]["w"] - hint["x"]) + abs(p["box"][1] / sizes[n]["h"] - hint["y"]) < .035:
            v = read_value(kind, p["text"])
            if v is not None:
                return {"value": v, "page": n, "box": p["box"], "text": p["text"]}
    return None


__all__ = ["Tray", "split", "read_value", "bare", "alike", "pieces"]
