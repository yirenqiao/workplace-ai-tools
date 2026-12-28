"""Do two English questions ask for exactly the same thing? Plain rules, no AI.

"How much may a hotel cost in London?" and "What's the London hotel limit?" are one question; with Leeds, with "before", with "not"
or with "who" it is another one. read() takes a question apart, compare() wants every part to agree and says no when in doubt:

times       "last month" becomes a month of the calendar, seen from the day of the question
numbers     with their units, with "over", "up to", "before", and with the words that stand beside them
asked       what kind of answer is wanted (how much, who, when, how ...), and whether it is about may or must
words       the rest, each word under one name for all its forms and synonyms (english_words.py)
order       who does what to whom, from where to where
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta

from ai_core.words_en import MONTH, month, number_words, stem

from .english_words import COMPANY, EXTRA, GROUPS, LEAD, LIGHT, MEASURE, MODIFIERS, OPPOSITES, PERSONS, SAME, STOP, TAIL, UNSAID, VALUE

_SHORT = {"cant": "can not", "wont": "will not", "dont": "do not", "doesnt": "does not", "didnt": "did not", "isnt": "is not", "arent": "are not", "wasnt": "was not", "havent": "have not", "hasnt": "has not", "shouldnt": "should not", "mustnt": "must not",
          "neednt": "need not", "whats": "what is", "wheres": "where is", "whos": "who is", "hows": "how is", "whens": "when is", "theres": "there is", "thats": "that is", "im": "i am", "ive": "i have", "u": "you"}
_QUOTE = re.compile(r"\"([^\"]+)\"|(?<!\w)'([^']+)'(?!\w)")
_BRITISH = re.compile(r"(?<=[a-z]{3})iz(?=(?:e|es|ed|ing|ation|ations)$)")


def _expand(text: str) -> tuple[str, set[str]]:
    """One way of writing: no short forms, plain quotation marks and dashes. Capital letters stay, they tell names from words. Also returns who owns something."""
    text = re.sub(r"[\x00-\x1f#]", " ", re.sub(r"(?<=\w)#", " sharp", unicodedata.normalize("NFKC", text)))          # "#" and the control characters mark places below
    text = re.sub(r"[‘’´`]", "'", re.sub(r"[“”„«»]", '"', re.sub(r"[‐-―]", "-", text)))
    text = re.sub(r"\s*(?:->|=>|→)\s*", " to ", text)
    text = re.sub(r"\bcan't\b|\bcannot\b", "can not", re.sub(r"\bwon't\b", "will not", re.sub(r"\bCan't\b|\bCannot\b", "Can not", text)))
    text = re.sub(r"(?<=\w)n't\b", " not", text)
    text = re.sub(r"\b(I|i)'m\b", r"\1 am", re.sub(r"\b(it|that|there|he|she|what|where|who|how|when|let|why)'s\b", r"\1 is", text, flags=re.I))
    text = re.sub(r"\b(i|you|we|they|it|he|she|who)'(?:d|ll|ve|re)\b", lambda m: m[1] + {"d": " would", "l": " will", "v": " have", "r": " are"}[m.group().split("'")[1][0]], text, flags=re.I)
    text = re.sub(r"\b(?:" + "|".join(_SHORT) + r")\b", lambda m: _SHORT[m.group()], text)
    if re.search(r"[a-z]{2}", text):          # not when everything is in capital letters
        text = re.sub(r"\bU\.?S\.?A?\b\.?(?=\W|$)", "Usa", re.sub(r"\bIT\b", "ITdepartment", text))
    text = re.sub(r"\bw/ ?(?=\w)", "with ", text)
    text = re.sub(r"\b([A-Z]{2,})s\b", r"\1", text)          # CVs
    text = re.sub(r"(?<=[\w)] )([A-HJ-Z])\b(?!')", r"Letter\1", text)          # "column A" is no article
    text = re.sub(r"\b(?:someone|somebody|anyone)'s\b", "other person", text)
    owners = {m.lower() for m in re.findall(r"(\w+)'s\b|(?<=\w)(?<=s)'(?=\s)", text) if m} | {m.lower() for m in re.findall(r"(\w+s)'(?=\s)", text)}
    return re.sub(r"\s+", " ", re.sub(r"(?<=\w)'s?\b(?!\w)|(?<=s)'(?=\s|$)", "", text)).strip(), owners


def _strip(text: str) -> str:
    """Without greetings and "could you tell me": they ask for nothing."""
    while True:
        short = TAIL.sub("", LEAD.sub("", text))
        if not short or short == text:
            return text
        text = short


# ---------------------------------------------------------------- times
_DAY = "monday tuesday wednesday thursday friday saturday sunday".split()
_WEEKDAY = r"(?i:(mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?|sun)(?:day)?)"
_SEASON = {"christmas": 12, "easter": 4, "new year": 1, "summer": 7, "winter": 12, "autumn": 10, "spring": 4}
_REL = {"this": 0, "last": -1, "previous": -1, "past": -1, "next": 1, "coming": 1, "following": 1}
_NOW = re.compile(r"\b(?:right now|now(?:adays)?|currently|current|at the moment|at present|presently|these days|so far|to date|up to now|as of (?:today|now)|latest|newest|most recent|recent(?:ly)?|today|left|remaining|outstanding|overdue|in stock|still)\b", re.I)


def _months(y: int, m: int) -> str:
    y, m = y + (m - 1) // 12, (m - 1) % 12 + 1
    return f"{y}-{m:02d}"


def _times(text: str, today: date, fiscal: int) -> tuple[list[str], str]:
    """Every date in the text becomes one entry, with the word before it: "until 2026-12-14". A month without a year is the one nearest to the question."""
    found: list[str] = []
    year = r"(?:19|20)\d\d"
    fy = today.year if today.month >= fiscal else today.year - 1
    monday, quarter = today - timedelta(today.weekday()), (today.month - fiscal) % 12 // 3 + 1
    alone = re.findall(rf"\b{year}\b", text)

    def near(m: int) -> str:          # a year that stands alone somewhere else belongs to it: "revenue in Q1 for 2025"
        if len(alone) == 1:
            return alone[0]
        return str(today.year if m <= today.month + 6 else today.year - 1)

    def put(value: str) -> str:
        found.append(value)
        return f" \x01{len(found) - 1}\x01 "

    def full(m) -> str:
        d = m.groupdict()
        try:
            mm = month(d["m"]) if not d["m"].isdigit() else int(d["m"])
            y = d.get("y") or near(mm)
            return put(date(int(y) + (2000 if len(y) == 2 else 0), mm, int(d["d"])).isoformat())
        except ValueError:
            return m.group()

    def rel(m) -> str:
        step, unit = _REL[m[1].lower()], m[2].lower()
        if unit == "month":
            return put(_months(today.year, today.month + step))
        if unit in ("week", "weekend"):
            return put(f"{unit} {monday + timedelta(7 * step)}")
        if unit == "quarter":
            n = fy * 4 + quarter - 1 + step
            return put(f"{n // 4} quarter {n % 4 + 1}")
        return put(str(today.year + step)) if unit in ("year", "calendar year") else put(f"business year {fy + step}")

    text = re.sub(r"(?<=\d )(?:jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec)\b", lambda m: m.group().capitalize(), re.sub(r"(?<=\d(?:st|nd|rd|th) )(?:jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec)\b", lambda m: m.group().capitalize(), text))
    text = re.sub(r"\b[Xx]mas\b", "Christmas", text)
    # "may" and "march" typed in small letters, where they can only be months; and "May I ...", where it cannot
    text = re.sub(r"\b(in|since|until|by|last|next|this|of|before|after|during|\d(?:st|nd|rd|th)?) (may|march)\b(?! (?:i|we|you|he|she|they|it|be|not|staff|employees)\b)", lambda m: f"{m[1]} {m[2].capitalize()}", text)
    text = re.sub(r"(?:^|(?<=[.?!:,-] ))May (?!\d|and\b|to\b|or\b|sales|revenue|figures|payroll|invoices|report|is\b|was\b)", "may ", text)
    text = re.sub(rf"\b(?P<y>{year})-(?P<m>\d\d?)-(?P<d>\d\d?)\b", full, text)
    text = re.sub(rf"\b(?P<d>\d\d?)[/.](?P<m>\d\d?)[/.](?P<y>{year}|\d\d)\b", full, text)
    text = re.sub(rf"\b(?:(?:{_WEEKDAY}),? )?(?:the )?(?P<d>\d\d?)(?:st|nd|rd|th)?(?: of\b)? (?P<m>{MONTH})\b(?:,? (?P<y>{year}))?", full, text)
    text = re.sub(rf"\b(?P<m>{MONTH}) (?:the )?(?P<d>\d\d?)(?:st|nd|rd|th)?\b(?!:|\d| ?[ap]m)(?:,? (?P<y>{year}))?", full, text)
    text = re.sub(r"\b(christmas) (eve|day)\b|\b(boxing day)\b|\bnew year'?s? (eve|day)\b", lambda m: put(f"{near(12)}-12-{24 if m[2] and m[2].lower() == 'eve' else 25 if m[1] else 26}") if m[1] or m[3] else put(f"{near(12)}-12-31" if m[4].lower() == "eve" else f"{int(near(12)) + 1}-01-01"), text, flags=re.I)
    text = re.sub(rf"\b(every|each) ({MONTH})\b", lambda m: f"{m[1]} m{month(m[2])}", text)
    text = re.sub(rf"\b(last|next) ({MONTH})\b", lambda m: put(_months(today.year + ((month(m[2]) >= today.month) * -1 if m[1].lower() == "last" else (month(m[2]) <= today.month) * 1), month(m[2]))), text, flags=0)
    text = re.sub(rf"\b(?:this )?({MONTH})\b(?:,? ({year})| last year| this year| next year)?", lambda m: put(_months(int(m[2]) if m[2] else today.year + (-1 if "last" in m.group() else 1 if "next" in m.group() else 0) if m.group().endswith(" year") else int(near(month(m[1]))), month(m[1]))), text)
    # quarters, halves, business years
    text = re.sub(r"\b(first|second|third|fourth|1st|2nd|3rd|4th) quarter\b", lambda m: f"Q{'first second third fourth 1st 2nd 3rd 4th'.split().index(m[1].lower()) % 4 + 1}", text, flags=re.I)
    text = re.sub(r"\b(first|second) half(?= of (?:the |this |last |next )?(?:year|financial|fiscal|business|(?:19|20)\d\d))", lambda m: "H1" if m[1].lower() == "first" else "H2", text, flags=re.I)
    text = re.sub(r"\b(?:FY ?|(?:financial|fiscal|tax|business) year )(?:20)?(\d\d)(?:[/-](?:20)?\d\d)?\b|\b20(\d\d)/(?:20)?\d\d\b", lambda m: put(f"business year 20{m[1] or m[2]}"), text, flags=re.I)
    text = re.sub(rf"\b([QH][1-4])\b(?:(?: of|,)? ({year}))?", lambda m: put(f"{m[2] or (alone[0] if len(alone) == 1 else fy)} {'quarter' if m[1][0] in 'Qq' else 'half'} {m[1][1]}"), text, flags=re.I)
    text = re.sub(r"\b(this|last|next|previous|following|coming) (?:one )?(month|week(?:end)?|quarter|calendar year|year|(?:financial|fiscal|tax|business) year)\b", rel, text, flags=re.I)
    if len(alone) == 1 and any(alone[0] in f for f in found):          # its month or quarter was found: the year is used up
        text = re.sub(rf"\b{alone[0]}\b", " ", text)
    text = re.sub(rf"(?<![£$€\d])\b({year})\b(?! (?:pounds|people|units|items|euros|dollars|days|hours))", lambda m: put(m[1]), text)
    # days
    text = re.sub(r"\b(?:the )?day (after tomorrow|before yesterday)\b", lambda m: put((today + timedelta(2 if "after" in m[1].lower() else -2)).isoformat()), text, flags=re.I)
    text = re.sub(r"\b(today|tonight|tomorrow|yesterday)\b", lambda m: put((today + timedelta({"tomorrow": 1, "yesterday": -1}.get(m[1].lower(), 0))).isoformat()) + ("night" if m[1].lower() == "tonight" else ""), text, flags=re.I)
    text = re.sub(r"\bthis (?=morning\b|afternoon\b|evening\b)", lambda m: put(today.isoformat()), text, flags=re.I)
    text = re.sub(rf"\b(every|each|on|most) ({_WEEKDAY})s\b|\b(every|each|most) ({_WEEKDAY})\b|\b({'|'.join(_DAY)})s\b|\b(?:on )?an? ({_WEEKDAY})\b", lambda m: put(f"every {next(d for d in _DAY if d.startswith(re.sub(r'(?:every|each|on|most|an?) ', '', m.group().lower().strip())[:3]))}"), text, flags=re.I)
    text = re.sub(rf"\b(?:(this|last|next|on|coming) )?({_WEEKDAY})\b(?<!\bsat)(?<!\bsun)", lambda m: put(f"{next(d for d in _DAY if d.startswith(m[2].lower()[:3]))} {monday + timedelta(7 * _REL.get((m[1] or '').lower(), 0))}"), text, flags=re.I)
    text = re.sub(rf"\b(?:(this|last|next) )?({'|'.join(_SEASON)})\b(?! \w*(?:party|time off))", lambda m: put(f"{m[2].lower()} {int(near(_SEASON[m[2].lower()])) + _REL.get((m[1] or '').lower(), 0)}") if (m[1] or "").lower() != "last" or _SEASON[m[2].lower()] >= today.month else put(f"{m[2].lower()} {today.year}"), text, flags=re.I)

    marked = [""] * len(found)

    def before(m) -> str:
        word = (m[1] or "").lower()
        word = {"till": "until", "by": "until", "up to": "until", "through": "until", "to": "until", "-": "until", "and": "and"}.get(word, word)
        if m[1] and m[1].lower() == "to" and re.search(r"\b(?:carry|roll)", text, re.I) and not re.search(r"\bfrom\b", text, re.I):
            word = ""
        for i in re.findall(r"\x01(\d+)\x01", m[2]):
            marked[int(i)] = f"{word} {found[int(i)]}".strip() if word in ("until", "since", "before", "after", "from") else found[int(i)]
        return " "
    text = re.sub(r"\bto (?=\x01\d+\x01\s+(?:meeting|party|training|event|lunch|dinner|course|call|class)\b)", "", text)          # "invite him to Friday's meeting"
    text = re.sub(r"(?:\b(since|until|till|by|before|after|from|up to|through|to) |(-) ?)?((?:\s*\x01\d+\x01\s*)+)", lambda m: before((m[0], m[1] or m[2], m[3])), text, flags=re.I)
    days, weeks = [i for i, x in enumerate(marked) if x.split()[0] in _DAY], [i for i, x in enumerate(marked) if x.startswith("week ")]
    if len(days) == len(weeks) == 1:          # "Friday next week"
        marked[days[0]] = f"{marked[days[0]].split()[0]} {marked[weeks[0]].split()[1]}"
        marked[weeks[0]] = ""
    return sorted(filter(None, marked)), re.sub(r"\s+", " ", text)


# ---------------------------------------------------------------- numbers
_UNITS = {"day": "day", "days": "day", "night": "night", "nights": "night", "week": "week", "weeks": "week", "fortnight": "fortnight", "fortnights": "fortnight", "month": "month", "months": "month", "year": "year", "years": "year", "yrs": "year", "hour": "hour", "hours": "hour", "hrs": "hour", "hr": "hour", "h": "hour",
          "minute": "minute", "minutes": "minute", "mins": "minute", "min": "minute", "second": "second", "seconds": "second", "secs": "second", "mile": "mile", "miles": "mile", "km": "km", "kilometres": "km", "kg": "kg", "kilo": "kg", "kilos": "kg", "kgs": "kg", "kilograms": "kg", "g": "g", "tonne": "tonne", "tonnes": "tonne", "tons": "tonne",
          "litre": "litre", "litres": "litre", "m": "metre", "metre": "metre", "metres": "metre", "cm": "cm", "mm": "mm", "gb": "gb", "mb": "mb", "%": "%", "percent": "%", "per cent": "%", "pound": "£", "pounds": "£", "quid": "£", "gbp": "£", "dollar": "$", "dollars": "$", "usd": "$", "euro": "€", "euros": "€", "eur": "€",
          "p": "penny", "pence": "penny", "person": "person", "people": "person", "persons": "person", "times": "times"}
_ANY_UNIT = "|".join(sorted((re.escape(u) for u in _UNITS), key=len, reverse=True))
_BEFORE = [(">=", r"at least|no less than|not less than|a minimum of|minimum(?: of\b)?|from"), ("<=", r"up to|no more than|not more than|at most|a maximum of|maximum(?: of\b)?|max|not exceeding|no longer than|no later than"),
           (">", r"more than|over|above|exceed(?:s|ing)?|greater than|in excess of|larger than|bigger than|longer than|older than|beyond|higher than"), ("<", r"less than|under|below|smaller than|cheaper than|fewer than|shorter than|younger than|lower than"),
           ("by", r"by"), ("to", r"to"), ("within", r"within|inside"), ("after", r"after"), ("before", r"before")]
_NUMBER = re.compile(rf"(?:\b(?P<mark>{'|'.join(p for _, p in _BEFORE)}) (?:the |an? )?)?(?P<coin>[£$€] ?)?(?<![\w.])(?P<n>\d[\d,]*(?:\.\d+)?|\.\d+)(?: ?(?P<big>k|m|bn|million|billion|thousand|hundred|grand)\b)?"
                     rf"(?: (?P<which>working|business|calendar|consecutive|clear) ?(?=\w))?(?:[ -]?(?P<unit>{_ANY_UNIT})(?!\w))?(?!\w)(?P<more> ?\+| or (?:more|over|above)| and (?:over|above)| plus)?(?P<less> or (?:less|under|fewer|below))?")
_CLOCK = re.compile(r"\b(\d\d?)(?:[:.](\d\d))? ?([ap])\.?m\b\.?|\b(\d\d?):(\d\d)\b|\b(\d\d?) ?o'? ?clock\b|\b(noon|midday|midnight)\b")


def _numbers(text: str) -> tuple[list[dict], str]:
    found: list[dict] = []

    def clock(m) -> str:
        if m[7]:
            return f" #{'00' if m[7] == 'midnight' else '12'}:00# "
        h = int(m[1] or m[4] or m[6]) % (12 if m[3] else 24) + (12 if m[3] == "p" else 0)
        return f" #{h:02d}:{m[2] or m[5] or '00'}# "

    def number(m) -> str:
        value = float(m["n"].replace(",", "")) * {"k": 1e3, "thousand": 1e3, "grand": 1e3, "hundred": 100, "m": 1e6, "million": 1e6, "bn": 1e9, "billion": 1e9}.get(m["big"] or "", 1)
        unit = _UNITS.get(m["unit"] or "", "") or (m["coin"] or "").strip()
        if m["big"] == "m" and not m["coin"]:
            value, unit = value / 1e6, "metre"
        if m["which"] and unit != "day":          # "3 business trips"
            return m.group()
        if unit in ("week", "fortnight", "year"):          # two weeks are fourteen days, one year is twelve months
            value, unit = value * {"week": 7, "fortnight": 14, "year": 12}[unit], "month" if unit == "year" else "day"
        mark = next((k for k, p in _BEFORE if m["mark"] and re.fullmatch(p, m["mark"])), "")
        mark = ">=" if m["more"] else "<=" if m["less"] else mark
        found.append({"n": f"{value:.10g}{'working ' if m['which'] in ('working', 'business') else ''}{unit}", "mark": "" if mark == "to" and unit == "" else mark})
        return f" #{len(found) - 1} "
    text = re.sub(r"\bhalf an? (hour|day|year)\b|\bhalf[ -](day|year)\b", lambda m: {"hour": "30 minutes", "day": "0.5 days", "year": "6 months"}[m[1] or m[2]], text)
    text = re.sub(r"\b(?:an? )?couple of\b", "2", re.sub(r"\ban? (\w+) and a half\b|\b(\w+) and a half (?=\w)", lambda m: f"{_word(m[1] or m[2])}.5 " if _word(m[1] or m[2]) else m.group(), text))
    # "3 days a week" is a rate, "within a week" is seven days
    text = re.sub(r"\b(?:per|each|every|(?<!within )(?<!for )(?<!after )(?<!in )(?<!than )(?<!about )(?<!over )(?<!under )(?<!take )(?<!have )(?<!get )(?<!is )(?<!of )(?<!only )(?<!give )(?<!with )(?<!lasts )(?<!least )(?<!to )an?) (day|week|fortnight|month|quarter|year|annum|hour|night|mile)\b(?! off\b)|\b(?:per|each) (person|head)\b",
                  lambda m: f" per_{ {'annum': 'year', 'head': 'person'}.get(m[1] or m[2], m[1] or m[2])} ", text)
    text = re.sub(r"\b(daily|weekly|fortnightly|monthly|quarterly|yearly|annual|annually|hourly)\b", lambda m: " per_" + {"da": "day", "we": "week", "fo": "fortnight", "mo": "month", "qu": "quarter", "ye": "year", "an": "year", "ho": "hour"}[m[1][:2]] + " ", text)
    text = re.sub(rf"\ban? (?=(?:{_ANY_UNIT})\b)(?!m |p |g |h |second |person )", "1 ", text)
    for written, value, counted in number_words(text):
        if value != 1 or counted:
            text = re.sub(rf"\b{re.escape(written)}\b", str(value), text, count=1)
    text = re.sub(r"\b(?:from |between )?([£$€]?\d[\d.,:]* ?(?:[ap]\.?m\b)?) ?(?:to|and|until|till|-) (?=[£$€]?\d)|(?<=\d)-(?=\d)", lambda m: f"{m[1].strip()} to " if m[1] else " to ", text)
    text = _CLOCK.sub(clock, text)
    for i, m in enumerate(list(re.finditer(r"(?:\b(before|after|until|till|by|from|at|to) )?#(\d\d:\d\d)#", text))):
        found.append({"n": m[2], "mark": {"till": "until", "by": "until", "to": "until", "at": ""}.get(m[1], m[1]) or ""})
        text = text.replace(m.group(), f" #{i} ", 1)
    text = _NUMBER.sub(number, text)
    text = re.sub(r"\b(\d+)(?:st|nd|rd|th)\b", lambda m: {"1": "first", "2": "second", "3": "third"}.get(m[1], f"number{m[1]}"), text)
    return found, re.sub(r"\s+", " ", text)


def _word(w: str | None) -> int:
    got = number_words(w or "")
    return int(w) if (w or "").isdigit() else got[0][1] if got and got[0][0].lower() == (w or "").lower() else 0


# ---------------------------------------------------------------- what is asked
_I = r"(?:i|we|you|one|somebody|someone|anybody|anyone|people|a person|employees?|(?:our |the |my )?(?:employees|staff|company|firm)|an employee|they|it)"
_KINDS = [(re.compile(p), kind, put) for p, kind, put in (
    # must and may
    (r"\bwhat (?:should|shall|do|can|must|could) " + _I + r" (?:need to |have to )?do(?: (?:if|when|about|with|to))?\b|\bwhat (?:must |should |to )?(?:is to be done|do)(?: (?:if|when|about))?\b|\bwhat to do(?: (?:if|when|about|with))?\b|\bwhat now\b", "how", " "),
    (r"\b(?:do|does|did) (?=(?:\w+ ){1,6}(?:have|need|has) to\b)|\b(?:is|are) (?=(?:\w+ ){1,8}(?:required|necessary|needed|mandatory|compulsory|obligatory|obliged|supposed|expected)\b)", "", " "),
    (r"\b(?:have|has|had|needs?|needed|got|ought|supposed|obliged|required|expected|necessary|compulsory|mandatory|obligatory)(?: for \w+)? to\b|\bmust\b|\b(?:required|necessary|mandatory|compulsory|obligatory|needed|obliged)\b|\bneeds?\b|\brequires?\b", "must", " "), (r"\bshould\b", "should", " "),
    (r"\b(?:is|are|am|be|was|were) (?=(?:\w+ ){1,8}(?:allowed|permitted|entitled|eligible|able)\b)", "", " "),
    (r"\bis it (?:ok|okay|all right|alright|fine|acceptable|possible|allowed|permitted|permissible)(?: (?:if|to|for))?(?: " + _I + r"\b)?(?: to\b)?|\b(?:allowed|permitted|entitled|eligible|able|ok|okay|possible|fine|all right|alright|acceptable|permissible|free) (?:to|for)\b|\b(?:can|could|may|might)\b|\b(?:allowed|permitted|entitled|eligible|permissible)\b|\b(?:ok|okay|possible|all right|alright|acceptable)$", "can", " "),
    # differences and meanings
    (r"\b(?:what (?:is|are) )?(?:the )?(?:main |key |exact )?differences?(?: in \w+)?(?: between| of)?\b|\bhow (?:do|does|is|are) (?=.*\bdiffer)|\bdiffer(?:s|ent|ence)?(?: from| to| than)?\b|\b(?:versus|vs)\b\.?|\bcompared? (?:to|with)\b|\bdistinguish(?:es)?\b", "diff", " "),
    (r"\bwhat (?:is|does) (?:the )?(?:meaning|definition) of\b|\b(?:meaning|definition)(?: of\b)?\b|\bwhat (?:do|does|is) (?=.*\b(?:mean|meant|stand for|stands for)\b)|\b(?:is |are )?meant by\b|\bmeans?\b|\bstands? for\b|\bdefine\b|\bthe (?:term|abbreviation|acronym)\b", "mean", " "),
    # until when, how long, how often, how many, how much
    (r"\b(?:by when|until when|till when|by what (?:date|time|day)|until what (?:date|time)|how late|when is the last (?:day|date|time)|what is the last (?:day|date))\b|\b(?:the )?(?:deadline|due date|cut ?-?off(?: date| time)?|closing date|latest (?:date|day|time))s?(?: for| to)?\b|\bat the latest\b|\blatest\b(?=.*\bwhen\b)", "until", " "), (r"\b(?:is|are|do|does) (?=.*\bdue\b)|\bdue(?: in)?\b(?=\W*$)", "until:due", " "),
    (r"\bhow (?:far|long|much|early|soon) (?:in advance|ahead|beforehand|before)\b(?: of\b)?|\bhow much notice\b(?=.*\bholiday\b)", "howlong", " before "),
    (r"\bin advance(?: of\b)?\b|\bbeforehand\b", "", " before "),
    (r"\bhow much (?=notice\b)|\bhow long\b(?: a)?|\bhow much time\b|\bfor how long\b|\bwhat length of time\b", "howlong", " "),
    (r"\bhow (?:often|frequently|regularly|many times)\b|\bwhat (?:is )?(?:the )?(?:frequency|interval)(?: of| for)?\b", "howoften", " "),
    (r"\b(?:how many|(?:what is )?(?:the )?(?:total )?number of|for how many|what number of) (?:(working |business )|calendar )?(day|week|month|year|hour|minute|night)s?\b(?: of\b)?", lambda m: "many:" + m[2], lambda m: " workingday " if m[1] else " "),
    (r"\bhow much (?=(?:more |paid |unpaid |unused )?(?:holiday|parental|maternity|paternity|sick leave|annual leave|carryover))", "many:day", " "),
    (r"\bhow many\b|\b(?:what is )?(?:the )?(?:total )?number of\b|\bhow large a number of\b", "many", " askcount "),
    (r"\bhow (heavy|high|tall|wide|deep|big|large|fast|hot|warm|cold|old|far|loud)\b", "howmuch", lambda m: f" {MEASURE[m[1]]} "),
    (r"\b(?:up to )?how (?:much|expensive)\b|\bwhat (?:is|are|was|were|will|would) (?:the |our |my )?(?:total )?(?:costs?|prices?|amount)(?: (?:of|for|to)\b|(?= (?:if|when|per_\w+)\b)|(?= *(?:$|,)))|\bwhat (?:do|does|did|will|would) (?=.*\bcosts?$)|\bwhat (?:does|did|will|would) (?:it|that|this) cost(?: (?:us|me)\b)? to\b|\bhow much (?:is|was|will) it(?: be| cost)? to\b", "howmuch", " "),
    (r"\bcosts?$|(?<=^)(?:the )?(?:costs?|prices?) (?:of|for)\b", "howmuch?", " cost "),
    # the others
    (r"\bwhy\b|\bhow come\b|\b(?:what is )?(?:the )?(?:reason|cause|point|purpose)s? (?:for|of|behind|why)\b|\bwhat (?:causes|caused)\b", "why", " "),
    (r"\b(?:what (?:is|are) )?(?:the |a )?(?:best |right |correct |proper |easiest |quickest |normal |usual )?(?:way|ways|procedure|process|method|steps?|instructions?|protocol)(?: involved)?(?: to| of| for| when| if| in)\b|\b(?:procedure|process|steps|instructions)$", "how", " "),
    (r"\bhow (?:do|does|did|can|could|should|would|shall|will|must|to|is|are|was|were|ought)\b(?: " + _I + r"\b)?(?: go about\b)?|\bhow\b(?=\W*$)|\bhow\b", "how", " "),
    (r"\b(?:what (?:is|are) )?(?:the )?(start|starting|finish|end|closing|opening) times?\b", "when:time", r" \1 "), (r"\bwhat time\b|\bat what (?:time|hour)\b", "when:time", " "), (r"\b(?:on )?(?:what|which) (?:date|day)s?\b|\bwhat (?:is|are|was) (?:the |our |my )?(?=(?:\w+ ){0,3}dates?\b)", "when:day", " "),
    (r"\bwhen\b", "when", " "), (r"\bwhere(?:abouts)?\b|\bin (?:which|what) (?:place|location)\b|\b(?:what is )?(?:the )?(?:location|whereabouts) of\b", "where", " "),
    (r"\bwho (?:is|are) the (?=\w+ (?:who|that)\b)", "what", " "),
    (r"\bwhose\b", "whose", " "), (r"\bwhom\b|\bwho (?:do|does|did)\b|\bwho (?=(?:should|can|must|may|will|would|to) (?:i|we|you|the|my|our|a|an)\b)", "whom", " "), (r"\bwho\b|\b(?:what|which) (?:person|employee|colleague)\b", "who", " "),
    (r"\b(?:what|which) (?!(?:is|are|was|were|do|does|did|can|could|will|would|should|must|may|might|has|have|the|a|an|i|we|you|kinds?|sorts?|types?)\b)(?=[a-z])", "what", " askcount "),
    (r"\b(?:what|which)\b(?: (?:kind|kinds|sort|sorts|type|types) of\b)?|^(?:please )?(?:list|name)\b", "what", " "))]
_NOT_KNOWN = "".join(f"(?<!{w} )" for w in ("find out", "found out", "work out", *"know see about on and or tell ask say check decide explain remember show understand sure".split()))          # "find out who ..." is a question in the question
_CONDITION = re.compile(rf"{_NOT_KNOWN}(?:(?:(?<=\S )|^)when (?!(?:is|are|was|were|do|does|did|will|would|can|could|should|must|may|have|has|shall|to|i |we )\b)|(?<=\S )when (?=(?:i|we|you|the|a|an|my|somebody|someone|they|it|he|she)\b))")
_RELATIVE = re.compile(rf"{_NOT_KNOWN}(?<=[a-z]{{3}} )(?:who|that|which)(?= (?:is|are|has|have|had|was|were|do|does|did|can|will|would|not|\w+s|\w+ed|work|need|want)\b)")


_TASK = re.compile(r"(?:write|draft|compose|translate|shorten|rewrite|reword|summarise|suggest|give|make|create|book|move|prepare|proofread|correct|remind|send) ")
_ORDER = re.compile(r"(?:increase|turn|switch\w*|add|insert|remove|delete|change|set|setup|merge|combine|convert|sort|freeze|hide|print|reset|install|connect|sum) (?!of\b)")


def _asked(text: str) -> tuple[str, set[str], str]:
    """-> (text without the asking, what kind of answer, "must" | "can" | "")"""
    first = re.match(r"(?:(?:in|on|at|for|by|to|with|from|until) )?(?:what|who|whom|whose|which|when|where|why|how)\b", text)
    task, second = _TASK.match(text), re.search(r"\b(?:and|or|,) (?:who|when|where)\b", text)
    closed = re.search(r"(?:^|, )(?:if|whether|is|are|was|were|do|does|did|has|have|had|can|could|may|might|will|would|shall|should|must|am)\b", text)
    text = re.sub(r"\b(\w+) who\b", lambda m: m[1] if concept(m[1]) in _ACTORS or m[1] in ("people", "someone", "anyone", "somebody", "anybody", "those") else m.group(), _RELATIVE.sub(" ", text))
    if first and not text.startswith("when ") or closed and closed.start() == 0 or re.search(r"\b(?:what|who|where|how)\b", text):          # "What do I do when ...": no question about the time
        text = _CONDITION.sub(" askif ", text)
    elif re.match(r"(?:if|when) .*[,.]? (?:what|who|where|how)\b", text):
        text = re.sub(r"^(?:if|when) ", "", text)
    text = re.sub(r"(?<=\S )if ", "askif ", text)
    kinds: list[str] = []
    modal = ""
    where = {kind: m.start() for p, kind, _ in _KINDS if kind in ("must", "should", "can") and (m := p.search(text))}
    if where:          # the first one counts: "how many days may I be ill before I need a note"
        modal = min(where, key=where.get)
    for pattern, kind, put in _KINDS:
        m = pattern.search(text)
        if not m:
            continue
        k = kind(m) if callable(kind) else kind
        if k == "howmuch?":
            if kinds and kinds != ["what"]:
                continue
            k = "howmuch"
        if k and k not in ("must", "should", "can"):
            kinds.append(k)
        text = re.sub(r"\s+", " ", pattern.sub(put, text)).strip()
    main = [k for k in kinds if k != "what"]          # "what" is in most of the others as well
    if first and first.group().split()[-1] in ("how", "what", "which") and set(main) - {"who", "when", "where"} and not second:          # "the number of staff who ..."
        text += "".join(f" ask{k}" for k in main if k in ("who", "when", "where"))          # "how do I find out who ..." and "... when ..." are not the same
        main = [k for k in main if k not in ("who", "when", "where")]
    if task:
        main = ["do"]
    elif not kinds and _ORDER.match(text):          # "reset the password" can only mean "how do I ..."
        main = ["how"]
    elif first and first.group().endswith("where"):
        main = ["where"]
    return text, set(main or kinds or (["yesno"] if closed else [])), modal


# ---------------------------------------------------------------- taking a question apart
_ROLE = {"from": "from", "to": "to", "into": "to", "onto": "to", "by": "by", "for": "for", "before": "before", "after": "after", "of": "of", "in": "in", "on": "in", "at": "in", "about": "in", "between": "", "with": "with", "during": "during"}
_PASSIVE = re.compile(r"(?:\b(?:i|we) (?:will |can |may |must |have to |not |still |also |already )?(?:get|got|be|am|are|was|were|being|been)|\b(?:am|are|was|were) (?:i|we)(?: being| still| already| also)?) (?!allowed|permitted|required|entitled|supposed|expected|obliged|needed|interested|finished|meant|closed|tied|based|covered)\w+(?:ed|en|id)\b")
_DONE = frozenset("paid sent sold bought approved booked cancelled signed delivered returned claimed ordered".split())
_LIMITING = frozenset("over under above below than only until since outside except excluding unless".split())
_NO = frozenset("not no never without cannot neither nor none nobody nothing".split())


def concept(word: str) -> str:
    """One name for all forms and synonyms of a word."""
    word = _BRITISH.sub("is", word)
    return LIGHT.get(word) or GROUPS.get(word) or GROUPS.get(stem(word)) or re.sub(r"(?<=[a-z]{2})([bdfglmnprt])\1$", r"\1", stem(word))          # drill, drilling


def _concepts(words) -> frozenset[str]:
    return frozenset(map(concept, words.split() if isinstance(words, str) else words))


_PARTICLES = frozenset("out up down off back away".split())
_OPPOSITES = [{w if w in _LIMITING or w in ("before", "after") else concept(w) for w in pair} for pair in OPPOSITES]
_MODIFIERS, _ADVERBS = _concepts(MODIFIERS), _concepts("early late again online abroad home first last")
_ACTORS, _NO_CONTENT, _VALUE = _concepts(PERSONS), _concepts(EXTRA), {k: _concepts(v) for k, v in VALUE.items()}
_ANY_VALUE = frozenset().union(*_VALUE.values())
_SPEND, _COST, _KEPT = _concepts("claim spend pay cost"), _concepts("cost price amount"), _concepts("keep situated")
_OURS = _concepts("company firm employer")
_ENTITLED, _HAPPENS, _BEGIN, _RATE = _concepts("entitlement limit"), _concepts("arrive come happen here"), _concepts("begin"), _concepts("rate")


def read(question: str, today: date, fiscal: int = 4) -> dict:
    text, owners = _expand(question)
    whole = re.sub(r"[\s.!?,]+$", "", text.lower())
    quotes: list[str] = []

    def quote(m) -> str:
        inner = re.sub(r"[\s.!?,]+$", "", (m[1] or m[2]).lower())
        quotes.append(inner)
        return " \x02 " if " " in inner else f" {m[1] or m[2]} "
    text = _QUOTE.sub(quote, text)
    text = _strip(text)
    if _TASK.match(text.lower()):
        text = re.sub(r" for (?:me|us)$", "", text)
    tail = re.search(r"\b(for|with|from|to|by|about|of)$", text.lower())
    text = re.sub(r"\b(a|the|my|his|her|their|valid) will\b", r"\1 testament", text)
    now = bool(_NOW.search(text))
    capital = re.findall(r"\b[A-Z][\w&-]*", text)
    shouting = len(capital) > 3 and len(capital) > .6 * len(text.split())
    names = set() if shouting else {w.lower() for w in re.findall(r"(?<=[\w,:;'\")] )[A-Z][\w&-]*|\b[A-Z][A-Z0-9]+\b|\b[A-Z][\w-]*(?= [A-Z][a-z])", text)} - {"i"}
    names |= {w for w in owners if not shouting and w.capitalize() in question}          # "Karen's holiday ...": at the beginning every word has a capital letter
    when, text = _times(text, today, fiscal)
    subject, object_ = re.search(r"\b(?:i|we)\b", text, re.I), re.search(r"\b(?:me|us)\b", text, re.I)
    actor = "" if subject and object_ else ("i" if re.search(r"\bi\b", text, re.I) else "we") if subject else "me" if object_ else ""
    text = " " + re.sub(r"(?<=[a-z])/(?=[a-z])", " ", text.lower()) + " "
    helped = re.search(r"\b(?:do|does|is|are|am|be|been|has|have|had|can|could|may|must|should|will|would|need|needs)\b", text)
    past = bool(re.search(r"\b(?:did|was|were)\b", text) or not helped and re.search(r"\b(?:who|which|what|how many)\b(?: \w+){0,3}? (?:\w{2,}(?<!e)(?<!spe)ed|sold|sent|bought|paid|went|took|got|gave|made|left|came|spent|ran|won|lost|wrote)\b", text))
    early = re.match(r" (?:\w+ ){0,3}(?:did|was|were)\b", text)
    present = bool(re.search(r"\b(?:does|is|are|am)\b|\bdo (?:i|we|you|they|the|our|my|\w+s)\b", text))
    halves = re.split(r"(?<=\S )(?:when|if|while|before|after)\b", text, maxsplit=1)
    speaks = tuple(bool(re.search(r"\b(?:i|we)\b", h)) for h in halves)          # where "I" stands: "can I leave when the customer has paid" and "can the customer leave when I have paid"
    whose = {(m[2], m[1]) for m in re.finditer(r"\b(my|our) (\w+)", text)} | {(m[2], "mr" if m[1] == "mr" else "ms") for m in re.finditer(r"\b(mr|mrs|ms|miss)\.? (\w+)", text)}
    if re.search(r"\b(?:do|does|did|will|can|must|should|is) (?:the |our |my )?(?:company|firm|employer|business)\b", text):          # "how much does the company pay" and "how much do I pay"
        actor = "company"
    if _PASSIVE.search(text):          # "do we get paid for parking" and "do we pay for parking"
        actor = "me"
    if not subject and actor != "company" and re.search(r"\b(?:do|does|did|can|will|are|is|have|has|must|should) (?:they|he|she)\b", text):
        actor = "they"
    text = re.sub(r"\b(?:currently|right now|at the moment|at present|presently|as of now|nowadays|now|current)\b|(?:(?<=if)|(?<=when)) (?:someone|somebody|a person)\b", " ", text)
    text = re.sub(r"(?<=[a-z])-(?=[a-z])", " ", re.sub(r"\be-(?=[a-z])", "e", text))
    text = re.sub(r"\b(to|for|from|with|by) (?:someone|somebody|a person)\b", r"\1 other person", text)
    # "may visitors bring their own": they were named before. "How do I reset their password" is about somebody else
    text = re.sub(r"\b(?:they|them|their)\b", lambda m: " " if any(concept(w) in _ACTORS for w in re.findall(r"[a-z]+", text[:m.start()])) else "they", text)
    hidden = {}          # what the question itself says where a rule put another word
    for pattern, put in SAME:
        def shown(m, put=put):
            new = m.expand(put)
            hidden.setdefault(new.strip().split(" ")[-1] if new.strip() else "", m.group().strip())
            return new
        text = pattern.sub(shown, text)
    numbers, text = _numbers(text)
    forbidden = re.search(r"\b(?:can|may|must|should|could)(?: \w+)? not\b|\bnot(?: be)? (?:allowed|permitted|able)\b|\b(?:forbidden|prohibited|banned|not allowed|not permitted)\b", text) if not re.search(r"\bnot (?:have|need) to\b|\bneed not\b", text) else None
    needs = bool(re.search(r"\bneeds?\b(?! to\b)", text))
    text, kinds, modal = _asked(re.sub(r"[?!;:,.()\"]+", " , ", text).strip(" ,"))
    if forbidden and modal:          # "must not" is "may not", but "need not" is something else
        modal = "can"

    words: list[str] = []
    show: dict[str, str] = {}
    light: set[str] = set()
    roles: dict[str, str] = {}
    pairs: set[tuple[str, str]] = set()
    beside: dict[str, list[str]] = {}
    counts: dict[str, str] = {}
    denied: set[str] = set()
    of, near, condition, inside = set(), set(), set(), False          # condition: the words behind "when" and "if"
    counted: str | None = ""          # "how many grams in 5 ounces" and "how many ounces in 5 grams"
    negation, role, last, number, no = 0, "", "", None, False
    tokens = [w.strip(".") for w in re.findall(r"#\d+|per_\w+|[a-z0-9\u00c0-\u024f][\w&+.-]*[\w+]|[a-z0-9]|[,\x02]|[^\x00-\x7f]+", text)]
    for i, w in enumerate(tokens):
        if w[0] == "#":
            number, last = int(w[1:]), ""
            beside.setdefault(numbers[number]["n"], []).append(words[-1] if words else "")
            continue
        if w in ",\x02":
            last, role, inside = "", "", False
            continue
        if w == "askcount":
            counted = None
            continue
        if w == "askif":
            last, role, inside = "", "", True
            continue
        if w in _NO:
            negation += 1
            no, last = True, ""
            if w == "without":
                words.append(w)
            continue
        if w in _LIMITING:
            words.append(w)
            last = ""
            continue
        if w in _ROLE:
            role = _ROLE[w]
            if w in ("before", "after"):
                words.append(w)
            last = ""
            continue
        if w in STOP:
            last = ""
            continue
        c = concept(w)
        if w in LIGHT and w not in names:
            light.add(c)
            if no:          # "ordered but never got"
                denied.add(c)
                no = False
            last = ""
            continue
        if c in _NO_CONTENT or c in _OURS and not (i + 1 < len(tokens) and tokens[i + 1] in COMPANY):
            last = ""
            continue
        words.append(c)
        show.setdefault(c, hidden.get(c, w))
        if inside:
            condition.add(c)
        if counted is None:
            counted = c
        if w in owners or i and tokens[i - 1] == "of" or i > 1 and tokens[i - 2] == "of" and tokens[i - 1] in ("a", "an", "the", "my", "our"):
            of.add(c)
        if no:
            denied.add(c)
            no = False
        if role in ("of", "in"):
            near.add(c)
        elif role:
            roles.setdefault(c, role)
        role = ""
        if i and tokens[i - 1] in names and w in names and last in roles:          # "for Brightwell Foods"
            roles.setdefault(c, roles[last])
        if last:
            pairs.add((last, c))
        if number is not None:
            beside[numbers[number]["n"]][-1:] = [beside[numbers[number]["n"]][-1], c]
            if tokens[i - 1][0] == "#":
                counts[numbers[number]["n"]] = c
            number = None
        last = c
    kinds, modal, words = _settle(kinds, modal, words, needs)
    show, pairs = {w: show.get(w, w) for w in words}, {(x, y) for x, y in pairs if x in words and y in words}
    return {"lang": "en", "times": when + ([f"now {today}"] if now else []), "day": today, "numbers": sorted(x["n"] for x in numbers), "order": [x["n"] for x in numbers], "marks": sorted(f"{x['mark']} {x['n']}" for x in numbers if x["mark"]), "beside": beside, "counts": counts, "quotes": quotes, "whole": whole,
            "negation": negation % 2, "denied": denied, "kinds": kinds, "modal": modal, "words": words, "show": show, "light": light, "roles": roles, "pairs": pairs, "names": names, "actor": actor, "whose": whose, "of": of, "near": near, "condition": condition, "speaks": speaks, "tail": tail[1] if tail and tokens and tokens[-1] == tail[1] else "", "counted": counted, "tense": "past" if past and (early or not present) else "perfect" if not past and re.search(r"\b(?:has|have) (?!to\b)", text) else ""}


def _settle(kinds: set[str], modal: str, words: list[str], needs: bool) -> tuple[set[str], str, list[str]]:
    """The same wish in other clothes: "how much may I spend on X" and "what is the limit for X"."""
    kind = {k.split(":")[0] for k in kinds}
    if modal == "should":          # "where should I park" is "where do I park", but "should I park there" is "do I have to"
        modal = "" if kind and kind <= {"where", "how", "who", "whom", "howlong", "howoften"} else "must"
    for strong in ("diff", "howoften", "until", "where"):          # "when is it due", "where can I see how much holiday I have left"
        if strong in kind:
            kinds, kind = {min((k for k in kinds if k.split(":")[0] == strong), key=len)}, {strong}
    if kind == {"until"} and "valid" in words:
        kinds, kind = {"howlong"}, {"howlong"}
    if kind & {"howmuch", "many", "howlong"} and modal == "can" or "limit" in words:
        words, modal = [*words, *([] if "limit" in words else ["limit"])], "" if modal == "can" else modal
    if "howmuch" in kind:
        words = [w for w in words if w not in _COST]
    if "when" in kind and modal == "must":          # "when do I have to hand it in" asks for the last day
        kinds, kind, modal = {"until"}, {"until"}, ""
    if "claim" in words:          # "is it reimbursed", "can I claim the cost of it"
        words, modal = [w for w in words if w not in _COST], "" if modal == "can" and kind <= {"yesno"} else modal
    if {"holiday", "leaveday"} & set(words) and (kind & {"howlong", "many", "howmuch"} or kind == {"what"} and _ENTITLED & set(words)):
        return {"many:day"}, modal, [w for w in words if w not in _ENTITLED]
    if kind == {"howlong"}:
        words = [w for w in words if w != "last"]
    if kind == {"where"}:
        words = [w for w in words if w not in _KEPT]
    if kind == {"how"} or kind == {"where"} and modal == "can":
        modal = ""
    if modal == "must" and (kind <= {"howlong", "howoften", "why", "when", "until", "who"} or kind == {"many"} and any(":" in k for k in kinds)) and kinds and not (kind == {"who"} and needs):          # "who has to approve" is "who approves", but not "who needs approval"
        modal = ""
    return kinds, modal, words


# ---------------------------------------------------------------- comparing
def _alike(a: set[str], b: set[str], words: set[str], numbers: bool = False) -> str:
    """ "" = the same kind of answer, "soft" = perhaps, "hard" = certainly another one"""
    if a == b:
        return ""
    x, y = ({k.split(":")[0] for k in s} for s in (a, b))
    details = {k.split(":")[1] for k in a | b if ":" in k} - {"due"}
    if x == y:          # "how many days" and "how many people"; "what time" and "when"
        return "hard" if len(details) > 1 or x == {"many"} else ""
    if x | y == {"howlong", "many"} and details:          # "how long" and "how many days"
        return ""
    if x | y == {"yesno"}:          # "ibuprofen without food, is that ok?"
        return "soft"
    if x | y == {"do"}:
        return ""
    if "yesno" in x | y:
        return "hard"
    if x | y in ({"do", "how"}, {"do", "what"}):
        return "soft"
    for p, q in ((x, y), (y, x)):
        if p <= {"what"} and len(q) == 1:
            k = next(iter(q))
            if p and k == "many" and numbers and len(words) < 4 or k in _VALUE and words & _VALUE[k] or not words or k == "what" and words & _ANY_VALUE:
                return ""
            if not p or k in ("howmuch", "many", "howlong"):
                return "soft"
    if x | y == {"when", "until"} and "until:due" in a | b:          # "when is the next review due" and "when is the next review"
        return ""
    return "soft" if x | y == {"who", "whom"} or x | y <= {"when", "until"} or x | y <= {"howmuch", "many"} and not details else "hard"


def _moved(a: dict, b: dict) -> bool:
    """The same number beside another word that is in both questions: "80 staff in 3 rooms" and "3 staff in 80 rooms". Or "15% of 640" and "640 is 15% of what"."""
    if any(x in b["words"] and y in a["words"] and x != y for n in a["counts"].keys() & b["counts"].keys() for x, y in ((a["counts"][n], b["counts"][n]),)):          # "two pages on one sheet" and "one page on two sheets"
        return True
    if a["order"] != b["order"] and len(set(a["order"])) > 1 and not all(set(a["beside"][n]) & set(b["beside"][n]) - {""} for n in set(a["order"])):
        return True
    for n, near in a["beside"].items():
        other = b["beside"].get(n)
        if other and any(x and y and x != y and x in b["words"] and y in a["words"] and x not in other and y not in near for x, y in zip(near, other)):
            return True
    return False


def _turned(a: dict, b: dict) -> str:
    """Does somebody else do it, or does it go the other way?"""
    if a["counted"] and b["counted"] and a["counted"] != b["counted"] and a["counted"] in b["words"] and b["counted"] in a["words"]:
        return "hard"
    if a["tail"] != b["tail"]:          # "who does she work for" and "... with", "what is the form" and "what is the form for"
        return "hard" if a["tail"] and b["tail"] else "soft"
    for w in set(a["roles"]) & set(b["roles"]):
        if {a["roles"][w], b["roles"][w]} in ({"from", "to"}, {"from", "for"}, {"by", "to"}, {"by", "for"}, {"before", "after"}):
            return "hard"
        if a["roles"][w] != b["roles"][w] and {a["roles"][w], b["roles"][w]} != {"for", "to"}:
            return "soft"
    both, names = set(a["words"]) & set(b["words"]), {concept(w) for w in a["names"] | b["names"]}
    order = [[w for w in dict.fromkeys(q["words"]) if w in both] for q in (a, b)]
    result = "soft" if a["actor"] and b["actor"] and a["actor"] != b["actor"] and {a["actor"], b["actor"]} not in ({"i", "we"}, {"we", "company"}) and "claim" not in both else ""
    for r in ("from", "to", "by", "before", "after", "during", "for", "with"):
        x, y = ({w for w, k in q["roles"].items() if k == r and w in both} for q in (a, b))
        if x and y and not x & y:
            if r not in ("for", "with"):
                return "hard"
            result = "soft"
    for q, p, mine, theirs in ((a, b, *order), (b, a, *order[::-1])):
        for w, r in q["roles"].items():
            if w not in both or w in p["roles"]:
                continue
            if r != "by" and w in p["of"] and (w in _ACTORS or w in names):          # "the report for Karen" and "Karen's report"
                result = "soft"
            if w in p["near"]:
                if r not in ("for", "by", "during") and not ("translat" in both or q["numbers"]):          # "into German" and "in German", "to Celsius" and "in Celsius"
                    result = "soft"
            elif r == "to" and p["show"][w].endswith("ing") and not q["show"][w].endswith("ing") and mine == theirs or (w, "translat") in p["pairs"]:          # "to decline a meeting", "declining a meeting", "into German", "German translation"
                continue
            elif r == "to" and (w in _ACTORS or w in names):          # "send the contract to Northmere" and "send Northmere the contract", but not "the Northmere contract"
                if any(x == w and y in both for x, y in p["pairs"]):
                    result = "soft"
            elif r == "from" and w not in names and w not in _ACTORS:          # "print from the start" and "start printing"
                result = "soft"
            else:          # "the limit from May" is "the May limit", but "scan to email" is not "scan an email"
                before = mine[:mine.index(w)]
                if r == "for" and not (before and before[-1] in _ADVERBS):
                    continue
                head = [x for x in mine[:mine.index(w)] if q["roles"].get(x) != r and x not in _ADVERBS]
                if head and (theirs.index(head[-1]) < theirs.index(w) or r == "to" and (w, head[-1]) not in p["pairs"]):
                    result = "soft"
        for m, x in q["pairs"]:
            if m in _MODIFIERS and x in both and m in both and (m, x) not in p["pairs"] or (m in _MODIFIERS or m in names) and x in both and any(k == m and y != x and y in both for k, y in p["pairs"]) and (m, x) not in p["pairs"]:
                result = "soft"
        # "my phone in the warehouse" is not "the warehouse phone"
        if any(concept(n) == y and x in both and x in q["near"] and not any(concept(m) in (x, y) for m, _ in p["whose"]) for n, o in q["whose"] if o in ("my", "our") for x, y in p["pairs"]):
            result = "soft"
        # "can customers cancel an order" and "can we cancel a customer order": somebody else does it
        spoken = [[w for w in o if "for" not in (a["roles"].get(w), b["roles"].get(w))] for o in (mine, theirs)]
        if q["actor"] and not p["actor"] and "claim" not in both and any(w in _ACTORS and set(spoken[0][:spoken[0].index(w)]) != set(spoken[1][:spoken[1].index(w)]) for w in spoken[0]):
            result = "soft"
    # "can I go home when I am ill" and "can I be ill when I go home"
    if a["condition"] and b["condition"] and (a["condition"] - b["condition"]) & both and (b["condition"] - a["condition"]) & both:
        return "hard"
    if a["condition"] and b["condition"] and (a["condition"] ^ b["condition"]) & both:
        result = "soft"
    if any((w in a["of"]) != (w in b["of"]) for w in both & names):          # "Karen's holiday is approved" and "Karen approves the holiday"
        result = "soft"
    if any(order[0][:order[0].index(w)][-1:] != order[1][:order[1].index(w)][-1:] for w in both & _ADVERBS):          # "pay the supplier to deliver early" and "pay the supplier early"
        result = "soft"
    if {a["speaks"], b["speaks"]} == {(True, False), (False, True)}:
        return "hard"
    # "recall a sent email" and "send a recalled email"
    done = [{w for w in both if q["show"][w].endswith("ed") or q["show"][w] in _DONE} for q in (a, b)]
    if done[0] - done[1] and done[1] - done[0]:
        result = "soft"
    # "do bank holidays count as leave" and "does leave count as a bank holiday": both nouns have changed sides
    bare = [[w for w in o if not any(w in q["roles"] or w in q["near"] for q in (a, b))] for o in order]
    if a["kinds"] != {"diff"} and any(bare[1].index(x) > bare[1].index(v) > bare[1].index(y) for i, v in enumerate(bare[0]) for x in bare[0][:i] for y in bare[0][i + 1:]):
        result = "soft"
    if a["kinds"] != {"diff"}:
        settled = {w for w in both if a["roles"].get(w) and a["roles"].get(w) == b["roles"].get(w) or {a["roles"].get(w), b["roles"].get(w)} == {"for", None}}
        # "sent by Karen" is "Karen sent"
        actors = [sorted((w for w in o if (w in _ACTORS or w in names) and w not in settled), key=lambda w: q["roles"].get(w) != "by") for q, o in zip((a, b), order)]
        if len(actors[0]) > 1 and actors[0] != actors[1]:
            return "soft"
        if any((y, x) in b["pairs"] and (y, x) not in a["pairs"] and all(a["show"][w] == b["show"][w] and not a["show"][w].endswith(("ed", "ing")) and w not in _PARTICLES for w in (x, y)) for x, y in a["pairs"]):          # "price list" and "list price"
            return "soft"
    return result


def compare(a: dict, b: dict) -> dict:
    """{"same", "hard": [what forbids it], "soft": [what a person has to decide], "words": [only in a, only in b]}"""
    hard, soft = [], []
    now = [any(t.startswith("now ") for t in x["times"]) for x in (a, b)]
    if [t for t in a["times"] if t[:4] != "now "] != [t for t in b["times"] if t[:4] != "now "] or any(now) and a["day"] != b["day"]:
        hard.append("time")
    if a["numbers"] != b["numbers"]:
        hard.append("number")
    elif a["marks"] != b["marks"]:
        (hard if len(a["marks"]) == len(b["marks"]) else soft).append("number")
    elif _moved(a, b):
        hard.append("direction")
    if any(q not in b["whole"] for q in a["quotes"]) or any(q not in a["whole"] for q in b["quotes"]):
        hard.append("quote")
    sa, sb = set(a["words"]), set(b["words"])
    if a["negation"] != b["negation"] or a["denied"] and b["denied"] and not a["denied"] & b["denied"] and a["denied"] <= sb | b["light"] and b["denied"] <= sa | a["light"]:
        hard.append("negation")
    kind = _alike(a["kinds"], b["kinds"], sa & sb, bool(a["numbers"]))
    if not kind and a["modal"] != b["modal"]:
        kind = "hard" if a["modal"] and b["modal"] else "soft"
    if not kind and (a["tense"] == "past" and not b["tense"] or b["tense"] == "past" and not a["tense"]) and not [t for t in a["times"] if t[:4] != "now "]:
        kind = "soft"
    if kind:
        (hard if kind == "hard" else soft).append("kind")
    turned = _turned(a, b)
    if turned:
        (hard if turned == "hard" else soft).append("direction" if turned == "hard" else "order")
    mine, theirs = a["light"] - b["light"] - {"have"}, b["light"] - a["light"] - {"have"}
    kinds = {k.split(":")[0] for k in a["kinds"] | b["kinds"]} or {""}
    if mine and theirs and not (kinds == {"where"} and mine | theirs <= {"get", "find"}) or (mine | theirs) - {"get", "find", "make"}.union(*(UNSAID.get(k, ()) for k in kinds)) or kinds == {"how"} and (mine | theirs) & {"get", "find"}:
        soft.append("words")
    elif mine | theirs and any(a["show"][w].endswith("ed") != b["show"][w].endswith("ed") for w in sa & sb):          # "reserve a desk" and "use a reserved desk"
        soft.append("words")
    elif a["kinds"] == {"what"} and any(a["show"][w] != b["show"][w] and {a["show"][w], b["show"][w]} & _DONE for w in sa & sb):          # "which invoices are paid" and "which invoices do we pay"
        soft.append("words")
    if any(n == m and x != y for n, x in a["whose"] for m, y in b["whose"]):
        soft.append("words")
    asked = a["kinds"] | b["kinds"]
    unsaid = _HAPPENS | (_BEGIN if "when:time" in asked else set()) if asked <= {"when", "when:time", "when:day", "until:due"} else set()          # "what time is the meeting" asks when it starts
    if sa & sb & {"hotel", "flight"}:          # nobody pays for a hotel at home; but lunch on a business trip is something else than lunch
        unsaid = unsaid | {"onbusiness"}
    if asked <= {"howmuch", "what"} and "limit" in sa & sb and not (sa & _SPEND and sb & _SPEND):          # "how much may I spend on a hotel" and "the hotel limit"
        unsaid = unsaid | _SPEND
    if asked == {"howmuch", "what"} and sa & sb & _VALUE["howmuch"]:          # "how much rent do we pay" and "what is the rent"
        unsaid = unsaid | {"pay"}
    if asked == {"howmuch", "what"} and any(w.startswith("per_") for w in sa & sb):          # "how much is it per week" and "what is the weekly rate"
        unsaid = unsaid | _RATE
    only = [[w for w in dict.fromkeys(x["words"]) if w not in other and w not in unsaid] for x, other in ((a, sb), (b, sa))]
    if any(a["words"].count(w) != b["words"].count(w) for w in _ACTORS & sa & sb):          # "what do I offer the customer" and "what does the customer offer the customer"
        soft.append("order")
    # a name is compared letter by letter: "Marks" is not "Mark", SUMIFS is not SUMIF
    for w in sa & sb:
        if w not in GROUPS.values() and a["show"].get(w, w) != b["show"].get(w, w) and " " not in a["show"][w] + b["show"][w] and {a["show"].get(w), b["show"].get(w)} & (a["names"] | b["names"]):
            only[0].append(w)
            only[1].append(w)
    if any({x, y} in _OPPOSITES for x in only[0] for y in only[1]):
        hard.append("words" if "before" not in only[0] + only[1] else "direction")
    shown = [[x["show"].get(w, w) for w in o] for x, o in zip((a, b), only)]
    return {"same": not hard and not soft and not only[0] and not only[1] and bool(sa or a["quotes"] or a["numbers"] or a["times"]), "hard": hard, "soft": soft, "words": shown}
