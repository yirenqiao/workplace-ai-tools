"""Order, delivery note and invoice side by side: is only billed what was ordered and delivered, at the price that was agreed?

The papers belong together by the order number that stands on all of them. Lines are matched by their article code, otherwise by their
name, helped by the same quantity and the same price. Only code counts here. What is not certain is shown as "probably the same", and
what could not be compared is said, with the reason: no word here may let somebody think that a line was compared when it was not.
"""
from __future__ import annotations

import re
from decimal import Decimal

from . import labels as L
from .fields import bare
from .words import number

ALIKE = .72          # from here on two names mean the same goods
MAYBE = .62          # name, quantity and price together: probably the same goods
_NUMBER = re.compile(r"^(?:PO|NO|ORDER|REF)+(?=\w*\d)")
_LOOKS = str.maketrans("OQILSBZG", "00115826")          # letters that a reader takes for digits


def _flat(number) -> str:
    return _NUMBER.sub("", re.sub(r"[^A-Z\d]", "", str(number or "").upper()))


def same_number(a, b) -> bool:
    """PO-4471, PO 4471 and 4471 are the same order; 4471 and 14471 are not."""
    x, y = _flat(a), _flat(b)
    return bool(x) and len(x) > 1 and x == y


def near_number(a, b) -> bool:
    """The same number if an O was read as a 0, or if the letters in front were left out: BM-2026-118 and 2026-118. Only for papers that belong together for another reason as well."""
    x, y = _flat(a), _flat(b)
    bare_ = [re.sub(r"^[A-Z]+", "", v) for v in (x, y)]
    return len(x) > 3 and x.translate(_LOOKS) == y.translate(_LOOKS) or len(bare_[0]) > 2 and bare_[0] == bare_[1] and (x == bare_[0]) != (y == bare_[1])


def mentions(texts: list[str], number) -> bool:
    """Does the number stand anywhere on the paper? "Goods to your order PO 4471 of 3 November"."""
    want = _flat(number)
    if len(want) < 4 or not re.search(r"\d{2}", want):
        return False
    for t in texts:
        parts = re.findall(r"[A-Z\d]+", t.upper())
        for i in range(len(parts)):
            for n in range(1, 5):
                if i + n <= len(parts) and _flat("".join(parts[i:i + n])) == want:
                    return True
    return False


# ---------------------------------------------------------------- names
_SHORT = {"blk": "black", "wht": "white", "grn": "green", "gry": "grey", "gray": "grey", "yel": "yellow", "yell": "yellow", "slv": "silver", "med": "medium", "md": "medium", "lge": "large", "lrg": "large", "sml": "small", "sm": "small", "galv": "galvanised", "galvanized": "galvanised", "alu": "aluminium", "aluminum": "aluminium", "stainless": "steel",
          "litre": "l", "liter": "l", "ltr": "l", "lt": "l", "millilitre": "ml", "metre": "m", "meter": "m", "mtr": "m", "mt": "m", "millimetre": "mm", "millimeter": "mm", "centimetre": "cm", "centimeter": "cm", "kilo": "kg", "kilogram": "kg", "kgs": "kg", "gram": "g", "grm": "g", "gm": "g", "inch": "in", "foot": "ft", "feet": "ft", "ounce": "oz", "pound": "lb", "lbs": "lb",
          "std": "standard", "dbl": "double", "sgl": "single", "asst": "assorted", "assd": "assorted", "refill": "refill", "colour": "color", "coloured": "color", "tyre": "tire", "fibre": "fiber", "pcs": "pc", "piece": "pc", "ea": "each", "gang": "gang", "watt": "w", "volt": "v", "amp": "a", "gsm": "gsm"}
