"""The texts of one language, and numbers and periods written the way that language writes them. A language is one file in locales/."""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from ai_core import i18n

from . import when

LOCALES = Path(__file__).resolve().parent / "locales"
SCALED = re.compile(r"^(?:百?万|千|十?亿|億|百万|thousand|million|billion|k)", re.I)


class Words:
    def __init__(self, lang: str):
        self.lang, self.texts = lang, i18n.bundle(lang, LOCALES)
        self.scales = [(float(a), b) for a, b in (p.split("=") for p in self.texts["num.scales"].split("|"))]

    def __call__(self, key: str, **params) -> str:
        text = self.texts.get(key, key)
        for name, value in params.items():
            text = text.replace("{" + name + "}", str(value))
        return text[:1].upper() + text[1:] if key.startswith("story.") and key not in ("story.whole", "story.in", "story.and", "story.both", "story.of") and self.lang == "en" else text

    def has(self, key: str) -> bool:
        return key in self.texts

    def period(self, key: str, short: bool = False) -> str:
        return when.label(key, self, short)

    def span(self, times: list[str], t: list[int]) -> str:
        """A range of periods: 2024年度 when it is exactly that, otherwise 2024年4月〜2025年3月"""
        a, b = times[t[0]], times[t[1]]
        if a == b:
            return self.period(a)
        s, e = when.start(a), when.end(b)
        if s and e and when.grain_of(a) in ("month", "quarter", "half") and (e.year - s.year, e.month, e.day) == (1, s.month, s.day):
            if s.month == 4:
                return self.period(f"FY{s.year}")
            if s.month == 1:
                return self.period(str(s.year))
        if self.has("time.span.year") and when.grain_of(a) == when.grain_of(b) == "month" and a[:4] == b[:4]:
            return self("time.span.year", a=self.period(a), m=int(b[5:]))
        return self("time.span", a=self.period(a), b=self.period(b))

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
        small = re.match(r"(?:千|thousand )(?=[^\s])", unit) if 0 < a < 10 and form == "level" else None
        if small:          # 0.72千円 is 718円
            return self.number(round(v * 1000), "level", unit[small.end():])
        minus = "−" if v < 0 and form == "level" else ""
        if a >= 1e6 and not SCALED.match(unit):
            for size, name in self.scales:
                if a >= size:
                    x = a / size
                    return minus + self._unit(f"{x:,.{max(0, 4 - len(str(int(x))))}f}", unit, name)
        if unit in ("%", "％"):
            return f"{minus}{a:.1f}%"
        if form == "count" or abs(a - round(a)) < 1e-9:
            text = f"{a:,.0f}"
        else:
            text = f"{a:,.{0 if a >= 1000 else 1 if a >= 10 else 2}f}"
        return minus + self._unit(text, unit)

    def _unit(self, text: str, unit: str, scale: str = "") -> str:
        if "." in text and scale:
            text = text.rstrip("0").rstrip(".")
        if unit in ("%", "％"):
            return text + "%"
        return (text + scale + (self("num.gap") if unit and self.lang not in ("ja", "zh") else "") + unit).strip()


@lru_cache(20)
def words(lang: str) -> Words:
    return Words(lang)
