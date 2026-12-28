"""Files, articles and the state of every number in them, in one SQLite file on this PC."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import sqlite3
import threading
from contextlib import closing
from pathlib import Path

from ai_core import sensitivity
from ai_core.errors import AIError
from ai_core.paths import data_dir

from . import page, read, samples, write
from .calc import Cube, guess
from .check import Checker, _freeze
from .words import Words, words

_DB = """
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sources (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, raw BLOB NOT NULL, sha TEXT NOT NULL, level TEXT NOT NULL, sample TEXT NOT NULL DEFAULT '', added TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS stories (id INTEGER PRIMARY KEY AUTOINCREMENT, source INTEGER NOT NULL, sheet INTEGER NOT NULL, config TEXT NOT NULL, lang TEXT NOT NULL, data TEXT NOT NULL, added TEXT NOT NULL, changed TEXT NOT NULL);
"""
MAX_UPLOAD = 30 * 1024 * 1024


def now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


class Desk:
    def __init__(self, path: Path | None = None):
        self.path = path or data_dir() / "chartlantern.db"
        self.folder = self.path.parent
        self._lock = threading.RLock()
        self._cubes: dict[int, tuple[str, Cube, Checker]] = {}
        self._sheets: dict[int, list[dict]] = {}
        with self._open() as db:
            db.executescript(_DB)
            db.commit()

    def _open(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        return closing(db)

    # -- files ---------------------------------------------------------------------------------------------------------------
    def add(self, name: str, raw: bytes, sample: str = "") -> int:
        if len(raw) > MAX_UPLOAD:
            raise AIError("doc_too_big", mb=MAX_UPLOAD // 1024 ** 2)
        name = re.sub(r"[\x00-\x1f/\\]", "", Path(name).name)[:120] or "table.csv"
        found = read.sheets(name, raw)
        for s in found:
            read.clean(s)
        sha = hashlib.sha256(raw).hexdigest()
        with self._lock, self._open() as db:
            old = db.execute("SELECT id FROM sources WHERE sha=? AND name=?", (sha, name)).fetchone()
            if old:
                return old["id"]
            some = " ".join([name, *(str(c) for s in found for r in s["rows"][:300] for c in r if isinstance(c, str))])
            level = sensitivity.classify(some, floor="internal")["level"]
            sid = db.execute("INSERT INTO sources (name,raw,sha,level,sample,added) VALUES (?,?,?,?,?,?)", (name, raw, sha, "public" if sample else level, sample, now())).lastrowid
            db.commit()
        return sid

    def source(self, sid: int) -> dict:
        with self._open() as db:
            row = db.execute("SELECT id,name,sha,level,sample,added FROM sources WHERE id=?", (sid,)).fetchone()
        if row is None:
            raise AIError("source_missing")
        return dict(row)

    def sheets(self, sid: int) -> list[dict]:
        if sid not in self._sheets:
            with self._open() as db:
                row = db.execute("SELECT name,raw FROM sources WHERE id=?", (sid,)).fetchone()
            if row is None:
                raise AIError("source_missing")
            if len(self._sheets) > 5:
                self._sheets.clear()
            self._sheets[sid] = read.sheets(row["name"], row["raw"])
        return self._sheets[sid]

    def table(self, sid: int, n: int) -> dict:
        found = self.sheets(sid)
        if not 0 <= n < len(found):
            raise AIError("source_missing")
        return read.clean(found[n])

    def look(self, sid: int, n: int, w: Words, config: dict | None = None) -> dict:
        """How the file was read: for the page on which a person checks it."""
        source, table = self.source(sid), self.table(sid, n)
        config = tidy(config, table) if config else guess(table, w("calc.money"), source["name"])
        q, w = self.build(table, config, w), w.like(table)
        cells = q.cells[q.main]
        return {"source": source, "sheets": [s["name"] for s in self.sheets(sid)], "sheet": n, "config": config, "title": table["title"], "unit": table["unit"], "fixes": table["fixes"], "totals": table["totals"], "notes": table["notes"], "blanks": table["blanks"],
                "columns": [{**c, "letter": read.column(c["col"])} for c in table["columns"]], "preview": [{"row": r + 1, "cells": [table["raw"].get((r, c["col"]), v) for c, v in zip(table["columns"], line)]} for r, line in table["rows"][:6]], "rows": len(table["rows"]),
                "times": {"n": q.n, "first": w.period(q.times[0]) if q.n else "", "last": w.period(q.times[-1]) if q.n else "", "grain": q.grain}, "dims": [{"name": d["name"], "n": len(d["groups"]), "groups": d["groups"][:6]} for d in q.dims],
                "measures": [{"name": m["name"], "unit": m["unit"], "agg": m["agg"], "count": m["count"]} for m in q.measures], "main": q.main, "cells": len(cells), "cube_notes": [{**x, "period": w.period(x["period"]) if x.get("period") else "", "until": w.period(x["until"]) if x.get("until") else ""} for x in q.notes]}

    @staticmethod
    def build(table: dict, config: dict, w: Words) -> Cube:
        q = Cube(table, config, w("calc.count"), w("calc.count_unit"), w("calc.group"), w("calc.value"))
        if not q.measures or not q.cells[q.main]:
            raise AIError("no_numbers")
        return q

    # -- articles --------------------------------------------------------------------------------------------------------------
    def create(self, sid: int, sheet: int, config: dict | None, lang: str) -> int:
        w, source, table = words(lang), self.source(sid), self.table(sid, sheet)
        config = tidy(config, table) if config else guess(table, w("calc.money"), source["name"])
        data = self._first(self.build(table, config, w), w)
        with self._lock, self._open() as db:
            story = db.execute("INSERT INTO stories (source,sheet,config,lang,data,added,changed) VALUES (?,?,?,?,?,?,?)", (sid, sheet, json.dumps(config, ensure_ascii=False), lang, json.dumps(data, ensure_ascii=False), now(), now())).lastrowid
            db.commit()
        return story

    @staticmethod
    def _first(q: Cube, w: Words) -> dict:
        d = dt.date.today()
        data = write.compose(q, w)
        if not any(c["on"] for c in data["chapters"]):
            raise AIError("nothing_to_tell")
        return {**data, "by": "rules", "author": "", "day": w("time.day", y=d.year, m=d.month, d=d.day, mon=w("time.months").split(",")[d.month - 1]) if w.lang == "en" else f"{d.year}年{d.month}月{d.day}日", "vouched": {}, "no_rows": False, "kicker": "", "dropped": [], "hand": []}

    def row(self, story: int) -> dict:
        with self._open() as db:
            r = db.execute("SELECT * FROM stories WHERE id=?", (story,)).fetchone()
        if r is None:
            raise AIError("story_missing")
        return {**dict(r), "config": json.loads(r["config"]), "data": json.loads(r["data"])}

    def stories(self) -> list[dict]:
        with self._open() as db:
            rows = db.execute("SELECT s.id, s.lang, s.data, s.changed, f.name, f.sample FROM stories s JOIN sources f ON f.id=s.source ORDER BY s.changed DESC, s.id DESC").fetchall()
        out = []
        for r in rows:
            d = json.loads(r["data"])
            out.append({"id": r["id"], "lang": r["lang"], "title": d["title"], "chapters": sum(c["on"] for c in d["chapters"]), "by": d["by"], "changed": r["changed"], "file": r["name"], "sample": r["sample"]})
        return out

    def save(self, story: int, data: dict) -> None:
        with self._lock, self._open() as db:
            db.execute("UPDATE stories SET data=?, changed=? WHERE id=?", (json.dumps(data, ensure_ascii=False), now(), story))
            db.commit()

    def delete(self, story: int) -> None:
        with self._lock, self._open() as db:
            r = self.row(story)
            db.execute("DELETE FROM stories WHERE id=?", (story,))
            if not db.execute("SELECT 1 FROM stories WHERE source=?", (r["source"],)).fetchone():
                db.execute("DELETE FROM sources WHERE id=?", (r["source"],))          # no file stays behind without an article
                self._sheets.pop(r["source"], None)
            db.commit()
            self._cubes.pop(story, None)

    def again(self, story: int) -> None:
        r = self.row(story)
        q, _c, w = self.tools(r)
        fresh = self._first(q, w)
        self.save(story, {**fresh, **{k: r["data"][k] for k in ("author", "day", "kicker", "no_rows")}})

    def tools(self, r: dict) -> tuple[Cube, Checker, Words]:
        w, key = words(r["lang"]), json.dumps([r["source"], r["sheet"], r["config"]], sort_keys=True)
        have = self._cubes.get(r["id"])
        if not have or have[0] != key:
            q = self.build(self.table(r["source"], r["sheet"]), r["config"], w)
            if len(self._cubes) > 6:
                self._cubes.clear()
            have = self._cubes[r["id"]] = (key, q, Checker(q, w))
        return have[1], have[2], have[2].w

    # -- the blocks of an article, checked -----------------------------------------------------------------------------------------
    @staticmethod
    def texts(data: dict) -> dict[str, tuple]:
        """key -> (text, facts, subject, heading)"""
        out = {"title": (data["title"], data["facts"], [], ""), "lead": (data["lead"], data["facts"], [], "")}
        for i, f in enumerate(data["figures"]):
            out[f"figure.{i}"] = (f["text"], data["facts"], [], f["label"])
        for c in data["chapters"]:
            out[f"{c['id']}.head"] = (c["head"], c["facts"], c["subject"], "")
            for i, s in enumerate(c["steps"]):
                out[f"{c['id']}.{i}"] = (s["text"], c["facts"], c["subject"], c["head"])
        return out

    def block(self, judge: Checker, data: dict, key: str, text: str, facts: list, subject: list, heading: str, ui: Words) -> dict:
        """One text in pieces: words, numbers with their calculation, numbers that do not agree."""
        found = judge.check(text, facts, subject, heading)
        vouched = data["vouched"].get(key, {})
        marks = [{**n, "note": vouched.get(n["text"])} for n in found["numbers"] if n["status"] != "skip"]
        marks += [{**c, "cause": True, "text": text[c["a"]:c["b"]]} for c in found["causes"] if not any(c["a"] < n["b"] and n["a"] < c["b"] for n in marks)]
        parts, exprs, at, numbers, unsure = [], {}, 0, [], []
        for m in sorted(marks, key=lambda m: m["a"]):
            if m["a"] < at:
                continue
            if m["a"] > at:
                parts.append(text[at:m["a"]])
            at = m["b"]
            if m.get("cause"):
                parts.append({"text": m["text"], "cause": True})
                continue
            part = {"text": m["text"]}
            if m["status"] == "ok":
                part["x"] = page.key_of(m["x"])
                exprs[part["x"]] = m["x"]
            elif m["note"] is not None:
                part["note"] = m["note"]
            elif m["status"] == "unsure":
                part |= {"unsure": True, "why": why(m, ui)}
                unsure.append({"text": m["text"], "why": part["why"], "a": m["a"], "b": m["b"]})
            else:
                part |= {"bad": m["status"], "why": why(m, ui)}
                numbers.append({"text": m["text"], "status": m["status"], "right": m.get("right", ""), "why": part["why"], "a": m["a"], "b": m["b"]})
            parts.append(part)
        if at < len(text):
            parts.append(text[at:])
        return {"text": text, "parts": parts, "exprs": exprs, "bad": numbers, "unsure": unsure, "causes": [c["text"] for c in marks if c.get("cause")], "own": list(vouched.items()), "count": sum(m.get("status") == "ok" for m in marks)}

    def checked(self, r: dict, ui: Words) -> dict[str, dict]:
        _q, judge, _w = self.tools(r)
        return {k: self.block(judge, r["data"], k, *v, ui) for k, v in self.texts(r["data"]).items()}

    def sending(self, r: dict, blocks: dict) -> dict:
        """For the editor: the pieces, and the calculations with their values, for the preview."""
        q, _judge, _w = self.tools(r)
        return {k: {**{x: b[x] for x in ("text", "parts", "bad", "unsure", "causes", "own", "count")}, "exprs": [[key, page.full(q, x)] for key, x in b["exprs"].items()]} for k, b in blocks.items()}

    def view(self, story: int, ui: Words) -> dict:
        r = self.row(story)
        blocks, d = self.checked(r, ui), r["data"]
        on = {c["id"] for c in d["chapters"] if c["on"]} | {"title", "lead", "figure"}
        live = {k: b for k, b in blocks.items() if k.split(".")[0] in on}
        return {"id": story, "lang": r["lang"], "source": self.source(r["source"]), "by": d["by"], "author": d["author"], "day": d["day"], "kicker": d["kicker"], "no_rows": d["no_rows"], "dropped": d["dropped"], "hand": d["hand"],
                "chapters": [{"id": c["id"], "kind": c["kind"], "on": c["on"], "steps": len(c["steps"])} for c in d["chapters"]], "blocks": {k: {x: b[x] for x in ("text", "parts", "bad", "unsure", "causes", "own", "count")} for k, b in blocks.items()},
                "numbers": sum(b["count"] for b in live.values()), "bad": sum(len(b["bad"]) for b in live.values()), "unsure": sum(len(b["unsure"]) for b in live.values()), "own": sum(sum("note" in p for p in b["parts"] if isinstance(p, dict)) for b in live.values()), "causes": sum(len(b["causes"]) for b in live.values())}

    def change(self, story: int, key: str, text: str, by_hand: bool = True) -> dict:
        """Another text for one block. Its numbers are checked again at once."""
        with self._lock:
            r = self.row(story)
            d = r["data"]
            if key not in self.texts(d) or key.startswith("figure"):
                raise AIError("bad_input", field="key")
            text = re.sub(r"[\x00-\x1f]+", " ", text).strip()[:1500]
            if not text:
                raise AIError("empty_text")
            put(d, key, text)
            if by_hand and key not in d["hand"]:
                d["hand"].append(key)
            d["vouched"][key] = {n: note for n, note in d["vouched"].get(key, {}).items() if n in text}
            d["dropped"] = [x for x in d["dropped"] if x["key"] != key]
            self.save(story, d)
        return r

    def settle(self, story: int, key: str, number: str, note: str) -> dict:
        """A number that is not in the data ("founded 50 years ago"): a person says where it comes from."""
        with self._lock:
            r = self.row(story)
            if key not in self.texts(r["data"]) or not note.strip():
                raise AIError("empty_text")
            r["data"]["vouched"].setdefault(key, {})[number] = note.strip()[:300]
            self.save(story, r["data"])
        return r

    def arrange(self, story: int, order: list[str] | None, on: dict[str, bool] | None, rest: dict) -> None:
        with self._lock:
            r = self.row(story)
            d = r["data"]
            by = {c["id"]: c for c in d["chapters"]}
            for k, v in (on or {}).items():
                if k in by:
                    by[k]["on"] = bool(v)
            if order:
                d["chapters"] = [by[k] for k in dict.fromkeys(order) if k in by] + [c for c in d["chapters"] if c["id"] not in order]
            for k, v in rest.items():
                if v is not None:
                    d[k] = v if isinstance(v, bool) else v.strip()[:80]
            if not any(c["on"] for c in d["chapters"]):
                raise AIError("no_chapter")
            self.save(story, d)

    # -- the finished file ------------------------------------------------------------------------------------------------------------
    def about(self, r: dict, w: Words) -> dict:
        source, table = self.source(r["source"]), self.table(r["source"], r["sheet"])
        q = self.tools(r)[0]
        left = [w("page.left.totals", n=len(table["totals"]), rows=w("common.comma").join(str(t["row"]) for t in table["totals"][:6]))] if table["totals"] else []
        left += [w(f"page.left.{x['code']}", period=w.period(x["period"]) if x.get("period") else "", until=w.period(x["until"]) if x.get("until") else "", group=x.get("group", "")) for x in q.notes]
        fixes = [w(f"page.fixed.{k}", n=v["count"]) for k, v in table["fixes"].items() if w.has(f"page.fixed.{k}")]
        return {"file": source["name"], "sheet": self.sheets(r["source"])[r["sheet"]]["name"], "sha": source["sha"], "sample": bool(source["sample"]), "left_out": left, "repaired": fixes, "notes": table["notes"][:4]}

    def html(self, story: int, ui: Words, edit: bool = False, unsure: bool = False) -> str:
        """``unsure``: a person has seen the numbers that could not be checked, and wants the file all the same."""
        r = self.row(story)
        q, _judge, w = self.tools(r)
        blocks = self.checked(r, ui if edit else w)
        if not edit:
            on = {c["id"] for c in r["data"]["chapters"] if c["on"]} | {"title", "lead", "figure"}
            left = [n["text"] for k, b in blocks.items() if k.split(".")[0] in on for n in b["bad"]]
            if left:
                raise AIError("numbers_left", n=len(left), numbers=w("common.comma").join(left[:5]))
            open_ = [n["text"] for k, b in blocks.items() if k.split(".")[0] in on for n in b["unsure"]]
            if open_ and not unsure:
                raise AIError("numbers_open", n=len(open_), numbers=w("common.comma").join(open_[:5]))
            for b in blocks.values():          # the marks of the editor do not belong into the finished article; what nobody could check says so
                b["parts"] = [p["text"] if isinstance(p, dict) and p.get("cause") else {"text": p["text"], "note": "", "why": w("page.unchecked")} if isinstance(p, dict) and p.get("unsure") else p for p in b["parts"]]
        return page.build(q, w, r["data"], blocks, self.about(r, w), edit)

    def proof(self, story: int, ui: Words) -> list[list]:
        """Every number with its calculation and its cells, as a list for the person who checks."""
        r = self.row(story)
        q, _judge, w = self.tools(r)
        on = {c["id"] for c in r["data"]["chapters"] if c["on"]} | {"title", "lead", "figure"}
        rows = [[ui(f"proof.{k}") for k in ("where", "text", "number", "state", "value", "how", "cells")]]
        for k, b in self.checked(r, ui).items():
            if k.split(".")[0] not in on:
                continue
            for p in b["parts"]:
                if not isinstance(p, dict) or p.get("cause"):
                    continue
                if "x" in p:
                    x = page.full(q, b["exprs"][p["x"]])
                    rows.append([k, b["text"], p["text"], ui("proof.ok"), x["v"], x["op"], " / ".join(leaf["where"] for leaf in _leaves(x))])
                else:
                    rows.append([k, b["text"], p["text"], ui("proof.own") if p.get("note") else ui("proof.open") if p.get("unsure") else ui("proof.bad"), "", p.get("note") or p.get("why", ""), ""])
        return rows

    # -- samples ----------------------------------------------------------------------------------------------------------------------------
    def sample(self, name: str) -> int:
        if name not in samples.NAMES:
            raise AIError("bad_input", field="sample")
        file, raw = samples.table(name)
        with self._open() as db:          # the file is written anew every time and never has the same bytes
            old = db.execute("SELECT id FROM sources WHERE sample=? AND name=?", (name, file)).fetchone()
        return old["id"] if old else self.add(file, raw, name)


def _leaves(x: dict) -> list[dict]:
    return [x] if "where" in x else [y for k in ("a", "b") if k in x for y in _leaves(x[k])]


def put(d: dict, key: str, text: str) -> None:
    if key in ("title", "lead"):
        d[key] = text
        return
    cid, part = key.split(".")
    c = next(c for c in d["chapters"] if c["id"] == cid)
    if part == "head":
        c["head"] = text
    else:
        c["steps"][int(part)]["text"] = text


def why(n: dict, ui: Words) -> str:
    text = ui(f"why.{n['status']}", whose=n.get("whose", "")) + (ui("why.fits", whose=n["whose"]) if n["status"] == "unsure" and n.get("whose") else "")
    return text + (ui("why.right", right=n["right"]) if n.get("right") and n["status"] not in ("direction",) else "")


def tidy(config: dict, table: dict) -> dict:
    """What the browser sends is only believed as far as it fits the table."""
    cols = {c["col"] for c in table["columns"]}
    if config.get("layout") not in ("long", "periods", "groups"):
        raise AIError("bad_input", field="layout")
    measures = [{"col": int(m["col"]), "name": str(m.get("name", ""))[:60], "unit": str(m.get("unit", ""))[:12], "agg": m["agg"] if m.get("agg") in ("sum", "mean", "last") else "sum", **({"part": str(m["part"])} if "part" in m else {})}
                for m in config.get("measures", []) if int(m["col"]) in cols | {-1, -2}][:8]
    if not measures:
        raise AIError("no_numbers")
    return {"layout": config["layout"], "time": [int(c) for c in config.get("time", []) if int(c) in cols][:2], "dims": [int(c) for c in config.get("dims", []) if int(c) in cols][:3], "measures": measures,
            "main": min(max(0, int(config.get("main", 0))), len(measures) - 1), "group": str(config.get("group") or "")[:30], "off": []}


__all__ = ["Desk", "MAX_UPLOAD", "_freeze"]
