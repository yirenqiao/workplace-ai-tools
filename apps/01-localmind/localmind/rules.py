"""Checks that need no AI at all: totals, overdue homework, dates. Used by the night analysis,
and the whole report when no model is installed."""
from __future__ import annotations

import re
import unicodedata
from datetime import date
from decimal import Decimal, InvalidOperation

_TOTAL = re.compile(r"^(?:総?合計|総計|計|total|合计|总计)$", re.I)
_SUBTOTAL = re.compile(r"小計|小计|subtotal", re.I)
_DATE = re.compile(r"(?:(\d{4})\s*[年/\-.]\s*)?(\d{1,2})\s*[月/\-]\s*(\d{1,2})\s*日?")
_FULL_DATE = re.compile(r"(20\d{2})\s*[年/\-.]\s*\d{1,2}\s*[月/\-.]\s*\d{1,2}")
_DUE = re.compile(r"(?:期限|締め?切り?|due|deadline|截止)\s*[:：は]?\s*|まで(?:に)?")
_DONE = re.compile(r"完了|済み?[)）]|対応済|done|已完成", re.I)
_TODO_LINE = re.compile(r"^\s*(?:[-・*•]|\d+[.)．）])\s*")


def _num(cell: str) -> Decimal | None:
    text = unicodedata.normalize("NFKC", cell).replace(",", "").replace("円", "").replace("¥", "").strip()
    try:
        return Decimal(text) if re.fullmatch(r"-?\d+(?:\.\d+)?", text) else None
    except InvalidOperation:
        return None


def tables(text: str) -> list[list[list[str]]]:
    found, rows = [], []
    for line in [*text.splitlines(), ""]:
        if line.strip().startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if not all(re.fullmatch(r":?-+:?", c) for c in cells):
                rows.append(cells)
        elif rows:
            found.append(rows)
            rows = []
    return found


def check_totals(text: str) -> list[dict]:
    """Every column with a total row is added up again."""
    out = []
    for rows in tables(text):
        header, body = rows[0], rows[1:]
        for t, row in enumerate(body):
            if not _TOTAL.match(row[0].strip()):
                continue
            above = [r for r in body[:t] if not _TOTAL.match(r[0].strip()) and not _SUBTOTAL.search(r[0])]
            for col in range(1, len(row)):
                written = _num(row[col])
                parts = [_num(r[col]) for r in above if col < len(r)]
                if written is None or len(parts) < 2 or any(p is None for p in parts):
                    continue
                total = sum(parts, Decimal(0))
                out.append({"column": header[col] if col < len(header) else str(col), "written": str(written),
                            "computed": str(total), "ok": written == total, "difference": str(written - total)})
    return out


def find_due(text: str, today: date) -> list[dict]:
    """Homework lines with a due date. A date without a year takes the year of the document."""
    first = _FULL_DATE.search(text)
    year = int(first.group(1)) if first else today.year
    out = []
    for line in text.splitlines():
        if not _TODO_LINE.match(line) or not _DUE.search(line):
            continue
        dates = list(_DATE.finditer(unicodedata.normalize("NFKC", line)))
        if not dates:
            continue
        y, m, d = dates[-1].groups()
        try:
            due = date(int(y or year), int(m), int(d))
        except ValueError:
            continue
        done = bool(_DONE.search(line))
        out.append({"line": _TODO_LINE.sub("", line).strip(), "due": due.isoformat(), "days": (due - today).days,
                    "state": "done" if done else "overdue" if due < today else "soon" if (due - today).days <= 7 else "open"})
    return out
