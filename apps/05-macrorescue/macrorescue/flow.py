"""Which lines have a say in a value? From a statement back to the assignments of its variables and into the functions it calls."""
from __future__ import annotations

from .vba import Module, Node, source, walk

ASIDE = 3           # a condition around a statement counts as this many steps further away than what goes into the value


def _column(n: Node) -> str:
    """ws.Cells(r, 4) as a name: the column is what one statement writes and another one reads"""
    if n.kind == "Call" and n.func.kind in ("Name", "Member") and n.func.name.lower() == "cells" and len(n.args) == 2 and n.args[1][1].kind in ("Num", "Str"):
        return f"{source(n.func).lower()}!{str(n.args[1][1].value).lower()}"
    return ""


def _names(n: Node | list) -> set[str]:
    return {x.name.lower() for x in walk(n) if x.kind == "Name"} | {c for x in walk(n) if (c := _column(x))}


def _target(n: Node) -> str:
    while n.kind == "Member" and n.name.lower() in ("value", "value2") and n.obj is not None:
        n = n.obj
    return n.name.lower() if n.kind == "Name" else _column(n)


class Flow:
    def __init__(self, modules: list[Module]):
        self.procs = {p.name.lower(): (m, p) for m in modules for p in m.procs}
        # variable -> [(module, line, names that go into it, names in the conditions around it)], per procedure and for the whole project
        self.sets: dict[str, dict[str, list[tuple]]] = {}
        self.shared: dict[str, list[tuple]] = {}
        shared = {v["name"].lower() for m in modules for d in m.vars for v in d.vars}
        self.consts = {c.name.lower(): (m.name, c.line, set(), set()) for m in modules for c in m.consts}
        for low, (m, p) in self.procs.items():
            mine = self.sets.setdefault(low, {})
            for s, around in self._statements(p.body, frozenset()):
                t = s.get("target") if s.kind in ("Let", "Set") else s.get("var") if s.kind in ("For", "ForEach") else None
                name = _target(t) if t is not None else ""
                if name:
                    into = _names(s.value) if s.kind in ("Let", "Set") else set()
                    (self.shared if name in shared else mine).setdefault(name, []).append((m.name, s.line, into - {name}, around))

    def _statements(self, body: list[Node], around: frozenset):
        """Every statement, with the names in the conditions around it"""
        for s in body:
            yield s, set(around)
            if s.kind == "If":
                for c, b, _ in s.branches:
                    yield from self._statements(b, around | _names(c))
                yield from self._statements(s.other or [], around | {n for c, _, _ in s.branches for n in _names(c)})
            elif s.kind == "Select":
                for tests, b, _ in s.cases:
                    yield from self._statements(b, around | _names(s.value))
                yield from self._statements(s.other or [], around | _names(s.value))
            elif isinstance(s.get("body"), list):
                yield from self._statements(s.body, around)

    def back(self, module: str, line: int, depth: int = 7) -> dict[tuple[str, int], int]:
        """{(module, line): how many steps before}, starting at a statement"""
        out: dict[tuple[str, int], int] = {(module, line): 0}
        here = next(((low, p) for low, (m, p) in self.procs.items() if m.name == module and p.line <= line <= p.end), None)
        if here is None:
            return out
        todo: list[tuple[str, str, int]] = []
        for s, around in self._statements(here[1].body, frozenset()):
            if s.line == line and s.kind in ("Let", "Set", "Do1"):
                todo += [(here[0], n, 1) for n in _names(s.get("value") if s.kind != "Do1" else s.call)] + [(here[0], n, ASIDE) for n in around]
        seen = set()
        while todo:
            todo.sort(key=lambda x: x[2])
            proc, name, d = todo.pop(0)
            if (proc, name) in seen or d > depth:
                continue
            seen.add((proc, name))
            if name in self.procs and name != proc:
                m, p = self.procs[name]
                for s, around in self._statements(p.body, frozenset()):
                    out.setdefault((m.name, s.line), d)
                    for c in ([b[2] for b in s.branches] if s.kind == "If" else [c[2] for c in s.cases] if s.kind == "Select" else []):
                        out.setdefault((m.name, c), d)
                todo += [(name, n, d + 1) for n in _names(p.body)]
            for m_name, at, names, around in self.sets.get(proc, {}).get(name, []) + self.shared.get(name, []) + ([self.consts[name]] if name in self.consts else []):
                out.setdefault((m_name, at), d)
                todo += [(proc, n, d + 1) for n in names] + [(proc, n, d + ASIDE) for n in around]
        return out

    def conditions(self, module: str, line: int) -> list[int]:
        """The lines with the conditions that a statement stands in"""
        found: list[int] = []

        def look(body: list[Node], path: list[int]) -> None:
            for s in body:
                if s.line == line:
                    found.extend(x for x in path if x not in found)
                if s.kind == "If":
                    for _, b, at in s.branches:
                        look(b, [*path, at])
                    look(s.other or [], [*path, s.line])
                elif s.kind == "Select":
                    for _, b, at in s.cases:
                        look(b, [*path, at])
                    look(s.other or [], [*path, s.line])
                elif isinstance(s.get("body"), list):
                    look(s.body, path)
        for m, p in self.procs.values():
            if m.name == module and p.line <= line <= p.end:
                look(p.body, [])
        return found


def rules_behind(modules: list[Module], rules: list[dict], module: str, lines: set[int]) -> dict[int, list[str]]:
    """{line that writes a cell: [keys of the rules that have a say in it, nearest first]}"""
    flow, out = Flow(modules), {}
    for line in lines:
        back = flow.back(module, line)
        near: dict[str, tuple[int, int]] = {}
        for (m, at), d in back.items():
            for x in [at, *flow.conditions(m, at)]:
                for r in rules:
                    if any(z["module"] == m and z["line"] == x for z in r["lines"]):
                        near[r["key"]] = min(near.get(r["key"], (99, 0)), (d, r["line"]))
        out[line] = [k for k, _ in sorted(near.items(), key=lambda z: z[1])]
    return out
