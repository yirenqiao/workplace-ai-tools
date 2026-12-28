"""The company's rules that are buried in the code: special customers, rates, closing days, how to round.

They are what gets lost when the author has left. Found by rules in the syntax tree, each with its line.
"""
from __future__ import annotations

import re

from .secret import NAME, mask
from .tell import Teller
from .vba import Node, source, walk

UNITS = {24, 60, 1440, 86400, 3600}           # hours, minutes: arithmetic, not a rule of the company
_ROUND = {"round", "int", "fix", "roundup", "rounddown", "ceiling", "floor", "intdiv"}
_DATES = {"dateserial", "dateadd", "datediff", "weekday"}
_TECHNICAL = re.compile(r"\.(count|row|column|index|type)$|^(ubound|lbound|err|len\(dir|dir|msgbox|vartype|typename)\b", re.I)


def _layout(name: str) -> bool:
    """FIRST_ROW, lngLastCol, 開始行: where something stands is no rule of the company"""
    words = [w.lower() for w in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])", name)]
    return any(w in ("row", "rows", "col", "cols", "column", "columns", "sheet", "sheets") for w in words) or name.lower().endswith(("row", "col", "sheet")) or bool(re.search("行|列|シート", name))


def _meaning(n: Node, loops: set[str]) -> bool:
    """Does this comparison contain a value that somebody decided?"""
    if n.kind != "Bin" or n.op not in ("=", "<>", "<", ">", "<=", ">=", "like"):
        return False
    for a, b in ((n.a, n.b), (n.b, n.a)):
        other = source(a).lower()
        if _TECHNICAL.search(other) or a.kind == "Name" and a.name.lower() in loops or a.kind in ("Str", "Num"):
            continue
        if b.kind == "Str" and b.value.strip():
            return True
        if b.kind == "Num" and (b.value not in (0, 1) or "." in other):
            return b.value != 0
        if b.kind == "Date" or b.kind == "Call" and b.func.kind == "Name" and b.func.name.lower() in ("dateserial", "datevalue", "cdate", "timevalue") and all(x.kind in ("Num", "Str") for _, x in b.args):
            return True
        if b.kind == "Un" and b.x.kind == "Num" and b.x.value != 1:
            return True
        if a.kind == "Call" and a.func.kind == "Name" and a.func.name.lower() == "instr":
            return any(z.kind == "Str" for _, z in a.args[-2:])
    return False


def _parts(n: Node):
    """The single comparisons of a condition"""
    if n.kind == "Bin" and n.op in ("and", "or"):
        yield from _parts(n.a)
        yield from _parts(n.b)
    elif n.kind == "Paren" or n.kind == "Un" and n.op == "not":
        yield from _parts(n.x)
    else:
        yield n


def find(teller: Teller) -> list[dict]:
    out: list[dict] = []
    macros, t = teller.macros, teller.t

    def comment(module, line: int, proc: str) -> str:
        """What the author wrote next to it, in the line above, or above the whole procedure"""
        def above(n: int) -> str:
            return module.comments.get(n - 1, "") if n > 1 and module.lines[n - 2].strip()[:1] == "'" else ""
        start = next((p.line for p in module.procs if p.name == proc and p.what == "function"), 0)
        return next((c for c in (module.comments.get(line, ""), above(line), above(start) if start and line > start else "") if re.search(r"\w", c)), "")

    def add(kind: str, module, proc: str, line: int, text: str, then: list[str] = (), core: str = "", asks: list = ()) -> None:
        """core: the words of the expression alone, to see whether a condition already says them. asks: (sheet, column, value) that the condition looks for"""
        for o in out:
            if o["kind"] == kind and o["text"] == text and o["then"] == list(then):
                o["lines"].append({"module": module.name, "line": line})
                return
        out.append({"kind": kind, "text": text, "then": list(then), "module": module.name, "proc": proc, "line": line, "lines": [{"module": module.name, "line": line}], "comment": comment(module, line, proc), "code": mask(module.lines[line - 1].strip()), "core": core or text, "asks": list(asks)})

    for m in macros.modules:
        for c in m.consts:
            if c.value.kind in ("Num", "Str", "Date", "Un", "Bin") and not NAME.search(c.name) and not _layout(c.name) and not (c.value.kind == "Str" and c.value.value in teller.macros.sheets.values()):
                used = [n.line for p in m.procs for s in walk(p.body) if s.kind not in ("Name",) for n in [s] if _uses(s, c.name)]
                add("constant", m, "", c.line, t("rule.constant", a=c.name, b=teller.secret(c.name, c.value)), [t("rule.used_in", a=", ".join(str(u) for u in sorted(set(used))[:8]))] if used else [t("rule.unused")])
        for p in m.procs:
            told = teller.proc(p.name)
            loops = {s.var.name.lower() for s in walk(p.body) if s.kind in ("For", "ForEach") and s.var.kind == "Name"}
            skip = _in_places(p.body)
            singles = _single_values(p.body) - {z.name.lower() for z in walk(p.body) if z.kind == "Name" and id(z) in skip}
            in_rounding = {id(z) for c in walk(p.body) if c.kind == "Call" and c.func.kind in ("Name", "Member") and c.func.name.lower() in _ROUND for _, a in c.args for z in walk(a)}
            for s in walk(p.body):
                if s.kind == "Const" and s.value.kind in ("Num", "Str"):
                    add("constant", m, p.name, s.line, t("rule.constant", a=s.name, b=teller.secret(s.name, s.value)))
                elif s.kind == "Let" and s.target.kind == "Name" and s.target.name.lower() in singles and s.target.name.lower() not in loops and not _layout(s.target.name):
                    v = s.value
                    if v.kind == "Num" and (isinstance(v.value, float) or v.value >= 3) or v.kind == "Str" and len(v.value) > 1:
                        add("constant", m, p.name, s.line, t("rule.constant", a=s.target.name, b=teller.secret(s.target.name, v)))
                if s.kind == "If":
                    for cond, _, line in s.branches:
                        if any(_meaning(x, loops) for x in _parts(cond)):
                            add("condition", m, p.name, line, _step_text(told, line), _after(told, line), asks=_values(teller, cond))
                elif s.kind == "Select":
                    for _, _, line in s.cases:
                        tests = [x for ts, _, ln in s.cases if ln == line for tst in ts for x in tst if isinstance(x, Node)]
                        if any(x.kind in ("Str", "Num", "Date") for x in tests) or s.value.kind == "Bool" and any(_meaning(y, loops) for x in tests for y in _parts(x)):
                            text = _step_text(told, line)
                            add("condition", m, p.name, line, text if s.value.kind == "Bool" else t("rule.case", a=teller._named(s.value), b=text), _after(told, line))
                elif s.kind == "Bin" and s.op in ("*", "/", "+", "-") and id(s) not in skip and id(s) not in in_rounding:
                    for z in (s.a, s.b):
                        if z.kind == "Num" and z.value not in UNITS and (isinstance(z.value, float) or z.value >= 3) and not (s.op == "/" and z.value in (100, 1000)):
                            add("number", m, p.name, s.line, t("rule.number", a=f"{z.value:g}", b=teller.x(s)), core=teller.x(s))
                elif s.kind == "Call" and s.func.kind in ("Name", "Member") and id(s) not in skip:
                    low = s.func.name.lower()
                    if low in _ROUND and s.args and low not in teller.procs:
                        add("rounding", m, p.name, s.line, teller.x(s))
                    elif low in _DATES and s.args:
                        add("date", m, p.name, s.line, teller.x(s))
                    elif low == "array" and len([1 for _, a in s.args if a.kind == "Str"]) >= 3 and not _is_heading(p.body, s):
                        add("list", m, p.name, s.line, teller.x(s))
    told = [x for r in out if r["kind"] == "condition" for x in [r["text"], *r["then"]]]          # the condition already says it
    out = [r for r in out if r["kind"] not in ("rounding", "number", "date") or not any(r["core"] in x for x in told)]
    out.sort(key=lambda r: ([x.name for x in macros.modules].index(r["module"]), r["line"]))
    for i, r in enumerate(out, 1):
        r["n"] = i
        del r["core"]
    return out