_SIZES = {"s": "small", "m": "medium", "l": "large", "xl": "xl", "xxl": "xxl", "xs": "xs"}
_KINDS = [{"small", "medium", "large", "xl", "xxl", "xs", "xxxl"}, {"black", "white", "red", "blue", "green", "yellow", "grey", "brown", "orange", "pink", "purple", "silver", "gold", "navy", "clear", "beige", "cream", "natural", "kraft", "oak", "walnut"}, {"left", "right"}, {"male", "female"}, {"single", "double"}]
_PACKS = {"box", "bx", "pack", "pk", "pkt", "packet", "case", "cs", "carton", "ctn", "bag", "tub", "roll", "bundle", "bdl", "sleeve", "tray", "drum", "bottle", "set", "each", "pc", "pair", "pr", "of", "with", "and", "for", "to", "the", "per", "x", "in", "a", "by", "no", "type", "size", "sz", "approx", "incl", "supply", "new", "our", "your", "l", "ml", "m", "mm", "cm", "kg", "g", "oz", "lb", "ft", "color"}
_UNIT = {"mm", "cm", "m", "l", "ml", "kg", "g", "oz", "lb", "ft", "in", "w", "v", "a", "gsm"}
_BATCH = re.compile(r"[ ,;:(–-]+(?:batch|lot|carton|ctn|pallet|parcel|part|delivery|drop|serial|s/?n|bbe|best before|exp(?:iry)?|roll|drum|box|bag|crate|case)s?\.?(?: (?:no|number|nr)\.?| ?#)? ?[:#]? ?(?:[A-Z]{0,3}[-/]?\d[\w/.-]*)(?: ?(?:to|and|of|-|–|/|&|,|\+) ?\d[\w/.-]*)*\)?$", re.I)


def _name(line) -> str:
    """Without the batch or the carton that stands behind it: that is not another article."""
    text = str(line["name"] or "")
    cut = _BATCH.sub("", text)
    return cut if len(cut) > 4 and re.search(r"[A-Za-z]{3}", cut) else text


def _words(name) -> list[str]:
    text = re.sub(r"g ?/ ?m[2²]", "gsm", str(name or "").lower().replace("²", "2").replace("½", ".5"))
    text = re.sub(r"\b([a-z]) ?& ?([a-z])\b", r"\1\2", re.sub(r"(?<=\d),(?=\d{3}\b)", "", text))          # T&E, 1,000
    text = re.sub(r"\b(\d+)m\b(?=.{0,12}\bcase\b)", r"\g<1>000", text) if re.search(r"\b\d+m/case", text) else text
    out: list[str] = []
    for w in re.findall(r"[^\W\d_]+|\d+(?:\.\d+)?", text):
        w = w.lstrip("0") or "0" if w.isdigit() else w
        if len(w) > 3 and w.endswith("ies"):
            w = w[:-3] + "y"
        elif len(w) > 4 and re.search(r"(?:x|ch|sh|ss)es$", w):
            w = w[:-2]
        elif len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        w = _SHORT.get(w, w)
        if w in _SIZES and not (out and re.fullmatch(r"[\d.]+", out[-1]) and w in ("m", "l")):          # "5 l" are litres, "blue, L" is large
            w = _SIZES[w]
        out.append(w)
    return out


def _weight(w: str) -> float:
    return 1.5 if w[0].isdigit() else .25 if w in _PACKS else 1.


def _same_word(a: str, b: str) -> float:
    if a == b:
        return 1.
    if a[0].isdigit() or b[0].isdigit() or min(len(a), len(b)) < 3 or any(a in k and b in k for k in _KINDS):
        return 0.
    short, long_ = sorted((a, b), key=len)
    if long_.startswith(short) and (len(short) > 3 or len(long_) > 5):
        return .85
    bones = [re.sub(r"[aeiou]", "", x) for x in (short, long_)]
    if len(bones[0]) > 2 and (bones[0] == bones[1] or short == bones[1]):          # blk, black
        return .8
    if len(short) > 4 and len(long_) - len(short) < 2:          # one letter misread, or written in another way
        wrong = sum(x != y for x, y in zip(a, b)) if len(a) == len(b) else 0 if any(long_[:i] + long_[i + 1:] == short for i in range(len(long_))) else 9
        return .85 if wrong < 2 else 0.
    return 0.


def alike(a, b) -> float:
    """1 = the same words, in any order. A word more on one side does little harm; a word that is another one on the other side (medium, large) or another number (12oz, 8oz) does."""
    if not a or not b:
        return 0.
    if bare(a) == bare(b):
        return 1.
    left, right = _words(a), _words(b)
    same, rest = 0., list(right)
    only = []
    for w in left:
        best = max(rest, key=lambda x: _same_word(w, x), default=None)
        s = _same_word(w, best) if best is not None else 0.
        if s:
            rest.remove(best)
            same += s * max(_weight(w), _weight(best))
        else:
            only.append(w)
    for x, y, name in ((only, rest, a), (rest, only, b)):          # TRV is a thermostatic radiator valve
        short = {m[0].replace("&", "").replace(" ", "").lower() for m in re.finditer(r"\b[A-Z](?: ?& ?[A-Z]|[A-Z]{1,3})\b", str(name))} if re.search(r"[a-z]", str(name)) else set()
        for w in [w for w in x if w in short and w not in _PACKS]:
            i = next((i for i in range(len(y) - len(w) + 1) if "".join(v[0] for v in y[i:i + len(w)]) == w and all(v.isalpha() and len(v) > 1 for v in y[i:i + len(w)])), None)
            if i is not None:
                same += len(w)
                x.remove(w)
                del y[i:i + len(w)]
    if not same:
        return 0.
    lost = [sum(map(_weight, x)) for x in (only, rest)]
    score = same / (same + 1.5 * min(lost) + .35 * (max(lost) - min(lost)))
    if any({w for w in only if w in k} and {w for w in rest if w in k} for k in _KINDS):          # another size or another colour is another article
        score = min(score, .3)
    if any(w[0].isdigit() for w in only) and any(w[0].isdigit() for w in rest):          # M10 x 50 and M10 x 80: only the same price or quantity can speak for them
        score = min(score, .55)
    return score


