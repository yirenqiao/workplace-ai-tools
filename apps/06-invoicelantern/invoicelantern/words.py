"""The lines of a page as pieces with a place, and the small readers for amounts, dates and numbers.

Matching is done on a tidied copy of the text (plain quotes and dashes, single spaces). Every letter of the copy knows where it came
from, so what is shown and stored is always what stands on the paper. Money is counted in whole cents (pence, øre ...); only a price for
one piece may have parts of a cent ($0.0345 -> 3.45).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from ai_core.words_en import MONTH, month

from .countries import CURRENCIES
from .ocr import Char, Line
from .page import Page

_PLAIN = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-", "−": "-", "‐": "-", "‑": "-", "×": "x", "₤": "£"})


def flat(text: str) -> str:
    """Only the letters, without spaces and with plain signs: for comparing two readings."""
    return re.sub(r"\s", "", unicodedata.normalize("NFKC", text).translate(_PLAIN))


@dataclass
class Piece:
    """A run of text without a big gap in it."""
    page: int
    box: tuple[float, float, float, float]
    chars: list[Char]
    source: str
    plain: str = ""
    back: list[int] = field(default_factory=list)          # plain[i] stands at chars[back[i]]
    mark: str = "."                                        # what stands before the cents on this paper: 1,234.56 or 1.234,56
    wide: bool = False                                     # a space parts the thousands: 1 234.56

    def __post_init__(self):
        out: list = []
        for i, c in enumerate(self.chars):
            for k in unicodedata.normalize("NFKC", c.text).translate(_PLAIN):
                if not k.isspace():
                    out.append((k, i))
                elif out and out[-1][0] != " ":
                    out.append((" ", i))
        while out and out[-1][0] == " ":
            out.pop()
        if re.fullmatch(r"[A-Z](?: [A-Z]){2,}|[^\W\d](?: [^\W\d]){3,}", "".join(k for k, _ in out)):          # "I N V O I C E"
            out = [(k, i) for k, i in out if k != " "]
        self.plain = "".join(k for k, _ in out)
        self.back = [i for _, i in out]

    @property
    def text(self) -> str:
        return " ".join("".join(c.text for c in self.chars).split())

    @property
    def height(self) -> float:
        return self.box[3] - self.box[1]

    @property
    def mid(self) -> tuple[float, float]:
        return (self.box[0] + self.box[2]) / 2, (self.box[1] + self.box[3]) / 2

    def part(self, start: int, end: int) -> "Part":
        """plain[start:end] as something that can be shown on the picture."""
        i, j = self.back[start], self.back[end - 1] + 1
        w = self.box[2] - self.box[0]
        xs = [c.x for c in self.chars]
        step = (xs[-1] - xs[0]) / max(1, len(xs) - 1) if len(xs) > 1 else 1.
        left = 0. if i == 0 else (xs[i - 1] + xs[i]) / 2
        right = 1. if j == len(xs) else (xs[j - 1] + xs[j]) / 2
        if i > 0 and xs[i] - xs[i - 1] > 1.6 * step:
            left = xs[i] - step / 2
        return Part(self, start, end, (self.box[0] + left * w, self.box[1], self.box[0] + right * w, self.box[3]), self.chars[i:j])

    def cut(self, start: int, end: int) -> "Piece":
        """The same as a piece of its own."""
        p = self.part(start, end)
        w, full = max(1e-6, p.box[2] - p.box[0]), self.box[2] - self.box[0]
        return Piece(self.page, p.box, [Char(c.text, c.sure, c.other, (self.box[0] + c.x * full - p.box[0]) / w) for c in p.chars], self.source, mark=self.mark, wide=self.wide)


@dataclass
class Part:
    piece: Piece
    start: int
    end: int
    box: tuple[float, float, float, float]
    chars: list[Char]

    @property
    def plain(self) -> str:
        return self.piece.plain[self.start:self.end]

    @property
    def text(self) -> str:
        return " ".join("".join(c.text for c in self.chars).split())

    @property
    def sure(self) -> float:
        """As sure as the least sure letter: one wrong digit makes the amount wrong."""
        return min((c.sure for c in self.chars if c.text.strip()), default=0.)


def pieces(pages: list[Page]) -> list[Piece]:
    out = []
    for n, p in enumerate(pages):
        for line in p.lines:
            out.extend(_split(n, line, p.source))
    out = [p for p in _join_spaced(out) if p.plain]
    text = "\n".join(p.plain for p in out)
    dot, comma = (len(re.findall(rf"(?<![\d.,/-])\d{{1,3}}(?:[{other} ']?\d{{2,3}})*[{mark}]\d{{2}}(?![\d%]|[.,/-]\d| ?%)", text)) for mark, other in ((".", ","), (",", ".")))
    wide = not re.search(r"\d,\d{3}\b", text) and sum(bool(re.fullmatch(rf"(?:(?:{CURRENCY}|R) ?)?\d{{1,3}}(?: \d{{3}})+[.,]\d{{2}}", p.plain)) for p in out) > 1
    for p in out:
        p.mark, p.wide = "," if comma > dot else ".", wide or comma > dot
    out = _pounds_and_pence(_without_ruler(out))
    return sorted(out, key=lambda w: (w.page, w.box[1], w.box[0]))


def _without_ruler(ps: list[Piece]) -> list[Piece]:
    """The numbers 1, 2, 3 ... beside the rows of a printed spreadsheet."""
    edge = [p for p in ps if re.match(r"\d{1,2}(?= |$)", p.plain)]
    for page in {p.page for p in edge}:
        run = sorted((p for p in edge if p.page == page), key=lambda p: p.mid[1])
        left = min((p.box[0] for p in run), default=0)
        run = [p for p in run if p.box[0] < left + 1.2 * p.height]
        if len(run) > 9 and all(int(re.match(r"\d+", p.plain)[0]) == n for n, p in enumerate(run, int(re.match(r"\d+", run[0].plain)[0]))):
            gone = {id(p) for p in run}
            ps = [p for p in ps if id(p) not in gone] + [p.cut(re.match(r"\d+ ?", p.plain).end(), len(p.plain)) for p in run if re.search(r"\d+ ?\S", p.plain) and len(p.plain) > 3]
    return ps


def _pounds_and_pence(ps: list[Piece]) -> list[Piece]:
    """Old invoice pads have a column for pounds and one for pence: 65 | 00 is 65.00."""
    for head in [p for p in ps if p.plain in ("p", "P")]:
        whole = next((q for q in ps if q.plain in ("£", "L", "E", "€") and q.page == head.page and abs(q.mid[1] - head.mid[1]) < head.height and 0 < head.box[0] - q.box[0] < 6 * head.height), None)
        if whole is None:
            continue
        ps = [q for q in ps if q is not whole and q is not head] + [Piece(head.page, (whole.box[0], whole.box[1], head.box[2], whole.box[3]), [Char("£", 1., [], .5)], whole.source, mark=whole.mark, wide=whole.wide)]
        for a in [q for q in ps if q.page == head.page and q.mid[1] > head.mid[1] and re.fullmatch(r"\d{1,3}(?:,?\d{3})*", q.plain) and abs(q.mid[0] - whole.mid[0]) < 2 * q.height]:
            b = next((q for q in ps if q.page == a.page and re.fullmatch(r"\d{2}|-|--", q.plain) and abs(q.mid[1] - a.mid[1]) < .6 * a.height and abs(q.mid[0] - a.mid[0] - head.mid[0] + whole.mid[0]) < 1.5 * a.height), None)
            if b:
                box = (a.box[0], min(a.box[1], b.box[1]), b.box[2], max(a.box[3], b.box[3]))
                w = max(1., box[2] - box[0])
                chars = [Char(c.text, c.sure, c.other, (q.box[0] + c.x * (q.box[2] - q.box[0]) - box[0]) / w) for q in (a, b) for c in q.chars]
                chars.insert(len(a.chars), Char(".", 1., [], (a.box[2] - box[0]) / w))
                ps = [q for q in ps if q is not a and q is not b] + [Piece(a.page, box, chars, a.source, mark=a.mark, wide=a.wide)]
    return ps


def _split(page: int, line: Line, source: str) -> list[Piece]:
    """A line with a wide gap in it is two columns."""
    chars = line.chars
    w, h = line.box[2] - line.box[0], line.height
    cuts, last = [0], None
    for i, c in enumerate(chars):
        if not c.text.strip():
            continue
        if last is not None and (c.x - chars[last].x) * w > 2.1 * h:
            cuts.append(last + 1)
        last = i
    if len(cuts) == 1:
        return [Piece(page, line.box, chars, source)]
    out = []
    for a, b in zip(cuts, [*cuts[1:], len(chars)]):
        part = chars[a:b]
        while part and not part[0].text.strip():
            part = part[1:]
        while part and not part[-1].text.strip():
            part = part[:-1]
        if not part:
            continue
        left, right = max(0., part[0].x - h / w / 3), min(1., part[-1].x + h / w / 3)
        if right <= left:
            right = left + 1e-6
        out.append(Piece(page, (line.box[0] + left * w, line.box[1], line.box[0] + right * w, line.box[3]),
                         [Char(c.text, c.sure, c.other, (c.x - left) / (right - left)) for c in part], source))
    return out


def _join_spaced(ps: list[Piece]) -> list[Piece]:
    """A title set with very wide gaps, or a number with every digit in a box of its own: single letters in one row, evenly spaced, belong together."""
    single = sorted((p for p in ps if len(p.plain) == 1 and p.plain.isalnum()), key=lambda p: (p.page, round(p.mid[1] / max(1., p.height)), p.box[0]))
    taken = {id(p) for p in single}
    out, row = [p for p in ps if id(p) not in taken], []

    def close():
        steps = [b.mid[0] - a.mid[0] for a, b in zip(row, row[1:])]
        if len(row) >= 4 and max(steps) < 1.6 * min(steps):
            box = (row[0].box[0], min(p.box[1] for p in row), row[-1].box[2], max(p.box[3] for p in row))
            w = max(1e-6, box[2] - box[0])
            out.append(Piece(row[0].page, box, [Char(c.text, c.sure, c.other, (p.box[0] + c.x * (p.box[2] - p.box[0]) - box[0]) / w) for p in row for c in p.chars if c.text.strip()], row[0].source))
        else:
            out.extend(row)
    for p in single:
        if row and p.page == row[-1].page and p.plain.isdigit() == row[-1].plain.isdigit() and abs(p.mid[1] - row[-1].mid[1]) < .4 * p.height and 0 < p.box[0] - row[-1].box[2] < 4 * p.height:
            row.append(p)
        else:
            close()
            row = [p]
    close()
    return out


# ---------------------------------------------------------------- amounts
_CODE = "|".join(CURRENCIES)
CURRENCY = rf"(?:US|AU|A|CA|C|SG|S|NZ|HK)?\$|£|€|₹|¥|(?<![A-Za-z])(?:Rs\.?|(?:{_CODE})(?![A-Za-z]))"
_SIGN = {"£": "GBP", "€": "EUR", "₹": "INR", "RS": "INR", "RS.": "INR", "¥": "JPY", "US$": "USD", "AU$": "AUD", "A$": "AUD", "CA$": "CAD", "C$": "CAD", "SG$": "SGD", "S$": "SGD", "NZ$": "NZD", "HK$": "HKD"}
_N = r"\d{1,3}(?:(?:[.,]|, |')\d{2,3})+(?:[.,] ?\d{1,5})?(?!\d)|\d{1,3}(?: \d{3})+(?:[.,]\d{1,2})?(?!\d)|\d+(?:[.,]\d{1,5})?"
AMOUNT = re.compile(rf"(?P<neg>[-(] ?)?(?P<cur>{CURRENCY})? ?(?P<neg2>- ?)?(?P<n>{_N})(?P<dash>,-|\.-)?(?P<end> ?(?:[¢c](?![\w])|p(?![\w])|CR\b|DR\b|-(?! ?\w)|\)))?(?P<cur2> ?(?:€|£|(?:{_CODE})(?![A-Za-z]))(?! ?[\d-]))?", re.I)
_MEASURE = re.compile(r" ?(?:%|kwh|kg|g|l(?:t?rs?|itres?|iters?|bs?)?|m[ml²³23]?|cm|hrs?|hours?|miles?|mi|km|days?|tonnes?|ft|in|oz|gal|x \d)(?![a-z])", re.I)          # 38.52 L is no money


@dataclass
class Amount:
    value: int | float          # cents
    part: Part
    money: bool                 # has a sign of a currency, or two places after the point: surely money
    small: bool = False         # written in pence or cents: 14.2p
    currency: str = ""          # GBP ...; "$" when nobody can tell which dollar


def number(text: str, mark: str = ".") -> tuple[Decimal, int] | None:
    """1,234.56  1.234,56  1 234,56  1'234.56  1,23,456.00 -> the value and how many places stand after the point. ``mark`` decides about 1,234 and 1.234."""
    t = re.sub(r"[\s']", "", text)
    marks = re.findall(r"[.,]", t)
    if marks:
        last = max(t.rfind("."), t.rfind(","))
        after = len(t) - last - 1
        if len(set(marks)) == 2 or len(marks) == 1 and (after != 3 or t[last] == mark) or len(marks) > 1 and after == 2 and len(t[:last].replace(marks[0], "")) > 3 and all(len(x) == 3 for x in re.split(r"[.,]", t)[1:-1]):
            t = re.sub(r"[.,]", "", t[:last]) + "." + t[last + 1:]
        else:
            t = re.sub(r"[.,]", "", t)
    return (Decimal(t), len(t.split(".")[1]) if "." in t else 0) if re.fullmatch(r"\d+(?:\.\d+)?", t) else None


