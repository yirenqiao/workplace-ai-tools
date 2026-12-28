"""Reading single cells. The rules come from InsightDesk AI (apps/04-insightdesk). A percentage stays what is written: 12.5% is 12.5."""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime

EMPTY = frozenset(["", "null", "na", "n/a", "n.a.", "n.a", "nan", "#n/a", "#ref!", "#div/0!", "#value!", "#name?", "none", "-", "—", "―", "ー", "–", "…", "...", "..", "?", "tbc", "tba", "unknown", "not known", "not available", "not recorded", "no data", "missing", "closed",
                   "欠測", "未集計", "集計中", "休館", "不明"])
_CURRENCY = "¥$€£"
_NUMBER = re.compile(r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|[+-]?\.\d+")
_SHORT = {"k": 1e3, "m": 1e6, "mn": 1e6, "bn": 1e9, "million": 1e6, "billion": 1e9, "thousand": 1e3}
# a unit in the brackets of a heading; everything else in brackets belongs to the name: Members (adults)
UNIT = re.compile(r"(?:[£$€¥]|gbp|usd|eur)?\s?(?:['’]?0{3}s?|k|m|bn|million|thousand|millions|thousands)?(?:\s(?:kwh|mwh|tonnes|litres|units|people|miles|yen|euros?|dollars|pounds))?|pounds|pence|p|%|per ?cent|percent(?:age)?|pp|kg|kgs|g|t|tonnes?|tons?|km|miles?|mi|m|m2|m²|sq ?m|m3|m³|mm|cm|inches|litres?|l|ml|pints|gallons|hl|"
                  r"kwh|mwh|gwh|kw|minutes?|mins?|min|hours?|hrs?|h|seconds?|secs?|s|days?|weeks?|months|years|yrs|people|visitors|persons|passengers|items|units|crates|boxes|pallets|loaves|cups|°?c|°c|deg c|°f|mph|fte|points|pts|yen|euros?|dollars|calls|sq ?ft|acres|hectares|ha", re.I)
COUNT = re.compile(r"(?:number|no\.?|nr|count|n|#|of|numbers|qty|quantity)", re.I)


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
    """"£1,234.50", "(1,234)", "£1.2m", "12.5%", 「▲500」 -> number, everything else -> None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value if value == value and abs(value) != float("inf") else None
    s = re.sub(r"[*†‡]+$|\((?:p|r|e|est|prov|provisional|revised|estimate)\)$", "", norm(value).replace("−", "-").replace(" ", ""), flags=re.I)
    if s.lower() in ("nil", "zero"):
        return 0
    negative = False
    if s[:1] in "▲△▼" and len(s) > 1:
        negative, s = True, s[1:]
    s = re.sub(rf"^([+-]?)[{_CURRENCY}]|^([+-]?)(?:GBP|USD|EUR)", lambda m: m[1] or m[2] or "", s)
    if len(s) > 2 and s[0] == "(" and s[-1] in ")%" and ")" in s[-2:]:          # (1,234) and (3.2)% are what accountants write for a minus
        negative, s = True, s[1:].replace(")", "")
        s = re.sub(rf"^[{_CURRENCY}]", "", s)
    s = re.sub(rf"^([+-])[{_CURRENCY}]", r"\1", s)
    s = re.sub(r"(?:円|元|個|件|箱|本|枚|台|人|名|冊|回|kg|t|kWh|miles|mins?|hrs?|days?|mm|tonnes|litres|percent)$", "", s)
    s = s.rstrip("%")
    scale = 1
    if m := re.fullmatch(r"(.*\d)(k|mn?|bn|million|billion|thousand)", s, re.I):
        s, scale = m[1], _SHORT[m[2].lower()]
    if not _NUMBER.fullmatch(s):
        return None
    s = s.replace(",", "")
    result = float(s) if "." in s else int(s)
    if scale > 1:
        result = round(result * scale, 6)
        result = int(result) if result == int(result) else result
    return -result if negative else result


def currency(value, form: str = "") -> str:
    """£ of "£1,234", or of the number format of an Excel cell"""
    s = norm(value) if isinstance(value, str) else ""
    m = re.search(rf"^[(+-]*([{_CURRENCY}])\s?[(\d.-]", s) or re.search(rf"\[\$([{_CURRENCY}])|\"([{_CURRENCY}])\"|(?<!\[\$)([{_CURRENCY}])", form or "")
    return next((g for g in m.groups() if g), "") if m else ""


def unit_of(words: str) -> str | None:
    """The words in brackets behind the name of a column -> its unit; "" for (number); None when they are no unit."""
    s = norm(words).strip(" .")
    if COUNT.fullmatch(s):
        return ""
    return tidy_unit(s) if s and UNIT.fullmatch(s) else None


def tidy_unit(unit: str) -> str:
    """£'000, £000s, £ thousands -> £000;  £ million -> £m;  per cent -> %"""
    s = re.sub(r"\s+", " ", unit.strip())
    s = re.sub(r"^(?:GBP|pounds?(?: sterling)?)\b\s?", "£", s, flags=re.I)
    if m := re.fullmatch(rf"([{_CURRENCY}])\s?(?:['’]?0{{3}}s?|k|thousands?)", s, re.I):
        return f"{m[1]}000"
    if m := re.fullmatch(rf"([{_CURRENCY}])\s?(?:m|mn|millions?)", s, re.I):
        return f"{m[1]}m"
    if re.fullmatch(r"['’]?0{3}s?|thousands?", s, re.I):
        return "thousand"
    if re.fullmatch(r"millions?", s, re.I):
        return "million"
    s = s.lower() if re.fullmatch(r"[A-Z][a-z]{2,}", s) else s          # "Hours" alone in a line
    return "%" if re.fullmatch(r"per ?cent(?:age)?", s, re.I) else {"mins": "minutes", "min": "minutes", "hrs": "hours", "deg c": "°C", "c": "°C", "°c": "°C", "persons": "people"}.get(s.lower(), s)


def rounding(value) -> float:
    """How far a written number may be from the exact one: "£6.09m" was rounded to ten thousand pounds"""
    m = re.search(r"\d(?:\.(\d+))?\s?(k|mn?|bn|million|billion|thousand)\)?$", norm(value), re.I) if isinstance(value, str) else None
    return _SHORT[m[2].lower()] * 10.0 ** -len(m[1] or "") / 2 if m else 0