# ---------------------------------------------------------------- lines
_CODE_BELOW = re.compile(r"\b(?:(?:your|our|cust(?:omer)?'?s?|supplier'?s?|mfr'?s?|material|item|part|art(?:icle)?|product|stock|cat(?:alogue)?|order)\.? ?)+(?:code|no\.?|number|ref(?:erence)?\.?|#)?(?: ?(?:no\.?|number))? ?[:#]? ?([A-Z\d][A-Z\d./-]*\d[A-Z\d./-]*)", re.I)
_CHARGE = re.compile(r"\b(?:carriage|delivery|postage|shipping|freight|packing|surcharge|discount|deposit|handling|haulage|courier|insurance|p ?& ?p|small order|pallet charge|admin(?:istration)?)\b", re.I)
_SERVICE = re.compile(r"\b(?:assembl\w+|install\w*|fitting(?! ?s)|labour|labor|call[- ]?out|consult\w+|training|commission\w*|survey|set[- ]?up|site visit|artwork|design fee|origination|engraving|maintenance|hire|rental|inspection|testing|removal|disposal|collection|certificate|on site)\b", re.I)
_LIKE_CARRIAGE = re.compile(r"\b(?:carriage|deliver(?:y|ed)|postage|shipping|freight|haulage|courier|transport|p ?& ?p|post(?:age)? and pack(?:ing|aging))\b", re.I)
_FREE = re.compile(r"\binclu\w+|\bfree\b|\bno (?:charge|extra|other|further|additional)|\bnot? \b|\bwithout\b|\bwaived|\bnil\b|\bour(?:selves| own)\b|carriage paid|\bnever\b", re.I)
_EACH = {"each", "ea", "pc", "pcs", "piece", "pieces", "unit", "units", "u", "no", "off", "nr", "pot", "pots", "st", "stk", "x", "item", "items"}
_FAMILY = {**{w: "each" for w in _EACH}, **{w: "pack" for w in ("box", "boxes", "bx", "pack", "packs", "pk", "pks", "pkt", "pkts", "packet", "packets", "case", "cases", "cs", "carton", "cartons", "ctn", "ctns", "bag", "bags", "tub", "tubs", "roll", "rolls", "rl", "bundle", "bdl", "sleeve", "tray", "trays", "crate", "crates", "set", "sets", "dozen", "doz", "pallet", "ream", "reams", "rm", "drum", "drums")},
           **{w: "weight" for w in ("kg", "g", "t", "tonne", "tonnes", "lb", "lbs")}, **{w: "length" for w in ("m", "mtr", "metre", "metres", "ft")}, **{w: "time" for w in ("hr", "hrs", "hour", "hours", "day", "days", "week", "weeks", "night", "nights", "month", "months")}}


def _refs(line: dict) -> set[str]:
    found = [line["code"], *(m[1] for m in _CODE_BELOW.finditer(str(line["below"] or "")))]
    return {re.sub(r"\W", "", str(c)).upper() for c in found if c and len(re.sub(r"\W", "", str(c))) > 1}


