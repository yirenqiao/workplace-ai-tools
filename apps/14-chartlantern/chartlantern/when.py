"""Periods as people write them: Nov-26, November 2026, Q3 2025/26, FY2025/26, w/c 14 Dec, 14/12/2026, 2024年4月, 令和6年度. Every one gets a key
that sorts by itself.

2024 | FY2024 (April 2024 to March 2025) | 2024-H1 | 2024-Q1 | FY2024-Q1 | 2024-04 | 2024-04-01 | W2024-04-01 (the week that begins on that day)
M04 (a month whose year nobody wrote) | D04-01 (a day without a year) | N1 (a quarter without a year)
T003Spring term 2026 (periods that have a name and an order but no dates: terms, week numbers, accounting periods)
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, timedelta
from functools import lru_cache

from ai_core.dates import day

ERAS = {"令和": 2018, "平成": 1988, "昭和": 1925, "R": 2018, "H": 1988, "S": 1925}
MONTHS = {m: i % 12 + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec january february march april may june july august september october november december".split())} | {"sept": 9}
_M = "|".join(sorted(MONTHS, key=len, reverse=True))
_K = {"一": 1, "二": 2, "三": 3, "四": 4, "first": 1, "second": 2, "third": 3, "fourth": 4, "last": 4, "final": 4}
_Y4 = r"(?P<y>(?:19|20)\d{2})"
_Y = r"(?:(?P<era>令和|平成|昭和|(?<![A-Za-z])[RHS](?=\d))(?P<n>元|\d{1,2})|(?P<y>(?:19|20)\d{2}))"
_FY = r"(?P<fy>FY ?|fiscal (?:year )?|financial year )?(?P<y>(?:19|20)\d{2}|(?<=FY)\d{2}(?= ?/)|(?<=FY )\d{2}(?= ?/)) ?[/–-] ?(?P<z>(?:20)?\d{2})(?![\d/]|[–-]\d|\.\d|,\d{3})"          # 2025/26: only when the second is the next year
_WEEKDAY = r"(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*,? (?:the )?)?"
_TH = r"(?:st|nd|rd|th)?"
# in this order: the longest first
PATTERNS = [
    ("day", _Y + r"(?:年|[-/.])(?P<m>\d{1,2})(?:月|[-/.])(?P<d>\d{1,2})日?(?!\d)"),
    ("day", r"(?P<mon>" + _M + r")\.? (?P<d>\d{1,2})" + _TH + r",? " + _Y4),
    ("day", _WEEKDAY + r"(?<!\d)(?P<d>\d{1,2})" + _TH + r"(?: of)?[ -]?(?P<mon>" + _M + r")\.?,?[ -]?(?:(?P<y>(?:19|20)\d{2})|['’-](?P<y2>\d{2}))(?!\d)"),
    ("day", r"(?<![\d/])(?P<d>\d{1,2})/(?P<m>\d{1,2})/" + _Y4 + r"(?!\d)"),          # the day first; a column can tell otherwise, see column()
    ("fiscal", r"(?:(?:financial )?year (?:to|ended|ending|end)|(?<![a-z])y/?e|(?:12|twelve) months to)(?: the)?(?: end of)?(?: 31(?:st)?)? Mar(?:ch)?[ -]['’]?(?P<end>(?:19|20)\d{2}|\d{2})(?!\d)"),
    ("quarter", _Y + r"年?(?P<fy>度)?[- ]?(?:第(?P<q>[1-4一二三四])(?:四半期|季度)|Q(?P<q2>[1-4])|(?P<q3>[1-4])Q|(?P<q4>[1-4])季度)"),
    ("quarter", _FY + r",? ?[- ]? ?(?:Q|Quarter )(?P<q>[1-4])(?!\d)"),
    ("quarter", r"(?:Q(?:uarter |tr )?(?P<q>[1-4])|(?P<nth>first|second|third|fourth|last|final) quarter)(?:,? |-|(?=['’]))(?:of )?(?:the )?(?:financial year |fiscal year )?" + _FY),
    ("quarter", r"(?P<fy>FY) ?(?P<y>(?:19|20)\d{2})[- ]?Q(?P<q>[1-4])"),
    ("quarter", r"(?:Q(?:uarter |tr )?(?P<q>[1-4])|(?P<nth>first|second|third|fourth|last|final) quarter)[- ](?:of )?(?P<fy>FY)? ?" + _Y4),
    ("quarter", r"(?:Q(?P<q>[1-4])[- ]?(?P<fy>FY)? ?['’]?(?P<y2>\d{2})|(?P<fy2>FY) ?(?P<y3>\d{2}) ?Q(?P<q2>[1-4]))(?!\d)"),
    ("half", _Y + r"年?(?P<fy>度)?(?P<h>上期|下期|上半期|下半期|上半年|下半年|H[12](?!\d))"),
    ("half", r"(?:H(?P<h>[12])|(?P<nth>first|second) half)(?:,? )(?:of )?(?:the )?(?:financial year )?" + _FY),
    ("half", _FY + r" ?H(?P<h>[12])(?!\d)"),
    ("half", r"(?:H(?P<h>[12])|(?P<nth>first|second) half) (?:of )?(?P<fy>FY)? ?" + _Y4),
    ("month", _Y + r"(?:年度?)(?P<m>\d{1,2})月(?:分|度)?"),
    ("month", _FY + r" (?P<mon>" + _M + r")(?![a-z])"),          # April 2025 and January 2026 of 2025/26
    ("fiscal", _FY),
    ("month", r"(?P<y>(?:19|20)\d{2})[-/.](?P<m>0?[1-9]|1[0-2])(?![\d%])"),
    ("month", r"(?<![\d/.])(?P<m>0?[1-9]|1[0-2])/" + _Y4 + r"(?!\d)"),
    ("month", r"(?P<mon>" + _M + r")\.?,?[- ](?:of )?" + _Y4 + r"(?!\d)"),
    ("month", r"(?<![a-z])(?P<mon>" + _M + r")\.?(?: ?['’]| ?-|[ ])(?P<y2>[1-4]\d)(?!\d|st|nd|rd|th|[,.]\d| ?%)"),
    ("month", r"(?P<y>(?:19|20)\d{2})[- ](?P<mon>" + _M + r")(?![a-z])"),
    ("fiscal", _Y + r"年度"),
    ("fiscal", r"(?:FY ?|fiscal (?:year )?|financial year )(?P<y>(?:19|20)\d{2})(?!\d)"),
    ("fiscal", r"(?<![a-z])FY ?(?P<y2>\d{2})(?!\d)"),
    ("year", _Y + r"年(?!間|度)"),
    ("year", r"(?<![\d.,£$€])(?P<y>(?:19|20)\d{2})(?![\d,.]\d|\d|[^\W\d_])"),
    ("dayname", _WEEKDAY + r"(?<![\d.,£$€])(?P<d>\d{1,2})" + _TH + r"(?: of)?[ -]?(?P<mon>" + _M + r")(?![a-z])"),
    ("dayname", r"(?<![a-z])(?P<mon>" + _M + r")\.?[ -](?P<d>\d{1,2})" + _TH + r"(?![\d%]|[,.]\d| ?(?:per ?cent|million|thousand))"),
    ("name", r"(?<!\d年)(?<![\d.])(?P<m>1[0-2]|0?[1-9])月(?!間)(?:分|度)?"),
    ("name", r"(?<![a-z])(?P<mon>" + _M + r")(?![a-z])"),
    ("quartername", r"(?<![a-z\d])Q(?P<q>[1-4])(?![a-z\d])"),
    ("quartername", r"第(?P<q>[1-4])(?:四半期|季度)"),
    ("quartername", r"\b(?P<nth>first|second|third|fourth|final) quarter\b"),
]
_ALL = [(g, re.compile(p, re.I)) for g, p in PATTERNS]
_CELL = [("fiscal", re.compile(r"(?P<y2>\d{2})/(?P<z>\d{2})")), ("dayname", re.compile(r"(?P<d>\d{1,2})/(?P<m>\d{1,2})")), ("quartername", re.compile(r"(?:Q|Quarter ?|Qtr ?)(?P<q>[1-4])", re.I))]          # only as a whole cell
GRAINS = {"day": 0, "dayname": 0, "week": .5, "month": 1, "name": 1, "quarter": 2, "quartername": 2, "step": 2, "half": 3, "year": 4, "fiscal": 4}
_STEP = re.compile(r"(?:(?:autumn|spring|summer|winter|michaelmas|hilary|trinity)(?: term| half[- ]term)?|(?:week|wk|period|p|term|wave|season|sprint) ?\d{1,2})(?:,? ?(?:of )?(?:FY ?)?(?:20)?\d{2}(?:[/-]\d{2,4})?)?|(?:FY ?)?20\d{2}(?:[/-]\d{2,4})?,? (?:autumn|spring|summer|winter|(?:week|wk|period|p|term) ?\d{1,2})(?: term)?", re.I)
_MONTHS3 = re.compile(rf"(?:(?P<y>\d{{4}}(?:[/-]\d{{2}})?) )?(?P<a>{_M})\.? ?(?:-|–|to) ?(?P<b>{_M})\.?(?: (?P<y2>\d{{4}}(?:[/-]\d{{2}})?))?", re.I)
_WEEK = re.compile(r"(?:w ?/ ?(?P<a>[cbe])\.?|(?:week|wk) ?(?P<b>commencing|comm\.?|beginning|starting|from|of|ending|ended|to))\s*:?\s*(?:the )?", re.I)


def norm(text) -> str:
    return unicodedata.normalize("NFKC", str(text)).strip()


def _key(grain: str, m: re.Match) -> str | None:
    g = m.groupdict()
    y = None
    if g.get("end"):
        y = int(g["end"]) - 1 + (2000 if len(g["end"]) == 2 else 0)
    elif g.get("y") or g.get("y2") or g.get("y3"):
        y = int(g.get("y") or g.get("y2") or g.get("y3"))
        y += 2000 if y < 100 else 0
    elif g.get("era"):
        y = ERAS[g["era"].upper() if g["era"].isascii() else g["era"]] + (1 if g["n"] == "元" else int(g["n"]))
    if g.get("z") and (y + 1) % 100 != int(g["z"]) % 100:          # 2025/26 is a year, 2025/12 is not
        return None
    month = MONTHS[g["mon"].lower()] if g.get("mon") else int(g["m"]) if g.get("m") else None
    fy = "FY" if g.get("fy") or g.get("fy2") or g.get("z") else ""
    if month is not None and not 1 <= month <= 12:
        return None
    if grain == "day":
        try:
            return date(y, month, int(g["d"])).isoformat()
        except ValueError:
            return None
    if grain == "dayname":
        return f"D{month:02d}-{int(g['d']):02d}" if 1 <= int(g["d"]) <= 31 else None
    if grain == "month":
        if g.get("z") or "年度" in m.group():          # January of 2025/26 is January 2026
            y += month < 4
        return f"{y}-{month:02d}"
    if grain == "name":
        return f"M{month:02d}"
    if grain in ("quarter", "quartername"):
        q = str(next(g[k] for k in ("q", "q2", "q3", "q4", "nth") if g.get(k))).lower()
        return f"{fy}{y}-Q{_K.get(q, q)}" if grain == "quarter" else f"N{_K.get(q, q)}"
    if grain == "half":
        h = (g.get("h") or g.get("nth")).lower()
        return f"{fy}{y}-H{1 if h[0] == '上' or h[-1] == '1' or h == 'first' else 2}"
    return f"FY{y}" if grain == "fiscal" else str(y)


def grain_of(key: str) -> str:
    if key[0] in "MDNWT":
        return {"M": "name", "D": "dayname", "N": "quartername", "W": "week", "T": "step"}[key[0]]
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
    return _period(re.sub(r"\s+", " ", norm(value)))


@lru_cache(20_000)
def _period(s: str | None) -> str | None:
    s = re.sub(r" ?[(](?:見込|速報|実績|月|火|水|木|金|土|日|FY\d{4}|\d{4}年?度?|令和\S*|平成\S*|p|prov(?:isional)?\.?|e|est(?:imated?)?\.?|r|revised|actuals?|Mon|Tue|Wed|Thu|Fri|Sat|Sun|[A-Z][a-z]{2} ?[-–] ?[A-Z][a-z]{2})[)]$|[*†]+$", "", s, flags=re.I).strip()
    s = re.sub(r"\s*(?:実績|見込み?|(?:[ T]|, )\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?(?: ?[ap]m)?)$", "", s, flags=re.I)
    if not s or len(s) > 36:
        return None
    if week := _WEEK.match(s):
        return _week(week, _period(s[week.end():]))
    if m := _MONTHS3.fullmatch(s):          # Apr-Jun 2025, 2025/26 Apr-Jun
        a, b, y = MONTHS[m["a"].lower()], MONTHS[m["b"].lower()], _period(m["y"] or m["y2"])
        if b - a != 2 or a % 3 != 1 or not y or grain_of(y) not in ("year", "fiscal"):
            return None
        return f"{y}-Q{(a - 4) % 12 // 3 + 1}" if y.startswith("FY") else f"{y}-Q{a // 3 + 1}"
    s = re.sub(r"(?<=[年月度])\s+|\s+(?=[年月日])", "", s)
    s = re.sub(r"(?<=年)(?:産|分|期|実績|调查|調査)$|(?<=年度)(?:分|実績|決算)$", "", s)          # 令和3年産
    if re.fullmatch(r"(?:令和|平成|R|H)(?:元|\d{1,2})", s):
        s += "年"
    if re.fullmatch(r"(?:19|20)\d{2}(?:0[1-9]|1[0-2])", s):          # 202404
        s = f"{s[:4]}-{s[4:]}"
    for grain, pattern in _ALL + _CELL:
        if (m := pattern.fullmatch(s)) and (key := _key(grain, m)):
            return key
    m = re.fullmatch(r"(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])", s)
    return day(f"{s[:4]}-{s[4:6]}-{s[6:]}") if m else day(s)


def _week(m: re.Match, key: str | None) -> str | None:
    """w/c 14 Dec -> the week from that day on, w/e 20 Dec -> the Monday before it."""
    if key is None or grain_of(key) not in ("day", "dayname"):
        return None
    ends = (m["a"] or "").lower() == "e" or (m["b"] or "").lower() in ("ending", "ended", "to")
    if grain_of(key) == "dayname":
        return f"W{'e' if ends else ''}{key}"
    return week_of(key, ends)


def week_of(key: str, ends: bool = False) -> str:
    d = date.fromisoformat(key)
    return "W" + (d - timedelta(days=d.weekday()) if ends else d).isoformat()


_SLASHED = re.compile(r"(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]* )?(\d{1,2})[/.-](\d{1,2})[/.-](\d{4}|\d{2})(?:,? \d{1,2}:\d{2}(?::\d{2})?(?: ?[ap]m)?)?", re.I)


def column(cells: list, heading: str = "", year: str | None = None, today: date | None = None) -> tuple[list[str | None], dict]:
    """The periods of a whole column (or of a row of headings), read together: what one cell leaves open, the others decide.

    04/05/2026: one 13th in the column tells which is the day. If none does, the reading that runs forward in time; otherwise the day comes
    first, as in Britain. 14 Dec: the year comes from the title (``year``: a key) and goes up after December. Dates seven days apart are weeks,
    the first (or last) days of months are months. Returns the keys and what was decided: {date_day | date_month | date_year: example}
    """
    said: dict[str, str] = {}
    known, week = [], [None] * len(cells)
    for i, c in enumerate(cells):
        if isinstance(c, (datetime, date)) or c is None:
            known.append(day(c) if c is not None else None)
            continue
        s = re.sub(r"\s+", " ", norm(c))
        if m := _WEEK.match(s):
            week[i], s = m, s[m.end():]
        known.append(m if (m := _SLASHED.fullmatch(s)) else period(s))
    slashed = [m for m in known if isinstance(m, re.Match)]
    if slashed:
        parts = [(int(m[1]), int(m[2]), int(m[3]) + (2000 if len(m[3]) == 2 else 0)) for m in slashed]
        firsts, seconds = {a for a, _b, _y in parts}, {b for _a, b, _y in parts}
        month_first = max(firsts) <= 12 and (max(seconds) > 12 or seconds == {1} and len(firsts) > 1 and len({y for _a, _b, y in parts}) > 1 or len(set(parts)) > 3 and _forward([(y, a, b) for a, b, y in parts]) and not _forward([(y, b, a) for a, b, y in parts]))
        if max(firsts) > 12 and max(seconds) > 12:          # both orders in one column: only the clear ones count
            month_first = False
        turn = iter((y, a, b) if month_first else (y, b, a) for a, b, y in parts)
        known = [_safe(*next(turn)) if isinstance(k, re.Match) else k for k in known]
        said["date_month" if month_first else "date_day"] = slashed[0].group()
    ends = bool(re.search(r"\bw ?/ ?e\b|(?:week|wk)s? ?(?:ending|ended|end\b|to\b)", heading, re.I))
    if any(k and k[0] == "D" for k in known):
        said["date_year"] = next(values for values, k in zip(map(str, cells), known) if k and k[0] == "D")
        known = _years(known, year, today or date.today())
    if not any(known):          # Autumn 2024, Week 12, P3 2025/26: no dates, but an order
        texts = [re.sub(r"\s+", " ", norm(c)) if c is not None else None for c in cells]
        order = list(dict.fromkeys(t for t in texts if t and _STEP.fullmatch(t)))
        if len(order) >= 3:
            return [f"T{order.index(t):03d}{t}" if t in order else None for t in texts], said
    done = [k for k in known if k]
    days = sorted({k for k in done if len(k) == 10 and k[0] != "W"})
    if len(days) != len(set(done)) or not days:
        return known, said
    dates = [date.fromisoformat(k) for k in days]
    if any(week) or re.search(r"\bw ?/ ?[cbe]\b|\b(?:week|wk)s?\b", heading, re.I) or len(days) >= 5 and len({d.weekday() for d in dates}) == 1 and (dates[-1] - dates[0]).days < 9 * len(dates):
        return [k and week_of(k, ends or bool(w := week[i]) and _week(w, k) != f"W{k}") for i, k in enumerate(known)], said
    if len(days) >= 3 and {(d.month, d.day) for d in dates} == {(3, 31)}:          # year ended 31/03/2026
        return [k and f"FY{int(k[:4]) - 1}" for k in known], said
    if len(days) >= 2 and len({(d.month, d.day) for d in dates}) == 1:          # year ended 30/09/2026
        return [k and k[:4] for k in known], said
    if len(days) >= 2 and len({k[:7] for k in days}) == len(days) and (all(d.day == 1 for d in dates) or all((d + timedelta(days=1)).day == 1 for d in dates)):
        at = [d.year * 12 + d.month - 1 for d in dates]
        if len(at) >= 3 and {b - a for a, b in zip(at, at[1:])} == {3}:          # quarter ending 30/06/2026, or beginning 01/04/2026
            late = dates[0].day > 1
            return [k and f"{k[:4]}-Q{(int(k[5:7]) + 2) // 3}" for k in known] if (at[0] % 3 == (2 if late else 0)) else [k and k[:7] for k in known], said
        return [k and k[:7] for k in known], said
    return known, said


def _forward(days: list[tuple]) -> bool:
    once = list(dict.fromkeys(days))
    return once == sorted(once) or once == sorted(once, reverse=True)


def _safe(y: int, m: int, d: int) -> str | None:
    try:
        return date(y, m, d).isoformat()
    except ValueError:
        return None


def _years(keys: list, year: str | None, today: date) -> list[str | None]:
    """D12-28, D01-04 -> 2026-12-28, 2027-01-04"""
    order = list(dict.fromkeys(k for k in keys if k and k[0] == "D"))
    at, step = {}, 0
    down = sum(a > b for a, b in zip(order, order[1:])) > len(order) / 2          # the newest first
    for a, b in zip([order[0], *order], order):
        step += (int(a[1:3]) - int(b[1:3]) > 6) - (int(b[1:3]) - int(a[1:3]) > 6) if not down else -((int(b[1:3]) - int(a[1:3])) > 6)
        at[b] = step
    if year:
        first = min(order, key=lambda k: (at[k], k))
        base = int(year.removeprefix("FY")[:4]) + (year.startswith("FY") and int(first[1:3]) < 4) - at[first]
    else:          # nobody wrote a year: the latest that is not in the future
        last = max(order, key=lambda k: (at[k], k))
        base = today.year - at[last] - (last[1:] > today.isoformat()[5:])
    return [_safe(base + at[k], int(k[1:3]), int(k[4:])) if k and k[0] == "D" else k for k in keys]


def within(year: str, part) -> str | None:
    """FY2025 and M01 (or 1) -> 2026-01, 2025 and N3 -> 2025-Q3: a year and a month (or quarter) that stand in two columns, or in a column and a heading"""
    if isinstance(part, str) and part[0] == "N":
        return f"{year[:6] if year.startswith('FY') else year[:4]}-Q{part[1:]}"
    m = int(part[1:]) if isinstance(part, str) and part[0] == "M" else part
    if not isinstance(m, (int, float)) or not 1 <= m <= 12:
        return None
    return f"{int(year[2:]) + (m < 4)}-{int(m):02d}" if year.startswith("FY") else f"{year[:4]}-{int(m):02d}"


def mentions(text: str) -> list[tuple[int, int, str]]:
    """(start, end, key) of every period in a sentence; ``text`` is NFKC already."""
    out, taken = [], [False] * (len(text) + 1)
    for grain, pattern in _ALL:
        for m in pattern.finditer(text):
            if any(taken[m.start():m.end()]):
                continue
            if grain == "name" and m.group().lower() in ("may", "mar", "march") and not m.group()[0].isupper():
                continue
            if grain in ("day", "dayname") and not m["mon" if "mon" in m.groupdict() else "m"][0].isdigit() and m["mon"].lower() == "may" and not m["mon"][0].isupper():
                continue
            if key := _key(grain, m):
                a, b = m.span()
                if (week := next((w for w in _WEEK.finditer(text, max(0, a - 24), a) if w.end() == a), None)) and grain in ("day", "dayname"):
                    a, key = week.start(), _week(week, key)
                out.append((a, b, key))
                taken[a:b] = [True] * (b - a)
    return sorted(out)


def start(key: str) -> date | None:
    """The first day of a period; None for a month without a year."""
    if key[0] in "MDNT" or key[:2] in ("WD", "We"):
        return None
    if key[0] == "W":
        return date.fromisoformat(key[1:])
    fy, k = key.startswith("FY"), key.removeprefix("FY")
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
    grain = grain_of(key)
    if grain in ("day", "week"):
        return s + timedelta(days=1 if grain == "day" else 7)
    y, m = divmod(s.year * 12 + s.month - 1 + {"month": 1, "quarter": 3, "half": 6, "year": 12, "fiscal": 12}[grain], 12)
    return date(y, m + 1, 1)


def label(key: str, words, short: bool = False) -> str:
    """``words(name, **params)`` gives the texts of the language."""
    grain, fy, k = grain_of(key), key.startswith("FY"), key.removeprefix("FY").removeprefix("W")
    if grain == "name":
        return words("time.name", m=int(key[1:]), mon=words("time.months").split(",")[int(key[1:]) - 1])
    if grain == "step":
        return key[4:]
    if grain == "quartername":
        return words("time.quarter.name", n=key[1:])
    y = int(k[:4])
    m = int(k[5:7]) if grain in ("month", "day", "week") else 0
    mon = words("time.months").split(",")[m - 1] if m else ""
    n = k[-1] if grain in ("quarter", "half") else ""
    months = words("time.months").split(",")
    first = (int(n) - 1) * 3 + (3 if fy else 0) if grain == "quarter" else 0
    d = int(k[8:]) if grain in ("day", "week") else ""
    return words(f"time.{grain}{'.fy' if fy and n else ''}{'.short' if short else ''}", y=y, yy=f"{y % 100:02d}", next=f"{(y + 1) % 100:02d}", m=m, mon=mon, mmm=mon[:3], n=n, d=d, first=months[first % 12], last=months[(first + 2) % 12], fff=months[first % 12][:3], lll=months[(first + 2) % 12][:3])
