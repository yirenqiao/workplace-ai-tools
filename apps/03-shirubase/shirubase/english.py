"""What the program reads in English policies: the facts that can differ between two clauses, and references to other documents.
japanese.py has the same functions for Japanese regulations; rules_for() in conflicts.py chooses by the language of the text."""
from __future__ import annotations

import re
from functools import lru_cache

from ai_core import dates, regulation, words_en
from ai_core.words_en import MONTH, SMALL, TENS

LEAST = .74             # similarity below which two clauses are about different things
CLOSE = .84             # so alike that the model reads the pair even when code sees no difference. What it finds there is only a suspicion
SURE = .81              # below this, what the model calls a contradiction is often about two different matters: shown as a suspicion
FOCUS = .2              # what the two most alike sentences that differ add to the similarity of their clauses, for the order in which pairs are read
ALIKE = .5              # without a model: how alike two sentences have to be before their different numbers are worth showing
GENERAL = re.compile(r"^(?:Purpose|Scope|Introduction|Welcome|Definitions|About .*|Who (?:it|this) .*applies to|General)$", re.I)       # clauses that every policy has

# ---------------------------------------------------------------- numbers, times and amounts
_ONES = "|".join(list(SMALL)[1:10])
_N = rf"(?:\d[\d,]*(?:\.\d+)?|(?:{'|'.join(TENS)})(?:[ -](?:{_ONES}))?|{'|'.join(SMALL)})"
_YEARLY = {"day": 365, "week": 52, "fortnight": 26, "month": 12, "quarter": 4, "year": 1}
_ADVERB = {"daily": 365, "weekly": 52, "fortnightly": 26, "monthly": 12, "quarterly": 4, "annually": 1, "yearly": 1}
_DAYS = {"hour": 1 / 24, "day": 1, "working day": 1, "night": 1, "week": 7, "fortnight": 14, "month": 365 / 12, "year": 365}
_PERIOD = "hour|day|night|week|fortnight|month|quarter|year"
_DESCRIBING = r"(?:(?:consecutive|calendar|full|whole|clear|more|further|extra|additional|paid|unpaid|study|working|business|other|separate|different|written|new|signed|independent)\s+)*"
_RATE = rf"(?:\s*(?:,\s*)?(?:a|an|per|each|every|for each|for every|in (?:a|an|any|each|every))\s+(?:{_N}\s+)?(?:working )?(?:{_PERIOD}|head|person|mile|item|trip|visit|stay)s?\b)?"
_WHEN = re.compile(rf"{dates.ANY}|\b{MONTH} \d{{4}}\b|\b(?:19|20)\d\d(?:[-/]\d\d)?\b")                        # when a rule starts is not what it says
_CODE = re.compile(r"\b(?:sections?|clauses?|paragraphs?|para|articles?|rules?|appendix|annex|schedule|part|chapter|step|version|edition|form|room|floor|extension|ext\.?|line)\s+\d[\d.]*(?:(?:,| and| or| to) \d[\d.]*)*"
                   r"|\b[A-Z]{1,5}-[A-Z]?\d+\b|\b0\d{2,4}[ \d]{6,}|\b[A-Z]\d\b", re.I)