def tidy(n: Decimal) -> int | float:
    return int(n) if n == n.to_integral_value() else float(n)


def amounts(piece: Piece) -> list[Amount]:
    out, plain, at = [], piece.plain, 0
    while m := AMOUNT.search(plain, at):
        text, end = m["n"], m.end()
        if " " in text and not re.match(r"\d{1,3}, \d", text) and not piece.wide and not m["cur"]:          # "2 125.00" is a quantity and a price, unless this paper parts its thousands with a space
            text = text.split(" ")[0]
            end = m.start("n") + len(text)
        at = max(end, m.start() + 1)
        got = number(text, piece.mark)
        before, after = plain[m.start() - 1:m.start()] if plain[m.start()] != " " else "", plain[end:]
        if got is None:
            continue
        n, places = got
        whole = end == m.end()
        sign, tail = m["cur"] or whole and m["cur2"] or "", (m["end"] or "").strip().lower() if whole else ""
        if n >= 10 ** 9 or re.fullmatch(r"0\d+", re.sub(r"\D", "", text)) and not places or tail in ("c", "¢", "p") and m["cur"]:
            continue
        if not m["cur"] and (before and before in "/:#.," or before.isalnum() and not tail) or re.match(r"[/:]\d|[.,-]\d| ?%", after) or after[:1].isalpha() and not tail and places != 2:
            continue
        small = tail in ("p", "c", "¢")
        neg = m["neg2"] or m["neg"] and (m["neg"].strip() == "-" and not before.isalnum() or m["neg"].strip() == "(" and tail == ")") or tail in ("cr", "-")
        value = n * (1 if small else 100)
        start = m.start() + (len(m["neg"]) if m["neg"] and not neg else 0)
        if tail == ")" and not neg:
            end = m.start("end")
        while plain[start] == " ":
            start += 1
        while plain[end - 1] == " ":
            end -= 1
        code = _SIGN.get(sign.strip().upper(), sign.strip().upper()) if sign else ""
        out.append(Amount(tidy(-value if neg else value), piece.part(start, end), bool(sign or small or m["dash"]) or places == 2 and not _MEASURE.match(after), small, code))
    return out


