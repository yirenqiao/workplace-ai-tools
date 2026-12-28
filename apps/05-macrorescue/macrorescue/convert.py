"""VBA -> Python, by fixed rules. The result keeps the order and the names of the old macro, so that both can be read side
by side, and it runs with ``vba_runtime``.

No model is involved. What the rules do not know is not approximated: the line becomes ``not_converted(...)``, stops the
new program there and is listed for the person who takes over.
"""
from __future__ import annotations

import builtins
import datetime as dt
import inspect
import keyword
import re
from dataclasses import dataclass, field

from . import vba_runtime as rt
from .vba import Module, Node, children, source, us_date, walk

NUMBERS = ("int", "float")
SCALARS = {"integer": "int", "long": "int", "longlong": "int", "longptr": "int", "byte": "int", "double": "float", "single": "float", "currency": "float", "decimal": "float", "string": "str", "boolean": "bool", "date": "date"}
CASTS = {"integer": "CInt", "long": "CLng", "longlong": "CLng", "longptr": "CLng", "byte": "CByte", "double": "CDbl", "single": "CSng", "currency": "CCur", "decimal": "CDbl", "string": "text", "boolean": "CBool", "date": "CDate"}
START = {"int": "0", "float": "0.0", "str": '""', "bool": "False", "date": "from_serial(0)", "var": "None"}
OBJECTS = {"range": "Range", "worksheet": "Sheet", "workbook": "Book", "dictionary": "Dict", "scripting.dictionary": "Dict", "collection": "Coll", "sheets": "Sheets", "worksheets": "Sheets", "object": "obj", "variant": "var", "excel.range": "Range", "excel.worksheet": "Sheet", "excel.workbook": "Book"}
CLASSES = {"Range": rt.Range, "Sheet": rt.Sheet, "Book": rt.Book, "Dict": rt.Dictionary, "Coll": rt.Collection, "Sheets": rt.Sheets, "App": rt.Application, "Interior": rt.Interior, "Font": rt.Font_, "Borders": rt.Borders, "Areas": rt._List,
           "SheetSort": rt._SheetSort, "Tab": rt.Tab_, "Validation": rt.Validation_, "Page": rt._Accept, "Window": rt._Window, "Comment": rt._CommentBox, "Names": rt._Names, "Err": rt._Err, "Debug": rt._Debug}
# type of what a member gives back; everything else that is known is "var"
MEMBERS = {
    "Range": {"row": "int", "column": "int", "count": "int", "countlarge": "int", "address": "str", "text": "str", "numberformat": "str", "numberformatlocal": "str", "hasformula": "bool", "mergecells": "bool", "hidden": "bool", "columnwidth": "float", "rowheight": "float", "width": "float", "height": "float", "horizontalalignment": "int", "verticalalignment": "int", "wraptext": "bool",
              **{k: "Range" for k in ("cells", "rows", "columns", "range", "offset", "resize", "end", "currentregion", "entirerow", "entirecolumn", "item", "specialcells", "mergearea", "find", "findnext")}, "interior": "Interior", "font": "Font", "borders": "Borders", "worksheet": "Sheet", "parent": "Sheet", "areas": "Areas", "validation": "Validation", "comment": "Comment", "addcomment": "Comment"},
    "Sheet": {"name": "str", "codename": "str", "index": "int", "visible": "int", "range": "Range", "cells": "Range", "rows": "Range", "columns": "Range", "usedrange": "Range", "next": "Sheet", "previous": "Sheet", "parent": "Book", "sort": "SheetSort", "tab": "Tab", "pagesetup": "Page", "autofiltermode": "bool", "filtermode": "bool"},
    "Book": {"name": "str", "path": "str", "fullname": "str", "worksheets": "Sheets", "sheets": "Sheets", "activesheet": "Sheet", "saved": "bool", "names": "Names"},
    "App": {"activesheet": "Sheet", "activeworkbook": "Book", "thisworkbook": "Book", "selection": "Range", "activecell": "Range", "range": "Range", "cells": "Range", "rows": "Range", "columns": "Range", "worksheets": "Sheets", "sheets": "Sheets", "union": "Range", "intersect": "Range", "worksheetfunction": "WF", "activewindow": "Window", "version": "str"},
    "Sheets": {"count": "int", "add": "Sheet", "item": "Sheet"}, "Dict": {"count": "int", "exists": "bool", "keys": "Array", "items": "Array"}, "Coll": {"count": "int"}, "Areas": {"count": "int", "item": "Range"}, "SheetSort": {"sortfields": "SheetSort"},
    "Interior": {"color": "int", "colorindex": "int"}, "Font": {"color": "int", "colorindex": "int", "bold": "bool", "size": "float", "name": "str"}, "Borders": {"linestyle": "int"}, "Err": {"number": "int", "description": "str", "source": "str"}, "Comment": {"text": "str"},
}
CALLED = {"Range": "Range", "Sheets": "Sheet", "Borders": "Borders", "Areas": "Range"}          # x(...) on such an object
GLOBAL_OBJECTS = {"range", "cells", "rows", "columns", "activesheet", "selection", "activecell", "worksheets", "sheets", "thisworkbook", "activeworkbook", "union", "intersect", "worksheetfunction", "activewindow", "evaluate", "calculate", "names"}
RESULT = {**{f: "str" for f in ("Left", "Right", "Mid", "Replace", "Trim", "LTrim", "RTrim", "UCase", "LCase", "Space", "String", "StrReverse", "Chr", "ChrW", "StrConv", "Hex", "Oct", "Str", "CStr", "Format", "FormatNumber", "FormatDateTime", "FormatPercent", "FormatCurrency", "Join", "TypeName", "WeekdayName", "MonthName", "InputBox")},
          **{f: "int" for f in ("Len", "LenB", "InStr", "InStrRev", "Asc", "AscW", "CInt", "CLng", "CByte", "Sgn", "Year", "Month", "Day", "Hour", "Minute", "Second", "Weekday", "DateDiff", "DatePart", "LBound", "UBound", "VarType", "RGB", "QBColor", "StrComp", "MsgBox", "DoEvents")},
          **{f: "float" for f in ("CDbl", "CSng", "CCur", "CDec", "Val", "Sqr", "Exp", "Log", "Timer", "Abs", "Int", "Fix", "Round")}, **{f: "bool" for f in ("CBool", "IsNumeric", "IsDate", "IsEmpty", "IsNull", "IsError", "IsArray", "IsObject", "IsMissing")},
          **{f: "date" for f in ("CDate", "Now", "Date", "Time", "DateSerial", "TimeSerial", "DateValue", "TimeValue", "DateAdd")}, **{f: "Array" for f in ("Array", "Split", "Filter")}}
FUNCTIONS = {n.lower(): n for n in [*RESULT, "IIf", "Choose", "Switch", "CVErr", "Rnd", "Randomize", "Beep"]}
CONSTANTS = {n.lower(): n for n in dir(rt) if re.match(r"(xl|vb)[A-Z]|BinaryCompare|TextCompare", n)}
OUTSIDE = {"shell", "kill", "filecopy", "mkdir", "rmdir", "chdir", "chdrive", "dir", "environ", "getobject", "fileexists", "freefile", "filelen", "filedatetime", "getattr", "setattr", "appactivate", "sendkeys", "savesetting", "getsetting", "deletesetting", "curdir", "eof", "lof", "loadpicture"}
_EVAL_WF = {"counta", "count", "countif", "countifs", "sum", "sumif", "sumifs", "average", "round", "roundup", "rounddown", "match", "small", "large", "rank", "median", "sumproduct", "networkdays"}
_TAKEN = {n for n in dir(rt) if not n.startswith("_")} | set(keyword.kwlist) | {"print", "range", "min", "max", "float", "int", "str", "global_"}


class Unsupported(Exception):
    """This statement cannot be converted. kind: outside | unknown"""

    def __init__(self, what: str, kind: str = "unknown"):
        super().__init__(what)
        self.what, self.kind = what, kind


@dataclass
class Problem:
    line: int
    kind: str           # outside | unknown | syntax
    what: str
    text: str
    proc: str = ""
    module: str = ""


@dataclass
class Result:
    code: str = ""
    lines: dict[int, tuple[str, int]] = field(default_factory=dict)          # python line -> (module, VBA line)
    problems: list[Problem] = field(default_factory=list)
    names: dict[str, str] = field(default_factory=dict)          # VBA procedure -> python function
    statements: int = 0


@dataclass
class X:
    """An expression in Python: its text, its type, and whether it needs brackets inside another one."""
    code: str
    type: str = "var"
    atom: bool = True


def _q(s: str) -> str:
    return repr(s) if "\\" in repr(s) or '"' in s else f'"{s}"'


def _label(s: str) -> str:
    """A name from the file inside a comment or a docstring. Quotes and line breaks could end it and start a program."""
    return re.sub(r"[^\w .()\-]", "_", s)[:80]


def _wrap(x: X) -> str:
    return x.code if x.atom else f"({x.code})"


def _real(cls: type, name: str) -> str | None:
    """The spelling of a member in the runtime. VBA does not care about capitals, Python does."""
    low = name.lower()
    names = [n for n in dir(cls) if not n.startswith("_") and n.lower() == low]
    return next((n for n in names if n[0].isupper()), None)


class _Scope:
    """One procedure while it is being written."""

    def __init__(self, proc: Node):
        self.proc = proc
        self.names: dict[str, str] = {}         # lower -> python name
        self.types: dict[str, str] = {}
        self.declared: dict[str, str] = {}          # lower -> VBA type
        self.params: set[str] = set()
        self.statics: set[str] = set()
        self.assigned: set[str] = set()
        self.globals: set[str] = set()
        self.arrays: dict[str, str] = {}            # lower -> python text of the start value of an element
        self.back: list[str] = []           # ByRef parameters that change