_PATTERNS = [(kind, re.compile(p, re.I)) for kind, p in (
    ("yearly", rf"\b(?P<n>once|twice|{_N} times)\s+(?:a|an|per|each|every|in (?:a|any|each|every))\s+(?:(?P<k>{_N})\s+)?(?P<u>day|week|fortnight|month|quarter|year)s?\b"),
    ("yearly", rf"\bevery\s+(?:(?P<k>{_N}|other|second)\s+)?(?P<u>day|week|fortnight|month|quarter|year)s?\b"),
    ("adverb", r"\b(?P<u>daily|weekly|fortnightly|monthly|quarterly|annually|yearly)\b(?!\s+(?:allowance|rate|limit|wage|pay))"),
    ("£", rf"£\s?(?P<n>\d[\d,]*(?:\.\d+)?)\s?(?P<x>k|m|thousand|million)?\b{_RATE}|\b(?P<n2>\d[\d,]*(?:\.\d+)?)\s?pounds\b{_RATE}"),
    ("%", rf"\b(?P<n>{_N})\s?(?:%|per ?cent\b)"),
    ("times", rf"\b(?P<n>{_N}) times (?:the|your|their)\b"),
    ("o'clock", r"\b(?P<h>\d{1,2})(?:[.:](?P<min>\d{2}))?\s?(?P<half>a|p)\.?m\b\.?|\b(?P<h2>[01]?\d|2[0-3]):(?P<min2>[0-5]\d)\b"),
    ("time", rf"\b(?P<n>{_N})[\s-]+{_DESCRIBING}(?P<u>minute|hour|day|night|week|fortnight|month|year)s?\b{_RATE}"),
    ("time", r"\b(?P<half2>half an?) (?P<u>hour|day)\b"),
    ("time", rf"\b(?:within|after|for|least|most|than|to|before|in|under|over)\s+(?P<one>an?) (?P<u>{_PERIOD})\b|\b(?P<one2>an?) (?P<u2>{_PERIOD})(?='s notice| before| in advance| ahead| earlier| beforehand| later| or (?:more|less))"),
    ("age", r"\b(?:under|over|aged|age of|turns?|child is|children are|they are|you are|be)\s+(?P<n>\d{2})\b(?!\s*(?:%|[a-z]*(?:day|week|month|year|hour|minute|people|mile|kg|pound)))"),
    ("th", rf"\b(?P<n>\d{{1,2}})(?:st|nd|rd|th)\b(?!\s+(?:edition|floor|{MONTH}))"),
    ("th", r"\b(?P<w>first|second|third|fourth|fifth|sixth|seventh|tenth)\s+(?:working |business |calendar )?day of\b|\b(?P<last>(?:end|last (?:working )?day) of (?:the|each|every) month)\b"),
    ("date", rf"\b(?P<d>\d{{1,2}})(?:st|nd|rd|th)?\s+(?P<m>{MONTH})\b"),
    ("in month", rf"\b(?P<m>{MONTH})\b"),
    ("weekday", r"\b(?P<day>(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day)s?\b"),
    ("count", rf"\b(?P<n>{_N})\s+{_DESCRIBING}(?P<u>[a-z]{{3,}}|kg|km|cm|mm|m)\b"))]
# amounts that are written as words. They are compared, but never shown as "it still says 1 day".
_WORDS = [(re.compile(p, re.I), v) for p, v in (
    (r"\b(?:noon|midday)\b", (12, "o'clock")), (r"\bmidnight\b", (24, "o'clock")),
    (r"\bthe (?:day|evening|afternoon) before\b|\bthe previous (?:working )?day\b|\bthe (?:next|following) (?:working )?day\b", (1, "day")),
    (r"\b(?:the|that) same (?:working )?(?:day|morning|evening|shift)\b|\bon the day\b(?! before)|\b(?:immediately|at once|straight ?away|right away|without delay)\b", (0, "day")),
    (r"\bfree of charge\b|\bfor free\b|\bat no (?:cost|charge)\b|\b(?:is|are) free\b(?! to\b| of\b| from\b)", (0, "£")),
    (r"\bdouble (?:time|pay|the)\b|\btwice the\b", (2, "times")), (r"\btime and a half\b", (1.5, "times")),
    (r"\bhalf(?:[- ]price| (?:of )?(?:the|your|their) (?:\w+ )?(?:fees?|costs?|price|amount|salary|pay|wages?|charge))\b", (50, "%")),
    (r"\bin full\b|\bfull (?:refund|cost|price|amount|salary|pay)\b", (100, "%")))]
