"""The form of a flow, and what is wrong with one.

A flow is a graph of steps. There are fifteen kinds of steps and no other: no command, no network, no program. Whoever writes a flow, a person,
a file or a language model, everything goes through ``tidy`` and what does not fit is refused or dropped.
"""
from __future__ import annotations

import hashlib
import json
import re

from ai_core.errors import AIError

from . import tokens
from .cron import Cron
from .space import clean

MAX_STEPS = 30
CLASH = ("number", "skip", "replace", "stop")
UNITS = ("day", "week", "month", "year")
OPS = ("=", "!=", "contains", "not_contains", ">=", "<=", ">", "<", "month", "empty", "not_empty")
HOWS = ("sum", "count", "avg", "max", "min")
_NAME = (*tokens.DAY, *tokens.FILE)
# kind, default, needed, and what the kind needs besides
SPEC: dict[str, dict[str, tuple]] = {
    "find": {"folder": ("folder", ""), "names": ("pattern", "*"), "deep": ("bool", False), "older": ("int", None, 1, 3650), "newer": ("int", None, 1, 3650), "unit": ("choice", "day", UNITS), "bigger": ("int", None, 1, 100000)},
    "move": {"to": ("place", "", True), "name": ("name", ""), "clash": ("choice", "number", CLASH)},
    "copy": {"to": ("place", "", True), "name": ("name", ""), "clash": ("choice", "number", CLASH)},
    "rename": {"name": ("name", "", True), "clash": ("choice", "number", CLASH)},
    "zip": {"name": ("name", "", True), "remove": ("bool", False), "clash": ("choice", "number", CLASH)},
    "trash": {},
    "read": {"mark": ("bool", False), "gaps": ("choice", "stop", ("stop", "fill"))},
    "keep": {"column": ("column", "", True), "op": ("choice", "=", OPS), "value": ("value", "")},
    "dedupe": {"columns": ("columns", [])},
    "sort": {"column": ("column", "", True), "down": ("bool", False), "top": ("int", None, 1, 100000)},
    "sum": {"by": ("columns", []), "how": ("choice", "sum", HOWS), "columns": ("columns", []), "label": ("line", ""), "count": ("bool", False), "total": ("bool", False), "odd": ("choice", "stop", ("stop", "skip"))},
    "save": {"name": ("name", "", True), "columns": ("columns", []), "split": ("column", ""), "total": ("bool", False), "clash": ("choice", "number", CLASH)},
    "check": {"what": ("choice", "files", ("files", "rows", "total")), "column": ("column", ""), "op": ("choice", ">=", (">=", "<=")), "n": ("number", 1)},
    "note": {"text": ("text", "", True), "name": ("name", "")},
    "mail": {"to": ("line", ""), "subject": ("line", "", True), "text": ("text", ""), "name": ("name", "", True), "attach": ("bool", False)},
}
NEEDS_FILES = ("move", "copy", "rename", "zip", "trash", "read")
NEEDS_TABLE = ("keep", "dedupe", "sort", "sum", "save")


def blank(do: str) -> dict:
    return {k: list(v[1]) if isinstance(v[1], list) else v[1] for k, v in SPEC[do].items()}


def _line(value, size: int) -> str:
    return re.sub(r"[\x00-\x1f\x7f]+", " ", str(value if value is not None else "")).strip()[:size]


def _set(do: str, given: dict) -> tuple[dict, list[str]]:
    """The settings of a step in the right types. What cannot be read keeps its default and is named."""
    out, odd = blank(do), [k for k in given if k not in SPEC[do]]
    for name, (kind, default, *rest) in SPEC[do].items():
        if name not in given or given[name] is None:
            continue
        v = given[name]
        try:
            if kind == "bool":
                v = v if isinstance(v, bool) else {"true": True, "false": False}[str(v).lower()]
            elif kind == "int":
                v = None if v == "" else int(v)
                if v is not None and not rest[0] <= v <= rest[1]:
                    raise ValueError(v)
            elif kind == "number":
                v = float(v)
                v = int(v) if v == int(v) else v
                if abs(v) > 1e15:
                    raise ValueError(v)
            elif kind == "choice":
                if v not in rest[0]:
                    raise ValueError(v)
            elif kind == "columns":
                v = [x for x in (_line(c, 100) for c in ([v] if isinstance(v, str) else v)) if x][:8]
            elif kind == "text":
                v = "".join(ch for ch in str(v).replace("\r\n", "\n") if ch in "\n\t" or ord(ch) >= 32)[:4000]
            else:
                v = _line(v, 300)
            out[name] = v
        except (ValueError, KeyError, TypeError, OverflowError):
            odd.append(name)
    return out, odd


