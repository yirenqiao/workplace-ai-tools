"""The texts of one language, and numbers and periods written the way that language writes them. A language is one file in locales/."""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from ai_core import i18n

from . import when

LOCALES = Path(__file__).resolve().parent / "locales"
SCALED = re.compile(r"^(?:百?万|千|十?亿|億|百万|thousand|million|billion|k)", re.I)
_MONEY = re.compile(r"([£$€])\s?(000|k|m|bn)?")
_SIZED = re.compile(r"(thousand|million)\b\s?(.*)", re.I)
_FACTOR = {"000": 1e3, "k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "bn": 1e9}
_NAMES = re.compile(r"(?:January|February|March|April|May|June|July|August|September|October|November|December|Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)(?:day)?\b|Christmas|Easter|Brit|Engl|Scot|Welsh|Irish|French|German")
_AS_IS = {"story.gap", "story.and"}
_LOWER = {"story.whole", "story.in", "story.both", "story.of"}


def parts_of(unit: str) -> tuple[str, float, str]:
    """£000 -> (£, 1000, ""); thousand kWh -> ("", 1000, kWh); people -> ("", 1, people)"""
    if m := _MONEY.fullmatch(unit):
        return m[1], _FACTOR.get(m[2] or "", 1), ""
    if m := _SIZED.fullmatch(unit):
        return "", _FACTOR[m[1].lower()], m[2]
    return "", 1, unit


def short(x: float) -> str:
    """1.23, 12.3, 123.4 (of a million)"""
    text = f"{x:,.{2 if x < 9.995 else 1}f}"
    return text.rstrip("0").rstrip(".")


class Words:
    def __init__(self, lang: str):
        self.lang, self.texts, self.suited = lang, i18n.bundle(lang, LOCALES), False
        self.scales = [(float(a), b) for a, b in (p.split("=") for p in self.texts["num.scales"].split("|"))]

    def __call__(self, key: str, **params) -> str:
        text = self.texts.get(key, key)
        for name, value in params.items():
            text = text.replace("{" + name + "}", str(value))
        if self.lang == "en" and key.startswith("story.") and key not in _AS_IS:
            text = re.sub(r" (?=[ ,.:;?]|$)", "", text)          # a place that stayed empty
            text = re.sub(r"\b(the (?:highest |lowest |higher |lower )?)the (?=“)", r"\1", text, flags=re.I)          # the highest “In service” figure
            if key not in _LOWER and ".short" not in key:
                text = text[:1].upper() + text[1:]
        return text

    def has(self, key: str) -> bool:
        return key in self.texts

    # -- periods ---------------------------------------------------------------------------------------------------------------
    def like(self, table: dict) -> Words:
        """A table that says FY2026 gets an article that says FY2026, not 2026/27: which year is meant is known only to those who wrote it."""
        said = [str(t) for t in [*list(table["raw"].values())[:3000], *(c["name"] for c in table["columns"])]]
        if self.lang != "en" or self.suited:
            return self
        texts, own = {}, [t for t in said if re.search(r"\bFY ?\d", t, re.I)]
        if own and not any(re.search(r"\d ?[/-] ?\d", t) for t in own):
            texts = {f"time.{k}": self.texts[f"time.{k}"].replace("{y}/{next}", "FY{y}").replace("{yy}/{next}", "FY{yy}") for k in ("fiscal", "fiscal.short", "quarter.fy", "quarter.fy.short", "half.fy", "half.fy.short")}
        if not any(re.search(r"\bQ ?[1-4]|[1-4]Q|\bq(?:uar)?te?r ?[1-4]", t, re.I) for t in said):          # "Apr-Jun 2025" and "quarter ending 30/06/2025" are no "Q2": in a financial year it is the first quarter
            texts |= {"time.quarter": "{first}–{last} {y}", "time.quarter.short": "{fff}–{lll} {yy}", "time.quarter.name": "{first}–{last}"}
        other = object.__new__(Words)
        other.lang, other.scales, other.texts, other.suited = self.lang, self.scales, {**self.texts, **texts}, True
        return other

    def period(self, key: str, short: bool = False) -> str:
        return when.label(key, self, short)

    def span(self, times: list[str], t: list[int]) -> str:
        """A range of periods: 2025/26 when it is exactly that, otherwise April to September 2025"""
        a, b = times[t[0]], times[t[1]]
        if a == b:
            return self.period(a)
        if year := self._year(a, b):
            return self.period(year)
        if when.grain_of(a) == "week":
            return self("time.span.week", n=t[1] - t[0] + 1, a=self.period(a[1:]), y=a[1:5], m=int(a[6:8]), d=int(a[9:]))
        if self.has("time.span.year") and when.grain_of(a) == when.grain_of(b) == "month" and a[:4] == b[:4]:
            return self("time.span.year", a=self.period(a), first=self.period(f"M{a[5:7]}"), b=self.period(b), m=int(b[5:]))
        return self("time.span", a=self.period(a), b=self.period(b))

    @staticmethod
    def _year(a: str, b: str) -> str | None:
        s, e = when.start(a), when.end(b)
        if s and e and when.grain_of(a) in ("month", "quarter", "half") and (e.year - s.year, e.month, e.day) == (1, s.month, s.day):
            return f"FY{s.year}" if s.month == 4 else str(s.year) if s.month == 1 else None
        return None

    def on(self, key: str) -> str:
        """in June 2025, on 3 June 2025"""
        return self("time.on.day" if when.grain_of(key) == "day" else "time.on", t=self.period(key))

    def during(self, times: list[str], t: list[int]) -> str:
        """in 2025/26, in January–November 2026, on 3 June 2026"""
        if t[0] == t[1]:
            return self.on(times[t[0]])
        return self("time.on", t=self.span(times, t))

    # -- names (English only: the other languages have no forms) -------------------------------------------------------------------
    def low(self, name: str) -> str:
        """No capital in the middle of a sentence, except where the word keeps its own"""
        if self.lang == "en" and re.match(r"(?:did|not|no|on|in|over|under|out|off)\b|\w+ed$", name, re.I) or self.lang == "en" and re.fullmatch(r"actual|planned", name, re.I):          # "Did not attend", "On time", "Booked": no noun, so it is quoted
            return f"the “{name}” figure"
        return name[0].lower() + name[1:] if self.lang == "en" and name[1:2].islower() and not _NAMES.match(name) else name

    def whose(self, what: str, who: str, whole: bool = False) -> str:
        """Dunmere sales; sales for Catering supplies; total sales"""
        if self.lang != "en":
            return self("story.of", what=what, who=who)
        if whole:
            return what if re.match(r"total|average|number", what, re.I) else what.replace(" figure", " total") if what.startswith("the “") else f"total {what}"
        plain = re.match(r"[A-Za-z]", what) and len(what.split()) <= 3 and re.search(r"[A-Za-rt-z\d]$", who) and len(who) <= 28 and "," not in who and not re.search(r"\bof\b|“", what)
        return f"{who} {what}" if plain else self("story.of", what=what, who=who)

    def possessive(self, who: str) -> str:
        return who if self.lang != "en" else who + ("’" if re.search(r"[^s]s$", who) else "’s")

    def plural(self, name: str) -> str:
        name = self.low(name)
        if self.lang != "en" or re.search(r"(?<!s)s$", name):
            return name
        if m := re.match(r"(\w+)( (?:of|in|per) .+)", name):          # types of item
            return self.plural(m[1]) + m[2]
        return re.sub(r"(?<=[^aeiou])y$", "ie", name) + ("es" if re.search(r"(?:s|x|ch|sh)$", name) else "s")

    def singular(self, name: str) -> str:
        if self.lang != "en" or not re.search(r"(?<!s)s$", name):
            return name
        return re.sub(r"ies$", "y", name) if name.endswith("ies") else re.sub(r"(?<=ch|sh|ss)es$|(?<=x)es$|(?<=\bbus)es$|s$", "", name, count=1)

    def degree(self, name: str, unit: str, up: bool) -> str:
        """The {more staff}, the {higher the sales}"""
        if self.lang == "en" and not unit and re.search(r"(?<!s)s$|\bstaff$", name):
            return f"{'more' if up else 'fewer'} {name}"
        return f"{'higher' if up else 'lower'} the {name}"

    def listing(self, names: list[str]) -> str:
        return self("story.and").join(names) if self.lang != "en" or len(names) < 3 else ", ".join(names[:-1]) + self("story.and") + names[-1]

    # -- numbers -----------------------------------------------------------------------------------------------------------------
    def number(self, v: float, form: str = "level", unit: str = "") -> str:
        """form: level | pct | points | times | share | rank | count | r. The sign is told by the sentence, not by the number."""
        a = abs(v)
        if form in ("pct", "share"):
            return f"{a:,.0f}%" if a >= 100 else f"{a:.1f}%"
        if form == "points":
            return self("num.points", n=f"{a:.1f}")
        if form == "times":
            return self("num.times", n=f"{a:.1f}" if a >= 1.05 or a == 0 else f"{a:.2f}")
        if form == "r":
            return f"{v:.2f}".replace("-", "−")
        if form == "rank":
            n = int(v)
            return self("num.rank", n=n, th={1: "st", 2: "nd", 3: "rd"}.get(n % 10 if n % 100 not in (11, 12, 13) else 0, "th"))
        minus = "−" if v < 0 and form == "level" else ""
        if unit in ("%", "％"):
            return f"{minus}{a:.1f}%"
        sign, factor, rest = parts_of(unit)
        if sign or self.lang == "en":
            return minus + self._english(a * factor, sign, rest, form, factor)
        small = re.match(r"(?:千|thousand )(?=[^\s])", unit) if 0 < a < 10 and form == "level" else None
        if small:          # 0.72千円 is 718円
            return self.number(round(v * 1000), "level", unit[small.end():])
        if a >= 1e6 and not SCALED.match(unit):
            for size, name in self.scales:
                if a >= size:
                    x = a / size
                    return minus + self._unit(f"{x:,.{max(0, 4 - len(str(int(x))))}f}", unit, name)
        return minus + self._unit(self._digits(a, form), unit)

    @staticmethod
    def _digits(a: float, form: str) -> str:
        return f"{a:,.0f}" if form == "count" or abs(a - round(a)) < 1e-9 else f"{a:,.{0 if a >= 1000 else 1 if a >= 10 else 2}f}"

    def _english(self, a: float, sign: str, unit: str, form: str, factor: float) -> str:
        """£1.23m, £845,000, £12.50, 1.23 million visitors, 1 day"""
        gap = " " if unit else ""
        for size, name, letter in ((1e9, " billion", "bn"), (1e6, " million", "m")):
            if a >= size * .9999995:
                return f"{sign}{short(a / size)}{letter if sign else name}{gap}{unit}"
        if sign and form == "level" and factor == 1 and a < 1000 and abs(a - round(a)) > 1e-9:
            return f"{sign}{a:,.2f}"
        text = self._digits(round(a) if factor > 1 else a, form)
        return f"{sign}{text}{gap}{('person' if unit == 'people' else self.singular(unit)) if text == '1' else unit}"

    def _unit(self, text: str, unit: str, scale: str = "") -> str:
        if "." in text and scale:
            text = text.rstrip("0").rstrip(".")
        return (text + scale + unit).strip()


@lru_cache(20)
def words(lang: str) -> Words:
    return Words(lang)
