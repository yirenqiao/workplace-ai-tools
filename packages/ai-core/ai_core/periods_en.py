"""Finds the period in an English question: "last month", "Q3 of this financial year", "November", "the last 3 months". The same results as periods.py."""
from __future__ import annotations

import re
from datetime import date, timedelta

from .words_en import MONTH, SMALL, TENS, month

_N = r"(?:\d{1,3}|an?|" + "|".join([*list(SMALL)[1:], *TENS]) + ")"
_COUNTED = r"(?:days|weeks|months|quarters|years)"
_SAME = r"(?:(?:the )?(?:same|corresponding|equivalent) (?:month|period|quarter|time|week|day|half|days|weeks|months)(?: (?:of|in|the))*|this time)"
_AGAINST = r"(?:compared? (?:to|with|against)|against|versus|vs?\.?|relative to|from|than|on|over)"
COMPARE = [
    ("prev_year", rf"\b(?:year[- ]on[- ]year|year[- ]over[- ]year|yo?y|{_AGAINST} (?:{_SAME} )?(?:(?:last|the previous|the prior|the preceding|a|previous|prior) year(?: (?:ago|earlier|before))?|the year before|LY\b)|{_SAME} (?:last|the previous|the prior|a) year(?: (?:ago|earlier|before))?|a year (?:ago|earlier|before))"),
    ("previous", rf"\b(?:month[- ](?:on|over)[- ]month|quarter[- ](?:on|over)[- ]quarter|week[- ](?:on|over)[- ]week|mom|qoq|wow|{_AGAINST} (?:{_SAME} )?(?:last|the previous|the prior|the preceding|the) (?:month|quarter|period|week|half|day|financial year|fiscal year)(?: before)?"
                 rf"|{_AGAINST} the one before|(?:compared? (?:to|with|against)|against|versus|vs?\.?|than) (?:the )?(?:(?:previous|prior|preceding) {_N} {_COUNTED}|{_N}(?: {_COUNTED})? before(?: that| then)?))")]
