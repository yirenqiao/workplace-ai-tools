"""Reading single cells. The rules come from InsightDesk AI (apps/04-insightdesk). A percentage stays what is written: 12.5% is 12.5."""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime

EMPTY = frozenset(["", "null", "na", "n/a", "nan", "#n/a", "none", "-", "—", "―", "ー", "–", "…", "...", "欠測", "未集計", "集計中", "休館", "不明"])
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
    s = re.sub(r"(?:円|元|個|件|箱|本|枚|台|人|名|冊|回|kg|t|kWh)$", "", s)
    s = s.rstrip("%")
    if not _NUMBER.fullmatch(s):
        return None
    s = s.replace(",", "")
    result = float(s) if "." in s else int(s)
    return -result if negative else result