def _values(teller: Teller, cond: Node) -> list[tuple[str, int, str]]:
    """The texts that a condition compares with a column: [(“Sales lines”, 3, “C015”)]"""
    return [(sheet, col, b.value) for x in _parts(cond) if x.kind == "Bin" and x.op == "=" for a, b in ((x.a, x.b), (x.b, x.a)) if b.kind == "Str" and b.value and (where := teller.source_of(a))[1] for sheet, col, _ in [where]]


def _uses(s: Node, name: str) -> bool:
    """Is the name used directly in this statement (not in a block below it)?"""
    if s.kind not in ("Let", "Set", "Do1", "Dim", "ReDim", "If", "Select", "For", "Do", "ForEach"):
        return False
    parts = [v for k, v in s.d.items() if isinstance(v, Node)] + ([c for c, _, _ in s.branches] if s.kind == "If" else [])
    return any(n.kind == "Name" and n.name.lower() == name.lower() for p in parts for n in walk(p))


def _single_values(body: list[Node]) -> set[str]:
    count: dict[str, int] = {}
    for s in walk(body):
        if s.kind in ("Let", "For") and (s.get("target") or s.get("var")).kind == "Name":
            low = (s.get("target") or s.get("var")).name.lower()
            count[low] = count.get(low, 0) + 1
    return {k for k, n in count.items() if n == 1}


def _in_places(body: list[Node]) -> set[int]:
    """Expressions that only say where a cell is, or a colour"""
    out: set[int] = set()
    for c in walk(body):
        if c.kind == "Call" and c.func.kind in ("Name", "Member") and c.func.name.lower() in ("cells", "range", "offset", "resize", "columns", "rows", "rgb", "array", "worksheets", "sheets", "end"):
            for _, a in c.args:
                out.update(id(z) for z in walk(a))
        elif c.kind == "For":
            for part in (c.start, c.stop, c.step):
                if part is not None:
                    out.update(id(z) for z in walk(part))
    return out


def _is_heading(body: list[Node], call: Node) -> bool:
    return any(s.kind == "Let" and s.value is call and s.target.kind != "Name" for s in walk(body))


def _step_text(told, line: int) -> str:
    return next((s["text"] for s in told.steps if s["line"] == line and s["kind"] == "if"), "")


def _after(told, line: int, most: int = 3) -> list[str]:
    """What happens in this branch"""
    out, at = [], next((i for i, s in enumerate(told.steps) if s["line"] == line and s["kind"] == "if"), None)
    if at is None:
        return out
    looks = []
    for s in told.steps[at + 1:]:
        if s["depth"] <= told.steps[at]["depth"]:
            break
        if s["kind"] in ("step", "outside", "warn", "unknown"):
            out.append(s["text"])
        elif s["kind"] == "look":
            looks.append(s["text"])
        if len(out) == most:
            break
    return out or looks[:most]
