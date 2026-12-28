"""Two workbooks, cell by cell. Every difference is reported with the line of the macro that wrote the cell."""
from __future__ import annotations

import datetime as dt
import math
import re
from pathlib import Path

import openpyxl
from openpyxl.formula import Tokenizer
from openpyxl.styles.numbers import is_date_format
from openpyxl.utils import get_column_letter

from .vba_runtime import _format_date, _format_number

_EPOCH = dt.datetime(1899, 12, 30)
MOST = 500          # differences that are listed; all of them are counted


def _breaks(s: str) -> str:
    """Excel stores the carriage return of vbCrLf as _x000D_, other programs drop it; on the sheet it cannot be seen"""
    return s.replace("_x000D_", "").replace("\r", "")


def _plain(v):
    """Dates and times as days, whole numbers as numbers: how it is stored must not matter."""
    if isinstance(v, dt.datetime):
        return (v - _EPOCH).total_seconds() / 86400
    if isinstance(v, dt.date):
        return float((dt.datetime(v.year, v.month, v.day) - _EPOCH).days)
    if isinstance(v, dt.time):
        return (v.hour * 3600 + v.minute * 60 + v.second) / 86400
    if isinstance(v, dt.timedelta):
        return v.total_seconds() / 86400
    if hasattr(v, "text") and not isinstance(v, str):          # array formula
        return str(v.text)
    if isinstance(v, str):
        return _breaks(v) or None
    return v


def _formula(s: str) -> str:
    out = []
    try:
        for t in Tokenizer(s).items:
            if t.type != "WHITE-SPACE":
                out.append(t.value if t.type == "OPERAND" and t.subtype == "TEXT" else re.sub(r"_xlfn\.|_xlws\.", "", t.value).upper().replace("'", ""))
    except Exception:  # noqa: BLE001 - a formula that openpyxl cannot read is compared as it stands
        return s.replace(" ", "")
    return "=" + "".join(out)


def equal(a, b) -> bool:
    a, b = _plain(a), _plain(b)
    if a is None or b is None:
        return a is b
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-7)
    if isinstance(a, str) and isinstance(b, str):
        return a == b or a.startswith("=") and b.startswith("=") and _formula(a) == _formula(b)
    return False


def _color(c) -> str:
    if c is None:
        return ""
    if c.type == "theme":
        return "" if c.theme in (0, 1) and not c.tint else f"theme{c.theme}{f'{c.tint:+.2f}' if c.tint else ''}"
    return c.rgb[-6:] if c.type == "rgb" and isinstance(c.rgb, str) else ""


def _look(cell, region: str) -> dict:
    f = cell.fill
    return {"fill": _color(f.start_color) if f is not None and f.fill_type == "solid" else "", "bold": bool(cell.font.b), "color": (lambda c: "" if c == "000000" else c)(_color(cell.font.color)),
            "format": _format(cell.number_format, region), "border": "".join(k[0] for k in ("left", "right", "top", "bottom") if getattr(cell.border, k) is not None and getattr(cell.border, k).style)}


_DAY = {"ja-JP": ("yyyy/m/d", "%Y/%m/%d"), "en-US": ("m/d/yyyy", "%m/%d/%Y"), "en-GB": ("dd/mm/yyyy", "%d/%m/%Y")}          # the short date of Windows: in a format, for strftime


def _format(f: str, region: str) -> str:
    f = re.sub(r'\[\$[^\]]*\]|"|\\|_\)|_ |;@$', "", f or "General").lower()
    return {"g/標準": "general", "mm-dd-yy": _DAY[region][0], "m/d/yy h:mm": _DAY[region][0] + " hh:mm"}.get(f, f)          # the built-in formats 14 and 22 follow Windows


def show(v, region: str = "en-GB", f: str = "") -> str:
    """A value as a person reads it. f: the number format of the cell"""
    if v is None:
        return ""
    if isinstance(v, (int, float)) and not isinstance(v, bool) and re.search(r"[0#]", f) and not is_date_format(f):
        return _format_number(float(v), f)
    if isinstance(v, dt.datetime) and is_date_format(f) and f not in ("mm-dd-yy", "m/d/yy h:mm"):
        return _format_date(v, f.split(";")[0], True)
    if isinstance(v, dt.datetime):
        return f"{v:{_DAY[region][1]}}" + (f" {v:%H:%M:%S}" if (v.hour, v.minute, v.second) != (0, 0, 0) else "")
    if isinstance(v, float) and v == int(v) and abs(v) < 1e15:
        return str(int(v))
    return _breaks(str(v.text) if hasattr(v, "text") and not isinstance(v, str) else str(v))


def compare(old: Path, new: Path, before: Path | None = None, writes: list = (), region: str = "en-GB") -> dict:
    """{same, cells, differ, diffs, changed, changed_same, sheets, looks}

    changed: cells that the old macro changed. Cells that nobody touched prove nothing, so they are counted apart."""
    a, b = openpyxl.load_workbook(old), openpyxl.load_workbook(new)
    z = openpyxl.load_workbook(before) if before else None
    lines = {(s, r, c): (m, n) for s, r, c, m, n in writes}
    names_a, names_b = [w.title for w in a.worksheets], [w.title for w in b.worksheets]
    out = {"cells": 0, "differ": 0, "diffs": [], "changed": 0, "changed_same": 0, "only_old": [n for n in names_a if n not in names_b], "only_new": [n for n in names_b if n not in names_a],
           "order": [n for n in names_a if n in names_b] == [n for n in names_b if n in names_a], "looks": 0, "look_diffs": [], "sheets": []}
    for name in [n for n in names_a if n in names_b]:
        x, y, w = a[name], b[name], z[name] if z is not None and name in z.sheetnames else None
        keys = {k for k, c in x._cells.items() if c.value is not None} | {k for k, c in y._cells.items() if c.value is not None}
        looks = {k for k, c in x._cells.items() if c.has_style} | {k for k, c in y._cells.items() if c.has_style}
        if w is not None:
            keys |= {k for k, c in w._cells.items() if c.value is not None}
        here = {"name": name, "cells": 0, "differ": 0, "changed": 0}
        for r, c in sorted(keys):
            p, q = x.cell(r, c), y.cell(r, c)
            v, n = p.value, q.value
            here["cells"] += 1
            ok = equal(v, n)
            moved = w is None and z is not None or w is not None and not equal(w.cell(r, c).value, v)
            here["changed"] += moved
            out["changed_same"] += moved and ok
            if not ok:
                here["differ"] += 1
                if len(out["diffs"]) < MOST:
                    was, now = show(v, region, p.number_format), show(n, region, q.number_format)
                    if was == now:          # the difference is behind the decimals that the format shows
                        was, now = show(v, region), show(n, region)
                    out["diffs"].append({"sheet": name, "cell": f"{get_column_letter(c)}{r}", "old": was, "new": now, "at": lines.get((name, r, c)), "before": show(w.cell(r, c).value, region) if w is not None else ""})
        for r, c in sorted(looks):
            p, q = _look(x.cell(r, c), region), _look(y.cell(r, c), region)
            if p != q:
                out["looks"] += 1
                if len(out["look_diffs"]) < 60:
                    out["look_diffs"].append({"sheet": name, "cell": f"{get_column_letter(c)}{r}", "what": [k for k in p if p[k] != q[k]], "old": p, "new": q})
        out["cells"] += here["cells"]
        out["differ"] += here["differ"]
        out["changed"] += here["changed"]
        out["sheets"].append(here)
    out["same"] = not out["differ"] and not out["only_old"] and not out["only_new"] and out["order"]
    return out