_WRITTEN = {"GBP": "£", "EUR": "€", "USD": "US$", "AUD": "A$", "CAD": "C$", "NZD": "NZ$", "SGD": "S$", "HKD": "HK$", "INR": "₹", "JPY": "¥"}


def money(cents, currency: str = "") -> str:
    """123456, GBP -> £1,234.56; 3.45, USD -> US$0.0345; 1000, CHF -> CHF 10.00"""
    n = Decimal(str(cents)) / 100
    places = max(2, -n.normalize().as_tuple().exponent)
    return f"{'-' if n < 0 else ''}{_WRITTEN.get(currency, currency + ' ' if currency else '')}{abs(n):,.{places}f}"


# ---------------------------------------------------------------- dates
_NAMED = rf"(?<!\d)(?P<d>\d{{1,2}}) ?(?:st|nd|rd|th)?(?: ?of)?[ .,/-]*(?P<name>{MONTH})(?![a-z])"
DATE = re.compile(rf"{_NAMED}[ .,/'-]*(?P<y>20\d{{2}}|\d{{2}})(?!\d)|(?P<name2>{MONTH})[ .-]?(?P<d2>\d{{1,2}})(?:st|nd|rd|th)?[ ,-]+(?P<y2>20\d{{2}})(?!\d)"
                  r"|(?<!\d)(?P<y4>20\d{2})[-/.](?P<m4>\d{1,2})[-/.](?P<d4>\d{1,2})(?!\d)|(?<![\d./-])(?P<a>\d{1,2}) ?[./-] ?(?P<b>\d{1,2}) ?[./-] ?(?P<y3>20\d{2}|\d{2})(?![\d/-])", re.I)