_ORDINAL = {w: n for n, w in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth".split(), 1)}
_WEEKDAYS = "monday tuesday wednesday thursday friday saturday sunday".split()
_NO_UNIT = words_en.STOP | {"times", "way", "ways", "blocks", "following", "kind", "kinds", "side", "sides"}
_PEOPLE = {words_en.stem(w) for w in ("employees", "persons", "colleagues", "staff", "members", "people")}


def _number(text: str) -> float:
    text = text.lower().replace(",", "")
    return float(text) if text[0].isdigit() else float(sum(SMALL.get(w, 0) + TENS.get(w, 0) for w in re.split(r"[ -]", text)))


def _read(kind: str, m: re.Match) -> tuple[float, str] | None:
    g = m.groupdict()
    if kind == "yearly":
        n = {"once": 1, "twice": 2}.get((g.get("n") or "once").lower()) or _number(g["n"].rsplit(" ", 1)[0])
        k = 2 if (g["k"] or "").lower() in ("other", "second") else _number(g["k"]) if g["k"] else 1
        return round(n * _YEARLY[g["u"].lower()] / (k or 1)), "times a year"
    if kind == "adverb":
        return _ADVERB[g["u"].lower()], "times a year"
    if kind == "£":
        return _number(g["n"] or g["n2"]) * {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6}.get((g["x"] or "").lower(), 1), "£"
    if kind == "o'clock":
        hour = int(g["h"] or g["h2"])
        return (hour % 12 + 12 * (g["half"].lower() == "p") if g["half"] else hour) + int(g["min"] or g["min2"] or 0) / 60, "o'clock"
    if kind == "time":
        unit = (g.get("u") or g.get("u2")).lower()
        n = _number(g["n"]) if g.get("n") else .5 if g.get("half2") else 1.0
        if unit == "quarter":
            return 3 * n, "month"
        if g.get("n") and unit == "day" and re.search(r"\b(?:a|per|each|every|in (?:a|any|each|every)) (?:week|month)$", m.group(), re.I):
            return n, "day a week"          # a rhythm; it says nothing against "by 9 am on the same day"
        return (n / 60, "hour") if unit == "minute" else (n, "working day" if unit == "day" and re.search(r"\b(?:working|business)\b", m.group(), re.I) else unit)
    if kind == "th":
        return (31 if g.get("last") else _ORDINAL[g["w"].lower()] if g.get("w") else int(g["n"])), "th"
    if kind == "date":
        return words_en.month(g["m"]) * 100 + int(g["d"]), "date"
    if kind == "in month":
        return words_en.month(g["m"]), "in month"
    if kind == "weekday":
        return _WEEKDAYS.index(g["day"].lower()), "weekday"
    if kind == "count":
        unit = words_en.stem(g["u"].lower())
        return None if g["u"].lower() in _NO_UNIT or g["n"].lower() == "one" and unit not in _PEOPLE else (_number(g["n"]), "people" if unit in _PEOPLE else "quot" if unit.startswith("quot") else unit)
    return _number(g["n"]), kind


def _marks(text: str) -> str:
    return regulation.norm(text).translate({0x2018: "'", 0x2019: "'", 0x201C: '"', 0x201D: '"', 0x2013: "-", 0x2014: "-"})


@lru_cache(maxsize=8192)
def _written(text: str) -> tuple[tuple[tuple[float, str], ...], str]:
    """The amounts that stand in the text as numbers or number words, and what is left of the text."""
    text, found = _CODE.sub(" ; ", _WHEN.sub(" ; ", _marks(text))), []
    for kind, pattern in _PATTERNS:
        def take(m: re.Match, kind: str = kind) -> str:
            one = _read(kind, m)
            found.extend([one] if one else [])
            return " ; " if one else m.group()
        text = pattern.sub(take, text)
    return tuple(found), text


def quantities(text: str) -> list[tuple[float, str]]:
    """[(value, unit)]: "within two weeks" -> (2, week); "twice a year" -> (2, times a year); "5.30 pm" -> (17.5, o'clock); "£95 a night" -> (95, £)"""
    found, rest = _written(text)
    return [*found, *(amount for pattern, amount in _WORDS if pattern.search(rest))]


def _unlike(a: set, b: set) -> tuple[set, set]:
    """What stands in only one of the two. 4 weeks and a month count as the same."""
    near = lambda x, y: x == y or min(x, y) > 0 and max(x, y) / min(x, y) <= 1.09      # noqa: E731
    return {x for x in a if not any(near(x, y) for y in b)}, {y for y in b if not any(near(x, y) for x in a)}


def other_numbers(a: str, b: str) -> bool:
    """Both name an amount of the same kind that the other one does not have. "£95" and "£95, in London £140" fit together."""
    qa, qb = quantities(a), quantities(b)
    for unit in {u for _, u in qa} & {u for _, u in qb}:
        va, vb = {v for v, u in qa if u == unit}, {v for v, u in qb if u == unit}
        if va - vb and vb - va:
            return True
    da, db = _unlike({v * _DAYS[u] for v, u in qa if u in _DAYS}, {v * _DAYS[u] for v, u in qb if u in _DAYS})
    if not da or not db:
        return False
    low, high = sorted((min(da), min(db)))
    return high <= 40 * (low if 0 < low < 1 else max(1, low))         # "24 hours" and "3 days" can be compared; "6 years" and "5 days" are never about the same thing


# Two amounts can only contradict each other when they are about the same thing. The heading says it best.
_ITEMS = [re.compile(p, re.I) for p in (
    r"\b(?:daily|subsistence|meal) allowance|per diem|subsistence", r"hotel|accommodation|\brooms?\b|overnight stay", r"\b(?:rail|train|taxi|fares?|mileage|flights?|fly)\b", r"\b(?:meals?|lunch|dinner|breakfast|food)\b",
    r"bereave|funeral|\bdies\b", r"\bsick|\bill(?:ness)?\b|fit note", r"\bgifts?\b", r"\bvalid|expir", r"\b(?:keep|kept|retain|retention|stored?|destroy|destroyed|deleted?)\b", r"\bbonus", r"entertain", r"\bdeposits?\b|refund", r"\bpasswords?\b",
    r"\bdiscounts?\b", r"\bprobation", r"\bovertime\b")]


def items(heading: str, text: str) -> set[int]:
    return {i for i, p in enumerate(_ITEMS) if p.search(heading)} or {i for i, p in enumerate(_ITEMS) if p.search(text)}


# ---------------------------------------------------------------- who, and what is allowed
_ROLE = r"(?:managers?|directors?|supervisors?|officers?|leaders?|heads?|partners?|owners?|coordinators?|administrators?|controllers?|secretary|receptionists?|wardens?|chef|foreman|engineers?|nurses?|vets?|doctors?|team|department|committee|board|desk|office)"
_NOT_A_TITLE = (r"(?!(?:the|a|an|your|our|their|his|her|its|each|every|any|all|no|this|that|other|another|of|by|to|from|with|and|or|for|in|on|at|as|both|either|more|than|new|same|own|senior|whole|two|three|one|"
                r"tell|ask|inform|call|ring|phone|contact|notify|see|if|when|unless|only|is|are|be|may|must|can|will|needs?|approved|signed|agreed|reported|through|under|via|company|staff)\b)")
_ACTOR = re.compile(rf"\b(?:head|director|chair) of (?:the )?(?:(?-i:[A-Z][a-z]+(?: [A-Z][a-z]+)?)|department|section|sales|operations)\b|\b(?:{_NOT_A_TITLE}[a-z][\w-]*\s+){{0,2}}{_ROLE}\b", re.I)
_DEPT = re.compile(r"\b(?:HR|IT|Human Resources|Finance|Operations|Payroll|Accounts|Sales|Marketing|Facilities|Reception|Legal|Compliance|Purchasing|Procurement|Quality|Logistics|Production|Maintenance|Security|Administration|Client Services|Customer Services?)\b"
                   r"(?!\s+(?:Policy|Guide|Handbook|Procedure|Manual))|\breception\b")


@lru_cache(maxsize=8192)
def actors(text: str) -> set[str]:
    """Who decides, does or is told something: "line manager", "managing director", "hr". A manager without a name counts as the line manager."""
    text = _marks(text)
    found = {re.sub(r"\s+", " ", m.group()).strip().lower() for m in _ACTOR.finditer(text)} | {m.group().lower() for m in _DEPT.finditer(text)}
    found = {re.sub(r"(?<=[a-z]{3})s$", "", x) for x in found} - {"office", "department", "team", "board", "head", "owner"}
    return {"line manager" if x in ("manager", "supervisor") else x for x in found}


def other_actors(a: str, b: str, loose: bool) -> bool:
    pa, pb = actors(a), actors(b)
    return bool(pa and pb and (pa != pb if loose else not (pa <= pb or pb <= pa)))


_LIMIT = re.compile(r"\b(?:no|not) (?:more|less|later|earlier|longer|fewer) than\b|\bat no (?:cost|charge)\b|\bnot only\b", re.I)
_CONDITION = re.compile(r"\b(?:if|when|where|whenever|unless|until|once|as long as|provided|anyone who|anybody who|staff who|people who|those who)\b[^,.;]*", re.I)       # "If you cannot find a room, ..." forbids nothing
_NO = re.compile(r"\b(?:not|never|cannot|nobody|no one|none|neither|forbidden|prohibited|banned|excluded|refused|only)\b|n't\b|\bno (?=[a-z])", re.I)
_FREE = re.compile(r"\b(?:(?:can|may) (?:decide|choose)|decide for (?:your|them)sel(?:f|ves)|optional|voluntary|up to (?:you|them)|if you (?:like|wish|prefer|want)|(?:own|your) discretion|(?:do|does|did) not (?:have|need) to|don't (?:have|need) to|need not|not (?:required|necessary|compulsory|mandatory)|recommended)\b", re.I)
_BOUND = re.compile(r"\b(?:must|always|at all times|throughout|everyone|everybody|required|mandatory|compulsory|obligatory|without exception|no (?:discretion|exceptions?)|has to|have to|not allowed)\b", re.I)
_COMMON = frozenset(words_en.stem(w) for w in "company staff member employee person people work working day time make take use need must ask tell give get place case allowed permitted possible required necessary".split())
_FORMS = {form: verb for verb, forms in {"eat": "eaten ate", "take": "taken took", "give": "given gave", "drive": "driven drove", "wear": "worn", "keep": "kept", "send": "sent", "pay": "paid", "leave": "left", "bring": "brought", "hold": "held", "do": "done",
                                         "tell": "told", "buy": "bought", "lose": "lost", "write": "written", "choose": "chosen", "sell": "sold", "put": "putting", "make": "made", "wash": "washed"}.items() for form in forms.split()}


@lru_cache(maxsize=8192)
def content(text: str) -> set[str]:
    return {words_en.stem(_FORMS.get(w, w)) for w in re.findall(r"[a-z][a-z'-]*[a-z]", _marks(text).lower()) if w not in words_en.STOP and len(w) > 2 and w not in SMALL} - _COMMON


def _shared(a: str, b: str) -> int:
    """How many words with a meaning two sentences share. Other words for the same thing count."""
    x, y = content(a), content(b)
    return len({w for w in x if w in y or words_en.RELATED.get(w, frozenset()) & y})


@lru_cache(maxsize=8192)
def _says_no(sentence: str) -> bool:
    return bool(_NO.search(_CONDITION.sub(" ", _LIMIT.sub(" ", _marks(sentence)))))


def allowed(a: str, b: str) -> bool:
    """One sentence says no, and a sentence of the other text about the same thing does not; or one leaves open what the other demands."""
    for x in sentences(a):
        for y in sentences(b):
            if _says_no(x) != _says_no(y) and _shared(x, y) >= min(2, len(content(x)), len(content(y))):
                return True
            free, bound = ([bool(p.search(_marks(s))) for s in (x, y)] for p in (_FREE, _BOUND))
            if (free[0] and bound[1] and not free[1] or free[1] and bound[0] and not free[0]) and _shared(x, y):
                return True
    return False


# ---------------------------------------------------------------- the order of steps, and one of several ways
_STEP = re.compile(r"\b(?:first|then|afterwards|after|before|next|finally|last|once|beforehand)\b", re.I)


@lru_cache(maxsize=8192)
def _steps(text: str) -> list[set[str]]:
    """The parts of a text in the order in which they are done: "Do B after A", "Before B, do A" and "A, then B" are all A, B."""
    out: list[set[str]] = []
    for sentence in sentences(text):
        s = sentence.strip(" .")
        if m := re.match(r"(?:After|Once|When|As soon as)\s+(.+?),\s*(.+)$", s, re.I):
            parts = [m[1], m[2]]
        elif m := re.match(r"Before\s+(.+?),\s*(.+)$", s, re.I):
            parts = [m[2], m[1]]
        elif m := re.match(r"(.+?)\s+(?:only )?(?:after|once|as soon as)\s+(?!that\b)(.+)$", s, re.I):
            parts = [m[2], m[1]]
        elif m := re.match(r"(.+?)\s+before\s+(.+)$", s, re.I):
            parts = [m[1], m[2]]
        else:
            parts = re.split(r"\s*(?:,|;)?\s*\b(?:and then|then|after that|afterwards|next|finally|last of all)\b\s*,?\s*|\s+and\s+", s)
        out += [content(p) for p in parts if content(p)]
    return out


def other_order(a: str, b: str) -> bool:
    """"First wash your hands, then put on the apron" and "Put on the apron first, then wash your hands\""""
    if not (_STEP.search(a) and _STEP.search(b)):
        return False
    pa, pb = _steps(a), _steps(b)
    at = lambda parts, w: next((i for i, p in enumerate(parts) if w in p), -1)      # noqa: E731
    both = [w for w in dict.fromkeys(w for p in pa for w in sorted(p)) if at(pb, w) >= 0]
    return any((at(pa, x) - at(pa, y)) * (at(pb, x) - at(pb, y)) < 0 for i, x in enumerate(both) for y in both[i + 1:])


# Of each line only one can be right for the same matter
_WAYS = [[re.compile(p, re.I) for p in line] for line in (
    (r"\bfirst[- ]class\b", r"\bstandard[- ]class\b", r"\bbusiness[- ]class\b", r"\beconomy\b"), (r"\bunpaid\b|without pay", r"(?<!un)\bpaid (?:leave|day|time|break)|with pay|full pay"),
    (r"\bby (?:tele)?phone\b|\b(?:phone|ring|call) (?!of|for)", r"\bby e-?mail\b|\bemail (?:to|your|the)\b", r"\bin writing\b|\bby (?:post|letter)\b", r"\bin person\b", r"\bby text\b|\btext (?:to|your)\b", r"\bin the (?:\w+ ){0,3}(?:system|app|portal)\b|\bonline\b"),
    (r"\bon paper\b|\bpaper (?:copy|form|file)|\bprint(?:ed|out)?\b", r"\belectronic|\bscan(?:ned|s)?\b|\bdigital"),
    (r"\bcompany (?:pays|covers|bears|will pay)|\bpaid (?:for )?by the company|at the company's (?:cost|expense)|reimbursed", r"\b(?:driver|employee|you|staff|they)(?: must| have to| has to)? pays?\b|own (?:cost|expense|pocket)|paid (?:for )?by the (?:driver|employee)"),
    (r"\bin cash\b|\bcash only\b", r"\bbank transfer\b", r"\bby card\b", r"\bby cheque\b"), (r"\bat (?:the )?(?:start|beginning)\b", r"\bat the end\b"), (r"\bin advance\b|\bbeforehand\b|\bprior\b", r"\bafterwards\b|\bin arrears\b"), (r"\bred\b", r"\byellow\b", r"\bblue\b", r"\bgreen\b", r"\bblack\b", r"\bwhite\b"))]


def other_way(a: str, b: str) -> bool:
    """"by phone" and "by email", "first class" and "standard class", "the company pays" and "the driver pays\""""
    a, b = _marks(a), _marks(b)
    for line in _WAYS:
        wa, wb = {i for i, p in enumerate(line) if p.search(a)}, {i for i, p in enumerate(line) if p.search(b)}
        if wa and wb and not wa & wb:
            return True
    return False


# ---------------------------------------------------------------- sentences and amounts for the screen
@lru_cache(maxsize=8192)
def sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\"“'(])|\n", text) if len(s.strip()) > 8]


