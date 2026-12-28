"""every Friday at 5pm / on the last working day of the month at half past four / 「毎週月曜の8時半に」 / 每月最后一天18点 -> a time.
By rules, not by the model: a wrong hour would go unnoticed for weeks."""
from __future__ import annotations

import re
import unicodedata

_EN = ("sun", "mon", "tue", "wed", "thu", "fri", "sat")
_DAY = r"(?:(?:sun|mon|tues|wednes|thurs|fri|satur)days?|(?:sun|mon|tues?|weds?|thur?s?|fri|sat)\b)"
_DAYS = rf"{_DAY}(?:\s*(?:,\s*and|,|and|&|/|\+|or)\s*(?:on\s+)?{_DAY})*"
_COUNT = {w: n for n, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)}
_WORDS = {"quarter": 15, "twenty": 20, "twenty-five": 25, "twenty five": 25} | _COUNT
_ORDER = {w: n for n, w in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth".split(), 1)}
_NTH = rf"(?:(?P<nth>\d{{1,2}})(?:st|nd|rd|th)|(?P<word>{'|'.join(_ORDER)}))"
_H = rf"(?:\d{{1,2}}|{'|'.join(_COUNT)})"
_AP = r"(?:\s*(?P<ap>[ap]\.?\s?m\b\.?))?"
_NOUN = r"(?!\s*(?:st|nd|rd|th|files?|rows?|lines?|branches|items?|copies|least|most|percent|days?|weeks?|months?|years?|hours|mb|kb|gb)\b|\s*%|[\d/-]|[.,:]\d)"          # "at 3 branches" is no time
_TIME = re.compile(rf"""(?ix)
    (?P<half>(?:\bat\s+)?\bhalf\s+(?:past\s+)?(?P<hh>{_H})\b) {_AP.replace('ap>', 'ap1>')}
  | (?:\bat\s+)?\b(?P<min>\d{{1,2}}|{'|'.join(sorted(_WORDS, key=len, reverse=True))})(?:\s+minutes)?\s+(?P<way>past|to|before|after)\s+(?P<mh>{_H})\b(?!\s*(?:files?|rows?|days?|weeks?|months?)) {_AP.replace('ap>', 'ap2>')}
  | (?<![\d.,£$€/-])(?P<h>\d{{1,2}}):(?P<m>\d{{2}})(?!\d|:) {_AP.replace('ap>', 'ap3>')}
  | (?<![\d.,£$€/-])(?P<dh>\d{{1,2}})\.(?P<dm>[0-5]\d)(?![\d%]) (?P<ap4>\s*[ap]\.?\s?m\b\.?)
  | \b(?:at|by|around|about|(?:morning|afternoon|evening|night|day)s?)\s+(?P<eh>\d{{1,2}})\.(?P<em>[0-5]\d)(?![\d%])
  | (?<![\w.,£$€/-])(?P<bare>{_H})(?P<ap5>\s*[ap]\.?\s?m\b\.?)
  | \b(?P<oh>{_H})\s*o['’]?\s?clock\b {_AP.replace('ap>', 'ap6>')}
  | \b(?:at|by)\s+(?P<mil>[01]\d[0-5]\d|2[0-3][0-5]\d)\b(?!\s*(?:files?|rows?))
  | (?<![\d.,£$€/-])(?P<mil2>[01]\d[0-5]\d|2[0-3][0-5]\d)\s*(?:hrs|hours|h)\b
  | \bat\s+(?P<ah>{_H})\b{_NOUN}
  | (?P<noon>\bnoon\b|\bmidday\b) | (?P<night>\bmidnight\b)""")
_NEXT = re.compile(rf"(?ix) \s*(?:,\s*and|,|and|&|/|then)\s*(?:again\s+)?(?:at\s+)? (?: (?P<h>\d{{1,2}}):(?P<m>\d{{2}}) | (?P<b>{_H})(?:\.(?P<dm>[0-5]\d))? | (?P<noon>noon|midday) )(?:\s*(?P<ap>[ap]\.?\s?m\b\.?))?{_NOUN}(?!\s+(?!in\s|at\s|on\s|every|each|daily|and\b|please|sharp)[a-z])")          # "at 9 and 4", but not "at 9 and 4 copies"


def _hour(h: int, minute: int, hint: str, written: str = "") -> str | None:
    """Without am or pm, 1 to 6 are hours of the afternoon: nobody in an office means five in the morning by "at five"."""
    late, early = bool(re.search(r"(?i)p\.?\s?m|afternoon|evening|night", hint)), bool(re.search(r"(?i)a\.?\s?m\b|morning", hint))
    if h < 12 and (late or not early and 1 <= h <= 6 and not written.startswith("0")):
        h += 12
    elif h == 12 and early:
        h = 0
    return f"{h:02d}:{minute:02d}" if h < 24 and minute < 60 else None


def _n(text: str) -> int:
    return int(text) if text.isdigit() else _WORDS[text.lower()]


def times_en(text: str) -> list[tuple[int, int, list[str]]]:
    """Every time that is written in English, with its place; "at 9 and 4" is one place with two times."""
    out = []
    for m in _TIME.finditer(text):
        if out and m.start() < out[-1][1]:
            continue
        g = m.groupdict()
        after = re.match(r"(?i)\s*(?:in the|at)?\s*(morning|afternoon|evening|night)", text[m.end():])
        around = re.search(r"(?i)\b(morning|afternoon|evening|night)s?\b(?:(?!\band\b)[^.;\n]){0,14}$", text[:m.start()])          # "in the morning and again at quarter to two": the second time has no part of the day
        hint = next((v for k, v in g.items() if k.startswith("ap") and v), "") or (after[1] if after else around[1] if around else "")
        if g["half"]:
            t = _hour(_n(g["hh"]), 30, hint)
        elif g["min"]:
            h, part = _n(g["mh"]), _n(g["min"])
            h, part = (h, part) if g["way"].lower() in ("past", "after") else ((h - 1) or 12, 60 - part)
            t = _hour(h, part, hint) if h != 12 or hint else f"12:{part:02d}"
        elif g["noon"] or g["night"]:
            t = "12:00" if g["noon"] else "00:00"
        elif g["mil"] or g["mil2"]:
            t = f"{(g['mil'] or g['mil2'])[:2]}:{(g['mil'] or g['mil2'])[2:]}"
        else:
            h = next(g[k] for k in ("h", "dh", "eh", "bare", "oh", "ah") if g[k])
            t = _hour(_n(h), int(g["m"] or g["dm"] or g["em"] or 0), hint, h)
        if not t:
            continue
        found, end = [t], m.end()
        while more := _NEXT.match(text, end):
            t = "12:00" if more["noon"] else _hour(_n(more["h"] or more["b"]), int(more["m"] or more["dm"] or 0), more["ap"] or "", more["h"] or more["b"])
            if not t:
                break
            found, end = [*found, t], more.end()
        if out and _AND.fullmatch(text[out[-1][1]:m.start()]):          # half past nine and half past three
            out[-1] = (out[-1][0], end, [*out[-1][2], *(t for t in found if t not in out[-1][2])])
        else:
            out.append((m.start(), end, found))
    return out


_AND = re.compile(r"(?i)\s*(?:(?:in the (?:morning|afternoon|evening)|at night)\s*)?,?\s*(?:and|&|plus|then)\s*(?:(?:then|again|once more|also)\s+)*(?:at\s*)?")


def bare(text: str) -> str:
    """The same with blanks for what stands in quotes: a text file that says "Count the rolls every Friday" sets no time."""
    out = re.sub(r"[“\"]([^“”\"\n]{2,300})[”\"]", lambda m: m[0][0] + " " * len(m[1]) + m[0][-1], text)
    return out if re.search(r"\w{3}", out) else text


def _of(text: str) -> list[int]:
    """Mondays, Wednesday and Fri -> [1, 3, 5]"""
    return sorted({_EN.index(d[:3].lower()) for d in re.findall(_DAY, text, re.I)})


def _span(a: str, b: str) -> dict:
    first, last = _of(a)[0], _of(b)[0]
    days = [(first + i) % 7 for i in range((last - first) % 7 + 1)]
    return {"every": "weekday"} if days == [1, 2, 3, 4, 5] else {"every": "week", "days": sorted(days)}


def _monthly(m: re.Match) -> dict | None:
    day = int(m["nth"]) if m["nth"] else _ORDER[m["word"].lower()]
    return {"every": "month", "day": day} if 1 <= day <= 31 else None


def _days_of_month(text: str) -> dict | None:
    """the 10th and the 25th -> 10, 25; the first and the last day -> 1 and 32, which stands for the last"""
    days = sorted({32 if m["last"] else int(m["nth"]) if m["nth"] else _ORDER[m["word"].lower()] for m in re.finditer(rf"(?i)\b(?:{_NTH}|(?P<last>last))\b", text)})
    return {"every": "month", "day": days[0], "also": days[1:]} if len(days) > 1 and 1 <= days[0] and days[-1] <= 32 else None


_MONTH = r"(?:the|every|each|a)\s+month\b"
_THING = r"(?!\s+(?:\w+\s+)?(?:files?|reports?|sheets?|tables?|logs?|sales|folders?|totals?|figures?|summary|summaries|list|backups?|cop(?:y|ies)|takings|notes)\b)"          # "the daily reports" are things, not a time
_ALONE = r"(?<!\bfor )(?<!\bper )(?<!\bof )(?<!\bfrom )(?<!\bby )(?<!\binto )(?<!\bin )"          # "a file for every month" is no time either
_NTHS = rf"(?:{re.sub(r'[?]P<[a-z]+>', '?:', _NTH)}|last)(?:\s+day)?(?:\s*(?:,|and|&)+\s*(?:on\s+)?(?:the\s+)?(?:{re.sub(r'[?]P<[a-z]+>', '?:', _NTH)}|last))+"          # 10th and the 25th
PLANS_EN = [(re.compile(p, re.I), make) for p, make in (
    (rf"\b{_NTHS}(?:\s+days?)?(?:\s+(?:of|in))?\s+{_MONTH}|\b(?:(?:every|each|once a|twice a)\s+month|monthly)\b[^.;\n]{{0,14}}?\s(?:on\s+)?the\s+{_NTHS}\b(?!\s+(?:week|{_DAY}))", lambda m: _days_of_month(re.sub(r"(?i)^(?:(?:every|each|once a|twice a)\s+month|monthly)", "", m[0]))),
    (rf"\b(?:last|final)\s+(?:working|business|week)\s?-?day\s+(?:of|in)\s+{_MONTH}|\b(?:every|each) month(?:,)? on (?:the|its) last (?:working|business|week)\s?-?day", lambda m: {"every": "month_work"}),
    (rf"\b(?:last|final)\s+day\s+(?:of|in)\s+{_MONTH}|\b(?:every|each)\s+month[- ]end\b|\bat\s+(?:the\s+)?(?:month[- ]end|end\s+of\s+{_MONTH})|\bend\s+of\s+(?:every|each)\s+month|\b(?:every|each) month(?:,)? on (?:the|its) last day", lambda m: {"every": "month_end"}),
    (rf"\b{_NTH}(?:\s+day)?(?:\s+of)?\s+{_MONTH}", _monthly),
    (rf"\b(?:(?:every|each|once a)\s+month|monthly)\b[^.;\n]{{0,14}}?\s(?:on\s+)?the\s+{_NTH}\b(?!\s+(?:week|{_DAY}))", _monthly),
    (rf"\bon\s+the\s+{_NTH}\b(?=,?\s+(?:at|@)\s)", _monthly),
    (rf"\b(?:start|beginning)\s+of\s+{_MONTH}", lambda m: {"every": "month", "day": 1}),
    (rf"\b({_DAY})\s*(?:to|until|till|through|thru|-|–)\s*({_DAY})", lambda m: _span(m[1], m[2]) if not re.search(r"(?i)^(?:sun|mon|tue|wed|thu|fri|sat)", m[0]) or re.search(r"(?i)(?:every|each|days\b|mon|at\b)", m[0]) else None),
    (_ALONE + r"(?<!\bfor every )(?<!\bfor each )(?<!\bper )(?:\b(?:every |each |on )?(?:weekdays?|(?:working|business) days?)\b(?<!\bday)|\b(?:every|each) (?:weekday|working day|business day)\b|\bon (?:weekdays|working days)\b)", lambda m: {"every": "weekday"}),
    (r"\b(?:every |each |at |on )(?:the )?weekends?\b", lambda m: {"every": "week", "days": [0, 6]}),
    (rf"{_ALONE}\b(?:every|each)\s+({_DAYS})", lambda m: {"every": "week", "days": _of(m[1])}),
    (rf"\b(?:weekly|once a week|(?:every|each) week)\b,?\s*(?:on\s+)?(?:a\s+)?({_DAYS})", lambda m: {"every": "week", "days": _of(m[1])}),
    (rf"\bon\s+(?:a\s+)?({_DAYS})", lambda m: {"every": "week", "days": _of(m[1])} if re.search(r"(?i)days\b|^on\s+a\s", m[0]) else None),
    (rf"\b({_DAYS})\s+(?:mornings|afternoons|evenings|nights)\b|\b({_DAYS})[^.;\n]{{0,24}}?\b(?:every week|weekly)\b|(?<!last )(?<!from )(?<!since )\b({_DAYS})\s*,?\s+(?:at|@)\s+(?={_H})", lambda m: {"every": "week", "days": _of(m[1] or m[2] or m[3])} if not m[3] or re.search(r"(?i)days\b|,|\band\b", m[3]) else None),
    (rf"(?:^|(?<=[.;,\n])|(?<=\bme ))\s*(?:first thing\s+)?((?:mon|tues|wednes|thurs|fri|satur|sun)days\b(?:\s*(?:,|and|&)+\s*{_DAY})*)", lambda m: {"every": "week", "days": _of(m[1])}),
    (rf"{_ALONE}\b(?:every|each)(?:\s+single)?\s+(?:day|morning|afternoon|evening|night)\b(?!\s+of the month)|\b(?:nightly|once a day|(?:twice|three times|four times) (?:a|each|every) day)\b|\bdaily\b{_THING}(?!\w)", lambda m: {"every": "day"}),
    (rf"{_ALONE}\b(?:(?:every|each)\s+month|once a month|monthly)\b{_THING}(?=\s*(?:[.,;!?\n]|$|at\b|please|when\b))|(?:^|(?<=[.;,\n]))\s*(?:(?:every|each)\s+month|once a month|monthly)\b{_THING}", lambda m: {"every": "month", "day": 1}),
)]
# what one line of a plan cannot say: named, never bent into something near it
_BEYOND = re.compile(rf"""(?ix)
    \b(?:every|each)\s+(?:other|second|third|two|three|four|six|[2-9])\s+(?:days?|weeks?|months?|{_DAY}|weekdays?|working\ days?)(?:\s+(?:morning|afternoon|evening|night)s?\b)?
  | \b(?:on\s+)?alternate\s+(?:weeks?|days?|{_DAY}) | \b(?:once\s+a\s+|every\s+|each\s+)?fortnight(?:ly)?\b | \bbi-?weekly\b | \bonce\s+(?:every|in)\s+two\s+weeks
  | \b(?:every|each|once\s+a|once\s+per)\s+quarter\b(?:[ -]hour\b)?(?!\s+(?:past|to|of\ an)) | \bquarterly\b{_THING}
  | \b(?:the\s+)?(?:first|second|third|fourth|last)\s+(?:{_DAY})\s+(?:of|in)\s+{_MONTH} | \b(?:the\s+)?(?:first|second|third)\s+(?:working|business)\s+day\s+(?:of|in)\s+{_MONTH} | \bin\s+the\s+last\s+week\s+of\s+{_MONTH}
  | \b(?:every|each)\s+(?:half\s+(?:an\s+)?|quarter\s+of\s+an\s+)?hour\b | \bevery\s+\w+\s+(?:hours|minutes)\b | \bhourly\b | \b(?:every|each|once\s+a)\s+year\b | \b(?:yearly|annually)\b
  | \b(?:whenever|as\s+soon\s+as|each\s+time|every\s+time|the\s+moment)\s+[^.,;\n]{{3,60}}\b(?:arrives?|comes?\s+in|is\s+added|appears?|lands?|turns\s+up|gets?\s+(?:here|in))\b
  | 隔週\w{{0,3}} | 隔日 | 一日おき | 隔周\w{{0,2}} | 每隔\w{{1,4}} | 每两周""")


def beyond(text: str) -> list[str]:
    """Rhythms that this program has no plan for: every other Friday, once a quarter, whenever a file arrives."""
    text = bare(unicodedata.normalize("NFKC", text))
    return list(dict.fromkeys(m[0].strip() for m in _BEYOND.finditer(text)))


_HAND = re.compile(r"(?i)by hand only|only when i (?:press|start|run|ask)|run it myself|manually|when i press|手で動か|手動で|自分で押|ボタンを押したとき|必要なとき(?:に|だけ)|手动(?:运行|执行|启动)|我自己(?:点|按|运行)")


def _english(text: str) -> dict | None:
    text, found = bare(text), []
    for pattern, make in PLANS_EN:
        for m in pattern.finditer(text):
            if got := make(m):
                found.append((m.start(), m.end(), got))
                break
    if not found:
        return None
    found.sort(key=lambda f: (f[2]["every"] == "day" or f[2]["every"] == "month" and "nth" not in f[2] and f[2]["day"] == 1 and not re.search(r"(?i)1st|first|start|beginning", text[f[0]:f[1]]), f[0]))
    start, end, got = found[0]
    if got["every"] == "week":          # "every Monday at 7.30 and every Thursday at 7.30"
        got = got | {"days": sorted({d for m in re.finditer(rf"(?i){_ALONE}\b(?:every|each)\s+({_DAYS})", text) for d in _of(m[1])} | set(got["days"]))}
    times = times_en(text)
    near = min(times, key=lambda t: max(0, t[0] - end, start - t[1]), default=None)          # the time that stands closest to the day
    if near:
        return got | {"time": near[2][0], "more": near[2][1:], "said": True}
    about = text[start:end + 24]
    return got | {"time": "18:00" if re.search(r"(?i)evening|night", about) else "17:00" if re.search(r"(?i)(?:end|close) of (?:the |each |every )?(?:day|business|play)", text) else "14:00" if re.search(r"(?i)afternoon", about) else "09:00", "more": [], "said": False}


# ---------------------------------------------------------------- Japanese and Chinese
_KANJI = {c: n for n, c in enumerate("〇一二三四五六七八九")} | {"两": 2}
_JA, _ZH = "日月火水木金土", "日一二三四五六"
_LATE = re.compile(r"(?i)夕方?|午後|夜|晩|下午|晚上?|傍晚|p\.?m")
_EARLY = re.compile(r"(?i)a\.?m|朝|午前|早上|上午|早晨|凌晨|深夜|未明")


def _number(text: str) -> int:
    if text.isdigit():
        return int(text)
    tens, ten, ones = text.partition("十")
    return (_KANJI.get(tens, 1) * 10 if ten else 0) + (_KANJI.get(ones or (tens if not ten else ""), 0))


_CLOCK = re.compile(r"""(?ix)
    (?P<part>朝|午前|夕方?|午後|夜|晩|昼|早上|上午|早晨|下午|晚上?|傍晚|中午|凌晨|深夜)?の?\s*
    (?: (?P<h>\d{1,2}|[一二三四五六七八九两]?十?[一二三四五六七八九两]|十) \s* (?:時(?!間)|点|點) (?:\s*(?P<half>半)|\s*(?P<m>\d{1,2})\s*分?|(?P<quarter>一刻))?
      | (?P<h2>\d{1,2}) : (?P<m2>\d{2}) \s* (?P<ap>[ap]\.?m\b\.?)?
      | (?<![\w.]) (?P<h3>\d{1,2}) \s* (?P<ap3>[ap]\.?m\b\.?)
      | (?P<noon>正午) )""")


def clock_in(text: str) -> str | None:
    m = _CLOCK.search(text)
    if not m:
        return None
    if m["noon"]:
        return "12:00"
    h = _number(next(x for x in (m["h"], m["h2"], m["h3"]) if x))
    minute = 30 if m["half"] else 15 if m["quarter"] else int(m["m"] or m["m2"] or 0)
    hint = " ".join(x for x in (m["part"], m["ap"], m["ap3"]) if x)
    if _LATE.search(hint) and h < 12 or m["part"] == "中午" and h < 6:
        h += 12
    if _EARLY.search(hint) and h == 12:
        h = 0
    return f"{h:02d}:{minute:02d}" if h < 24 and minute < 60 else None


def _days(text: str, letters: str) -> list[int]:
    return sorted({letters.index(c) if c in letters else 0 for c in text if c in letters or c == "天"})


_MANY = r"(?:曜日?)?(?:\s*(?:[・、,と/]|および)\s*[日月火水木金土](?=曜|[・、,と/の]|に|\s|$)(?:曜日?)?)*"
_PLANS = [(re.compile(p), make) for p, make in (
    (rf"毎週\s*の?([日月火水木金土]{_MANY})", lambda m: {"every": "week", "days": _days(re.sub("曜日?", "", m[1]), _JA)}),
    (r"(?<![0-9年月])([月火水木金土日]曜日?(?:\s*[・、,と]\s*[日月火水木金土]曜日?)*)(?:ごとに|の(?=[朝夕夜午昼\d])|は?毎週)", lambda m: {"every": "week", "days": _days(re.sub("曜日?", "", m[1]), _JA)}),
    (r"每(?:个|逢)?(?:周|星期|礼拜)\s*([一二三四五六日天](?:\s*(?:[、,和/到]|以及)?\s*(?:周|星期)?[一二三四五六日天])*)", lambda m: {"every": "weekday"} if re.fullmatch(r"一\s*到\s*(?:周|星期)?五", m[1]) else {"every": "week", "days": _days(m[1], _ZH)}),
    (r"平日|月曜?(?:日)?(?:から|\s*[~〜～-]\s*)金曜?(?:日)?|工作日|周一至周五|周一到周五", lambda m: {"every": "weekday"}),
    (r"毎月末|毎月の?末日|月末(?=の?\s*(?:[朝夕夜午昼]|\d|に|ごと|、))|毎月(?:の)?(?:最終日|最後の日|月末)|每(?:个)?月(?:的)?(?:最后一天|月底|月末|底)|月底(?=\s*[早上下午晚]|\s*\d)", lambda m: {"every": "month_end"}),
    (r"毎月(?:の)?\s*(\d{1,2})\s*日|每(?:个)?月(?:的)?\s*(\d{1,2})\s*[日号號]", lambda m: {"every": "month", "day": int(m[1] or m[2])} if 1 <= int(m[1] or m[2]) <= 31 else None),
    (r"毎日|毎朝|毎晩|毎夕|日次で|每天|每日|每晚|每早|天天", lambda m: {"every": "day"}))]


def when(text: str) -> dict | None:
    """The form that ``cron.build`` takes, {"every": "none"} for "only when I press it", or None: nothing was said about it."""
    text = unicodedata.normalize("NFKC", text)
    if beyond(text):
        return None          # left to the person
    if not re.search(r"[\u3040-\u9fff]", text):
        return _english(text) or ({"every": "none"} if _HAND.search(text) else None)
    found = [(m.start(), m.end(), got) for pattern, make in _PLANS if (m := pattern.search(text)) and (got := make(m))]
    if not found:
        return _english(text) or ({"every": "none"} if _HAND.search(text) else None)
    found.sort(key=lambda f: (f[2]["every"] == "day", f[0]))
    start, end, got = found[0]
    time = clock_in(text[end:end + 26]) or clock_in(text[max(0, start - 24):start]) or clock_in(text)
    return got | {"time": time or ("18:00" if re.search(r"毎晩|毎夕|每晚", text[max(0, start - 1):end]) else "09:00"), "said": bool(time)}
