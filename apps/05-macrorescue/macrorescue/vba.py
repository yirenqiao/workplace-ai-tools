"""VBA text -> a tree. Written by hand, because the grammar that exists for ANTLR needs half a minute for 28 lines.

A statement that cannot be read becomes ``Unknown`` with its text. The rest of the macro stays readable, and nothing is
guessed: whatever is Unknown is shown to the person and is never converted.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any


class Node:
    """kind, line and whatever the kind needs. ``node.get("x")`` is None when there is no x."""
    __slots__ = ("kind", "line", "d")

    def __init__(self, kind: str, line: int = 0, **d: Any):
        self.kind, self.line, self.d = kind, line, d

    def __getattr__(self, name: str) -> Any:
        try:
            return self.d[name]
        except KeyError:
            raise AttributeError(f"{self.kind}.{name}") from None

    def get(self, name: str, default: Any = None) -> Any:
        return self.d.get(name, default)

    def __repr__(self) -> str:
        return f"{self.kind}({', '.join(f'{k}={v!r}' for k, v in self.d.items())})"


class SyntaxProblem(Exception):
    pass


@dataclass
class Tok:
    type: str           # num str date id op eol
    value: Any
    line: int
    space: bool = False         # a space stands before it
    text: str = ""


@dataclass
class Module:
    name: str
    procs: list[Node] = field(default_factory=list)
    consts: list[Node] = field(default_factory=list)
    vars: list[Node] = field(default_factory=list)
    types: list[Node] = field(default_factory=list)
    enums: list[Node] = field(default_factory=list)
    declares: list[Node] = field(default_factory=list)
    options: set[str] = field(default_factory=set)
    comments: dict[int, str] = field(default_factory=dict)
    unknown: list[Node] = field(default_factory=list)
    lines: list[str] = field(default_factory=list)
    kind: str = "standard"      # standard | sheet | workbook | class | form


# ---------------------------------------------------------------- words
_LETTER = r"A-Za-z_\u3005-\u3007\u3040-\u30ff\u31f0-\u31ff\u3400-\u9fff\uff10-\uff19\uff21-\uff3a\uff41-\uff5a\uff66-\uff9f\u00c0-\u024f"
_TOKEN = re.compile(rf"""
    (?P<space>[ \t\u3000]+)
  | (?P<hex>&[Hh][0-9A-Fa-f]+[&%]?|&[Oo][0-7]+[&%]?)
  | (?P<num>(?:\d+\.?\d*|\.\d+)(?:[EeDd][+-]?\d+)?[%&!\#@^]?)
  | (?P<str>"(?:[^"\r\n]|"")*"?)
  | (?P<date>\#[^\#\r\n]{{3,40}}\#)
  | (?P<bracket>\[[^\]\r\n]+\])
  | (?P<id>[{_LETTER}][{_LETTER}0-9]*[$%&!\#@]?)
  | (?P<op>:=|<>|<=|>=|=<|=>|[-+*/\\^&=<>(),.!;:\#?])
""", re.X)
_WORD_OPS = {"and", "or", "xor", "not", "mod", "like", "is", "eqv", "imp"}


def logical_lines(text: str) -> list[tuple[int, str]]:
    """(number of the first line, text); continued lines are joined with a mark, so that no line is lost."""
    out, buffer, start = [], "", 0
    for n, line in enumerate(text.replace("\r\n", "\n").replace("\r", "\n").split("\n"), 1):
        if not buffer:
            start = n
        if re.search(r"(?:^|[ \t])_[ \t]*$", line) and not _comment_at(line):
            buffer += re.sub(r"_[ \t]*$", " ", line)
            continue
        out.append((start, buffer + line))
        buffer = ""
    if buffer:
        out.append((start, buffer))
    return out


def _comment_at(line: str) -> int:
    """Position of the comment + 1, or 0."""
    inside = False
    for i, c in enumerate(line):
        if c == '"':
            inside = not inside
        elif c == "'" and not inside:
            return i + 1
    m = re.match(r"\s*(?:\d+\s+)?Rem(?=\s|$)", line, re.I)
    return m.end() - 2 if m else 0


def tokens(line: int, text: str) -> list[Tok]:
    out, pos, space = [], 0, True
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m:
            raise SyntaxProblem(f"unexpected {text[pos]!r}")
        kind, raw = m.lastgroup, m.group()
        pos = m.end()
        if kind == "space":
            space = True
            continue
        if kind == "hex":
            digits = raw[2:].rstrip("&%")
            value = int(digits, 16 if raw[1] in "Hh" else 8)
            if raw[-1] != "&":      # &HFFFF is -1 in VBA
                value = value - 0x10000 if 0x7FFF < value <= 0xFFFF else value
            out.append(Tok("num", value - 0x100000000 if value > 0x7FFFFFFF else value, line, space, raw))
        elif kind == "num":
            body, mark = raw.rstrip("%&!#@^"), raw[-1]
            whole = re.fullmatch(r"\d+", body) and mark not in "!#@"
            out.append(Tok("num", int(body) if whole else float(re.sub("[dD]", "e", body)), line, space, raw))
        elif kind == "str":
            out.append(Tok("str", raw[1:-1 if raw.endswith('"') and len(raw) > 1 else None].replace('""', '"'), line, space, raw))
        elif kind == "date":
            out.append(Tok("date", raw[1:-1].strip(), line, space, raw))
        elif kind == "bracket":
            out.append(Tok("bracket", raw[1:-1], line, space, raw))
        elif kind == "id":
            word = raw
            if word[-1] in "$%&!#@":
                if word[-1] == "!" and pos < len(text) and re.match(rf"[{_LETTER}\[]", text[pos]):      # Sheet1!A
                    word, pos = word[:-1], pos - 1
                    raw = word
                elif word[-1] == "&" and pos < len(text) and text[pos] not in " ),.=:":        # a&b
                    word, pos = word[:-1], pos - 1
                    raw = word
                else:
                    word = word[:-1]
            out.append(Tok("op" if word.lower() in _WORD_OPS else "id", word.lower() if word.lower() in _WORD_OPS else word, line, space, raw))
        else:
            out.append(Tok("op", {"=<": "<=", "=>": ">="}.get(raw, raw), line, space, raw))
        space = False
    return out


# ---------------------------------------------------------------- reading
_BLOCK_END = re.compile(r"^\s*(?:End\s+(?:If|Sub|Function|Property|Select|With|Type|Enum)|Next|Loop|Wend|Else|ElseIf|Case)\b", re.I)
_PREC = [{"imp"}, {"eqv"}, {"xor"}, {"or"}, {"and"}, None, {"=", "<>", "<", ">", "<=", ">=", "like", "is"}, {"&"}, {"+", "-"}, {"mod"}, {"\\"}, {"*", "/"}]


class Parser:
    def __init__(self, text: str, name: str = "Module1"):
        self.module = Module(name)
        self.module.lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        self.statements: list[tuple[int, str, list[Tok] | None]] = []
        self._prepare(text)
        self.at = 0
        self.t: list[Tok] = []
        self.p = 0

    # -- lines -> statements ------------------------------------------------------------------------------
    def _prepare(self, text: str) -> None:
        skipping: list[bool] = []
        for line, raw in logical_lines(text):
            at = _comment_at(raw)
            if at:
                comment = raw[at:].strip() if raw[at - 1] == "'" else re.sub(r"^\s*(?:\d+\s+)?Rem\s?", "", raw, flags=re.I).strip()
                self.module.comments[line] = comment
                raw = raw[:at - 1] if raw[at - 1] == "'" else ""
            m = re.match(r"\s*#(If|ElseIf|Else|End If)\b(.*)", raw, re.I)
            if m:       # conditional compilation: read what a current 64-bit Excel would use
                word = m[1].lower()
                yes = bool(re.search(r"vba7|win64|win32", m[2], re.I)) and not re.search(r"\bnot\b|\bmac\b", m[2], re.I)
                if word == "if":
                    skipping.append(not yes)
                elif word == "end if":
                    skipping and skipping.pop()
                elif skipping:
                    skipping[-1] = not skipping[-1] if word == "else" else not (skipping[-1] and yes)
                continue
            if any(skipping) or not raw.strip():
                continue
            if re.match(r"\s*Attribute\s+\S+\s*=", raw, re.I):
                continue
            try:
                toks = tokens(line, raw)
            except SyntaxProblem:
                self.statements.append((line, raw.strip(), None))
                continue
            self._split(line, raw, toks)

    def _split(self, line: int, raw: str, toks: list[Tok]) -> None:
        """"a = 1: b = 2" are two statements. A line with "If … Then x: y" stays together."""
        if len(toks) > 1 and toks[0].type == "num" and toks[1].type == "id":       # line numbers of very old code
            toks = toks[1:]
        if len(toks) >= 2 and toks[0].type == "id" and toks[1].value == ":" and not toks[1].space and toks[0].value.lower() not in ("else", "beep", "doevents", "end", "stop", "loop", "wend", "next"):
            self.statements.append((line, toks[0].value + ":", [Tok("label", toks[0].value, line)]))
            toks = toks[2:]
        if toks and toks[0].type == "id" and toks[0].value.lower() in ("if", "elseif") and self._then_continues(toks):
            self.statements.append((line, raw.strip(), toks))
            return
        part: list[Tok] = []
        for t in [*toks, Tok("op", ":", line)]:
            if t.type == "op" and t.value == ":":
                if part:
                    self.statements.append((line, "".join((" " if x.space and i else "") + (x.text or str(x.value)) for i, x in enumerate(part)) if len(part) < len(toks) else raw.strip(), part))
                part = []
            else:
                part.append(t)

    @staticmethod
    def _then_continues(toks: list[Tok]) -> bool:
        for i, t in enumerate(toks):
            if t.type == "id" and t.value.lower() == "then":
                return i + 1 < len(toks) and not (toks[i + 1].value == ":" and i + 2 == len(toks))
        return False

    # -- one statement ---------------------------------------------------------------------------------------
    def _load(self) -> bool:
        if self.at >= len(self.statements):
            return False
        self.line, self.text, toks = self.statements[self.at]
        self.t, self.p, self.bad = toks or [], 0, toks is None
        return True

    def peek(self, k: int = 0) -> Tok | None:
        return self.t[self.p + k] if self.p + k < len(self.t) else None

    def word(self, k: int = 0) -> str:
        t = self.peek(k)
        return t.value.lower() if t is not None and t.type == "id" else ""

    def op(self, *values: str) -> bool:
        t = self.peek()
        return t is not None and t.type == "op" and t.value in values

    def take(self, *words: str) -> bool:
        """Consumes these words when they all stand here."""
        for i, w in enumerate(words):
            t = self.peek(i)
            if t is None or str(t.value).lower() != w or t.type not in ("id", "op"):
                return False
        self.p += len(words)
        return True

    def need(self, value: str) -> None:
        if not self.take(value):
            raise SyntaxProblem(f"expected {value}")

    def name(self) -> str:
        t = self.peek()
        if t is None or t.type not in ("id", "bracket"):
            raise SyntaxProblem("expected a name")
        self.p += 1
        return t.value

    def done(self) -> bool:
        return self.p >= len(self.t)

    def end(self) -> None:
        if not self.done():
            raise SyntaxProblem(f"unexpected {self.t[self.p].text or self.t[self.p].value!r}")

    # -- the module ------------------------------------------------------------------------------------------
    def parse(self) -> Module:
        m = self.module
        while self._load():
            try:
                if self.bad:
                    raise SyntaxProblem("characters")
                self._top(m)
            except SyntaxProblem:
                m.unknown.append(Node("Unknown", self.line, text=self.text))
                self.at += 1
        self._nothing_lost(m)
        return m

    def _nothing_lost(self, m: Module) -> None:
        """Every line with a command must have arrived in the tree. One that has not is shown, not passed over."""
        have = {n.line for p in m.procs for n in walk(p.body)} | {n.line for n in m.unknown}
        for p in m.procs:
            for line, text, toks in self.statements:
                first = toks[0].value.lower() if toks and toks[0].type == "id" else ""
                if toks and p.line < line < p.end and line not in have and first not in _FRAME and not (first == "end" and len(toks) > 1):
                    have.add(line)
                    m.unknown.append(Node("Unknown", line, text=text))

    def _top(self, m: Module) -> None:
        first = self.word()
        if first == "option":
            m.options.add(self.text.lower().replace("option ", "").strip())
            self.at += 1
            return
        if re.match(r"def(bool|byte|int|lng|cur|sng|dbl|dec|date|str|obj|var)$", first):
            self.at += 1
            return
        private = first == "private"
        while self.word() in ("public", "private", "friend", "global", "static"):
            self.p += 1
        w = self.word()
        if w == "declare":
            m.declares.append(Node("Declare", self.line, text=self.text, name=next((self.t[i + 1].value for i, t in enumerate(self.t[:-1]) if t.type == "id" and t.value.lower() in ("sub", "function")), ""),
                                   lib=next((self.t[i + 1].value for i, t in enumerate(self.t[:-1]) if t.type == "id" and t.value.lower() == "lib"), ""), safe=any(t.type == "id" and t.value.lower() == "ptrsafe" for t in self.t)))
            self.at += 1
        elif w in ("sub", "function", "property"):
            m.procs.append(self._proc(private))
        elif w == "const":
            self.p += 1
            m.consts += self._consts()
            self.at += 1
        elif w == "type":
            self.p += 1
            m.types.append(self._type())
        elif w == "enum":
            self.p += 1
            m.enums.append(self._enum())
        elif w == "event" or w == "implements":
            raise SyntaxProblem(w)
        elif self.p or w == "dim":
            if w in ("dim", "withevents"):
                self.p += 1
            m.vars.append(Node("Dim", self.line, vars=self._variables()))
            self.at += 1
        else:
            raise SyntaxProblem("outside of a procedure")

    def _type(self) -> Node:
        node = Node("Type", self.line, name=self.name(), fields=[])
        self.at += 1
        while self._load() and not (self.word() == "end" and self.word(1) == "type"):
            node.fields.extend(self._variables())
            self.at += 1
        self.at += 1
        return node

    def _enum(self) -> Node:
        node = Node("Enum", self.line, name=self.name(), items=[])
        self.at += 1
        while self._load() and not (self.word() == "end" and self.word(1) == "enum"):
            n = self.name()
            node.items.append((n, self.expr() if self.take("=") else None))
            self.at += 1
        self.at += 1
        return node

    def _proc(self, private: bool) -> Node:
        kind = self.word()
        self.p += 1
        accessor = ""
        if kind == "property":
            accessor = self.word()
            self.p += 1
        node = Node("Proc", self.line, what=kind, accessor=accessor, name=self.name(), params=[], rtype="", body=[], private=private, end=self.line)
        if self.take("("):
            while not self.op(")"):
                p = {"optional": False, "byref": True, "array": False, "default": None, "type": "", "many": False}
                while self.word() in ("optional", "byval", "byref", "paramarray") and self.peek(1) is not None and self.peek(1).type == "id":
                    p["optional"] |= self.word() == "optional"
                    p["byref"] = p["byref"] and self.word() != "byval"
                    p["many"] |= self.word() == "paramarray"
                    self.p += 1
                p["name"] = self.name()
                if self.take("("):
                    self.need(")")
                    p["array"] = True
                if self.take("as"):
                    p["type"] = self._typename()
                if self.take("="):
                    p["default"] = self.expr()
                node.params.append(p)
                if not self.take(","):
                    break
            self.need(")")
        if self.take("as"):
            node.d["rtype"] = self._typename()
            if self.take("("):
                self.need(")")
                node.d["rarray"] = True
        self.end()
        self.at += 1
        node.d["body"] = self._block(lambda: self.word() == "end" and self.word(1) == kind)
        node.d["end"] = self.line
        self.at += 1
        return node

    def _typename(self) -> str:
        new = self.take("new")
        out = self.name()
        while self.take("."):
            out += "." + self.name()
        if self.take("*"):
            self.expr()
        return ("New " if new else "") + out

    def _variables(self) -> list[dict]:
        out = []
        while True:
            v: dict = {"name": self.name(), "dims": None, "type": "", "new": False}
            raw = self.t[self.p - 1].text
            if raw and raw[-1] in "$%&!#@":
                v["type"] = {"$": "String", "%": "Integer", "&": "Long", "!": "Single", "#": "Double", "@": "Currency"}[raw[-1]]
            if self.take("("):
                v["dims"] = []
                while not self.op(")"):
                    a = self.expr()
                    v["dims"].append((a, self.expr()) if self.take("to") else (None, a))
                    if not self.take(","):
                        break
                self.need(")")
            if self.take("as"):
                t = self._typename()
                v["new"], v["type"] = t.startswith("New "), t.removeprefix("New ")
            out.append(v)
            if not self.take(","):
                break
        self.end()
        return out

    def _consts(self) -> list[Node]:
        out = []
        while True:
            line, n = self.line, self.name()
            t = self._typename() if self.take("as") else ""
            self.need("=")
            out.append(Node("Const", line, name=n, type=t, value=self.expr()))
            if not self.take(","):
                break
        self.end()
        return out

    # -- statements -------------------------------------------------------------------------------------------
    def _block(self, stop) -> list[Node]:
        out: list[Node] = []
        while self._load():
            if not self.bad and stop():
                return out
            if re.match(r"\s*End\s+(?:Sub|Function|Property)\b", self.text, re.I):
                self.line = max(1, self.line)
                raise_end = Node("Unknown", self.line, text="(End)")
                out.append(raise_end)
                self.at -= 1        # the procedure that is around this block still has to see its own end
                self.statements.insert(self.at + 1, (self.line, "", []))
                return out
            begin = self.at
            try:
                if self.bad:
                    raise SyntaxProblem("characters")
                out += self._statement()
            except SyntaxProblem as exc:
                self.at = begin
                self._load()
                out.append(Node("Unknown", self.line, text=self.text, why=str(exc)))
                self.at += 1
        return out

    def _statement(self) -> list[Node]:
        t, line, w = self.t[0] if self.t else None, self.line, self.word()
        if t is None:
            self.at += 1
            return []
        if t.type == "label":
            self.at += 1
            return [Node("Label", line, name=t.value)]
        if w == "if":
            return [self._if()]
        if w == "select":
            return [self._select()]
        if w == "for":
            return [self._for()]
        if w == "do" or w == "while":
            return [self._do()]
        if w == "with":
            self.p += 1
            target = self.expr()
            self.end()
            self.at += 1
            body = self._block(lambda: self.word() == "end" and self.word(1) == "with")
            self.at += 1
            return [Node("With", line, target=target, body=body, end=self.line)]
        out = self._simple()
        self.end()
        self.at += 1
        return out

    def _if(self) -> Node:
        line = self.line
        self.p += 1
        cond = self.expr()
        self.need("then")
        if not self.done():         # everything on one line
            return self._one_line_if(line, cond)
        node = Node("If", line, branches=[], other=None, end=line)
        self.at += 1

        def stop() -> bool:
            return self.word() in ("else", "elseif") or self.word() == "end" and self.word(1) == "if"
        node.branches.append((cond, self._block(stop), line))
        while self._load():
            if self.word() == "elseif" or self.word() == "else" and self.word(1) == "if":
                at = self.line
                self.p += 1 if self.word() == "elseif" else 2
                cond = self.expr()
                self.need("then")
                rest = self.t[self.p:]
                self.at += 1
                if rest:
                    self.statements.insert(self.at, (at, self.text, rest))
                node.branches.append((cond, self._block(stop), at))
            elif self.word() == "else":
                rest, at = self.t[1:], self.line
                self.at += 1
                if rest:
                    self.statements.insert(self.at, (at, self.text, rest))
                node.d["other"] = self._block(stop)
            else:
                break
        node.d["end"] = self.line
        self.at += 1
        return node

    def _one_line_if(self, line: int, cond: Node) -> Node:
        """If a Then b: c Else d"""
        toks, text = self.t[self.p:], self.text
        depth, cut = 0, None
        for i, t in enumerate(toks):
            if t.type == "id" and t.value.lower() == "if":
                depth += 1
            if t.type == "id" and t.value.lower() == "else":
                if depth == 0:
                    cut = i
                    break
                depth -= 1
        yes, no = toks[:cut], toks[cut + 1:] if cut is not None else []

        def part(ts: list[Tok]) -> list[Node]:
            out: list[Node] = []
            chunk: list[Tok] = []
            for i, t in enumerate([*ts, Tok("op", ":", line)]):
                if not chunk and t.type == "id" and t.value.lower() == "if":          # everything behind it belongs to this inner If
                    self.t, self.p, at = ts[i:], 1, self.at
                    c = self.expr()
                    self.need("then")
                    out.append(self._one_line_if(line, c))
                    self.at = at            # still the same line
                    return out
                if t.type == "op" and t.value == ":":
                    if chunk:
                        if chunk[0].type == "num" and len(chunk) == 1:
                            out.append(Node("GoTo", line, label=str(chunk[0].value)))
                        else:
                            self.t, self.p = chunk, 0
                            out += self._simple()
                            self.end()
                    chunk = []
                else:
                    chunk.append(t)
            return out
        node = Node("If", line, branches=[(cond, part(yes), line)], other=part(no) if no else None, end=line, single=True)
        self.t, self.p, self.text = [], 0, text
        self.at += 1
        return node

    def _select(self) -> Node:
        node = Node("Select", self.line, value=None, cases=[], other=None, end=self.line)
        self.p += 1
        self.need("case")
        node.d["value"] = self.expr()
        self.end()
        self.at += 1

        def stop() -> bool:
            return self.word() == "case" or self.word() == "end" and self.word(1) == "select"
        self._block(stop)
        while self._load() and self.word() == "case":
            line = self.line
            self.p += 1
            if self.take("else"):
                rest = self.t[self.p:]
                self.at += 1
                if rest:
                    self.statements.insert(self.at, (line, self.text, rest))
                node.d["other"] = self._block(stop)
                continue
            tests = []
            while True:
                if self.take("is"):
                    op = self.peek().value if self.peek() else ""
                    self.p += 1
                    tests.append(("is", op, self.expr()))
                elif self.op("<", ">", "<=", ">=", "<>"):
                    op = self.peek().value
                    self.p += 1
                    tests.append(("is", op, self.expr()))
                else:
                    a = self.expr()
                    tests.append(("to", a, self.expr()) if self.take("to") else ("=", a, None))
                if not self.take(","):
                    break
            self.end()
            self.at += 1
            node.cases.append((tests, self._block(stop), line))
        node.d["end"] = self.line
        self.at += 1
        return node

    def _for(self) -> Node:
        line = self.line
        self.p += 1

        def stop() -> bool:
            return self.word() == "next"
        if self.take("each"):
            var = self.postfix()
            self.need("in")
            node = Node("ForEach", line, var=var, source=self.expr(), body=[], end=line)
        else:
            var = self.postfix()
            self.need("=")
            start = self.expr()
            self.need("to")
            stop_at = self.expr()
            node = Node("For", line, var=var, start=start, stop=stop_at, step=self.expr() if self.take("step") else None, body=[], end=line)
        self.end()
        self.at += 1
        node.d["body"] = self._block(stop)
        node.d["end"] = self.line
        # "Next j, i" closes two loops
        if self._load() and self.word() == "next" and any(t.value == "," for t in self.t):
            i = next(i for i, t in enumerate(self.t) if t.value == ",")
            self.statements[self.at] = (self.line, self.text, [self.t[0], *self.t[i + 1:]])
        else:
            self.at += 1
        return node

    def _do(self) -> Node:
        line, first = self.line, self.word()
        self.p += 1
        node = Node("Do", line, before=None, after=None, until=False, body=[], end=line)
        if first == "while":
            node.d["before"] = self.expr()
        elif self.word() in ("while", "until"):
            node.d["until"] = self.word() == "until"
            self.p += 1
            node.d["before"] = self.expr()
        self.end()
        self.at += 1
        close = "wend" if first == "while" else "loop"
        node.d["body"] = self._block(lambda: self.word() == close)
        if self._load() and self.word() == close:
            self.p += 1
            if self.word() in ("while", "until"):
                node.d["until"] = self.word() == "until"
                self.p += 1
                node.d["after"] = self.expr()
        node.d["end"] = self.line
        self.at += 1
        return node

    def _simple(self) -> list[Node]:
        """A statement without a block."""
        line, w = self.line, self.word()
        nxt = self.word(1)
        if w in ("dim", "static", "private", "public"):
            self.p += 1
            if self.word() == "const":
                self.p += 1
                return self._consts()
            return [Node("Dim", line, vars=self._variables(), static=w == "static")]
        if w == "const":
            self.p += 1
            return self._consts()
        if w == "redim":
            self.p += 1
            keep = self.take("preserve")
            out = []
            while True:
                target = self.postfix(calls=False)
                self.need("(")
                dims = []
                while True:
                    a = self.expr()
                    dims.append((a, self.expr()) if self.take("to") else (None, a))
                    if not self.take(","):
                        break
                self.need(")")
                if self.take("as"):
                    self._typename()
                out.append(Node("ReDim", line, target=target, dims=dims, preserve=keep))
                if not self.take(","):
                    return out
        if w == "erase":
            self.p += 1
            return [Node("Erase", line, target=self.postfix())]
        if w == "set":
            self.p += 1
            target = self.postfix()
            self.need("=")
            return [Node("Set", line, target=target, value=self.expr())]
        if w == "let" and nxt:
            self.p += 1
        if w == "call":
            self.p += 1
            return [Node("Do1", line, call=self._as_call(self.postfix()))]
        if w == "exit" and nxt in ("sub", "function", "property", "for", "do"):
            self.p += 2
            return [Node("Exit", line, what=nxt)]
        if w in ("goto", "gosub"):
            self.p += 1
            label = self.peek()
            self.p += 1
            return [Node("GoTo" if w == "goto" else "GoSub", line, label=str(label.value) if label else "")]
        if w == "return" and len(self.t) == 1:
            self.p += 1
            return [Node("Return", line)]
        if w == "on" and nxt == "error":
            self.p += 2
            if self.take("resume", "next"):
                return [Node("OnError", line, mode="next", label="")]
            self.need("goto")
            t = self.peek()
            self.p += 1
            if t is not None and t.value == "-":
                self.p += 1
                return [Node("OnError", line, mode="off", label="")]
            return [Node("OnError", line, mode="off" if t is not None and t.value == 0 else "goto", label=str(t.value) if t else "")]
        if w == "resume" and self.p + 2 >= len(self.t):
            self.p += 1
            label = "0"         # Resume alone does the same statement again; Resume Next has the label ""
            if not self.done():
                label = str(self.peek().value)
                label = "" if label.lower() == "next" else label
                self.p += 1
            return [Node("Resume", line, label=label)]
        if w == "end" and len(self.t) - self.p == 1:
            self.p += 1
            return [Node("End", line)]
        if w == "stop" and len(self.t) - self.p == 1:
            self.p += 1
            return [Node("Stop", line)]
        if w in ("open", "close", "print", "write", "input", "line", "get", "put", "seek", "lock", "unlock", "reset", "name") and self._file_statement(w):
            words = [t for t in self.t[self.p:]]
            self.p = len(self.t)
            return [Node("File", line, what=w, text=self.text, tokens=words)]
        target = self.postfix(statement=True)
        if self.take("="):
            return [Node("Let", line, target=target, value=self.expr())]
        if self.op("+", "-", "&", "*") and self.peek(1) is not None and self.peek(1).value == "=":
            raise SyntaxProblem("not VBA")
        call = self._as_call(target)
        if not self.done():
            if target.kind == "Call":
                raise SyntaxProblem("arguments")
            call = Node("Call", line, func=target, args=self._args(None))
        return [Node("Do1", line, call=call)]

    def _file_statement(self, w: str) -> bool:
        rest = self.t[self.p + 1:]
        if w == "open":
            return any(t.type == "id" and t.value.lower() == "for" for t in rest) and any(t.type == "id" and t.value.lower() == "as" for t in rest)
        if w == "name":
            return any(t.type == "id" and t.value.lower() == "as" for t in rest)
        if w in ("close", "reset"):
            return not rest or rest[0].value == "#" or rest[0].type in ("num", "id") and self.peek(1).value != "="
        if w == "line":
            return self.word(1) == "input"
        return bool(rest) and rest[0].value == "#"

    @staticmethod
    def _as_call(node: Node) -> Node:
        return node if node.kind == "Call" else Node("Call", node.line, func=node, args=[])

    # -- expressions -------------------------------------------------------------------------------------------
    def expr(self, level: int = 0) -> Node:
        if level == 5:
            if self.op("not"):
                line = self.line
                self.p += 1
                return Node("Un", line, op="not", x=self.expr(5))
            return self.expr(6)
        if level >= len(_PREC):
            return self._unary()
        left = self.expr(level + 1)
        while self.op(*_PREC[level]):
            op = self.t[self.p].value
            self.p += 1
            left = Node("Bin", self.line, op=op, a=left, b=self.expr(level + 1) if not (level < 5 and self.op("not")) else self.expr(5))
        return left

    def _unary(self) -> Node:
        if self.op("-", "+"):
            op = self.t[self.p].value
            self.p += 1
            x = self._unary()
            return x if op == "+" else Node("Num", x.line, value=-x.value) if x.kind == "Num" else Node("Un", self.line, op="-", x=x)
        x = self._power()
        return x

    def _power(self) -> Node:
        x = self.postfix()
        while self.op("^"):
            self.p += 1
            y = self._unary() if self.op("-", "+") else self.postfix()
            x = Node("Bin", self.line, op="^", a=x, b=y)
        return x

    def postfix(self, statement: bool = False, calls: bool = True) -> Node:
        x = self._atom()
        while True:
            t = self.peek()
            if t is None or t.type != "op":
                return x
            if t.value == "." and not (statement and t.space):
                self.p += 1
                n = self.peek()
                if n is None or n.type not in ("id", "bracket") and n.value not in _WORD_OPS:
                    raise SyntaxProblem("a name is missing after the point")
                self.p += 1
                x = Node("Member", self.line, obj=x, name=n.value)
            elif t.value == "!" and not t.space:
                self.p += 1
                x = Node("Call", self.line, func=x, args=[(None, Node("Str", self.line, value=self.name()))])
            elif t.value == "(" and calls:
                if statement and t.space and self._closes_statement():
                    return x
                self.p += 1
                x = Node("Call", self.line, func=x, args=self._args(")"))
                self.need(")")
            else:
                return x

    def _closes_statement(self) -> bool:
        """"Foo (x)" and "Foo (x), y" give an argument; "Cells (1, 2) = 3" is an index."""
        depth = 0
        for i in range(self.p, len(self.t)):
            v = self.t[i].value if self.t[i].type == "op" else ""
            depth += (v == "(") - (v == ")")
            if depth == 0:
                rest = self.t[i + 1] if i + 1 < len(self.t) else None
                return rest is None or rest.value not in ("=", ".", "!", "(")
        return False

    def _args(self, close: str | None) -> list[tuple[str | None, Node]]:
        out: list[tuple[str | None, Node]] = []
        while not (self.done() or close and self.op(close)):
            if self.op(","):
                out.append((None, Node("Missing", self.line)))
                self.p += 1
                if self.done() or close and self.op(close):
                    out.append((None, Node("Missing", self.line)))
                continue
            named = None
            nxt = self.peek(1)
            if nxt is not None and nxt.type == "op" and nxt.value == ":=":
                named = str(self.peek().value)
                self.p += 2
            if self.word() in ("byval", "byref"):
                self.p += 1
            out.append((named, self.expr()))
            if not self.take(","):
                break
            if self.done() or close and self.op(close):
                out.append((None, Node("Missing", self.line)))
        return out

    def _atom(self) -> Node:
        t = self.peek()
        if t is None:
            raise SyntaxProblem("the statement is not complete")
        self.p += 1
        line = self.line
        if t.type == "num":
            return Node("Num", line, value=t.value)
        if t.type == "str":
            return Node("Str", line, value=t.value)
        if t.type == "date":
            return Node("Date", line, value=t.value)
        if t.type == "bracket":
            return Node("Bracket", line, text=t.value)
        if t.type == "op":
            if t.value == "(":
                x = self.expr()
                self.need(")")
                return Node("Paren", line, x=x)
            if t.value == ".":
                n = self.peek()
                if n is None or n.type != "id" and n.value not in _WORD_OPS:
                    raise SyntaxProblem("a name is missing after the point")
                self.p += 1
                return Node("Member", line, obj=None, name=n.value)
            if t.value == "not":
                return Node("Un", line, op="not", x=self.expr(5))
            raise SyntaxProblem(f"unexpected {t.value}")
        low = t.value.lower()
        if low in ("true", "false"):
            return Node("Bool", line, value=low == "true")
        if low in ("nothing", "empty", "null"):
            return Node(low.capitalize(), line)
        if low == "new":
            return Node("New", line, type=self._typename())
        if low == "typeof":
            x = self.postfix()
            self.need("is")
            return Node("TypeOf", line, x=x, type=self._typename())
        if low == "addressof":
            raise SyntaxProblem("AddressOf")
        return Node("Name", line, name=t.value)


_FRAME = {"else", "elseif", "case", "next", "loop", "wend"}          # these lines close or divide a block


def parse(text: str, name: str = "Module1") -> Module:
    return Parser(text, name).parse()


# ---------------------------------------------------------------- walking
def children(node: Node):
    """All nodes directly below this one, in reading order."""
    for v in node.d.values():
        yield from _nodes(v)


def _nodes(v):
    if isinstance(v, Node):
        yield v
    elif isinstance(v, (list, tuple)):
        for x in v:
            yield from _nodes(x)
    elif isinstance(v, dict):
        for x in v.values():
            yield from _nodes(x)


def us_date(s: str) -> str:
    """The text of a date between # signs. VBA stores it month first in every country: 1/4/2026 -> 2026/1/4"""
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})(.*)$", s)
    return f"{m[3]}/{m[1]}/{m[2]}{m[4]}" if m else s


def walk(node: Node | list):
    """This node and everything below it."""
    if isinstance(node, list):
        for n in node:
            yield from walk(n)
        return
    yield node
    for c in children(node):
        yield from walk(c)


_BLOCKS = ("body", "branches", "other", "cases")


def source(x: Node | None) -> str:
    """An expression as VBA text again, in one uniform way."""
    if x is None:
        return ""
    k = x.kind
    if k == "Num":
        return repr(x.value) if isinstance(x.value, int) else f"{x.value:g}"
    if k == "Str":
        return '"' + x.value.replace('"', '""') + '"'
    if k == "Date":
        return f"#{x.value}#"
    if k == "Bool":
        return str(x.value)
    if k in ("Nothing", "Empty", "Null"):
        return k
    if k == "Name":
        return x.name
    if k == "Bracket":
        return f"[{x.text}]"
    if k == "Member":
        return f"{source(x.obj)}.{x.name}"
    if k == "Call":
        return f"{source(x.func)}({', '.join((f'{n}:=' if n else '') + source(a) for n, a in x.args)})"
    if k == "Paren":
        return f"({source(x.x)})"
    if k == "Bin":
        op = x.op if not x.op.isalpha() else x.op.capitalize()
        return f"{source(x.a)} {op} {source(x.b)}"
    if k == "Un":
        return f"Not {source(x.x)}" if x.op == "not" else f"-{source(x.x)}"
    if k == "New":
        return f"New {x.type}"
    if k == "TypeOf":
        return f"TypeOf {source(x.x)} Is {x.type}"
    return ""