SHORT = re.compile(rf"{_NAMED}|(?P<name2>{MONTH}) ?(?P<d2>\d{{1,2}})(?:st|nd|rd|th)?(?![\d:])", re.I)


@dataclass
class Day:
    value: date
    part: Part
    other: date | None = None          # 03/04/2026 can be two days, and nothing says which


def _safe(y: int, m: int, d: int) -> date | None:
    try:
        return date(y if y > 99 else 2000 + y, m, d)
    except ValueError:
        return None


def dates(piece: Piece, order: str = "", near: date | None = None) -> list[Day]:
    """order: dmy, mdy, or "" when the paper does not show it. near: then "28 December" without a year is understood as well, the next one after that day."""
    out = []
    for m in DATE.finditer(piece.plain):
        g = m.groupdict()
        other = None
        if g["a"]:
            a, b, y = int(g["a"]), int(g["b"]), int(g["y3"])
            first, second = _safe(y, b, a), _safe(y, a, b)
            day = (second if order == "mdy" else first) or first or second
            if not order and first and second and first != second:
                other = second
        else:
            name = g["name"] or g["name2"]
            day = _safe(int(g["y"] or g["y2"] or g["y4"]), month(name) if name else int(g["m4"]), int(g["d"] or g["d2"] or g["d4"]))
        if day:
            out.append(Day(day, piece.part(m.start(), m.end()), other))
    if not out and near:
        for m in SHORT.finditer(piece.plain):
            mo = month(m["name"] or m["name2"])
            day = _safe(near.year + (1 if mo < near.month - 6 else 0), mo, int(m["d"] or m["d2"]))
            if day:
                out.append(Day(day, piece.part(m.start(), m.end())))
    return out


