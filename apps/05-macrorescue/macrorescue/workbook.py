"""What the workbook looks like: sheets, headings, and a few rows for the screen. Nothing is calculated here."""
from __future__ import annotations

import warnings
from pathlib import Path

import openpyxl

from .compare import show

ROWS = 60


def _open(path: Path):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return openpyxl.load_workbook(path, read_only=True)


def heads(path: Path) -> dict[str, dict[int, str]]:
    """{sheet: {0: row of the headings, column: heading}}. The headings are the row near the top with the most texts."""
    out: dict[str, dict[int, str]] = {}
    book = _open(path)
    try:
        for ws in book.worksheets:
            best = 0
            for r, row in enumerate(ws.iter_rows(min_row=1, max_row=12, max_col=60, values_only=True), 1):
                texts = sum(isinstance(v, str) and 0 < len(v) <= 30 and not v.startswith("=") for v in row)
                filled = sum(v is not None for v in row)
                if texts >= 2 and texts > best and texts >= filled * .7:
                    best = texts
                    out[ws.title] = {0: r, **{c: str(v).replace("\n", "") for c, v in enumerate(row, 1) if v is not None}}
    finally:
        book.close()
    return out


def beside(path: Path, sheet: str, col: int, value: str) -> str:
    """Who or what is “C015”? The text in the column next to it, when it is the same in every row with this value"""
    book, found = _open(path), set()
    try:
        if sheet not in book.sheetnames:
            return ""
        for row in book[sheet].iter_rows(min_col=col, max_col=col + 1, max_row=20000, values_only=True):
            if len(row) == 2 and str(row[0]) == value:
                found.add(row[1])
    finally:
        book.close()
    one = found.pop() if len(found) == 1 else None
    return one if isinstance(one, str) and 0 < len(one) <= 60 else ""


def sheets(path: Path) -> list[dict]:
    """[{name, rows, cols}]"""
    book = _open(path)
    try:
        return [{"name": ws.title, "rows": ws.max_row or 0, "cols": ws.max_column or 0} for ws in book.worksheets]
    finally:
        book.close()


def rows(path: Path, sheet: str, first: int = 1, count: int = ROWS, region: str = "en-GB") -> list[list[str]]:
    book = _open(path)
    try:
        if sheet not in book.sheetnames:
            return []
        return [[show(c.value, region, c.number_format) if c.value is not None else "" for c in row] for row in book[sheet].iter_rows(min_row=first, max_row=first + count - 1, max_col=40)]
    finally:
        book.close()
