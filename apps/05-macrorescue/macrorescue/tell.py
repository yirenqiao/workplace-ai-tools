"""The macro in plain words, line by line, by rules. Works without AI and says nothing that is not in the code.

The sentences live in the locale files (x.…); this file only decides which sentence fits.
"""
from __future__ import annotations

import calendar
import functools
import re
from dataclasses import dataclass, field
from pathlib import Path

from ai_core import i18n

from . import vba_runtime as rt
from .extract import Macros
from .secret import NAME, STARS, mask
from .vba import Module, Node, source, us_date, walk

LOCALES = Path(__file__).resolve().parent / "locales"
QUIET = {"screenupdating", "calculation", "enableevents", "statusbar", "displaystatusbar", "cutcopymode", "cursor"}
_FN = {"left", "right", "len", "trim", "ltrim", "rtrim", "ucase", "lcase", "val", "cstr", "clng", "cint", "cdbl", "ccur", "csng", "cdec", "cbyte", "cbool", "cdate", "datevalue", "timevalue", "int", "fix", "abs", "sqr", "date", "now", "time", "timer", "year", "month", "day", "hour", "minute", "second", "weekday", "isnumeric", "isdate", "isempty", "iserror",
       "instr", "instrrev", "split", "join", "lbound", "ubound", "space", "chr", "asc", "timeserial", "strreverse", "typename", "rnd", "sgn", "dir", "inputbox", "msgbox", "monthname", "weekdayname", "isarray", "string"}
_WF = {"sum", "sumif", "sumifs", "countif", "countifs", "counta", "countblank", "count", "average", "averageif", "max", "min", "round", "roundup", "rounddown", "vlookup", "match", "index", "large", "small", "rank", "eomonth", "edate", "text", "networkdays", "workday", "median", "sumproduct", "transpose", "trim", "phonetic", "ceiling", "floor", "mod"}
_NUMERIC = {"integer", "long", "longlong", "longptr", "byte", "double", "single", "currency", "decimal"}
_ARITH = {"*": "×", "/": "÷", "+": "+", "-": "−", "^": "^"}


class Texts:
    """One language. t("x.for", var="i")"""

    def __init__(self, lang: str):
        self.lang, self.all = lang, _bundle(lang)

    def __call__(self, key: str, **params) -> str:
        value = self.all.get(key, key)
        return re.sub(r"\{(\w+)\}", lambda m: str(params.get(m[1], m[0])), value)

    def has(self, key: str) -> bool:
        return key in self.all

    def join(self, parts: list[str]) -> str:
        return self("x.comma").join(parts)


@functools.lru_cache(maxsize=8)
def _bundle(lang: str) -> dict:
    return i18n.bundle(lang, LOCALES)


@dataclass
class Place:
    """A part of a sheet that the macro reads or writes"""
    sheet: str = ""             # name of the sheet, or "" when it is not known
    who: str = ""           # name of the variable when the sheet is not known
    row: str = ""           # in words
    col: int = 0            # 0 = not one certain column
    col_words: str = ""
    address: str = ""           # "A1:C1"


@dataclass
class Proc:
    name: str
    module: str
    line: int
    end: int
    what: str
    private: bool
    params: list[str]
    steps: list[dict] = field(default_factory=list)
    reads: dict[str, set[int]] = field(default_factory=dict)
    writes: dict[str, set[int]] = field(default_factory=dict)
    calls: list[str] = field(default_factory=list)
    asks: list[str] = field(default_factory=list)
    says: list[str] = field(default_factory=list)
    clears: list[str] = field(default_factory=list)         # what it empties or deletes
    starts: list[dict] = field(default_factory=list)            # button, shortcut, event


def letters(n: int) -> str:
    out = ""
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def number(col: str) -> int:
    n = 0
    for ch in col.upper():
        n = n * 26 + ord(ch) - 64
    return n


