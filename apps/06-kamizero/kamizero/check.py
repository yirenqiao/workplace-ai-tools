"""Decides what a person has to look at. Nothing here reads letters: it compares what was read with what must be true.

 - check digits of tax numbers (where a country publishes them) and of bank numbers, base x rate = tax, net + tax = total, quantity x price = amount, lines = net
 - a digit that is hard to read is replaced by its second reading when exactly one such change makes every sum right; it is shown as a proposal
 - what stays uncertain, and only that, goes to a person
Whether a tax can be claimed back is not judged here: that is a question for an accountant.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from decimal import Decimal
from itertools import combinations, product

from . import countries
from .fields import Found, Item, Paper, Tax, by_line, fits, near, percent
from .labels import AMOUNT_COL, DISC_COL, NAME_COL, PRICE_COL, QTY_COL, RATE_COL, UNIT_COL
from .words import DIGIT, Part, flat, number, tidy

SURE = .985          # below this a letter alone is not trusted
WANTED = {"invoice": ("issuer", "number", "date", "due", "recipient", "currency", "total"), "credit": ("issuer", "number", "date", "recipient", "currency", "total"), "delivery": ("issuer", "number", "date", "recipient"), "order": ("issuer", "number", "date", "recipient", "currency", "total"),
          "receipt": ("issuer", "date", "currency", "total"), "slip": ("issuer", "date", "currency", "total"), "quote": ("issuer", "number", "date", "currency", "total"), "proforma": ("issuer", "number", "date", "currency", "total"), "statement": ("issuer", "date", "currency", "total")}
MUST = ("issuer", "date", "total", "currency")          # without these a paper cannot be paid or entered
BOUGHT = ("invoice", "receipt", "slip")                  # papers that are paid


def cell(f: Found | None, ok: bool = True, why: list | None = None) -> dict | None:
    if f is None:
        return None
    out = {"value": f.value, "ok": bool(ok), "why": why or [], "sure": round(f.sure, 3) if f.part else None}
    if f.part:
        out |= {"page": f.part.piece.page, "box": [round(x, 1) for x in f.part.box], "text": f.part.text}
    if f.maybe is not None:
        out["read"] = f.maybe
    if f.proof:
        out["proof"] = sorted(set(f.proof))
    return out


# ---------------------------------------------------------------- second readings
def _variants(part: Part, most: int = 14) -> list[tuple[float, int]]:
    """Amounts that differ in one letter from what was read, the likeliest first: [(how likely, amount)]."""
    out: dict[int, float] = {}
    text = [c.text for c in part.chars]
    for i, c in enumerate(part.chars):
        if not c.text.strip():
            continue
        options = [(t, p) for t, p in c.other if t.isdigit() or t in ",."] if c.text.isdigit() or c.text in ",." else []
        for t, p in options:
            if p < .002 or t == c.text:
                continue
            for a in amounts_of("".join([*text[:i], t, *text[i + 1:]]), part.piece.mark):
                out[a] = max(out.get(a, 0), p / max(c.sure, .01))
    return sorted(((p, a) for a, p in out.items()), reverse=True)[:most]


def amounts_of(text: str, mark: str = ".") -> list[int]:
    m = re.search(r"\d[\d.,' ]*", text)
    got = number(m[0].rstrip("., "), mark) if m else None
    cents = tidy(got[0] * 100) if got else None
    return [(-1 if re.match(r"\s*[£€$]?\s*[-(−–]", text) else 1) * cents] if isinstance(cents, int) and cents < 10 ** 11 else []


def repair_number(text: str, part: Part, good) -> str | None:
    """The one reading of a number with check digits that is right and differs in one letter that was hard to read."""
    chars = [c for c in part.chars if c.text.isalnum()]
    if len(chars) != len(text):
        return None
    options = []
    for i, c in enumerate(chars):
        for t, p in [*c.other, *([(c.text.translate(DIGIT), .01)] if c.text.translate(DIGIT) != c.text else [])]:
            if t.isalnum() and t != text[i] and p > .004:
                other = text[:i] + t.upper() + text[i + 1:]
                if good(other):
                    options.append((p / max(c.sure, .01), other))
    options.sort(reverse=True)
    return options[0][1] if options and (len({o for _, o in options}) == 1 or options[0][0] > 4 * options[1][0]) else None


# ---------------------------------------------------------------- sums
_SIGNS = {"withheld": -1, "carried": 1, "paid": -1, "offset": -1, "extra": 1, "carriage": 1, "discount": -1}


def _expected(paper: Paper, values: dict | None = None) -> set[int]:
    """All totals that the parts of the paper can add up to: net + tax, or the amounts of every rate + tax, with what is added or taken off below."""
    values = values or {}

    def v(key, f):
        return values.get(key, f.value) if f else 0
    if not paper.taxes and paper.net is None:
        return set()
    tax = sum(v(("tax", i), t.tax) for i, t in enumerate(paper.taxes) if not t.inclusive)
    sums, bases = set(), {}
    for i, t in enumerate(paper.taxes):
        if t.base is None:
            bases = None
            break
        bases.setdefault(t.name, []).append(v(("base", i), t.base))
    if bases:
        sums.add(max(sum(b) for b in bases.values()) + tax)          # GST and PST are both counted on the same goods: these count once
        sums.add(sum(sum(b) for b in bases.values()) + tax)
    if paper.net is not None:
        sums.add(v(("net", 0), paper.net) + tax)
    lines = [i.get(AMOUNT_COL) for i in paper.items]
    if sums and lines and None not in lines and not any(t.inclusive for t in paper.taxes) and sum(lines) > (paper.net.value if paper.net else 0):          # some of the lines are not taxed and stand in no sum
        sums.add(sum(lines) + tax)
    adjust = [(_SIGNS[k], abs(f.value)) for k, f in paper.adjust.items()]
    return {s + sum(a * b for a, b in part) for s in sums for n in range(0, len(adjust) + 1) for part in combinations(adjust, n)}


def _tax_fits(t: Tax, paper: Paper, base: int | None = None, tax: int | None = None) -> bool:
    if t.base is None or t.tax is None:
        return False
    base, tax = t.base.value if base is None else base, t.tax.value if tax is None else tax
    if t.rate is None or fits(base, tax, t.rate, t.inclusive):          # no rate on the paper: only the sums can be checked
        return True
    lines = [i.get(AMOUNT_COL) for i in paper.items if i.get(AMOUNT_COL) is not None and i.get(RATE_COL) in (t.rate, None)]
    return bool(lines) and sum(lines) == base and tax in by_line(lines, t.rate, t.inclusive)


def _solve(paper: Paper) -> None:
    """Looks for one or two digits whose second reading makes all sums right."""
    total = paper.fields.get("total")
    if total is None or not paper.taxes or total.part is None:
        return
    keys: list[tuple] = [("total", 0)]
    found = {("total", 0): total}
    for i, t in enumerate(paper.taxes):
        for name, f in (("base", t.base), ("tax", t.tax)):
            if f and f.part:
                keys.append((name, i))
                found[(name, i)] = f
    if paper.net and paper.net.part and not any(f.part.box == paper.net.part.box for f in found.values()):
        keys.append(("net", 0))
        found[("net", 0)] = paper.net

    def right(values) -> bool:
        for i, t in enumerate(paper.taxes):
            if not _tax_fits(t, paper, values.get(("base", i)), values.get(("tax", i))):
                return False
        return values.get(("total", 0), total.value) in _expected(paper, values)
    if right({}):
        return
    options = {k: _variants(found[k].part) for k in keys}
    solutions = []
    for k in keys:
        for p, a in options[k]:
            if right({k: a}):
                solutions.append((p, {k: a}))
    if not solutions:
        for k, j in combinations(keys, 2):
            for (p, a), (q, b) in product(options[k][:6], options[j][:6]):
                if right({k: a, j: b}):
                    solutions.append((p * q, {k: a, j: b}))
    solutions.sort(key=lambda s: -s[0])
    if solutions and (len(solutions) == 1 or solutions[0][0] > 4 * solutions[1][0]):
        for k, a in solutions[0][1].items():
            found[k].maybe, found[k].value = found[k].value, a
            found[k].proof.append("fixed")
        for t in paper.taxes:
            t.fits = True


def _fix_items(paper: Paper, target: set[int]) -> None:
    """The same for the lines: quantity x price = amount, and all lines together = subtotal."""
    if not paper.items:
        return

    def total():
        return sum((i.get(AMOUNT_COL) or 0) for i in paper.items)
    for item in paper.items:
        q, p, a = (item.cells.get(k) for k in (QTY_COL, PRICE_COL, AMOUNT_COL))
        if q is None and p and a and p.value and Decimal(str(a.value)) % Decimal(str(p.value)) == 0 and any(QTY_COL in i.cells for i in paper.items):
            item.cells[QTY_COL] = Found(a.value / p.value, None, 1., ["derived"])
            continue
        if not (q and p and a and a.part) or _line_fits(item):
            continue
        rest = {t - (total() - a.value) for t in target}
        for _, value in _variants(a.part):
            if value in rest and near(q.value, p.value, value):
                a.maybe, a.value = a.value, value
                a.proof.append("fixed")
                break
        else:
            if total() in target or len(target) == 0:
                for f, other in ((q, p), (p, q)):
                    if f.part and other.value:
                        for _, value in _variants(f.part):
                            value = value / 100 if f is q else value          # a quantity is no money
                            if near(value, other.value, a.value):
                                f.maybe, f.value = f.value, value
                                f.proof.append("fixed")
                                break
                        if "fixed" in f.proof:
                            break


def _rates(paper: Paper) -> None:
    """Gives every line its rate, if the paper leaves only one way: a mark is easily overlooked, but the lines of one rate must add up to its base."""
    lines = [i for i in paper.items if i.get(AMOUNT_COL) is not None]
    rates = list(dict.fromkeys(t.rate for t in paper.taxes if t.rate is not None))
    if not lines or not rates or len({t.name for t in paper.taxes if t.rate}) > 1:          # with GST and PST on the same line there is no single rate
        return

    def put(item, rate):
        if RATE_COL not in item.cells:
            item.cells[RATE_COL] = Found(rate, None, .5, ["derived"])
    if len(rates) == 1:
        for i in lines:
            put(i, rates[0])
        return
    low = min((t for t in paper.taxes if t.base and t.rate is not None), key=lambda t: percent(t.rate), default=None)
    if low is None or len(rates) != 2 or len(lines) > 40:
        return
    other = next(r for r in rates if r != low.rate)
    marked = [i for i in lines if i.get(RATE_COL) == low.rate]
    open_ = [i for i in lines if RATE_COL not in i.cells]
    rest = low.base.value - sum(i.get(AMOUNT_COL) for i in marked)
    ways: dict[int, tuple | None] = {0: ()}          # sum -> the lines that make it; None = more than one way
    for n, i in enumerate(open_):
        a = i.get(AMOUNT_COL)
        for s, way in list(ways.items()):
            if len(ways) > 200_000:
                return
            ways[s + a] = None if s + a in ways else (*way, n) if way is not None else None
    way = ways.get(rest)
    if way is not None:
        for n, i in enumerate(open_):
            put(i, low.rate if n in way else other)


def _line_fits(item: Item) -> bool | None:
    q, p, a = (item.get(k) for k in (QTY_COL, PRICE_COL, AMOUNT_COL))
    if q is None or p is None or a is None:
        return None
    per = re.fullmatch(r"(?:per )?(10{1,3}|1,000)", str(item.get(UNIT_COL) or "").strip(), re.I)          # "11.84 per 1000"
    p = float(Decimal(str(p)) / (int(per[1].replace(",", "")) if per else 1) * (100 - Decimal(str(item.get(DISC_COL) or 0))) / 100)
    return near(q, p, a) or near(abs(q), abs(p), abs(a))


# ---------------------------------------------------------------- what is wrong with the paper itself
BASICS = ("issuer", "number", "date", "total")
UK_DETAILS = ("number", "date", "issuer", "reg_no", "recipient", "items", "net")          # VAT Notice 700, 16.3.1. Shown only to a firm that says it is in the United Kingdom.


def _findings(paper: Paper, total_ok: bool, items_sum: int | None, target: set[int], home: str = "") -> list[dict]:
    out = []

    def say(code, level="warn", field=None, **params):
        out.append({"code": code, "level": level, "field": field, "params": params})

    def value(name):
        return paper.fields[name].value if name in paper.fields else None
    kind, reg, land, charged = paper.kind.value, value("reg_no"), value("country"), any(t.tax and t.tax.value for t in paper.taxes)
    if kind in ("proforma", "statement"):
        say("not_an_invoice", "bad", "type", type=kind)
    if reg and countries.judge_number(reg, land) == "wrong":
        say("reg_wrong", "bad", "reg_no", number=reg, country=countries.split(reg)[0] or land)
    elif kind in ("invoice", "credit") and charged and not reg and land not in ("US", None) and countries.COUNTRIES[land].number:
        say("reg_missing", "warn", "reg_no", country=land)
    for t in paper.taxes:
        if t.base is not None and t.tax is not None and not _tax_fits(t, paper):
            r = percent(t.rate)
            exact = t.base.value * r / (100 + r if t.inclusive else 100)
            right = int(exact + Decimal("0.5"))
            less = t.name == "Sales tax" and 0 < t.tax.value < right          # not every line of an American bill is taxed
            say("tax_partly" if less else "tax_wrong", "warn" if less else "bad", "taxes", name=t.name, rate=t.rate, base=t.base.value, tax=t.tax.value, right=right, diff=t.tax.value - right)
    t = paper.taxes[0] if len(paper.taxes) == 1 else None
    if t and paper.net and t.base and t.tax and t.rate not in (None, "exempt") and not t.inclusive and 0 < t.base.value < paper.net.value and value("total") == paper.net.value + t.tax.value and _tax_fits(t, paper) and not any(i.get(RATE_COL) in (0, "exempt") for i in paper.items):
        # right for a part of the goods, but nothing says that the rest is free of tax
        right = int(paper.net.value * percent(t.rate) / 100 + Decimal("0.5"))
        say("tax_partly", "warn", "taxes", name=t.name, rate=t.rate, base=paper.net.value, tax=t.tax.value, right=right, diff=t.tax.value - right)
    total = paper.fields.get("total")
    if total is not None and total.value is not None and not total_ok and all(t.base and t.tax for t in paper.taxes):
        want = _expected(paper)
        if want:
            say("total_wrong", "bad", "total", total=total.value, right=min(want, key=lambda w: abs(w - total.value)))
    if items_sum is not None and target and items_sum not in target:
        nearest = min(target, key=lambda w: abs(w - items_sum))
        say("items_wrong", "bad" if paper.source == "text" else "warn", "items", sum=items_sum, right=nearest, diff=items_sum - nearest)
    for n, item in enumerate(paper.items, 1):
        if _line_fits(item) is False:
            say("line_wrong", "warn", "items", n=n, qty=item.get(QTY_COL), price=item.get(PRICE_COL), amount=item.get(AMOUNT_COL))
    day, due = value("date"), value("due")
    if day and due and due < day:
        say("due_before", "bad", "due", date=day, due=due)
    bank = {k: f.value for k, f in paper.bank.items()}
    if bank.get("iban") and not countries.good_iban(bank["iban"]):
        say("iban_wrong", "bad", "bank", iban=bank["iban"])
    if bank.get("routing") and not countries.good_routing(bank["routing"]):
        say("routing_wrong", "bad", "bank", number=bank["routing"])
    missing = [k for k in BASICS if value(k) is None and not (k in paper.fields and paper.fields[k].doubt)] if kind in ("invoice", "credit") else []
    if home == "GB" == land and kind == "invoice" and charged and (value("total") or 0) > 25000:
        have = {"items": bool(paper.items), "net": paper.net is not None or any(t.base and not t.inclusive for t in paper.taxes)}
        missing += [k for k in UK_DETAILS if k not in missing and k != "reg_no" and not (have[k] if k in have else k in paper.fields)]
    elif kind == "invoice" and value("recipient") is None:
        missing.append("recipient")
    if missing:
        say("missing", "warn", missing[0], fields=missing)
    return out


# ---------------------------------------------------------------- the judgement
def _stamped(part: Part | None, seals: dict) -> bool:
    if part is None:
        return False
    b, h = part.box, part.piece.height
    return any(min(b[2] + h, s[2]) > max(b[0], s[0]) and min(b[3], s[3]) - max(b[1], s[1]) > .25 * h for s in seals.get(part.piece.page, ()))


def _sum(items: list[Item]) -> int | None:
    values = [i.get(AMOUNT_COL) for i in items]
    return sum(values) if values and None not in values else None


def judge(paper: Paper, again=None, today: date | None = None, seals: dict | None = None, home: str = "") -> dict:
    """again(part) -> bool: does a second look at the picture give the same letters? None when there is no picture to look at. home: the country of the own firm, "" if not set."""
    today = today or date.today()
    scan = paper.source == "ocr"
    look = (lambda part: again(part)) if again and scan else (lambda part: True)

    def letters(f: Found, limit: float = SURE, only: str = r"\d") -> list[str]:
        """Only the letters that matter are asked: digits in a date or an amount, no brackets in a name."""
        if not scan or f.part is None:
            return []
        why = []
        if min((c.sure for c in f.part.chars if re.match(only, c.text)), default=f.sure) < limit:
            why.append("hard_to_read")
        elif not look(f.part):
            why.append("two_readings")
        return why

    land = paper.fields["country"].value if "country" in paper.fields else None
    reg = paper.fields.get("reg_no")
    if reg is not None and scan and reg.part and countries.judge_number(reg.value, land) == "wrong":
        better = repair_number(reg.value, reg.part, lambda n: countries.judge_number(n, land) == "right")
        if better:
            reg.maybe, reg.value = reg.value, better
            reg.proof.append("fixed")
    for key, good in (("iban", countries.good_iban), ("routing", countries.good_routing)):
        f = paper.bank.get(key)
        if f is not None and scan and f.part and not good(f.value):
            better = repair_number(f.value, f.part, good)
            if better:
                f.maybe, f.value = f.value, better
                f.proof.append("fixed")
    if scan:
        _solve(paper)
    total = paper.fields.get("total")
    target = _targets(paper)
    if scan:
        _fix_items(paper, target)
    _rates(paper)
    items_sum = _sum(paper.items)
    items_ok = items_sum is not None and items_sum in target
    all_fit = bool(paper.taxes) and all(_tax_fits(t, paper) for t in paper.taxes)
    total_ok = total is not None and total.value in _expected(paper)
    if total is not None:
        if total_ok:
            total.proof.append("sum")
        if items_ok and total.value in target:
            total.proof.append("items")

    out: dict = {"type": cell(paper.kind, paper.kind.score > 0, [] if paper.kind.score > 0 else ["not_found"]), "fields": {}, "taxes": [], "items": [], "bank": {}, "adjust": {k: cell(f) for k, f in paper.adjust.items()}, "net": cell(paper.net), "source": paper.source, "accounts": paper.accounts}
    wanted = WANTED.get(paper.kind.value, WANTED["invoice"])
    for name in dict.fromkeys([*wanted, *paper.fields]):
        f = paper.fields.get(name)
        if f is None:
            if name in MUST and name in wanted:
                out["fields"][name] = {"value": None, "ok": False, "why": ["not_found"]}
            continue
        why: list[str] = []
        if f.doubt:          # two days, or six kinds of dollars: nothing is guessed
            why.append(f.doubt)
        elif name == "total":
            strong = {"sum", "items"} & set(f.proof)
            if "fixed" in f.proof:
                why.append("fixed")
            elif strong and (all_fit or not scan):
                pass
            elif "twice" in f.proof:
                why += letters(f, .9)
            else:
                why += letters(f, .995) or (["not_checked"] if scan or not strong and len(f.others) > 1 else [])
            if (paper.taxes or paper.net) and not total_ok:
                why.append("sum_differs")
        elif name == "reg_no":
            state = countries.judge_number(f.value, land)
            if "fixed" in f.proof:
                why.append("fixed")
            elif state == "wrong":
                why.append("check_digit")
            else:
                f.proof.append({"right": "check_digit", "form": "form_only", "unknown": "no_rule"}[state])
                why += letters(f, .8 if state == "right" else SURE, r"\w")
        elif name in ("date", "due"):
            why += letters(f)
            d = date.fromisoformat(f.value)
            if not today - timedelta(days=800) < d < today + timedelta(days=420):
                why.append("odd_date")
            if name == "date" and f.score < 1 and len(f.others) > 0:
                why.append("place")
        elif name in ("number", "po"):
            why += letters(f, only=r"[^\W_]")
            if name == "number" and f.score < 1.9 and f.others:
                why.append("place")
        elif name in ("issuer", "recipient"):
            why += letters(f, .93, r"\w")
            if name == "issuer" and scan and _stamped(f.part, seals or {}):
                why.append("under_seal")
            if name == "issuer" and (f.score < 3 or f.others and f.others[0].score > f.score - .6):
                why.append("place")
        out["fields"][name] = {**cell(f, not why, why), "others": [{k: v for k, v in cell(o).items() if k in ("value", "page", "box")} for o in f.others]}
    for t in paper.taxes:
        fixed = any(f and "fixed" in f.proof for f in (t.base, t.tax))
        good = _tax_fits(t, paper)
        why = ["fixed"] if fixed else [] if good and total_ok else [x for f in (t.base, t.tax) if f for x in letters(f, .995)] + ([] if good and total is None else ["sum_differs"])
        out["taxes"].append({"name": t.name, "rate": t.rate, "inclusive": t.inclusive, "base": cell(t.base), "tax": cell(t.tax), "ok": not why, "why": sorted(set(why))})
    for item in paper.items:
        fit = _line_fits(item)
        why = []
        if any("fixed" in f.proof for f in item.cells.values()):
            why.append("fixed")
        elif fit is False:
            why.append("sum_differs")
        elif not (items_ok and (fit or fit is None)) and scan:
            for k in (AMOUNT_COL, QTY_COL, PRICE_COL):
                f = item.cells.get(k)
                if f and f.part and f.sure < SURE:
                    why.append("hard_to_read")
                    break
        name = item.cells.get(NAME_COL)
        if name is None or not str(name.value or "").strip():
            why.append("no_name")
        if name is not None and scan and name.part:
            sure = [c.sure for c in name.part.chars if re.match(r"\w", c.text)]
            if sure and (min(sure) < .3 or sum(sure) / len(sure) < .88):
                why.append("name")
        out["items"].append({"cells": {k: cell(f) for k, f in item.cells.items()}, "page": item.page, "box": [round(x, 1) for x in item.box], "ok": not why, "why": sorted(set(why)), **({"below": item.below} if item.below else {})})
    for k, f in paper.bank.items():
        test = {"iban": countries.good_iban, "routing": countries.good_routing}.get(k)
        if "fixed" in f.proof:
            why = ["fixed"]
        elif test:
            why = letters(f, .8, r"\w") if test(f.value) else ["check_digit"]
            f.proof += ["check_digit"] if test(f.value) else []
        else:
            why = letters(f, SURE if k in ("number", "sort_code", "bsb") else .9, r"\w")
        out["bank"][k] = cell(f, not why, why)
    if set(out["bank"]) & {"sort_code", "bsb", "routing"} and not set(out["bank"]) & {"iban", "number"}:          # half an account cannot be compared with the one of last time: a person has to complete it
        out["bank"]["number"] = {"value": None, "ok": False, "why": ["not_found"]}
    out["findings"] = _findings(paper, total_ok, items_sum, target if paper.taxes else set(), home)
    out["items_ok"], out["total_ok"] = items_ok, total_ok
    return out


# ---------------------------------------------------------------- after a person has changed something
def _back(record: dict) -> Paper:
    def f(c):
        return Found(c["value"], None, 1.) if c and c.get("value") is not None else None
    items = [Item({k: Found(v["value"], None, 1.) for k, v in i["cells"].items() if v.get("value") is not None}, i.get("page", 0), tuple(i.get("box") or (0, 0, 0, 0))) for i in record["items"]]
    taxes = [Tax(t["name"], t["rate"], f(t["base"]), f(t["tax"]), t["inclusive"], False) for t in record["taxes"]]
    fields = {k: f(c) for k, c in record["fields"].items() if c.get("value") is not None}
    return Paper(Found(record["type"]["value"], None, 1.), fields, taxes, items, {k: f(c) for k, c in record["bank"].items() if c and c.get("value")}, {k: f(c) for k, c in record.get("adjust", {}).items() if c}, record["source"], [], f(record.get("net")))


_BY_SUM = {"sum_differs", "not_checked", "check_digit"}


def recheck(record: dict, home: str = "") -> dict:
    """Counts everything again with the corrected values. What was only doubted because of the sums is certain once they are right."""
    paper = _back(record)
    for t in paper.taxes:
        if t.base and t.tax and t.rate is not None and not _tax_fits(t, paper) and fits(t.base.value, t.tax.value, t.rate, not t.inclusive):
            t.inclusive = not t.inclusive
    for t, out in zip(paper.taxes, record["taxes"]):
        out["inclusive"] = t.inclusive
    if paper.net and record["taxes"] and any(t.get("by") == "person" for t in record["taxes"]) and all(t.base for t in paper.taxes):
        paper.net = None          # what a person says about the rates counts more than a net amount that was read
    total = paper.fields.get("total")
    target, sums = _targets(paper), _sum(paper.items)
    items_ok, total_ok = sums is not None and sums in target, total is not None and total.value in _expected(paper)
    record["findings"] = _findings(paper, total_ok, sums, target if paper.taxes else set(), home)
    record["items_ok"], record["total_ok"] = items_ok, total_ok

    def settle(c, good):
        if c and not c.get("ok") and good:
            c["why"] = [w for w in c.get("why", []) if w not in _BY_SUM]
            c["ok"] = not c["why"]
    settle(record["fields"].get("total"), total_ok)
    reg, land = record["fields"].get("reg_no"), (record["fields"].get("country") or {}).get("value")
    settle(reg, bool(reg and reg.get("value") and countries.judge_number(reg["value"], land) != "wrong"))
    for t, x in zip(record["taxes"], paper.taxes):
        settle(t, _tax_fits(x, paper) and total_ok)
    for raw, item in zip(record["items"], paper.items):
        settle(raw, _line_fits(item) is not False)
    return record


def _targets(paper: Paper) -> set[int]:
    """What the lines may add up to: the net amount, the base of a tax, the total; and the same before a discount or the carriage that is printed below the table."""
    out = {t.base.value for t in paper.taxes if t.base} if len({t.name for t in paper.taxes}) > 1 or len(paper.taxes) == 1 else set()
    if paper.net is not None:
        out.add(paper.net.value)
    if paper.taxes and all(t.base for t in paper.taxes):
        out.add(sum(t.base.value for t in paper.taxes))
        out.add(sum(t.base.value + (0 if t.inclusive or not t.tax else t.tax.value) for t in paper.taxes))
    total = paper.fields.get("total")
    if total is not None and total.value is not None:
        tax = sum(t.tax.value for t in paper.taxes if t.tax)
        out |= {total.value} if not out or paper.kind.value in ("slip", "receipt") or any(t.inclusive for t in paper.taxes) else {total.value - tax} if not paper.adjust else set()
    lines = _sum(paper.items)
    if lines is not None and total is not None and total.value in _expected(paper) and lines + sum(t.tax.value for t in paper.taxes if t.tax and not t.inclusive) + sum(_SIGNS[k] * abs(f.value) for k, f in paper.adjust.items()) == total.value:          # with the lines that are free of tax everything adds up
        out.add(lines)
    below = [(_SIGNS[k], abs(f.value)) for k, f in paper.adjust.items() if k in ("discount", "carriage", "extra")]
    return out | {s - sum(a * b for a, b in part) for s in out for n in range(1, len(below) + 1) for part in combinations(below, n)}


def again(pages: list, reader):
    """A second look: the same place, cut out a little differently and with more contrast. If the letters change, a person decides."""
    from PIL import Image, ImageOps
    seen: dict = {}

    def look(part: Part) -> bool:
        p = part.piece
        key = (p.page, *(round(x) for x in p.box))
        if key not in seen:
            page = pages[p.page]
            h = p.height
            cut = page.image.crop((max(0, int(p.box[0] - .25 * h)), max(0, int(p.box[1] - .06 * h)), min(page.image.width, int(p.box[2] + .25 * h)), min(page.image.height, int(p.box[3] + .1 * h))))
            cut = ImageOps.autocontrast(cut.convert("L"), cutoff=2).convert("RGB").resize((max(8, round(cut.width * 48 / cut.height)), 48), Image.LANCZOS)
            text = reader.read([cut])[0][0]
            seen[key] = flat(text)
        return flat(part.plain) in seen[key]
    return look


__all__ = ["judge", "repair_number", "cell", "again", "recheck"]
