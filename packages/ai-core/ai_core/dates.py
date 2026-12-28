"""Dates as people write them: 1 April 2026, April 1st, 2026, 01/04/2026, 2026-04-01, and in Japan 2026年4月1日, 令和8年4月1日, R8.4.1.

01/04/2026 can mean two days. It is read with the day first, as in most countries, unless that is impossible (12/25/2026) or the
caller knows better (``day_first=False``, for example because another date in the same column is only possible that way).
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime

from .words_en import MONTH, month

_ERAS = {"令和": 2018, "平成": 1988, "昭和": 1925, "大正": 1911, "R": 2018, "H": 1988, "S": 1925}
_DATES = [re.compile(p) for p in (
    r"(?P<y>\d{4})[-/.](?P<m>\d{1,2})[-/.](?P<d>\d{1,2})", r"(?P<y>\d{4})年(?P<m>\d{1,2})月(?P<d>\d{1,2})日?",
    r"(?P<era>令和|平成|昭和|大正)(?P<n>元|\d{1,2})年(?P<m>\d{1,2})月(?P<d>\d{1,2})日?", r"(?P<era>[RHS])(?P<n>\d{1,2})[./](?P<m>\d{1,2})[./](?P<d>\d{1,2})",
    r"(?P<y>\d{4})年(?P<m>\d{1,2})月", r"(?P<y>\d{4})[-/](?P<m>\d{1,2})", r"(?P<era>令和|平成|昭和)(?P<n>元|\d{1,2})年(?P<m>\d{1,2})月")]
_TIME = re.compile(r"[ T]\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?$")
_WEEKDAY = r"(?:(?:Mon|Tues?|Wed|Thu|Thurs?|Fri|Sat|Sun)[a-z]*,?\s+)?"
_ENGLISH = [re.compile(p, re.I) for p in (
    rf"{_WEEKDAY}(?P<d>\d{{1,2}})(?:st|nd|rd|th)?(?:\s+of)?[\s-]*(?P<name>{MONTH})[\s,-]*(?P<y>\d{{4}}|['’]?\d{{2}})",
    rf"{_WEEKDAY}(?P<name>{MONTH})\s*(?P<d>\d{{1,2}})(?:st|nd|rd|th)?,?\s+(?P<y>\d{{4}})", rf"(?P<name>{MONTH})[\s,-]+(?P<y>\d{{4}})")]
_SLASHED = re.compile(r"(?P<a>\d{1,2})[/.-](?P<b>\d{1,2})[/.-](?P<y>\d{4}|\d{2})")
_ENGLISH_DAY = re.compile(rf"(?P<d>\d{{1,2}})(?:st|nd|rd|th)?(?:\s+of)?[\s-]*(?P<name>{MONTH})|(?P<name2>{MONTH})\s*(?P<d2>\d{{1,2}})(?:st|nd|rd|th)?", re.I)
_MONTH_DAY = re.compile(r"(\d{1,2})(?:月|/)(\d{1,2})日?")
ANY = (r"(?:\d{4}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日|(?:令和|平成|昭和)\s*(?:元|\d{1,2})\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日|\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|[RHS]\d{1,2}[./]\d{1,2}[./]\d{1,2}"
       rf"|(?<!\d)\d{{1,2}}(?:st|nd|rd|th)?(?: of)?[ -]{MONTH},?[ -]\d{{4}}|\b{MONTH} \d{{1,2}}(?:st|nd|rd|th)?,? \d{{4}}|(?<!\d)\d{{1,2}}[/.]\d{{1,2}}[/.]\d{{4}})")


def _build(m: re.Match) -> str | None:
    g = m.groupdict()
    y = int(g["y"]) if g.get("y") else _ERAS[g["era"]] + (1 if g["n"] == "元" else int(g["n"]))
    try:
        return date(y, int(g["m"]), int(g.get("d") or 1)).isoformat()
    except ValueError:
        return None


def _safe(y: int, m: int, d: int) -> str | None:
    try:
        return date(y, m, d).isoformat()
    except ValueError:
        return None


def _year(text: str) -> int:
    n = int(text.lstrip("'’"))
    return n if n > 99 else 2000 + n


def _english(s: str, year: int | None, day_first: bool) -> str | None:
    for pattern in _ENGLISH:
        if m := pattern.fullmatch(s):
            g = m.groupdict()
            return _safe(_year(g["y"]), month(g["name"]), int(g.get("d") or 1))
    if m := _SLASHED.fullmatch(s):
        a, b = int(m["a"]), int(m["b"])
        d, mo = (a, b) if a > 12 or day_first and b <= 12 else (b, a)
        return _safe(_year(m["y"]), mo, d)
    if year and (m := _ENGLISH_DAY.fullmatch(s)):
        return _safe(year, month(m["name"] or m["name2"]), int(m["d"] or m["d2"]))
    return None


def day(value, year: int | None = None, day_first: bool = True) -> str | None:
    """-> 'YYYY-MM-DD'. A month without a day becomes its first day. ``year``: for texts such as 「11/3」."""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if value is None or isinstance(value, (int, float)):
        return None
    s = re.sub(r"[ T,]+\d{1,2}:\d{2}(?::\d{2})?\s*[AaPp]\.?[Mm]\.?$", "", unicodedata.normalize("NFKC", str(value)).strip())
    s = _TIME.sub("", s)
    if found := _english(s, year, day_first):
        return found
    s = s.replace(" ", "")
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