def tidy(raw: dict) -> dict:
    """Any JSON -> a flow, or an error. Reports all it cannot use in ``odd`` instead of dropping it in silence."""
    if not isinstance(raw, dict) or not isinstance(raw.get("steps"), list):
        raise AIError("flow_broken")
    if len(raw["steps"]) > MAX_STEPS:
        raise AIError("flow_too_long", max=MAX_STEPS)
    steps, odd, ids = [], [], set()
    for n, s in enumerate(raw["steps"], 1):
        do = s.get("do") if isinstance(s, dict) else None
        if do not in SPEC:
            raise AIError("step_unknown", name=str(do)[:40])
        sid = s.get("id") if re.fullmatch(r"[A-Za-z0-9_]{1,20}", str(s.get("id") or "")) else f"s{n}"
        if sid in ids:
            raise AIError("flow_broken")
        ids.add(sid)
        settings, bad = _set(do, s.get("set") if isinstance(s.get("set"), dict) else {})
        odd += [{"step": sid, "field": b} for b in bad]
        after = [a for a in s.get("after") or [] if isinstance(a, str)] if isinstance(s.get("after"), list) else []
        steps.append({"id": sid, "do": do, "after": list(dict.fromkeys(after))[:8], "when": "else" if s.get("when") == "else" else "ok", "set": settings, "from": _line(s.get("from"), 200)})
    schedule = str(raw.get("schedule") or "")
    return {"name": _line(raw.get("name"), 80), "schedule": Cron(schedule).text if schedule else "", "steps": steps, "say": str(raw.get("say") or "")[:2000]} | ({"odd": odd} if odd else {})


def version(flow: dict) -> str:
    """What counts for a rehearsal: another name or another time of the day needs no new one."""
    return hashlib.sha256(json.dumps([[s[k] for k in ("id", "do", "after", "when", "set")] for s in flow["steps"]], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def order(flow: dict) -> list[dict]:
    """Every step after the ones it waits for. A circle is an error that names the steps on it."""
    by, out, state = {s["id"]: s for s in flow["steps"]}, [], {}

    def visit(sid: str, path: list[str]) -> None:
        if state.get(sid) == 2:
            return
        if state.get(sid) == 1:
            raise AIError("flow_circle", steps=path[path.index(sid):])
        state[sid] = 1
        for a in by[sid]["after"]:
            if a in by:
                visit(a, [*path, sid])
        state[sid] = 2
        out.append(by[sid])
    for s in flow["steps"]:
        visit(s["id"], [])
    return out


def above(flow: dict, sid: str) -> list[dict]:
    by, seen, todo = {s["id"]: s for s in flow["steps"]}, {}, [sid]
    while todo:
        for a in by[todo.pop()]["after"]:
            if a in by and a not in seen:
                seen[a] = by[a]
                todo.append(a)
    return list(seen.values())


def problems(flow: dict) -> list[dict]:
    """Everything that is wrong, at once, each with the step and the field, so that the screen can lead there."""
    out: list[dict] = [{"code": "odd_value", "step": o["step"], "field": o["field"]} for o in flow.get("odd", [])]
    by = {s["id"]: s for s in flow["steps"]}
    if not by:
        return [{"code": "no_steps", "step": "", "field": ""}]
    try:
        order(flow)
    except AIError as exc:
        return [*out, {"code": exc.code, "step": exc.params["steps"][0], "field": "after"}]
    for s in flow["steps"]:
        def bad(code: str, field: str = "", **more) -> None:
            out.append({"code": code, "step": s["id"], "field": field, **more})          # noqa: B023 - used at once
        do, v = s["do"], s["set"]
        up = above(flow, s["id"])
        if any(a not in by for a in s["after"]):
            bad("after_missing", "after")
        if s["when"] == "else" and not any(by[a]["do"] == "check" for a in s["after"] if a in by):
            bad("else_without_check", "after")
        if do in NEEDS_FILES and not any(u["do"] == "find" for u in up):
            bad("needs_files", "after")
        if (do in NEEDS_TABLE or do == "check" and v["what"] != "files") and not any(u["do"] == "read" for u in up):
            bad("needs_table", "after")
        if do == "check" and v["what"] == "files" and not up:
            bad("needs_files", "after")
        if do == "check" and v["what"] == "total" and not v["column"]:
            bad("empty", "column")
        for name, (kind, _, *rest) in SPEC[do].items():
            text = v[name]
            if rest[:1] == [True] and text in ("", []):
                bad("empty", name)
                continue
            if kind in ("name", "place", "pattern", "text", "value", "line") and text:
                known = (*tokens.DAY, *{"name": tokens.FILE if do in ("rename", "move", "copy") else (), "place": tokens.FILE, "text": tokens.TEXT, "line": tokens.TEXT if do == "mail" else ()}.get(kind, ()), *(("value",) if do == "save" else ()))
                for word, arg in tokens.used(text):
                    if word not in known or (word == "sum") != bool(arg):
                        bad("unknown_token", name, token=f"{{{word}}}")
            if kind in ("folder", "place", "name") and text:
                try:
                    clean(re.sub(r"\{[a-z_]+\}", "0", text))
                except AIError as exc:
                    bad(exc.code, name, **exc.params)
        if do == "sum" and v["how"] != "count" and not v["columns"]:
            bad("empty", "columns")
        if do == "sum" and v["how"] == "count" and not v["by"]:
            bad("empty", "by")
        if do == "keep" and v["op"] not in ("empty", "not_empty") and v["value"] == "":
            bad("empty", "value")
        if do == "save" and v["name"] and not re.search(r"(?i)\.(csv|xlsx)$", v["name"]):
            bad("save_kind", "name")
        if do == "find" and re.search(r"[<>:\"|\x00-\x1f]|\.\.[/\\]", v["names"]):
            bad("bad_pattern", "names")
        if do == "find" and v["older"] and v["newer"]:
            bad("older_and_newer", "newer")
    return out
