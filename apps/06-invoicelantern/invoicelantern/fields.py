"""Which piece of text is what? Rules only: the words next to a value, its place on the page, and whether the sums work out.

Every value keeps the place it was read from, how sure the letters are, and by what it is confirmed. A value is only called certain
("no need to check") when something independent speaks for it: check digits, a sum, the same amount printed twice, a supplier that is known.
The papers are written in English and may come from any country: nothing here knows a tax rate, and the country, the currency and the
order of day and month are read from the paper itself. What cannot be decided stays open for a person.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from itertools import permutations

from . import countries
from . import labels as L
from .countries import COUNTRIES, DOLLARS
from .labels import DATE_COL, AMOUNT_COL, CODE_COL, DISC_COL, NAME_COL, OTHER_COL, PRICE_COL, QTY_COL, RATE_COL, UNIT_COL, UNITS, kind_of, tax_name, words
from .ocr import Char
from .page import Page
from .words import DIGIT, Day, Part, Piece, amounts, date_order, dates, number, pieces, tidy


@dataclass
class Found:
    value: object
    part: Part | None = None
    score: float = 0.
    proof: list[str] = field(default_factory=list)          # what else speaks for it
    maybe: object = None                                    # what it was read as, if a sum or the check digits ask for something else
    others: list["Found"] = field(default_factory=list)          # the other candidates, best first
    doubt: str = ""                                          # why only a person can decide

    @property
    def sure(self) -> float:
        return self.part.sure if self.part else 0.


@dataclass
class Item:
    cells: dict[str, Found]
    page: int
    box: tuple
    below: str = ""          # smaller print under the line

    def get(self, name, default=None):
        f = self.cells.get(name)
        return f.value if f else default


@dataclass
class Tax:
    name: str                          # VAT, GST, Sales tax ... as on the paper
    rate: int | float | str | None          # as printed; "exempt" stands where a rate stands; None: no rate is printed
    base: Found | None
    tax: Found | None
    inclusive: bool
    fits: bool


@dataclass
class Paper:
    kind: Found
    fields: dict[str, Found]
    taxes: list[Tax]
    items: list[Item]
    bank: dict[str, Found]
    adjust: dict[str, Found]
    source: str
    pieces: list[Piece]
    net: Found | None = None
    accounts: list[str] = field(default_factory=list)          # every bank account that is printed anywhere, as account_key writes it


# ---------------------------------------------------------------- neighbours
def _row_right(p: Piece, ps: list[Piece], reach: float = 1e9) -> list[Piece]:
    y = p.mid[1]
    out = [q for q in ps if q is not p and q.page == p.page and abs(q.mid[1] - y) < .55 * max(p.height, q.height) and q.box[0] > p.box[0] + .5 * (p.box[2] - p.box[0]) and q.box[0] - p.box[2] < reach]
    return sorted(out, key=lambda q: q.box[0])


def _row_left(p: Piece, ps: list[Piece]) -> list[Piece]:
    y = p.mid[1]
    out = [q for q in ps if q is not p and q.page == p.page and abs(q.mid[1] - y) < .55 * max(p.height, q.height) and q.box[2] < p.box[0] + .3 * (p.box[2] - p.box[0])]
    return sorted(out, key=lambda q: -q.box[2])


def _over(p: Piece, q: Piece) -> float:
    """How much of the narrower one stands below or above the other."""
    return (min(p.box[2], q.box[2]) - max(p.box[0], q.box[0])) / max(1., min(p.box[2] - p.box[0], q.box[2] - q.box[0]))


def _below(p: Piece, ps: list[Piece], rows: float = 2.6) -> list[Piece]:
    return sorted((q for q in ps if q is not p and q.page == p.page and 0 < q.mid[1] - p.mid[1] < rows * max(p.height, q.height) and _over(p, q) > .3), key=lambda q: q.mid[1])


def _above(p: Piece, ps: list[Piece], rows: float = 6, share: float = .3) -> list[Piece]:
    return sorted((q for q in ps if q is not p and q.page == p.page and 0 < p.mid[1] - q.mid[1] < rows * max(p.height, q.height) and _over(p, q) > share), key=lambda q: -q.mid[1])


def _is_money(p: Piece) -> bool:
    return any(a.money for a in amounts(p))


def _bare_money(p: Piece) -> bool:
    """An amount and nothing else."""
    got = amounts(p)
    return bool(got) and got[0].money and len(got[0].part.plain) >= len(p.plain) - 2


def _heading(p: Piece, ps: list[Piece], rows: float) -> str:
    """The words above a value, without the values in between."""
    return next((q.plain for q in _above(p, ps, rows, .1) if not _is_money(q)), "")


def _near_label(ps: list[Piece], label: re.Pattern, read, bad: re.Pattern | None = None) -> list[tuple[float, object, Part, Piece]]:
    """Values that stand behind, right of or below a label: [(how well it fits, value, where, the label)]."""
    out = []
    for p in ps:
        for m in label.finditer(p.plain):
            if not m[0] or bad and bad.search(p.plain[max(0, m.start() - 16):m.start()] + "\0" + re.split(r"[:\d]", p.plain[m.end():m.end() + 14])[0]):
                continue
            inside = [(v, part) for v, part in read(p) if part.start >= m.end() or part.start > m.start() and part.end > m.end() and not re.search(r"\w", p.plain[part.start:m.end()])]
            if inside:
                if inside[0][1].start - m.end() < 26:
                    out.append((1.0, *inside[0], p))
                continue
            rest = p.plain[m.end():].strip()
            if not rest and len(p.plain) > 30:          # a sentence that goes on in the next line
                follow = [q for q in ps if q.page == p.page and .4 * p.height < q.mid[1] - p.mid[1] < 2 * p.height and abs(q.box[0] - p.box[0]) < p.height]
                got = [x for x in read(follow[0]) if x[1].start < 6 or re.fullmatch(r"(?:no\.?|number|code|num\.?|#)[ :.#]*", follow[0].plain[:x[1].start], re.I)] if follow else []          # "... account / number 4417200938"
                if got:
                    out.append((.9, *got[0], p))
                    continue
            if len(rest) > 6 and not re.match(r"[:(/.#-]", rest) or m.start() > 16:
                continue
            hit = False
            for n, q in enumerate(_row_right(p, ps)[:3]):
                got = read(q)
                if got:
                    gap = max(0., q.box[0] - p.box[2]) / max(1., p.height)
                    out.append((.95 - min(.5, gap * .012) - .1 * n, *got[0], p))
                    hit = True
                    break
                if len(q.plain) > 5:
                    break
            for q in _below(p, ps)[:2 if not hit else 1]:
                got = read(q)
                if got:
                    out.append((.6 if hit else .85, *got[0], p))
                    break
                if label.search(q.plain) or q.plain.endswith(":"):
                    break
    return sorted(out, key=lambda x: -x[0])


def _money(p: Piece) -> list[tuple[int, Part]]:
    return [(a.value, a.part) for a in amounts(p) if a.money and isinstance(a.value, int) and not a.small]


def _rows(ps: list[Piece]) -> list[list[Piece]]:
    """Every row from left to right, page by page."""
    out: list[list[Piece]] = []
    for p in sorted(ps, key=lambda q: (q.page, q.mid[1])):
        if out and out[-1][0].page == p.page and abs(p.mid[1] - sum(q.mid[1] for q in out[-1]) / len(out[-1])) < .55 * min(p.height, max(q.height for q in out[-1])):
            out[-1].append(p)
        else:
            out.append([p])
    return [sorted(r, key=lambda q: q.box[0]) for r in out]


# ---------------------------------------------------------------- rates of tax
def percent(rate) -> Decimal:
    return Decimal(0) if rate in ("exempt", None) else Decimal(str(rate))


def rate_in(text: str) -> int | float | str | None:
    m = re.findall(r"(?<![\d.,])(\d{1,2}(?:[.,]\d{1,4})?) ?(?:%|per ?cent\b|pct\b)", text, re.I)
    if m:
        return tidy(Decimal(m[-1].replace(",", ".")))
    if re.search(r"\bzero[ -]?rate", text, re.I):
        return 0
    return "exempt" if re.search(r"\bexempt\b|GST[ -]free", text, re.I) else None


def _legend(rows: list[list[Piece]]) -> dict[str, int | float | str]:
    """Letters and marks that stand for a rate: "S = 20%", "A 20.00% 5.29 1.06", "* zero-rated". Without an explanation only Z (zero) and E (exempt) mean the same everywhere."""
    out: dict = {}
    for r in rows:
        line = " ".join(q.plain for q in r)
        for m in re.finditer(r"(?:^|[ (,;|])([A-Z]\d?|\d|\*|#|†)\)? ?(?:=|:|-|denotes|is|means|items?(?: are)?)? ?(?:VAT |GST |tax )?(?:rate )?(?:@ ?|at )?(\d{1,2}(?:\.\d{1,4})? ?%|zero[ -]?rated?|exempt)", line, re.I):
            out.setdefault(m[1].upper(), rate_in(m[2]))
    for q in (q for r in rows for q in r):          # "20.0% S" beside a line
        m = re.fullmatch(r"(\d{1,2}(?:\.\d{1,4})? ?%) ?([A-Z])", q.plain)
        if m:
            out.setdefault(m[2], rate_in(m[1]))
    found = {rate_in(q.plain) for r in rows for q in r if L.IS_TAX.search(q.plain)} - {None, 0, "exempt"}
    return {"Z": 0, "ZR": 0, "E": "exempt", **({"S": found.pop()} if len(found) == 1 else {}), **out}


def rounded(exact: Decimal) -> set[int]:
    low = int(exact // 1)
    return {low, low + (exact != low)}


def fits(base: int, tax: int, rate, inclusive: bool) -> bool:
    """To the cent, rounded up or down."""
    r = percent(rate)
    return tax in rounded(base * r / (100 + r) if inclusive else base * r / 100)


def by_line(lines: list[int], rate, inclusive: bool) -> set[int]:
    """Tax that was worked out line by line and added up: rounded to a whole cent, a half or a tenth."""
    r, half = percent(rate), Decimal("0.5")
    exact = [a * r / (100 + r if inclusive else 100) for a in lines]
    sums = (sum((x + half) // 1 for x in exact), sum((x * 2 + half) // 1 for x in exact) / 2, sum(x * 10 // 1 for x in exact) / 10)
    return {int((s + d) // 1) for s in sums for d in (0, half)}


# ---------------------------------------------------------------- the table of items
def _split_heads(ps: list[Piece]) -> list[Piece]:
    """Headings that stand close together were read as one line: "Qty Unit price Amount"."""
    out = []

    def parts(p: Piece, start: int) -> list[tuple[int, int]] | None:          # every part has to be a heading that is known: "Qty sent | Unit"
        ends = [m.end() for m in re.finditer(r"\S+", p.plain) if m.end() > start]
        for e in reversed(ends):
            if _head_kind(p.plain[start:e]) and (rest := parts(p, e + 1) if e < len(p.plain) else []) is not None:
                return [(start, e), *rest]
        return None
    for p in ps:
        if " " in p.plain and len(p.plain) < 50 and not re.search(r"\d", p.plain) and _head_kind(p.plain) is None:
            cuts = parts(p, 0)
            kinds = [_head_kind(p.plain[a:b]) for a, b in cuts or []]
            if len(set(kinds) & {QTY_COL, PRICE_COL, AMOUNT_COL, UNIT_COL, NAME_COL, RATE_COL}) > 1 and len(set(kinds)) == len(kinds):
                out += [p.cut(a, b) for a, b in cuts]
                continue
        found = list(L.HEAD.finditer(p.plain)) if " " in p.plain and len(p.plain) < 70 else []
        if len(found) > 1 and sum(len(m[0].replace(" ", "")) for m in found) == len(p.plain.replace(" ", "")) and sum(_head_kind(m[0]) == NAME_COL for m in found) < 2:          # "Item description" is one heading
            out += [p.cut(*m.span()) for m in found]
        else:
            out.append(p)
    return out


_PER = re.compile(r" ?(?:/|\bper\b) ?(10|100|1,?000|10,?000)\b", re.I)          # "Net price per 100"


def _head_kind(text: str) -> str | None:
    if _PER.search(text) and re.fullmatch(r"(?:(?:net|list|unit|our|trade|goods|sell(?:ing)?) ?)?(?:price|rate|cost|net|list|each|£|€|\$)?", L.BESIDE.sub("", _PER.sub("", text)).strip(" ()-/.") or "£", re.I):
        return PRICE_COL
    t = re.sub(r"\s+", " ", re.sub(r"[.:*'\"_|]", "", text)).strip()
    t = re.sub(r"^\d{1,2} (?=[A-Z][a-z])", "", re.sub(r"^[EL] (?=(?:each|price|unit|per)\b)", "£ ", t))          # a printed form numbers its fields: "13 Qty"; a £ that was read as E
    if L.IS_TAX.match(t):          # "VAT" and "VAT %" are rates, "VAT £" is an amount
        return OTHER_COL if re.search(r"[£€$]|amount|value|\b[A-Z]{3}$(?<!VAT)(?<!GST)(?<!HST)", t) else RATE_COL
    if re.fullmatch(r"(?:unit|each) ?[£€$ER]|[£€$] ?(?:per )?(?:unit|each)", t, re.I):
        return PRICE_COL
    bare_ = t if re.fullmatch(r"(?:total|amount) inc\w*.*", t, re.I) else L.BESIDE.sub("", re.sub(r"\b(?:GBP|EUR|USD|AUD|CAD|NZD|SGD|INR|CHF|ZAR)\b", "", t)).strip(" ()-/") or "£"
    bare_ = "£" if bare_ in ("R", "L", "E") else bare_
    return next((kind for kind, pattern in L.COLUMNS if len(bare_) <= 26 and pattern.search(bare_)), None)


_NOT_QTY = re.compile(r"\bord(?:er|er'?d|ered|\.)?\b|follow|\bback|b/?o\b|outstanding|balance|short|return|line|pos\b|item(?!s)|price|weight|kg|ean|code|£|€|\$", re.I)
_ORDERED = re.compile(r"(?:(?:qty|quantity|no\.?|number|units|pcs)\.? )?ord(?:er|er'?d|ered|\.)?\.?(?: (?:qty|quantity))?\.?", re.I)


def _is_head(row: list[Piece]) -> bool:
    kinds = [_head_kind(q.plain) for q in row] if not any(re.search(r"\d", _PER.sub("", q.plain)) for q in row) else []
    return sum(k is not None for k in kinds) > 1 and bool({NAME_COL, QTY_COL, PRICE_COL, AMOUNT_COL} & set(kinds))


def _by_content(rows: list[list[Piece]], n: int, heads: list[tuple[str, Piece]]) -> tuple[list[tuple[str, Piece]], int]:
    """What stands below a heading says more than its word: "Goods" is a name or an amount, "Number" a quantity or a code. Returns the headings and how many rows look like goods."""
    body = []
    for r in rows[n + 1:n + 12]:
        if r[0].page != rows[n][0].page or L.STOP.match(r[0].plain) or any(L.SUM.match(q.plain) for q in r) or _is_head(r):
            break
        body.append(r)
    heads = sorted(heads, key=lambda h: h[1].box[0])
    if not body:
        return heads, 0
    edges = _edges([(OTHER_COL, q) for _, q in heads], [])
    for i, e in enumerate(edges[:-1]):          # what is wider than its heading, a name above all, does not end half way to the next one
        nxt = heads[i + 1][1]
        reach = [q.box[2] for r in body for q in r if heads[i][1].box[0] - 2 * q.height < q.box[0] < heads[i][1].box[2] and q.box[2] < nxt.box[2]]
        right_ = max([x for x in reach if x < nxt.box[0]], default=None)
        starts = [q.box[0] for r in body for q in r if heads[i][1].box[2] < q.box[0] < nxt.box[2] and q.mid[0] > e[2] - 2 * q.height]
        if right_ and right_ > e[2] or starts and min(starts) < e[2]:
            e[2] = edges[i + 1][1] = min([x for x in [*starts, nxt.box[0]] if not right_ or x > right_], default=e[2]) - 1
    cols: list[dict[int, str]] = [{} for _ in heads]
    for k, r in enumerate(body):
        for q in _by_column(r, edges):
            i = next((i for i, e in enumerate(edges) if e[1] <= q.mid[0] < e[2]), None)
            if i is not None:
                cols[i][k] = f"{cols[i][k]} {q.plain}" if k in cols[i] else q.plain

    def num(i, k):
        m = re.fullmatch(rf"[£€$]? ?(\d[\d,.]*)(?: ?(?:{L.UNITS})\.?)?", cols[i].get(k, ""), re.I)
        got = number(m[1], rows[n][0].mark) if m else None
        return Decimal(str(got[0])) if got else None
    kinds = [k for k, _ in heads]
    said = [q.plain for _, q in heads]
    full = range(len(heads))
    wordy = [sum(bool(re.search(r"[A-Za-z]{3}", t)) and not re.fullmatch(rf"(?:{L.UNITS})\.?", t, re.I) for t in c.values()) for c in cols]
    count = [sum(num(i, k) is not None for k in cols[i]) for i in full]
    names = kinds.index(NAME_COL) if NAME_COL in kinds else -1
    if names < 0 or cols[names] and wordy[names] * 2 < len(cols[names]):          # the names stand where the words are
        i = max((i for i in full if kinds[i] != DATE_COL and re.search(r"[A-Za-z]{3}", said[i])), key=lambda i: (wordy[i], sum(map(len, cols[i].values()))), default=-1)
        if i >= 0 and wordy[i] > .6 * len(cols[i]) and wordy[i] * 2 > len(body) and (names < 0 or wordy[i] > wordy[names]):
            if names >= 0:
                kinds[names] = CODE_COL if CODE_COL not in kinds and not count[names] * 2 > len(cols[names]) else OTHER_COL
            kinds[i], names = NAME_COL, i

    def product(a, b, c) -> int:          # in how many rows is the third the product of the other two? 1 x 5.00 = 5.00 alone proves nothing
        fit = [(x, y, z) for k in range(len(body)) if None not in (x := num(a, k), y := num(b, k), z := num(c, k)) and z > 0 and abs(x * y - z) <= Decimal("0.011")]
        return len(fit) if any(x != 1 and y != 1 for x, y, z in fit) else 0
    numeric = [i for i in full if count[i] * 2 > len(cols[i]) > 0 and not L.IS_TAX.match(said[i])]
    known = [i for i in numeric if kinds[i] in (QTY_COL, PRICE_COL, AMOUNT_COL)]
    if len(numeric) > 2 and not {QTY_COL, PRICE_COL, AMOUNT_COL} <= {kinds[i] for i in known}:
        proof = max(((product(a, b, c), a, b, c) for c in numeric for b in numeric for a in numeric if len({a, b, c}) == 3 and kinds[c] in (AMOUNT_COL, OTHER_COL) and kinds[b] in (PRICE_COL, AMOUNT_COL, OTHER_COL) and kinds[a] in (QTY_COL, OTHER_COL, CODE_COL, UNIT_COL, AMOUNT_COL) and b < c
                     and not re.search(r"[.,]\d{2}$", next(iter(cols[a].values())))), default=(0,))
        if proof[0] > 1 and proof[0] * 2 > len(body):
            for i, kind in zip(proof[1:], (QTY_COL, PRICE_COL, AMOUNT_COL)):
                kinds = [OTHER_COL if k == kind and j != i and kind != AMOUNT_COL else k for j, k in enumerate(kinds)]
                kinds[i] = kind
    if not {PRICE_COL, AMOUNT_COL} & set(kinds):          # "At | £7.90/box"
        i = next((i for i in full if kinds[i] == OTHER_COL and cols[i] and sum(bool(re.match(r"[£€$] ?\d|\d+[.,]\d{2}(?: ?(?:/|per |each|ea\b))", t)) for t in cols[i].values()) * 2 > len(cols[i])), None)
        if i is not None:
            kinds[i] = PRICE_COL
    paid = [i for i in full if kinds[i] == AMOUNT_COL and count[i] and not re.search(r"\bTAX|\bVAT|\bGST|gross|inc", said[i], re.I)]
    if QTY_COL in kinds and PRICE_COL not in kinds and len(paid) > 1:          # "£ | Total £", and too little was read for the proof: the smaller one is the price of one piece
        both = [(x, y) for k in range(len(body)) if (x := num(paid[0], k)) is not None and (y := num(paid[1], k)) is not None]
        if both and all(x <= y for x, y in both) and any(x < y for x, y in both):
            kinds[paid[0]] = PRICE_COL
    if names >= 0 and AMOUNT_COL not in kinds:          # what came counts, not what was ordered: that is taken only if there is nothing else
        kinds = [OTHER_COL if k == QTY_COL and _ORDERED.fullmatch(t) else k for k, t in zip(kinds, said)]
    if QTY_COL not in kinds and names >= 0:
        plain = [i for i in numeric if kinds[i] in (OTHER_COL, CODE_COL, UNIT_COL) and re.search(r"[A-Za-z#]", said[i]) and not re.search(r"\d", said[i]) and not _NOT_QTY.search(said[i]) and (kinds[i] == OTHER_COL or i > names)
                 and sum(num(i, k) % 1 == 0 and not re.search(r"\d[.,]\d{2}$", cols[i][k]) for k in cols[i] if num(i, k) is not None) * 2 > len(cols[i])]
        plain = plain if len(plain) == 1 else [i for i in full if kinds[i] == OTHER_COL and _ORDERED.fullmatch(said[i]) and count[i]]
        if len(plain) == 1 and len(cols[plain[0]]) * 2 > len(body):
            kinds[plain[0]] = QTY_COL
    if len(heads) > 3 and names != 0 and _head_kind(said[0]) is None and heads[0][1].box[2] + 2.5 * heads[0][1].height < heads[1][1].box[0] and names >= 0:          # a word in a bar beside the table, at the height of the headings, is none of them
        lines_ = [k for k in cols[names] if any(num(i, k) is not None for i in full[1:])]
        if sum(k in cols[0] for k in lines_) * 2 < len(lines_):
            return [(k, q) for k, (_, q) in zip(kinds[1:], heads[1:])], len(lines_)
    good = sum(names >= 0 and bool(re.search(r"[A-Za-z]{3}", cols[names].get(k, ""))) and any(num(i, k) is not None for i in full if kinds[i] in (QTY_COL, AMOUNT_COL)) for k in range(len(body)))
    return [(k, q) for k, (_, q) in zip(kinds, heads)], good


def _columns(rows: list[list[Piece]]) -> tuple[list[tuple[str, Piece]], list[Piece]] | None:
    """The heading row of the table: which kind of value stands in which column."""
    best = None
    for n, row in enumerate(rows):
        if len(row) < 2 or any(_is_money(q) and not (_PER.search(q.plain) and _head_kind(q.plain)) for q in row):
            continue
        beside = [q for k in (n - 1, n + 1) if 0 <= k < len(rows) and rows[k][0].page == row[0].page and abs(rows[k][0].mid[1] - row[0].mid[1]) < 2.1 * row[0].height for q in rows[k] if not re.search(r"\d", q.plain) and len(q.plain) < 16]
        heads, seen, odd = [], set(), []
        for q in row:
            kind = _head_kind(q.plain)
            for o in beside:          # "Unit" above "price"
                if _over(q, o) > .5:
                    both = _head_kind(f"{o.plain} {q.plain}" if o.mid[1] < q.mid[1] else f"{q.plain} {o.plain}")
                    if both and (kind is None or kind in (UNIT_COL, NAME_COL, RATE_COL)) and both != NAME_COL:
                        kind = both
            if kind is None:
                if len(q.plain) <= 26 and not re.search(r"\d{3}", _PER.sub("", q.plain)):
                    heads.append((OTHER_COL, q))
                    odd.append(q)
                continue
            if kind == NAME_COL and kind in seen and re.search(r"desc|desig|detail|particul", q.plain, re.I):          # "Article" and "Description": the first one is the code
                heads = [(CODE_COL if k == NAME_COL else k, h) for k, h in heads]
            elif kind == QTY_COL and kind in seen and not re.search(r"\bord", q.plain, re.I) and any(k == QTY_COL and re.search(r"\bord", h.plain, re.I) for k, h in heads):          # what came counts, not what was ordered
                heads = [(OTHER_COL if k == QTY_COL else k, h) for k, h in heads]
            elif kind == PRICE_COL and kind in seen and re.search(r"\bnet\b|after|disc", q.plain, re.I) and not re.search(r"\blist\b", q.plain, re.I):          # "List price | Disc. | Net price": what is paid counts
                heads = [(OTHER_COL if k == PRICE_COL else k, h) for k, h in heads]
            elif kind in seen and kind not in (AMOUNT_COL, OTHER_COL):
                kind = OTHER_COL
            heads.append((kind, q))
            seen.add(kind)
        if QTY_COL not in seen and [k for k, _ in heads if k in (PRICE_COL, AMOUNT_COL)] == [AMOUNT_COL, PRICE_COL, AMOUNT_COL]:          # "Total | Each $ | Amount $": the first one counts pieces
            i = next(i for i, (k, _) in enumerate(heads) if k == AMOUNT_COL)
            heads[i] = (QTY_COL, heads[i][1])
            seen.add(QTY_COL)
        if NAME_COL not in seen and heads:          # "Goods", "Job" or a word that is not known: the column of the names all the same
            i = next((i for i, (k, q) in enumerate(heads) if any(q is o for o in odd) and re.search(r"[A-Za-z]{3}", q.plain)), None)
            if heads[0][0] == AMOUNT_COL:
                i = 0
            elif i is None:
                i = next((i for i, (k, _) in enumerate(heads) if k == CODE_COL), None)
            if i is not None and len(heads) > 2 and seen & {QTY_COL, PRICE_COL, AMOUNT_COL}:
                heads[i] = (NAME_COL, heads[i][1])
                seen = {k for k, _ in heads}
        names = next((i for i, (k, _) in enumerate(heads) if k == NAME_COL), None)
        if QTY_COL not in seen and PRICE_COL in seen and names is not None:          # "What I did | No. | Each"
            i = next((i for i, (k, q) in enumerate(heads) if k == CODE_COL and i > names and re.match(r"no\b|#", q.plain, re.I)), None)
            if i is not None:
                heads[i] = (QTY_COL, heads[i][1])
                seen.add(QTY_COL)
        if PRICE_COL in seen and AMOUNT_COL not in seen:          # amounts to the right of the prices, without a heading
            price = next(q for k, q in heads if k == PRICE_COL)
            far = [r[-1] for r in rows[n + 1:n + 7] if r[0].page == price.page and _bare_money(r[-1]) and r[-1].box[0] > price.box[2] + .3 * price.height and len([q for q in r if _bare_money(q)]) > 1]
            if len(far) > 1 or far and len(rows) > n + 1 and far[0] is rows[n + 1][-1]:
                box = (min(q.box[0] for q in far), price.box[1], max(q.box[2] for q in far), price.box[3])
                heads.append((AMOUNT_COL, Piece(price.page, box, [Char("£", 1., [], .5)], price.source, mark=price.mark, wide=price.wide)))
                seen.add(AMOUNT_COL)
        if PRICE_COL in seen and AMOUNT_COL not in seen and QTY_COL not in seen and NAME_COL in seen:          # only one column of money
            heads = [(AMOUNT_COL if k == PRICE_COL else k, q) for k, q in heads]
            seen = seen - {PRICE_COL} | {AMOUNT_COL}
        if PRICE_COL not in seen and sum(k == AMOUNT_COL for k, _ in heads) > 1:          # "Cost" and "Total": the first one is the price
            first = next(i for i, (k, _) in enumerate(heads) if k == AMOUNT_COL)
            if re.search(r"price|cost|charge", heads[first][1].plain, re.I):
                heads[first] = (PRICE_COL, heads[first][1])
        if not heads:
            continue
        heads, goods = _by_content(rows, n, heads)
        seen = {k for k, _ in heads}
        if (NAME_COL in seen or QTY_COL in seen and PRICE_COL in seen) and (AMOUNT_COL in seen or QTY_COL in seen):
            score = .5 * min(goods, 4) + len(seen - {OTHER_COL}) + (AMOUNT_COL in seen) - .2 * sum(k == OTHER_COL for k, _ in heads)
            if best is None or score > best[0]:
                best = (score, heads, row)
    return best[1:] if best else None


_QTY = re.compile(rf"^(?:x ?)?(?P<n>-?\d[\d.,']*) ?(?:x|@|off)?(?: ?(?P<unit>{UNITS})\.?)?$", re.I)


def _quantity(q: Piece) -> tuple[float, tuple[int, int], str, tuple[int, int]] | None:
    m = _QTY.match(q.plain) or re.match(r"^(?P<n>-?\d[\d.,]*) ?(?P<unit>[A-Za-z][\w /-]{0,14})?$", q.plain)
    got = number(m["n"].lstrip("-"), q.mark) if m else None
    if not got:
        return None
    unit = m["unit"] or ""
    return float(got[0]) * (-1 if m["n"].startswith("-") else 1), m.span("n"), "" if unit.lower() == "x" else unit, m.span("unit")


def _items(ps: list[Piece], legend: dict, peek=None) -> tuple[list[Item], tuple | None]:
    """peek(page, box) reads one empty field of the table again: a single "1" is easily overlooked in a whole page."""
    ps = _split_heads(ps)
    rows = _rows(ps)
    found = _columns(rows)
    if not found:
        return [], None
    heads, row = found
    page, top = row[0].page, max(q.box[3] for q in row)
    edges = _edges(heads, _until_sums([r for r in rows if r[0].page == page and r[0].mid[1] > top]))
    items: list[Item] = []
    for pg in sorted({p.page for p in ps if p.page >= page}):
        body = [r for r in rows if r[0].page == pg and (pg > page or r[0].mid[1] > top - .1 * r[0].height)]
        if pg > page:
            again = _columns([r for r in rows if r[0].page == pg])
            if not again:
                break
            low = max(q.box[3] for q in again[1])
            body = [r for r in body if r[0].mid[1] > low - .1 * r[0].height]
            edges = _edges(again[0], _until_sums(body))
        last, waiting = None, None
        body = _without_margin(body, edges[0][3])
        for n, r in enumerate(body):
            if items and last is not None and box_(r)[1] - last < 2.4 * r[0].height:          # what stands below a line belongs to it: the rest of a long name, a second article number
                extra = _cells(r, edges, legend)
                if NAME_COL in extra and not set(extra) & {AMOUNT_COL, QTY_COL, PRICE_COL} and not L.STOP.match(r[0].plain):
                    items[-1].below = f"{items[-1].below} {extra[NAME_COL].value}".strip()[:200]
            if L.STOP.match(r[0].plain) and not re.match(r"\d", r[0].plain) or any(L.SUM.match(q.plain) for q in r[1:]):
                if items and not any(_whole(_cells(q, edges, legend)) for q in body[n + 1:n + 5]):
                    break
                continue
            if last is not None and r[0].box[1] - last > 7 * r[0].height:
                break
            cells = _cells(r, edges, legend)
            if peek and AMOUNT_COL in cells and QTY_COL not in cells and any(e[0] == QTY_COL for e in edges):
                _, left, right, head = next(e for e in edges if e[0] == QTY_COL)
                a = cells[AMOUNT_COL].part.box
                left, right = max(left, head.box[0] - 2 * head.height), min(right, head.box[2] + 2 * head.height)
                got = peek(pg, (left, a[1] - .1 * (a[3] - a[1]), right, a[3] + .1 * (a[3] - a[1])))
                if got:
                    cells = _cells([*r, got], edges, legend)
            box = box_(r)
            if AMOUNT_COL in cells or QTY_COL in cells and (PRICE_COL in cells or NAME_COL in cells and not any(e[0] == AMOUNT_COL for e in edges)):
                if NAME_COL not in cells and waiting and box[1] - waiting[1] < 1.4 * r[0].height:
                    cells[NAME_COL] = waiting[0]
                items.append(Item(cells, pg, box))
                last, waiting = box[3], None
            elif NAME_COL in cells:
                if items and last is not None and NAME_COL not in items[-1].cells and box[1] - last < 1.2 * r[0].height:
                    items[-1].cells[NAME_COL] = cells[NAME_COL]
                waiting = (cells[NAME_COL], box[3])
                last = box[3] if last is not None else None
    return _counts_in_names(_without_sum(items)), (page, top)


def box_(row: list[Piece]) -> tuple:
    return min(q.box[0] for q in row), min(q.box[1] for q in row), max(q.box[2] for q in row), max(q.box[3] for q in row)


def _counts_in_names(items: list[Item]) -> list[Item]:
    """"2 Roller banners", "600 Programmes": without a column for the quantity it stands in front of the name, but then in every line."""
    names = [i.cells.get(NAME_COL) for i in items]
    found = [re.match(rf"(\d{{1,3}}(?:,\d{{3}})+|\d{{1,5}}) ?(?:x |({L.UNITS})\b\.? )?(?=[^\d\W]|\d)", str(f.value)) if f else None for f in names]
    if len(items) < 2 or any(QTY_COL in i.cells for i in items) or not all(found) or any(re.match(r"\d+ ?(?:mm|cm|m|kg|g|ml|l|oz|in|way|amp|ply|pin|gang|drawer|x)\b", str(f.value), re.I) for f in names):
        return items
    for i, f, m in zip(items, names, found):
        i.cells[QTY_COL] = Found(float(m[1].replace(",", "")), f.part.piece.part(f.part.start, f.part.start + m.end(1)) if f.part else None, .9)
        i.cells[NAME_COL] = Found(str(f.value)[m.end():].strip(), f.part, f.score)
    return items


def _without_sum(items: list[Item]) -> list[Item]:
    """An amount that is the sum of all lines above it is their sum, whatever word stands beside it."""
    for n in range(1, len(items)):
        it, name, first = items[n], items[n].cells.get(NAME_COL), items[0].cells.get(NAME_COL)
        amounts_ = [x.get(AMOUNT_COL) for x in items[:n]]
        if it.get(AMOUNT_COL) and None not in amounts_ and it.get(AMOUNT_COL) == sum(amounts_) and it.get(QTY_COL) is None and it.get(PRICE_COL) is None:
            aside = name is None or first is None or not (name.part and first.part) or name.part.box[0] > first.part.box[0] + 3 * name.part.piece.height
            if n > 2 or aside:
                return items[:n]
    return items


def _until_sums(rows: list[list[Piece]]) -> list[Piece]:
    out: list[Piece] = []
    for r in rows:
        if out and (L.STOP.match(r[0].plain) or any(L.SUM.match(q.plain) for q in r) or r[0].box[1] - max(q.box[3] for q in out) > 7 * r[0].height):
            break
        out += r
    return out


def _without_margin(rows: list[list[Piece]], head: Piece) -> list[list[Piece]]:
    """Leaves out what stands beside the table on the left: the address in a coloured bar, boxes to tick."""
    out = []
    left = min([q.box[0] for r in rows for q in r if q.box[0] < head.box[0] < q.box[2]], default=head.box[0])          # what reaches under the heading shows where the column begins
    for r in rows:
        inside = [q for q in r if q.box[2] > head.box[0] - 1.2 * q.height or q.box[0] > left - .5 * q.height]
        if inside:
            out.append(inside)
    return out


def _edges(heads: list[tuple[str, Piece]], body: list[Piece]) -> list[list]:
    """The columns reach half way to the next heading. The names often start far left of a heading that is centred: there the names themselves say where they start."""
    edges = []
    for i, (kind, q) in enumerate(heads):
        left = 0. if i == 0 else (heads[i - 1][1].box[2] + q.box[0]) / 2
        right = 1e9 if i == len(heads) - 1 else (q.box[2] + heads[i + 1][1].box[0]) / 2
        edges.append([kind, left, right, q])
    for i, e in enumerate(edges):          # a name is long and starts at the left: it may reach up to the next heading
        if e[0] == NAME_COL and i:
            before = edges[i - 1][3].box[2]
            starts = [q.box[0] for q in body if before < q.box[0] <= e[3].box[2] and re.search(r"[A-Za-z]{3}", q.plain)]
            if starts:
                e[1] = edges[i - 1][2] = max(before + 1, min((before + min(starts)) / 2 + .4 * (min(starts) - before) / 2, e[1]))
        if e[0] == NAME_COL and i + 1 < len(edges):
            e[2] = max(e[2], edges[i + 1][3].box[0] - .8 * edges[i + 1][3].height)
            edges[i + 1][1] = e[2]
    return edges


def near(qty, price, amount) -> bool:
    """Quantity x price, rounded to a cent either way."""
    return abs(Decimal(str(qty)) * Decimal(str(price)) - Decimal(str(amount))) < Decimal("1.0001")


def _whole(cells: dict) -> bool:
    """A row whose own sum is right is an item, even after a subtotal."""
    q, p, a = (cells[k].value if k in cells else None for k in (QTY_COL, PRICE_COL, AMOUNT_COL))
    return None not in (q, p, a) and NAME_COL in cells and near(q, p, a)


def _by_column(row: list[Piece], edges: list) -> list[Piece]:
    """Two columns that were read as one line are cut where the next word stands in another column."""
    out = []
    name = next((e for e in edges if e[0] == NAME_COL), None)
    for q in row:
        spans = [m.span() for m in re.finditer(r"\S+", q.plain)]
        if len(spans) < 2 or not re.search(r"\d", q.plain) or _bare_money(q):
            out.append(q)
            continue

        def column(span):
            x = q.part(*span)
            mid = (x.box[0] + x.box[2]) / 2
            return next((i for i, e in enumerate(edges) if e[1] <= mid < e[2]), len(edges) - 1)
        cols, start = [column(s) for s in spans], 0
        cuts = [i for i in range(1, len(spans)) if cols[i] != cols[i - 1] and not (name and edges[cols[i - 1]] is name and not re.match(r"[£€$\d(-]", q.plain[spans[i][0]:]))]
        for i in [*cuts, len(spans)]:
            out.append(q.cut(spans[start][0], spans[i - 1][1]) if cuts else q)
            start = i
    return out


def _rate_of(text: str, legend: dict, column: bool = False):
    r = rate_in(text)
    if r is not None:
        return r
    t = text.strip(" .()")
    if column and re.fullmatch(r"\d{1,2}(?:\.\d{1,3})?", t) and float(t) < 30:          # "20.00" under "VAT %"
        return tidy(Decimal(t))
    return legend.get(t.upper())


def _cells(row: list[Piece], edges: list, legend: dict) -> dict[str, Found]:
    cells: dict[str, Found] = {}
    names: list[Piece] = []
    for q in _by_column(row, edges):
        x = q.mid[0]
        kind, head = next(((k, h) for k, a, b, h in edges if a <= x < b), (None, None))
        if kind == NAME_COL and (_bare_money(q) or re.fullmatch(r"[\d,. ]+", q.plain)) and q.box[0] > head.box[2]:
            i = next(i for i, e in enumerate(edges) if e[0] == NAME_COL)
            if i + 1 < len(edges):
                kind, head = edges[i + 1][0], edges[i + 1][3]
        if kind is None:
            continue
        if kind in (AMOUNT_COL, PRICE_COL):
            if re.fullmatch(r"\d[\d,]*:\d{2}", q.plain):          # a point that was read as a colon
                q = Piece(q.page, q.box, [Char("." if c.text == ":" else c.text, min(c.sure, .6) if c.text == ":" else c.sure, c.other, c.x) for c in q.chars], q.source, mark=q.mark, wide=q.wide)
            got = [a for a in amounts(q) if kind == PRICE_COL or isinstance(a.value, int)]          # only a price has parts of a cent
            if got:
                a = got[-1] if kind == AMOUNT_COL else got[0]
                if kind == PRICE_COL or a.money or len(a.part.plain) >= len(q.plain) - 1 and a.value:
                    per = _PER.search(head.plain) if kind == PRICE_COL else None
                    small = kind == PRICE_COL and not a.small and not a.currency and re.search(r"\(?(?:p|pence|cents|¢)\)?$|^p\b|pence", head.plain, re.I)
                    cells.setdefault(kind, Found(tidy(Decimal(str(a.value)) / (100 if small else 1) / int(per[1].replace(",", "") if per else 1)), a.part, 1.))
                rest = q.plain[a.part.end:].strip()
                if RATE_COL not in cells and rest and kind == AMOUNT_COL and _rate_of(rest, legend) is not None:          # "4.50 A" on a till receipt
                    cells[RATE_COL] = Found(_rate_of(rest, legend), a.part, .8)
        elif kind == QTY_COL or kind == UNIT_COL and QTY_COL not in cells and not any(e[0] == QTY_COL for e in edges) and re.match(r"\d", q.plain):
            got = _quantity(q)
            if got:
                cells.setdefault(QTY_COL, Found(got[0], q.part(*got[1]), 1.))
                if got[2]:
                    cells.setdefault(UNIT_COL, Found(got[2], q.part(*got[3]), 1.))
        elif kind == RATE_COL:
            r = _rate_of(q.plain, legend, "%" in head.plain or "rate" in head.plain.lower() or not _is_money(q))
            if r is not None:
                cells.setdefault(RATE_COL, Found(r, q.part(0, len(q.plain)), 1.))
        elif kind == DISC_COL:
            got = number(q.plain.rstrip("% "), q.mark)
            if got:
                cells[kind] = Found(tidy(got[0]), q.part(0, len(q.plain)), 1.)
        elif kind == NAME_COL:
            names.append(q)
        elif q.plain and kind not in cells and kind != OTHER_COL:
            cells[kind] = Found(q.text, q.part(0, len(q.plain)), 1.)
    if names:
        text = " ".join(q.text for q in names)
        mark = re.search(r" ?([*#†])$|^([*#†]) ?", text)
        if mark and RATE_COL not in cells and (mark[1] or mark[2]) in legend:
            cells[RATE_COL] = Found(legend[mark[1] or mark[2]], names[-1].part(0, len(names[-1].plain)), .8)
        count = re.match(r"(\d{1,4}) ?[x×] (?=\S*[A-Za-z]{2})", text)
        if count and QTY_COL not in cells and not any(e[0] == QTY_COL for e in edges):
            cells[QTY_COL] = Found(float(count[1]), names[0].part(0, count.end(1)), .9)
            text = text[count.end():]
        cells[NAME_COL] = Found(re.sub(r" ?[*#†]$|^[*#†] ?|^[•·-] ", "", text).strip(), names[0].part(0, len(names[0].plain)), 1.)
    return cells


_TIMES = re.compile(rf"(?P<q>\d+(?:[.,]\d+)?) ?(?P<u>{UNITS})?\.? ?(?:x|@|at) ?(?P<p>[£€$]? ?\d[\d,]*(?:[.,]\d+)?)(?P<s> ?p\b|c\b|¢)?", re.I)


def _times(text: str, mark: str = ".") -> tuple[float, int | float, str] | None:
    """"6 hrs @ £42.00" -> 6, 4200, hrs"""
    m = _TIMES.search(text)
    q, p = (number(m["q"], mark), number(re.sub(r"[£€$ ]", "", m["p"]), mark)) if m else (None, None)
    if not q or not p:
        return None
    return float(q[0]), tidy(p[0] * (1 if m["s"] else 100)), m["u"] if m["u"] and m["u"].lower() not in ("x", "at") else ""


def _with_times(cells: dict, line: str, mark: str) -> bool:
    t = _times(line, mark)
    if not t or not near(t[0], t[1], cells[AMOUNT_COL].value):
        return False
    cells[QTY_COL], cells[PRICE_COL] = Found(t[0], None, .8), Found(t[1], None, .8)
    if t[2]:
        cells[UNIT_COL] = Found(t[2], None, .8)
    return True


def _loose_items(rows: list[list[Piece]], targets: set[int]) -> list[Item]:
    """A letter without a table: rows with a name on the left and an amount on the right, if together they make the net amount or the total."""
    items: list[Item] = []
    best: list[Item] = []
    here, tax = [r for r in rows if r[0].page == 0], 0
    for n, r in enumerate(here):
        if len(r) > 2 and re.fullmatch(r"[A-Z*]{1,2}", r[-1].plain):          # "T" for taxed
            r = r[:-1]
        if len(r) > 2 and re.search(r"[A-Za-z]{3}", r[1].plain) and any(abs(x[0].box[0] - r[1].box[0]) < .5 * r[1].height and len(x) > 1 and _bare_money(x[-1]) for x in here[n + 1:n + 6]):          # a word in the margin: "the work | Manual, Dutch into English | 773.90"
            r = r[1:]
        line = " ".join(q.plain for q in r)
        got = [a for a in amounts(r[-1]) if a.money and isinstance(a.value, int)]
        name = r[0].plain if len(r) > 1 else r[0].plain[:got[-1].part.start].strip(" .:-") if got else ""
        more = _times(line, r[0].mark)
        if items and more and near(more[0], more[1], items[-1].get(AMOUNT_COL)) and QTY_COL not in items[-1].cells:          # the line below: "38.5 hours at $31.25 per hour"
            _with_times(items[-1].cells, line, r[0].mark)
            continue
        if got and len(r[-1].plain) - got[-1].part.end > 5:          # an amount in the middle of a sentence
            continue
        if not got or len(name) < 3 or L.NO_ITEM.search(line) or not re.search(r"[A-Za-z]{3}", name):
            if items and got and kind_of(name) == "tax":          # a line that is free of tax may follow below the tax
                tax += got[-1].value
            elif items and L.NO_ITEM.search(line) and got:
                break
            continue
        if len(items) > 1 and got[-1].value == sum(i.get(AMOUNT_COL) for i in items):          # "Our charges 1,455.00": the sum of the lines above
            continue
        cells = {AMOUNT_COL: Found(got[-1].value, got[-1].part, 1.), NAME_COL: Found(re.sub(r"^\d{1,2}[.)] |^[•·*-] ", "", r[0].text if len(r) > 1 else r[0].part(0, got[-1].part.start).text.strip(" .:-")), r[0].part(0, len(r[0].plain)), 1.)}
        if re.search(r"\bexempt\b", line + "\0" + (here[n + 1][0].plain if n + 1 < len(here) and len(here[n + 1]) == 1 else ""), re.I):          # "(exempt from VAT)" beside or below it
            cells[RATE_COL] = Found("exempt", None, .8)
        if not _with_times(cells, line, r[0].mark) and len(r) > 3 and _bare_money(r[-2]) and (count := _quantity(r[-3])) and near(count[0], amounts(r[-2])[0].value, got[-1].value):          # name | 150 | 2.75 | 412.50
            cells[QTY_COL], cells[PRICE_COL] = Found(count[0], r[-3].part(*count[1]), 1.), Found(amounts(r[-2])[0].value, amounts(r[-2])[0].part, 1.)
        items.append(Item(cells, 0, (r[0].box[0], min(q.box[1] for q in r), r[-1].box[2], max(q.box[3] for q in r))))
        if {(total := sum(i.get(AMOUNT_COL) for i in items)), total + tax} & targets:
            best = list(items)
    return best


_LISTED = re.compile(rf"^(?:[-•*·–] ?|\d{{1,2}}[.)] )?(?P<q>\d{{1,3}}(?:,\d{{3}})+|\d{{1,5}}(?:\.\d+)?) ?(?:(?:x|×|no\.?|off) )?(?:(?P<u>{L.UNITS})\.? )?(?:of )?(?P<n>[^\W\d_].{{2,}}?)(?:,? ?(?:at|@|-|–|:|,|for)? ?[£€$] ?(?P<p>\d[\d,]*(?:\.\d+)?)(?: ?(?:each|ea|per \w+|/ ?\w+|a \w+|p/\w+))?)?[.;,]?$", re.I)


def _listed_items(rows: list[list[Piece]]) -> list[Item]:
    """An order in a letter, or a delivery note without headings: "12 x exam gloves, medium, at £7.90", or a name with a quantity at the end of the line."""
    out: list[Item] = []
    for r in rows:
        p = r[0]
        m = _LISTED.match(p.plain) if len(r) == 1 and not dates(p) and not L.ADDRESS.search(p.plain) and not L.PHONE.search(p.plain) and not re.match(r"\d+ ?(?:days?|weeks?|months?|hours?)\b", p.plain, re.I) else None
        if m and not L.STOP.match(m["n"]):
            cells = {QTY_COL: Found(float(m["q"].replace(",", "")), p.part(*m.span("q")), .9), NAME_COL: Found(p.part(*m.span("n")).text.strip(" ,"), p.part(*m.span("n")), .9)}
            if m["u"]:
                cells[UNIT_COL] = Found(m["u"], p.part(*m.span("u")), .9)
            if m["p"] and (got := number(m["p"], p.mark)):
                cells[PRICE_COL] = Found(tidy(got[0] * 100), p.part(*m.span("p")), .9)
            out.append(Item(cells, p.page, box_(r)))
            continue
        q = _quantity(r[-1]) if len(r) in (2, 3) else None
        name = r[-2] if q else None
        if name is not None and (q[2] or q[0] == int(q[0])) and re.search(r"[A-Za-z]{3}", name.plain) and len(name.plain) > 5 and r[-1].box[0] > name.box[2] and not (L.STOP.match(name.plain) or name.plain.endswith(":") or L.PHONE.search(name.plain) or L.ADDRESS.search(name.plain) or L.NO_FIRM.search(name.plain) or dates(name)) and (len(r) == 2 or re.fullmatch(r"[A-Z\d][\w./-]{1,14}", r[0].plain)) and (q[2] or len(r) == 3):
            cells = {QTY_COL: Found(q[0], r[-1].part(*q[1]), .8), NAME_COL: Found(name.text, name.part(0, len(name.plain)), .8)}
            if q[2]:
                cells[UNIT_COL] = Found(q[2], r[-1].part(*q[3]), .8)
            if len(r) == 3:
                cells[CODE_COL] = Found(r[0].text, r[0].part(0, len(r[0].plain)), .8)
            out.append(Item(cells, p.page, box_(r)))
    return out if len(out) > 1 or out and PRICE_COL in out[0].cells else []


def _receipt_items(rows: list[list[Piece]], legend: dict) -> list[Item]:
    """A till receipt has no headings: every row above the total that ends with an amount is an item."""
    items: list[Item] = []
    waiting = None
    right = max((q.box[2] for r in rows for q in r), default=0)
    for r in rows:
        line, mark = " ".join(q.plain for q in r), r[0].mark
        if re.match(r"(?:(?:grand |sub ?-?)?total|balance|amount|to pay|net\b|goods|V\.?A\.?T\b|GST\b|HST\b|(?:sales )?tax\b)", line, re.I) and _is_money(r[-1]):
            break
        if L.PHONE.search(line) or L.IS_TAX.search(line) or L.POSTAL.search(line) and not _is_money(r[-1]) or re.search(r"\d{1,2}:\d{2}|\btill\b|served|cashier|server|table \d|covers|receipt|register", line, re.I) or dates(r[0]):
            continue
        got = [a for a in amounts(r[-1]) if a.money and a.part.box[2] > .72 * right and isinstance(a.value, int)]
        t = _times(line, mark)
        if got:
            a = got[-1]
            name = " ".join([*(q.text for q in r[:-1]), r[-1].part(0, a.part.start).text if a.part.start else ""]).strip()
            count = re.match(r"(\d{1,3}) ?x? +(?=[A-Za-z])", name)
            cells = {AMOUNT_COL: Found(a.value, a.part, 1.)}
            code = _rate_of(r[-1].plain[a.part.end:].strip() or "?", legend)
            if code is not None:
                cells[RATE_COL] = Found(code, None, .8)
            if t and near(t[0], t[1], a.value) and (not re.search(r"[A-Za-z]{3}", _TIMES.sub("", name)) or waiting and not name[:1].isalpha()):
                name = ""
            if t:
                _with_times(cells, line, mark)
            elif count and a.value % int(count[1]) == 0:
                cells[QTY_COL], cells[PRICE_COL] = Found(float(count[1]), None, .8), Found(a.value // int(count[1]), None, .8)
                name = name[count.end():]
            if not name and waiting is not None:
                name, r = waiting.text, [waiting, *r]
            elif not name:
                continue
            flag = re.search(r" ([A-Z])$", name)
            if flag and flag[1] in legend:
                cells.setdefault(RATE_COL, Found(legend[flag[1]], None, .8))
                name = name[:flag.start()]
            cells[NAME_COL] = Found(_TIMES.sub("", name).strip(" -@,") or name, r[0].part(0, len(r[0].plain)), 1.)
            items.append(Item(cells, r[0].page, (min(q.box[0] for q in r), min(q.box[1] for q in r), max(q.box[2] for q in r), max(q.box[3] for q in r))))
            waiting = None
        elif t and items and near(t[0], t[1], items[-1].get(AMOUNT_COL)):
            items[-1].cells[QTY_COL], items[-1].cells[PRICE_COL] = Found(t[0], None, .8), Found(t[1], None, .8)
        elif re.search(r"[A-Za-z]{3}", line):
            waiting = r[0]
    return items


# ---------------------------------------------------------------- amounts with their meaning
@dataclass
class Money:
    value: int
    part: Part
    label: str
    rate: int | float | str | None
    kind: str           # tax, net, total, discount, carriage, "" or one of labels.ADJUST


def _all_money(ps: list[Piece], items: list[Item]) -> list[Money]:
    out = []
    for p in ps:
        if any(it.page == p.page and it.box[1] <= p.mid[1] <= it.box[3] for it in items):
            continue
        previous = 0
        for a in (a for a in amounts(p) if a.money and isinstance(a.value, int) and not a.small):
            own, previous = p.plain[previous:a.part.start], a.part.end
            left, seen = "", 0
            for q in _row_left(p, ps):
                if _bare_money(q):
                    if left:
                        break
                    seen += 1
                    if seen > 3:
                        break
                    continue
                left = q.plain + "|" + left
                if len(left) > 16 or kind_of(q.plain):          # the nearest word says it; what stands further left may belong to something else
                    break
            own, row = own.strip(" :|"), left.strip("|: ")
            above, close = _heading(p, ps, 7), next((q.plain for q in _above(p, ps, 1.6, .4)), "")
            only_rate = bool(L.ONLY_RATE.fullmatch(row)) and (seen or any(_bare_money(q) for q in _row_right(p, ps)))          # a row of the analysis: 20% | net | tax
            label = own if kind_of(own) else row if kind_of(row) and not (only_rate and kind_of(above)) else above if kind_of(above) and (seen or only_rate or not row) else close if kind_of(close) else own or row
            rate = next((r for r in (rate_in(own), rate_in(row), rate_in(label) if label in (above, close) else None) if r is not None), None)
            out.append(Money(a.value, a.part, label, rate, kind_of(label)))
    lines = [i.get(AMOUNT_COL) for i in items]
    if lines and None not in lines and not any(m.kind == "net" for m in out):          # "Merchandise 393.28": the sum of the lines under a name that is not known
        for m in out:
            if not m.kind and m.value == sum(lines) and re.search(r"[A-Za-z]{3}", m.label) and not any(x.kind == "total" and x.value == m.value for x in out):
                m.kind = "net"
    taxed = {m.value for m in out if m.kind == "tax"}
    for m in out:          # "Merchandise total 393.28 / Sales tax 78.66 / Total 471.94"
        if m.kind == "total" and lines and None not in lines and m.value == sum(lines) and any(x.kind == "total" and x.value - m.value in taxed for x in out if x.value > m.value):
            m.kind = "net"
    return out


def _taxes(ps: list[Piece], rows: list[list[Piece]], money: list[Money], items: list[Item], legend: dict, total: int | None) -> tuple[list[Tax], Found | None]:
    """The tax for every name and rate on the paper, and the net amount."""
    out: list[Tax] = []
    places = [(it.page, it.box[1], it.box[3]) for it in items]
    text = "\n".join(p.plain for p in ps)
    usual = next((n for n in ("Sales tax", "HST", "GST", "VAT") if any(tax_name(m.label) == n for m in money)), "") or tax_name(text) or "Tax"
    lines: dict = {}
    for it in items:
        if it.get(AMOUNT_COL) is not None:
            lines.setdefault(it.get(RATE_COL), []).append(it.get(AMOUNT_COL))
    everything = sum(sum(v) for v in lines.values())
    if len(lines) == 1 and None in lines:
        lines = {}

    def put(name, rate, base, tax, inclusive, fine):
        if not any((t.name, t.rate) == (name, rate) for t in out):
            out.append(Tax(name, rate, base, tax, inclusive, fine))
    parts = []
    for r in rows:          # the analysis of the rates often stands beside the totals: a word after an amount begins something new
        cut = [0, *(n for n in range(1, len(r)) if _is_money(r[n - 1]) and re.match(r"[A-Za-z]{3}", r[n].plain) and rate_in(r[n].plain) is None and not L.ONLY_RATE.fullmatch(r[n].plain)), len(r)]
        parts += [r[a:b] for a, b in zip(cut, cut[1:])]
    for r in parts:          # 20% | 1,028.80 | 205.76: a rate with its net amount and its tax, in whatever order
        if any(p == r[0].page and a <= r[0].mid[1] <= b for p, a, b in places):
            continue
        line = " ".join(q.plain for q in r)
        rate = rate_in(line)
        if rate is None and re.fullmatch(r"[A-Z]\d?", r[0].plain) and len(r) > 2:
            rate = legend.get(r[0].plain)
        got = [a for q in r for a in amounts(q) if a.money and isinstance(a.value, int) and not a.small]
        if rate is None or not 2 <= len(got) <= 4 or L.ADJUST["withheld"].search(line) or L.DISCOUNT.search(line):
            continue
        name = tax_name(line) or usual
        if not percent(rate):
            zero, base = next((a for a in got if a.value == 0), None), max(got, key=lambda a: abs(a.value))
            if zero and base.value:
                put(name, rate, Found(base.value, base.part, 1.), Found(0, zero.part, 1.), False, True)
            continue
        ways = [(inclusive, b, t) for inclusive in (False, True) for b, t in permutations(got, 2) if abs(b.value) > abs(t.value) > 0 and fits(b.value, t.value, rate, inclusive)]
        ways.sort(key=lambda w: (w[0], not any(a.value == w[1].value + w[2].value for a in got)))
        if ways:
            inclusive, b, t = ways[0]
            put(name, rate, Found(b.value, b.part, 1.), Found(t.value, t.part, 1.), inclusive, True)
    lone = {rate_in(p.plain) for p in ps if L.IS_TAX.search(p.plain) and not any(q == p.page and a <= p.mid[1] <= b for q, a, b in places)} - {None, 0, "exempt"}          # "Tax rate 8.25%" on a row of its own, "GST 15%" over a column
    for r in rows if len(lone) == 1 and not out else ():
        got = [a for q in r for a in amounts(q) if a.money and isinstance(a.value, int) and not a.small]
        if re.match(r"totals?\b", r[0].plain, re.I) and len(got) == 3 and got[0].value + got[1].value == got[2].value and got[1].value:
            rate = next(iter(lone))
            put(usual, rate, Found(got[0].value, got[0].part, 1.), Found(got[1].value, got[1].part, 1.), False, fits(got[0].value, got[1].value, rate, False))
    nets, whole, taxes, ship = ([m for m in money if m.kind == k] for k in ("net", "total", "tax", "carriage"))
    named = any(m.rate is not None for m in taxes)
    for t in sorted(taxes, key=lambda m: m.rate is None):
        name = tax_name(t.label) or usual
        done = [x for x in out if x.tax]
        if any(x.tax.part is not None and x.tax.part.box == t.part.box for x in done) or any((x.name, x.rate) == (name, t.rate) for x in out) or done and t.rate is None and t.value in (sum(x.tax.value for x in done), *(x.tax.value for x in done)):
            continue
        if t.rate is None and named and any(m.value == t.value for m in taxes if m is not t and m.rate is not None):
            continue
        if not t.value and (not nets or t.rate is None and done):
            continue
        best, within = None, bool(re.search(r"\bincl|\bof which\b|\bcontain|\bwithin\b", t.label, re.I))          # "VAT included in total"
        for rate in dict.fromkeys([t.rate] if t.rate is not None else [*sorted(lone), *(r for r in lines if percent(r))] or [None]):
            bases = [(Found(m.value, m.part, 1.), False, 1.5 * (m.rate == rate and rate is not None) - 2 * (m.rate not in (None, rate)) + .6 * bool(re.search(r"taxable", m.label, re.I))) for m in nets]
            bases += [(Found(m.value, m.part, 1.), True, -1.) for m in whole]
            bases += [(Found(n.value + s.value, None, .5, ["derived"]), False, -.4) for n in nets for s in ship]
            if rate in lines and rate is not None:
                bases += [(Found(sum(lines[rate]), None, .5, ["derived"]), i, -.3 - i) for i in (False, True)]
            elif None in lines and len(lines) > 1:          # the lines at another rate are marked, the others are not
                bases += [(Found(sum(lines[None]), None, .5, ["derived"]), i, -.5 - i) for i in (False, True)]
            if not lines and everything:
                bases += [(Found(everything, None, .5, ["derived"]), i, -.6 - i) for i in (False, True)]
            for b, inclusive, bonus in bases:
                if abs(b.value) < abs(t.value) or b.part is not None and b.part.box == t.part.box:
                    continue
                own = lines.get(rate) or ([i.get(AMOUNT_COL) for i in items if i.get(AMOUNT_COL) is not None] if not lines else [])
                ok = rate is not None and (fits(b.value, t.value, rate, inclusive) or bool(own) and sum(own) == b.value and t.value in by_line(own, rate, inclusive))
                adds = total is not None and not inclusive and b.value + t.value == total
                score = 4 * ok + bonus + 1.2 * adds + .5 * (t.rate is not None) - .8 * inclusive * bool(nets) - 2.5 * (within and not inclusive)
                if best is None or score > best[0]:
                    best = (score, rate, b, inclusive, ok or rate is None)
        if best:
            _, rate, b, inclusive, ok = best
            put(name, rate, b, Found(t.value, t.part, 1.), inclusive and (ok or not nets), ok)
        elif t.value:
            put(name, t.rate, None, Found(t.value, t.part, 1.), False, False)
    if len(out) == 1 and not out[0].fits and out[0].tax and len(lines) > 1 and None not in lines:          # one tax for all, but the lines show several rates: does it fit then?
        each = {r: (sum(v), sum(v) * percent(r) / 100) for r, v in lines.items()}
        shares = {r: int(t.quantize(Decimal(1), ROUND_HALF_UP)) for r, (_, t) in each.items()}
        if abs(sum(shares.values()) - out[0].tax.value) <= 1:
            shares[max(shares, key=lambda r: percent(r))] += out[0].tax.value - sum(shares.values())
            out = [Tax(out[0].name, r, Found(each[r][0], None, .5, ["derived"]), Found(shares[r], None, .5, ["derived"]), False, True) for r in each]
    for m in nets:          # "Zero-rated goods 48.00"
        if m.rate in (0, "exempt") and m.value and not any(t.rate == m.rate for t in out):
            put(usual, m.rate, Found(m.value, m.part, 1.), Found(0, None, .5, ["derived"]), False, True)
    if out:
        for rate in (0, "exempt") if not nets or None in lines else ():          # only the lines say that they are free of tax, and no net amount is printed
            if lines.get(rate) and not any(t.rate == rate for t in out):
                put(usual, rate, Found(sum(lines[rate]), None, .5, ["derived"]), Found(0, None, .5, ["derived"]), any(t.inclusive for t in out), True)
    plain = [m for m in nets if m.rate is None] or nets
    bases, vat = sum(t.base.value for t in out if t.base and not t.inclusive), sum(t.tax.value for t in out if t.tax)
    net = max(plain, key=lambda m: (total is not None and m.value + vat == total, m.value == bases, m.part.box[1]), default=None)
    if net and total is not None and net.value + vat != total and len({m.value for m in nets}) > 1 and sum({m.value for m in nets}) + vat == total:          # taxable and non-taxable, net at 20% and net at 0%
        return sorted(out, key=lambda t: (-percent(t.rate), t.rate != 0)), Found(total - vat, None, .5, ["derived"])
    return sorted(out, key=lambda t: (-percent(t.rate), t.rate != 0)), Found(net.value, net.part, 1.) if net else None


def _total(ps: list[Piece], money: list[Money]) -> list[Found]:
    out: list[Found] = []
    heights = sorted(m.part.box[3] - m.part.box[1] for m in money) or [1.]
    biggest, usual = heights[-1], heights[len(heights) // 2]
    for weight, pattern in L.TOTAL:
        for fit, value, part, label in _near_label(ps, pattern, _money, L.NOT_TOTAL):
            m = next((m for m in money if m.part.box == part.box), None)
            if m is None or m.kind in ("net", "tax", "discount", "carriage", *L.ADJUST) or kind_of(label.plain[:part.start] if part.piece is label else label.plain) in ("net", "tax", *L.ADJUST):
                continue
            out.append(Found(value, part, weight * (.5 + .5 * fit) + 2 * (part.box[3] - part.box[1]) / biggest + part.box[1] / 4000 - 4 * (value <= 0)))
    for m in money:
        if m.kind == "total" and not any(f.part.box == m.part.box for f in out):
            out.append(Found(m.value, m.part, 5 + 2 * (m.part.box[3] - m.part.box[1]) / biggest - 4 * (m.value <= 0)))
        if not m.kind and m.value > 0 and re.search(r"[£€$₹]|[A-Z]{3}", m.part.plain) and (m.part.box[3] - m.part.box[1]) > max(.93 * biggest, 1.25 * usual):          # the largest print, even without a label
            out.append(Found(m.value, m.part, 9.5))
    best: dict = {}
    for f in sorted(out, key=lambda f: -f.score):
        if f.value in best:
            if best[f.value].part.box != f.part.box and "twice" not in best[f.value].proof and (abs(best[f.value].part.box[1] - f.part.box[1]) > 1 or best[f.value].part.piece.page != f.part.piece.page):
                best[f.value].proof.append("twice")
                best[f.value].score += 1
        else:
            best[f.value] = f
    return sorted(best.values(), key=lambda f: -f.score)


# ---------------------------------------------------------------- the names
def clean_name(text: str) -> str:
    text = re.sub(r"^(?:from|to|bill to|invoice to|customer|client|supplier|sold to|ship to|deliver to|remit to|messrs|company|name|payee|account name|seller|vendor|for|credit to)\s*[:-]+\s*|^(?:bill to|invoice to|sold to|ship to|deliver to|remit to|messrs)\s+", "", " ".join(text.split()), flags=re.I)
    text = re.sub(r"\s*[,|·•-]?\s*(?:VAT|GST|ABN|Registered|Reg\.? (?:in|office|no)|Company (?:no|reg|number)|Co\.? ?Reg)\b.*$", "", text)
    return text.strip(" :|·•-,;")


def bare(name) -> str:
    """The same firm, however it is written: Ltd and Limited, & and and, with or without "The", capitals, full stops."""
    t = re.sub(r"&", " and ", re.sub(r"[’'.]", "", str(name or "").lower()))
    for word, short in (("limited", "ltd"), ("incorporated", "inc"), ("corporation", "corp"), ("company", "co"), ("proprietary", "pty"), ("private", "pvt")):
        t = re.sub(rf"\b{word}\b", short, t)
    return re.sub(r"^the ", "", re.sub(r"[^\w]+", " ", t).strip()).replace(" ", "")


def firm_key(name) -> str:
    """The name without Ltd, Inc and so on."""
    return re.sub(r"(?:pty|pte|pvt|ltd|llp|llc|plc|inc|corp|gmbh|andcokg|bv|nv|sas|srl|cic|dac|andco|uk)+$", "", bare(name))


def _blocks(ps: list[Piece]) -> list[list[Piece]]:
    """Lines that stand below each other and begin (or end, or are centred) at the same place: an address, for example."""
    out: list[list[Piece]] = []
    for p in sorted(ps, key=lambda p: (p.page, p.mid[1])):
        for b in reversed(out):
            q = b[-1]
            if q.page != p.page or not 0 < p.mid[1] - q.mid[1] < 2.3 * max(p.height, min(q.height, 1.5 * p.height)):
                continue
            h = max(p.height, q.height)
            if abs(p.box[0] - q.box[0]) < 1.1 * h or abs(p.box[2] - q.box[2]) < .8 * h or abs(p.mid[0] - q.mid[0]) < .7 * h:
                b.append(p)
                break
        else:
            out.append([p])
    return out


def _firm(p: Piece) -> Piece:
    """Only the name, if an address or something else follows on the same line."""
    m = L.COMPANY.search(p.plain)
    if m and len(p.plain) > len(m[0]) + 8:
        return p.cut(*m.span())
    m = re.match(r"([^,·|]{4,}?) ?[,·|] ?(?=.*(?:\d|[a-z]{3}))", p.plain)
    return p.cut(0, m.end(1)) if m and not re.search(L.CORP, p.plain) and (L.ADDRESS.search(p.plain[m.end(1):]) or re.match(r" ?, ?(?:[a-z]|(?:Accounts|Finance|Purchas\w+)\b)", p.plain[m.end(1):])) else p


def _two_lines(block: list[Piece]) -> list[Piece]:
    """"Rillbrook Plumbing Merchants / Ltd": a narrow box breaks the name before its last word."""
    out: list[Piece] = []
    for p in block:
        q = out[-1] if out else None
        if q is not None and re.fullmatch(rf"(?:& |and )?(?:Co\.? |Company |\(\w+\) )*(?:{L.CORP})", p.plain) and not re.search(rf"(?:{L.CORP})$", q.plain) and re.search(r"[A-Za-z]{3}", q.plain) and not re.search(r"\d|:", q.plain):
            chars = [*q.chars, Char(" ", 1., [], .5), *p.chars]
            out[-1] = Piece(q.page, (min(p.box[0], q.box[0]), q.box[1], max(p.box[2], q.box[2]), p.box[3]), [Char(c.text, c.sure, c.other, (n + .5) / len(chars)) for n, c in enumerate(chars)], q.source)
        else:
            out.append(p)
    return out


def _first_name(block: list[Piece]) -> Piece | None:
    """The line of an address that names the firm: with Ltd or Inc in it, otherwise the first one that is no department and no street."""
    block = [_firm(p) for p in _two_lines(block)]
    lines = [p for p in block if not L.NO_NAME.search(p.plain) and not L.PHONE.search(p.plain) and not (L.ADDRESS.search(p.plain) and not re.search(L.CORP, p.plain)) and re.search(r"[A-Za-z]{2}", p.plain) and not dates(p) and not _is_money(p)][:3]
    return next((p for p in lines if re.search(L.CORP, p.plain)), None) or (lines[0] if lines else None)


def _recipient(ps: list[Piece], blocks: list[list[Piece]], kind: str) -> list[Found]:
    out = []
    labels = [(L.SUPPLIER, 5.)] if kind == "order" else [(L.SHIP_TO, 5. if kind == "delivery" else 2.), (L.TO, 4.5)]
    for p in ps:
        for pattern, weight in labels:
            m = pattern.match(p.plain)
            if not m or sum(_head_kind(q.plain) in (QTY_COL, PRICE_COL, AMOUNT_COL) for q in _row_right(p, ps)) > 1:          # "Delivered to | Pallets | Rate | Charge" is the head of a table
                continue
            rest = p.plain[m.end():].strip(" :-")
            block = next((b for b in blocks if p in b), [p])
            below = block[block.index(p) + 1:]
            beside = next(iter(_row_right(p, ps, 14 * p.height)), None) if len(rest) < 3 else None
            if beside and (L.TO.match(beside.plain) or L.SHIP_TO.match(beside.plain) or L.NO_FIRM.search(beside.plain) or re.search(r"\d{3}|:$|^(?:date|no|number)\b", _firm(beside).plain, re.I)):
                beside = None
            if beside:          # "Customer | Harrowmere Academy, Finance Office"
                below = next((b[b.index(beside):] for b in blocks if beside in b), [beside])
            if not below:          # the address stands a little further down, or to the right
                under = [q for q in ps if q.page == p.page and 0 < q.mid[1] - p.mid[1] < 3.4 * p.height and abs(q.box[0] - p.box[0]) < 3 * p.height]
                first = min(under, key=lambda q: q.mid[1]) if under else next(iter(_row_right(p, ps, 14 * p.height)), None)
                below = next((b[b.index(first):] for b in blocks if first in b), []) if first else []
            if len(rest) > 2 and re.search(r"[A-Za-z]{3}", rest) and not re.match(r"address|details|name\b", rest, re.I):
                lead = p.cut(len(p.plain) - len(p.plain[m.end():].lstrip(" :-")), len(p.plain))
                name = _firm(lead) if re.search(L.CORP, rest) or not below else _first_name([lead, *below[:2]])
            else:
                name = _first_name(below[:5])
            if name is not None and not L.NO_FIRM.search(name.plain) and len(name.plain) < 60 and (re.search(L.CORP, name.plain) or not re.search(r"\d{3}", name.plain)):
                out.append(Found(clean_name(name.text), name.part(0, len(name.plain)), weight + .8 * bool(re.search(L.CORP, name.plain)) + .3 * any(L.POSTAL.search(q.plain) for q in below) - .5 * p.page))
            break
    return sorted(out, key=lambda f: -f.score)


def _by_address(blocks: list[list[Piece]], issuer: Found | None) -> list[Found]:
    """No label: a letter carries the address of the customer as a block of its own."""
    out = []
    for b in blocks:
        while b and issuer and firm_key(_firm(b[0]).plain) == firm_key(issuer.value):          # the small line with the sender above the window of the envelope
            b = b[1:]
        last = max((n for n, q in enumerate(b) if L.PHONE.search(q.plain)), default=-1)
        b = b[last + 1:] if len(b) - last > 3 else b          # the letterhead stands right above the address
        name = _first_name(b[:4])
        if not b or b[0].page or name is None or len(b) < 3 or not any(L.POSTAL.search(q.plain) or any(re.fullmatch(c.words, q.plain, re.I) for c in COUNTRIES.values()) for q in b) or any(L.PHONE.search(q.plain) for q in b) or L.NO_FIRM.search(name.plain) or re.search(r"\d{3}|:", name.plain) or L.PO.match(name.plain):
            continue
        out.append(Found(clean_name(name.text), name.part(0, len(name.plain)), 2.4 + .8 * bool(re.search(L.CORP, name.plain)) - b[0].box[1] / 4000))
    return sorted(out, key=lambda f: -f.score)


def _both(find, blocks: list[list[Piece]]) -> tuple[list[Found], list[Found]]:
    """(senders, recipients) of a letter that says neither "from" nor "to". One of the two addresses belongs to the sender: that is the one with its telephone
    number, tax number, web address or bank account, and what is left when this one is taken away has to be a sender of its own."""
    best = (find(None), [])
    best = (best[0], _by_address(blocks, best[0][0] if best[0] else None))
    strength = lambda pair: (pair[0][0].score if pair[0] else -9) + (1.5 if pair[1] else 0)          # noqa: E731
    for to in _by_address(blocks, None):
        pair = (find(to), [to])
        if pair[0] and pair[0][0].part and to.part and strength(pair) > strength(best) - 2.6 and "owner" in pair[0][0].proof and "owner" not in next((f.proof for f in best[0] if firm_key(f.value) == firm_key(to.value)), []):
            best = pair
            break
    return best


def _joined(first: list[Piece]) -> list[Piece]:
    """A letterhead in two lines: "Pellworth / Catering Wholesale", "D. Ockley / Plumbing & Heating"."""
    out = []
    for p in first:
        if re.search(L.CORP, p.plain) or any(label.match(p.plain) for label in (L.TO, L.SHIP_TO, L.SUPPLIER, L.FROM)) or not re.fullmatch(r"[A-Za-z][\w&'’. -]{1,30}", p.plain) or L.NO_FIRM.search(p.plain) or L.NO_NAME.match(p.plain):
            continue
        q = next((q for q in first if 0 < q.mid[1] - p.mid[1] < 1.7 * max(p.height, q.height) and abs(q.box[0] - p.box[0]) < .5 * p.height and q is not p), None)
        if q is None or not re.fullmatch(r"[A-Za-z][\w&'’. -]{1,34}", q.plain) or L.NO_FIRM.search(q.plain) or L.ADDRESS.search(q.plain):
            continue
        titled = all(w[0].isupper() or w in ("and", "of", "the") for w in re.findall(r"[A-Za-z]+", q.plain))
        if abs(p.height - q.height) < .15 * p.height and p.height > 1.5 * sorted(x.height for x in first)[len(first) // 2] or L.TRADE.search(q.plain) and titled and not L.TRADE.search(p.plain):
            last = next((x for x in first if 0 < x.mid[1] - q.mid[1] < 1.7 * max(x.height, q.height) and abs(x.box[0] - q.box[0]) < .5 * q.height and re.fullmatch(L.CORP, x.plain)), None)          # "Steadybeat & / Sling Training / Ltd"
            box = (min(p.box[0], q.box[0]), p.box[1], max(p.box[2], q.box[2]), (last or q).box[3])
            chars = [*p.chars, Char(" ", 1., [], .5), *q.chars, *([Char(" ", 1., [], .5), *last.chars] if last else [])]
            out.append(Piece(p.page, box, [Char(c.text, c.sure, c.other, (n + .5) / len(chars)) for n, c in enumerate(chars)], p.source))
    return out


def _issuer(ps: list[Piece], recipient: Found | None, regs: list[Found], bank: dict, items: list[Item], kind: str) -> list[Found]:
    """The sender prints its name in large letters at the top, but also beside the bank account, in its web address and in the small print."""
    first = [p for p in ps if p.page == 0]
    if not first:
        return []
    height, big = max(p.box[3] for p in first), max(p.height for p in first)
    usual = sorted(p.height for p in first)[len(first) // 2]
    sites = {re.sub(r"[^a-z]", "", x.lower()) for p in ps for x in re.findall(r"(?:@|www\.)([\w-]+)\.", p.plain, re.I)}
    said = [firm_key(m[0]) for p in ps for m in L.COMPANY.finditer(p.plain) if L.OWN_NAME.search(p.plain)]
    behind = {firm_key(m[0]) for p in ps if "trading name of" in p.plain for m in L.COMPANY.finditer(p.plain[p.plain.find("trading name of") + 16:])}          # the firm behind the name over the door
    holder = firm_key(bank["holder"].value) if "holder" in bank else ""
    strong = {id(r.part.piece) for r in regs if r.part}
    small = [(q, firm_key(q.plain)) for q in ps if (id(q) in strong or L.OWN_NAME.search(q.plain)) and len(q.plain) > 24]          # "Kestrel Signs, registered in England no. ..., VAT no. ..."
    joined = _joined(first)
    out = []
    for p in [*joined, *ps]:
        if p.page and out or not p.page and any(it.page == 0 and it.box[1] <= p.mid[1] <= it.box[3] for it in items):
            continue
        name = p.plain
        found = L.COMPANY.search(name)
        label = (L.FROM_ORDER if kind == "order" else L.FROM).match(name)
        start, end = (label.end() if label else 0), len(name)
        if found and (len(name) > len(found[0]) + 8 or L.PHONE.search(name) or L.ADDRESS.search(name)):
            start, end = found.span()
        elif not found:
            end = len(_firm(p).plain) if len(_firm(p).plain) > start else end
        name = name[start:end].strip()
        if any(pattern.fullmatch(name) for _, pattern in L.COLUMNS) or re.search(r":\s*\d", name) or len(name) < 3 or len(name) > 52 or not re.search(r"[A-Za-z]{3}|^[A-Z&]{2,}", name) or (L.NO_FIRM.search(name) or L.PHONE.search(name) or L.ADDRESS.search(name)) and not found or dates(p) or re.search(r"\d{4,}", name) or (L.SUPPLIER if kind == "order" else L.TO).match(p.plain) and not label:
            continue
        key = firm_key(clean_name(name))
        if not key or recipient and (key == firm_key(recipient.value) or recipient.part and p.box == recipient.part.piece.box):
            continue
        beside, owner = 0., False
        for q in first:
            if q is p or q.page != p.page:
                continue
            dy, over = (q.mid[1] - p.mid[1]) / max(p.height, q.height), min(q.box[2], p.box[2]) - max(q.box[0], p.box[0])
            if -2 < dy < 9 and over > -2 * p.height and (id(q) in strong or L.PHONE.search(q.plain) or L.POSTAL.search(q.plain)):
                near_ = id(q) in strong or bool(L.PHONE.search(q.plain))
                owner |= near_
                beside = max(beside, (1.8 if near_ else 1.2) - .1 * abs(dy))
        corp, trade, size = bool(re.search(L.CORP, name)), bool(L.TRADE.search(name)), min(1., p.height / big)
        site = max((min(len(s), len(key)) / max(len(s), len(key)) for s in sites if len(s) > 3 and (s.startswith(key[:12]) or key.startswith(s))), default=0) if len(key) > 3 else 0
        proof = (3 * site if site > .5 else 0) + 2.5 * bool(holder and len(key) > 3 and (holder.startswith(key) or key.startswith(holder))) + 2 * (key in said or len(key) > 5 and any(key in x for q, x in small if q is not p)) + 8 * (key in behind)
        big_print = p.height > 1.25 * usual and p.mid[1] < .45 * height
        second = not corp and not big_print and any(0 < p.mid[1] - q.mid[1] < 1.9 * p.height and abs(q.box[0] - p.box[0]) < .6 * p.height and re.search(r"[A-Za-z]{3}", q.plain) and not (L.NO_FIRM.search(q.plain) or L.TO.match(q.plain) or L.PHONE.search(q.plain)) for q in first)          # the line below a name is a street or a town
        if not (corp or trade or beside > .8 or proof or big_print or label):
            continue
        score = 2.2 * corp + .9 * trade + beside + 1.6 * size * big_print + proof + 1.2 * (1 - p.mid[1] / height) + 3 * bool(label) + .8 * any(p is j for j in joined) - 2 * bool(re.search(r":$|^(?:mr|mrs|ms|miss|dr)\b", name, re.I)) - 1.3 * second + .6 * (kind == "receipt" and p is first[0])
        out.append(Found(clean_name(p.part(start, end).text), p.part(start, end), score, [*(["twice"] if proof >= 2 else []), *(["owner"] if proof or owner else [])]))
    best: dict = {}
    for f in sorted(out, key=lambda f: -f.score):
        k = firm_key(f.value)
        same = next((x for x in best if x == k or len(min(x, k, key=len)) > 4 and (x.startswith(k) or k.startswith(x))), None)
        if same is None:
            best[k] = f
            continue
        old = best[same]
        old.score += .5
        full = bool(re.search(L.CORP, str(f.value)))
        if full and not re.search(L.CORP, str(old.value)) or bare(f.value) == bare(old.value) and not re.search("[a-z]", str(old.value)[1:]) and re.search("[a-z]", str(f.value)[1:]) or str(old.value).islower():          # the full name stands in the small print
            old.value = f.value
    return sorted(best.values(), key=lambda f: -f.score)


# ---------------------------------------------------------------- tax numbers
_FORMS = [(r"\d{2}[A-Z]{5}\d{4}[A-Z][A-Z\d]Z[A-Z\d]", "IN"), (r"\d{9}RT\d{4}", "CA"), (r"M[A-Z\d]\d{7}[A-Z\d]|\d{8,9}[A-Z]|[TSR]\d{2}[A-Z]{2}\d{4}[A-Z]", "SG")]


def _tax_number(text: str, word: str) -> tuple[str, str | None] | None:
    """What stands behind "VAT No" or begins with the letters of a country -> the number without spaces, and its country."""
    t = countries.tidy(text)
    if not 7 <= len(t) <= 17 or sum(c.isdigit() for c in t) < 5 or not re.fullmatch(r"[A-Z\d*+]+", t):
        return None
    code = countries.split(t)[0]
    if code is None and re.match(r"G[B8]|6B", t) and countries.split("GB" + t[2:].translate(DIGIT))[0]:
        t, code = "GB" + t[2:].translate(DIGIT), "GB"
    if code or not word:
        return (t, code) if code else None
    code, digits = next((c for form, c in _FORMS if re.fullmatch(form, t)), None), t.translate(DIGIT)
    if code:
        return t, code
    if re.search(r"A\.?B\.?N", word, re.I):
        return (digits, "AU") if re.fullmatch(r"\d{11}", digits) else None
    if re.search(r"V\.?A\.?T", word, re.I) and re.fullmatch(r"\d{9}(?:\d{3})?", digits):
        return digits, "GB"
    if re.search(r"GST|IRD|HST|BN|business", word, re.I) and re.fullmatch(r"\d{8,9}", digits):
        return digits, "NZ" if countries.judge_number(digits, "NZ") == "right" and re.search(r"GST|IRD", word, re.I) else None
    return (t, None) if re.fullmatch(r"[A-Z]{0,3}\d{7,14}[A-Z\d]{0,3}", t) else None


def _tax_numbers(ps: list[Piece]) -> list[Found]:
    """others[0].value: the country that the form of the number or the word beside it shows."""
    out: list[Found] = []

    def read(p: Piece, start: int, word: str) -> bool:
        tail = p.plain[start:]
        lead = len(tail) - len(tail.lstrip(" :.#-)/"))
        words_ = [m.span() for m in re.finditer(r"[^\s,;|()]+", tail[lead:])][:8]
        spans = [(a, b) for a, _ in words_[:3] for _, b in reversed(words_) if b > a]          # "GB 999 1234 43 Company no" gets shorter until it is a number
        tries = [(got, a, b) for a, b in spans if "(" not in tail[lead + a:lead + b] and (got := _tax_number(tail[lead + a:lead + b].strip(" .:-"), word))]
        best = next((x for x in tries if x[0][1]), None) or next(iter(tries), None)
        if best:
            got, a, b = best
            out.append(Found(got[0], p.part(start + lead + a, start + lead + b), 1. + bool(got[1]), [], None, [Found(got[1])]))
        return bool(best)
    for p in ps:
        if any([read(p, m.end(), m[0]) for m in L.TAX_NO.finditer(p.plain)]):
            continue
        word = next((q.plain for q in [*_row_left(p, ps)[:1], *_above(p, ps, 2.2)[:1]] if L.TAX_NO.search(q.plain) and not re.search(r"\d{5}", q.plain) and not _is_money(q)), "")
        if word and re.match(r"[A-Z]{0,2} ?\d|[A-Z]{2}[A-Z\d ]", p.plain) and not _is_money(p) and not dates(p) and read(p, 0, word):
            continue
        if True:
            any(read(p, m.start(), "") for m in re.finditer(r"(?<!IBAN )(?<!IBAN: )(?<!BIC )(?<!BIC: )(?<![A-Z\d])(?:GB|XI|ATU|BE|DE|DK|ES|FI|FR|IE|IT|LU|NL|PL|PT|SE|SK|SI|CZ|HU|EL)(?= ?[A-Z\d]{1,3}[ .]?\d)", p.plain))
    theirs = [f for f in out if re.search(r"\byour|customer|client|buyer", f.part.piece.plain[:f.part.start], re.I)]
    return [f for f in out if f not in theirs] or theirs


# ---------------------------------------------------------------- the bank account
_SORT = re.compile(r"(?<!\d)(\d{2}) ?[-. ] ?(\d{2}) ?[-. ] ?(\d{2})(?![\d-])|(?<!\d)(\d{2})(\d{2})(\d{2})(?!\d)")
_IBAN = re.compile(r"(?<![A-Z\d])([A-Z]{2}[\dOIl]{2}(?: ?[A-Z\d]{4}){2,7}(?: ?[A-Z\d]{1,4})?)(?![A-Z\d])")


_PAIR = re.compile(r"(?<![\dA-Z.,-])(?<![\d] )(\d{2} ?[-. ]? ?\d{2} ?[-. ]? ?\d{2})\W{1,4}(\d{4} ?\d{4})(?! ?[\d-])")
_AT_BANK = re.compile(r"\bBACS\b|\bbank|\btransfer|\bremit|\bpay(?:ment|able)?\b|building society", re.I)


def _pairs(ps: list[Piece]) -> list[tuple[Part, Part]]:
    """"Fell & Dale Bank 00-12-34 / 12345678": six figures and eight figures without a word before them, but beside the name of a bank."""
    out = []
    for p in ps:
        row = [*_above(p, ps, 1.9, .3)[:1], *_row_left(p, ps)[:2], p]
        if not any(_AT_BANK.search(q.plain) or L.BANK_NAME.search(q.plain) for q in row):
            continue
        out += [(p.part(*m.span(1)), p.part(*m.span(2))) for m in _PAIR.finditer(p.plain) if not any(x.start() < m.end() and m.start() < x.end() for x in _IBAN.finditer(p.plain))]
        q = next(iter([*_row_right(p, ps, 12 * p.height)[:1], *_below(p, ps, 1.9)[:1]]), None)
        if q and re.fullmatch(r"\d{2} ?[-. ]? ?\d{2} ?[-. ]? ?\d{2}", p.plain) and re.fullmatch(r"\d{4} ?\d{4}", q.plain):
            out.append((p.part(0, len(p.plain)), q.part(0, len(q.plain))))
    return out


def _bank(ps: list[Piece]) -> dict[str, Found]:
    def reader(pattern):
        return lambda p: [(re.sub(r"[ -]", "", m[1]), p.part(*m.span(1))) for m in re.finditer(pattern, p.plain)]

    def sort(p):
        return [(f"{m[1] or m[4]}-{m[2] or m[5]}-{m[3] or m[6]}", p.part(*m.span())) for m in _SORT.finditer(p.plain)]

    def iban(p):
        got = [(countries.tidy(m[1]), p.part(*m.span(1))) for m in _IBAN.finditer(p.plain)]
        head = re.search(r"IBAN[ :]*([A-Z]{2}\d{2}[A-Z\d ]*)$", p.plain)
        if head and not any(countries.good_iban(v) for v, _ in got):          # the rest stands on the next line
            follow = next((q.plain for q in ps if q.page == p.page and .4 * p.height < q.mid[1] - p.mid[1] < 2 * p.height and abs(q.box[0] - p.box[0]) < 2 * p.height), "")
            rest = re.match(r"(?:[A-Z\d]{1,4} ?)+", follow)
            whole = countries.tidy(head[1] + rest[0]) if rest else ""
            got = [(whole[:n], p.part(*head.span(1))) for n in range(34, 14, -1) if len(whole) >= n and countries.good_iban(whole[:n])][:1] or got
        return got

    def account_name(p):
        m = re.match(r"[ :.-]*([A-ZÀ-Ý&][^:;,]*?)(?=$|[,;.] |, | [Ss]ort\b| [Aa]ccount\b| [Aa]/[Cc]\b| at\b| BSB| \d)", p.plain)
        return [(clean_name(p.part(*m.span(1)).text), p.part(*m.span(1)))] if m and re.search(r"[A-Za-z]{3}", m[1]) and not re.match(r"sort|bank|account|number|bacs|payment|iban|bsb", m[1], re.I) else []
    out: dict[str, Found] = {}
    for key, label, read in (("iban", L.IBAN, iban), ("sort_code", L.SORT, sort), ("bsb", L.BSB, reader(r"(?<!\d)(\d{3} ?-? ?\d{3})(?!\d)")), ("routing", L.ROUTING, reader(r"(?<!\d)(\d{9})(?!\d)")), ("bic", L.BIC, reader(r"(?<![A-Z\d])([A-Z]{4}[A-Z]{2}[A-Z\d]{2}(?:[A-Z\d]{3})?)(?![A-Z\d])"))):
        for fit, v, part, _ in _near_label(ps, label, read)[:1]:
            out[key] = Found(v, part, fit)
    if "iban" not in out:
        for v, part in (x for p in ps for x in iban(p)):
            if countries.good_iban(v):
                out.setdefault("iban", Found(v, part, .8))
    if not out:          # "Fell & Dale Bank 00-12-34 / 12345678"
        for code, number_ in _pairs(ps)[:1]:
            n = re.sub(r"\D", "", code.plain)
            out["sort_code"], out["number"] = Found(f"{n[:2]}-{n[2:4]}-{n[4:]}", code, .7), Found(re.sub(r"\D", "", number_.plain), number_, .7)
    if not out:
        for p in ps:
            row = " ".join(q.plain for q in [*_above(p, ps, 1.8, .4)[:1], *_row_left(p, ps)[:2], p, *_row_right(p, ps)[:2], *_below(p, ps, 1.8)[:1]])
            for v, part in sort(p):
                if "-" in part.plain and (re.search(r"(?<![\d-])\d{8}(?![\d-])", row) or L.BANK_NAME.search(row)):
                    out.setdefault("sort_code", Found(v, part, .6))
    digits = reader(r"(?<![\d-])(\d[\d -]{4,17}\d)(?![\d-])")
    if not out:          # New Zealand: bank, branch, account and suffix in one
        for v, part in (x for p in ps for x in reader(r"(?<![\d-])(\d{2}[- ]\d{4}[- ]\d{7}[- ]\d{2,3})(?![\d-])")(p)):
            out.setdefault("number", Found(v, part, .8))
    if not out:          # only an account number, but the name of a bank or the number of a branch beside it
        for fit, v, part, _ in _near_label(ps, L.ACCOUNT, digits):
            if any(L.BANK_NAME.search(q.plain) or re.search(r"\btransit\b|\binstitution\b|\bIFSC\b", q.plain, re.I) for q in ps if q.page == part.piece.page and abs(q.mid[1] - part.piece.mid[1]) < 5 * part.piece.height):
                out.setdefault("number", Found(v, part, fit))
    if not out:
        return {}
    at = next(iter(out.values())).part.piece
    around = sorted((p for p in ps if p.page == at.page and abs(p.mid[1] - at.mid[1]) < 9 * at.height), key=lambda p: abs(p.mid[1] - at.mid[1]))
    taken = {f.part.box for f in out.values()}
    if "number" not in out:
        got = [(fit, v, part) for fit, v, part, _ in _near_label(around, L.ACCOUNT, digits) if part.box not in taken and 5 <= len(v) <= 17]
        if not got and "sort_code" in out:
            got = [(.5, v, part) for p in around for v, part in reader(r"(?<![\d-])(\d{4} ?\d{4})(?![\d-])")(p) if part.box not in taken]
        if got:
            out["number"] = Found(got[0][1], got[0][2], got[0][0])
    for p in around:
        for m in L.BANK_NAME.finditer(p.plain):
            lead = re.match(r"(?:(?:Pay|Our|Bank|Payment|Please|By|To|BACS|ACH|Wire|Transfer|Details|With|At|Via|And)\b[: ]+)+(?=[A-Z])", m[1])
            a, b = m.start(1) + (lead.end() if lead else 0), m.end(1)
            if not re.fullmatch(r"(?:Our |The )?Bank(?: \w+)?|Bank (?:Details|Transfer|Name|Account|Charges|Address)", p.plain[a:b], re.I):
                out.setdefault("bank", Found(p.part(a, b).text, p.part(a, b), 1.))
    for p in around:
        for m in L.HOLDER.finditer(p.plain):
            if len(p.plain[m.end():].strip(" :.-")) > 2:
                got = account_name(p.cut(len(p.plain) - len(p.plain[m.end():].lstrip(" :.-")), len(p.plain)))
            else:
                got = next((account_name(q) for q in [*_row_right(p, ps)[:1], *_below(p, ps)[:1]] if account_name(q)), [])
            if got and "holder" not in out and not re.search(r"^(?:us|our|the|be|this|any)\b", got[0][0], re.I) and not L.BANK_NAME.fullmatch(got[0][0]):
                out["holder"] = Found(got[0][0], got[0][1], 1.)
    return out


def account_key(iban: str, code: str, number: str) -> str:
    """One way to write an account, so that two documents can be compared: "001862|20417735", or the IBAN, or both with a + between them."""
    iban, code, number = (countries.tidy(x) for x in (iban, code, number))
    if iban[:2] in ("GB", "IE") and len(iban) == 22:          # these hold the sort code and the account number
        iban = f"{iban[8:14]}|{iban[14:].lstrip('0')}"
    if not code and re.fullmatch(r"\d{15,16}", number):          # New Zealand: the suffix is written with two or three digits
        number = number[:13] + number[13:].lstrip("0")
    short = f"{code}|{number.lstrip('0')}" if number else ""          # 0417735 and 00417735 are the same number
    return "+".join(dict.fromkeys(x for x in (iban, short) if x))


def _accounts(ps: list[Piece]) -> list[str]:
    """All accounts of the paper. A letter that says "our old account ... is closed, please pay to ..." names two, and the wrong one may be read first."""
    def sure(p, a, b):
        return min((c.sure for c in p.part(a, b).chars if c.text.isalnum()), default=0) > .9
    out = [account_key(m[1], "", "") for p in ps for m in _IBAN.finditer(p.plain) if countries.good_iban(countries.tidy(m[1])) and sure(p, *m.span(1))]
    codes = []
    for label, pattern in ((L.SORT, r"\d{2} ?[-. ]? ?\d{2} ?[-. ]? ?\d{2}"), (L.BSB, r"\d{3} ?-? ?\d{3}"), (L.ROUTING, r"\d{9}")):
        read = lambda p, x=re.compile(rf"(?<![\d-]){pattern}(?![\d-])"): [(m[0], p.part(*m.span())) for m in x.finditer(p.plain)]          # noqa: E731
        codes += [(v, part) for _, v, part, _ in _near_label(ps, label, read)]
    out += [account_key("", a.plain, b.plain) for a, b in _pairs(ps) if sure(a.piece, a.start, a.end) and sure(b.piece, b.start, b.end)]
    seen = set()
    for code, part in codes:
        p = part.piece
        if (id(p), part.start) in seen or not sure(p, part.start, part.end):
            continue
        seen.add((id(p), part.start))
        numbers = []
        for q in ps:
            dy = (q.mid[1] - p.mid[1]) / p.height
            if q.page != p.page or not -2.2 < dy < 3.2:
                continue
            for m in re.finditer(r"(?<![\d-])\d[\d -]{4,15}\d(?![\d-])", q.plain):
                n = re.sub(r"\D", "", m[0])
                if q is p and m.start() < part.end and m.end() > part.start or not 6 <= len(n) <= 17 or not (len(n) == 8 or L.ACCOUNT.search(q.plain[:m.start()]) or any(L.ACCOUNT.search(x.plain) for x in [*_row_left(q, ps)[:1], *_above(q, ps, 1.8, .3)[:1]])) or len(n) > 8 and not L.ACCOUNT.search(q.plain[:m.start()]) and (L.PHONE.search(q.plain) or L.TAX_NO.search(q.plain)):
                    continue
                far = (0 if q is p and m.start() > part.end else 1 + abs(dy) + .5 * (dy < -.5), abs(q.box[0] - p.box[0]))
                numbers.append((far, n, sure(q, *m.span())))
        if numbers and min(numbers)[2]:
            out.append(account_key("", code, min(numbers)[1]))
    return list(dict.fromkeys(out))


# ---------------------------------------------------------------- where does it come from, and in which money?
def _country(own: list[Piece], regs: list[Found], bank: dict[str, Found], money: str) -> Found | None:
    """Every sign speaks for a country: its tax number, its name or postcode in the address of the sender, its phone prefix, its kind of bank number.
    ``own``: everything but the address of the customer."""
    votes: dict[str, float] = {}
    where: dict[str, Part] = {}

    def vote(code, n, part=None):
        if code:
            votes[code] = votes.get(code, 0) + n
            if part is not None:
                where.setdefault(code, part)
    for r in regs[:1]:
        code = r.others[0].value
        vote(code, {"right": 4, "form": 3}.get(countries.judge_number(r.value, code), 2.4), r.part)
    for code, c in COUNTRIES.items():
        for p in own:
            m = re.search(c.words, p.plain)
            if m:
                vote(code, 3, p.part(*m.span()))
                break
        if c.phone and any(re.search(rf"\+{c.phone}[ (.-]?\d|\b00{c.phone}[ (.-]\d", p.plain) for p in own):
            vote(code, 2)
    text, iban = "\n".join(p.plain for p in own), str(bank["iban"].value)[:2] if "iban" in bank else ""
    for code, n, sign in ((iban if iban in COUNTRIES else "", 1.5, iban), ("US", 2, "routing" in bank), ("AU", 2, "bsb" in bank), ("GB", 1.5, "sort_code" in bank and money != "EUR"), ("US", 1.5, re.search(r"\bsales tax\b", text, re.I)),
                          ("CA", 2, re.search(r"\b[HPQ]ST\b", text)), ("IN", 3, re.search(r"\b[CSI]GST\b", text)), (next((code for code, c in COUNTRIES.items() if c.currency == money and money not in ("EUR", "USD", "")), ""), 1.5, money)):
        if sign:
            vote(code, n)
    best = sorted(votes.items(), key=lambda v: -v[1])
    if best and best[0][1] >= 2 and (len(best) == 1 or best[0][1] - best[1][1] >= 1):
        return Found(best[0][0], where.get(best[0][0]), best[0][1], ["sign"])
    return None


def _currency(ps: list[Piece], country: str | None) -> Found | None:
    """The sign beside the amounts, or a sentence such as "All amounts in AUD". A bare $ is only known when the country is."""
    votes: dict[str, int] = {}
    where: dict[str, Part] = {}
    codes = "|".join(countries.CURRENCIES)
    for p in ps:
        for a in amounts(p):
            if a.currency:
                votes[a.currency] = votes.get(a.currency, 0) + 1
                where.setdefault(a.currency, a.part)
        sign = re.search(r"[£€₹]|\b(?:US|A|AU|C|CA|NZ|S|HK)?\$", p.plain) if not re.search(r"\d", p.plain) else None          # "Price £"
        if sign:
            code = {"£": "GBP", "€": "EUR", "₹": "INR", "US$": "USD", "A$": "AUD", "AU$": "AUD", "C$": "CAD", "CA$": "CAD", "NZ$": "NZD", "S$": "SGD", "HK$": "HKD"}.get(sign[0], "$")
            votes[code] = votes.get(code, 0) + 1
            where.setdefault(code, p.part(*sign.span()))
        for m in re.finditer(rf"\b({codes})\b", p.plain):
            if len(p.plain) < 6 or re.search(r"currency|amount|price|total|figures|payable|due|value|paid", p.plain, re.I):
                votes[m[1]] = votes.get(m[1], 0) + 2
                where.setdefault(m[1], p.part(*m.span()))
    if not votes and not any(_is_money(p) for p in ps):
        return None
    dollars = votes.pop("$", 0)
    named = sorted(votes, key=lambda k: -votes[k])
    if dollars and not any(k in DOLLARS for k in named) and (not named or votes[named[0]] < dollars):
        if country and COUNTRIES[country].currency in DOLLARS:
            return Found(COUNTRIES[country].currency, where["$"], 1., ["country"])
        return Found(None, where["$"], 0., [], None, [Found(c) for c in DOLLARS], "which_dollar")
    if named:
        return Found(next((k for k in named if k in DOLLARS), named[0]) if dollars else named[0], where[named[0]], 2.)
    return Found(COUNTRIES[country].currency, None, .5, ["country"]) if country else None


# ---------------------------------------------------------------- dates and numbers of papers
def _put_dates(put, free: list[Piece], ps: list[Piece], form: str, pages: list[Page], country: str | None) -> None:
    """A date such as 03/04/2026 needs an order: from another date on the paper, otherwise from the country of the sender. If neither helps, a person decides."""
    order = date_order(ps) or (COUNTRIES[country].order if country else "")
    terms, terms_part = None, None
    for p in ps:
        m = L.TERMS.search(p.plain)
        if m and terms is None and not L.NOT_TERMS.search(p.plain) and L.IS_TERMS.search(p.plain + " ".join(q.plain for q in _row_left(p, ps)[:1] + _above(p, ps, 2.2)[:1])):
            n = m[1] or m[2]
            terms, terms_part = int(n) if n.isdigit() else L.DAYS[re.sub(r"[- ]+", " ", n.lower())], p.part(*m.span())

    def read(near_=None):
        return lambda p: [(d, d.part) for d in dates(p, order, near_)]

    def collect():
        due_ = [(fit, d) for fit, d, _, _ in _near_label(free, L.DUE, read(), L.DUE_BAD)]
        supplied = [(fit, d) for fit, d, _, label in _near_label(free, L.SUPPLIED, read()) if not re.search(r"(?:invoice|issue|bill)[ \w]*(?:date|/|&)|\bdate ?(?:/|&|and)", label.plain, re.I)]
        taken, height = {d.part.box for _, d in supplied + due_}, max(1, pages[0].image.height)
        out = [(weight + fit, d) for weight, pattern in ((3, L.DATE_GOOD.get(form, L.DATE_GOOD["invoice"])), (2, L.DATE_ANY)) for fit, d, part, _ in _near_label(free, pattern, read(), L.DATE_BAD if weight == 2 else None) if weight == 3 or part.box not in taken]
        for p in free:
            for d in dates(p, order):
                left = _row_left(p, ps)[:1]
                around = p.plain[max(0, d.part.start - 22):d.part.start] + p.plain[d.part.end:d.part.end + 3] + (left[0].plain if left and d.part.start < 4 and len(left[0].plain) < 24 else "")
                if d.part.box not in taken and not L.DATE_BAD.search(around):
                    out.append((1.5 - p.page - d.part.box[1] / height, d))
        return sorted(out or [(1 + fit, d) for fit, d in supplied], key=lambda w: -w[0]), due_
    when, due = collect()
    if terms is not None and when and due and when[0][1].other and due[0][1].other:          # "Net 30" and two dates: only one order makes thirty days
        a, b = when[0][1], due[0][1]
        fit = [o for o, x, y in (("dmy", a.value, b.value), ("mdy", a.other, b.other)) if (y - x).days == terms]
        if len(fit) == 1:
            order = fit[0]
            when, due = collect()

    def found(score: float, d: Day) -> Found:
        if d.other is None:
            return Found(d.value.isoformat(), d.part, score)
        return Found(None, d.part, score, [], None, [Found(x.isoformat(), d.part) for x in (d.value, d.other)], "day_or_month")
    unique: dict = {}
    for score, d in when:
        unique.setdefault(d.value, found(score, d))
    best = list(unique.values())
    put("date", best[:1] if best and best[0].doubt else [f for f in best if not f.doubt])
    if form not in ("invoice", "proforma", "statement"):
        return
    day = when[0][1] if when and not when[0][1].other else None
    if not due and day:
        due = [(fit, d) for fit, d, _, _ in _near_label(free, L.DUE, read(day.value), L.DUE_BAD)]
    if due:
        put("due", [found(*due[0])])
    elif day and form != "statement" and (late := _next_month(ps, day.value)):
        put("due", [Found(late[0].isoformat(), late[1], .8, ["derived"])])
    elif terms is not None and day and form != "statement":          # "30 days net", "Payment within 14 days of the date of this invoice"
        put("due", [Found((day.value + timedelta(days=terms)).isoformat(), terms_part, .8, ["derived"])])


def _next_month(ps: list[Piece], day: date) -> tuple[date, Part] | None:
    """"By the 20th of the month following the invoice", "by the last day of the month after the date of this invoice"."""
    for p in ps:
        m = re.search(r"\b(?:(\d{1,2})(?:st|nd|rd|th)|last|end)(?: day)? of (?:the )?(?:month (?:following|after)|following month|next month)", p.plain, re.I)
        if m:
            first = date(day.year + (day.month == 12), day.month % 12 + 1, 1)
            last = (date(first.year + (first.month == 12), first.month % 12 + 1, 1) - timedelta(days=1)).day
            return first.replace(day=min(int(m[1]), last) if m[1] else last), p.part(*m.span())
    return None


def _read_number(p: Piece) -> list[tuple[str, Part]]:
    out, days = [], [d.part for d in dates(p)]
    if not days and re.fullmatch(r"(?:[A-Z]{1,5} ?)?\d[\w/-]*(?: [\dA-Z][\w/-]*){0,2}", p.plain) and re.fullmatch(r"[A-Z]{1,5} ?\d.*|\d+ \d+.*", p.plain) and not _is_money(p):          # a field of its own: "TE 7745 0129"
        return [(p.text, p.part(0, len(p.plain)))]
    for m in re.finditer(r"[A-Za-z0-9]+(?:[-_/.][A-Za-z0-9]+)*", p.plain):
        t = m[0]
        if not re.search(r"\d", t) or any(a.start <= m.start() < a.end for a in days) or re.fullmatch(r"\d{1,2}(?:st|nd|rd|th)|0\d{3,4}(?= \d)|\d+\.\d{2}|(?:19|20)\d{2}|\d", t) or re.match(r"0\d{3,4} \d{3}", p.plain[m.start():]) or p.plain[m.end():m.end() + 1] == "%" or p.plain[max(0, m.start() - 1):m.start()] in ("£", "€", "$", "@"):
            continue
        start, end = m.span()
        start += len(re.match(r"(?:(?:no|nr|ref)\.(?=\d))?", t, re.I)[0])          # "No.0461" written without a space
        front = re.search(r"(?:^|[ :#])([A-Z]{1,5}) $", p.plain[:start])          # "SI 10422" is one number, "No 10422" is not
        if front and front[1] not in ("NO", "INV", "PO", "REF", "TO", "GBP", "VAT", "GST", "DATE", "TAX", "BILL", "ID") and re.fullmatch(r"\d+", t):
            start = front.start(1)
        out.append((p.part(start, end).text, p.part(start, end)))
    return out


def _put_numbers(put, free: list[Piece], form: str, pages: list[Page]) -> None:
    height, ps_ = max(1, pages[0].image.height), free
    out = []
    bad = words(r"your|original|against|customer|date|\bTAX") if form != "order" else words(r"date|your|supplier")
    if form == "credit":          # "Our invoice: 61882" is the one that is corrected
        free = [p for p in free if not re.match(r"(?:our |your |the |original )?(?:tax |sales )?invoice\b", p.plain, re.I)]
        out += [Found(p.text, p.part(0, len(p.plain)), 2.7 - p.page) for p in free if re.fullmatch(r"(?:CN|CRN|CR|SC)[ -]?\d[\w/-]+", p.plain)]
    for weight, pattern in [*L.NUMBER.get(form, L.NUMBER["invoice"]), *L.ANY_NUMBER]:
        out += [Found(v, part, weight + fit - .5 * part.box[1] / height - part.piece.page) for fit, v, part, _ in _near_label(free, pattern, _read_number, bad)]
    for p in free:
        m = L.TITLE_NO.match(p.plain)          # "Invoice INV-0231"
        got = [x for x in _read_number(p) if m and x[1].start >= m.end() - 1]
        if got and got[0][1].start - m.end() < 2 and (form in ("invoice", "receipt") and re.search(r"invoice|bill|receipt|statement", m[0], re.I) or form == "invoice" and re.search(r"credit|adjust", m[0], re.I) or any(pattern.search(m[0].strip(" :#")) for name, pattern in L.TYPES if name == form)):          # the number of another paper is not its own: "Purchase order BO-890" on an invoice
            out.append(Found(*got[0], 2.8 - p.page - .5 * p.box[1] / height))
        if any(pattern.search(p.plain) for name, pattern in L.TYPES if name == form) and len(p.plain) < 34:          # "Delivery Note | DN 6400917"
            beside = next(iter(_row_right(p, ps_, 40 * p.height)), None)
            if beside and re.fullmatch(r"(?:[A-Z]{1,5}[ /-]?)?\d[\w/-]+", beside.plain) and not dates(beside) and not _is_money(beside):
                out.append(Found(beside.text, beside.part(0, len(beside.plain)), 1.5 - p.page))
        if re.fullmatch(r"(?:tax )?invoice", p.plain, re.I) and form == "invoice":          # "Date | Invoice | Pay by" with the values below
            beside = [q for q in (*_row_right(p, ps_)[:1], *_below(p, ps_)[:1]) if re.fullmatch(r"(?:[A-Z]{1,5}[ /-]?)?\d[\w/-]{2,}", q.plain) and not dates(q) and not _is_money(q)]
            if beside:
                out.append(Found(beside[0].text, beside[0].part(0, len(beside[0].plain)), 2. - p.page - .5 * p.box[1] / height))
        m = re.match(r"(?:no|number|ref|n[°º])(?![a-z])[.:# ]*(?=[A-Z]{0,4} ?\S*\d)|# ?(?=\w*\d)", p.plain, re.I)
        if m and not (L.NOT_NUMBER.search(p.plain) or any(L.NOT_NUMBER.search(re.sub(r"\btax ?(?=invoice|receipt|credit)", "", q.plain, flags=re.I)) for q in _row_left(p, free)[:1])):
            got = [x for x in _read_number(p) if x[1].start >= m.end() - 1]
            if got:
                out.append(Found(*got[0], 1.6 - p.page - .5 * p.box[1] / height))
    unique: dict = {}
    for f in sorted(out, key=lambda f: -f.score):
        unique.setdefault(f.value, f)
    put("number", list(unique.values()))


# ---------------------------------------------------------------- all together
def _title(ps: list[Piece], pages: list[Page]) -> Found:
    first = [p for p in ps if p.page == 0]
    big = max((p.height for p in first), default=1.)
    best = None
    for p in first:
        for name, pattern in L.TYPES if not re.search(r"invoice.*delivery|delivery.*invoice", p.plain, re.I) else L.TYPES[-1:]:          # "Tax invoice & delivery docket" is an invoice
            m = pattern.search(p.plain)
            rest = (p.plain[:m.start()] + " " + p.plain[m.end():]).strip() if m else ""
            if m and re.fullmatch(r"(?:your |our |customer )?(?:no\.?|number|ref\.?|reference|date|#|address|to)? ?[:#]?", rest, re.I) and rest and any(q is not p and re.search(r"\d", q.plain) for q in [*_row_right(p, first)[:1], *_below(p, first)[:1]]):          # "Purchase order no." is a label
                continue
            if m and (len(p.plain) <= 34 or p.height > .75 * big and (len(p.plain) < 60 or L.TITLE_NO.match(p.plain) is None and p.height > 1.2 * sorted(x.height for x in first)[len(first) // 2]) or len(p.plain) < 60 and L.TITLE_NO.match(p.plain)) and not (L.NO_TITLE.search(rest) and not (p.height > .75 * big or L.TITLE_NO.match(p.plain))) and not re.search(r"\bnot (?:a|an)\b", p.plain, re.I):
                known = name == "order" and re.search(r"\d", rest) and p.height < .75 * big          # "Purchase order BO-890" in small print names the order that is meant
                f = Found(name, p.part(*m.span()), -2 * bool(known) + 3 * p.height / big - p.box[1] / max(1, pages[0].image.height) - .8 * (len(rest) > 14) + (.3 if name in ("credit", "proforma") and not re.match(r"(?:no\b|number|ref|#)", rest, re.I) else 0))
                if best is None or f.score > best.score:
                    best = f
                break
    text = "\n".join(p.plain for p in ps)
    till = len({x.lower() for x in re.findall(r"\bchange\b|\btill\b|auth(?:orisation|orization)? ?(?:code|no)|contactless|card (?:sale|payment)|(?:debit|credit) card|\bcash\b|cashier|\bpump\b|merchant|mastercard|\bvisa\b|served by|server:|sale approved|card no|(?<!commercial )(?<!company )(?<!trade )\bregister\b(?! no)|\bcovers\b|\btrans\b|thank you", text, re.I)})
    narrow = pages[0].image.width < .62 * pages[0].image.height
    if till and narrow and (best is None or best.value in ("receipt", "invoice")) or till > 1 and best is None or till > 2 and best.value == "receipt":
        return Found("slip", best.part if best else None, 1.)
    if best:
        return best
    for name, word in (("invoice", r"\binvoice\b"), ("receipt", r"\breceipt\b|received with thanks"), ("statement", r"\bstatement\b"), ("order", r"\border\b")):
        if re.search(word, text, re.I):
            return Found("slip" if name == "receipt" and narrow else name, None, .5 * bool(name == "invoice" and any(_near_label(first, pattern, _read_number) for _, pattern in L.NUMBER["invoice"][:1])))          # "Invoice no. 5512" says it as well
    return Found("unknown", None, 0.)


def extract(pages: list[Page], peek=None) -> Paper:
    ps = pieces(pages)
    kind = _title(ps, pages)
    form = {"slip": "receipt", "unknown": "invoice"}.get(kind.value, kind.value)
    rows, blocks = _rows(ps), _blocks(ps)
    legend = _legend(rows)
    items, table = _items(ps, legend, peek)
    if not items and form in ("order", "delivery"):
        items = _listed_items(rows)
    if not items and form == "receipt":
        items = _receipt_items(rows, legend)
    money = _all_money(ps, items)
    if not items and kind.value not in ("slip", "statement", "delivery"):
        nets = {m.value for m in money if m.kind == "net"}
        items = _loose_items(rows, {m.value for m in money if m.kind in ("net", "total")} | {sum(nets)})
        if items:
            money = _all_money(ps, items)
    totals = _total(ps, money)
    taxes, net = _taxes(ps, rows, money, items, legend, totals[0].value if totals else None)
    if not totals and net and not taxes:          # an order that only gives the sum without tax
        totals = [Found(net.value, net.part, 4.)]
    adjust: dict[str, Found] = {}
    for m in money if kind.value != "statement" else []:
        if m.kind in (*L.ADJUST, "discount", "carriage") and m.value:
            adjust.setdefault(m.kind, Found(m.value, m.part, 1.))
    if kind.value == "credit" and totals and totals[0].value < 0:          # what is given back is written with a minus by some and without by others
        for f in [*totals, net, *(f for t in taxes for f in (t.base, t.tax)), *(i.cells[AMOUNT_COL] for i in items if AMOUNT_COL in i.cells), *(i.cells[QTY_COL] for i in items if QTY_COL in i.cells and i.get(QTY_COL) < 0)]:
            if f is not None:
                f.value = -f.value

    regs, bank = _tax_numbers(ps), _bank(ps)
    labelled = _recipient(ps, blocks, form)
    def senders(to):
        return _issuer(ps, to, regs, bank, items, form)
    issuers, recipients = (senders(labelled[0] if labelled else None), labelled) if labelled or form == "receipt" else _both(senders, blocks)
    if not labelled and recipients:
        issuers = senders(recipients[0])
    if bank and issuers and "holder" not in bank:          # "Fell & Dale Bank 00-12-34 / 12345678 / Quillmere Logistics Ltd"
        spots, key = [f.part.piece for f in bank.values() if f.part], firm_key(issuers[0].value)
        for p in ps:
            m = next((m for m in L.COMPANY.finditer(p.plain) if firm_key(m[0]) == key), None) or re.search(re.escape(str(issuers[0].value)), p.plain, re.I) or re.search(r"(?<=[: ])[A-Z][\w.'-]*(?: [A-Z][\w.'-]+){0,3}(?=, (?:sort code|IBAN|BSB|account))", p.plain)
            same = [q for q in spots if q.box == p.box and q.page == p.page]
            if m and not L.BANK_NAME.search(m[0]) and (same and (m.start() > min(f.part.start for f in bank.values() if f.part and f.part.piece.box == p.box) or re.match(r", ?(?:sort code|IBAN|BSB|(?:[A-Z][\w& ]*)?Bank)", p.plain[m.end():]))
                      or not same and any(q.page == p.page and (abs(q.mid[1] - p.mid[1]) < .5 * p.height and 0 < p.box[0] - q.box[2] < 4 * p.height or 0 < p.mid[1] - q.mid[1] < 1.9 * p.height and abs(p.box[0] - q.box[0]) < 2 * p.height) for q in spots)):
                bank.setdefault("holder", Found(clean_name(p.part(*m.span()).text), p.part(*m.span()), .7))
    fields: dict[str, Found] = {}

    def put(name: str, found: list[Found]):
        if found:
            found[0].others = found[0].others if found[0].doubt else found[1:6]
            fields[name] = found[0]
    to = recipients[0].part.piece if recipients and recipients[0].part else None
    own = [p for p in ps if not (to and p.page == to.page and (-1.5 < (p.mid[1] - to.mid[1]) / p.height < 9 and abs(p.box[0] - to.box[0]) < 2 * p.height or any(p in b and any(q.box == to.box for q in b) for b in blocks)))]
    sign = _currency(ps, None)
    regs.sort(key=lambda r: (bool(r.part) and not any(p is r.part.piece for p in own), -r.score))          # the customer's own number may stand in its address
    country = _country(own, regs, bank, sign.value if sign and sign.value else "")
    code = country.value if country else None
    put("issuer", issuers)
    put("country", [country] if country else [])
    put("reg_no", [Found(r.value, r.part, r.score) for r in regs])
    inside = {id(p) for p in ps if table and items and any(it.page == p.page and it.box[1] <= p.mid[1] <= it.box[3] and it.box[0] - p.height < p.mid[0] < it.box[2] + p.height for it in items)}          # what stands in a bar beside the table does not belong to it
    free = [p for p in ps if id(p) not in inside]
    _put_numbers(put, free, form, pages)
    _put_dates(put, free, ps, form, pages, code)
    if form not in ("order", "statement"):
        put("po", [Found(v, part, fit) for fit, v, part, _ in _near_label(free, L.PO, _read_number, words(r"date|value|total|required")) if v != (fields["number"].value if "number" in fields else None)])
    put("recipient", recipients)
    currency = _currency(ps, code)
    if form == "delivery" and not totals and currency and currency.part is None:          # no prices, no currency
        currency = None
    put("currency", [currency] if currency else [])
    put("total", totals)
    source = "text" if all(p.source == "text" for p in pages) else "ocr"
    return Paper(kind, fields, taxes, items, bank, adjust, source, ps, net, _accounts(ps))


__all__ = ["extract", "Found", "Item", "Paper", "Tax", "bare", "clean_name", "fits", "by_line", "percent", "near"]
