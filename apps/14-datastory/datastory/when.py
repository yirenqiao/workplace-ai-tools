"""Periods as people write them: 2024年4月, 令和6年度, FY2024, 2024Q1, Apr 2024, 4月. Every one gets a key that sorts by itself.

2024 | FY2024 | 2024-H1 | 2024-Q1 | FY2024-Q1 | 2024-04 | 2024-04-01 | M04 (a month whose year nobody wrote)
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, timedelta

from ai_core.dates import day

ERAS = {"令和": 2018, "平成": 1988, "昭和": 1925, "R": 2018, "H": 1988, "S": 1925}
MONTHS = {m: i % 12 + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec january february march april may june july august september october november december".split())} | {"sept": 9}
_M = "|".join(sorted(MONTHS, key=len, reverse=True))
_K = {"一": 1, "二": 2, "三": 3, "四": 4}
_Y = r"(?:(?P<era>令和|平成|昭和|(?<![A-Za-z])[RHS](?=\d))(?P<n>元|\d{1,2})|(?P<y>(?:19|20)\d{2}))"
# in this order: the longest first
PATTERNS = [
    ("day", _Y + r"(?:年|[-/.])(?P<m>\d{1,2})(?:月|[-/.])(?P<d>\d{1,2})日?(?!\d)"),
    ("day", r"(?P<mon>" + _M + r")\.? (?P<d>\d{1,2})(?:st|nd|rd|th)?,? (?P<y>(?:19|20)\d{2})"),
    ("quarter", _Y + r"年?(?P<fy>度)?[- ]?(?:第(?P<q>[1-4一二三四])(?:四半期|季度)|Q(?P<q2>[1-4])|(?P<q3>[1-4])Q|(?P<q4>[1-4])季度)"),
    ("quarter", r"(?P<fy>FY)(?P<y>(?:19|20)\d{2})[- ]?Q(?P<q>[1-4])"),
    ("quarter", r"Q(?P<q>[1-4])[- ](?:of )?(?P<fy>FY)?(?P<y>(?:19|20)\d{2})"),
    ("half", _Y + r"年?(?P<fy>度)?(?P<h>上期|下期|上半期|下半期|上半年|下半年|H[12](?!\d))"),
    ("month", _Y + r"(?:年度?)(?P<m>\d{1,2})月(?:分|度)?"),
    ("month", r"(?P<y>(?:19|20)\d{2})[-/.](?P<m>0?[1-9]|1[0-2])(?![\d%])"),
    ("month", r"(?P<mon>" + _M + r")\.?[- ](?:of )?(?P<y>(?:19|20)\d{2})(?!\d)"),
    ("month", r"(?P<y>(?:19|20)\d{2})[- ](?P<mon>" + _M + r")(?![a-z])"),
    ("fiscal", _Y + r"年度"),
    ("fiscal", r"(?:FY ?|fiscal (?:year )?)(?P<y>(?:19|20)\d{2})(?!\d)"),
    ("year", _Y + r"年(?!間|度)"),
    ("year", r"(?<![\d.,])(?P<y>(?:19|20)\d{2})(?![\d,.]\d|\d|[^\W\d_])"),
    ("name", r"(?<!\d年)(?<![\d.])(?P<m>1[0-2]|0?[1-9])月(?!間)(?:分|度)?"),
    ("name", r"(?<![a-z])(?P<mon>" + _M + r")(?![a-z])"),
]
_ALL = [(g, re.compile(p, re.I)) for g, p in PATTERNS]
GRAINS = {"day": 0, "month": 1, "name": 1, "quarter": 2, "half": 3, "year": 4, "fiscal": 4}


def norm(text) -> str:
    return unicodedata.normalize("NFKC", str(text)).strip()


def _key(grain: str, m: re.Match) -> str | None:
    g = m.groupdict()
    y = None
    if g.get("y"):
        y = int(g["y"])
    elif g.get("era"):
        y = ERAS[g["era"].upper() if g["era"].isascii() else g["era"]] + (1 if g["n"] == "元" else int(g["n"]))
    month = MONTHS[g["mon"].lower()] if g.get("mon") else int(g["m"]) if g.get("m") else None
    fy = "FY" if g.get("fy") else ""
    if month is not None and not 1 <= month <= 12:
        return None
    if grain == "day":
        try:
            return date(y, month, int(g["d"])).isoformat()
        except ValueError:
            return None
    if grain == "month":
        if m.re.pattern.find("年度") >= 0 and "年度" in m.group():          # 2024年度1月 is January 2025
            y += month < 4
        return f"{y}-{month:02d}"
    if grain == "name":
        return f"M{month:02d}"
    if grain == "quarter":
        q = next(g[k] for k in ("q", "q2", "q3", "q4") if g.get(k))
        return f"{fy}{y}-Q{_K.get(q, q)}"
    if grain == "half":
        return f"{fy}{y}-H{1 if g['h'][0] == '上' or g['h'][-1] == '1' else 2}"
    return f"FY{y}" if grain == "fiscal" else str(y)


def grain_of(key: str) -> str:
    if key.startswith("M"):
        return "name"
    if "-Q" in key:
        return "quarter"
    if "-H" in key:
        return "half"
    return {4: "year", 6: "fiscal", 7: "month", 10: "day"}[len(key)]


def period(value) -> str | None:
    """A whole cell or heading -> key. Anything else in the cell -> None."""
    if isinstance(value, (datetime, date)):
        return day(value)
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, float):
        value = int(value) if value.is_integer() else value
    s = norm(value).replace("\n", "")
    s = re.sub(r"[(（](?:見込|速報|実績|月|火|水|木|金|土|日|FY\d{4}|\d{4}年?度?|令和\S*|平成\S*)[)）]$", "", s).strip()
    s = re.sub(r"\s*(?:実績|見込み?|[ T]\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?)$", "", s)
    if not s or len(s) > 24:
        return None
    s = re.sub(r"(?<=[年月度])\s+|\s+(?=[年月日])", "", s)
    s = re.sub(r"(?<=年)(?:産|分|期|実績|调查|調査)$|(?<=年度)(?:分|実績|決算)$", "", s)          # 令和3年産
    if re.fullmatch(r"(?:令和|平成|R|H)(?:元|\d{1,2})", s):
        s += "年"
    if re.fullmatch(r"(?:19|20)\d{2}(?:0[1-9]|1[0-2])", s):          # 202404
        s = f"{s[:4]}-{s[4:]}"
    for grain, pattern in _ALL:
        m = pattern.fullmatch(s)
        if m:
            return _key(grain, m)
    m = re.fullmatch(r"(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])", s)
    return day(f"{s[:4]}-{s[4:6]}-{s[6:]}") if m else None


def mentions(text: str) -> list[tuple[int, int, str]]:
    """(start, end, key) of every period in a sentence; ``text`` is NFKC already."""
    out, taken = [], [False] * (len(text) + 1)
    for grain, pattern in _ALL:
        for m in pattern.finditer(text):
            if any(taken[m.start():m.end()]):
                continue
            if m.re.pattern == _ALL[-1][1].pattern and m.group().lower() in ("may", "mar") and not m.group()[0].isupper():
                continue
            key = _key(grain, m)
            if key:
                out.append((m.start(), m.end(), key))
                taken[m.start():m.end()] = [True] * (m.end() - m.start())
    return sorted(out)


def start(key: str) -> date | None:
    """The first day of a period; None for a month without a year."""
    fy, k = key.startswith("FY"), key.removeprefix("FY")
    if key.startswith("M"):
        return None
    y = int(k[:4])
    if "-Q" in k or "-H" in k:
        step, n = (3, int(k[-1])) if "-Q" in k else (6, int(k[-1]))
        m = (n - 1) * step + (4 if fy else 1)
        return date(y + (m > 12), (m - 1) % 12 + 1, 1)
    if len(k) == 4:
        return date(y, 4 if fy else 1, 1)
    return date(y, int(k[5:7]), int(k[8:10]) if len(k) == 10 else 1)


def end(key: str) -> date | None:
    """The first day after a period."""
    s = start(key)
    if s is None:
        return None
    months = {"day": 0, "month": 1, "quarter": 3, "half": 6, "year": 12, "fiscal": 12}[grain_of(key)]
    if not months:
        return s + timedelta(days=1)
    y, m = divmod(s.year * 12 + s.month - 1 + months, 12)
    return date(y, m + 1, 1)


def coarser(key: str, grain: str) -> str:
    """2024-04-01 -> 2024-04"""
    return key[:7] if grain == "month" and grain_of(key) == "day" else key


def label(key: str, words, short: bool = False) -> str:
    """``words(name, **params)`` gives the texts of the language."""
    grain, fy, k = grain_of(key), key.startswith("FY"), key.removeprefix("FY")
    if grain == "name":
        return words("time.name", m=int(key[1:]), mon=words("time.months").split(",")[int(key[1:]) - 1])
    y = int(k[:4])
    m = int(k[5:7]) if grain in ("month", "day") else 0
    mon = words("time.months").split(",")[m - 1] if m else ""
    n = k[-1] if grain in ("quarter", "half") else ""
    d = int(k[8:]) if grain == "day" else ""
    return words(f"time.{grain}{'.fy' if fy and n else ''}{'.short' if short else ''}", y=y, yy=f"{y % 100:02d}", m=m, mon=mon, n=n, d=d)