def _lines(rec: dict | None) -> list[dict]:
    """Every line of the table, also the one that could not be read in full, and the carriage that stands below it."""
    out = []
    for n, i in enumerate((rec or {}).get("items", [])):
        c = {k: (v or {}).get("value") for k, v in i["cells"].items()}
        if c.get("name") and not re.search(r"[^\W\d_]{2}", str(c["name"])):          # a row of dashes
            c["name"] = None
        out.append({**{k: c.get(k) for k in ("name", "code", "qty", "unit", "price", "amount", "rate", "disc")}, "below": i.get("below", ""), "n": i.get("n", n)})
    codes = [str(x["code"] or "") for x in out]
    if len(out) > 1 and all(re.fullmatch(r"\d{1,3}", c) for c in codes) and len({int(b) - int(a) for a, b in zip(codes, codes[1:])}) == 1 and int(codes[0]) in (1, 10, 100, 5):          # 10, 20, 30: the lines are numbered
        for x in out:
            x["code"] = None
    for x in out:
        x["refs"] = _refs(x)
    extra = ((rec or {}).get("adjust") or {}).get("carriage") or {}
    if extra.get("value") and not any(_CHARGE.search(str(x["name"] or "")) and x["amount"] == abs(extra["value"]) for x in out):
        out.append({"name": _label(rec, extra) or "Carriage", "code": None, "qty": None, "unit": None, "price": None, "amount": abs(extra["value"]), "rate": None, "disc": None, "below": "", "n": None, "refs": set()})
    return out


def _label(rec: dict, cell: dict) -> str:
    """The word that is printed beside an amount."""
    box = cell.get("box")
    if not box:
        return ""
    y, near = (box[1] + box[3]) / 2, []
    for p in rec.get("pieces", []):
        b = p["box"]
        if p["page"] == cell.get("page") and b[1] < y < b[3] and b[0] <= box[2] and L.CARRIAGE.search(p["text"]):
            near.append((abs(box[0] - b[2]), re.sub(r"[ :]*[£€$]? ?-?[\d,]+\.\d{2}.*$|[ :]+$", "", p["text"])))
    return min(near)[1] if near else ""


def _price(x: dict) -> float | None:
    """What one piece costs in the end: after a discount, and if the price is one for a hundred. None if quantity, price and amount contradict each other: then one of them was misread, and nobody knows which."""
    q, p, a = x["qty"], x["price"], x["amount"]
    if not q or a is None:
        return float(p) if p is not None else None
    if p is None:
        return a / q
    full = float(p) * q
    if abs(full - a) <= 1.0001:
        return float(p)
    off = 200 * (1 - a / full) if full else 0          # in halves of a percent
    if x.get("disc") or any(abs(full / n - a) <= 1.0001 for n in (10, 100, 1000)) or 0 < off < 160 and abs(off - round(off)) * full / 200 <= 1.0001:
        return a / q
    return None


def _sum(values):
    return None if any(v is None for v in values) else float(sum(Decimal(str(v)) for v in values))


def _goods(lines: list[dict]) -> list[dict]:
    """The same article in several lines, one for every batch, carton or delivery, is one article: the quantities are added up."""
    out: list[dict] = []
    for x in lines:
        words = sorted(_words(_name(x)))
        for g in out:
            code = bool(x["refs"] & g["refs"])
            other = bool(x["refs"] and g["refs"]) and not code
            if words and (words == g["words"] and not other or code and alike(_name(x), g["name"]) > .5):
                g["lines"].append(x)
                break
        else:
            out.append({"name": _name(x) if x["name"] else None, "words": words, "refs": set(x["refs"]), "below": x["below"], "lines": [x]})
    for g in out:
        all_ = g["lines"]
        g.update(qty=_sum([x["qty"] for x in all_]), amount=_sum([x["amount"] for x in all_]), unit=next((x["unit"] for x in all_ if x["unit"]), None), rate=all_[0]["rate"], full=all_[0]["name"])
        prices = [p for p in map(_price, all_) if p is not None]
        g["each"], g["price"] = max(prices, default=None), max((x["price"] for x in all_ if x["price"] is not None), default=None)
        g["charge"] = bool(g["name"]) and bool(_CHARGE.search(g["name"])) and not re.search(r"\b(?:guide|linear|trolley|box|bag|note|van|sack|tape|paper|foam|list|slip|envelope|book)s?\b", g["name"], re.I)
        g["service"] = not g["charge"] and (bool(g["name"] and _SERVICE.search(g["name"])) or _FAMILY.get(str(g["unit"] or "").lower().strip(".")) == "time")
    return out


def _family(g: dict) -> str | None:
    return _FAMILY.get(str(g["unit"] or "").lower().strip(". "))


def _close(a, b, share=.0) -> bool:
    return a is not None and b is not None and abs(a - b) <= max(1e-6, share * max(abs(a), abs(b)))


