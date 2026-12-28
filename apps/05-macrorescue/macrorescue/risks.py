"""What can go wrong with this macro, and what the person who takes over has to look at. Rules only, with lines."""
from __future__ import annotations

import difflib
import re

from ai_core import pii

from .convert import OUTSIDE, Result
from .extract import Macros
from .secret import NAME
from .vba import Node, source, walk

_PATH = re.compile(r"^(?:[A-Za-z]:\\|\\\\[^\\]+\\)")
ORDER = {"high": 0, "mid": 1, "low": 2}


def find(macros: Macros, result: Result) -> list[dict]:
    out: list[dict] = []

    def add(code: str, level: str, module, line: int, proc: str = "", **params) -> None:
        for o in out:
            if o["code"] == code and o["module"] == module.name and o["params"] == params and (o["proc"] == proc or code in ("sort_kana", "bankers", "declare32", "path")):
                if line not in o["lines"]:
                    o["lines"].append(line)
                return
        out.append({"code": code, "level": level, "module": module.name, "line": line, "lines": [line], "proc": proc, "params": params})

    called = {n.name.lower() for m in macros.modules for p in m.procs for n in walk(p.body) if n.kind == "Name" and n.name.lower() != p.name.lower()}
    started = {b["macro"].lower() for b in macros.buttons} | {k.lower() for k in macros.shortcuts}
    for m in macros.modules:
        for c in m.consts:
            if NAME.search(c.name) and c.value.kind == "Str" and c.value.value:
                add("password", "high", m, c.line)
        for d in m.declares:
            if "ptrsafe" not in m.lines[d.line - 1].lower():
                add("declare32", "high", m, d.line)
        old = [n for n, c in sorted(m.comments.items()) if m.lines[n - 1].strip()[:1] == "'" and re.match(r"(?:If .+ Then|Set \w+ = |For \w+ = |End (?:If|Sub)|Next\b|Dim \w+|\w+(?:\.\w+|\(.*\))+ = )", c)]
        if len(old) >= 3:
            add("old_code", "low", m, old[0], n=len(old))
        for p in m.procs:
            _procedure(m, p, add, macros.region == "ja-JP")
            if p.private and p.what == "sub" and p.name.lower() not in called | started and m.kind == "standard":
                add("unused", "low", m, p.line, p.name, a=p.name)
        _undeclared(m, add, macros)
    for q in result.problems:
        if q.kind == "outside" and not q.what.startswith("@member"):
            m = next(x for x in macros.modules if x.name == q.module)
            add("outside", "mid", m, q.line, q.proc, a=q.what)
    out.sort(key=lambda r: (ORDER[r["level"]], r["code"], r["line"]))
    return out


