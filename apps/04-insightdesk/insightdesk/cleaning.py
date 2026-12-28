"""Turns a spreadsheet that was made for people into a table that can be calculated.

Real files have a title on top, merged cells, dates of the Japanese calendar, full-width digits and, worst of all,
total rows in the middle of the data: whoever sums up the column counts everything twice. Every correction is written
down, so that the user can see it and switch it off. Total rows are not only removed, they are also checked.
"""
from __future__ import annotations

import csv
import io
import re
from collections import Counter
from pathlib import Path

from ai_core import files
from ai_core.errors import AIError

from . import values

MAX_ROWS, MAX_COLUMNS = 300_000, 100
FIXES = ("title", "header", "merged", "total", "repeated", "same", "number", "date", "spelling")
OPTIONAL = ("total", "same", "spelling")        # the user can switch these off
_TOTAL = re.compile(r"(?:総合計|総合?計|合計|小計|中計|累計|^計|合计|小计|总计|(?:grand |sub)?total)$", re.I)
_UNIT = re.compile(r"単位[:：]?\s*(?:/)?\s*(百万円|千円|万円|千|百万|円|個)|(千円|百万円)単位")
_YEAR = re.compile(r"(20\d{2})\s*年|令和\s*(元|\d{1,2})\s*年")
_CODE_NAME = re.compile(r"番号|コード|ＩＤ|ID$|No\.?$|№|郵便|電話", re.I)


