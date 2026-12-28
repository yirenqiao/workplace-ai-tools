"""Decides what a person has to look at. Nothing here reads letters: it compares what was read with what must be true.

 - the check digit of the registration number, base x rate = tax, bases + taxes = total, quantity x price = amount, items = subtotal
 - a digit that is hard to read is replaced by its second reading when exactly one such change makes every sum right; it is shown as a proposal
 - what stays uncertain, and only that, goes to a person
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta
from itertools import combinations, product

from .fields import AMOUNT_COL, NAME_COL, PRICE_COL, QTY_COL, RATE_COL, Found, Item, Paper, Tax, fits, rounded
from .words import Part, check_digit, good_number

SURE = .985          # below this a letter alone is not trusted
WANTED = {"請求書": ("issuer", "reg_no", "number", "date", "due", "recipient", "total"), "納品書": ("issuer", "number", "date", "recipient", "total"), "注文書": ("issuer", "number", "date", "recipient", "total"),
          "領収書": ("issuer", "reg_no", "date", "recipient", "total"), "レシート": ("issuer", "reg_no", "date", "total")}
MUST = ("issuer", "date", "total")
BOUGHT = ("請求書", "領収書", "レシート")          # papers on which the tax can be deducted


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
        options = [(t, p) for t, p in c.other if t.isdigit() or t in ",."]
        for t, p in options:
            if p < .002 or t == c.text:
                continue
            for a in amounts_of("".join([*text[:i], t, *text[i + 1:]])):
                out[a] = max(out.get(a, 0), p / max(c.sure, .01))
    return sorted(((p, a) for a, p in out.items()), reverse=True)[:most]


def amounts_of(text: str) -> list[int]:
    m = re.sub(r"[^\d]", "", text)
    neg = -1 if re.match(r"\s*[¥￥\\]?\s*[-▲△−]", text) else 1
    return [neg * int(m)] if m and len(m) < 11 else []


def repair_number(number: str, part: Part) -> str | None:
    """The one reading of the thirteen digits that has a right check digit and differs in one digit that was hard to read."""
    chars = [c for c in part.chars if re.fullmatch(r"[0-9OoQDlI|ZSB]", c.text)]
    if len(chars) != 13:
        return None
    options = []
    for i, c in enumerate(chars):
        for t, p in c.other:
            if t.isdigit() and t != number[i + 1] and p > .004:
                other = number[:i + 1] + t + number[i + 2:]
                if good_number(other):
                    options.append((p / max(c.sure, .01), other))
    options.sort(reverse=True)
    if options and (len(options) == 1 or options[0][0] > 4 * options[1][0]):
        return options[0][1]
    return None


# ---------------------------------------------------------------- sums
def _expected(paper: Paper, values: dict | None = None) -> set[int]:
    """All totals that the parts of the paper can add up to."""
    values = values or {}

    def v(key, f):
        return values.get(key, f.value) if f else 0
    s = 0
    for i, t in enumerate(paper.taxes):
        if t.base is None:
            return set()
        s += v(("base", i), t.base) + (0 if t.inclusive else v(("tax", i), t.tax))
    if not paper.taxes:
        return set()
    out = {s}
    signs = {"withheld": -1, "carried": 1, "paid": -1, "offset": -1, "extra": 1}
    adjust = [(signs[k], abs(f.value)) for k, f in paper.adjust.items()]
    zero = getattr(paper, "free", 0)
    for n in range(0, len(adjust) + 1):
        for part in combinations(adjust, n):
            for z in {0, zero}:
                out.add(s + z + sum(a * b for a, b in part))
    return out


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

    def right(values) -> bool:
        for i, t in enumerate(paper.taxes):
            if t.base is None or t.tax is None:
                return False
            if not fits(values.get(("base", i), t.base.value), values.get(("tax", i), t.tax.value), t.rate, t.inclusive):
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
        return sum(int(i.get(AMOUNT_COL) or 0) for i in paper.items)
    for item in paper.items:
        q, p, a = (item.cells.get(k) for k in (QTY_COL, PRICE_COL, AMOUNT_COL))
        if q is None and p and a and p.value and a.value / p.value == int(a.value / p.value) and any(QTY_COL in i.cells for i in paper.items):
            item.cells[QTY_COL] = Found(a.value / p.value, None, 1., ["derived"])
            continue
        if not (q and p and a and a.part) or _line_fits(item):
            continue
        rest = {t - (total() - int(a.value)) for t in target}
        for _, value in _variants(a.part):
            if value in rest and _near_product(q.value * p.value, value):
                a.maybe, a.value = a.value, value
                a.proof.append("fixed")
                break
        else:
            if total() in target or len(target) == 0:
                for f, other in ((q, p), (p, q)):
                    if f.part and other.value:
                        want = a.value / other.value
                        for _, value in _variants(f.part):
                            if abs(value - want) < 1e-6:
                                f.maybe, f.value = f.value, float(value)
                                f.proof.append("fixed")
                                break
                        if "fixed" in f.proof:
                            break


def _rates(paper: Paper) -> None:
    """Gives every line its tax rate. A small ※ is easily overlooked, but the lines of one rate must add up to its base."""
    lines = [i for i in paper.items if i.get(AMOUNT_COL) is not None]
    if not lines or not paper.taxes:
        return

    def put(item, rate):
        if RATE_COL not in item.cells:
            item.cells[RATE_COL] = Found(rate, None, .5, ["derived"])
    if len(paper.taxes) == 1:
        for i in lines:
            put(i, paper.taxes[0].rate)
        return
    low = next((t for t in paper.taxes if t.rate == 8 and t.base), None)
    if low is None or len(lines) > 40:
        return
    marked = [i for i in lines if i.get(RATE_COL) == 8]
    open_ = [i for i in lines if RATE_COL not in i.cells]
    rest = low.base.value - sum(int(i.get(AMOUNT_COL)) for i in marked)
    ways: dict[int, tuple | None] = {0: ()}          # sum -> the lines that make it; None = more than one way
    for n, i in enumerate(open_):
        a = int(i.get(AMOUNT_COL))
        for s, way in list(ways.items()):
            if len(ways) > 200_000:
                return
            ways[s + a] = None if s + a in ways else (*way, n) if way is not None else None
    way = ways.get(rest)
    if way is not None:
        for n, i in enumerate(open_):
            put(i, 8 if n in way else 10)


def _near_product(exact: float, value: float) -> bool:
    return abs(exact - value) < 1.0001


def _line_fits(item: Item) -> bool | None:
    q, p, a = (item.get(k) for k in (QTY_COL, PRICE_COL, AMOUNT_COL))
    if q is None or p is None or a is None:
        return None
    return _near_product(q * p, a) or _near_product(abs(q * p), abs(a))


# ---------------------------------------------------------------- what is wrong with the paper itself
def _findings(paper: Paper, total_ok: bool, items_sum: int | None, target: set[int]) -> list[dict]:
    out = []

    def say(code, level="warn", field=None, **params):
        out.append({"code": code, "level": level, "field": field, "params": params})
    reg, kind = paper.fields.get("reg_no"), paper.kind.value
    if reg is not None:
        if not good_number(reg.value):
            say("reg_wrong", "bad", "reg_no", number=reg.value, digit=check_digit(reg.value[2:]) if len(reg.value) == 14 else "")
    elif kind in BOUGHT:
        say("reg_missing", "warn", "reg_no")
    for t in paper.taxes:
        if t.base is None or t.tax is None:
            continue
        if not fits(t.base.value, t.tax.value, t.rate, t.inclusive):
            exact = t.base.value * t.rate / (100 + t.rate if t.inclusive else 100)
            lines = [int(i.get(AMOUNT_COL)) for i in paper.items if i.get(AMOUNT_COL) is not None and i.get(RATE_COL) == t.rate]
            per_line = [sum(f(a) for a in lines) for f in ((lambda a: a * t.rate // 100), (lambda a: (a * t.rate + 50) // 100), (lambda a: -(-a * t.rate // 100)))]
            if lines and t.tax.value in per_line:
                say("line_rounding", "bad", "taxes", rate=t.rate, tax=t.tax.value, right=int(exact))
            else:
                say("tax_wrong", "bad", "taxes", rate=t.rate, base=t.base.value, tax=t.tax.value, right=int(exact), diff=t.tax.value - int(exact))
    total = paper.fields.get("total")
    if total is not None and paper.taxes and not total_ok and all(t.base and t.tax for t in paper.taxes):
        want = _expected(paper)
        if want:
            nearest = min(want, key=lambda w: abs(w - total.value))
            say("total_wrong", "bad", "total", total=total.value, right=nearest)
    if items_sum is not None and target and items_sum not in target:
        nearest = min(target, key=lambda w: abs(w - items_sum))
        say("items_wrong", "bad" if paper.source == "text" else "warn", "items", sum=items_sum, right=nearest, diff=items_sum - nearest)
    for n, item in enumerate(paper.items, 1):
        if _line_fits(item) is False:
            say("line_wrong", "warn", "items", n=n, qty=item.get(QTY_COL), price=item.get(PRICE_COL), amount=item.get(AMOUNT_COL))
    day, due = paper.fields.get("date"), paper.fields.get("due")
    if day and due and due.value < day.value:
        say("due_before", "bad", "due", date=day.value, due=due.value)
    return out


def deductible(day: str | None) -> int:
    """How much of the tax can be deducted when the seller is not registered (経過措置, 令和8年度税制改正 後)."""
    for start, share in (("2031-10-01", 0), ("2030-10-01", 30), ("2028-10-01", 50), ("2026-10-01", 70), ("2023-10-01", 80)):
        if day and day >= start:
            return share
    return 100


# ---------------------------------------------------------------- the judgement
def _stamped(part: Part | None, seals: dict) -> bool:
    if part is None:
        return False
    b, h = part.box, part.piece.height
    return any(min(b[2] + h, s[2]) > max(b[0], s[0]) and min(b[3], s[3]) - max(b[1], s[1]) > .25 * h for s in seals.get(part.piece.page, ()))


def judge(paper: Paper, again=None, today: date | None = None, seals: dict | None = None) -> dict:
    """again(part) -> bool: does a second look at the picture give the same letters? None when there is no picture to look at."""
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

    reg = paper.fields.get("reg_no")
    if reg is not None and not good_number(reg.value) and scan and reg.part:
        better = repair_number(reg.value, reg.part)
        if better:
            reg.maybe, reg.value = reg.value, better
            reg.proof.append("fixed")
    if scan:
        _solve(paper)
    total = paper.fields.get("total")
    target = _targets(paper)
    if scan:
        _fix_items(paper, target)
    _rates(paper)
    items_sum = sum(int(i.get(AMOUNT_COL) or 0) for i in paper.items) if paper.items and all(i.get(AMOUNT_COL) is not None for i in paper.items) else None
    items_ok = items_sum is not None and items_sum in target
    expected = _expected(paper)
    all_fit = bool(paper.taxes) and all(t.fits or (t.base and t.tax and fits(t.base.value, t.tax.value, t.rate, t.inclusive)) for t in paper.taxes)
    total_ok = total is not None and total.value in expected
    if total is not None:
        if total_ok:
            total.proof.append("sum")
        if items_ok and total.value in target:
            total.proof.append("items")

    out: dict = {"type": cell(paper.kind, paper.kind.score > 0), "fields": {}, "taxes": [], "items": [], "bank": {}, "adjust": {k: cell(f) for k, f in paper.adjust.items()}, "source": paper.source}
    wanted = WANTED.get(paper.kind.value, WANTED["請求書"])
    for name in dict.fromkeys([*wanted, *paper.fields]):
        f = paper.fields.get(name)
        if f is None:
            if name in MUST:
                out["fields"][name] = {"value": None, "ok": False, "why": ["not_found"]}
            continue
        why: list[str] = []
        if name == "total":
            strong = {"sum", "items"} & set(f.proof)
            if "fixed" in f.proof:
                why.append("fixed")
            elif strong and (all_fit or not scan):
                pass
            elif "twice" in f.proof:
                why += letters(f, .9)
            else:
                why += letters(f, .995) or (["not_checked"] if scan or not strong and len(f.others) > 1 else [])
            if paper.taxes and not total_ok:
                why.append("sum_differs")
        elif name == "reg_no":
            if "fixed" in f.proof:
                why.append("fixed")
            elif not good_number(f.value):
                why.append("check_digit")
            else:
                f.proof.append("check_digit")
                why += letters(f, .8)
        elif name in ("date", "due"):
            why += letters(f)
            d = date.fromisoformat(f.value)
            if not today - timedelta(days=800) < d < today + timedelta(days=420):
                why.append("odd_date")
            if name == "date" and f.score < 1 and len(f.others) > 0:
                why.append("place")
        elif name == "number":
            why += letters(f, only=r"[^\W_]")
            if f.score < 1.9 and f.others:
                why.append("place")
        elif name in ("issuer", "recipient"):
            why += letters(f, .93, r"\w")
            if name == "issuer" and scan and _stamped(f.part, seals or {}):
                why.append("under_seal")
            if name == "issuer" and (f.score < 3 or f.others and f.others[0].score > f.score - .6):
                why.append("place")
        out["fields"][name] = {**cell(f, not why, why), "others": [{k: v for k, v in cell(o).items() if k in ("value", "page", "box")} for o in f.others]}
    if paper.kind.value in BOUGHT and reg is None:
        out["fields"]["reg_no"] = {"value": None, "ok": not scan, "why": ["not_found"] if scan else []}
    for t in paper.taxes:
        good = t.base is not None and t.tax is not None and fits(t.base.value, t.tax.value, t.rate, t.inclusive)
        fixed = any(f and "fixed" in f.proof for f in (t.base, t.tax))
        why = ["fixed"] if fixed else [] if good and total_ok else letters(t.base or t.tax, .995) + letters(t.tax or t.base, .995) + ([] if good and total is None else ["sum_differs"])
        out["taxes"].append({"rate": t.rate, "inclusive": t.inclusive, "base": cell(t.base), "tax": cell(t.tax), "ok": not why, "why": sorted(set(why))})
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
            sure = [c.sure for c in name.part.chars if re.match(r"\w", c.text) and c.text not in "φΦ"]
            if sure and (min(sure) < .3 or sum(sure) / len(sure) < .88):
                why.append("name")
        out["items"].append({"cells": {k: cell(f) for k, f in item.cells.items()}, "page": item.page, "box": [round(x, 1) for x in item.box], "ok": not why, "why": sorted(set(why))})
    for k, f in paper.bank.items():
        why = letters(f) if k == "number" else letters(f, .9, r"\w")
        out["bank"][k] = cell(f, not why, why)
    out["findings"] = _findings(paper, total_ok, items_sum, target if paper.taxes else set())
    out["items_ok"], out["total_ok"], out["share"] = items_ok, total_ok, 100 if reg is not None or paper.kind.value not in BOUGHT else deductible(paper.fields["date"].value if "date" in paper.fields else None)
    return out


# ---------------------------------------------------------------- after a person has changed something
def _back(record: dict) -> Paper:
    def f(c):
        return Found(c["value"], None, 1.) if c and c.get("value") is not None else None
    items = [Item({k: Found(v["value"], None, 1.) for k, v in i["cells"].items() if v.get("value") is not None}, i.get("page", 0), tuple(i.get("box") or (0, 0, 0, 0))) for i in record["items"]]
    taxes = [Tax(t["rate"], f(t["base"]), f(t["tax"]), t["inclusive"], False) for t in record["taxes"]]
    fields = {k: f(c) for k, c in record["fields"].items() if c.get("value") is not None}
    return Paper(Found(record["type"]["value"], None, 1.), fields, taxes, items, {}, {k: f(c) for k, c in record.get("adjust", {}).items() if c}, record["source"], [])


_BY_SUM = {"sum_differs", "not_checked", "check_digit"}


def recheck(record: dict) -> dict:
    """Counts everything again with the corrected values. What was only doubted because of the sums is certain once they are right."""
    paper = _back(record)
    for t in paper.taxes:
        if t.base and t.tax and not fits(t.base.value, t.tax.value, t.rate, t.inclusive) and fits(t.base.value, t.tax.value, t.rate, not t.inclusive):
            t.inclusive = not t.inclusive
    for t, out in zip(paper.taxes, record["taxes"]):
        out["inclusive"] = t.inclusive
    total = paper.fields.get("total")
    target = _targets(paper)
    sums = sum(int(i.get(AMOUNT_COL) or 0) for i in paper.items) if paper.items and all(i.get(AMOUNT_COL) is not None for i in paper.items) else None
    items_ok, total_ok = sums is not None and sums in target, total is not None and total.value in _expected(paper)
    record["findings"] = _findings(paper, total_ok, sums, target if paper.taxes else set())
    record["items_ok"], record["total_ok"] = items_ok, total_ok
    day = record["fields"].get("date", {}).get("value")
    record["share"] = 100 if (record["fields"].get("reg_no") or {}).get("value") or record["type"]["value"] not in BOUGHT else deductible(day)

    def settle(c, good):
        if c and not c.get("ok") and good:
            c["why"] = [w for w in c.get("why", []) if w not in _BY_SUM]
            c["ok"] = not c["why"]
    settle(record["fields"].get("total"), total_ok)
    reg = record["fields"].get("reg_no")
    settle(reg, bool(reg and reg.get("value") and good_number(reg["value"])))
    for t in record["taxes"]:
        good = t["base"] and t["tax"] and t["base"].get("value") is not None and t["tax"].get("value") is not None and fits(t["base"]["value"], t["tax"]["value"], t["rate"], t["inclusive"])
        settle(t, bool(good and total_ok))
    for raw, item in zip(record["items"], paper.items):
        settle(raw, _line_fits(item) is not False)
    return record


def _targets(paper: Paper) -> set[int]:
    """What the lines may add up to: the base of one rate, of all rates, with or without the tax."""
    out = {t.base.value for t in paper.taxes if t.base} if len(paper.taxes) == 1 else set()
    if paper.taxes and all(t.base for t in paper.taxes):
        out.add(sum(t.base.value for t in paper.taxes))
        out.add(sum(t.base.value + (0 if t.inclusive or not t.tax else t.tax.value) for t in paper.taxes))
    total = paper.fields.get("total")
    return out or ({total.value} if total else set())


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
            seen[key] = re.sub(r"\s", "", unicodedata.normalize("NFKC", text))
        return part.plain in seen[key]
    return look


__all__ = ["judge", "deductible", "repair_number", "rounded", "cell", "again", "recheck"]