def date_order(ps: list[Piece]) -> str:
    """What the paper itself shows: 25/12/2026 can only be a day first, and 03/04/2026 beside "3 April 2026" as well."""
    plain = [m.groupdict() for p in ps for m in DATE.finditer(p.plain)]
    named = {_safe(int(g["y"] or g["y2"] or g["y4"]), month(g["name"] or g["name2"]) if g["name"] or g["name2"] else int(g["m4"]), int(g["d"] or g["d2"] or g["d4"])) for g in plain if not g["a"]} - {None}
    votes = set()
    for g in plain:
        if g["a"]:
            a, b, y = int(g["a"]), int(g["b"]), int(g["y3"])
            first, second = _safe(y, b, a), _safe(y, a, b)
            if (first is None) != (second is None):
                votes.add("dmy" if first else "mdy")
            elif first and second and first != second and (first in named) != (second in named):
                votes.add("dmy" if first in named else "mdy")
    return votes.pop() if len(votes) == 1 else ""


# ---------------------------------------------------------------- digits that were read as letters
DIGIT = str.maketrans({"O": "0", "o": "0", "Q": "0", "D": "0", "l": "1", "I": "1", "|": "1", "!": "1", "Z": "2", "S": "5", "B": "8", "b": "6", "q": "9"})
