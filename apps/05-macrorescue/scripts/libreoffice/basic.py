"""The old macro as text for LibreOffice.

LibreOffice has its own VBA engine, written by other people: when it and the new Python give the same cells, two
independent programs agree. It lacks a few things that Excel has, so these are replaced by small routines of ours:
the dictionary, message boxes, today's date, and adding a sheet at the end (LibreOffice 24 returns the wrong sheet).
Everything else stays the text of the macro.
"""
from __future__ import annotations

import re

from macrorescue.convert import Converter, Unsupported
from macrorescue.vba import Module, Node, source

DICTIONARY = """Rem Attribute VBA_ModuleType=VBAClassModule
Option VBASupport 1
Option ClassModule
Private ks() As Variant, vs() As Variant, n As Long
Public CompareMode As Long
Private Function Find(k) As Long
  Dim i As Long
  Find = -1
  For i = 0 To n - 1
    If (VarType(ks(i)) = 8) = (VarType(k) = 8) Then
      If VarType(k) = 8 And CompareMode = 1 Then
        If StrComp(ks(i), k, 1) = 0 Then
          Find = i
          Exit Function
        End If
      ElseIf ks(i) = k Then
        Find = i
        Exit Function
      End If
    End If
  Next i
End Function
Public Function Exists(k) As Boolean
  Exists = Find(k) >= 0
End Function
Public Sub Add(k, v)
  If Find(k) >= 0 Then Err.Raise 457
  ReDim Preserve ks(n)
  ReDim Preserve vs(n)
  ks(n) = k
  If IsObject(v) Then
    Set vs(n) = v
  Else
    vs(n) = v
  End If
  n = n + 1
End Sub
Public Function GetItem(k) As Variant
  Dim i As Long
  i = Find(k)
  If i < 0 Then
    Add k, Empty
    i = n - 1
  End If
  If IsObject(vs(i)) Then
    Set GetItem = vs(i)
  Else
    GetItem = vs(i)
  End If
End Function
Public Sub SetItem(k, v)
  Dim i As Long
  i = Find(k)
  If i < 0 Then
    Add k, v
  Else
    vs(i) = v
  End If
End Sub
Public Sub Remove(k)
  Dim i As Long, j As Long
  i = Find(k)
  If i < 0 Then Err.Raise 32811
  For j = i To n - 2
    ks(j) = ks(j + 1)
    vs(j) = vs(j + 1)
  Next j
  n = n - 1
End Sub
Public Sub RemoveAll()
  n = 0
End Sub
Public Property Get Count() As Long
  Count = n
End Property
Public Function Keys() As Variant
  Dim a() As Variant, i As Long
  If n = 0 Then
    Keys = Array()
    Exit Function
  End If
  ReDim a(n - 1)
  For i = 0 To n - 1
    a(i) = ks(i)
  Next i
  Keys = a
End Function
Public Function Items() As Variant
  Dim a() As Variant, i As Long
  If n = 0 Then
    Items = Array()
    Exit Function
  End If
  ReDim a(n - 1)
  For i = 0 To n - 1
    a(i) = vs(i)
  Next i
  Items = a
End Function
"""
HELPERS = """
Public MR_Log As String
Public MR_Answers As String
Function MR_AddSheet(wb, mode, ref) As Object
  Dim names As String, s As Object
  For Each s In wb.Worksheets
    names = names & "/" & s.Name & "/"
  Next s
  If mode = 1 Then
    wb.Worksheets.Add Before:=ref
  ElseIf mode = 2 Then
    wb.Worksheets.Add After:=ref
  Else
    wb.Worksheets.Add
  End If
  For Each s In wb.Worksheets
    If InStr(names, "/" & s.Name & "/") = 0 Then
      s.Activate
      Set MR_AddSheet = s
      Exit Function
    End If
  Next s
End Function
Function MR_Answer(fallback) As Variant
  Dim i As Long
  If MR_Answers = "" Then
    MR_Answer = fallback
    Exit Function
  End If
  i = InStr(MR_Answers, Chr(10))
  MR_Answer = Left(MR_Answers, i - 1)
  MR_Answers = Mid(MR_Answers, i + 1)
End Function
Function MR_MsgBox(text, Optional kind, Optional title) As Long
  Dim k As Long, a As String
  If Not IsMissing(kind) Then k = kind
  MR_Log = MR_Log & text & Chr(1)
  MR_MsgBox = 1
  If (k And 7) = 3 Or (k And 7) = 4 Then MR_MsgBox = 6
  If (k And 7) <> 0 Then
    a = MR_Answer("")
    If a = "いいえ" Or a = "no" Then MR_MsgBox = 7
    If a = "キャンセル" Or a = "cancel" Then MR_MsgBox = 2
  End If
End Function
Function MR_InputBox(text, Optional title, Optional default) As Variant
  Dim d As String
  If Not IsMissing(default) Then d = default
  MR_Log = MR_Log & text & Chr(1)
  MR_InputBox = MR_Answer(d)
End Function
Function MR_Date() As Date
  MR_Date = DateSerial({y}, {m}, {d})
End Function
Function MR_Now() As Date
  MR_Now = DateSerial({y}, {m}, {d}) + TimeSerial({h}, {n}, {s})
End Function
Function MR_Array1(ParamArray p()) As Variant
  Dim a() As Variant, i As Long
  ReDim a(1 To UBound(p) + 1)
  For i = 0 To UBound(p)
    a(i + 1) = p(i)
  Next i
  MR_Array1 = a
End Function
"""


