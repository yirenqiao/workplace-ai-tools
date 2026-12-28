"""Reading single cells: numbers, dates and what type a column has. And writing amounts of money.

The rules come from the author's own InsightDesk project (github.com/yirenqiao/1219, 06-data-insightdesk),
reduced to three types: number, date, text. A column only becomes a number or a date when every filled cell is one.
"""
from __future__ import annotations

import math
import re
import unicodedata
from datetime import datetime

from ai_core.dates import day

EMPTY = frozenset(["", "null", "na", "n/a", "nan", "#n/a", "none", "nil", "-", "--", "—", "–", "―", "ー"])
SIGNS = {"GBP": "£", "USD": "$", "EUR": "€", "JPY": "¥", "CNY": "¥", "AUD": "A$", "CAD": "C$", "NZD": "NZ$", "INR": "₹", "SGD": "S$", "HKD": "HK$", "CHF": "CHF "}       # the choices of the settings
_BEFORE = re.compile(r"^(?:[A-Z]{0,2}[¥$€£₹]|(?:GBP|USD|EUR|JPY|CHF)(?=[\d.-]))")
_COUNTED = re.compile(r"(?<=\d)(?:pcs?|pieces?|units?|ea|each|items?|box(?:es)?|packs?|cases?|cartons?|crates?|rolls?|reams?|円|元|個|件|箱|本|枚|台|人|GBP|USD|EUR|JPY|CHF)\.?$", re.I)
_UNIT = re.compile(r"\d\s*(%|kg|g|t|lbs?|oz|l|ltr|litres?|ml|m|cm|mm|km|miles?|hrs?|hours?|mins?|minutes?|days?|kWh)\.?$", re.I)
_NUMBER = re.compile(r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|[+-]?\.\d+")
_SLASHED = re.compile(r"(\d{1,2})[/.-](\d{1,2})[/.-](?:\d{4}|\d{2})(?:\s.*)?")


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
    """£1,234.50, (1,234), -£500, 12 boxes, £20k, 12.5% and 「１，２３４円」「▲500」 -> number, everything else -> None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value if value == value and abs(value) != float("inf") else None
    s = norm(value).replace("\u2212", "-")
    s = re.sub(r"(?<!\d) +| +(?!\d)", "", re.sub(r" (?=\d{3}(?!\d))", "", s) if re.search(r"^\D*\d{1,3}(?: \d{3})+(?!\d| \d)", s) else s)        # "1 250 000" is one number, "01632 960 145" is none
    negative = False
    if len(s) > 2 and s[0] == "(" and s[-1] == ")":
        negative, s = True, s[1:-1]
    if s[:1] in "▲△▼-" and len(s) > 1:
        negative, s = not negative, s[1:]
    sign = _BEFORE.match(s)
    s = _COUNTED.sub("", s[sign.end():] if sign else s)
    thousands = re.search(r"(?<=\d)[km]$", s, re.I) if sign else None         # £20k, but never 20 m
    s = s[:-1] if thousands else s
    percent = s.endswith("%")
    s = s.rstrip("%")
    if not _NUMBER.fullmatch(s):
        return None
    s = s.replace(",", "")
    result = float(s) if "." in s else int(s)
    if thousands:
        result = round(result * (1000 if thousands.group().lower() == "k" else 1_000_000), 2)
    if percent:
        result = result / 100
    return -result if negative else result


def unit(values: list) -> str:
    """The unit that stands behind every number of a column ("12.5 kg", "8%"), or "". Different units in one column cannot be added up."""
    first = ""
    for v in values:
        if isinstance(v, str) and is_empty(v) or v is None:
            continue
        m = _UNIT.search(norm(v)) if isinstance(v, str) else None
        if not m or first and m[1].lower() != first.lower():
            return ""
        first = first or m[1]
    return first


def without(value, unit_: str):
    return re.sub(rf"\s*{re.escape(unit_)}\.?$", "", norm(value), flags=re.I) if unit_ not in ("", "%") and isinstance(value, str) else value


def day_first(values: list) -> bool | None:
    """03/11/2026 is 3 November in Britain and 11 March in America. The whole column decides: 25/11 is only possible in one of them. None: nothing says it."""
    pairs = [(int(m[1]), int(m[2])) for v in values if isinstance(v, str) and v.strip()[:1].isdigit() and (m := _SLASHED.fullmatch(norm(v)))]
    british, american = any(a > 12 >= b for a, b in pairs), any(b > 12 >= a for a, b in pairs)
    return True if british else False if american else None if pairs else True


def currency(values: list) -> str:
    """The currency whose sign or name stands in a column, or ""."""
    signs = {"£": "GBP", "GBP": "GBP", "$": "USD", "USD": "USD", "€": "EUR", "EUR": "EUR", "円": "JPY", "¥": "JPY", "JPY": "JPY"}
    return next((signs[m.group()] for v in values if isinstance(v, str) and (m := re.search(r"[£$€円¥]|\b(?:GBP|USD|EUR|JPY)\b", norm(v)))), "")


def looks_like_code(value) -> bool:
    """「007」 or a postal code is a name made of digits, not a number."""
    s = norm(value)
    return len(s) > 1 and s[0] == "0" and s[1].isdigit()


def kind(values: list, year: int | None = None, british: bool = True) -> str:
    """number | date | text, judged by all filled cells."""
    filled = [v for v in values if not is_empty(v)]
    if not filled:
        return "text"
    if all(day(v, year, british) for v in filled):
        return "date"
    if not any(isinstance(v, str) and looks_like_code(v) for v in filled) and all(number(v) is not None for v in filled):
        return "number"
    return "text"


# ---------------------------------------------------------------- writing
def said(value, form: str, currency: str, yen: str = "¥{n}") -> str:
    """A figure as it stands in a sentence. Totals are written in whole pounds, prices and averages with pence. yen: how the language writes yen."""
    if value is None:
        return "–"
    if form == "percent":
        return f"{value * 100:.1f}%"
    if form in ("money", "price"):
        places = 2 if form == "price" and currency != "JPY" else 0
        n = f"{math.floor(abs(value) * 10 ** places + .5) / 10 ** places:,.{places}f}"          # half a pound upwards, as on the screen
        return ("-" if value < 0 and n.strip("0.,") else "") + (yen.replace("{n}", n) if currency == "JPY" else SIGNS[currency] + n)
    return f"{value:,.0f}" if float(value).is_integer() or abs(value) >= 100 else f"{value:,.1f}"


def excel_format(form: str, currency: str, lang: str) -> str:
    if form in ("money", "price"):
        return '#,##0"円"' if currency == "JPY" and lang == "ja" else f'"{SIGNS[currency]}"#,##0' + ("" if currency == "JPY" else ".00")
    return {"number": "#,##0.##", "percent": "0.0%"}[form]
