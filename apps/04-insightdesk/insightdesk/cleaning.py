"""Turns a spreadsheet that was made for people into a table that can be calculated.

Real files have a title on top, merged cells, dates in three styles, "40 boxes" in the column of quantities and, worst of all,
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

from . import roles, values

MAX_ROWS, MAX_COLUMNS = 300_000, 100
FIXES = ("title", "header", "merged", "total", "repeated", "same", "number", "date", "spelling")
OPTIONAL = ("total", "same", "spelling")        # the user can switch these off
_TOTAL_JA = re.compile(r"(?:総合計|総合?計|合計|小計|中計|累計|^計|合计|小计|总计)$")
# "Total", "Sub-total", "Ashcombe subtotal", "Total for Ashcombe", "Grand total:"; "Total Fitness Ltd" is a customer unless the rest of the row is empty
_TOTAL_EN = re.compile(r"(?:^|\s)(?:sub-?\s?)?totals?:?$|^(?:sub-?\s?)?totals?(?:\s+(?:for|of|sales|amount|costs?|value)\b|:)", re.I)
_TOTAL_OF = re.compile(r"^(?:sub-?\s?)?totals?\s+\S", re.I)
_PART = re.compile(r"小計|中計|小计|sub-?\s?total", re.I)
_WHOLE = re.compile(r"^(?:総|合計|計$|合计|总)|^(?:(?:grand|overall|report|company|full)\s+)?totals?(?:\s+(?:sales|amount|costs?|value))?:?$", re.I)
_UNIT_JA = re.compile(r"単位[:：]?\s*(?:/)?\s*(百万円|千円|万円|千|百万|円|個)|(千円|百万円)単位")
_UNIT_EN = re.compile(r"[£$€]\s?['’]?(?:000s?|k|m)\b|\b(?:in|figures in) (?:thousands?|millions?)(?: of (?:pounds|dollars|euros))?\b", re.I)
_YEAR = re.compile(r"(20\d{2})\s*年|令和\s*(元|\d{1,2})\s*年|\b(20\d{2})\b")
_LEGAL = re.compile(r"\b(?:ltd|limited|plc|llp|inc|the)\b")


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
    for r0, c0, r1, c1 in sorted(sheet["merged"]):
        if r0 > head and r1 < len(rows) and not values.is_empty(rows[r0][c0]) and (r1 - r0 + 1) * (c1 - c0 + 1) <= 5000:
            if c1 > c0 and _says_total(values.norm(rows[r0][c0])):       # "Total" across several cells stays in one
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
        unit, y = _UNIT_JA.search(line), _YEAR.search(line)
        unit = (unit[1] or unit[2]) if unit else m.group() if (m := _UNIT_EN.search(line)) else ""
        if unit not in ("", "円", "個"):
            notes.append({"code": "unit", "unit": unit})
        if y and not year:
            year = int(y[1] or y[3]) if y[1] or y[3] else 2018 + (1 if y[2] == "元" else int(y[2]))

    if head < 0:
        names, body = [f"Column {i + 1}" for i in range(width)], rows
        fixed("header", width)
    else:
        names, body = [values.norm(c).replace("\n", "") for c in rows[head]], rows[head + 1:]
    keep = [i for i in range(width) if names[i] and names[i] != f"Column {i + 1}" or any(not values.is_empty(r[i]) for r in body)]
    seen: Counter = Counter()
    labels = []
    for i in keep:
        label = re.sub(r"\s+", " ", names[i])[:60] or f"Column {i + 1}"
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

    british = [values.day_first([r[i] for r in body]) for i in range(len(labels))]        # None: 03/11/2026 could be both, and is read as 3 November
    texty = [i for i in range(len(labels)) if values.kind([r[i] for r in body[:400] if not _is_total(r)], year, british[i] is not False) == "text"]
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
        cells, order = [r[i] for r in body], british[i] is not False
        unit = values.unit(cells)
        cells = [values.without(c, unit) for c in cells]
        kind = values.kind(cells, year, order)
        kind = "text" if kind == "number" and roles.role(label, "text") == "code" else kind
        columns.append({"name": label, "kind": kind, **({"unit": unit} if unit and kind == "number" else {})})
        if kind == "date" and british[i] is None:
            notes.append({"code": "day_first", "column": label, "example": next(values.norm(c) for c in cells if isinstance(c, str) and values.day_first([c]) is None)})
        for k, cell in enumerate(cells):
            if values.is_empty(cell):
                continue
            if kind == "number":
                out[k][i] = values.number(cell)
                if isinstance(body[k][i], str) and not re.fullmatch(r"-?\d+(?:\.\d+)?", body[k][i].strip()):
                    fixed("number", 1, f"{body[k][i].strip()} → {values.text(out[k][i])}")
            elif kind == "date":
                out[k][i] = values.day(cell, year, order)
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
            if len(out) - blank > numeric > (len(out) - blank) * 0.7 and roles.role(column["name"], "text") != "code":
                bad = next(r[i] for r in out if r[i] is not None and values.number(r[i]) is None)
                notes.append({"code": "mixed", "column": column["name"], "value": str(bad)[:40]})
    currency = values.currency([*labels, *(c for r in body[:400] for c in r)]) or ("JPY" if any(map(roles.is_japanese, labels)) else "")
    return {"columns": columns, "rows": out, "fixes": fixes, "totals": [t for t in totals if t["cells"]], "notes": notes, "currency": currency}


def _says_total(text: str) -> bool:
    tight = text.replace(" ", "")
    return len(tight) <= 20 and bool(_TOTAL_JA.search(tight)) or len(text) <= 60 and bool(_TOTAL_EN.search(text))


def _is_total(row: list) -> bool:
    words = [values.norm(c) for c in row[:4] if isinstance(c, str) and not values.is_empty(c)]
    others = [c for c in row if not values.is_empty(c) and values.number(c) is None]
    return any(map(_says_total, words)) or len(others) == 1 and len(row) > 3 and bool(_TOTAL_OF.search(values.norm(others[0])))


def _take_totals(body: list[list], labels: list[str]) -> tuple[list[list], list[dict]]:
    """Removes total rows and adds up what they claim to add up."""
    rest, totals, block = [], [], []
    for row in body:
        if not _is_total(row):
            rest.append(row)
            block.append(row)
            continue
        label = next(values.norm(c) for c in row if isinstance(c, str) and (_says_total(values.norm(c)) or _TOTAL_OF.search(values.norm(c))))
        partial = bool(_PART.search(label)) or not _WHOLE.search(label)

        def added_up(source: list[list]) -> dict:
            cells = {}
            for i, cell in enumerate(row):
                written, parts = values.number(cell), [values.number(r[i]) for r in source]
                if written is None or all(p is None for p in parts) or roles.role(labels[i], "number") in ("price", "share"):       # nobody adds up prices or rates
                    continue
                added = round(sum(p for p in parts if p is not None), 6)
                cells[labels[i]] = {"written": written, "added": added, "ok": abs(written - added) < 0.5}
            return cells
        cells, of_block = added_up(block if partial else rest), added_up(block)
        if not partial and of_block and all(c["ok"] for c in of_block.values()) and not all(c["ok"] for c in cells.values()):
            partial, cells = True, of_block         # every block ends with a plain "Total"
        totals.append({"label": label, "cells": cells})
        block = []
    return rest, totals


def _one_spelling(rows: list[list], i: int, fixed) -> None:
    """"Fennick & Pask", "FENNICK AND PASK LTD" and "Fennick  & Pask " are one customer. The most frequent spelling wins, then the first."""
    def key_of(value: str) -> str:
        text = values.norm(value).lower().replace("&", " and ")
        return re.sub(r"[\s.,'’-]+", "", _LEGAL.sub(" ", text)) or text
    groups: dict[str, Counter] = {}
    for r in rows:
        if r[i] is not None:
            groups.setdefault(key_of(r[i]), Counter())[r[i]] += 1
    if len(groups) > 5000:
        return
    best = {key: max(c, key=lambda w: (c[w], not w.isupper())) for key, c in groups.items() if len(c) > 1}
    if not best:
        return
    for r in rows:
        if r[i] is not None:
            key = key_of(r[i])
            if key in best and r[i] != best[key]:
                fixed("spelling", 1, f"{r[i]} → {best[key]}")
                r[i] = best[key]
