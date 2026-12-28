"""From a workbook to everything that is shown about it, and the comparison of old and new."""
from __future__ import annotations

import datetime as dt
import functools
import hashlib
import io
import re
import shutil
import threading
import zipfile
from pathlib import Path

import openpyxl

from ai_core.errors import AIError

from . import compare, extract, flow, risks, rules, run_new, run_old, workbook
from .convert import Result, convert
from .extract import Macros
from .shelf import RECORDED, SAMPLE_FILES, SAMPLES, Shelf
from .secret import mask
from .tell import Teller, Texts, letters
from .vba import Node, source, walk

HERE = Path(__file__).resolve().parent


@functools.lru_cache(maxsize=16)
def _read(path: str, _stamp: float) -> tuple[Macros, dict]:
    p = Path(path)
    macros = extract.read(p)
    heads: dict = {}
    if macros.workbook:
        try:
            heads = workbook.heads(p)
        except Exception:  # noqa: BLE001 - the explanation also works without headings
            heads = {}
    return macros, heads


@functools.lru_cache(maxsize=32)
def _converted(path: str, stamp: float, entry: str, title: str, region: str) -> Result:
    macros, _ = _read(path, stamp)
    with _LOCK:
        return convert(macros.modules, macros.sheets, entry, title, region)


_LOCK = threading.Lock()


def rule_key(r: dict) -> str:
    """The same rule keeps its answer in every language: only the code counts"""
    return hashlib.sha256(f"{r['kind']}|{r['module']}|{r['proc']}|{r['code']}".encode()).hexdigest()[:20]


