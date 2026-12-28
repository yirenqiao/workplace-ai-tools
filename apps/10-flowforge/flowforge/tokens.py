"""{today}, {name} … inside names and texts. Replaced once and never again: a file called "{today}.txt" stays what it is.

The idea (one pass, unknown words are an error and not an empty string) comes from the author's earlier project FlowForge
(github.com/yirenqiao/1219), where it was {{params.x}}.
"""
from __future__ import annotations

import datetime as dt
import re
from collections.abc import Callable

from ai_core.errors import AIError
from ai_core.words_en import MONTH, month

_TOKEN = re.compile(r"\{([a-z_]+)(?::([^{}]{1,60}))?\}")
DAY = ("today", "yyyymmdd", "month", "yyyymm", "last_month", "last_yyyymm", "year", "mm", "dd", "yesterday", "month_name", "last_month_name")
FILE = ("name", "ext", "file_date", "file_month", "file_year", "file_month_name", "n", "nn", "i")
TEXT = ("count", "list", "table", "made", "sum")
_IN_NAME = re.compile(r"(?<!\d)(20\d{2})[-_.年/]?(0[1-9]|1[0-2]|[1-9](?=月))[-_.月/]?(0[1-9]|[12]\d|3[01])?(?!\d)")
_BRITISH = re.compile(rf"(?<!\d)(?P<d>\d{{1,2}})(?P<s>[-_. ])(?P<m>\d{{1,2}})(?P=s)(?P<y>20\d{{2}})(?!\d)|(?:(?<!\d)(?P<d2>\d{{1,2}})(?:st|nd|rd|th)?[-_ ]*)?(?<![A-Za-z])(?P<name>{MONTH})[-_ ]*(?P<y2>20\d{{2}})(?!\d)")


def of_day(day: dt.date) -> dict[str, str]:
    last = day.replace(day=1) - dt.timedelta(days=1)
    return {"today": day.isoformat(), "yyyymmdd": f"{day:%Y%m%d}", "month": f"{day:%Y-%m}", "yyyymm": f"{day:%Y%m}", "last_month": f"{last:%Y-%m}", "last_yyyymm": f"{last:%Y%m}",
            "year": f"{day:%Y}", "mm": f"{day:%m}", "dd": f"{day:%d}", "yesterday": (day - dt.timedelta(days=1)).isoformat(), "month_name": f"{day:%B %Y}", "last_month_name": f"{last:%B %Y}"}


def date_of(name: str, modified: dt.date) -> dt.date:
    """The date in the name (Invoice_20261130.pdf, Invoice 30-11-2026.pdf, Sales Nov 2026.xlsx, 2026年11月.xlsx), otherwise the day of the last change."""
    b = _BRITISH.search(name)
    try:
        if b:
            return dt.date(int(b["y"] or b["y2"]), int(b["m"]) if b["m"] else month(b["name"]), int(b["d"] or b["d2"] or 1))
        m = _IN_NAME.search(name)
        return dt.date(int(m[1]), int(m[2]), int(m[3] or 1)) if m else modified
    except ValueError:
        return modified


def of_file(stem: str, suffix: str, modified: dt.date, n: int) -> dict[str, str]:
    day = date_of(stem, modified)
    return {"name": stem, "ext": suffix.lstrip("."), "file_date": day.isoformat(), "file_month": f"{day:%Y-%m}", "file_year": f"{day:%Y}", "file_month_name": f"{day:%B %Y}", "n": f"{n:03d}", "nn": f"{n:02d}", "i": str(n)}


def used(text: str) -> list[tuple[str, str]]:
    return [(m[1], m[2] or "") for m in _TOKEN.finditer(text or "")]


def fill(text: str, values: dict[str, str], more: Callable[[str, str], str | None] | None = None) -> str:
    def one(m: re.Match) -> str:
        got = values.get(m[1]) if not m[2] else None
        if got is None and more:
            got = more(m[1], m[2] or "")
        if got is None:
            raise AIError("unknown_token", token=m[0])
        return got
    return _TOKEN.sub(one, text or "")