def _procedure(m, p: Node, add, japan: bool) -> None:
    name = p.name
    words = source_of(m, p).lower()
    integers = {v["name"].lower() for s in walk(p.body) if s.kind == "Dim" for v in s.vars if v["type"].lower() == "integer"} | {v["name"].lower() for d in m.vars for v in d.vars if v["type"].lower() == "integer"}
    off: dict[str, int] = {}
    on: set[str] = set()
    alerts = 0
    for s in walk(p.body):
        k = s.kind
        if k == "OnError" and s.mode == "next":
            add("error_hidden", "low" if "err.number" in words or "is nothing" in words else "high", m, s.line, name)
        elif k == "Str":
            if _PATH.match(s.value):
                add("path", "mid", m, s.line, name, a=s.value[:60])
            elif any(f.type in (pii.EMAIL, pii.PHONE, pii.ADDRESS) for f in pii.find_spans(s.value)):
                add("personal", "mid", m, s.line, name)
        elif k == "Call" and s.func.kind in ("Name", "Member"):
            low = s.func.name.lower()
            if low == "round" and not source(s.func).lower().startswith(("worksheetfunction", "application.")):
                add("bankers", "mid", m, s.line, name)
            elif low in ("sort", "apply") and japan:
                add("sort_kana", "mid", m, s.line, name)
            elif low == "datediff" and s.args and s.args[0][1].kind == "Str" and s.args[0][1].value.lower() in ("yyyy", "m"):
                add("years_counted" if s.args[0][1].value.lower() == "yyyy" else "months_counted", "mid", m, s.line, name)
            elif low in ("protect", "unprotect") and any(a.kind == "Str" and a.value for _, a in s.args[:1]) or any((n or "").lower() == "password" and a.kind == "Str" and a.value for n, a in s.args):
                add("password", "high", m, s.line, name)
            elif low == "delete" and alerts and "sheets" in source(s.func).lower():
                add("silent_delete", "mid", m, s.line, name)
            if s.func.kind == "Name" and low in ("cells", "range", "rows", "columns") and m.kind == "standard":
                add("active_sheet", "mid", m, s.line, name)
            if low == "range" and s.args and s.args[0][1].kind == "Str" and (r := re.fullmatch(r"\$?[A-Z]+\$?(\d+):\$?[A-Z]+\$?(\d+)", s.args[0][1].value.upper())) and int(r[2]) - int(r[1]) >= 90 and int(r[2]) < 60000:
                add("fixed_range", "mid", m, s.line, name, a=s.args[0][1].value)
        elif k == "Name" and s.name.lower() in ("activesheet", "selection", "activecell"):
            add("active_sheet", "mid", m, s.line, name)
        elif k == "For":
            if s.stop.kind == "Num" and s.stop.value >= 90 and re.search(r"\b(cells|range|rows)\(\s*" + re.escape(source(s.var).lower()), words):
                add("fixed_range", "mid", m, s.line, name, a=str(s.stop.value))
            if source(s.var).lower() in integers and s.stop.kind not in ("Num",):
                add("integer_row", "mid", m, s.line, name, a=source(s.var))
        elif k == "Let":
            t = source(s.target).lower()
            if not japan and _day_first(s.value) and s.target.kind != "Name" and re.search(r"\b(?:cells|range|offset|activecell|resize)\b", t) and not t.endswith("numberformat"):
                add("date_text", "high", m, s.line, name)
            if t.startswith("application.") and t.split(".")[1] in ("displayalerts", "enableevents", "screenupdating", "calculation"):
                what = t.split(".")[1]
                is_off = s.value.kind == "Bool" and not s.value.value or source(s.value).lower() == "xlcalculationmanual"
                if is_off:
                    off.setdefault(what, s.line)
                    alerts = alerts or what == "displayalerts"
                else:
                    on.add(what)
            if s.target.kind == "Name" and NAME.search(s.target.name) and s.value.kind == "Str" and s.value.value:
                add("password", "high", m, s.line, name)
            if s.target.kind == "Name" and s.target.name.lower() in integers and re.search(r"\.row\b|\.count\b", source(s.value).lower()):
                add("integer_row", "mid", m, s.line, name, a=s.target.name)
        elif k == "Const" and NAME.search(s.name) and s.value.kind == "Str":
            add("password", "high", m, s.line, name)
    for what, line in off.items():
        if what not in on and what in ("enableevents", "calculation"):
            add("left_off", "mid", m, line, name, a={"enableevents": "EnableEvents", "calculation": "Calculation"}[what])


def _day_first(n: Node) -> bool:
    """Format(x, "dd/mm/yyyy"): Excel reads such a text month first when a macro puts it into a cell"""
    return n.kind == "Call" and n.func.kind in ("Name", "Member") and n.func.name.lower().rstrip("$") == "format" and len(n.args) > 1 and n.args[1][1].kind == "Str" and bool(re.fullmatch(r"dd?[/-]mm?[/-]yy(?:yy)?|short date", n.args[1][1].value, re.I))


def _undeclared(m, add, macros: Macros) -> None:
    """Names without Dim. One that is used a single time and looks like another one is probably a typing error."""
    from .convert import Converter, _Scope
    if "explicit" in m.options:
        return
    c = Converter(macros.modules, macros.sheets)
    c._collect()
    c.module = m
    first, n_all = 0, 0
    for p in m.procs:
        c.s = _Scope(p)
        declared = {v["name"].lower() for s in walk(p.body) if s.kind == "Dim" for v in s.vars} | {q["name"].lower() for q in p.params} | {s.name.lower() for s in walk(p.body) if s.kind == "Const"}
        uses: dict[str, list[tuple[str, int]]] = {}
        for n in walk(p.body):
            if n.kind == "Name" and n.name.lower() not in declared and c._is_new_name(n.name.lower()) and n.name.lower() != p.name.lower() and n.name.lower() not in OUTSIDE:
                uses.setdefault(n.name.lower(), []).append((n.name, n.line))
        every = declared | set(c.g_names) | set(uses)
        for low, where in uses.items():
            near = difflib.get_close_matches(low, every - {low}, 1, .72) if len(low) > 2 else []
            if len(where) == 1 and near:
                add("typo", "high", m, where[0][1], p.name, a=where[0][0], b=near[0])
            else:
                first, n_all = first or where[0][1], n_all + 1
    if n_all:
        add("no_explicit", "low", m, first, n=n_all)


def source_of(m, p: Node) -> str:
    return "\n".join(m.lines[p.line - 1:p.end])
