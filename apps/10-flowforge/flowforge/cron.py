"""Five-field cron: parsing and the next time. Moved from the author's Go project FlowForge (github.com/yirenqiao/1219, internal/cron).

minute hour day month weekday, with * , - / and names. New here: L in the day field, the last day of the month, because half of all
Japanese office chores happen on 月末. Left out: @macros and the hours that daylight saving skips (the clock of the PC decides).
"""
from __future__ import annotations

import calendar
import datetime as dt
import re

from ai_core.errors import AIError

_SPECS = (("minute", 0, 59, ()), ("hour", 0, 23, ()), ("dom", 1, 31, ()), ("month", 1, 12, ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")),
          ("dow", 0, 7, ("sun", "mon", "tue", "wed", "thu", "fri", "sat")))
LAST = 32          # stands for L


def _value(text: str, spec) -> int:
    name, low, high, names = spec
    if text.lower() in names:
        return low + names.index(text.lower())
    if name == "dom" and text.upper() == "L":
        return LAST
    if not re.fullmatch(r"[0-9]{1,3}", text) or not low <= int(text) <= high:
        raise AIError("cron_bad", value=text[:40])
    return int(text)


def _field(text: str, spec) -> frozenset[int]:
    name, low, high, _ = spec
    out: set[int] = set()
    for part in text.split(","):
        span, slash, step = part.partition("/")
        if slash and (not re.fullmatch(r"[0-9]{1,3}", step) or not 1 <= int(step) <= high):
            raise AIError("cron_bad", value=part[:40])
        if span == "*":
            a, b = low, 6 if name == "dow" else high
        elif "-" in span:
            a, b = (_value(x, spec) for x in span.split("-", 1))
            if a > b or b == LAST:
                raise AIError("cron_bad", value=part[:40])
        else:
            a = _value(span, spec)
            b = (6 if name == "dow" else high) if slash and a != LAST else a
        out |= set(range(a, b + 1, int(step or 1)))
    return frozenset(0 if name == "dow" and v == 7 else v for v in out)


class Cron:
    def __init__(self, text: str):
        fields = (text or "").split()
        if len(text or "") > 200 or len(fields) != 5:
            raise AIError("cron_bad", value=(text or "")[:40])
        self.text = " ".join(fields)
        self.minute, self.hour, self.dom, self.month, self.dow = (_field(f, s) for f, s in zip(fields, _SPECS))
        self._both = not fields[2].startswith("*") and not fields[4].startswith("*")          # as in every cron: with both given, one of them is enough
        if not self.next(dt.datetime(2000, 1, 1)):
            raise AIError("cron_never")

    def _day(self, d: dt.date) -> bool:
        if d.month not in self.month:
            return False
        dom = d.day in self.dom or LAST in self.dom and d.day == calendar.monthrange(d.year, d.month)[1]
        dow = d.isoweekday() % 7 in self.dow
        return dom or dow if self._both else dom and dow

    def next(self, after: dt.datetime) -> dt.datetime | None:
        """The first time later than ``after``. Two 29th of February are at most eight years apart."""
        day = after.date()
        for _ in range(366 * 9):
            if self._day(day):
                for h in sorted(self.hour):
                    for m in sorted(self.minute):
                        t = dt.datetime.combine(day, dt.time(h, m))
                        if t > after:
                            return t
            day += dt.timedelta(days=1)
        return None

    def last(self, before: dt.datetime, since: dt.datetime) -> dt.datetime | None:
        """The latest time in (since, before]. What was missed while the PC slept is made up for once, not five times."""
        found, t = None, since
        for _ in range(5000):
            t = self.next(t)
            if not t or t > before:
                return found
            found = t
        return found


def simple(text: str) -> dict:
    """The form that the screen can show: {"every": "none|day|weekday|week|month|month_end|other", "time", "days", "day"}"""
    if not text:
        return {"every": "none", "time": "09:00", "days": [1], "day": 1}
    out = {"every": "other", "time": "09:00", "days": [1], "day": 1, "cron": text}
    m = re.fullmatch(r"(\d{1,2}) (\d{1,2}) (\S+) \* (\S+)", text)
    if not m:
        return out
    out["time"] = f"{int(m[2]):02d}:{int(m[1]):02d}"
    dom, dow = m[3], m[4]
    if dom == "*":
        days = sorted(_field(dow, _SPECS[4]))
        return out | ({"every": "day"} if len(days) == 7 else {"every": "weekday"} if days == [1, 2, 3, 4, 5] else {"every": "week", "days": days})
    if dow == "*" and dom.upper() == "L":
        return out | {"every": "month_end"}
    return out | {"every": "month", "day": int(dom)} if dow == "*" and dom.isdigit() else out


def build(form: dict) -> str:
    every = form.get("every", "none")
    if every == "none":
        return ""
    if every == "other":
        return Cron(str(form.get("cron", ""))).text
    m = re.fullmatch(r"([01]?\d|2[0-3])[:：]([0-5]\d)", str(form.get("time") or "09:00"))
    if not m:
        raise AIError("cron_bad", value=str(form.get("time"))[:40])
    days = sorted({int(d) % 7 for d in form.get("days") or [1]})
    tail = {"day": "* * *", "weekday": "* * 1-5", "week": f"* * {','.join(map(str, days))}", "month": f"{form.get('day') or 1} * *", "month_end": "L * *"}.get(every)
    if not tail:
        raise AIError("cron_bad", value=str(every)[:40])
    return Cron(f"{int(m[2])} {int(m[1])} {tail}").text