class Writer(Converter):
    """Uses what the converter knows about types, and writes Basic instead of Python."""

    def write(self, module: Module) -> str:
        self._collect()
        for p in module.procs:
            self.back[p.name.lower()] = []
        self.module = module
        out = ["Rem Attribute VBA_ModuleType=VBAModule", "Option VBASupport 1", *(f"Option {o}" for o in sorted(module.options) if o != "explicit" and not o.startswith("private"))]
        for t in module.types:
            out += [f"Type {t.name}", *(f"  {self._var(f)}" for f in t.fields), "End Type"]
        for e in module.enums:
            out += [f"Enum {e.name}", *(f"  {n}{'' if v is None else ' = ' + source(v)}" for n, v in e.items), "End Enum"]
        for c in module.consts:
            out.append(f"Const {c.name}{' As ' + c.type if c.type else ''} = {source(c.value)}")
        for d in module.vars:
            out += [f"Dim {self._var(v)}" for v in d.vars]
        for p in module.procs:
            self.result.problems.clear()
            self._start(p)
            out += self._procedure(p)
        return "\n".join(out) + "\n"

    def _start(self, p: Node) -> None:
        from macrorescue.convert import _Scope
        self.s = _Scope(p)
        self.withs, self.loops = [], []
        self._declare(p)
        self._infer(p)

    def _var(self, v: dict) -> str:
        dims = "" if v["dims"] is None else "(" + ", ".join((source(a) + " To " if a is not None else "") + self.e(b) for a, b in v["dims"]) + ")"
        kind = v["type"]
        if kind.lower() in ("scripting.dictionary", "dictionary"):
            kind = "Object"
        return f"{v['name']}{dims}{' As ' + ('New ' if v['new'] and kind != 'Object' else '') + kind if kind else ''}"

    def _procedure(self, p: Node) -> list[str]:
        params = []
        for q in p.params:
            params.append(("Optional " if q["optional"] else "") + ("" if q["byref"] else "ByVal ") + ("ParamArray " if q["many"] else "") + q["name"] + ("()" if q["array"] else "") + (f" As {q['type']}" if q["type"] else "") + (f" = {source(q['default'])}" if q["default"] is not None else ""))
        kind = p.what.capitalize()
        return [f"{kind} {p.name}({', '.join(params)}){' As ' + p.rtype if p.rtype else ''}", *self._list(p.body), f"End {kind}"]

    def _list(self, body: list[Node]) -> list[str]:
        out: list[str] = []
        for n in body:
            out += ["  " + x for x in self._one(n)]
        return out

    # -- statements ------------------------------------------------------------------------------------------
    def _one(self, n: Node) -> list[str]:
        k, e = n.kind, self.e
        if k == "Dim":
            out = []
            for v in n.vars:
                out.append(("Static " if n.get("static") else "Dim ") + self._var(v))
                if v["new"] and v["type"].lower() in ("scripting.dictionary", "dictionary"):
                    out.append(f"Set {v['name']} = New MR_Dictionary")
            return out
        if k == "Const":
            return [f"Const {n.name}{' As ' + n.type if n.type else ''} = {e(n.value)}"]
        if k == "ReDim":
            return [f"ReDim {'Preserve ' if n.preserve else ''}{e(n.target)}({', '.join((e(a) + ' To ' if a is not None else '') + e(b) for a, b in n.dims)})"]
        if k == "Erase":
            return [f"Erase {e(n.target)}"]
        if k == "Let":
            t = n.target
            if t.kind == "Call" and self._is_dict(t.func):
                return [f"{e(t.func)}.SetItem {', '.join(e(a) for _, a in t.args)}, {e(n.value)}"]
            if t.kind == "Call" and t.func.kind == "Member" and t.func.name.lower() == "item" and self._is_dict(t.func.obj):
                return [f"{e(t.func.obj)}.SetItem {', '.join(e(a) for _, a in t.args)}, {e(n.value)}"]
            return [f"{e(t)} = {e(n.value)}"]
        if k == "Set":
            return [f"Set {e(n.target)} = {e(n.value)}"]
        if k == "Do1":
            c = n.call
            add = self._add_sheet(c)
            if add:
                return [f"MR_Dummy = {add}.Name"]
            name = c.func.name.lower() if c.func.kind == "Name" else ""
            f = {"msgbox": "MR_MsgBox"}.get(name) or e(c.func)
            args = ", ".join((f"{a}:=" if a else "") + e(x) for a, x in c.args)
            return [f"{f} {args}".rstrip()]
        if k == "If":
            out = []
            for i, (c, b, _) in enumerate(n.branches):
                out += [f"{'If' if i == 0 else 'ElseIf'} {e(c)} Then", *self._list(b)]
            if n.other is not None:
                out += ["Else", *self._list(n.other)]
            return [*out, "End If"]
        if k == "Select":
            out = [f"Select Case {e(n.value)}"]
            for tests, b, _ in n.cases:
                out += ["Case " + ", ".join(e(a) if t == "=" else f"{e(a)} To {e(x)}" if t == "to" else f"Is {a} {e(x)}" for t, a, x in tests), *self._list(b)]
            if n.other is not None:
                out += ["Case Else", *self._list(n.other)]
            return [*out, "End Select"]
        if k == "For":
            return [f"For {e(n.var)} = {e(n.start)} To {e(n.stop)}{' Step ' + e(n.step) if n.step is not None else ''}", *self._list(n.body), "Next"]
        if k == "ForEach":
            return [f"For Each {e(n.var)} In {e(n.source)}", *self._list(n.body), "Next"]
        if k == "Do":
            word = "Until" if n.until else "While"
            return [f"Do{f' {word} {e(n.before)}' if n.before is not None else ''}", *self._list(n.body), f"Loop{f' {word} {e(n.after)}' if n.after is not None else ''}"]
        if k == "With":
            t = self.x(n.target) if self._typed(n.target) else None
            self.withs.append(t)
            out = [f"With {e(n.target)}", *self._list(n.body), "End With"]
            self.withs.pop()
            return out
        if k == "Exit":
            return [f"Exit {n.what.capitalize()}"]
        if k in ("GoTo", "GoSub"):
            return [f"{k} {n.label}"]
        if k == "Label":
            return [f"{n.name}:"]
        if k == "OnError":
            return [{"next": "On Error Resume Next", "off": "On Error GoTo 0"}.get(n.mode, f"On Error GoTo {n.label}")]
        if k == "Resume":
            return [f"Resume {n.label or 'Next'}"]
        if k in ("End", "Stop", "Return"):
            return ["Exit Sub" if k == "End" else k]
        raise Unsupported(k)

    def _typed(self, n: Node) -> bool:
        try:
            self.x(n)
            return True
        except (Unsupported, AttributeError):
            return False

    def _is_dict(self, n: Node) -> bool:
        return self._typed(n) and self.x(n).type == "Dict"

    def _add_sheet(self, n: Node) -> str:
        """Worksheets.Add(After:=…)"""
        call = n if n.kind == "Call" else Node("Call", n.line, func=n, args=[])
        f = call.func
        if f.kind != "Member" or f.name.lower() != "add" or f.obj is None or not self._typed(f.obj) or self.x(f.obj).type != "Sheets":
            return ""
        args = {(name or ("before", "after", "count", "type")[i]).lower(): a for i, (name, a) in enumerate(call.args) if a.kind != "Missing"}
        book = self.e(f.obj.obj) if f.obj.kind == "Member" else "ActiveWorkbook"
        if "count" in args:
            return ""
        where = "1, " + self.e(args["before"]) if "before" in args else "2, " + self.e(args["after"]) if "after" in args else "0, 0"
        return f"MR_AddSheet({book}, {where})"

    # -- expressions -------------------------------------------------------------------------------------------
    def e(self, n: Node | None) -> str:
        """Like vba.source, with the replacements"""
        if n is None:
            return ""
        k = n.kind
        add = self._add_sheet(n) if k in ("Call", "Member") else ""
        if add:
            return add
        if k == "New" and n.type.lower() in ("scripting.dictionary", "dictionary"):
            return "New MR_Dictionary"
        if k == "Name" and n.name.lower() not in self.s.names:
            return {"date": "MR_Date()", "now": "MR_Now()", "time": "(MR_Now() - MR_Date())"}.get(n.name.lower(), n.name)
        if k == "Member":
            return (self.e(n.obj) if n.obj is not None else "") + "." + n.name
        if k == "Paren":
            return f"({self.e(n.x)})"
        if k == "Bin":
            return f"{self.e(n.a)} {n.op.capitalize() if n.op.isalpha() else n.op} {self.e(n.b)}"
        if k == "Un":
            return f"Not {self.e(n.x)}" if n.op == "not" else f"-{self.e(n.x)}"
        if k == "TypeOf":
            return f"TypeOf {self.e(n.x)} Is {n.type}"
        if k == "Call":
            f = n.func
            low = f.name.lower() if f.kind == "Name" else ""
            args = ", ".join((f"{a}:=" if a else "") + self.e(x) for a, x in n.args)
            if low == "createobject" and n.args and n.args[0][1].kind == "Str" and n.args[0][1].value.lower() == "scripting.dictionary":
                return "New MR_Dictionary"
            if low not in self.s.names:
                if low == "array" and "base 1" in self.module.options:
                    return f"MR_Array1({args})"
                if low in ("msgbox", "inputbox"):
                    return f"MR_{'MsgBox' if low == 'msgbox' else 'InputBox'}({args})"
            if f.kind == "Member" and f.name.lower() == "inputbox":
                return f"MR_InputBox({args})"
            if self._is_dict(f):
                return f"{self.e(f)}.GetItem({args})"
            if f.kind == "Member" and f.name.lower() == "item" and f.obj is not None and self._is_dict(f.obj):
                return f"{self.e(f.obj)}.GetItem({args})"
            return f"{self.e(f)}({args})"
        return source(n)


def modules_for_libreoffice(modules: list[Module], entry: str, clock) -> dict[str, str]:
    """{name of the Basic module: text}"""
    out = {"MR_Dictionary": DICTIONARY}
    for m in modules:
        if m.procs or m.vars or m.consts:
            out[m.name] = Writer(modules).write(m)
    helpers = HELPERS
    for k, v in {"y": clock.year, "m": clock.month, "d": clock.day, "h": clock.hour, "n": clock.minute, "s": clock.second}.items():
        helpers = helpers.replace("{" + k + "}", str(v))
    out["MR_Main"] = "Rem Attribute VBA_ModuleType=VBAModule\nOption VBASupport 1\n" + helpers + f"""
Function MR_Run(answers) As String
  MR_Log = ""
  MR_Answers = answers
  On Error GoTo bad
  {entry}
  MR_Run = "ok" & Chr(2) & MR_Log
  Exit Function
bad:
  MR_Run = "error" & Chr(2) & MR_Log & Chr(2) & Err.Number & Chr(2) & Err.Description
End Function
"""
    # LibreOffice writes nothing into a cell when the value is a Currency
    return {k: re.sub(r"\bAs Currency\b", "As Double", v) for k, v in out.items()}