class Work:
    def __init__(self, shelf: Shelf):
        self.shelf = shelf
        self._cache: dict[tuple, dict] = {}

    def macros(self, macro_id: int) -> tuple[Macros, dict]:
        p = self.shelf.source(macro_id)
        return _read(str(p), p.stat().st_mtime)

    def converted(self, macro_id: int, entry: str = "") -> Result:
        p = self.shelf.source(macro_id)
        return _converted(str(p), p.stat().st_mtime, entry, self.shelf.get(macro_id)["title"], self.region(macro_id))

    def region(self, macro_id: int) -> str:
        """The regional settings that count for this macro: what a person chose, or what the code suggests"""
        return self.shelf.get(macro_id)["region"] or self.macros(macro_id)[0].region

    # -- what is shown --------------------------------------------------------------------------------------------
    def report(self, macro_id: int, lang: str = "en") -> dict:
        m = self.shelf.get(macro_id)
        macros, _ = self.macros(macro_id)
        if not m["allowed"]:
            return {**self._short(m, macros), "locked": True}
        key = (macro_id, self.shelf.source(macro_id).stat().st_mtime, lang, self.region(macro_id))
        if key not in self._cache:
            if len(self._cache) > 24:
                self._cache.clear()
            try:
                self._cache[key] = self._analyse(macro_id, lang)
            except RecursionError as exc:           # thousands of nested brackets: nobody writes that
                raise AIError("macro_too_large") from exc
        found = self._cache[key]
        return {**self._short(m, macros), "locked": False, **found, "notes": m["notes"], "level": m["level"], "region": self.region(macro_id),
                "rules": [{**r, **m["rules"].get(r["key"], {"state": "", "memo": ""})} for r in found["rules"]]}

    def _short(self, m: dict, macros: Macros) -> dict:
        return {"id": m["id"], "title": m["title"], "file": m["title"] + Path(m["file"]).suffix, "sample": m["sample"], "added": m["added"], "lines": macros.lines, "workbook": macros.workbook, "level": m["level"],
                "procs_n": sum(len(x.procs) for x in macros.modules)}

    def cards(self) -> list[dict]:
        out = []
        for m in self.shelf.all():
            macros, _ = self.macros(m["id"])
            last = next(iter(self.shelf.runs(m["id"])), None)
            state = "locked" if not m["allowed"] else "new" if last is None else "same" if (last.get("compare") or {}).get("same") else "differ" if last.get("compare") else "ran" if last["status"] == "ok" else "stopped"
            out.append({**self._short(m, macros), "state": state, "at": last["at"] if last else ""})
        return out

    def _analyse(self, macro_id: int, lang: str) -> dict:
        macros, heads = self.macros(macro_id)
        teller = Teller(macros, heads, lang)
        t = teller.t
        done = self.converted(macro_id)
        procs = []
        for m in macros.modules:
            for p in m.procs:
                q = teller.proc(p.name)
                procs.append({"name": q.name, "module": q.module, "line": q.line, "end": q.end, "what": q.what, "private": q.private, "params": q.params, "steps": q.steps, "calls": q.calls, "starts": q.starts, "says": q.says, "clears": list(dict.fromkeys(q.clears)),
                              "reads": self._areas(teller, q.reads), "writes": self._areas(teller, q.writes)})
        reachable = {p["name"]: self._reachable(p["name"], macros) for p in procs}
        entries = []
        for p in procs:
            if p["what"] != "sub" or p["params"] or not p["starts"]:
                continue
            why = [{"module": x.module, "line": x.line, "kind": x.kind, "member": x.what.startswith("@member"), "what": self.why(x.what, t), "text": mask(x.text)} for x in done.problems if not x.proc or x.proc.lower() in reachable[p["name"]]]
            entries.append({"name": p["name"], "module": p["module"], "starts": p["starts"], "why": why, "outside": any(w["kind"] == "outside" for w in why), "prompts": self._prompts(macros, reachable[p["name"]], teller)})
        found_rules = rules.find(teller)
        for r in found_rules:
            r["key"] = rule_key(r)
            r["who"] = next((t("rule.who", a=value, b=name) for sheet, col, value in r.pop("asks") if macros.workbook and (name := workbook.beside(self.shelf.source(macro_id), sheet, col, value))), "")
        head = [c for m in macros.modules for n, c in sorted(m.comments.items()) if n < min((p.line for p in m.procs), default=0) and re.search(r"\w", c) and not re.fullmatch(r"[=\-*\s]+", c)]
        python = [{"text": mask(line), "at": list(done.lines[i]) if i in done.lines else None} for i, line in enumerate(done.code.rstrip("\n").split("\n"), 1)]
        return {"modules": [{"name": m.name, "kind": m.kind, "code": mask(macros.texts.get(m.name, "")).rstrip("\n").split("\n")} for m in macros.modules if m.procs or m.consts or m.vars or m.declares],
                "procs": procs, "entries": entries, "gist": self._gist(procs, entries, found_rules, t), "author": head[:10], "forms": macros.forms, "rules": found_rules,
                "risks": [{**r, "text": t(f"risk.{r['code']}", **{k: self.why(str(v), t) for k, v in r["params"].items()}), "todo": t(f"risk.{r['code']}_do")} for r in risks.find(macros, done)],
                "python": python, "problems": [{"module": x.module, "line": x.line, "kind": x.kind, "member": x.what.startswith("@member"), "what": self.why(x.what, t), "text": mask(x.text)} for x in done.problems], "statements": done.statements}

    @staticmethod
    def _gist(procs: list[dict], entries: list[dict], found: list[dict], t: Texts) -> str:
        """What the macro is for, as far as the code says it. Made by rules, so nothing in it is invented."""
        by = {p["name"]: p for p in procs}

        def areas(names: list[str], key: str, leave: set[str] = frozenset()) -> list[str]:
            sheets: dict[str, list[str]] = {}
            for n in names:
                for a in by[n][key]:
                    if a["known"] and a["sheet"] not in leave:
                        sheets.setdefault(a["sheet"], []).extend(c["name"] for c in a["cols"] if c["name"])
            return [t("gist.area", sheet=s, cols=t("gist.dot").join(dict.fromkeys(cols))) if cols else t("x.sheet", name=s) for s, cols in sheets.items()]
        out = []
        for e in entries:
            names = [e["name"], *by[e["name"]]["calls"]]
            writes = areas(names, "writes")
            reads = areas(names, "reads", {a["sheet"] for n in names for a in by[n]["writes"]} if writes else frozenset())
            comma = t("x.comma")
            line = t("gist.both", reads=comma.join(reads), writes=comma.join(writes)) if reads and writes else t("gist.writes", writes=comma.join(writes)) if writes else t("gist.reads", reads=comma.join(reads)) if reads else t("gist.unknown")
            start = next((s for s in e["starts"] if s["how"] != "list"), None)
            line += t("gist.start", how=t(f"start.{start['how']}", label=start.get("label", ""), sheet=start.get("sheet", ""))) if start else ""
            outside = list(dict.fromkeys(w["what"] for w in e["why"] if w["kind"] == "outside" and not w["member"]))
            line += t("gist.outside", what=comma.join(outside)) if outside else ""
            out.append((t("gist.name", name=e["name"]) if len(entries) > 1 else "") + line)
        if found:
            out.append(t("gist.rules", n=len(found)))
        return "\n".join(out)

    @staticmethod
    def why(what: str, t: Texts) -> str:
        """@goto_back|label -> a sentence; anything else is a name from the macro"""
        if what.startswith("@"):
            key, _, a = what[1:].partition("|")
            return t(f"why_not.{key}", a=a)
        key = "out." + re.sub(r"\W", "_", what.lower()).strip("_")
        return t("out.words", a=t(key), b=what) if t.has(key) else what

    @staticmethod
    def _areas(teller: Teller, found: dict[str, set[int]]) -> list[dict]:
        return [{"sheet": s, "known": s in teller.heads or s in teller.macros.sheets.values(), "cols": [{"col": letters(c), "name": teller.head(s, c, "")} for c in sorted(cols)]} for s, cols in found.items() if s or cols]

    @staticmethod
    def _reachable(name: str, macros: Macros) -> set[str]:
        by = {p.name.lower(): p for m in macros.modules for p in m.procs}
        seen, todo = set(), [name.lower()]
        while todo:
            low = todo.pop()
            if low in seen or low not in by:
                continue
            seen.add(low)
            todo += [n.name.lower() for n in walk(by[low].body) if n.kind == "Name"]
        return seen

    @staticmethod
    def _prompts(macros: Macros, reachable: set[str], teller: Teller) -> list[dict]:
        """Questions that the macro asks on the screen"""
        out = []
        for m in macros.modules:
            for p in m.procs:
                if p.name.lower() not in reachable:
                    continue
                teller.proc(p.name)
                for n in walk(p.body):
                    if n.kind != "Call" or n.func.kind not in ("Name", "Member") or not n.args:
                        continue
                    low = n.func.name.lower()
                    if low == "inputbox":
                        out.append({"kind": "input", "text": _words(n.args[0][1], teller), "line": n.line, "default": n.args[2][1].value if len(n.args) > 2 and n.args[2][1].kind in ("Str", "Num") else ""})
                    elif low == "msgbox" and len(n.args) > 1 and re.search(r"vb(yesno|okcancel|retrycancel)", source(n.args[1][1]).lower()):
                        out.append({"kind": "yesno", "text": _words(n.args[0][1], teller), "line": n.line, "default": ""})
        return out

    # -- old against new -----------------------------------------------------------------------------------------------
    def run(self, macro_id: int, entry: str, old: str, new: str, day: str = "", answers: list[str] = (), files: dict[str, bytes] | None = None) -> dict:
        """old: file | excel | recorded | none. new: python | file | rewritten. files: {before, old, new}"""
        files = files or {}
        m = self.shelf.get(macro_id)
        macros, _ = self.macros(macro_id)
        report = self.report(macro_id)
        if report["locked"]:
            raise AIError("macro_not_allowed")
        here = next((e for e in report["entries"] if e["name"] == entry), None)
        if here is None:
            raise AIError("macro_no_entry")
        if here["outside"] and (new == "python" or old == "excel"):
            raise AIError("macro_outside")
        if old == "excel" and here["why"]:
            raise AIError("macro_unsure")
        if old == "excel" and ("before" in files or not macros.workbook):
            raise AIError("macro_excel_book")
        if not macros.workbook and "before" not in files:
            raise AIError("macro_no_book")
        if (old == "recorded" or new == "rewritten") and not self.has_record(m):
            raise AIError("bad_input")
        try:
            clock = dt.datetime.fromisoformat(day + "T10:00:00") if day else dt.datetime.now().replace(microsecond=0)
        except ValueError as exc:
            raise AIError("bad_input") from exc
        run_id, folder = self.shelf.new_run(macro_id, entry)
        try:
            return self._run(m, here, run_id, folder, old, new, clock, list(answers), files)
        except BaseException:
            self.shelf.drop_run(macro_id, run_id)
            raise

    @staticmethod
    def has_record(m: dict) -> bool:
        return m["sample"] and m["title"] + ".xlsm" == SAMPLE_FILES[0]

    def _run(self, m: dict, entry: dict, run_id: int, folder: Path, old: str, new: str, clock: dt.datetime, answers: list[str], files: dict[str, bytes]) -> dict:
        source_file = self.shelf.source(m["id"])
        name = re.sub(r'[\\/:*?"<>|]', "_", m["title"]) if m["title"] not in ("old", "new", "before") else "book"          # a macro may use the name of its workbook
        book = folder / (name + (".xlsx" if "before" in files else source_file.suffix))
        book.write_bytes(files["before"] if "before" in files else source_file.read_bytes())
        _check(book)
        _plain(book, folder / "before.xlsx")
        out: dict = {"status": "ok", "old": old, "new": new, "day": clock.date().isoformat(), "error": None, "messages": [], "compare": None, "missed": [], "covered": None}
        done = self.converted(m["id"], entry["name"])
        writes = []
        if new == "python" or not entry["outside"]:
            ran = run_new.run(done.code, done.lines, done.names[entry["name"]], book, folder, clock, answers)
            writes = ran["writes"]
            if new == "python":
                out.update(status=ran["status"], error=ran["error"], messages=ran["messages"], events=ran["events"])
                if ran["status"] == "ok":
                    out.update(self._coverage(m["id"], done, entry, ran["passed"]))
        if new != "python":
            (folder / "new.xlsx").write_bytes(files["new"] if new == "file" else (SAMPLES / RECORDED["rewritten"]).read_bytes())
            _check(folder / "new.xlsx")
        if old == "excel":
            told = run_old.with_excel(entry["name"], entry["module"], Path(shutil.copyfile(source_file, folder / ("excel" + source_file.suffix))), folder)
            if told["status"] != "ok":
                out.update(status="old_" + told["status"], error={"text": told["error"], "at": None})
        elif old in ("file", "recorded"):
            (folder / "old.xlsx").write_bytes(files["old"] if old == "file" else (SAMPLES / RECORDED["after"]).read_bytes())
            _check(folder / "old.xlsx")
        if out["status"] == "ok" and old != "none":
            out["compare"] = compare.compare(folder / "old.xlsx", folder / "new.xlsx", folder / "before.xlsx", writes, self.region(m["id"]))
            out["behind"] = self._behind(m["id"], out["compare"]["diffs"], folder / "old.xlsx")
        for extra in ("new_job.json", "old_job.json", "new_result.json", "old_result.json", book.name):
            (folder / extra).unlink(missing_ok=True)
        self.shelf.save_run(run_id, out)
        for r in self.shelf.runs(m["id"])[10:]:
            self.shelf.drop_run(m["id"], r["id"])
        return {"id": run_id, "entry": entry["name"], "at": self.shelf.runs(m["id"])[0]["at"], **out}

    def _behind(self, macro_id: int, diffs: list[dict], old: Path) -> dict[str, list[str]]:
        """For the lines that wrote cells that differ: which rules in the code have a say in these values?

        A rule comes first when its words stand in the same row as the cell that differs: "C015" next to a wrong discount."""
        macros, _ = self.macros(macro_id)
        lines: dict[str, dict[int, set[str]]] = {}
        book = openpyxl.load_workbook(old, read_only=False)
        for d in diffs:
            if d["at"] and d["at"][1]:
                row = book[d["sheet"]][int(re.search(r"\d+", d["cell"])[0])] if d["sheet"] in book.sheetnames else ()
                lines.setdefault(d["at"][0], {}).setdefault(d["at"][1], set()).update(str(c.value) for c in row if c.value is not None)
        found = self.report(macro_id)["rules"]
        words = {r["key"]: set(re.findall(r'"([^"]+)"', r["code"])) for r in found}
        return {f"{module}:{n}": sorted(keys, key=lambda k: not words[k] & at[n])[:5] for module, at in lines.items() for n, keys in flow.rules_behind(macros.modules, found, module, set(at)).items()}

    def _coverage(self, macro_id: int, done: Result, entry: dict, passed: list[int]) -> dict:
        """Lines that this data never reached. A comparison says nothing about them."""
        macros, _ = self.macros(macro_id)
        reach = self._reachable(entry["name"], macros)
        inside = {(m.name, n) for m in macros.modules for p in m.procs if p.name.lower() in reach for n in range(p.line + 1, p.end)}
        text = done.code.split("\n")
        seen, missed, was = set(passed), {}, set()
        for i, at in done.lines.items():
            code = text[i - 1].strip()
            if tuple(at) not in inside or not code or code.startswith(("#", "def ", "except", "else")):
                continue
            (was.add(tuple(at)) if i in seen else missed.setdefault(tuple(at), i))
        lines = {m.name: m.lines for m in macros.modules}
        gaps = [{"module": a, "line": n, "text": mask(lines[a][n - 1].strip()), "part": (a, n) in was} for a, n in sorted(missed, key=lambda k: ([m.name for m in macros.modules].index(k[0]), k[1]))]
        return {"missed": gaps, "covered": {"passed": len(was - set(missed)), "all": len(was | set(missed))}}

    # -- downloads --------------------------------------------------------------------------------------------------------
    def package(self, macro_id: int, entry: str, lang: str = "en") -> bytes:
        """The new program as files that run without MacroRescue"""
        report = self.report(macro_id, lang)
        if report["locked"]:
            raise AIError("macro_not_allowed")
        if entry not in {e["name"] for e in report["entries"]}:
            raise AIError("macro_no_entry")
        done, t = self.converted(macro_id, entry), Texts(lang)
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("macro.py", done.code)
            z.write(HERE / "vba_runtime.py", "vba_runtime.py")
            z.writestr("requirements.txt", "openpyxl==3.1.5\n")
            z.writestr("run.bat", "@echo off\r\nchcp 65001 >nul\r\nif \"%~1\"==\"\" (\r\n  echo Drop an .xlsx or .xlsm file on this file.\r\n  pause\r\n  exit /b 1\r\n)\r\npy -X utf8 \"%~dp0macro.py\" \"%~1\" \"%~dpn1_new.xlsx\"\r\npause\r\n")
            z.writestr("README.txt", t("package.readme", title=report["title"], entry=entry, n=len(done.problems)).replace("\n", "\r\n"))
        return buffer.getvalue()


def _words(n: Node, teller: Teller) -> str:
    return n.value if n.kind == "Str" else teller.x(n)


def _check(path: Path) -> None:
    """Is this a workbook that can be read?"""
    try:
        with zipfile.ZipFile(path) as z:
            if sum(i.file_size for i in z.infolist()) > 300 * 1024 * 1024:
                raise AIError("doc_too_big", mb=300)
        openpyxl.load_workbook(path, read_only=True).close()
    except AIError:
        raise
    except Exception as exc:  # noqa: BLE001 - whatever is wrong with it, it is not a workbook
        raise AIError("macro_book_unreadable") from exc


def _plain(source_file: Path, target: Path) -> None:
    openpyxl.load_workbook(source_file).save(target)
