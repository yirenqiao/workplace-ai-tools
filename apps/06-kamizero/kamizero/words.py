"""The lines of a page as pieces with a place, and the small readers for amounts, dates and numbers.

Matching is done on a simplified copy of the text (half width, no spaces). Every letter of the copy knows where it came from, so
what is shown and stored is always what stands on the paper.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date

from .ocr import Char, Line
from .page import Page


def _long_vowel(text: str) -> str:
    """After a katakana, 一 (one) is nearly always a badly read ー."""
    return re.sub(r"(?<=[ァ-ヴー])(?:\|(?=[ァ-ヴー\s]|$)|一(?![式枚個本部台回つ般括覧日月年名]))", "ー", text)


@dataclass
class Piece:
    """A run of text without a big gap in it."""
    page: int
    box: tuple[float, float, float, float]
    chars: list[Char]
    source: str
    plain: str = ""                         # half width, without spaces
    back: list[int] = field(default_factory=list)          # plain[i] stands at chars[back[i]]

    def __post_init__(self):
        out: list = []
        w = max(1e-6, self.box[2] - self.box[0])
        for i, c in enumerate(self.chars):
            for k in unicodedata.normalize("NFKC", c.text):
                if not k.isspace():
                    if out and k.isdigit() and out[-1][0].isdigit() and out[-1][1] != i:          # 「2026/12/03 17:26」: two numbers stay two numbers
                        j = out[-1][1]
                        if any(not x.text.strip() for x in self.chars[j + 1:i]) or (c.x - self.chars[j].x) * w > 1.05 * self.height:
                            out.append((" ", i - 1 if i - 1 > j else i))
                    out.append((k, i))
        self.plain = re.sub(r"(?<=[ァ-ヴー])(?:[ｰ|-](?=[ァ-ヴー]|$)|一(?![式枚個本部台回つ般括覧日月年名]))", "ー", "".join(k for k, _ in out))
        self.back = [i for _, i in out]

    @property
    def text(self) -> str:
        return _long_vowel("".join(c.text for c in self.chars).strip())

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
        return _long_vowel("".join(c.text for c in self.chars).strip())

    @property
    def sure(self) -> float:
        """As sure as the least sure letter: one wrong digit makes the amount wrong."""
        return min((c.sure for c in self.chars if c.text.strip()), default=0.)


def pieces(pages: list[Page]) -> list[Piece]:
    out = []
    for n, p in enumerate(pages):
        for line in p.lines:
            out.extend(_split(n, line, p.source))
    out = _join_spaced(out)
    return sorted(out, key=lambda w: (w.page, w.box[1], w.box[0]))


def _split(page: int, line: Line, source: str) -> list[Piece]:
    chars = [c for c in line.chars]
    w, h = line.box[2] - line.box[0], line.height
    cuts, last = [0], None
    for i, c in enumerate(chars):
        if not c.text.strip():
            continue
        if last is not None and (c.x - chars[last].x) * w > 2.3 * h:
            cuts.append(last + 1)
        last = i
    if len(cuts) == 1:
        return [Piece(page, line.box, chars, source)]
    out = []
    for a, b in zip(cuts, [*cuts[1:], len(chars)]):
        part = [c for c in chars[a:b]]
        while part and not part[0].text.strip():
            part.pop(0)
        while part and not part[-1].text.strip():
            part.pop()
        if not part:
            continue
        left, right = max(0., part[0].x - h / w / 2), min(1., part[-1].x + h / w / 2)
        if right <= left:
            right = left + 1e-6
        out.append(Piece(page, (line.box[0] + left * w, line.box[1], line.box[0] + right * w, line.box[3]),
                         [Char(c.text, c.sure, c.other, (c.x - left) / (right - left)) for c in part], source))
    return out


def _join_spaced(ps: list[Piece]) -> list[Piece]:
    """「請　求　書」 is often set with wide gaps: single letters in one row, evenly spaced, belong together."""
    single = [p for p in ps if p.plain and (len(p.plain) <= 2 and unicodedata.category(p.plain[0]) == "Lo" or re.fullmatch(r"[\\¥]?\d?", p.plain))]
    taken = {id(p) for p in single}
    rest = [p for p in ps if id(p) not in taken]
    single, down = _downwards(single)
    rest += down
    single = _rowwise(single)
    out, row = [], []

    def close():
        digits = sum(p.plain[-1].isdigit() for p in row)
        steps = [b.mid[0] - a.mid[0] for a, b in zip(row, row[1:])]
        boxes = digits >= 4 and digits >= len(row) - 1 and max(steps) < 1.35 * min(steps)          # an amount with every digit in its own box
        if boxes and not row[0].plain[-1].isdigit():
            row[0] = Piece(row[0].page, row[0].box, [Char("¥", c.sure, c.other, c.x) for c in row[0].chars[:1]], row[0].source)
        if len(row) >= 2 and (digits == 0 or boxes):
            box = (row[0].box[0], min(p.box[1] for p in row), row[-1].box[2], max(p.box[3] for p in row))
            w = max(1e-6, box[2] - box[0])
            chars = [Char(c.text, c.sure, c.other, (p.box[0] + c.x * (p.box[2] - p.box[0]) - box[0]) / w) for p in row for c in p.chars]
            whole = Piece(row[0].page, box, chars, row[0].source)
            if boxes:
                kept = [(k, i) for k, i in zip(whole.plain, whole.back) if k != " "]
                whole.plain, whole.back = "".join(k for k, _ in kept), [i for _, i in kept]
            out.append(whole)
        else:
            out.extend(row)
    for p in single:
        if row and p.plain[-1:].isdigit() != row[-1].plain[-1:].isdigit() and len(row) > 1:
            close()
            row = [p]
        elif row and p.page == row[-1].page and abs(p.mid[1] - row[-1].mid[1]) < .4 * p.height and abs(p.height / row[-1].height - 1) < .4 and 0 < p.box[0] - row[-1].box[2] < 4 * p.height:
            row.append(p)
        else:
            close()
            row = [p]
    close()
    return rest + out


def _downwards(ps: list[Piece]) -> tuple[list[Piece], list[Piece]]:
    """注 / 文 / 書 printed below each other in the margin."""
    ps = sorted(ps, key=lambda p: (p.page, round(p.mid[0] / max(1, p.height)), p.box[1]))
    left, out, stack = [], [], []

    def close():
        word = "".join(p.plain for p in stack)
        if len(stack) >= 3 and not any(ch.isdigit() for ch in word) and re.search(r"書|証|票", word):
            box = (min(p.box[0] for p in stack), stack[0].box[1], max(p.box[2] for p in stack), stack[0].box[3])
            chars = [Char(c.text, c.sure, c.other, (n + .5) / len(stack)) for n, p in enumerate(stack) for c in p.chars[:1]]
            out.append(Piece(stack[0].page, box, chars, stack[0].source))
        else:
            left.extend(stack)
    for p in ps:
        if stack and p.page == stack[-1].page and abs(p.mid[0] - stack[-1].mid[0]) < .4 * p.height and 0 < p.box[1] - stack[-1].box[1] < 5 * p.height:
            stack.append(p)
        else:
            close()
            stack = [p]
    close()
    return left, out


def _rowwise(ps: list[Piece]) -> list[Piece]:
    rows: list[list[Piece]] = []
    for p in sorted(ps, key=lambda p: (p.page, p.mid[1])):
        if rows and rows[-1][0].page == p.page and abs(p.mid[1] - rows[-1][0].mid[1]) < .5 * p.height:
            rows[-1].append(p)
        else:
            rows.append([p])
    return [p for r in rows for p in sorted(r, key=lambda p: p.box[0])]


# ---------------------------------------------------------------- readers
_DIGIT = str.maketrans({"O": "0", "o": "0", "Q": "0", "D": "0", "l": "1", "I": "1", "|": "1", "!": "1", "Z": "2", "S": "5", "B": "8", "b": "6", "q": "9"})
AMOUNT = re.compile(r"(?P<neg>[-▲△]|\((?=[\\¥VY]?\d))?(?P<yen>[\\¥]|(?<![A-Za-z])[VY](?=[-▲△]?\d{1,3}(?:[,.]\d{3})+(?!\d)))?(?P<neg2>[-▲△])?(?P<n>\d{1,3}(?:[,.、]\d{3})+(?![\d])|\d+)(?:(?P<dec>\.\d{1,3})(?![\d,]))?(?P<end>円|-(?!\d))?")


@dataclass
class Amount:
    value: float
    part: Part
    yen: bool             # has ¥, 円 or commas: surely money


def amounts(piece: Piece) -> list[Amount]:
    out = []
    for m in AMOUNT.finditer(piece.plain):
        whole = re.sub(r"\D", "", m["n"])
        if len(whole) > 10 or (len(whole) > 1 and whole[0] == "0" and not m["dec"]):
            continue
        before, after = piece.plain[m.start() - 1:m.start()], piece.plain[m.end():m.end() + 1]
        if after in ("%", "年", "月", "日", "時", "/", ":") and after or before in ("/", ":", "#") or (before.isalnum() and before.isascii() and not m["yen"]):
            continue
        value = float(whole + (m["dec"] or ""))
        neg = m["neg"] or m["neg2"]
        if neg == "-" and before and (before.isalnum() or before == ")"):
            neg = None
        out.append(Amount(-value if neg else value, piece.part(m.start(), m.end()), bool(m["yen"] or m["end"] == "円" or "," in m["n"] or "." in m["n"] or "、" in m["n"])))
    return out


_BIG = {"一": 1, "壱": 1, "壹": 1, "二": 2, "弐": 2, "三": 3, "参": 3, "四": 4, "五": 5, "伍": 5, "六": 6, "七": 7, "八": 8, "九": 9, "〇": 0}


def kanji_amount(text: str) -> int | None:
    """金壱万六千五百円也 -> 16500"""
    m = re.search(r"金([一壱壹二弐三参四五伍六七八九十拾百千阡万萬]+)円", text)
    if not m:
        return None
    total = part = digit = 0
    for c in m[1]:
        if c in _BIG:
            digit = _BIG[c]
        elif c in "万萬":
            total, part, digit = (part + digit) * 10000, 0, 0
        else:
            part, digit = part + (digit or 1) * {"十": 10, "拾": 10, "百": 100, "千": 1000, "阡": 1000}[c], 0
    return total + part + digit


_ERA = {"令和": 2018, "R": 2018, "令": 2018, "平成": 1988, "H": 1988, "平": 1988}
_KAN = {"〇": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}


def _kanji_date(plain: str) -> str:
    """令和八年十一月二十四日 -> 令和8年11月24日, letter by letter so that the places stay the same."""
    def number(m):
        t, n = m[0], 0
        if "十" in t:
            a, b = t.split("十", 1)
            n = (_KAN.get(a, 1) if a else 1) * 10 + (_KAN.get(b, 0) if b else 0)
        else:
            n = int("".join(str(_KAN[c]) for c in t))
        return str(n).rjust(len(t), "\0")
    return re.sub(r"[〇一二三四五六七八九十]{1,4}(?=[年月日])", number, plain)


DATE = re.compile(r"(?:(?P<era>令和|平成|令|平|R|H)\.?(?P<ey>元|\d{1,2})(?:年度?|[./・-])|(?P<y>20\d{2})(?:年度?|[./・,-]))(?P<m>\d{1,2})(?:月|[./・,-])(?:(?P<d>\d{1,2})日?|(?P<end>末日?))(?!\d)|(?P<y3>20\d{2})(?P<m3>[01]\d)(?P<d3>[0-3]\d)(?!\d)|(?<![\d.])'?(?P<y2>2\d)[./年-](?P<m2>\d{1,2})[./月-](?P<d2>\d{1,2})日?(?!\d)")
SHORT = re.compile(r"(?<!\d)(?:(?P<m>\d{1,2})月(?:(?P<d>\d{1,2})日|(?P<end>末日?))|(?P<m2>\d{1,2})/(?P<d2>\d{1,2}))(?!\d)")


def _last(y: int, m: int) -> int:
    return (date(y + m // 12, m % 12 + 1, 1) - date(y, m, 1)).days


def dates(piece: Piece, year: int | None = None, month: int | None = None) -> list[tuple[date, Part]]:
    """With a year (and month) of the paper, 「12月31日」 without a year is understood as well: the next one after that month."""
    out = []
    plain = piece.plain
    if re.search(r"[一二三四五六七八九十]月", plain):
        plain = _kanji_date(plain)
        short = re.sub("\0", "", plain)
        m = DATE.search(short)
        if m and m["d"]:
            try:
                return [(date(int(m["y"]) if m["y"] else _ERA[m["era"]] + (1 if m["ey"] == "元" else int(m["ey"])), int(m["m"]), int(m["d"])), piece.part(0, len(piece.plain)))]
            except ValueError:
                return []
    for m in DATE.finditer(piece.plain):
        try:
            if m["m3"]:
                y, mo, d = int(m["y3"]), int(m["m3"]), int(m["d3"])
            elif m["m2"]:
                y, mo, d = 2000 + int(m["y2"]), int(m["m2"]), int(m["d2"])
            else:
                y = int(m["y"]) if m["y"] else _ERA[m["era"]] + (1 if m["ey"] == "元" else int(m["ey"]))
                mo = int(m["m"])
                d = _last(y, mo) if m["end"] else int(m["d"])
            out.append((date(y, mo, d), piece.part(m.start(), m.end())))
        except (ValueError, IndexError):
            continue
    if not out and year:
        for m in SHORT.finditer(piece.plain):
            try:
                mo = int(m["m"] or m["m2"])
                y = year + (1 if month and mo < month - 6 else 0)
                out.append((date(y, mo, _last(y, mo) if m["end"] else int(m["d"] or m["d2"])), piece.part(m.start(), m.end())))
            except (ValueError, IndexError):
                continue
    return out


REG = re.compile(r"(?<![A-Za-z])[TtＴ7丁]?[-‐:]?((?:[0-9OoQDlI|ZSB][-‐ ]?){13})(?![0-9])")


def check_digit(base12: str) -> int:
    """財務省令「法人番号の指定等に関する省令」第2条: 9 - (sum of P(n) x Q(n)) mod 9."""
    return 9 - sum(int(d) * (1 if n % 2 else 2) for n, d in enumerate(reversed(base12), 1)) % 9


def good_number(number: str) -> bool:
    return bool(re.fullmatch(r"T\d{13}", number)) and int(number[1]) == check_digit(number[2:])


def reg_numbers(piece: Piece) -> list[tuple[str, Part]]:
    out = []
    for m in re.finditer(r"(?<![A-Za-z0-9])[Tt][-‐:. ]?((?:[0-9OoQDlI|ZSB][-‐ ]?){12}[0-9OoQDlI|ZSB])(?![0-9])", piece.plain):
        out.append(("T" + re.sub(r"[^0-9]", "", m[1].translate(_DIGIT)), piece.part(m.start(), m.end())))
    return out