class Converter:
    def __init__(self, modules: list[Module], sheets: dict[str, str] | None = None, region: str = "en-GB"):
        """sheets: code name -> name of the sheet. region: see vba_runtime.REGIONS"""
        self.region = region if region in rt.REGIONS else "en-GB"
        self.modules, self.sheets = modules, {k.lower(): k for k in sheets or {}}
        self.result = Result()
        self.out: list[tuple[str, tuple[str, int] | None]] = []
        self.procs: dict[str, tuple[Module, Node]] = {}
        self.pynames: dict[str, str] = {}
        self.g_names: dict[str, str] = {}           # variables and constants of the modules
        self.g_types: dict[str, str] = {}
        self.g_declared: dict[str, str] = {}
        self.g_arrays: dict[str, str] = {}
        self.types: dict[str, Node] = {}
        self.enums: dict[str, tuple[str, str]] = {}
        self.outside_names: set[str] = {d.name.lower() for m in modules for d in m.declares}
        self.back: dict[str, list[str]] = {}
        self.rtypes: dict[str, str] = {}
        self.s: _Scope | None = None
        self.module = modules[0] if modules else Module("Module1")
        self.withs: list[X] = []
        self.loops: list[dict] = []
        self.next_mode: str = ""            # "" | ignoring() text while On Error Resume Next is active
        self.fold = False
        self.temp = 0

    # ---------------------------------------------------------------- the file
    def convert(self, entry: str = "", title: str = "") -> Result:
        self._collect()
        for m in self.modules:
            for p in m.procs:
                self.back[p.name.lower()] = self._changed_params(p)
        for _ in range(2):          # a parameter can be handed on
            for m in self.modules:
                for p in m.procs:
                    self.back[p.name.lower()] = self._changed_params(p)
        head = ['"""' + (_label(title) or "A program made from an Excel macro"), "", "MacroRescue converted it from VBA by fixed rules, without AI.", "The number after # at the end of a line is the line of the old VBA.", '"""', "from vba_runtime import *  # noqa: F403", "",
                f'app.region = "{self.region}"          # the regional settings of the old PC: {"year first, ¥" if self.region == "ja-JP" else "day first, £" if self.region == "en-GB" else "month first, $"}. Possible: {", ".join(rt.REGIONS)}']
        self.out = [(h, None) for h in head]
        body: list[tuple[str, tuple[str, int] | None]] = []
        self.out, saved = body, self.out
        self._globals()
        for m in self.modules:
            self.module = m
            self.fold = "compare text" in m.options
            if len(self.modules) > 1 and m.procs:
                self._line("")
                self._line("")
                self._line(f"# ================ {_label(m.name)}")
            for p in m.procs:
                self._proc(p)
        start = entry if entry.lower() in self.procs else next((p.name for m in self.modules for p in m.procs if not p.params and p.what == "sub"), "")
        if start:
            for t in ("", "", 'if __name__ == "__main__":', f"    main({self.pynames[start.lower()]})"):
                self._line(t)
        self.out = saved + body
        r = self.result
        r.code = "\n".join(t for t, _ in self.out) + "\n"
        r.lines = {i: where for i, (_, where) in enumerate(self.out, 1) if where}
        r.names = {p.name: self.pynames[p.name.lower()] for m in self.modules for p in m.procs}
        r.problems += [Problem(u.line, "syntax", "", u.text, "", m.name) for m in self.modules for u in m.unknown]
        r.problems.sort(key=lambda p: (p.module, p.line))
        return r

    def _collect(self) -> None:
        used: set[str] = set()
        for m in self.modules:
            for p in m.procs:
                low = p.name.lower()
                if low in self.procs:
                    continue
                name = self._safe(p.name)
                while name in used:
                    name += "_"
                used.add(name)
                self.procs[low], self.pynames[low] = (m, p), name
                self.rtypes[low] = "Array" if p.get("rarray") else SCALARS.get(p.rtype.lower(), OBJECTS.get(p.rtype.lower(), "var"))
            for t in m.types:
                self.types[t.name.lower()] = t
            for e in m.enums:
                last = -1
                for n, v in e.items:
                    last = v.value if v is not None and v.kind == "Num" else last + 1
                    self.enums[n.lower()] = (n, str(last))
        for m in self.modules:
            for c in m.consts:
                self.g_names[c.name.lower()] = self._fresh(c.name, used)
                self.g_types[c.name.lower()] = SCALARS.get(c.type.lower(), "") or self._literal_type(c.value)
            for d in m.vars:
                for v in d.vars:
                    low = v["name"].lower()
                    self.g_names[low] = self._fresh(v["name"], used)
                    self.g_declared[low] = v["type"].lower()
                    self.g_types[low] = "Array" if v["dims"] is not None else self._declared_type(v["type"])
                    if v["dims"] is not None:
                        self.g_arrays[low] = self._element_start(v["type"])

    def _fresh(self, name: str, used: set[str]) -> str:
        n = self._safe(name)
        while n in used:
            n += "_"
        used.add(n)
        return n

    def _helper(self, base: str) -> str:
        """A name for something in between that the macro does not use itself"""
        while True:
            self.temp += 1
            name = f"{base}{self.temp}"
            if name not in {*self.s.names.values(), *self.g_names.values(), *self.pynames.values()}:
                return name

    @staticmethod
    def _safe(name: str) -> str:
        n = re.sub(r"[^\w]", "_", name)
        if n in _TAKEN or n in dir(builtins):
            n += "_"
        return n if n.isidentifier() else "v_" + n

    def _declared_type(self, t: str) -> str:
        low = t.lower()
        return SCALARS.get(low) or OBJECTS.get(low) or ("Type:" + low if low in self.types else "var" if not low else "int" if any(low == e.name.lower() for m in self.modules for e in m.enums) else "obj")

    @staticmethod
    def _literal_type(x: Node) -> str:
        return {"Num": "int" if isinstance(x.get("value"), int) else "float", "Str": "str", "Bool": "bool", "Date": "date"}.get(x.kind, "var")

    def _element_start(self, t: str) -> str:
        low = t.lower()
        return self._type_name(low) if low in self.types else START.get(SCALARS.get(low, "var"), "None")

    def _type_name(self, low: str) -> str:
        return self._safe(self.types[low].name)

    def _statics(self, p: Node) -> None:
        """Static keeps its value until the next call: a variable next to the function"""
        for n in walk(p.body):
            if n.kind == "Dim" and n.get("static"):
                for v in n.vars:
                    low = v["name"].lower()
                    start = self._new_array(v) if v["dims"] is not None else self._new_object(v) if v["new"] else START.get(self.s.types[low], "None" if self.s.types[low] == "var" else "Nothing")
                    self._line(f"{self.s.names[low]} = {start}", n.line)

    def _globals(self) -> None:
        for t in self.types.values():
            self._line("")
            self._line("")
            self._line(f"class {self._safe(t.name)}:", t.line)
            self._line('    """Type: several values kept together"""')
            self._line("    def __init__(self):")
            for f in t.fields:
                low = f["type"].lower()
                start = f"{self._type_name(low)}()" if low in self.types else START.get(SCALARS.get(low, "var"), "None")
                self._line(f"        self.{self._safe(f['name'])} = {start if f['dims'] is None else self._new_array(f)}")
        self.s = _Scope(Node("Proc", 0, name="", params=[], body=[]))
        for m in self.modules:
            self.module = m
            for c in m.consts:
                try:
                    self._line(f"{self.g_names[c.name.lower()]} = {self.x(c.value).code}", c.line)
                except Unsupported as exc:
                    self._problem(c, exc, f"Const {c.name}")
                    self._line(f"{self.g_names[c.name.lower()]} = None", c.line)
            for d in m.vars:
                for v in d.vars:
                    low = v["name"].lower()
                    start = self._new_array(v) if v["dims"] is not None else f"{self._type_name(v['type'].lower())}()" if v["type"].lower() in self.types else self._new_object(v) if v["new"] else START.get(self.g_types[low], "Nothing")
                    self._line(f"{self.g_names[low]} = {start}", d.line)
        self.s = None

    def _new_object(self, v: dict) -> str:
        kind = OBJECTS.get(v["type"].lower())
        if kind not in ("Dict", "Coll"):
            raise Unsupported(f"New {v['type']}", "outside")
        return {"Dict": "Dictionary()", "Coll": "Collection()"}[kind]

    def _new_array(self, v: dict) -> str:
        fill = self._element_start(v["type"])
        if not v["dims"]:
            return "new_array((0, -1), fill=" + ("None" if fill == "None" else fill) + ")"
        base = 1 if "base 1" in self.module.options else 0
        bounds = ", ".join(f"({self.x(a).code if a is not None else base}, {self.x(b).code})" for a, b in v["dims"])
        return f"new_array({bounds}{'' if fill == 'None' else ', fill=' + fill})"

    # ---------------------------------------------------------------- writing lines
    def _line(self, text: str, line: int = 0, indent: int = 0) -> None:
        where = (self.module.name, line) if line else None
        self.out.append(("    " * indent + text + (f"  # {line}" if line and text else ""), where))

    def _problem(self, node: Node, exc: Unsupported, text: str = "") -> None:
        self.result.problems.append(Problem(node.line, exc.kind, exc.what, text or self._text(node), self.s.proc.name if self.s else "", self.module.name))

    def _text(self, node: Node) -> str:
        if node.kind == "Unknown":
            return node.text
        ls = self.module.lines
        out = ls[node.line - 1].strip() if 0 < node.line <= len(ls) else ""
        i = node.line
        while re.search(r"(?:^|\s)_$", out) and i < len(ls):
            out = out[:-1].rstrip() + " " + ls[i].strip()
            i += 1
        return out

    # ---------------------------------------------------------------- one procedure
    def _proc(self, p: Node) -> None:
        s = self.s = _Scope(p)
        self.withs, self.loops, self.next_mode, self.temp = [], [], "", 0
        low = p.name.lower()
        if self.procs[low][1] is not p:
            self.result.problems.append(Problem(p.line, "unknown", "@same_name|", p.name, p.name, self.module.name))
            return
        self._declare(p)
        self._infer(p)
        s.back = self.back[low]
        params = []
        for q in p.params:
            name = s.names[q["name"].lower()]
            if q["many"]:
                params.append("*" + name)
            elif q["optional"]:
                kind = SCALARS.get(q["type"].lower())
                params.append(f"{name}={self.x(q['default']).code if q['default'] is not None else START[kind] if kind else 'Missing'}")
            else:
                params.append(name)
        self._line("")
        self._line("")
        self._statics(p)
        self._line(f"def {self.pynames[low]}({', '.join(params)}):", p.line)
        self._line(f'"""Old macro: {_label(p.name)} in {_label(self.module.name)}, lines {p.line}-{p.end}"""', 0, 1)
        if s.globals:
            self._line("global " + ", ".join(sorted(s.names[g] if g in s.statics else self.g_names.get(g, g) for g in s.globals)), 0, 1)
        for q in p.params:
            if q["many"]:
                n = s.names[q["name"].lower()]
                self._line(f"{n} = Array(*{n})", p.line, 1)
        if p.what != "sub":
            t = SCALARS.get(p.rtype.lower(), "var" if OBJECTS.get(p.rtype.lower(), "var") == "var" else "")
            self._line(f"result = {self._new_array({'type': p.rtype, 'dims': []}) if p.get('rarray') else START.get(t, 'Nothing') if t else 'Nothing'}", p.line, 1)
        for n in self._needs_start(p):
            self._line(f"{s.names[n]} = {self._start_of(n)}", 0, 1)
        before = len(self.out)
        self._comments_until(p.line, p.line, 1)
        self._body(p.body, 1)
        if len(self.out) == before and not self._final_return():
            self._line("pass", 0, 1)
        if self._final_return() and not (p.body and p.body[-1].kind == "Exit"):
            self._line(self._final_return(), p.end, 1)
        self.s = None

    def _final_return(self) -> str:
        p, back = self.s.proc, [self.s.names[b] for b in self.s.back]
        if p.what == "sub":
            return f"return {', '.join(back)}" if back else ""
        return f"return {', '.join(['result', *back])}"

    def _declare(self, p: Node) -> None:
        s, used = self.s, set(self.pynames.values()) | set(self.g_names.values()) | {"result"}
        still = {v["name"].lower() for n in walk(p.body) if n.kind == "Dim" and n.get("static") for v in n.vars}

        def add(name: str, vba_type: str, dims=None) -> None:
            low = name.lower()
            if low not in s.names:
                s.names[low] = self._fresh(f"{p.name}_{name}" if low in still else name, used)
            s.declared[low] = vba_type.lower()
            s.types[low] = "Array" if dims is not None else self._declared_type(vba_type)
            if dims is not None:
                s.arrays[low] = self._element_start(vba_type)
        for q in p.params:
            add(q["name"], q["type"], [] if q["array"] or q["many"] else None)
            s.params.add(q["name"].lower())
        for n in walk(p.body):
            if n.kind == "Dim":
                for v in n.vars:
                    add(v["name"], v["type"], v["dims"])
                    if v["new"]:
                        s.types[v["name"].lower()] = self._declared_type(v["type"])
                    if n.get("static"):
                        s.statics.add(v["name"].lower())
            elif n.kind == "Const":
                add(n.name, n.type or {"int": "long", "float": "double", "str": "string", "bool": "boolean", "date": "date"}.get(self._literal_type(n.value), ""))
        for n in walk(p.body):          # names that were never declared (no Option Explicit)
            if n.kind == "Name" and self._is_new_name(n.name.lower()) and n.name.lower() != p.name.lower():
                s.names[n.name.lower()] = self._fresh(n.name, used)
                s.types[n.name.lower()], s.declared[n.name.lower()] = "var", ""
        for t in self._targets(p.body):
            low = t.lower()
            if low in s.statics:
                s.globals.add(low)
            elif low in s.names:
                s.assigned.add(low)
            elif low in self.g_names and low != p.name.lower():
                s.globals.add(low)

    def _is_new_name(self, low: str) -> bool:
        return not (low in self.s.names or low in self.g_names or low in self.procs or low in self.enums or low in FUNCTIONS or low in CONSTANTS or low in GLOBAL_OBJECTS or low in OUTSIDE or low in self.sheets or low in self.outside_names or low in self.types
                    or re.fullmatch(r"sheet\d+", low) or low in ("application", "err", "debug", "workbooks", "createobject", "me", "excel", "vba", "msgbox", "mid$", "vbobjecterror", "activechart", "charts", "userform1", "commandbars") or re.match(r"(xl|vb|mso|ad|fm)[a-z]+\w*$", low) and low not in self.s.names)

    def _targets(self, body: list[Node]):
        """Names of the variables that get a new value"""
        for n in walk(body):
            if n.kind in ("Let", "Set", "For", "ForEach") or n.kind == "ReDim" or n.kind == "Erase":
                t = n.get("target") or n.get("var")
                if t.kind == "Name":
                    yield t.name
                elif t.kind == "Call" and t.func.kind == "Name" and t.func.name.lower() in ("mid", "mid$") and t.args and t.args[0][1].kind == "Name":
                    yield t.args[0][1].name
            elif n.kind == "Dim" and not n.get("static"):
                yield from (v["name"] for v in n.vars if v["dims"] is not None or v["new"])
            elif n.kind == "Const":
                yield n.name
            elif n.kind == "Call" and n.func.kind == "Name" and n.func.name.lower() in self.back:
                q = self.procs[n.func.name.lower()][1]
                for name, a in self._ordered(q, n.args):
                    if a is not None and a.kind == "Name" and name.lower() in self.back[n.func.name.lower()]:
                        yield a.name

    def _changed_params(self, p: Node) -> list[str]:
        byref = [q["name"].lower() for q in p.params if q["byref"] and not q["many"]]
        changed = {t.lower() for t in self._targets(p.body)}
        return [b for b in byref if b in changed]

    @staticmethod
    def _ordered(proc: Node, args: list) -> list[tuple[str, Node | None]]:
        out: dict[str, Node | None] = {q["name"].lower(): None for q in proc.params}
        order = list(out)
        for i, (n, a) in enumerate(args):
            key = n.lower() if n else order[i] if i < len(order) else None
            if key is not None and a.kind != "Missing":
                out[key] = a
        return list(out.items())

    def _infer(self, p: Node) -> None:
        """Variables without a type (Variant, Object, not declared): what do they get?"""
        s = self.s
        open_names = {n for n, t in s.types.items() if t in ("var", "obj") and n not in s.params and n not in s.statics}
        for _ in range(3):
            seen: dict[str, set[str]] = {}
            self._quiet = True
            for n in walk(p.body):
                t = n.get("target") if n.kind in ("Let", "Set") else n.get("var") if n.kind in ("For", "ForEach") else None
                if t is None or t.kind != "Name" or t.name.lower() not in open_names:
                    if n.kind == "ReDim" and n.target.kind == "Name" and n.target.name.lower() in open_names:
                        seen.setdefault(n.target.name.lower(), set()).add("Array")
                    continue
                low = t.name.lower()
                try:
                    if n.kind == "For":
                        a = self.x(n.start).type
                        kind = "int" if a == "int" and (n.step is None or self.x(n.step).type == "int") else "float"
                    elif n.kind == "ForEach":
                        src = self.x(n.source).type
                        kind = {"Range": "Range", "Sheets": "Sheet", "Areas": "Range"}.get(src, "var")
                    else:
                        kind = self.x(n.value).type
                        if n.kind == "Let" and kind == "Range":
                            kind = "var"
                except Unsupported as exc:
                    kind = "Outside" if exc.kind == "outside" and n.kind == "Set" else "var"
                except Exception:           # noqa: BLE001 - With is not known here; the real pass reports it
                    kind = "var"
                seen.setdefault(low, set()).add(kind)
            changed = False
            for low, kinds in seen.items():
                kinds.discard("none")
                if kinds == {"int", "float"}:
                    kinds = {"float"}
                new = kinds.pop() if len(kinds) == 1 else "var"
                if new == "obj":
                    new = s.types[low]
                if s.types[low] != new:
                    s.types[low], changed = new, True
            if not changed:
                break

    def _needs_start(self, p: Node) -> list[str]:
        """Variables that can be read before they get a value. The others need no line of their own."""
        s, sure, need = self.s, set(s_params := self.s.params), []
        skips = {"error": False, "jump": False}          # a statement that may be passed over: under On Error Resume Next, or behind a GoTo

        def names(x) -> list[str]:
            return [n.name.lower() for n in walk(x) if n.kind == "Name"]

        def visit(body: list[Node], top: bool) -> None:
            for n in body:
                if n.kind == "OnError":
                    skips["error"] = n.mode == "next"
                skips["jump"] = skips["jump"] or n.kind in ("GoTo", "GoSub") or n.kind == "OnError" and n.mode == "goto"
                certain = not any(skips.values())
                if n.kind in ("Let", "Set") and n.target.kind == "Name":
                    use(names(n.value))
                    if top and certain:
                        sure.add(n.target.name.lower())
                    elif n.target.name.lower() not in sure:
                        pending.add(n.target.name.lower())
                elif n.kind == "For":
                    use([*names(n.start), *names(n.stop), *(names(n.step) if n.step else [])])
                    if n.var.kind == "Name":
                        (sure if certain else pending).add(n.var.name.lower())
                    visit(n.body, False)
                elif n.kind == "ForEach":
                    use(names(n.source))
                    inside = n.var.name.lower() if n.var.kind == "Name" else ""
                    had = inside in sure
                    sure.add(inside)
                    visit(n.body, False)
                    if not had:
                        sure.discard(inside)
                        pending.add(inside)
                elif n.kind in ("With",):
                    use(names(n.target))
                    visit(n.body, top)
                elif n.kind == "Dim":
                    for v in n.vars:
                        if v["dims"] is not None or v["new"] or v["type"].lower() in self.types:
                            sure.add(v["name"].lower())
                        use([x for a, b in v["dims"] or [] for x in names([y for y in (a, b) if y is not None])])
                elif n.kind == "Const":
                    sure.add(n.name.lower())
                elif n.kind == "ReDim" and n.target.kind == "Name":
                    use(names([y for a, b in n.dims for y in (a, b) if y is not None]))
                    use([n.target.name.lower()])
                else:
                    blocks = []
                    for k, v in n.d.items():
                        if k in ("body", "other") and isinstance(v, list):
                            blocks.append(v)
                        elif k == "branches":
                            for c, b, _ in v:
                                use(names(c))
                                blocks.append(b)
                        elif k == "cases":
                            for tests, b, _ in v:
                                use([x for t in tests for x in names([y for y in t if isinstance(y, Node)])])
                                blocks.append(b)
                        else:
                            use([x for y in ([v] if isinstance(v, Node) else [z for z in v if isinstance(z, Node)] if isinstance(v, list) else []) for x in names(y)])
                    for b in blocks:
                        visit(b, False)
        pending: set[str] = set()

        def use(ns: list[str]) -> None:
            for x in ns:
                if x in s.names and x not in sure and x not in s.statics and x not in need:
                    need.append(x)
        visit(p.body, True)
        # a value that is only set inside a branch and read later was caught by use(); one that is never read needs nothing
        del s_params
        return need

    def _start_of(self, low: str) -> str:
        s = self.s
        if s.types[low] == "Array" and s.declared.get(low, "") != "" and low in s.arrays:
            return f"new_array((0, -1), fill={s.arrays[low]})"
        vba_type = s.declared.get(low, "")
        if vba_type in SCALARS:
            return START[SCALARS[vba_type]]
        return "None" if vba_type in ("", "variant") else "Nothing"

    # ---------------------------------------------------------------- blocks
    def _comments_until(self, start: int, stop: int, indent: int) -> None:
        """The notes that the author of the old macro left stay where they were."""
        for n in range(start, stop):
            c = self.module.comments.get(n)
            if c and n not in self._done_comments():
                self._done_comments().add(n)
                self._line("# " + c, 0, indent)

    def _done_comments(self) -> set[int]:
        return self.module.__dict__.setdefault("_written", set())

    def _body(self, body: list[Node], indent: int, last_line: int = 0) -> None:
        """A block. Labels and error handlers inside it change its shape."""
        labels = {n.name.lower(): i for i, n in enumerate(body) if n.kind == "Label"}
        jumps = {g.label.lower() for n in body for g in walk(n) if g.kind == "GoTo"}
        handlers = {g.label.lower() for n in body for g in walk(n) if g.kind == "OnError" and g.mode == "goto"}
        circles = [(at, q) for j, at in labels.items() if j in jumps and (q := self._jumps_back(body, at)) and j not in handlers]
        i = 0
        while i < len(body):
            n = body[i]
            if n.kind == "OnError" and n.mode == "goto":
                i = self._guarded(body, i, labels, indent)
                continue
            # GoTo to a label further down in this block
            whole = [(p, q) for p, q in circles if i <= p]          # a part that is repeated by jumping back must not be cut in two
            ahead = [(labels[j], j) for j in jumps if j in labels and not any(p < labels[j] <= q for p, q in whole) and j in labels and labels[j] > i and any(g.kind == "GoTo" and g.label.lower() == j for m in body[i:labels[j]] for g in walk(m)) and j not in handlers]
            if ahead:
                at, name = max(ahead)
                if name in self._open_labels():
                    self._statement(n, indent)
                    i += 1
                    continue
                rest = body[at + 1:]
                loop = self.loops[-1] if self.loops and self.loops[-1]["body"] is body else None
                short = "continue" if loop and not rest and loop["kind"] == "for" and not loop.get("while") else (self._final_return() or "return") if body is self.s.proc.body and not rest else ""
                self._open_labels()[name] = short or f"raise Jump({_q(body[at].name)})"
                depth_of = len(self.loops)
                if short:
                    self._label_depth()[name] = depth_of
                    self._block(body[i:at], indent)
                else:
                    self._line(f"with label({_q(body[at].name)}):", n.line, indent)
                    self._block(body[i:at], indent + 1)
                del self._open_labels()[name]
                i = at
                continue
            if n.kind == "Label":
                back = self._jumps_back(body, i)
                if back and n.name.lower() not in handlers and n.name.lower() not in self._open_labels() and not self._leaves(body[i + 1:back + 1]):
                    self._again(n, body[i + 1:back + 1], indent)
                    i = back + 1
                    continue
                self._line(f"# {n.name}:", n.line, indent)
                i += 1
                continue
            self._statement(n, indent)
            i += 1

    @staticmethod
    def _jumps_back(body: list[Node], at: int) -> int:
        """The last statement behind a label that jumps back to it; 0 = there is none"""
        return max((k for k in range(at + 1, len(body)) if any(g.kind == "GoTo" and g.label.lower() == body[at].name.lower() for g in walk(body[k]))), default=0)

    def _again(self, n: Node, part: list[Node], indent: int) -> None:
        """A label with a GoTo that jumps back to it, the loop of people who do not know loops: part is what lies between the two"""
        name = n.name.lower()
        inner = any(g.kind == "GoTo" and g.label.lower() == name for x in walk(part) if x.kind in ("For", "ForEach", "Do") for g in walk(x.body))
        self._line(f"while True:  # {n.name}:", n.line, indent)
        if inner:
            self._line(f"with label({_q(n.name)}):", n.line, indent + 1)
        self.loops.append({"kind": "again", "body": part})
        self._open_labels()[name], self._label_depth()[name] = f"raise Jump({_q(n.name)})" if inner else "continue", len(self.loops)
        self._block(part, indent + 1 + inner)
        del self._open_labels()[name]
        self.loops.pop()
        if part[-1].kind != "GoTo":
            self._line("break", part[-1].line, indent + 1 + inner)

    def _leaves(self, part: list[Node]) -> bool:
        """Does an Exit For or Exit Do in here leave a loop that stands around it?"""
        inside = {id(x) for n in part for loop in walk(n) if loop.kind in ("For", "ForEach", "Do") for x in walk(loop.body)}
        return bool(self.loops) and any(x.kind == "Exit" and x.what in ("for", "do") and id(x) not in inside for n in part for x in walk(n))

    def _open_labels(self) -> dict[str, str]:
        return self.s.__dict__.setdefault("open_labels", {})

    def _label_depth(self) -> dict[str, int]:
        return self.s.__dict__.setdefault("label_depth", {})

    def _guarded(self, body: list[Node], i: int, labels: dict[str, int], indent: int) -> int:
        """On Error GoTo x … x: (handler)"""
        n = body[i]
        at = labels.get(n.label.lower())
        if at is None or body is not self.s.proc.body or at <= i:
            self._problem(n, Unsupported("@on_error|"))
            self._line(f"not_converted({n.line}, {_q(self._text(n))})", n.line, indent)
            return i + 1
        stop = next((k for k in range(i + 1, at) if body[k].kind == "OnError"), at)
        region, handler = body[i + 1:stop], body[at + 1:]
        stray = next((k for k, h in enumerate(handler) if h.kind == "Label"), len(handler))
        own = handler[:stray]
        resume = [h for h in walk(own) if h.kind == "Resume"]
        self._line(f"# {self._text(n)}", 0, indent)
        if any(r.label == "0" for r in resume):
            self._problem(n, Unsupported("@on_error|"))
            self._line(f"not_converted({n.line}, {_q(self._text(n))})", n.line, indent)
            return i + 1
        if any(not r.label for r in resume):
            if any(h.kind in ("Exit", "GoTo") for h in walk(own)) or any(r.label for r in resume):
                self._problem(n, Unsupported("@on_error|"))
                self._line(f"not_converted({n.line}, {_q(self._text(n))})", n.line, indent)
                return i + 1
            name = self._safe(n.label)
            self._line(f"def {name}():", body[at].line, indent)
            outer = sorted({self.s.names[t.lower()] for t in self._targets(own) if t.lower() in self.s.names})
            if outer:
                self._line("nonlocal " + ", ".join(outer), 0, indent + 1)
            self._plain([h for h in own if h.kind != "Resume"], indent + 1)
            old, self.next_mode = self.next_mode, f"ignoring({name})"
            self._block(region, indent)
            self.next_mode = old
            return self._after_region(body, stop, at)
        ends = bool(region) and region[-1].kind in ("Exit", "GoTo", "End") or stop < at
        self._line("try:", n.line, indent)
        self._block(region, indent + 1)
        self._line("except CATCH as exc:", body[at].line, indent)
        self._line("Err.set(exc)", 0, indent + 1)
        target = next((r.label.lower() for r in resume if r.label), None)
        if ends:
            self._plain([h for h in own if h.kind != "Resume"], indent + 1)
            if target is not None and target in labels:
                tail = body[labels[target] + 1:]
                cut = next((k + 1 for k, h in enumerate(tail) if h.kind == "Exit"), next((k for k, h in enumerate(tail) if h.kind == "Label"), len(tail)))
                self._plain(tail[:cut], indent + 1)
                own = tail[:cut] or own
            if not (own and own[-1].kind == "Exit"):
                self._line(self._final_return() or "return", 0, indent + 1)
            return self._after_region(body, stop, at)
        # the lines before the label run on into it
        return at

    def _after_region(self, body: list[Node], stop: int, at: int) -> int:
        if stop < at:
            return stop
        # everything behind the handler can only be reached through it
        return len(body)

    def _plain(self, body: list[Node], indent: int) -> None:
        before = len(self.out)
        for h in body:
            if h.kind != "Label":
                self._statement(h, indent)
        if len(self.out) == before:
            self._line("pass", 0, indent)

    # ---------------------------------------------------------------- statements
    def _statement(self, n: Node, indent: int) -> None:
        if n.kind not in ("Label",):
            self._comments_until(self.__dict__.get("_at", self.s.proc.line), n.line + (1 if n.kind not in ("If", "For", "ForEach", "Do", "With", "Select") else 1), indent)
            self.__dict__["_at"] = n.line
        self.result.statements += 1
        mark = len(self.out)
        saved = self.temp
        try:
            handler = getattr(self, "s_" + n.kind, None)
            if handler is None:
                raise Unsupported(n.kind)
            handler(n, indent)
        except Unsupported as exc:
            del self.out[mark:]
            self.temp = saved
            self._problem(n, exc)
            call = "external" if exc.kind == "outside" else "not_converted"
            self._line(f"{call}({n.line}, {_q(self._text(n))})", n.line, indent)

    def _simple(self, code: str, line: int, indent: int) -> None:
        """One line of Python, protected when On Error Resume Next is active."""
        if self.next_mode:
            self._line(f"with {self.next_mode}:", line, indent)
            self._line(code, line, indent + 1)
        else:
            self._line(code, line, indent)

    def s_Unknown(self, n: Node, indent: int) -> None:
        raise Unsupported("@syntax|")

    def s_Dim(self, n: Node, indent: int) -> None:
        if n.get("static"):
            return          # it lives outside of the function, see _declare
        for v in n.vars:
            low = v["name"].lower()
            if v["dims"] is not None:
                self._line(f"{self.s.names[low]} = {self._new_array(v)}", n.line, indent)
            elif v["new"]:
                self._line(f"{self.s.names[low]} = {self._new_object(v)}", n.line, indent)
            elif v["type"].lower() in self.types:
                self._line(f"{self.s.names[low]} = {self._type_name(v['type'].lower())}()", n.line, indent)

    def s_Const(self, n: Node, indent: int) -> None:
        self._line(f"{self.s.names[n.name.lower()]} = {self.x(n.value).code}", n.line, indent)

    def s_ReDim(self, n: Node, indent: int) -> None:
        if n.target.kind != "Name":
            raise Unsupported("ReDim")
        name, low = self.x(n.target).code, n.target.name.lower()
        base = 1 if "base 1" in self.module.options else 0
        bounds = ", ".join(f"({self.x(a).code if a is not None else base}, {self.x(b).code})" for a, b in n.dims)
        fill = self.s.arrays.get(low) or self.g_arrays.get(low) or "None"
        self._simple(f"{name} = redim({name}, {bounds}{', keep=True' if n.preserve else ''}{'' if fill == 'None' else ', fill=' + fill})", n.line, indent)

    def s_Erase(self, n: Node, indent: int) -> None:
        t = self.x(n.target)
        self._simple(f"{t.code} = redim({t.code}, *{t.code}.bounds)", n.line, indent)

    def s_Let(self, n: Node, indent: int) -> None:
        t = n.target
        if t.kind == "Name" and (t.name.lower() in self.s.names or t.name.lower() in self.g_names) and t.name.lower() != self.s.proc.name.lower():
            low = t.name.lower()
            if self._byref_call(n.value, self.s.names.get(low) or self.g_names[low], self.s.declared.get(low, self.g_declared.get(low, "")), n.line, indent):
                return
        v = self.x(n.value)
        if t.kind == "Name":
            low = t.name.lower()
            if low == self.s.proc.name.lower() and self.s.proc.what != "sub":
                self._simple(f"result = {v.code + ('.copy()' if n.value.kind == 'Name' and v.type == 'Array' else '') if self.s.proc.get('rarray') or v.type == 'Array' else self._cast(v, self.s.proc.rtype)}", n.line, indent)
                return
            if low in self.s.names or low in self.g_names:
                name = self.s.names.get(low) or self.g_names[low]
                kind = self._type_of(low)
                if kind == "Range":         # rng = 5 writes into the cell
                    self._simple(f"{name}.Value = {self._value(v)}", n.line, indent)
                    return
                if kind == "Array" or v.type == "Array" and n.value.kind == "Name":          # an array is handed over as it is, and = makes a copy
                    self._simple(f"{name} = {v.code}{'.copy()' if n.value.kind == 'Name' and v.type == 'Array' else ''}", n.line, indent)
                    return
                declared = self.s.declared.get(low, self.g_declared.get(low, ""))
                self._simple(f"{name} = {self._cast(v, declared)}", n.line, indent)
                return
        if t.kind == "Call" and t.func.kind == "Name" and t.func.name.lower() in ("mid", "mid$") and t.func.name.lower() not in self.s.names:
            a = [self.x(x).code for _, x in t.args]
            self._simple(f"{a[0]} = set_mid({a[0]}, {a[1]}, {a[2] if len(a) > 2 else 'Missing'}, {v.code})", n.line, indent)
            return
        target = self.x(t, write=True)
        if target.type in CALLED or target.type == "Range":
            if target.type != "Range":
                raise Unsupported(source(t))
            target = X(target.code + ".Value")
        self._simple(f"{target.code} = {self._value(v)}", n.line, indent)

    def s_Set(self, n: Node, indent: int) -> None:
        v = self.x(n.value)
        if n.target.kind == "Name" and n.target.name.lower() == self.s.proc.name.lower() and self.s.proc.what != "sub":
            self._simple(f"result = {v.code}", n.line, indent)
            return
        t = self.x(n.target, write=True)
        self._simple(f"{t.code} = {v.code}", n.line, indent)

    def s_Do1(self, n: Node, indent: int) -> None:
        c = n.call
        if c.func.kind == "Name" and c.func.name.lower() in self.procs and c.func.name.lower() not in self.s.names:
            code, _, back = self._own_call(c)
            what = self.procs[c.func.name.lower()][1].what
            if back:
                self._simple(f"{', '.join((['_'] if what != 'sub' else []) + back)} = {code}", n.line, indent)
            else:
                self._simple(code, n.line, indent)
            return
        x = self.x(c, statement=True)
        if x.code.endswith(")") or "=" in x.code:
            self._simple(x.code, n.line, indent)
        else:
            raise Unsupported(source(c.func))

    def _byref_call(self, v: Node, name: str, declared: str, line: int, indent: int) -> bool:
        """x = f(y), when f changes y as well"""
        if v.kind == "Call" and v.func.kind == "Name" and v.func.name.lower() in self.procs and v.func.name.lower() not in self.s.names and self.back.get(v.func.name.lower()):
            code, t, back = self._own_call(v)
            self._simple(f"{name}, {', '.join(back)} = {code}", line, indent)
            cast = self._cast(X(name, t), declared)
            if cast != name:
                self._simple(f"{name} = {cast}", line, indent)
            return True
        return False

    def s_If(self, n: Node, indent: int) -> None:
        for i, (cond, body, line) in enumerate(n.branches):
            c = self._condition(cond)
            if self.next_mode:
                c = f"attempt(lambda: {c})"
            self._line(f"{'if' if i == 0 else 'elif'} {c}:", line, indent)
            self._block(body, indent + 1)
        if n.other is not None and n.other:
            self._line("else:", 0, indent)
            self._block(n.other, indent + 1)

    def _block(self, body: list[Node], indent: int) -> None:
        before = len(self.out)
        self._body(body, indent)
        if all(t.strip().startswith("#") or not t.strip() for t, _ in self.out[before:]):
            self._line("pass", 0, indent)

    def s_Select(self, n: Node, indent: int) -> None:
        v = self.x(n.value)
        v = X(self._value(v), "var" if v.type == "Range" else v.type, v.atom)
        plain_true = n.value.kind == "Bool" and n.value.value
        if not plain_true and not re.fullmatch(r"\w+", v.code):
            name = self._helper("value")
            self._simple(f"{name} = {v.code}", n.line, indent)
            v = X(name, v.type)
        first = True
        for tests, body, line in n.cases:
            parts = []
            texts = [t[1].value for t in tests if t[0] == "=" and t[1].kind == "Str"]
            if len(texts) == len(tests) > 1 and v.type in ("str", "var") and not self.fold:
                parts.append(f"{self._as_text(v)} in ({', '.join(_q(t) for t in texts)})")
            else:
                for kind, a, b in tests:
                    if plain_true:
                        parts.append(self._condition(a))
                    elif kind == "=":
                        parts.append(self._compare("=", v, self.x(a)).code)
                    elif kind == "to":
                        parts.append(f"{self._compare('<=', self.x(a), v).code} and {self._compare('<=', v, self.x(b)).code}")
                    else:
                        parts.append(self._compare(a, v, self.x(b)).code)
            joined = parts[0] if len(parts) == 1 else " or ".join(f"({p})" if " and " in p else p for p in parts)
            self._line(f"{'if' if first else 'elif'} {joined}:", line, indent)
            self._block(body, indent + 1)
            first = False
        if n.other:
            if first:
                self._block(n.other, indent)
            else:
                self._line("else:", 0, indent)
                self._block(n.other, indent + 1)

    def s_For(self, n: Node, indent: int) -> None:
        if n.var.kind != "Name":
            raise Unsupported("the variable of For")
        var, low = self.x(n.var).code, n.var.name.lower()
        a, b = self.x(n.start), self.x(n.stop)
        step = self.x(n.step) if n.step is not None else X("1", "int")
        whole = a.type == b.type == "int" and re.fullmatch(r"-?\d+", step.code) is not None and step.code != "0"
        a, b = (x if x.type in NUMBERS else X(f"number({x.code})", "float") for x in (a, b))
        changed = low in {t.lower() for t in self._targets(n.body)}
        loop = {"kind": "for", "body": n.body, "id": len(self.loops) + 1, "while": changed}
        outer = self._exits_through(n)
        if outer:
            self._line("try:", n.line, indent)
            indent += 1
        if changed:         # the loop changes its own counter
            if not re.fullmatch(r"-?\d+(\.\d+)?", step.code):
                raise Unsupported("@for_step|")
            end = self._helper("last")
            self._line(f"{var} = {a.code}", n.line, indent)
            self._line(f"{end} = {b.code}", n.line, indent)
            self._line(f"while {var} {'>=' if step.code.startswith('-') else '<='} {end}:", n.line, indent)
        elif whole:
            down = step.code.startswith("-")
            stop = str(int(b.code) + (-1 if down else 1)) if re.fullmatch(r"\d+", b.code) else b.code[:-4] if not down and b.code.endswith(" - 1") and not b.atom else f"{_wrap(b)} {'-' if down else '+'} 1"
            self._line(f"for {var} in range({a.code}, {stop}{'' if step.code == '1' else ', ' + step.code}):", n.line, indent)
        else:
            self._line(f"for {var} in steps({a.code}, {b.code}{'' if step.code == '1' else ', ' + step.code}):", n.line, indent)
        self.loops.append(loop)
        self._block(n.body, indent + 1)
        self.loops.pop()
        if changed:
            self._line(f"{var} += {step.code}", n.end, indent + 1)
        elif self._read_later(n, low):
            self._line("else:", 0, indent)
            self._line(f"{var} = after_steps({a.code}, {b.code}{'' if step.code == '1' else ', ' + step.code})", n.end, indent + 1)
        if outer:
            self._line("except ExitLoop:", 0, indent - 1)
            self._line("pass", 0, indent)

    def _read_later(self, loop: Node, low: str) -> bool:
        """Is the counter used after the loop before it gets a new value? (also when the loop stands in another loop)"""
        inside = {id(x) for x in walk(loop)}
        seen_loop, fresh = False, False
        for x in walk(self.s.proc.body):
            if x is loop:
                seen_loop = True
            if id(x) in inside or not seen_loop:
                continue
            if x.kind in ("For", "ForEach") and x.var.kind == "Name" and x.var.name.lower() == low or x.kind in ("Let", "Set") and x.target.kind == "Name" and x.target.name.lower() == low and not any(y.kind == "Name" and y.name.lower() == low for y in walk(x.value)):
                fresh = True
            if x.kind == "Name" and x.name.lower() == low and not fresh:
                return True
        return low in self.s.back

    def _exits_through(self, loop: Node) -> bool:
        """Exit For inside a Do that stands in this For (or the other way round)"""
        want = "for" if loop.kind in ("For", "ForEach") else "do"

        def look(body, depth) -> bool:
            for n in body:
                if n.kind == "Exit" and n.what == want and depth:
                    return True
                inner = n.kind in ("For", "ForEach", "Do")
                kind = "for" if n.kind in ("For", "ForEach") else "do"
                if inner and kind == want:
                    continue
                for c in self._blocks(n):
                    if look(c, depth + inner):
                        return True
            return False
        return look(loop.body, 0)

    @staticmethod
    def _blocks(n: Node):
        for k in ("body", "other"):
            if isinstance(n.get(k), list):
                yield n.get(k)
        for part in ("branches", "cases"):
            for b in n.get(part) or []:
                yield b[1]

    def s_ForEach(self, n: Node, indent: int) -> None:
        if n.var.kind != "Name":
            raise Unsupported("the variable of For Each")
        src = self.x(n.source)
        outer = self._exits_through(n)
        if outer:
            self._line("try:", n.line, indent)
            indent += 1
        self._line(f"for {self.x(n.var).code} in {src.code}:", n.line, indent)
        self.loops.append({"kind": "for", "body": n.body})
        self._block(n.body, indent + 1)
        self.loops.pop()
        if outer:
            self._line("except ExitLoop:", 0, indent - 1)
            self._line("pass", 0, indent)

    def s_Do(self, n: Node, indent: int) -> None:
        def cond(c: Node, stay: bool) -> str:
            code = self._condition(c)
            return code if stay else self._not(X(code, "bool", bool(re.fullmatch(r"[\w.()]+", code)))).code
        outer = self._exits_through(n)
        if outer:
            self._line("try:", n.line, indent)
            indent += 1
        self._line(f"while {cond(n.before, not n.until) if n.before is not None else 'True'}:", n.line, indent)
        self.loops.append({"kind": "do", "body": n.body})
        self._block(n.body, indent + 1)
        self.loops.pop()
        if n.after is not None:
            self._line(f"if {cond(n.after, n.until)}:", n.end, indent + 1)
            self._line("break", n.end, indent + 2)
        if outer:
            self._line("except ExitLoop:", 0, indent - 1)
            self._line("pass", 0, indent)

    def s_With(self, n: Node, indent: int) -> None:
        t = self.x(n.target)
        if not re.fullmatch(r"\w+", t.code) or n.target.kind == "Name" and n.target.name.lower() in {x.lower() for x in self._targets(n.body)}:
            name = self._helper("object")
            self._simple(f"{name} = {t.code}", n.line, indent)
            t = X(name, t.type)
        self.withs.append(t)
        for b in n.body:
            if b.kind == "Label" or b.kind == "OnError" and b.mode == "goto":
                raise Unsupported("@with_label|")
        self._block(n.body, indent) if n.body else None
        self.withs.pop()

    def s_Exit(self, n: Node, indent: int) -> None:
        if n.what in ("for", "do"):
            inner = self.loops[-1]["kind"] if self.loops else ""
            if inner == n.what:
                self._line("break", n.line, indent)
            elif any(x["kind"] == n.what for x in self.loops):
                self._line("raise ExitLoop", n.line, indent)
            else:
                raise Unsupported(f"Exit {n.what}")
        else:
            self._line(self._final_return() or "return", n.line, indent)

    def s_GoTo(self, n: Node, indent: int) -> None:
        how = self._open_labels().get(n.label.lower())
        if how is None:
            raise Unsupported(f"@goto_back|{n.label}")
        if how == "continue" and self._label_depth().get(n.label.lower()) != len(self.loops):
            raise Unsupported(f"@goto_out|{n.label}")
        self._line(how, n.line, indent)

    def s_GoSub(self, n: Node, indent: int) -> None:
        raise Unsupported("GoSub")

    s_Return = s_GoSub

    def s_Resume(self, n: Node, indent: int) -> None:
        raise Unsupported("Resume")

    def s_OnError(self, n: Node, indent: int) -> None:
        if n.mode == "goto":
            raise Unsupported("@on_error|")
        self.next_mode = "ignoring()" if n.mode == "next" else ""
        self._line(f"# {self._text(n)}", 0, indent)
        if n.mode == "off":
            self._line("Err.Clear()", n.line, indent)

    def s_End(self, n: Node, indent: int) -> None:
        self._line("raise StopMacro", n.line, indent)

    def s_Stop(self, n: Node, indent: int) -> None:
        self._line("pass", n.line, indent)

    def s_File(self, n: Node, indent: int) -> None:
        raise Unsupported("@file|", "outside")

    # ---------------------------------------------------------------- expressions
    def _type_of(self, low: str) -> str:
        return self.s.types.get(low) or self.g_types.get(low, "var")

    @staticmethod
    def _value(x: X) -> str:
        return x.code + ".Value" if x.type == "Range" else x.code

    def _cast(self, v: X, declared: str) -> str:
        """The value as it arrives in a variable of this type"""
        declared = declared.lower()
        want = SCALARS.get(declared)
        if want is None:
            return self._value(v)
        if v.type == want and declared not in ("currency", "single", "byte") or want == "float" and v.type == "int" and declared == "double":
            return v.code
        if declared == "currency" and self._is_currency(v.code.lstrip("-")):
            return v.code
        if want == "int" and v.type == "int" or want == "bool" and v.type == "bool":
            return v.code
        return f"{CASTS[declared]}({v.code})"

    def _is_currency(self, code: str) -> bool:
        """A variable or a function of ours that already holds a rounded amount"""
        low = next((k for names in (self.s.names, self.g_names) for k, n in names.items() if n == code), "")
        return bool(low) and self.s.declared.get(low, self.g_declared.get(low, "")) == "currency" or any(n + "(" == code[:len(n) + 1] and code.endswith(")") and code.count("(") == code.count(")") and self.procs[k][1].rtype.lower() == "currency" for k, n in self.pynames.items())

    def _as_text(self, x: X) -> str:
        return x.code if x.type == "str" else f"text({x.code})"

    def _as_number(self, x: X) -> str:
        return _wrap(x) if x.type in NUMBERS else f"number({x.code})"

    def _condition(self, n: Node) -> str:
        x = self.x(n)
        return x.code if x.type == "bool" else f"truth({x.code})"

    @staticmethod
    def _not(x: X) -> X:
        swap = {" == ": " != ", " != ": " == "}
        if not x.atom and " and " not in x.code and " or " not in x.code and not x.code.startswith("not ") and "(" not in x.code:
            for a, b in swap.items():
                if x.code.count(a) == 1:
                    return X(x.code.replace(a, b), "bool", False)
        return X(f"not {_wrap(x)}", "bool", False)

    def _compare(self, op: str, a: X, b: X) -> X:
        py = {"=": "==", "<>": "!=", "<": "<", ">": ">", "<=": "<=", ">=": ">="}[op]
        if a.type == "none" or b.type == "none":
            a, b = (X(x.code, "var", x.atom) for x in (a, b))
        texts, numbers = (a.type == "str") + (b.type == "str"), (a.type in NUMBERS) + (b.type in NUMBERS)
        if texts and self.fold:
            return X(f"fold({a.code}) {py} fold({b.code})", "bool", False)
        if texts == 2 or numbers == 2 or a.type == b.type and a.type in ("bool", "date"):
            return X(f"{_wrap(a)} {py} {_wrap(b)}", "bool", False)
        if texts and not numbers and "date" not in (a.type, b.type):
            return X(f"{self._as_text(a)} {py} {self._as_text(b)}", "bool", False)
        if numbers or texts and numbers:
            return X(f"{self._as_number(a)} {py} {self._as_number(b)}", "bool", False)
        if "bool" in (a.type, b.type) and "var" in (a.type, b.type) or "date" in (a.type, b.type):
            return X(f"number({a.code}) {py} number({b.code})", "bool", False)
        if self.fold:
            a, b = X(a.code), X(b.code)
        table = {"=": f"same({a.code}, {b.code})", "<>": f"not same({a.code}, {b.code})", "<": f"less({a.code}, {b.code})", ">": f"less({b.code}, {a.code})", "<=": f"not less({b.code}, {a.code})", ">=": f"not less({a.code}, {b.code})"}
        return X(table[op], "bool", not table[op].startswith("not "))

    def x(self, n: Node, write: bool = False, statement: bool = False) -> X:
        k = n.kind
        if k == "Num":
            return X(repr(n.value), "int" if isinstance(n.value, int) else "float", n.value >= 0)
        if k == "Str":
            return X(_q(n.value), "str")
        if k == "Bool":
            return X(str(n.value), "bool")
        if k == "Date":
            d = rt._parse_date(us_date(n.value))
            if d is None:
                raise Unsupported(f"@date|{n.value}")
            return X(f'CDate("{d:%H:%M:%S}")' if d.year < 1900 else f'CDate("{d:%Y-%m-%d}{"" if d.time() == dt.time() else f" {d:%H:%M:%S}"}")', "date")
        if k in ("Nothing", "Null"):
            return X(k, "obj")
        if k == "Empty":
            return X("None", "none")
        if k == "Missing":
            return X("Missing", "none")
        if k == "Paren":
            x = self.x(n.x)
            return X(self._value(x), "var" if x.type == "Range" else x.type, x.atom)
        if k == "Bracket":
            if re.fullmatch(r"\$?[A-Za-z]{1,3}\$?\d+(:\$?[A-Za-z]{1,3}\$?\d+)?|[A-Za-z]{1,3}:[A-Za-z]{1,3}", n.text):
                return X(f"app.Range({_q(n.text)})", "Range")
            return X(f"app.Evaluate({_q(n.text)})")
        if k == "Bin":
            return self._binary(n)
        if k == "Un":
            x = self.x(n.x)
            if n.op == "not":
                return self._not(x) if x.type == "bool" else X(f"bit_not({x.code})", "var")
            return X(f"-{_wrap(x)}", x.type, False) if x.type in NUMBERS else X(f"negative({x.code})")
        if k == "New":
            kind = OBJECTS.get(n.type.lower())
            if kind == "Dict":
                return X("Dictionary()", "Dict")
            if kind == "Coll":
                return X("Collection()", "Coll")
            raise Unsupported(f"New {n.type}", "outside")
        if k == "TypeOf":
            kind = {"range": "Range", "worksheet": "Worksheet", "workbook": "Workbook"}.get(n.type.lower())
            if kind is None:
                raise Unsupported(f"TypeOf … Is {n.type}")
            return X(f'TypeName({self.x(n.x).code}) == "{kind}"', "bool", False)
        if k == "Name":
            return self._name(n, write)
        if k == "Member":
            return self._member(n, [], False, write, statement)
        if k == "Call":
            return self._call(n, write, statement)
        raise Unsupported(k)

    def _binary(self, n: Node) -> X:
        if n.op == "&":
            parts, stack = [], [n]
            while stack:
                y = stack.pop()
                if y.kind == "Bin" and y.op == "&":
                    stack += [y.b, y.a]
                else:
                    parts.append(self.x(y))
            if all(p.type == "str" for p in parts):
                return X(" + ".join(_wrap(p) for p in parts), "str", False)
            return X(f"cat({', '.join(p.code for p in parts)})", "str")
        a, b = self.x(n.a), self.x(n.b)
        op = n.op
        if op in ("=", "<>", "<", ">", "<=", ">="):
            return self._compare(op, a, b)
        if op == "is":
            if b.code == "Nothing":
                return X(f"{_wrap(a)} is Nothing", "bool", False)
            return X(f"is_same_object({a.code}, {b.code})", "bool")
        if op == "like":
            return X(f"like({'fold(' + a.code + ')' if self.fold else a.code}, {'fold(' + b.code + ')' if self.fold else b.code})", "bool")
        if op in ("and", "or"):
            if a.type == b.type == "bool":
                left, right = ((f"({y.code})" if " or " in y.code or op == "or" and " and " in y.code or y.code.startswith("not ") and False else y.code) for y in (a, b))
                return X(f"{left} {op} {right}", "bool", False)
            return X(f"bit_{op}({a.code}, {b.code})", "bool" if "bool" in (a.type, b.type) and False else "var")
        if op == "xor":
            return X(f"bit_xor({a.code}, {b.code})", "bool" if a.type == b.type == "bool" else "var")
        if op in ("eqv", "imp"):
            raise Unsupported(op)
        if op == "\\":
            return X(f"intdiv({a.code}, {b.code})", "int")
        if op == "mod":
            return X(f"mod({a.code}, {b.code})", "int")
        if op == "^":
            return X(f"power({a.code}, {b.code})", "float")
        both = a.type in NUMBERS and b.type in NUMBERS
        kind = "float" if "float" in (a.type, b.type) else "int"
        if op == "/":
            if re.fullmatch(r"[1-9]\d*(\.\d+)?|0\.\d*[1-9]\d*", b.code):
                return X(f"{self._as_number(a)} / {b.code}", "float", False)
            return X(f"divide({a.code}, {b.code})", "float")
        if op == "*":
            return X(f"{self._as_number(a)} * {self._as_number(b)}", kind if both else "float", False)
        if both:
            return X(f"{_wrap(a) if a.code.startswith('-') and False else a.code} {op} {_wrap(b)}", kind, False)
        if a.type == b.type == "str" and op == "+":
            return X(f"{_wrap(a)} + {_wrap(b)}", "str", False)
        name = "plus" if op == "+" else "minus"
        kind = "date" if op == "+" and "date" in (a.type, b.type) or op == "-" and a.type == "date" and b.type not in ("date", "var") else "float" if a.type == b.type == "date" and op == "-" else "var"
        return X(f"{name}({a.code}, {b.code})", kind)

    def _name(self, n: Node, write: bool = False) -> X:
        low = n.name.lower().rstrip("$")
        s = self.s
        if low == s.proc.name.lower() and s.proc.what != "sub" and not write:
            return X("result", self.rtypes.get(low, "var"))
        if low in s.names:
            return X(s.names[low], s.types[low])
        if low in self.g_names:
            return X(self.g_names[low], self.g_types[low])
        if low in self.enums:
            return X(self.enums[low][1], "int")
        if low in self.procs:
            return self._own_value(n, [])
        if low == "application" or low == "excel":
            return X("app", "App")
        if low == "err":
            return X("Err", "Err")
        if low == "debug":
            return X("Debug", "Debug")
        if low == "me":
            if self.module.kind == "workbook":
                return X("app.ThisWorkbook", "Book")
            if self.module.kind == "sheet":
                return X(f"app.code({_q(self.module.name)})", "Sheet")
            raise Unsupported("Me")
        if low in self.sheets or re.fullmatch(r"sheet\d+", low):
            return X(f"app.code({_q(self.sheets.get(low, n.name))})", "Sheet")
        if low == "workbooks":
            raise Unsupported("@other_book|Workbooks", "outside")
        if low in GLOBAL_OBJECTS:
            if self.module.kind == "sheet" and low in ("range", "cells", "rows", "columns"):
                return self._attribute(X(f"app.code({_q(self.module.name)})", "Sheet"), n.name, None, n)
            return self._attribute(X("app", "App"), n.name, None, n)
        if low in FUNCTIONS:
            return self._function(FUNCTIONS[low], [])
        if low in CONSTANTS:
            c = CONSTANTS[low]
            return X(c, "str" if isinstance(getattr(rt, c), str) else "int")
        if low in OUTSIDE or low in self.outside_names or low == "createobject":
            raise Unsupported(n.name, "outside")
        raise Unsupported(n.name)

    def _args(self, args: list, f=None) -> str:
        """Arguments; the names of named ones in the spelling of the runtime"""
        spelling = {}
        if f is not None and any(name for name, _ in args):
            try:
                spelling = {p.lower().strip("_"): p for p in inspect.signature(f).parameters}
            except (TypeError, ValueError):
                spelling = {}
        out = []
        for name, a in args:
            x = self.x(a)
            if name:
                known = spelling.get(name.lower())
                if known is None:
                    raise Unsupported(f"@arg|{name}")
                out.append(f"{known}={x.code}")
            else:
                out.append(x.code)
        while out and out[-1] == "Missing":
            out.pop()
        return ", ".join(out)

    def _function(self, name: str, args: list) -> X:
        f = getattr(rt, name)
        code = f"{name}({self._args(args, f)})"
        if name == "Array" and "base 1" in self.module.options:
            code = code[:-1] + ", base=1)"
        kind = RESULT.get(name, "var")
        if name in ("Abs", "Int", "Fix", "Round") and args:
            inner = self.x(args[0][1]).type
            kind = "int" if inner == "int" else "float"
        if name == "IIf" and len(args) == 3:
            a, b = self.x(args[1][1]).type, self.x(args[2][1]).type
            kind = a if a == b else "float" if {a, b} == {"int", "float"} else "var"
        return X(code, kind)

    def _own_call(self, n: Node) -> tuple[str, str, list[str]]:
        """A procedure of the macro itself: text, type, and the variables that come back changed"""
        low = n.func.name.lower() if n.kind == "Call" else n.name.lower()
        _, p = self.procs[low]
        args = n.args if n.kind == "Call" else []
        many = next((q for q in p.params if q["many"]), None)
        out, back = [], []
        if many is not None:
            out = [self.x(a).code for _, a in args]
        else:
            if len(args) > len(p.params):
                raise Unsupported(f"@args|{p.name}")
            named = False
            for q, (name, a) in zip(p.params, self._ordered(p, args)):
                if a is None:
                    if not q["optional"]:
                        raise Unsupported(f"@args|{p.name}")
                    named = True
                    if name in self.back[low]:
                        back.append("_")
                    continue
                v = self.x(a)
                kind = SCALARS.get(q["type"].lower())
                code = self._cast(v, q["type"]) if kind and not q["array"] else v.code
                out.append(f"{self._param_name(low, q)}={code}" if named else code)
                if name in self.back[low]:
                    back.append(v.code if a.kind == "Name" and re.fullmatch(r"\w+", v.code) else "_")
        return f"{self.pynames[low]}({', '.join(out)})", self.rtypes[low], back

    def _param_name(self, low: str, q: dict) -> str:
        return self._safe(q["name"])

    def _own_value(self, n: Node, args: list) -> X:
        call = n if n.kind == "Call" else Node("Call", n.line, func=n, args=args)
        code, t, back = self._own_call(call)
        if self.procs[call.func.name.lower()][1].what == "sub":
            raise Unsupported(f"@no_value|{call.func.name}")
        if back:
            if any(b != "_" for b in back):
                raise Unsupported(f"@byref|{call.func.name}")
            code += "[0]"
        return X(code, t)

    def _object(self, n: Node | None) -> X:
        if n is None:
            if not self.withs:
                raise Unsupported("@with|")
            return self.withs[-1]
        return self.x(n)

    def _member(self, n: Node, args: list | None, called: bool, write: bool = False, statement: bool = False) -> X:
        if n.obj is not None and n.obj.kind == "Name" and n.obj.name.lower() in ("vba", "excel", "application") and n.obj.name.lower() not in self.s.names:
            inner = n.name.lower()
            if inner in FUNCTIONS and inner not in GLOBAL_OBJECTS and inner not in ("round", "inputbox", "choose", "trim", "replace", "weekday") or n.obj.name.lower() == "vba" and inner in FUNCTIONS:
                return self._function(FUNCTIONS[inner], args or [])
        obj = self._object(n.obj)
        return self._attribute(obj, n.name, args if called else None, n, write, statement)

    def _attribute(self, obj: X, name: str, args: list | None, n: Node, write: bool = False, statement: bool = False) -> X:
        """obj.name or obj.name(args)"""
        low = name.lower()
        if obj.type == "Outside":           # Outlook, a file, another program: everything about it is outside
            raise Unsupported(f"@member|{obj.code}.{name}", "outside")
        if obj.type.startswith("Type:"):
            t = self.types[obj.type[5:]]
            f = next((f for f in t.fields if f["name"].lower() == low), None)
            if f is None:
                raise Unsupported(f"{t.name}.{name}")
            x = X(f"{obj.code}.{self._safe(f['name'])}", "Array" if f["dims"] is not None else self._declared_type(f["type"]))
            return self._index(x, args, n) if args is not None else x
        if obj.type == "WF":
            if low.replace("_", ".").upper() not in rt._TABLE:
                raise Unsupported(f"WorksheetFunction.{name}")
            real = next((k for k in ("VLookup", "HLookup", "CountIf", "CountIfs", "CountA", "CountBlank", "SumIf", "SumIfs", "SumProduct", "RoundUp", "RoundDown", "AverageIf", "AverageIfs", "EoMonth", "EDate", "NetworkDays", "WorkDay") if k.lower() == low), name[0].upper() + name[1:])
            return X(f"{obj.code}.{real}({self._args(args or [])})", "float" if low in _EVAL_WF else "var")
        if obj.type == "App" and low == "names":
            return self._attribute(X("app.ActiveWorkbook", "Book"), "Names", args, n)
        if obj.type == "App" and low == "worksheetfunction":
            return X("app.WorksheetFunction", "WF")
        cls = CLASSES.get(obj.type)
        if cls is None:
            if obj.type in ("var", "obj"):
                guess = [(k, _real(c, name)) for k, c in CLASSES.items() if k not in ("App", "Page", "Window", "Names", "Debug") and _real(c, name)]
                if not guess:
                    raise Unsupported(f".{name}")
                kinds = {MEMBERS.get(k, {}).get(low, "var") for k, _ in guess}
                k, real = guess[0]
                return self._use(X(obj.code, obj.type), real, CLASSES[k], kinds.pop() if len(kinds) == 1 else "var", args, n, write)
            raise Unsupported(f"{obj.type}.{name}")
        if obj.type == "App" and low.upper() in rt._TABLE and low not in GLOBAL_OBJECTS:
            return X(f"app.{name}({self._args(args or [])})", "var")
        if obj.type == "App" and _real(cls, name) is None and (name in cls.IGNORED or low in {i.lower() for i in cls.IGNORED} or low == "cutcopymode"):
            real = next((i for i in [*cls.IGNORED, "CutCopyMode"] if i.lower() == low), name)
            return X(f"app.{real}", "var")
        if obj.type in ("Page", "Window") and _real(cls, name) is None:
            if not write and obj.type == "Page":
                raise Unsupported(f"PageSetup.{name}")
            return X(f"{obj.code}.{name}", "var")
        real = _real(cls, name) or {"Err": {"number": "Number", "description": "Description", "source": "Source"}, "Dict": {"comparemode": "CompareMode"}, "Tab": {"color": "Color", "colorindex": "ColorIndex", "themecolor": "ThemeColor", "tintandshade": "TintAndShade"}, "Validation": {k.lower(): k for k in ("IgnoreBlank", "InCellDropdown", "InputTitle", "ErrorTitle", "InputMessage", "ErrorMessage", "IMEMode", "ShowInput", "ShowError")}, "Interior": {k.lower(): k for k in ("ThemeColor", "Pattern", "PatternColorIndex", "TintAndShade", "PatternTintAndShade", "PatternColor")}, "Book": {"name": "Name", "path": "Path", "fullname": "FullName", "saved": "Saved"},
                                    "Font": {k.lower(): k for k in ("ThemeColor", "Underline", "TintAndShade", "FontStyle", "Superscript", "Subscript", "ThemeFont", "OutlineFont", "Shadow")}, "Borders": {k.lower(): k for k in ("Weight", "Color", "ColorIndex", "TintAndShade", "ThemeColor")}, "SheetSort": {k.lower(): k for k in ("Header", "MatchCase", "Orientation", "SortMethod")},
                                    "Sheet": {"autofiltermode": "AutoFilterMode", "filtermode": "FilterMode", "parent": "Parent", "displaypagebreaks": "DisplayPageBreaks"}}.get(obj.type, {}).get(low)
        if real is None:
            raise Unsupported(f"{ {'Sheet': 'Worksheet', 'Book': 'Workbook', 'App': 'Application'}.get(obj.type, obj.type)}.{name}")
        return self._use(obj, real, cls, MEMBERS.get(obj.type, {}).get(low, "var"), args, n, write, statement)

    def _use(self, obj: X, real: str, cls: type, kind: str, args: list | None, n: Node, write: bool = False, statement: bool = False) -> X:
        attr = inspect.getattr_static(cls, real, None)
        f = getattr(cls, real, None)
        if attr is not None and (inspect.isfunction(attr) or inspect.ismethod(attr)) and not isinstance(attr, property):
            source_text = inspect.getsource(attr) if real in ("SaveAs", "PrintOut", "ExportAsFixedFormat", "Close", "SendMail", "SaveCopyAs", "PrintPreview", "Quit", "OnTime", "SendKeys", "GetOpenFilename", "GetSaveAsFilename", "FileDialog") else ""
            if "External(" in source_text:
                raise Unsupported(real, "outside")
            if real == "Copy" and cls is rt.Sheet and not args:
                raise Unsupported("@sheet_copy|", "outside")
            if cls is rt.Sheet and "NotSupported(" in inspect.getsource(attr) and real in ("Subtotal",) or cls is rt.Range and real in ("AdvancedFilter", "Subtotal", "Justify"):
                raise Unsupported(f"Range.{real}")
            if real == "Run":
                raise Unsupported("Application.Run")
            return X(f"{_wrap(obj)}.{real}({self._args(args or [], f)})", kind)
        x = X(f"{_wrap(obj)}.{real}", kind)
        if args is None:
            return x
        if kind in CALLED and args:
            return X(f"{x.code}({self._args(args)})", CALLED[kind])
        if not args:
            return x
        return self._index(x, args, n)

    def _index(self, x: X, args: list, n: Node) -> X:
        """x(…): element of an array or a dictionary, a cell of a range"""
        if x.type == "Dict":
            return X(f"{x.code}[{self._args(args)}]")
        if x.type in ("Array", "Coll"):
            return X(f"{x.code}[{self._args(args)}]", "var")
        if x.type in CALLED:
            return X(f"{x.code}({self._args(args)})", CALLED[x.type])
        if x.type in ("var", "obj"):
            return X(f"{x.code}[{self._args(args)}]", "var")
        raise Unsupported(source(n))

    def _call(self, n: Node, write: bool, statement: bool) -> X:
        f, args = n.func, n.args
        if f.kind == "Member":
            return self._member(f, args, True, write, statement)
        if f.kind == "Name":
            low = f.name.lower().rstrip("$")
            if low in self.s.names or low in self.g_names:
                x = self._name(f)
                if x.type in ("Array", "var"):
                    start = self.s.arrays.get(low) or self.g_arrays.get(low)
                    kind = {"0": "int", "0.0": "float", '""': "str", "False": "bool"}.get(start or "", "var")
                    if start and start.isidentifier() and start != "None":
                        kind = "Type:" + self.s.declared.get(low, self.g_declared.get(low, ""))
                    if not args:
                        return x
                    return X(f"{x.code}[{self._args(args)}]", kind)
                return self._index(x, args, n)
            if low in self.procs:
                return self._own_value(n, args)
            if low == "createobject":
                what = args[0][1].value.lower() if args and args[0][1].kind == "Str" else ""
                if what == "scripting.dictionary":
                    return X("Dictionary()", "Dict")
                raise Unsupported(f"CreateObject({args[0][1].value if what else ''})", "outside")
            if low in GLOBAL_OBJECTS:
                if self.module.kind == "sheet" and low in ("range", "cells", "rows", "columns"):
                    return self._attribute(X(f"app.code({_q(self.module.name)})", "Sheet"), f.name, args, n)
                return self._attribute(X("app", "App"), f.name, args, n)
            if low in FUNCTIONS:
                return self._function(FUNCTIONS[low], args)
            if low == "workbooks":
                raise Unsupported("@other_book|Workbooks", "outside")
            if low in OUTSIDE or low in self.outside_names:
                raise Unsupported(f.name, "outside")
            raise Unsupported(f.name)
        x = self.x(f)
        return self._index(x, args, n)


def convert(modules: list[Module], sheets: dict[str, str] | None = None, entry: str = "", title: str = "", region: str = "en-GB") -> Result:
    for m in modules:
        m.__dict__.pop("_written", None)
    return Converter(modules, sheets, region).convert(entry, title)


__all__ = ["convert", "Result", "Problem", "Unsupported", "children"]