_WORD = r"(?:last|previous|prior|past)"
_BUSINESS = r"(?:financial|fiscal|business) year|FY"
_HALF = r"(?:(?P<h1>first half|H1|1H)|(?P<h2>second half|H2|2H)|(?:Q(?P<q>[1-4])|(?P<q2>[1-4])Q|(?P<qw>first|second|third|fourth|last|1st|2nd|3rd|4th) quarter))"
_QUARTER = {"first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4, "last": 4}
_DAY = rf"(?:(?P<d%s>\d{{1,2}})(?:st|nd|rd|th)?(?: of)? (?P<m%s>{MONTH})|(?P<n%s>{MONTH}) (?P<e%s>\d{{1,2}})(?:st|nd|rd|th)?)(?!\d)(?:,? (?P<y%s>\d{{4}}))?"
_WEEKDAYS = "monday tuesday wednesday thursday friday saturday sunday".split()
_SEASONS = {"spring": 3, "summer": 6, "autumn": 9, "winter": 12}
_TO = r"\s*(?:to|until|till|through|thru|and|up to|[-–—~])\s*(?:the )?"


def _count(s: str) -> int:
    s = s.lower()
    return int(s) if s.isdigit() else 1 if s in ("a", "an") else SMALL.get(s, TENS.get(s, 0))


def find(q: str, today: date, first: int) -> dict | None:
    from .periods import _month, _part, _year_of, add_months, fiscal_year
    this, fy = today.replace(day=1), fiscal_year(today, first)
    day, monday = timedelta(days=1), today - timedelta(days=today.weekday())

    def result(m, start: date, end: date, **more) -> dict:
        return {"start": start.isoformat(), "end": end.isoformat(), "words": m.group().strip(), **more}

    def search(pattern: str):
        return re.search(pattern, q, re.I)

    def built(y: int, mo: int, d: int) -> date | None:
        try:
            return date(y, mo, d)
        except ValueError:
            return None

    # --- two days: "from 3 to 10 November", "3 November to 10 November 2026", "2026-11-03 to 2026-11-10"
    if m := search(r"(?:from |between )?(\d{4}-\d{2}-\d{2})" + _TO + r"(\d{4}-\d{2}-\d{2})"):
        a, b = built(*map(int, m[1].split("-"))), built(*map(int, m[2].split("-")))
        if a and b and a <= b:
            return result(m, a, b + day)
    if m := search(rf"(?:from |between )?(?:the )?(\d{{1,2}})(?:st|nd|rd|th)?(?:, \d{{1,2}}(?:st|nd|rd|th)?)*,?{_TO}(\d{{1,2}})(?:st|nd|rd|th)?(?: of)? ({MONTH})(?:,? (\d{{4}}))?"):
        mo = month(m[3])
        y = int(m[4] or 0) or _year_of(mo, today)
        a, b = built(y, mo, int(m[1])), built(y, mo, int(m[2]))
        if a and b and a <= b:
            return result(m, a, b + day)
    if m := search(rf"(?:from |between )?({MONTH}) (\d{{1,2}})(?:st|nd|rd|th)?{_TO}(\d{{1,2}})(?:st|nd|rd|th)?(?!\d)(?:,? (\d{{4}}))?"):
        mo = month(m[1])
        y = int(m[4] or 0) or _year_of(mo, today)
        a, b = built(y, mo, int(m[2])), built(y, mo, int(m[3]))
        if a and b and a <= b:
            return result(m, a, b + day)
    if m := search(r"(?:from |between )?(?:the )?" + _DAY.replace("%s", "1") + _TO + _DAY.replace("%s", "2")):
        m1, m2 = month(m["m1"] or m["n1"]), month(m["m2"] or m["n2"])
        y2 = int(m["y2"] or 0) or int(m["y1"] or 0) or _year_of(m2, today)
        y1 = int(m["y1"] or 0) or (y2 - 1 if m1 > m2 else y2)
        a, b = built(y1, m1, int(m["d1"] or m["e1"])), built(y2, m2, int(m["d2"] or m["e2"]))
        if a and b and a <= b:
            return result(m, a, b + day)

    # --- weeks by their first or last day, a list of months, quarters from ... to
    if m := search(r"\b(?:the )?(?:week (?:commencing|beginning|starting|of|ending)|w/?[ce])(?: the| on)? " + _DAY.replace("%s", "1")):
        mo = month(m["m1"] or m["n1"])
        if a := built(int(m["y1"] or 0) or _year_of(mo, today), mo, int(m["d1"] or m["e1"])):
            return result(m, a - 6 * day, a + day) if re.match(r"(?:the )?(?:week ending|w/?e)\b", m.group(), re.I) else result(m, a, a + 7 * day)
    if m := search(rf"\b({MONTH})((?:, ?{MONTH})+),? (?:and|&) ({MONTH})(?!\w)(?:,? (\d{{4}}))?"):
        names = [month(x) for x in [m[1], *re.findall(MONTH, m[2], re.I), m[3]]]
        if all(b % 12 == (a + 1) % 12 for a, b in zip(names, names[1:])):
            end = _month(int(m[4] or 0) or _year_of(names[-1], today), names[-1])[1]
            return result(m, add_months(end, -len(names)), end, several="month")
    if m := search(rf"\bQ([1-4])( and | & | vs\.? | versus |{_TO})Q([1-4])\b(?:(?: of| in)? (?:FY)?(20\d{{2}})(?:[/-]\d{{2,4}})?|(?: of| in)? (last (?:{_BUSINESS}|year)))?"):
        if int(m[1]) < int(m[3]):
            start = date(int(m[4]) if m[4] else fy - bool(m[5]), first, 1)
            together = re.search(r"and|&|vs|versus", m[2])
            if not together or int(m[3]) == int(m[1]) + 1:
                return result(m, add_months(start, 3 * int(m[1]) - 3), add_months(start, 3 * int(m[3])), **({"several": "quarter"} if together else {}))

    # --- the first or last part of a month or a year: "the first two weeks of November", "the first six months of 2026"
    if m := search(rf"\b(?:the )?(first|last|final|opening) (?:(\d{{1,2}}|{_N}) )?(days?|weeks?) (?:of|in) (?:({MONTH})(?:,? (\d{{4}}))?|(last month)|(this month|the month))(?!\w)"):
        start, end = _month(int(m[5] or 0) or _year_of(month(m[4]), today), month(m[4])) if m[4] else (add_months(this, -1), this) if m[6] else (this, add_months(this, 1))
        size = _count(m[2] or "1") * (7 if m[3].lower().startswith("week") else 1) * day
        return result(m, start, min(end, start + size)) if m[1].lower() in ("first", "opening") else result(m, max(start, end - size), end)
    if m := search(rf"\b(?:the )?(first|last|final) ({_N}) months of (?:the )?(?:(20\d{{2}})(?![/-]\d)|(?:calendar )?(this year|year)|(last year)|(?:(last|previous) |this |current )?(?:{_BUSINESS})(?: ?(20\d{{2}}))?)"):
        business = not (m[3] or m[4] or m[5])
        start = date(int(m[7]) if m[7] else fy - bool(m[6]), first, 1) if business else date(int(m[3]) if m[3] else today.year - bool(m[5]), 1, 1)
        return result(m, start, add_months(start, _count(m[2]))) if m[1].lower() == "first" else result(m, add_months(start, 12 - _count(m[2])), add_months(start, 12))
    if m := search(rf"\b(?:the )?(?:({_N}) months|year) (?:to|ending|ended|up to)(?: the)?(?: end of)? ({MONTH})(?!\w)(?:,? (\d{{4}}))?(?! \d)"):
        end = _month(int(m[3] or 0) or _year_of(month(m[2]), today), month(m[2]))[1]
        return result(m, add_months(end, -(_count(m[1]) if m[1] else 12)), end)
    if m := search(rf"\b(?:up to|until|till|to) (?:the )?end of ({MONTH})(?!\w)(?:,? (\d{{4}}))?"):          # nothing says where it starts: the business year
        end = _month(int(m[2] or 0) or _year_of(month(m[1]), today), month(m[1]))[1]
        return result(m, date(fiscal_year(end - day, first), first, 1), end)

    # --- two years, two months
    if m := search(r"\b(20\d{2})(?: and | vs\.? | versus | to | through |\s*[-–]\s*)(20\d{2})\b"):
        if int(m[1]) < int(m[2]) <= int(m[1]) + 20:
            return result(m, date(int(m[1]), 1, 1), date(int(m[2]) + 1, 1, 1), several="year")
    if m := search(r"\blast year (?:and|vs\.?|versus|with|to) (?:this year|this)\b|\bthis year (?:and|vs\.?|versus|with|against) last(?: year)?\b"):
        return result(m, date(today.year - 1, 1, 1), date(today.year + 1, 1, 1), several="year")
    if m := search(rf"(?:from |between )?(?:the )?\b({MONTH})(?:,? (\d{{4}}))?( and | vs\.? | versus | or |{_TO})({MONTH})(?!\w)(?! \d{{1,2}}(?!\d))(?:,? (\d{{4}}))?"):
        a, b, joined = month(m[1]), month(m[4]), re.match(r" (?:and|vs|versus|or)\b", m[3], re.I)
        y2 = int(m[5] or 0) or (int(m[2]) + (b < a) if m[2] else _year_of(b, today))
        y1 = int(m[2] or 0) or (y2 if a <= b else y2 - 1)
        between = m.group().lower().startswith("between")
        if joined and not between:          # only months that follow each other
            if b % 12 == (a + 1) % 12:
                return result(m, date(y1, a, 1), _month(y2, b)[1], several="month")
        elif date(y1, a, 1) <= date(y2, b, 1):
            return result(m, date(y1, a, 1), _month(y2, b)[1])
    if m := search(rf"\b(?:since|from|between) (?:(?:the )?(?:start|beginning) of )?({MONTH})(?:,? (\d{{4}}))? (?:to|until|till|and) (?:(last month)|(?:date|now|today|the present|this month))\b") \
            or search(rf"\b(?:since|from) (?:(?:the )?(?:start|beginning) of )?(?:last )?({MONTH})(?!\w)(?:,? (\d{{4}}))?( last year)?(?: onwards?)?(?! \d)") or search(rf"(?<!\w)({MONTH})(?:,? (\d{{4}}))?( last year)? onwards?\b"):
        mo, until = month(m[1]), m[3] and "month" in m[3]
        return result(m, date(int(m[2] or 0) or _year_of(mo, today) - bool(m[3] and not until and mo <= today.month), mo, 1), this if until else today + day)

    # --- so far this year
    if m := search(r"\b(?:so far this|since the (?:start|beginning) of (?:the|this)) (?:financial|fiscal|business) year\b|\b(?:(?:this |the )?(?:current )?(?:financial|fiscal|business) year (?:to date|so far)|fytd)\b"):
        return result(m, date(fy, first, 1), today + day)
    if m := search(r"\byear[- ]to[- ]date\b|\bytd\b|\bso far this year\b|\bthis year so far\b|\bsince (?:the (?:start|beginning) of (?:the|this) year|january|new year)\b"):
        return result(m, date(today.year, 1, 1), today + day)
    if m := search(r"\bso far this month\b|\bthis month so far\b|\bmonth[- ]to[- ]date\b|\bmtd\b"):
        return result(m, this, today + day)
    if m := search(r"\bso far this quarter\b|\bthis quarter so far\b|\bquarter[- ]to[- ]date\b|\bqtd\b"):
        return result(m, add_months(date(fy, first, 1), ((today.year - fy) * 12 + today.month - first) // 3 * 3), today + day)

    # --- business years, halves and quarters
    year = rf"(?:(?P<this>(?:this|the current|current) (?:{_BUSINESS}))|(?P<last>(?:the )?{_WORD} (?:{_BUSINESS}))|(?:the )?(?:(?:{_BUSINESS})\s?)(?P<fy>20\d{{2}}|\d{{2}})(?:\s?[/-]\s?\d{{2,4}})?|(?:the )?(?P<fy2>20\d{{2}})(?:\s?[/-]\s?\d{{2,4}})? (?:{_BUSINESS})|(?<![\d/-])(?P<fy3>20\d{{2}})/(?P<fy4>\d{{2}})(?![\d/]))"

    def business(m) -> int:
        n = m["fy"] or m["fy2"] or m["fy3"]
        return (int(n) if len(n) == 4 else 2000 + int(n)) if n else fy if m["this"] else fy - 1

    def part(m) -> tuple:
        return m["h1"], m["h2"], m["q"] or m["q2"] or (m["qw"] and _QUARTER[m["qw"].lower()])
    if m := search(rf"\b(?:the )?{_HALF}(?: of| in|,)? (?:{year})\b") or search(rf"\b(?:{year}),? {_HALF}\b"):
        return result(m, *_part(date(business(m), first, 1), *part(m)))
    if m := search(rf"\b(?:the )?last year(?:'s)? {_HALF}"):
        return result(m, *_part(date(fy - 1, first, 1), *part(m)))
    if m := search(rf"\b(?:the )?(?:last|past|previous) ({_N}) (?:{_BUSINESS})s\b"):
        return result(m, date(fy - _count(m[1]) + 1, first, 1), date(fy + 1, first, 1))
    if m := search(rf"\b(?:{year})(?!\w)"):
        return result(m, *_part(date(business(m), first, 1), None, None, None))
    if m := search(r"(?<![\d/£$€.,-])(?:20)?(\d{2})[/-](\d{2})(?![\d/-])"):          # 2025-26, 25/26
        if int(m[2]) == int(m[1]) + 1 and int(m[2]) > 12:
            return result(m, date(2000 + int(m[1]), first, 1), date(2001 + int(m[1]), first, 1))
    if m := search(rf"\b(?P<the>this|the current|current|last|the last|previous|the previous) (?P<unit>quarter|half[- ]year|half)\b(?! (?:of|in) )"):
        size = 3 if m["unit"].lower() == "quarter" else 6
        start = add_months(date(fy, first, 1), ((today.year - fy) * 12 + today.month - first) // size * size)
        start = start if re.search("this|current", m["the"], re.I) else add_months(start, -size)
        return result(m, start, add_months(start, size))
    if m := search(rf"\b(?:the )?{_HALF}(?: of|,)? ?(?:(?P<month>{MONTH})|(?P<last>last month)|(?P<this>this month))(?:,? (?P<y>\d{{4}}))?"):
        if m["h1"] or m["h2"]:
            mo = month(m["month"]) if m["month"] else this.month
            start, end = _month(int(m["y"] or 0) or _year_of(mo, today), mo) if m["month"] else (add_months(this, -1), this) if m["last"] else (this, add_months(this, 1))
            return result(m, *((start, start + timedelta(days=15)) if m["h1"] else (start + timedelta(days=15), end)))
    if m := search(rf"\b(?:the )?{_HALF}(?:(?: of| in|,)? (?:(?P<y>20\d{{2}})|(?P<this>this year|the year)|(?P<last>last year)))?(?!\w)") or search(rf"\b(?P<y>20\d{{2}}),? {_HALF}\b"):
        g = m.groupdict()
        if m.group().lower().strip() not in ("last quarter", "the last quarter"):
            y = int(g["y"]) if g.get("y") else fy - bool(g.get("last"))
            start, end = _part(date(y, first, 1), *part(m))
            if not g.get("y") and not g.get("last") and start > today:
                start, end = add_months(start, -12), add_months(end, -12)
            return result(m, start, end)

    # --- the last n ...
    if m := search(rf"\b(?:the |over the |in the |during the )?(?:last|past|previous) (?:({_N}) )?(?:full|complete|whole) (weeks?|months?)\b"):
        n = _count(m[1] or "1")
        return result(m, add_months(this, -n), this) if m[2].lower().startswith("month") else result(m, monday - 7 * n * day, monday)
    if m := search(r"\b(?:(?:over|in|during) )?(?:the )?(?:last|past|previous) fortnight\b"):
        return result(m, today - 13 * day, today + day)
    if m := search(rf"\b(?:last|on|this|since) ({'|'.join(_WEEKDAYS)})\b(?! (?:the )?\d)"):
        a = today - timedelta(days=(today.weekday() - _WEEKDAYS.index(m[1].lower()) - 1) % 7 + 1)
        return result(m, a, today + day if m.group().lower().startswith("since") else a + day)
    if m := search(rf"\b(?:the |over the |in the |during the )?(?:last|past|previous|latest|most recent) ({_N}|few|couple of|half)[ -](days?|weeks?|months?|quarters?|years?)\b"):
        n, unit = 6 if m[1].lower() == "half" else {"few": 3, "couple of": 2}.get(m[1].lower()) or _count(m[1]), m[2].lower().rstrip("s")
        if m[1].lower() == "half" and unit != "year":
            return None
        if unit == "day":
            return result(m, today - timedelta(days=n - 1), today + day)
        if unit == "week":
            return result(m, today - timedelta(days=7 * n - 1), today + day)
        months = n if unit == "month" or m[1].lower() == "half" else n * 3 if unit == "quarter" else n * 12
        return result(m, add_months(this, -months + 1), add_months(this, 1))

    # --- a part of a month
    if m := search(rf"\b(?:(early|mid|late)[- ]|(?:the )?(beginning|start|middle|end|first (?:ten|10) days|last (?:ten|10) days) of )(?:({MONTH})(?:,? (\d{{4}}))?|(last month)|(this month|the month))"):
        start, end = _month(int(m[4] or 0) or _year_of(month(m[3]), today), month(m[3])) if m[3] else (add_months(this, -1), this) if m[5] else (this, add_months(this, 1))
        at = (m[1] or m[2]).lower()
        a, b = (0, 10) if at in ("early", "beginning", "start") or at.startswith("first") else (10, 20) if at in ("mid", "middle") else (20, 40)
        return result(m, start + timedelta(days=a), min(end, start + timedelta(days=b)))

    # --- one day
    if m := search(r"(?:on )?\b(\d{4})-(\d{2})-(\d{2})\b"):
        if a := built(int(m[1]), int(m[2]), int(m[3])):
            return result(m, a, a + day)
    if m := search(r"\b(?:since|after|from) (?:the )?" + _DAY.replace("%s", "1")):
        mo = month(m["m1"] or m["n1"])
        if a := built(int(m["y1"] or 0) or _year_of(mo, today), mo, int(m["d1"] or m["e1"])):
            return result(m, a, today + day)
    if m := search(r"\b(?:on )?(?:the )?" + _DAY.replace("%s", "1")):
        mo = month(m["m1"] or m["n1"])
        if a := built(int(m["y1"] or 0) or _year_of(mo, today), mo, int(m["d1"] or m["e1"])):
            return result(m, a, a + day)

    # --- one month
    if m := search(rf"\b({MONTH}) ?['’](\d{{2}})\b") or search(r"(?<![\d/])(0?[1-9]|1[0-2])/(20\d{2})(?![\d/])"):
        return result(m, *_month(int(m[2]) % 100 + 2000, int(m[1]) if m[1].isdigit() else month(m[1])))
    if m := search(rf"\b(?:(?:in|over|during|since) )?(?:(the|this|last) )?({'|'.join(_SEASONS)})(?: of)?(?: (\d{{4}}))?\b(?! (?:water|onions?|rolls?|clean))"):
        if m[1] or m[3] or re.match("in|over|during|since", m.group(), re.I):
            mo = _SEASONS[m[2].lower()]
            start = date(int(m[3] or 0) or _year_of(mo, today), mo, 1)
            return result(m, start, today + day if m.group().lower().startswith("since") else add_months(start, 3))
    if m := search(rf"\b(?:(?:in|for|during|of) )?({MONTH}),?(?: of)? (?:(\d{{4}})|(this year)|(last year)|(the year before last))\b"):
        y = int(m[2]) if m[2] else today.year - (0 if m[3] else 1 if m[4] else 2)
        return result(m, *_month(y, month(m[1])))
    if m := search(rf"\b(last|this|the previous) ({MONTH})(?!\w)"):
        y = _year_of(month(m[2]), today)
        return result(m, *_month(y - (m[1].lower() != "this" and month(m[2]) == today.month), month(m[2])))
    if m := search(r"(?<![\d/-])(\d{4})[/-](\d{1,2})(?![\d/-])"):
        if 1 <= int(m[2]) <= 12:
            return result(m, *_month(int(m[1]), int(m[2])))

    for pattern, start, end in (
            (r"the month before last|last month but one", add_months(this, -2), add_months(this, -1)), (r"(?:last|the previous|previous|the past) month", add_months(this, -1), this), (r"(?:this|the current|current) month", this, add_months(this, 1)),
            (r"the week before last", monday - 14 * day, monday - 7 * day), (r"(?:last|the previous|previous) week", monday - 7 * day, monday), (r"(?:this|the current) week", monday, monday + 7 * day),
            (r"the year before last", date(today.year - 2, 1, 1), date(today.year - 1, 1, 1)), (r"(?:the past|(?:over|in|during|for|within) the last) year", add_months(this, -11), add_months(this, 1)),
            (r"(?:last|the previous|previous) (?:calendar )?year", date(today.year - 1, 1, 1), date(today.year, 1, 1)), (r"(?:this|the current) (?:calendar )?year", date(today.year, 1, 1), date(today.year + 1, 1, 1)),
            (r"the day before yesterday", today - 2 * day, today - day), (r"yesterday", today - day, today), (r"today", today, today + day)):
        if m := search(rf"\b{pattern}\b"):
            return result(m, start, end)
    if m := search(r"\b(?:in|for|during|of|calendar year)\s+(20\d{2})\b") or search(r"(?<![\d/£$€.,-])(?<!over )(?<!under )(?<!above )(?<!below )(?<!than )(20\d{2})(?![\d/,.-]\d|\d|[-/]| ?(?:pounds|dollars|euros|units|pieces|items|orders|customers|people|staff|kg|miles|km|%))"):
        return result(m, date(int(m[1]), 1, 1), date(int(m[1]) + 1, 1, 1))
    if m := search(rf"(?<![\w-])({MONTH})(?!\w)(?!\s*(?:\d|I\b|we\b|you\b|the\b))"):
        return result(m, *_month(_year_of(month(m[1]), today), month(m[1])))
    return None