def _score(a: dict, b: dict) -> tuple[float, bool]:
    """How well two articles fit together, and whether that is certain."""
    s = max(alike(a["name"], b["name"]), .97 * alike(f"{a['name']} {a['below']}", f"{b['name']} {b['below']}") if a["name"] and b["name"] and (a["below"] or b["below"]) else 0.)
    code = bool(a["refs"] & b["refs"])
    if code and (s > .3 or not a["name"] or not b["name"] or not _against(a["name"], b["name"])):
        return 3. + s, True
    if a["refs"] & set(map(str.upper, b["words"])) or b["refs"] & set(map(str.upper, a["words"])):          # the code stands in the name
        s = max(s, .8)
    qty, price, amount = _close(a["qty"], b["qty"]), _close(a["each"], b["each"], .002), _close(a["amount"], b["amount"])
    if s < .1 or a["charge"] != b["charge"]:
        return 0., False
    far = bool(a["each"] and b["each"]) and max(a["each"], b["each"]) > 2.5 * min(a["each"], b["each"]) and _factor(a, b) == 1.          # cable for 58.90 and clips for 1.65 have words in common, but they are not the same
    return s + .35 * price + .22 * qty + .05 * amount - .3 * far, s >= ALIKE and not far


def _against(a, b) -> bool:
    """Two sizes, two colours or two numbers that exclude each other."""
    x, y = _words(a), _words(b)
    return any({w for w in x if w in k} and {w for w in y if w in k} and not {w for w in x if w in k} & {w for w in y if w in k} for k in _KINDS)


def _other_numbers(a, b) -> bool:
    x, y = ({w for w in _words(n) if w[0].isdigit()} for n in (a, b))
    return bool(x - y and y - x)


def _pair(left: list[dict], right: list[dict]) -> dict[int, tuple[int, bool]]:
    """left article -> (right article, certain), the best pairs for all of them together. Without the pairs where nobody can say: those are left to compare()."""
    scores = {(i, j): _score(a, b) for i, a in enumerate(left) for j, b in enumerate(right)}
    good = {k: v for k, v in scores.items() if v[1] or v[0] >= MAYBE}
    out: dict[int, int] = {}
    for (i, j), _ in sorted(good.items(), key=lambda x: (-round(x[1][0], 6), abs(x[0][0] - x[0][1]))):
        if i not in out and j not in out.values():
            out[i] = j
    for _ in range(4):          # would two pairs be better the other way round?
        moved = False
        for i in list(out):
            for k in list(out):
                if i < k and (i, out[k]) in good and (k, out[i]) in good and good[i, out[k]][0] + good[k, out[i]][0] > good[i, out[i]][0] + good[k, out[k]][0] + .01:
                    out[i], out[k], moved = out[k], out[i], True
        if not moved:
            break
    left_, right_ = [i for i in range(len(left)) if i not in out and left[i]["name"]], [j for j in range(len(right)) if j not in out.values() and right[j]["name"]]
    for s, i, j in sorted(((scores[i, j][0], i, j) for i in left_ for j in right_), reverse=True):          # what is left over on both sides, with a word or two in common
        if i not in out and j not in out.values() and s >= .4 and not (s < MAYBE and _other_numbers(left[i]["name"], right[j]["name"])):
            out[i] = j
    return {i: (j, scores[i, j][1]) for i, j in out.items()}


def _doubt(g: dict, rest: list[dict]) -> str | None:
    """An article that is not on the order, and one of the order that is not on the invoice: at a similar price it may be the same under a name that has nothing in common, or another one in its place. A person has to say."""
    if g["charge"] or g["service"] or not g["name"]:
        return None
    near = [x for x in rest if x["name"] and not (x["charge"] or x["service"]) and not _against(g["name"], x["name"]) and g["each"] and x["each"] and .74 < g["each"] / x["each"] < 1.35 and alike(g["name"], x["name"]) >= .1]
    return min(near, key=lambda x: abs(g["each"] / x["each"] - 1))["full"] if near else None


def together(invoice: dict, other: dict) -> bool:
    """Do two papers without a common number belong together? Only if most of the goods are the same."""
    a, b = ([g for g in _goods([x for x in _lines(r) if x["name"] or x["refs"]]) if not (g["charge"] or g["service"])] for r in (invoice, other))
    pairs = _pair(a, b)
    return bool(a and b) and len(pairs) >= max(1, .6 * min(len(a), len(b))) and len(pairs) * 2 >= len(a) and (any(sure for _, sure in pairs.values()) or sum(_close(a[i]["qty"], b[j]["qty"]) and _close(a[i]["each"], b[j]["each"], .002) for i, (j, _) in pairs.items()) > 1)


