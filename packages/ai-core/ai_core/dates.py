"""Dates as people write them in Japan: 2026/4/1, 2026年4月1日, 令和8年4月1日, R8.4.1."""
from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime

_ERAS = {"令和": 2018, "平成": 1988, "昭和": 1925, "大正": 1911, "R": 2018, "H": 1988, "S": 1925}
_DATES = [re.compile(p) for p in (
    r"(?P<y>\d{4})[-/.](?P<m>\d{1,2})[-/.](?P<d>\d{1,2})", r"(?P<y>\d{4})年(?P<m>\d{1,2})月(?P<d>\d{1,2})日?",
    r"(?P<era>令和|平成|昭和|大正)(?P<n>元|\d{1,2})年(?P<m>\d{1,2})月(?P<d>\d{1,2})日?", r"(?P<era>[RHS])(?P<n>\d{1,2})[./](?P<m>\d{1,2})[./](?P<d>\d{1,2})",
    r"(?P<y>\d{4})年(?P<m>\d{1,2})月", r"(?P<y>\d{4})[-/](?P<m>\d{1,2})", r"(?P<era>令和|平成|昭和)(?P<n>元|\d{1,2})年(?P<m>\d{1,2})月")]
_TIME = re.compile(r"[ T]\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?$")
_MONTH_DAY = re.compile(r"(\d{1,2})(?:月|/)(\d{1,2})日?")
ANY = r"(?:\d{4}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日|(?:令和|平成|昭和)\s*(?:元|\d{1,2})\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日|\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|[RHS]\d{1,2}[./]\d{1,2}[./]\d{1,2})"


def _build(m: re.Match) -> str | None:
    g = m.groupdict()
    y = int(g["y"]) if g.get("y") else _ERAS[g["era"]] + (1 if g["n"] == "元" else int(g["n"]))
    try:
        return date(y, int(g["m"]), int(g.get("d") or 1)).isoformat()
    except ValueError:
        return None


def day(value, year: int | None = None) -> str | None:
    """-> 'YYYY-MM-DD'. A month without a day becomes its first day. ``year``: for texts such as 「11/3」."""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if value is None or isinstance(value, (int, float)):
        return None
    s = _TIME.sub("", unicodedata.normalize("NFKC", str(value)).strip()).replace(" ", "")
    s = re.sub(r"[(][月火水木金土日][)]$", "", s)
    for pattern in _DATES:
        m = pattern.fullmatch(s)
        if m:
            return _build(m)
    m = _MONTH_DAY.fullmatch(s)
    if m and year:
        try:
            return date(year, int(m[1]), int(m[2])).isoformat()
        except ValueError:
            return None
    return None