class Teller:
    def __init__(self, macros: Macros, heads: dict[str, dict[int, str]] | None = None, lang: str = "en"):
        self.macros, self.t, self.lang = macros, Texts(lang), lang
        self.heads = {k: dict(v) for k, v in (heads or {}).items()}
        self.codes = {k.lower(): v for k, v in macros.sheets.items()}
        self.procs = {p.name.lower(): (m, p) for m in macros.modules for p in m.procs}
        self.consts = {c.name.lower(): c for m in macros.modules for c in m.consts}
        self.global_sheets = self._sheet_variables([s for m in macros.modules for p in m.procs for s in p.body])
        self.module: Module = macros.modules[0] if macros.modules else Module("")
        self.sheet_of: dict[str, str] = {}
        self.dicts: set[str] = set()
        self.withs: list[Node] = []
        self.now: Proc | None = None
        self._known: dict[tuple[str, str], tuple] = {}            # (procedure, variable) -> (sheet, column, heading) it was filled from

    # -- everything about one procedure --------------------------------------------------------------
    def proc(self, name: str) -> Proc:
        m, p = self.procs[name.lower()]
        self.module = m
        self.sheet_of = {**self.global_sheets, **self._sheet_variables(p.body)}
        self.dicts = {s.target.name.lower() for s in walk(p.body) if s.kind == "Set" and s.target.kind == "Name" and "dictionary" in source(s.value).lower()}
        self.withs = []
        out = self.now = Proc(p.name, m.name, p.line, p.end, p.what, p.private, [q["name"] for q in p.params])
        self.local = {s.name.lower(): s for s in walk(p.body) if s.kind == "Const"}
        self._heads_from_code(p.body)
        self._block(p.body, 0)
        out.starts = self._starts(m, p)
        out.calls = sorted({c.name for c in walk(p.body) if c.kind == "Name" and c.name.lower() in self.procs and c.name.lower() != p.name.lower()}, key=lambda c: self.procs[c.lower()][1].line)
        return out

    def _starts(self, m: Module, p: Node) -> list[dict]:
        low, out = p.name.lower(), []
        out += [{"how": "button", "label": b["label"], "sheet": b["sheet"]} for b in self.macros.buttons if b["macro"].lower() == low]
        out += [{"how": "key", "label": k} for n, k in self.macros.shortcuts.items() if n.lower() == low]
        if m.kind in ("workbook", "sheet") and "_" in p.name and self.t.has("x.event." + low):
            out.append({"how": "event", "label": self.t("x.event." + low), "sheet": self.macros.sheets.get(m.name, "")})
        if not out and p.what == "sub" and not p.private and not p.params and m.kind == "standard":
            out.append({"how": "list"})
        return out

    def _sheet_variables(self, body: list[Node]) -> dict[str, str]:
        """Set ws = Worksheets("Sales") -> {"ws": "Sales"}; a variable that gets different sheets is left out"""
        found: dict[str, set[str]] = {}
        for s in walk(body):
            if s.kind == "Set" and s.target.kind == "Name":
                name = self._sheet_name(s.value)
                if name is not None:
                    found.setdefault(s.target.name.lower(), set()).add(name)
            elif s.kind == "Let" and s.target.kind == "Member" and s.target.name.lower() == "name" and s.target.obj is not None and s.target.obj.kind == "Name" and s.value.kind == "Str":
                found.setdefault(s.target.obj.name.lower(), set()).add(s.value.value)        # wsOut.Name = "Summary"
        return {k: next(iter(v)) for k, v in found.items() if len(v) == 1}

    def _sheet_name(self, n: Node | None) -> str | None:
        """The name of the sheet that an expression means, when the code says it"""
        if n is None:
            return None
        if n.kind == "Name":
            low = n.name.lower()
            return getattr(self, "sheet_of", {}).get(low) or self.codes.get(low)
        if n.kind == "Call":
            f = n.func
            what = f.name.lower() if f.kind in ("Name", "Member") else ""
            if what in ("worksheets", "sheets") and n.args:
                a = n.args[0][1]
                if a.kind == "Str":
                    return a.value
                if a.kind == "Name" and a.name.lower() in self.consts and self.consts[a.name.lower()].value.kind == "Str":
                    return self.consts[a.name.lower()].value.value
        return None

    def _heads_from_code(self, body: list[Node]) -> None:
        """wsOut.Range("A1:C1").Value = Array("Rep", …) names the columns of a sheet that the macro makes itself"""
        for s in walk(body):
            if s.kind != "Let":
                continue
            p = self.place(s.target, quiet=True)
            if p is None or not p.sheet or p.sheet in self.heads and self.heads[p.sheet]:
                continue
            names = [a.value for _, a in s.value.args if a.kind == "Str"] if s.value.kind == "Call" and source(s.value.func).lower().endswith("array") else []
            m = re.match(r"\$?([A-Z]+)\$?\d+", p.address.upper())
            if len(names) > 1 and m:
                self.heads[p.sheet] = {number(m[1]) + i: x for i, x in enumerate(names)}

    # -- places ------------------------------------------------------------------------------------------
    def place(self, n: Node | None, quiet: bool = False) -> Place | None:
        """ws.Cells(i, 2).Value, Range("B2"), .Cells(r, "C") …; None when it is something else"""
        if n is None:
            return None
        if n.kind == "Member" and n.name.lower() in ("value", "value2", "text", "formula", "formular1c1", "resize", "entirerow"):
            return self.place(n.obj, quiet)
        if n.kind == "Bracket":
            return Place(address=n.text.replace("$", "")) if re.fullmatch(r"\$?[A-Za-z]{1,3}\$?\d+(:\$?[A-Za-z]{1,3}\$?\d+)?", n.text) else None
        if n.kind == "Paren":
            return self.place(n.x, quiet)
        if n.kind != "Call" or n.func.kind not in ("Name", "Member"):
            return None
        f, low = n.func, n.func.name.lower()
        if low in ("value", "value2", "formula") and f.kind == "Member":
            return self.place(f.obj, quiet)
        if low in ("resize",) and f.kind == "Member":
            p = self.place(f.obj, quiet)
            return Place(p.sheet, p.who, address=self.t("x.from_here", a=p.address)) if p is not None and p.address and not quiet else p
        if low not in ("cells", "range", "columns", "rows") or not n.args:
            return None
        owner = f.obj if f.kind == "Member" else None
        if f.kind == "Member" and owner is None:
            owner = self.withs[-1] if self.withs else None
        p = Place()
        if owner is not None:
            p.sheet = self._sheet_name(owner) or ""
            if not p.sheet:
                inner = self.place(owner, True)
                if inner is not None:
                    return None
                p.who = self.x(owner) if not quiet else source(owner)
        elif self.module.kind == "sheet":
            p.sheet = self.macros.sheets.get(self.module.name, "")
        elif len(self.macros.sheets) == 1:          # there is only one sheet that can be open
            p.sheet = next(iter(self.macros.sheets.values()))
        args = [a for _, a in n.args]
        if low == "cells" and len(args) == 2:
            p.row = self.x(args[0]) if not quiet else source(args[0])
            c = args[1]
            value = c.value if c.kind in ("Num", "Str") else self.consts[c.name.lower()].value.value if c.kind == "Name" and c.name.lower() in self.consts and self.consts[c.name.lower()].value.kind == "Num" else None
            if isinstance(value, int):
                p.col = value
            elif isinstance(value, str) and re.fullmatch("[A-Za-z]{1,3}", value):
                p.col = number(value)
            else:
                p.col_words = self.x(c) if not quiet else source(c)
            return p
        if low == "range" and len(args) == 1:
            a = args[0]
            if a.kind == "Str":
                p.address = a.value.replace("$", "")
                m = re.fullmatch(r"([A-Za-z]{1,3})(\d+)(?::([A-Za-z]{1,3})(\d+))?", p.address)
                if m and (m[3] is None or m[3].upper() == m[1].upper()):
                    p.col = number(m[1])
                return p
            # Range("B" & i)
            if a.kind == "Bin" and a.op == "&":
                parts, node = [], a
                while node.kind == "Bin" and node.op == "&":
                    parts.insert(0, node.b)
                    node = node.a
                parts.insert(0, node)
                if len(parts) == 2 and parts[0].kind == "Str" and re.fullmatch(r"\$?[A-Za-z]{1,3}\$?", parts[0].value):
                    p.col, p.row = number(parts[0].value.replace("$", "")), self.x(parts[1]) if not quiet else source(parts[1])
                    return p
                if parts[0].kind == "Str" and (m := re.fullmatch(r"\$?([A-Za-z]{1,3})\$?(\d+):\$?([A-Za-z]{1,3})\$?", parts[0].value)) and len(parts) == 2:
                    end = self.x(parts[1]) if not quiet else source(parts[1])
                    p.address = self.t("x.span", a=m[1].upper() + m[2], b=m[3].upper(), row=end)
                    p.col = number(m[1]) if m[1].upper() == m[3].upper() else 0
                    return p
                if len(parts) == 4 and parts[0].kind == "Str" and parts[2].kind == "Str" and (m := re.fullmatch(r"\$?([A-Za-z]{1,3})\$?", parts[0].value)) and (z := re.fullmatch(r":\$?([A-Za-z]{1,3})\$?", parts[2].value)):
                    top, end = (self.x(q) if not quiet else source(q) for q in (parts[1], parts[3]))
                    p.address = self.t("x.row_span", a=m[1].upper(), b=z[1].upper(), row=top) if top == end else self.t("x.block", a=m[1].upper(), b=z[1].upper(), top=top, end=end)
                    p.col = number(m[1]) if m[1].upper() == z[1].upper() else 0
                    return p
            p.address = self.x(a) if not quiet else source(a)
            return p
        if low == "range" and len(args) == 2:
            a, b = (self.place(x, True) for x in args)
            if a is not None and b is not None and not quiet:
                p.address = self.t("x.between", a=self._short(args[0]), b=self._short(args[1]))
                p.col = a.col if a.col == b.col else 0
                return p
            return p if quiet else None
        if low in ("columns", "rows") and len(args) == 1:
            a = args[0]
            if low == "columns":
                p.col = a.value if a.kind == "Num" and isinstance(a.value, int) else number(a.value) if a.kind == "Str" and a.value.isalpha() else 0
                if a.kind == "Str" and (m := re.fullmatch(r"\$?([A-Za-z]{1,3}):\$?([A-Za-z]{1,3})", a.value)) and m[1].upper() != m[2].upper():
                    p.address = self.t("x.whole_cols", a=m[1].upper(), b=m[2].upper())
                    return p
                p.address = self.t("x.whole_col", col=a.value if a.kind == "Str" else letters(p.col) if p.col else self.x(a) if not quiet else source(a))
            else:
                p.address = self.t("x.whole_row", row=(a.value if a.kind == "Str" else self.x(a) if not quiet else source(a)))
            return p
        return None

    def _short(self, n: Node) -> str:
        p = self.place(n)
        if p is None:
            return self.x(n)
        if p.address:
            return p.address
        return self.t("x.cell_short", col=letters(p.col) if p.col else p.col_words, row=p.row)

    def _sheet_words(self, p: Place) -> str:
        return self.t("x.sheet", name=p.sheet) if p.sheet else p.who or ""

    def head(self, sheet: str, col: int, row: str = "") -> str:
        """The heading of a column. Cells in or above the row with the headings have no heading."""
        known = self.heads.get(sheet, {})
        return "" if row.isdigit() and int(row) <= known.get(0, 1) else known.get(col, "")

    def place_words(self, p: Place) -> str:
        t, where = self.t, self.t("x.on_sheet", name=p.sheet) if p.sheet else p.who
        first = re.search(r"\d+", p.address)
        name = self.head(p.sheet, p.col, p.row or (first[0] if first else "")) if p.col else ""
        if p.address:
            words = t("x.address_named", a=p.address, name=name) if name else p.address
        else:
            col = letters(p.col) if p.col else ""
            row = p.row
            if col and name:
                words = t("x.cell_named", name=name, col=col, row=row)
            elif col:
                words = t("x.cell", col=col, row=row)
            else:
                words = t("x.cell_var", col=p.col_words, row=row)
        return t("x.of", a=where, b=words) if where else words

    def _note(self, n: Node | None, write: bool) -> None:
        """Remembers which columns of which sheets are read and written"""
        p = self.place(n, True)
        if p is None or self.now is None:
            return
        book = self.now.writes if write else self.now.reads
        key = p.sheet or p.who or ""
        cols = book.setdefault(key, set())
        if p.col:
            cols.add(p.col)
        elif m := re.fullmatch(r"([A-Za-z]{1,3})\d+:([A-Za-z]{1,3})\d+", p.address):
            cols.update(range(number(m[1]), min(number(m[2]), number(m[1]) + 40) + 1))

    # -- expressions ----------------------------------------------------------------------------------------
    def secret(self, name: str, value: Node) -> str:
        """The value of a constant or variable, unless it is a password"""
        return STARS if value.kind == "Str" and value.value and NAME.search(name) else mask(self.x(value)) if value.kind == "Str" else self.x(value)

    def arg(self, n: Node | None) -> str:
        """An expression inside a sentence: a sum in brackets, so that it is clear what belongs together"""
        words = self.x(n)
        return self.t("x.brackets", a=words) if n is not None and n.kind == "Bin" and n.op in _ARITH and not self._last_row(n) else words

    def x(self, n: Node | None) -> str:
        """An expression in words"""
        t = self.t
        if n is None:
            return ""
        k = n.kind
        if k == "Num":
            return str(n.value) if isinstance(n.value, int) else f"{n.value:g}"
        if k == "Str":
            return t("x.empty") if n.value == "" else t("x.space") if n.value == " " else t("x.quote", a=n.value)
        if k == "Date":         # the editor of VBA always writes month/day/year; nobody should have to know that
            d = rt._parse_date(us_date(n.value))
            return n.value if d is None or d.year < 1900 or d.hour or d.minute or d.second else self._day(d.year, d.month, d.day)
        if k == "Bool":
            return t("x.true" if n.value else "x.false")
        if k in ("Nothing", "Empty", "Null"):
            return t("x.empty")
        if k == "Paren":
            inner = self.x(n.x)
            return f"({inner})" if n.x.kind == "Bin" and n.x.op != "&" else inner
        if k == "Name":
            low = n.name.lower()
            c = getattr(self, "local", {}).get(low) or self.consts.get(low)
            if c is not None and c.value.kind in ("Num", "Str"):
                return t("x.const", name=n.name, value=self.secret(n.name, c.value))
            if low in ("date", "now", "time", "timer", "activesheet", "activeworkbook", "thisworkbook", "selection", "activecell"):
                return t("x.fn." + low)
            name = self._sheet_name(n)
            if name:
                return t("x.sheet", name=name)
            return self._constant(n.name) or n.name
        if k == "Bin":
            if n.op in ("and", "or", "=", "<>", "<", ">", "<=", ">=", "is", "like"):
                return self.cond(n)
            if n.op == "&":
                parts, node = [], n
                while node.kind == "Bin" and node.op == "&":
                    parts.insert(0, self.x(node.b))
                    node = node.a
                parts.insert(0, self.x(node))
                return t("x.joined", a=t("x.plus_text").join(parts))
            if n.op == "mod":
                return t("x.mod", a=self.x(n.a), b=self.x(n.b))
            if n.op == "\\":
                return t("x.intdiv", a=self.x(n.a), b=self.x(n.b))
            last = self._last_row(n)
            if last:
                return last
            return f"{self.x(n.a)} {_ARITH[n.op]} {self.x(n.b)}"
        if k == "Un":
            return self.cond(n) if n.op == "not" else "-" + self.x(n.x)
        if k == "New":
            return t("x.new", what=t("x.dictionary") if "dictionary" in n.type.lower() else t("x.collection") if "collection" in n.type.lower() else n.type)
        last = self._last_row(n)
        if last:
            return last
        p = self.place(n)
        if p is not None:
            self._note(n, False)
            return self.place_words(p)
        if k == "Member":
            return self._member(n, [])
        if k == "Call":
            return self._call(n)
        return source(n)

    def _day(self, y, m, d) -> str:
        return self.t("x.ymd", y=y, m=m if self.lang in ("ja", "zh") else calendar.month_name[m] if 1 <= m <= 12 else m, d=d)

    def _constant(self, name: str) -> str:
        key = "x.c." + name.lower()
        return self.t(key) if self.t.has(key) else ""

    def _last_row(self, n: Node) -> str:
        """Cells(Rows.Count, 1).End(xlUp).Row"""
        if n.kind == "Member" and n.name.lower() in ("row", "column") and n.obj is not None and n.obj.kind == "Call" and n.obj.func.kind == "Member" and n.obj.func.name.lower() == "end" and n.obj.args:
            way = source(n.obj.args[0][1]).lower()
            inner = n.obj.func.obj
            p = self.place(inner, True)
            if p is None:
                return ""
            where = self.t("x.on_sheet", name=p.sheet) if p.sheet else p.who
            if n.name.lower() == "row" and way == "xlup":
                col = self._col_words(p.sheet, p.col) if p.col else p.col_words
                words = self.t("x.last_row", col=col)
            elif n.name.lower() == "column" and way == "xltoleft":
                words = self.t("x.last_col", row=self.place(inner).row or p.address)
            elif n.name.lower() == "row" and way == "xldown":
                words = self.t("x.down_row", col=self._col_words(p.sheet, p.col) if p.col else p.address)
            else:
                return ""
            return self.t("x.of", a=where, b=words) if where else words
        return ""

    def _col_words(self, sheet: str, col: int) -> str:
        name = self.head(sheet, col)
        return self.t("x.col_named", col=letters(col), name=name) if name else self.t("x.col", col=letters(col))

    def _member(self, n: Node, args: list[Node]) -> str:
        t, low = self.t, n.name.lower()
        if n.obj is None:
            owner = self.x(self.withs[-1]) if self.withs else ""
        elif n.obj.kind == "Name" and n.obj.name.lower() in ("application", "vba", "excel"):
            inner = Node("Call", n.line, func=Node("Name", n.line, name=n.name), args=[(None, a) for a in args])
            return self._call(inner)
        else:
            owner = self.x(n.obj)
        if n.obj is not None and source(n.obj).lower().endswith("worksheetfunction"):
            return self._wf(low, args)
        a = [self.x(z) for z in args]
        if low in ("cells", "range") and not args:
            return t("x.all_cells", a=owner)
        if low == "count" and self._is_dict_name(n.obj):
            return t("x.m.count_entries", a=owner)
        if t.has("x.m." + low):
            return t("x.m." + low, a=owner, b=a[0] if a else "", c=a[1] if len(a) > 1 else "")
        name = self._sheet_name(Node("Call", n.line, func=n, args=[(None, z) for z in args])) if args else None
        if name:
            return t("x.sheet", name=name)
        if low in ("worksheets", "sheets") and args:
            return self._sheet_no(args[0])
        if low == "item" and args:
            return t("x.lookup", a=owner, b=a[0])
        return f"{owner}.{n.name}" + (f"({', '.join(a)})" if a else "")

    def _sheet_no(self, n: Node) -> str:
        if re.search(r"(?:work)?sheets\.count$", source(n).lower()):
            return self.t("x.last_sheet")
        return self.t("x.sheet_n" if n.kind == "Num" else "x.sheet_by", n=self.x(n))

    def _digits(self, key: str, a: list[str]) -> str:
        """Rounding: without decimals it is a whole number"""
        return self.t(key + "_whole", a=a[0]) if len(a) < 2 or a[1] == "0" else self.t(key, a=a[0], b=a[1])

    def _wf(self, low: str, args: list[Node]) -> str:
        a = [self.arg(z) for z in args]
        key = f"x.wf.{low}"
        if low in ("round", "roundup", "rounddown") and a:
            return self._digits(key, a)
        if low in _WF and self.t.has(key):
            pad = [*a, "", "", "", ""]
            if low in ("sum", "max", "min", "average", "counta", "count", "median"):
                return self.t(key, a=self.t.join(a))
            if low == "sumifs":
                return self.t(key, a=a[0], b=self.t.join([self.t("x.wf.pair", a=a[i], b=a[i + 1]) for i in range(1, len(a) - 1, 2)]))
            if low == "countifs":
                return self.t(key, a=self.t.join([self.t("x.wf.pair", a=a[i], b=a[i + 1]) for i in range(0, len(a) - 1, 2)]))
            return self.t(key, a=pad[0], b=pad[1], c=pad[2] or pad[0], d=pad[3])
        return f"{low.upper()}({', '.join(a)})"

    def _call(self, n: Node) -> str:
        t, f, args = self.t, n.func, [a for _, a in n.args]
        if f.kind == "Member":
            return self._member(f, args)
        if f.kind != "Name":
            return source(n)
        low = f.name.lower().rstrip("$")
        if low in ("worksheets", "sheets") and args:
            name = self._sheet_name(n)
            return t("x.sheet", name=name) if name else self._sheet_no(args[0])
        if low in self.procs:
            return t("x.own_fn", name=f.name, a=t.join([self.x(a) for a in args])) if args else t("x.own_fn0", name=f.name)
        if low in self.dicts:
            return t("x.lookup", a=f.name, b=self.x(args[0]) if args else "")
        a = [self.arg(z) for z in args]
        pad = [*a, "", "", ""]
        if low == "mid":
            return t("x.fn.mid" if len(a) > 2 else "x.fn.mid_rest", a=pad[0], b=pad[1], c=pad[2])
        if low == "replace" and len(args) >= 3:
            return t("x.fn.remove_space" if args[1].kind == "Str" and args[1].value == " " else "x.fn.remove", a=a[0], b=a[1]) if args[2].kind == "Str" and args[2].value == "" else t("x.fn.replace", a=a[0], b=a[1], c=a[2])
        if low == "strconv" and len(args) > 1:
            kinds = [k for k in ("narrow", "wide", "katakana", "hiragana", "uppercase", "lowercase", "propercase") if "vb" + k in source(args[1]).lower()]
            return t("x.fn.strconv", a=a[0], b=t.join([t("x.conv." + k) for k in kinds]) or a[1])
        if low == "format" and len(a) > 1:
            return t("x.fn.format", a=a[0], b=a[1])
        if low == "round":
            return self._digits("x.fn.round", a)
        if low in ("left", "right") and pad[1] == "1":
            return t(f"x.fn.{low}_one", a=a[0])
        if low == "dateserial" and len(args) == 3:
            return self._date_serial(args)
        if low == "dateadd" and len(args) == 3 and args[0].kind == "Str":
            unit = t("x.unit." + args[0].value.lower()) if t.has("x.unit." + args[0].value.lower()) else args[0].value
            return t("x.fn.dateadd", a=a[2], n=a[1], unit=unit)
        if low == "datediff" and len(args) >= 3 and args[0].kind == "Str":
            unit = t("x.unit." + args[0].value.lower()) if t.has("x.unit." + args[0].value.lower()) else args[0].value
            return t("x.fn.datediff", a=a[1], b=a[2], unit=unit)
        if low == "array":
            return t.join(a[:12]) + ("…" if len(a) > 12 else "")
        if low == "iif" and len(args) == 3:
            return t("x.fn.iif", a=self.cond(args[0]), b=a[1], c=a[2])
        if low == "rgb" and all(z.kind == "Num" for z in args) and len(args) == 3:
            return t("x.colour", a="#" + "".join(f"{int(z.value) & 255:02X}" for z in args))
        if low == "createobject":
            return t("x.new", what=t("x.dictionary") if args and "dictionary" in source(args[0]).lower() else pad[0])
        if low in _FN and t.has("x.fn." + low):
            if low == "instr" and len(a) > 2:
                pad = [a[1], a[2], "", ""]
            return t("x.fn." + low, a=pad[0], b=pad[1], c=pad[2])
        if self._is_variable(low):
            return t("x.element", a=f.name, b=", ".join(a))
        return f"{f.name}({', '.join(a)})"

    def _is_variable(self, low: str) -> bool:
        return low not in _FN

    def _date_serial(self, args: list[Node]) -> str:
        t = self.t
        y, m, d = (source(a).replace(" ", "") for a in args)
        who = re.fullmatch(r"Year\((.+)\)", y, re.I)
        if who and args[0].kind == "Call" and args[0].args:
            base = self.x(args[0].args[0][1])
            mm = re.fullmatch(r"Month\((.+?)\)(?:([+-])(\d+))?", m, re.I)
            if mm and mm[1].lower() == who[1].lower():
                shift = int((mm[2] or "+") + (mm[3] or "0"))
                if d == "0":
                    shift, day = shift - 1, t("x.month_end")
                else:
                    day = t("x.month_day", d=self.x(args[2]))
                month = t({0: "x.same_month", 1: "x.next_month", -1: "x.last_month"}[shift], a=base) if abs(shift) < 2 else t("x.months_later", a=base, n=shift) if shift > 0 else t("x.months_before", a=base, n=-shift)
                return t("x.of", a=month, b=day)
        if d == "0":
            plus = re.fullmatch(r"(.+)\+1", m)
            if plus and args[1].kind == "Bin":
                return t("x.ym_end", y=self.x(args[0]), m=self.x(args[1].a))
            return t("x.ym_before", y=self.x(args[0]), m=self.x(args[1]))
        if all(a.kind == "Num" for a in args):
            return self._day(*(a.value for a in args))
        return t("x.date_parts", y=self.x(args[0]), m=self.x(args[1]), d=self.x(args[2]))

    # -- what a variable stands for --------------------------------------------------------------------------
    def _named(self, n: Node) -> str:
        """strCode in a condition as strCode (“Code”): when it always comes from the column with this heading, also through the call of a function"""
        words = self.x(n)
        heading = self.source_of(n)[2] if n.kind == "Name" and words == n.name else ""
        return self.t("x.const", name=words, value=self.t("x.quote", a=heading)) if heading else words

    def source_of(self, n: Node) -> tuple[str, int, str]:
        """(sheet, column, heading) of a cell, or of the variable that was filled from it"""
        return self._heading_of(self.now.name.lower(), n) if self.now is not None else ("", 0, "")

    def _filled_from(self, proc: str, name: str) -> tuple[str, int, str]:
        if (proc, name) in self._known:
            return self._known[proc, name]
        nothing = self._known[proc, name] = ("", 0, "")            # a variable that is filled from itself ends here
        _m, p = self.procs[proc]
        params = [q["name"].lower() for q in p.params]
        values = [(proc, s.value) for s in walk(p.body) if s.kind == "Let" and s.target.kind == "Name" and s.target.name.lower() == name]
        if name in params and not values:
            at = params.index(name)
            values = [(low, c.args[at][1] if len(c.args) > at and not any(k for k, _ in c.args) else None) for low, (_, q) in self.procs.items() for c in walk(q.body) if c.kind == "Call" and c.func.kind == "Name" and c.func.name.lower() == proc]
        found = {self._heading_of(low, v) for low, v in values}
        self._known[proc, name] = found.pop() if len(found) == 1 else nothing
        return self._known[proc, name]

    def _heading_of(self, proc: str, n: Node | None) -> tuple[str, int, str]:
        while n is not None and n.kind == "Call" and n.func.kind in ("Name", "Member") and n.func.name.lower() in ("trim", "cstr", "ucase", "lcase", "clng", "cint", "cdbl", "ccur", "cdate", "val") and n.args:
            n = n.args[0][1]
        if n is None:
            return "", 0, ""
        if n.kind == "Name":
            return self._filled_from(proc, n.name.lower())
        saved = self.module, self.sheet_of, self.withs
        m, p = self.procs[proc]
        self.module, self.sheet_of, self.withs = m, {**self.global_sheets, **self._sheet_variables(p.body)}, []
        place = self.place(n, True)
        self.module, self.sheet_of, self.withs = saved
        heading = self.head(place.sheet, place.col, place.row) if place is not None and place.col and place.row else ""
        return (place.sheet, place.col, heading) if heading else ("", 0, "")

    # -- conditions -----------------------------------------------------------------------------------------------
    def cond(self, n: Node, no: bool = False) -> str:
        """A condition as a clause; no = the opposite"""
        t = self.t

        def say(key: str, **p) -> str:
            return t(f"x.if.{key}{'_no' if no else ''}", **p)
        if n.kind == "Paren":
            inner = self.cond(n.x, no)
            return f"({inner})" if n.x.kind == "Bin" and n.x.op in ("and", "or") else inner
        if n.kind == "Un" and n.op == "not":
            return self.cond(n.x, not no)
        if n.kind == "Bin" and n.op in ("and", "or"):
            op = n.op if not no else "or" if n.op == "and" else "and"
            return t("x.if." + op).join((self.cond(n.a, no), self.cond(n.b, no)))
        if n.kind == "Bin" and n.op in ("=", "<>", "<", ">", "<=", ">=", "is", "like"):
            op = n.op
            if no and op in ("=", "<>", "<", ">", "<=", ">="):
                op, no = {"=": "<>", "<>": "=", "<": ">=", ">": "<=", "<=": ">", ">=": "<"}[op], False
            a, b = n.a, n.b
            if op == "is":
                return say("nothing", a=self.x(a)) if b.kind == "Nothing" else say("same", a=self.x(a), b=self.x(b))
            if op == "like":
                return say("like", a=self.x(a), b=self.x(b))
            if b.kind == "Bool" and op in ("=", "<>"):
                return self.cond(a, (op == "<>") == b.value)
            blank = b.kind == "Empty" or b.kind == "Str" and b.value == ""
            if blank and op in ("=", "<>"):
                return t("x.if.blank" if op == "=" else "x.if.blank_no", a=self._named(a))
            if b.kind == "Num" and b.value == 0 and a.kind == "Call" and a.func.kind == "Name" and a.func.name.lower() == "instr" and op in (">", "=", "<>"):
                args = [z for _, z in a.args]
                args = args[1:3] if len(args) > 2 else args
                return t("x.if.contains_no" if op == "=" else "x.if.contains", a=self.x(args[0]), b=self.x(args[1]))
            if op in ("<", ">", "<=", ">=") and (b.kind == "Date" or b.kind == "Call" and b.func.kind == "Name" and b.func.name.lower() in ("dateserial", "datevalue", "cdate", "dateadd") or b.kind == "Name" and b.name.lower() in ("date", "now")):
                return t({"<": "x.if.before", ">": "x.if.after", "<=": "x.if.until", ">=": "x.if.since"}[op], a=self._named(a), b=self.x(b))
            return t({"=": "x.if.eq", "<>": "x.if.ne", "<": "x.if.lt", ">": "x.if.gt", "<=": "x.if.le", ">=": "x.if.ge"}[op], a=self._named(a), b=self.x(b))
        if n.kind == "Call":
            f = n.func
            low = f.name.lower() if f.kind in ("Name", "Member") else ""
            args = [z for _, z in n.args]
            if low in ("isnumeric", "isdate", "isempty", "iserror") and args:
                return say(low, a=self.x(args[0]))
            if low == "exists" and f.kind == "Member" and args:
                return say("exists", a=self.x(f.obj), b=self.x(args[0]))
        if n.kind == "Bool":
            return t("x.always") if n.value != no else t("x.never")
        return say("true", a=self.x(n))

    # -- statements -------------------------------------------------------------------------------------------------
    def _step(self, n: Node, depth: int, text: str, kind: str = "step", line: int = 0) -> None:
        self.now.steps.append({"line": line or n.line, "depth": depth, "text": mask(text), "kind": kind})

    def _block(self, body: list[Node], depth: int) -> None:
        for n in body:
            f = getattr(self, "_s_" + n.kind.lower(), None)
            if f is None:
                self._step(n, depth, source(n) or n.kind, "unknown")
            else:
                f(n, depth)

    def _s_dim(self, n: Node, depth: int) -> None:
        pass

    def _s_const(self, n: Node, depth: int) -> None:
        self._step(n, depth, self.t("x.s.const", a=n.name, b=self.secret(n.name, n.value)))

    def _s_redim(self, n: Node, depth: int) -> None:
        self._step(n, depth, self.t("x.s.redim", a=self.x(n.target)), "quiet")

    def _s_erase(self, n: Node, depth: int) -> None:
        self._step(n, depth, self.t("x.s.erase", a=self.x(n.target)), "quiet")

    def _s_let(self, n: Node, depth: int) -> None:
        t, tg, v = self.t, n.target, n.value
        p = self.place(tg)
        if p is not None:
            self._note(tg, True)
            where = self.place_words(p)
            if v.kind == "Str" and v.value.startswith("=") or tg.kind == "Member" and tg.name.lower().startswith("formula"):
                self._step(n, depth, t("x.s.formula", a=where, b=v.value if v.kind == "Str" else self.x(v)))
            elif v.kind == "Str" and v.value == "" or v.kind == "Empty":
                self._step(n, depth, t("x.s.blank", a=where))
            elif v.kind == "Bin" and v.op in ("+", "-") and re.sub(r"\.value2?$", "", source(v.a).lower()) == re.sub(r"\.value2?$", "", source(tg).lower()):
                self._note(v.a, False)
                self._step(n, depth, t("x.s.add" if v.op == "+" else "x.s.sub", a=where, b=self.x(v.b)))
            else:
                self._step(n, depth, t("x.s.put", a=where, b=self.x(v)))
            return
        if tg.kind == "Name":
            low = tg.name.lower()
            if v.kind == "Bin" and v.op in ("+", "-") and source(v.a).lower() == low:
                self._step(n, depth, t("x.s.add" if v.op == "+" else "x.s.sub", a=tg.name, b=self.x(v.b)))
            elif self.now.what != "sub" and low == self.now.name.lower():
                self._step(n, depth, t("x.s.result", a=tg.name, b=self.x(v)))
            else:
                self._step(n, depth, t("x.s.keep", a=tg.name, b=self.secret(tg.name, v)))
            return
        if tg.kind == "Member":
            low = tg.name.lower()
            owner = self.withs[-1] if tg.obj is None and self.withs else tg.obj
            who = source(owner).lower()
            if who == "application" or low in QUIET:
                on = v.kind == "Bool" and v.value or source(v).lower() == "xlcalculationautomatic"
                key = f"x.s.app.{low}_{'on' if on else 'off'}"
                self._step(n, depth, t(key) if t.has(key) else t("x.s.setting", a=tg.name, b=self.x(v)), "quiet")
                return
            inner = owner.obj if owner is not None and owner.kind == "Member" and owner.name.lower() in ("interior", "font", "borders") else owner
            part = owner.name.lower() if inner is not owner else ""
            place = self.place(inner)
            where = self.place_words(place) if place is not None else self.x(inner)
            key = f"x.s.set.{part + '.' if part else ''}{low}"
            if low == "color" and v.kind == "Num" and isinstance(v.value, int):
                self._step(n, depth, t(key, a=where, b=t("x.colour", a=f"#{v.value & 255:02X}{v.value >> 8 & 255:02X}{v.value >> 16 & 255:02X}")), "look")
                return
            if t.has(key + "_none") and source(v).lower() in ("xlnone", "xlpatternnone", "xlcolorindexnone", "false", "xllinestylenone", "xlcolorindexautomatic"):
                self._step(n, depth, t(key + "_none", a=where), "look" if part else "step")
                return
            if low.startswith("numberformat") and v.kind == "Str" and v.value == "@":
                self._step(n, depth, t("x.s.as_text", a=where), "look")
                return
            if t.has(key):
                self._step(n, depth, t(key, a=where, b=self.x(v)), "look" if part or low in ("numberformat", "numberformatlocal", "columnwidth", "rowheight", "horizontalalignment", "verticalalignment", "wraptext") else "step")
                return
            # the look of a cell, or something of another object: the address of a mail is more than looks
            self._step(n, depth, t("x.s.setting", a=self.t("x.of", a=where, b=(owner.name + "." if part else "") + tg.name), b=self.x(v)), "look" if part or place is not None else "step")
            return
        if tg.kind == "Call":
            f = tg.func
            if f.kind == "Name" and f.name.lower() == "mid":
                self._step(n, depth, t("x.s.keep", a=self.x(tg), b=self.x(v)))
                return
            name = f.name if f.kind == "Name" else self.x(f.obj) if f.kind == "Member" and f.obj is not None else source(f)
            key = t.join([self.x(a) for _, a in tg.args])
            entry = t("x.lookup" if self._is_dict_name(f) or f.kind == "Member" else "x.element", a=name, b=key)
            if v.kind == "Bin" and v.op in ("+", "-") and source(v.a).lower() == source(tg).lower():
                self._step(n, depth, t("x.s.add" if v.op == "+" else "x.s.sub", a=entry, b=self.x(v.b)))
            else:
                self._step(n, depth, t("x.s.keep", a=entry, b=self.x(v)))
            return
        self._step(n, depth, t("x.s.keep", a=self.x(tg), b=self.x(v)))

    def _s_set(self, n: Node, depth: int) -> None:
        t, v = self.t, n.value
        if v.kind == "Nothing":
            self._step(n, depth, t("x.s.forget", a=self.x(n.target)), "quiet")
            return
        name = self._sheet_name(v)
        if name:
            self._step(n, depth, t("x.s.call_it", a=source(n.target), b=t("x.sheet", name=name)), "quiet")
            return
        add = self._add_sheet(v)
        if add:
            self._step(n, depth, t("x.s.set_add", a=source(n.target), b=add))
            return
        self._step(n, depth, t("x.s.call_it", a=source(n.target), b=self.x(v)), "quiet" if "createobject" in source(v).lower() or v.kind == "New" else "step")

    def _add_sheet(self, n: Node) -> str:
        c = n if n.kind == "Call" else Node("Call", n.line, func=n, args=[])
        if c.func.kind == "Member" and c.func.name.lower() == "add" and c.func.obj is not None and source(c.func.obj).lower().split(".")[-1] in ("worksheets", "sheets"):
            return self.t("x.s.add_sheet")
        return ""

    def _s_do1(self, n: Node, depth: int) -> None:
        t, c = self.t, n.call
        f, args = c.func, c.args
        add = self._add_sheet(c)
        if add:
            self._step(n, depth, add)
            return
        if f.kind == "Name":
            low = f.name.lower()
            a = [self.x(z) for _, z in args]
            if low in self.procs:
                self._step(n, depth, t("x.s.do_own", a=f.name, b=t.join(a)) if a else t("x.s.do_own0", a=f.name))
            elif low == "msgbox":
                if a:
                    self.now.says.append(a[0])
                self._step(n, depth, t("x.s.msgbox", a=a[0] if a else ""))
            else:
                self._step(n, depth, t("x.s.other", a=source(c)), "unknown")
            return
        if f.kind != "Member":
            self._step(n, depth, t("x.s.other", a=source(c)), "unknown")
            return
        low, owner = f.name.lower(), self.withs[-1] if f.obj is None and self.withs else f.obj
        inner, part = owner, ""
        if owner is not None and owner.kind == "Member" and owner.name.lower() in ("sort", "sortfields", "cells", "usedrange", "borders", "interior"):
            part = owner.name.lower()
        place = self.place(inner)
        where = self.place_words(place) if place is not None else self.x(inner) if inner is not None else ""
        if low in ("clearcontents", "clear", "delete", "insert", "pastespecial", "sort", "removeduplicates"):
            self._note(inner, True)
        named = {(k or "").lower(): self.x(v) for k, v in args}
        a = [self.x(v) for _, v in args]
        if low == "sort":
            self._step(n, depth, self._sort_words(where, args))
            return
        if part == "sortfields" and low in ("add", "add2", "clear"):
            down = "descending" in source(next((v for k, v in args if (k or "").lower() == "order"), None)).lower()
            self._step(n, depth, t("x.s.sort_clear") if low == "clear" else t("x.s.sort_by", a=t("x.s.sort_key", a=self._sort_column(args[0][1]), b=t("x.c.xldescending" if down else "x.c.xlascending"))), "quiet" if low == "clear" else "step")
            return
        if low == "copy" and ("after" in named or "before" in named):
            self._step(n, depth, t("x.s.copy_behind" if "after" in named else "x.s.copy_before", a=where, b=named.get("after") or named["before"]))
            return
        if low in ("copy", "cut") and args:
            self._note(args[0][1], True)
            self._step(n, depth, t(f"x.s.{low}_to", a=where, b=a[0]))
            return
        if low == "pastespecial":
            kind = source(args[0][1]).lower() if args else ""
            self._step(n, depth, t("x.s.paste_values" if "values" in kind else "x.s.paste_formats" if "formats" in kind else "x.s.paste", a=where))
            return
        if low == "autofilter":
            crit = named.get("criteria1") or (a[1] if len(a) > 1 else "")
            fld = named.get("field") or (a[0] if a else "")
            self._step(n, depth, t("x.s.filter", a=where, b=fld, c=crit) if crit else t("x.s.filter_off", a=where))
            return
        if low == "add" and len(a) >= 2 and self._is_dict_name(owner):
            self._step(n, depth, t("x.s.dict_add", a=where, b=a[0], c=a[1]))
            return
        key = f"x.s.do.{low}"
        if t.has(key):
            if low in self.CLEARS and (place is not None or low == "delete"):
                self.now.clears.append(t(key, a=where))
            self._step(n, depth, t(key, a=where, b=a[0] if a else "", c=a[1] if len(a) > 1 else ""), "look" if low == "autofit" else "quiet" if low in ("select", "activate") else "step")
            return
        self._step(n, depth, t("x.s.other", a=source(c)), "unknown")

    CLEARS = {"clear", "clearcontents", "delete", "removeduplicates"}

    def _is_dict_name(self, n: Node | None) -> bool:
        return n is not None and n.kind == "Name" and n.name.lower() in self.dicts

    def _sort_words(self, where: str, args: list) -> str:
        t = self.t
        named = {(k or ("key1", "order1", "key2", "type", "order2", "key3", "order3", "header")[min(i, 7)]).lower(): v for i, (k, v) in enumerate(args) if v.kind != "Missing"}
        keys = []
        for i in "123":
            if f"key{i}" in named:
                down = "descending" in source(named.get(f"order{i}")).lower() or source(named.get(f"order{i}")) == "2"
                keys.append(t("x.s.sort_key", a=self._sort_column(named[f"key{i}"]), b=t("x.c.xldescending" if down else "x.c.xlascending")))
        return t("x.s.sort", a=where, b=t("x.then").join(keys)) if keys else t("x.s.sort_plain", a=where)

    def _sort_column(self, n: Node) -> str:
        p = self.place(n, True)
        if p is not None and p.address and not p.col and (m := re.match("[A-Za-z]+", p.address)):
            p.col = number(m[0])
        return self._col_words(p.sheet, p.col) if p is not None and p.col else self.x(n)

    def _s_if(self, n: Node, depth: int) -> None:
        for i, (c, body, line) in enumerate(n.branches):
            self._step(n, depth, self.t("x.s.if" if i == 0 else "x.s.elseif", a=self.cond(c)), "if", line)
            self._block(body, depth + 1)
        if n.other:
            first = n.other[0].line
            self._step(n, depth, self.t("x.s.else"), "if", max(first - 1, n.line) if not n.get("single") else n.line)
            self._block(n.other, depth + 1)

    def _s_select(self, n: Node, depth: int) -> None:
        t, v = self.t, n.value
        plain = v.kind == "Bool" and v.value
        if not plain:
            self._step(n, depth, t("x.s.select", a=self._named(v)), "if")
        for tests, body, line in n.cases:
            parts = []
            for op, a, b in tests:
                if plain:
                    parts.append(self.cond(a))
                elif op == "=":
                    parts.append(self.x(a))
                elif op == "to":
                    parts.append(t("x.range_to", a=self.x(a), b=self.x(b)))
                else:
                    parts.append(t({"<": "x.is_lt", "<=": "x.is_le", ">": "x.is_gt", ">=": "x.is_ge", "=": "x.is_eq", "<>": "x.is_ne"}[a], b=self.x(b)))
            self._step(n, depth + (not plain), t("x.s.case", a=t("x.or_list").join(parts)), "if", line)
            self._block(body, depth + 1 + (not plain))
        if n.other:
            self._step(n, depth + (not plain), t("x.s.case_else"), "if", max(n.other[0].line - 1, n.line))
            self._block(n.other, depth + 1 + (not plain))

    def _s_for(self, n: Node, depth: int) -> None:
        t = self.t
        step = source(n.step) if n.step is not None else "1"
        rows = any(c.kind == "Call" and c.func.kind in ("Name", "Member") and c.func.name.lower() in ("cells", "rows", "range") and c.args and source(n.var).lower() in re.findall(r"\w+", source(c.args[0][1]).lower()) for c in walk(n.body))
        key = "x.s.for_rows" if rows and step == "1" else "x.s.for_rows_up" if rows and step == "-1" else "x.s.for" if step == "1" else "x.s.for_step"
        self._step(n, depth, t(key, v=source(n.var), a=self.x(n.start), b=self.x(n.stop), s=step), "loop")
        self._block(n.body, depth + 1)

    def _s_foreach(self, n: Node, depth: int) -> None:
        src = source(n.source).lower().split(".")[-1]
        what = self.t("x.every_sheet") if src in ("worksheets", "sheets") else self.x(n.source)
        self._step(n, depth, self.t("x.s.each", v=source(n.var), a=what), "loop")
        self._block(n.body, depth + 1)

    def _s_do(self, n: Node, depth: int) -> None:
        c = n.before if n.before is not None else n.after
        self._step(n, depth, self.t("x.s.until" if n.until else "x.s.while", a=self.cond(c)) if c is not None else self.t("x.s.forever"), "loop")
        self._block(n.body, depth + 1)

    def _s_with(self, n: Node, depth: int) -> None:
        self.withs.append(n.target)
        self._block(n.body, depth)
        self.withs.pop()

    def _s_exit(self, n: Node, depth: int) -> None:
        if n.what == "function" and not any(s.kind in ("Let", "Set") and s.line <= n.line and s.target.kind == "Name" and s.target.name.lower() == self.now.name.lower() for s in walk(self.procs[self.now.name.lower()][1].body)):
            kind = self.procs[self.now.name.lower()][1].rtype.lower()
            start = {"string": self.t("x.empty"), "boolean": self.t("x.false")}.get(kind, "0" if kind in _NUMERIC else self.t("x.empty"))
            self._step(n, depth, self.t("x.s.exit_fn", a=self.now.name, b=start))
            return
        self._step(n, depth, self.t("x.s.exit_loop" if n.what in ("for", "do") else "x.s.exit"))

    def _s_goto(self, n: Node, depth: int) -> None:
        self._step(n, depth, self.t("x.s.goto", a=n.label))

    _s_gosub = _s_goto

    def _s_return(self, n: Node, depth: int) -> None:
        self._step(n, depth, self.t("x.s.return"))

    def _s_label(self, n: Node, depth: int) -> None:
        self._step(n, depth, self.t("x.s.label", a=n.name), "quiet")

    def _s_onerror(self, n: Node, depth: int) -> None:
        self._step(n, depth, self.t("x.s.on_error_" + n.mode, a=n.get("label") or ""), "quiet" if n.mode == "off" else "warn")

    def _s_resume(self, n: Node, depth: int) -> None:
        self._step(n, depth, self.t("x.s.resume_again" if n.label == "0" else "x.s.resume_label" if n.label else "x.s.resume", a=n.label or ""))

    def _s_end(self, n: Node, depth: int) -> None:
        self._step(n, depth, self.t("x.s.end"))

    def _s_stop(self, n: Node, depth: int) -> None:
        self._step(n, depth, self.t("x.s.stop"), "quiet")

    def _s_file(self, n: Node, depth: int) -> None:
        self._step(n, depth, self.t("x.s.file", a=n.text), "outside")

    def _s_unknown(self, n: Node, depth: int) -> None:
        self._step(n, depth, self.t("x.s.other", a=n.text), "unknown")