def alike(a: str, b: str) -> float:
    """Share of the words with a meaning that two sentences have in common, without their numbers."""
    return 2 * _shared(a, b) / max(1, len(content(a)) + len(content(b)))


def amounts(text: str) -> set[str]:
    """Amounts as they are shown to a person: "£95", "10 days", "5.30 pm\""""
    def shown(v: float, unit: str) -> str:
        n = f"{v:,.2f}".rstrip("0").rstrip(".")
        if unit in ("£", "%"):
            return f"£{n}" if unit == "£" else f"{n}%"
        if unit == "o'clock":
            return f"{(int(v) - 1) % 12 + 1}{f'.{round(v % 1 * 60):02}' if v % 1 else ''} {'am' if v < 12 else 'pm'}"
        return f"{round(v * 60)} minutes" if unit == "hour" and v < 1 else f"{n} {unit}{'s' if v != 1 else ''}"
    return {shown(v, u) for v, u in _written(text)[0] if v and u in ("£", "%", "o'clock", *_DAYS)}


# ---------------------------------------------------------------- references to other documents
_KIND = r"(?:Polic(?:y|ies)|Handbook|Procedures?|Guid(?:es?|elines?|ance)|Manual|Plan|Standards?|Code of (?:Conduct|Practice|Ethics)|Regulations|Instructions|Charter|Scheme|Protocol|Checklist)"
_TITLE = re.compile(rf"\b[A-Z][\w'&/-]*(?:\s+(?:[A-Z][\w'&/-]*|and|for|of|to|from|on|the|in|at|with|&))*?\s+{_KIND}\b")
_SMALL_TITLE = re.compile(r"\b(?:(?:set out|described|explained|defined|given|laid down|listed) in|under|see(?: also)?|refer to|in line with|in accordance with|according to|follow|of|in) (?:the|our) "
                          rf"(?P<title>(?:[\w'&/-]+\s+){{1,6}}?{_KIND.lower()})\b")