def read(name: str, raw: bytes) -> list[dict]:
    """[{name, rows, merged}] — one entry per sheet that is not empty."""
    suffix = Path(name).suffix.lower()
    if suffix not in (".xlsx", ".xlsm", ".csv", ".txt", ".tsv"):
        raise AIError("table_type", types=".xlsx .csv")
    if len(raw) > files.MAX_BYTES:
        raise AIError("doc_too_big", mb=files.MAX_BYTES // 1024 ** 2)
    if suffix in (".xlsx", ".xlsm"):
        sheets = _excel(raw)
    else:
        text = files.decode(raw)
        try:
            dialect = csv.Sniffer().sniff(text[:5000], ",\t;")
        except csv.Error:
            dialect = csv.excel
        sheets = [{"name": Path(name).stem, "rows": [list(r) for r in csv.reader(io.StringIO(text), dialect)], "merged": []}]
    sheets = [s for s in sheets if sum(1 for r in s["rows"] if sum(not values.is_empty(c) for c in r) >= 2) >= 2]
    if not sheets:
        raise AIError("table_empty")
    if any(len(s["rows"]) > MAX_ROWS or max(map(len, s["rows"])) > MAX_COLUMNS for s in sheets):
        raise AIError("table_too_large", rows=MAX_ROWS, columns=MAX_COLUMNS)
    return sheets


def _excel(raw: bytes) -> list[dict]:
    import openpyxl
    try:
        files.check_zip(raw)
        book = openpyxl.load_workbook(io.BytesIO(raw), data_only=True)
        out = []
        for sheet in book.worksheets:
            if sheet.sheet_state != "visible":
                continue
            rows = [[c for c in row] for row in sheet.iter_rows(values_only=True, max_row=min(sheet.max_row, MAX_ROWS + 1))]
            merged = [(m.min_row - 1, m.min_col - 1, m.max_row - 1, m.max_col - 1) for m in sheet.merged_cells.ranges]
            out.append({"name": sheet.title, "rows": rows, "merged": merged})
        return out
    except AIError:
        raise
    except Exception as exc:  # noqa: BLE001 - damaged files fail in many ways
        raise AIError("doc_broken") from exc


def _header_at(rows: list[list]) -> int:
    """The first row that is wide, consists of words only, and has data below it."""
    width = Counter(sum(not values.is_empty(c) for c in r) for r in rows[:200])
    usual = max((n for n in width if n >= 2), key=lambda n: (width[n], n), default=2)
    for i, row in enumerate(rows[:30]):
        filled = [values.norm(c) for c in row if not values.is_empty(c)]
        if len(filled) < max(2, usual * 0.6) or len(set(filled)) < len(filled) * 0.8:
            continue
        if any(values.number(c) is not None or values.day(c) for c in filled):
            continue
        if i + 1 < len(rows):
            return i
    return -1


def clean(sheet: dict, skip: list[str] | None = None) -> dict:
    """{columns: [{name, kind}], rows, fixes: {name: {count, examples}}, totals: [...], notes: [...]}"""
    skip = set(skip or [])
    rows = [list(r) for r in sheet["rows"]]
    fixes: dict[str, dict] = {}

    def fixed(kind: str, count: int = 1, example: str = "") -> None:
        entry = fixes.setdefault(kind, {"count": 0, "examples": []})
        entry["count"] += count
        if example and len(entry["examples"]) < 3 and example not in entry["examples"]:
            entry["examples"].append(example[:80])

    width = max(map(len, rows))
    rows = [r + [None] * (width - len(r)) for r in rows]
    head = _header_at(rows)
    for r0, c0, r1, c1 in sheet["merged"]:
        if r0 > head and r1 < len(rows) and not values.is_empty(rows[r0][c0]) and (r1 - r0 + 1) * (c1 - c0 + 1) <= 5000:
            if c1 > c0 and _TOTAL.search(values.norm(rows[r0][c0])):       # 「合計」 across several cells stays in one
                continue
            for r in range(r0, r1 + 1):
                for c in range(c0, c1 + 1):
                    if (r, c) != (r0, c0):
                        rows[r][c] = rows[r0][c0]
            fixed("merged", (r1 - r0 + 1) * (c1 - c0 + 1) - 1, values.norm(rows[r0][c0]))

    above = [" ".join(values.norm(c) for c in r if not values.is_empty(c)) for r in rows[:max(head, 0)]]
    above = [a for a in above if a]
    for line in above:
        fixed("title", 1, line)
    notes, year = [], None
    for line in above + [sheet["name"]]:
        unit, y = _UNIT.search(line), _YEAR.search(line)
        if unit and (unit[1] or unit[2]) not in ("円", "個"):
            notes.append({"code": "unit", "unit": unit[1] or unit[2]})
        if y and not year:
            year = int(y[1]) if y[1] else 2018 + (1 if y[2] == "元" else int(y[2]))

    if head < 0:
        names, body = [f"列{i + 1}" for i in range(width)], rows
        fixed("header", width)
    else:
        names, body = [values.norm(c).replace("\n", "") for c in rows[head]], rows[head + 1:]
    keep = [i for i in range(width) if names[i] and names[i] != f"列{i + 1}" or any(not values.is_empty(r[i]) for r in body)]
    seen: Counter = Counter()
    labels = []
    for i in keep:
        label = re.sub(r"\s+", " ", names[i])[:60] or f"列{i + 1}"
        seen[label] += 1
        labels.append(label if seen[label] == 1 else f"{label}_{seen[label]}")
    body = [[r[i] for i in keep] for r in body]
    body = [r for r in body if any(not values.is_empty(c) for c in r)]

    # the header printed again on every page
    header = [values.norm(names[i]) for i in keep]
    again = [r for r in body if [values.norm(c) for c in r] == header]
    if again:
        fixed("repeated", len(again))
        body = [r for r in body if [values.norm(c) for c in r] != header]

    texty = [i for i in range(len(labels)) if values.kind([r[i] for r in body[:400] if not _is_total(r)], year) == "text"]
    totals = []
    if "total" not in skip:
        body, totals = _take_totals(body, labels)
        for t in totals:
            fixed("total", 1, t["label"])
    if "same" not in skip:
        for i in texty[:3]:
            blank = [k for k, r in enumerate(body) if values.is_empty(r[i])]
            if body and not values.is_empty(body[0][i]) and 0.3 <= len(blank) / len(body) < 0.98 and i == min(texty):
                for k in blank:
                    body[k][i] = body[k - 1][i]
                fixed("same", len(blank), labels[i])

    columns, out = [], [[None] * len(labels) for _ in body]
    for i, label in enumerate(labels):
        cells = [r[i] for r in body]
        kind = "text" if _CODE_NAME.search(label) and values.kind(cells, year) != "date" else values.kind(cells, year)
        columns.append({"name": label, "kind": kind})
        for k, cell in enumerate(cells):
            if values.is_empty(cell):
                continue
            if kind == "number":
                out[k][i] = values.number(cell)
                if isinstance(cell, str) and not re.fullmatch(r"-?\d+(?:\.\d+)?", cell.strip()):
                    fixed("number", 1, f"{cell.strip()} → {out[k][i]}")
            elif kind == "date":
                out[k][i] = values.day(cell, year)
                if isinstance(cell, str) and cell.strip() != out[k][i] and not re.fullmatch(r"\d{4}[/-]\d{1,2}[/-]\d{1,2}", cell.strip()):
                    fixed("date", 1, f"{cell.strip()} → {out[k][i]}")
            else:
                out[k][i] = values.text(cell).strip()
    if "spelling" not in skip:
        for i, column in enumerate(columns):
            if column["kind"] == "text":
                _one_spelling(out, i, fixed)
    if not out:
        raise AIError("table_empty")
    for t in totals:
        t["cells"] = {k: v for k, v in t["cells"].items() if any(c["name"] == k and c["kind"] == "number" for c in columns)}
    seen_rows = Counter(tuple(r) for r in out)
    same = sum(n - 1 for n in seen_rows.values() if n > 1)
    if same:
        notes.append({"code": "duplicates", "count": same})
    for column in columns:
        i = labels.index(column["name"])
        blank = sum(r[i] is None for r in out)
        if blank:
            notes.append({"code": "blank", "column": column["name"], "count": blank})
        if column["kind"] == "text":
            numeric = sum(r[i] is not None and values.number(r[i]) is not None for r in out)
            if len(out) - blank > numeric > (len(out) - blank) * 0.7 and not _CODE_NAME.search(column["name"]):
                bad = next(r[i] for r in out if r[i] is not None and values.number(r[i]) is None)
                notes.append({"code": "mixed", "column": column["name"], "value": str(bad)[:40]})
    return {"columns": columns, "rows": out, "fixes": fixes, "totals": [t for t in totals if t["cells"]], "notes": notes}


def _is_total(row: list) -> bool:
    words = [values.norm(c).replace(" ", "") for c in row[:4] if isinstance(c, str) and not values.is_empty(c)]
    return any(_TOTAL.search(w) and len(w) <= 20 for w in words)


def _take_totals(body: list[list], labels: list[str]) -> tuple[list[list], list[dict]]:
    """Removes total rows and adds up what they claim to add up."""
    rest, totals, block = [], [], []
    for row in body:
        if not _is_total(row):
            rest.append(row)
            block.append(row)
            continue
        label = next(values.norm(c) for c in row if isinstance(c, str) and _TOTAL.search(values.norm(c).replace(" ", "")))
        partial = bool(re.search(r"小計|中計|小计|subtotal", label, re.I)) or not re.search(r"^(?:総|合計|計$|合计|总|grand|total)", label, re.I)
        source = block if partial else rest
        cells = {}
        for i, cell in enumerate(row):
            written = values.number(cell)
            parts = [values.number(r[i]) for r in source]
            if written is None or not parts or all(p is None for p in parts):
                continue
            if re.search(r"単価|率|平均|%", labels[i]):       # nobody adds up prices or rates
                continue
            added = sum(p for p in parts if p is not None)
            cells[labels[i]] = {"written": written, "added": round(added, 6), "ok": abs(written - added) < 0.5}
        totals.append({"label": label, "cells": cells})
        if partial:
            block = []
    return rest, totals


def _one_spelling(rows: list[list], i: int, fixed) -> None:
    """「大阪支店 」「大阪支店」 are one branch. The most frequent spelling wins."""
    groups: dict[str, Counter] = {}
    for r in rows:
        if r[i] is not None:
            groups.setdefault(re.sub(r"\s+", "", values.norm(r[i])).lower(), Counter())[r[i]] += 1
    if len(groups) > 5000:
        return
    best = {key: c.most_common(1)[0][0] for key, c in groups.items() if len(c) > 1}
    if not best:
        return
    for r in rows:
        if r[i] is not None:
            key = re.sub(r"\s+", "", values.norm(r[i])).lower()
            if key in best and r[i] != best[key]:
                fixed("spelling", 1, f"{r[i]} → {best[key]}")
                r[i] = best[key]
