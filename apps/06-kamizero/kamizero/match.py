"""Order, delivery note and invoice side by side: is only billed what was ordered and delivered, at the price that was agreed?

The papers belong together by the order number that stands on all of them. Lines are matched by their article code, otherwise by their
name. Only code counts here; what cannot be matched is shown and never guessed.
"""
from __future__ import annotations

import re
from decimal import Decimal

from .fields import bare

ALIKE = .72
_EXTRA = re.compile(r"\b(?:carriage|delivery|postage|shipping|freight|packing|surcharge|discount|deposit)\b", re.I)


def same_number(a, b) -> bool:
    """PO-4471, PO 4471 and 4471 are the same order; 4471 and 14471 are not."""
    x, y = (re.sub(r"^(?:PO|NO|ORDER)+(?=\w*\d)", "", re.sub(r"[^A-Z\d]", "", str(v or "").upper())) for v in (a, b))
    return bool(x) and len(x) > 1 and x == y


def _words(name) -> list[str]:
    text = re.sub(r"g ?/ ?m[2²]", "gsm", str(name or "").lower())
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in re.findall(r"[a-z]+|\d+", re.sub(r"(?<=\d)(?=[a-z])|(?<=[a-z])(?=\d)", " ", text))]


def alike(a, b) -> float:
    """1 = the same words. A word more on one side does little harm; a word that is another one on the other side (medium, large) or another number (12oz, 8oz) does."""
    if not a or not b:
        return 0.
    if bare(a) == bare(b):
        return 1.
    left, right = _words(a), _words(b)
    same = [w for w in left if w in right]
    only = [sum(1.5 if w.isdigit() else 1. for w in x if w not in same) for x in (left, right)]
    return len(same) / (len(same) + 1.5 * min(only) + .35 * (max(only) - min(only))) if same else 0.


def _lines(rec: dict | None) -> list[dict]:
    out = []
    for i in (rec or {}).get("items", []):
        c = {k: (v or {}).get("value") for k, v in i["cells"].items()}
        if c.get("name") or c.get("code"):
            out.append({k: c.get(k) for k in ("name", "code", "qty", "unit", "price", "amount")})
    return out


def _pair(left: list[dict], right: list[dict]) -> dict[int, int]:
    """left line -> right line, the surest pairs first, every line only once."""
    scores = []
    for i, a in enumerate(left):
        for j, b in enumerate(right):
            code = bool(a["code"] and b["code"] and re.sub(r"\W", "", str(a["code"])).upper() == re.sub(r"\W", "", str(b["code"])).upper())
            s = 2. if code else alike(a["name"], b["name"])
            if s >= ALIKE:
                scores.append((s, -abs(i - j), i, j))
    out: dict[int, int] = {}
    for _, _, i, j in sorted(scores, reverse=True):
        if i not in out and j not in out.values():
            out[i] = j
    rest = []          # what is left may be called something else on the other paper: the same quantity at the same price, or a few of the words and one of the two
    for i, a in enumerate(left):
        for j, b in enumerate(right):
            if i in out or j in out.values():
                continue
            qty, price = (a[k] is not None and a[k] == b[k] for k in ("qty", "price"))
            s = alike(a["name"], b["name"])
            if s >= .34 and (qty or price) or s >= .2 and qty and price:
                rest.append((s + qty + price, -abs(i - j), i, j))
    for _, _, i, j in sorted(rest, reverse=True):
        if i not in out and j not in out.values():
            out[i] = j
    return out


def together(invoice: dict, other: dict) -> bool:
    """Do two papers without a common number belong together? Only if most of the goods are the same."""
    a, b = _lines(invoice), _lines(other)
    return bool(a and b) and len(_pair(a, b)) >= max(1, .6 * min(len(a), len(b))) and len(_pair(a, b)) * 2 >= len(a)


def _add(a, b):
    return None if a is None and b is None else float(Decimal(str(a or 0)) + Decimal(str(b or 0)))


def compare(invoice: dict, order: dict | None, notes: list[dict]) -> dict:
    """{"rows": one per line of any paper, "findings": what does not fit}. notes: all delivery notes for this order."""
    billed, ordered = _lines(invoice), _lines(order)
    delivered: list[dict] = []
    for note in notes:          # several deliveries for one order are added up
        lines = _lines(note)
        pairs = _pair(lines, delivered)
        for i, line in enumerate(lines):
            if i in pairs:
                delivered[pairs[i]]["qty"] = _add(delivered[pairs[i]]["qty"], line["qty"])
            else:
                delivered.append(dict(line))
    to_order, to_note = _pair(billed, ordered), _pair(billed, delivered)
    rows, findings = [], []

    def say(code, level, **params):
        findings.append({"code": code, "level": level, "field": "items", "params": params})
    for n, b in enumerate(billed):
        o = ordered[to_order[n]] if n in to_order else None
        d = delivered[to_note[n]] if n in to_note else None
        row = {"name": b["name"], "ordered": o and o["qty"], "delivered": d and d["qty"], "billed": b["qty"], "price_ordered": o and o["price"], "price_billed": b["price"], "wrong": []}
        extra = bool(_EXTRA.search(str(b["name"] or "")))
        if b["qty"] is not None:
            if notes and delivered and not extra and not (ordered and o is None and d is None) and (d is None or d["qty"] is not None and b["qty"] > d["qty"]):
                row["wrong"].append("delivered")
                say("match_delivered", "bad", name=b["name"], billed=b["qty"], delivered=d["qty"] if d else 0)
            if o and o["qty"] is not None and b["qty"] > o["qty"]:
                row["wrong"].append("ordered")
                say("match_ordered", "bad", name=b["name"], billed=b["qty"], ordered=o["qty"])
        if o and o["price"] is not None and b["price"] is not None and b["price"] > o["price"]:
            row["wrong"].append("price")
            say("match_price", "bad", name=b["name"], ordered=o["price"], billed=b["price"], diff=round((b["price"] - o["price"]) * (b["qty"] or 1)))
        if ordered and o is None:
            row["wrong"].append("extra")
            say("match_extra", "warn", name=b["name"], amount=b["amount"])
        rows.append(row)
    seen = set(to_note.values())
    for n, o in enumerate(ordered):          # not on the invoice: nothing is paid too much, but somebody may be waiting for it
        if n not in to_order.values():
            j = _pair([o], delivered).get(0)
            if j is not None:
                seen.add(j)
            rows.append({"name": o["name"], "ordered": o["qty"], "delivered": delivered[j]["qty"] if j is not None else None, "billed": None, "price_ordered": o["price"], "price_billed": None, "wrong": []})
    rows += [{"name": d["name"], "ordered": None, "delivered": d["qty"], "billed": None, "price_ordered": None, "price_billed": None, "wrong": []} for j, d in enumerate(delivered) if j not in seen]
    return {"rows": rows, "findings": findings}