def completes(invoice: dict, notes: list[dict], more: dict) -> bool:
    """Does another delivery, without a number, bring what is missing so far? All of its goods have to be on the invoice, and none may become more than is billed."""
    billed, came, new = _goods(_lines(invoice)), _goods([x for n in notes for x in _lines(n)]), _goods(_lines(more))
    pairs, so_far = _pair(new, billed), _pair(billed, came)
    if not new or len(pairs) < len(new):
        return False
    for i, (j, _) in pairs.items():
        have = came[so_far[j][0]]["qty"] if j in so_far else 0.
        if None in (have, new[i]["qty"], billed[j]["qty"]) or have + new[i]["qty"] > billed[j]["qty"] + 1e-6:
            return False
    return True


_CASH = re.compile(r"(?:£|€|\$|\b(?:GBP|EUR|USD|AUD|CAD|NZD|INR|SGD)) ?(\d[\d,.]*\d|\d)|(?<![\d.,/])(\d[\d,]*[.,]\d{2})(?![\d.,/%]|\d)")


def amounts_in(text: str) -> list[int]:
    """The amounts of money in a sentence, in cents."""
    out = []
    for m in _CASH.finditer(text):
        got = number(m[1] or m[2])
        if got:
            out.append(round(got[0] * 100))
    return out


# ---------------------------------------------------------------- the comparison
def _factor(b: dict, o: dict) -> float:
    """5 boxes of 100 at 7.90 are 500 pieces at 0.079: how many of the units of the invoice are in one of the other paper.
    "2 ply" is no pack of two. Without two units that are printed and differ, only the same amount of money proves that other units are meant."""
    other_unit = bool(_family(b) and _family(o)) and _family(b) != _family(o)
    if not (other_unit or not (_family(b) and _family(o)) and b["qty"] != o["qty"] and _close(b["amount"], o["amount"], .001)):
        return 1.
    numbers = {float(w) for x in (b, o) for w in [*x["words"], *_words(x["below"])] if re.fullmatch(r"\d+", w) and 1 < float(w) < 100001} | {12.}
    for up in (True, False):
        if b["each"] and o["each"]:
            ratio = o["each"] / b["each"] if up else b["each"] / o["each"]
        elif b["qty"] and o["qty"] and other_unit:
            ratio = b["qty"] / o["qty"] if up else o["qty"] / b["qty"]
        else:
            return 1.
        n = min(numbers, key=lambda x: abs(ratio / x - 1))
        if ratio >= 2 and abs(ratio / n - 1) < .015:
            return n if up else 1 / n
    return 1.


def _outside(rec: dict) -> list[str]:
    """The text that is not in one of the lines that were read."""
    boxes = [(i.get("page"), i.get("box")) for i in rec.get("items", []) if i.get("box")]
    return [p["text"] for p in rec.get("pieces", []) if not any(page == p["page"] and b[1] <= (p["box"][1] + p["box"][3]) / 2 <= b[3] for page, b in boxes)]


def _stands_there(g: dict, rec: dict) -> bool:
    """Is the article printed on the paper after all, in a line that was not read as one? Then nobody may say that it was not ordered or not delivered."""
    return any(alike(g["name"], t) >= ALIKE or g["refs"] & {re.sub(r"\W", "", w).upper() for w in t.split()} for t in _outside(rec) if len(t) > 3)


def _agreed(g: dict, order: dict) -> tuple[str, int | None] | None:
    """A charge that is not a line of the order but stands in a sentence on it: (the sentence, the amount if there is one)."""
    if not g["name"]:
        return None
    words = [w for w in _words(g["name"]) if w not in _PACKS and len(w) > 3]
    for t in _outside(order):
        for part in re.split(r"(?<=[a-z\d)])[.;] +(?=[A-Z])", t):
            if re.match(r"(?:deliver(?:y|ed)?|ship|goods|send) ?(?:to|address|date|note|on|week|by|before|terms)\b", part, re.I) and not amounts_in(part):
                continue
            same = bool(_LIKE_CARRIAGE.search(g["name"]) and _LIKE_CARRIAGE.search(part)) or any(_same_word(w, x) for w in words for x in _words(part) if len(x) > 3 and x not in ("surcharge", "charge", "price", "order"))
            if not same or len(part) < 8:
                continue
            cash = [abs(a) for a in amounts_in(part)]
            if g["amount"] in cash:
                return part, g["amount"]
            if _FREE.search(part):
                continue
            if cash:
                return part, max(cash)
            if re.search(r"\b(?:plus|extra|charge[ds]?|at cost|add(?:ed)?|will be|to be|as (?:agreed|quoted|usual|per)|agreed|accepted?|on top)\b", part, re.I):
                return part, None
    return None