_LEADING = re.compile(r"^(?:(?:The|Our|See|This|These|Your|In|Under|Please|If|When|Follow|Read|Use|As|And|Also|For|From|With|Each|Every|All|Any|A|An|Other|Company|Refer|To|to|the|of|and|in)\s+)+")
_VAGUE = re.compile(r"^(?:this|that|relevant|current|new|old|own|following|same|company|company's|insurance|general|separate|other|another|existing)\b", re.I)
_PLACE = re.compile(r"\b(?:(?:sections?|clauses?|paragraphs?|paras?\.?|articles?|rules?)\s+(?P<list>\d+(?:\.\d+)*(?:(?:,\s*|\s+(?:and|or|to)\s+)\d+(?:\.\d+)*)*)|(?P<app>appendix|annex|schedule)\s+(?P<letter>[A-Z]|\d{1,2}))\b(?:\s?\([a-z0-9]{1,4}\))?", re.I)
_OF = re.compile(r",?\s+(?:of|in|under|from)\s+(?:the\s+|our\s+)?[\"']?")
_AFTER_TITLE = re.compile(r"[\"']?\s*(?:\([^)]{0,30}\)\s*)?[,(:-]*\s*(?:see\s+|in\s+|at\s+|under\s+)?", re.I)


def references(text: str, titles: list[str] = ()) -> list[dict]:
    """[{title, no, words}]: "section 7.2 of the Travel and Expenses Policy", "as set out in the Purchasing Policy". An empty title means the document itself ("see clause 12").

    titles: the names of the documents that are there. "How to Claim Expenses" can only be recognised by them."""
    text = _marks(text)
    named: list[tuple[int, int, str]] = []

    def add(start: int, end: int, title: str) -> None:
        if not any(a < end and start < b for a, b, _ in named):
            named.append((start, end, title))
    for title in sorted((x for x in set(titles) if " " in x), key=len, reverse=True):
        for m in re.finditer(r"\b" + r"\s+".join(map(re.escape, _marks(title).split())) + r"\b", text, re.I):
            add(*m.span(), title)
    for m in _TITLE.finditer(text):
        start = m.start() + (len(lead.group()) if (lead := _LEADING.match(m.group())) else 0)
        if " " in text[start:m.end()] and not re.match(r"(?:Insurance|Highway) ", text[start:m.end()]):
            add(start, m.end(), text[start:m.end()])
    for m in _SMALL_TITLE.finditer(text):
        if not _VAGUE.match(m["title"]):
            add(*m.span("title"), m["title"])
    out, used = [], set()

    def said(start: int, end: int) -> str:
        words = text[start:end]
        return words + ")" if "(" in words and ")" not in words and text[end:end + 1] == ")" else words
    for m in _PLACE.finditer(text):
        numbers = [f"{m['app'].title()} {m['letter'].upper()}"] if m["app"] else re.findall(r"\d+(?:\.\d+)*", m["list"])
        owner = next((n for n in named if n[0] >= m.end() and _OF.fullmatch(text[m.end():n[0]])), None) or next((n for n in named if n[1] <= m.start() and _AFTER_TITLE.fullmatch(text[n[1]:m.start()])), None)
        if owner:
            used.add(owner)
            out += [{"title": owner[2], "no": no, "words": said(min(owner[0], m.start()), max(owner[1], m.end()))} for no in numbers]
        elif not re.match(r"\s+(?:of|in|under|to)\s+(?!this\b)", text[m.end():]):          # "section 4 of the Act" is somebody else's
            out += [{"title": "", "no": no, "words": m.group()} for no in numbers]
    return out + [{"title": n[2], "no": "", "words": text[n[0]:n[1]]} for n in sorted(named) if n not in used]
