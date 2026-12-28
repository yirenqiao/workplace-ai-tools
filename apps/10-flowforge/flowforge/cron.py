"""Five-field cron: parsing and the next time. Moved from the author's Go project FlowForge (github.com/yirenqiao/1219, internal/cron).

minute hour day month weekday, with * , - / and names. New here, because so many office chores happen at month-end: L in the day field, the
last day of the month, and LW, its last working day (Monday to Friday; bank holidays are not known). Left out: @macros and the hours that
daylight saving skips (the clock of the PC decides).
"""
from __future__ import annotations

import calendar
import datetime as dt
import re

from ai_core.errors import AIError

_SPECS = (("minute", 0, 59, ()), ("hour", 0, 23, ()), ("dom", 1, 31, ()), ("month", 1, 12, ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")),
          ("dow", 0, 7, ("sun", "mon", "tue", "wed", "thu", "fri", "sat")))
LAST, LAST_WORKING = 32, 33          # stand for L and LW


def _value(text: str, spec) -> int:
    name, low, high, names = spec
    if text.lower() in names:
        return low + names.index(text.lower())
    if name == "dom" and text.upper() in ("L", "LW"):
        return LAST if text.upper() == "L" else LAST_WORKING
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
            if a > b or b >= LAST and name == "dom":
                raise AIError("cron_bad", value=part[:40])
        else:
            a = _value(span, spec)
            b = (6 if name == "dow" else high) if slash and (a < LAST or name != "dom") else a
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
        end = dt.date(d.year, d.month, calendar.monthrange(d.year, d.month)[1])
        dom = d.day in self.dom or LAST in self.dom and d == end or LAST_WORKING in self.dom and d == end - dt.timedelta(days=max(0, end.weekday() - 4))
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
    """The form that the screen can show: {"every": "none|day|weekday|week|month|month_end|month_work|other", "time", "more", "days", "day", "also"}
    ``more``: further times of the same day. One line of cron can only hold them when the minutes are the same.
    ``also``: further days of the same month; 32 is the last one."""
    if not text:
        return {"every": "none", "time": "09:00", "more": [], "days": [1], "day": 1, "also": []}
    out = {"every": "other", "time": "09:00", "more": [], "days": [1], "day": 1, "also": [], "cron": text}
    m = re.fullmatch(r"(\d{1,2}) (\d{1,2}(?:,\d{1,2})*) (\S+) \* (\S+)", text)
    if not m:
        return out
    out["time"], *out["more"] = [f"{h:02d}:{int(m[1]):02d}" for h in sorted(set(map(int, m[2].split(","))))]
    dom, dow = m[3], m[4]
    if dom == "*":
        days = sorted(_field(dow, _SPECS[4]))
        return out | ({"every": "day"} if len(days) == 7 else {"every": "weekday"} if days == [1, 2, 3, 4, 5] else {"every": "week", "days": days})
    if dow == "*" and dom.upper() in ("L", "LW"):
        return out | {"every": "month_end" if dom.upper() == "L" else "month_work"}
    if dow != "*" or not re.fullmatch(r"(?i)(?:\d+|L)(?:,(?:\d+|L))*", dom):
        return out
    day, *also = sorted(_field(dom, _SPECS[2]))
    return out | {"every": "month", "day": day, "also": also}


def build(form: dict) -> str:
    every = form.get("every", "none")
    if every == "none":
        return ""
    if every == "other":
        return Cron(str(form.get("cron", ""))).text
    times = []
    for text in [form.get("time") or "09:00", *(form.get("more") or [])]:
        m = re.fullmatch(r"([01]?\d|2[0-3])[:：]([0-5]\d)", str(text))
        if not m:
            raise AIError("cron_bad", value=str(text)[:40])
        times.append((int(m[1]), int(m[2])))
    if len({m for _, m in times}) > 1:
        raise AIError("cron_minutes")
    days = sorted({int(d) % 7 for d in form.get("days") or [1]})
    tail = {"day": "* * *", "weekday": "* * 1-5", "week": f"* * {','.join(map(str, days))}", "month": f"{','.join('L' if d == LAST else str(d) for d in sorted({int(d) for d in [form.get('day') or 1, *(form.get('also') or [])]}))} * *", "month_end": "L * *", "month_work": "LW * *"}.get(every)
    if not tail:
        raise AIError("cron_bad", value=str(every)[:40])
    return Cron(f"{times[0][1]} {','.join(str(h) for h in sorted({h for h, _ in times}))} {tail}").text