def compare(invoice: dict, order: dict | None, notes: list[dict]) -> dict:
    """{"rows": one per article of any paper, "findings": what does not fit, "state": how many lines were compared}. notes: all delivery notes for this order."""
    billed, ordered = _goods(_lines(invoice)), _goods(_lines(order))
    delivered = _goods([x for note in notes for x in _lines(note)])          # several deliveries for one order are added up
    named = lambda goods: [g for g in goods if g["name"] or g["refs"]]          # noqa: E731
    to_order, to_note = _pair(billed, ordered), _pair(billed, delivered)
    order_holes, note_holes = (order is not None and len(named(ordered)) < max(1, len(ordered))), (bool(notes) and (len(named(delivered)) < max(1, len(delivered)) or any(not _lines(n) for n in notes)))
    prices = any(o["each"] is not None for o in ordered)
    cash = [((r or {}).get("fields", {}).get("currency") or {}).get("value") for r in (invoice, order)]
    foreign = all(cash) and cash[0] != cash[1]
    inclusive = next((1 + float(t["rate"]) / 100 for t in invoice.get("taxes", []) if t.get("inclusive") and isinstance(t.get("rate"), (int, float))), 1.) if order and not order.get("taxes") else 1.
    rows, findings = [], []

    def say(code, level, **params):
        findings.append({"code": code, "level": level, "field": "items", "params": params})
    for n, b in enumerate(billed):
        first = len(findings)
        o, sure_o = (ordered[to_order[n][0]], to_order[n][1]) if n in to_order else (None, True)
        d, sure_d = (delivered[to_note[n][0]], to_note[n][1]) if n in to_note else (None, True)
        lines = len(b["lines"])
        row = {"name": b["full"], "ordered": o and o["qty"], "delivered": d and d["qty"], "billed": b["qty"], "price_ordered": o and (o["price"] if o["price"] is not None or o["qty"] is not None else o["amount"]), "price_billed": b["price"] if b["price"] is not None or b["qty"] is not None else b["amount"], "wrong": [], "open": [], "lines": lines}
        if not b["name"] and not b["refs"]:
            row["open"].append("name")
            rows.append(row)
            continue
        if b["amount"] is not None and b["amount"] <= 0 or (b["qty"] or 0) < 0:          # a discount, goods taken back, a free sample: nothing is paid for it
            rows.append(row)
            continue
        if not b["name"] and (order is not None and o is None or notes and d is None):          # only a code, and the other paper has none
            row["open"].append("name")
        free = b["charge"] or b["service"]
        # -- against the order
        if order is not None and not (o is None and "name" in row["open"]):
            if o is None:
                said = _agreed(b, order) if free or not b["qty"] else None
                if said:
                    row["agreed"] = said[0][:160]
                    if said[1] is not None and b["amount"] is not None and b["amount"] > said[1]:
                        row["wrong"].append("price")
                        row["price_ordered"], row["price_billed"] = said[1], b["amount"]
                        say("match_price", "bad", name=b["full"], ordered=said[1], billed=b["amount"], diff=b["amount"] - said[1])
                    elif said[1] is None:
                        row["open"].append("agreed_amount")
                elif order_holes or _stands_there(b, order):
                    row["open"].append("order_lines")
                elif doubt := _doubt(b, [x for j, x in enumerate(ordered) if j not in {j for j, _ in to_order.values()}]):
                    row["order_name"] = doubt
                    row["open"].append("order_unclear")
                else:
                    row["wrong"].append("extra")
                    say("match_extra", "warn", name=b["full"], amount=b["amount"])
            else:
                if not sure_o:
                    row["order_name"] = o["full"]
                f = _factor(b, o)
                have, each = (o["qty"] * f if o["qty"] is not None else None), (o["each"] / f if o["each"] is not None else None)
                if f != 1 and o["qty"] is not None:
                    row["ordered"], row["ordered_unit"] = have, f"{o['qty']:g} {o['unit'] or ''}".strip()
                if b["qty"] is not None and have is not None:
                    if b["qty"] > have + 1e-6:
                        row["wrong"].append("ordered")
                        say("match_ordered", "bad", name=b["full"], billed=b["qty"], ordered=round(have, 4))
                elif b["amount"] is not None and o["amount"] is not None and (free or b["qty"] is None and have is None):          # carriage has no quantity: the amount counts
                    if b["amount"] > o["amount"] and not foreign:
                        row["wrong"].append("price")
                        row["price_ordered"], row["price_billed"] = o["amount"], b["amount"]
                        say("match_price", "bad", name=b["full"], ordered=o["amount"], billed=b["amount"], diff=b["amount"] - o["amount"])
                elif not free:
                    row["open"].append("billed_qty" if b["qty"] is None else "order_qty")
                if prices and not {"price"} & set(row["wrong"]):
                    if b["each"] is None or each is None:
                        if not (b["amount"] is not None and o["amount"] is not None and (free or b["qty"] is None and have is None)):
                            row["open"].append("billed_price" if b["each"] is None else "order_price")
                    elif foreign:
                        row["open"].append("currency")
                    else:
                        slack = .51 / b["qty"] if b["qty"] and _price(b["lines"][0]) != b["lines"][0]["price"] else .0051 if f != 1 else 1e-6
                        if b["each"] / inclusive > each + slack + (.51 if inclusive != 1 else 0):
                            row["wrong"].append("price")
                            plain = f == 1 and b["price"] is not None and o["price"] is not None and b["price"] > o["price"] and _close(b["price"] - o["price"], b["each"] - each, .02)
                            now, then = (b["price"], o["price"]) if plain else (round(b["each"], 2), round(each, 2))
                            row["price_ordered"], row["price_billed"] = then, now
                            say("match_price", "bad", name=b["full"], ordered=then, billed=now, diff=round((b["each"] / inclusive - each) * (b["qty"] or 1)))
        # -- against the delivery notes. A charge or a service does not stand on them, and what nobody ordered is said above
        if notes and not (free and d is None) and not {"extra", "name"} & {*row["wrong"], *row["open"]} or notes and d is not None:
            if d is None:
                if note_holes or any(_stands_there(b, x) for x in notes):
                    row["open"].append("note_lines")
                elif b["qty"] is not None:
                    row["wrong"].append("delivered")
                    say("match_delivered", "bad", name=b["full"], billed=b["qty"], delivered=0)
                else:
                    row["open"].append("billed_qty")
            else:
                if not sure_d:
                    row["note_name"] = d["full"]
                if len(d["lines"]) > 1:
                    row["parts"] = len(d["lines"])
                if d["qty"] is None:
                    row["open"].append("note_qty")
                elif b["qty"] is None:
                    row["open"].append("billed_qty") if "billed_qty" not in row["open"] else None
                else:
                    f = _factor(b, d)
                    if f == 1 and o is not None and (g := _factor(b, o)) != 1 and _family(d) == _family(o) and _family(d) != _family(b):
                        f = g
                    came = d["qty"] * f
                    row["delivered"] = came
                    if b["qty"] > came + 1e-6:
                        row["wrong"].append("delivered")
                        say("match_delivered", "bad", name=b["full"], billed=b["qty"], delivered=round(came, 4))
        findings[first:] = sorted(findings[first:], key=lambda f: f["code"])
        rows.append(row)
    seen = {j for j, _ in to_note.values()}
    used = {j for j, _ in to_order.values()}
    for n, o in enumerate(ordered):          # not on the invoice: nothing is paid too much, but somebody may be waiting for it
        if n not in used:
            j = next((j for j, _ in _pair([o], [d if k not in seen else {**d, "name": None, "refs": set()} for k, d in enumerate(delivered)]).values()), None)
            if j is not None:
                seen.add(j)
            rows.append({"name": o["full"], "ordered": o["qty"], "delivered": delivered[j]["qty"] if j is not None else None, "billed": None, "price_ordered": o["price"], "price_billed": None, "wrong": [], "open": [], "lines": 0})
    rows += [{"name": d["full"], "ordered": None, "delivered": d["qty"], "billed": None, "price_ordered": None, "price_billed": None, "wrong": [], "open": [], "lines": 0} for j, d in enumerate(delivered) if j not in seen]
    mine = [r for r in rows if r["lines"]]
    state = {"lines": sum(r["lines"] for r in mine), "open": sum(r["lines"] for r in mine if r["open"]), "wrong": sum(r["lines"] for r in mine if r["wrong"]), "maybe": sum(r["lines"] for r in mine if r.get("order_name") or r.get("note_name")), "prices": prices or order is None, "sum": invoice.get("items_ok") is not False}
    if state["open"]:
        findings.append({"code": "match_open", "level": "warn", "field": "items", "params": {"n": state["open"], "of": state["lines"]}})
    if not state["sum"]:          # the lines do not add up to the amount of the invoice: one of them may be missing here
        findings.append({"code": "match_sum", "level": "warn", "field": "items", "params": {"n": state["lines"]}})
    return {"rows": rows, "findings": findings, "state": state}
