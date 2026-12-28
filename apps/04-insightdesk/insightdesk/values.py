"""Reading single cells: numbers, dates (also of the Japanese calendar) and what type a column has.

The rules come from the author's own InsightDesk project (github.com/yirenqiao/1219, 06-data-insightdesk),
reduced to three types: number, date, text. A column only becomes a number or a date when every filled cell is one.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime

from ai_core.dates import day

EMPTY = frozenset(["", "null", "na", "n/a", "nan", "#n/a", "none", "-", "—", "―", "ー"])
_CURRENCY = "¥$€£"
_NUMBER = re.compile(r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|[+-]?\.\d+")


def text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.isoformat(sep=" ") if value.time() != datetime.min.time() else value.date().isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def norm(value) -> str:
    return unicodedata.normalize("NFKC", text(value)).strip()


def is_empty(value) -> bool:
    return norm(value).lower() in EMPTY


def number(value) -> float | int | None:
    """「１，２３４円」「▲500」「(1,234)」「12.5%」 -> number, everything else -> None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value if value == value and abs(value) != float("inf") else None
    s = norm(value).replace(" ", "")
    negative = False
    if s[:1] in "▲△▼" and len(s) > 1:
        negative, s = True, s[1:]
    if len(s) > 2 and s[0] == "(" and s[-1] == ")":
        negative, s = True, s[1:-1]
    if len(s) > 1 and s[0] in _CURRENCY:
        s = s[1:]
    s = re.sub(r"(?:円|元|個|件|箱|本|枚|台|人)$", "", s)
    percent = s.endswith("%")
    s = s.rstrip("%")
    if not _NUMBER.fullmatch(s):
        return None
    s = s.replace(",", "")
    result = float(s) if "." in s else int(s)
    if percent:
        result = result / 100
    return -result if negative else result


def looks_like_code(value) -> bool:
    """「007」 or a postal code is a name made of digits, not a number."""
    s = norm(value)
    return len(s) > 1 and s[0] == "0" and s[1].isdigit()


def kind(values: list, year: int | None = None) -> str:
    """number | date | text, judged by all filled cells."""
    filled = [v for v in values if not is_empty(v)]
    if not filled:
        return "text"
    if all(day(v, year) for v in filled):
        return "date"
    if not any(isinstance(v, str) and looks_like_code(v) for v in filled) and all(number(v) is not None for v in filled):
        return "number"
    return "text"
