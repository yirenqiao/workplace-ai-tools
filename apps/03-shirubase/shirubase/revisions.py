"""What a revision changes, clause by clause, and which other documents have to be looked at because of it."""
from __future__ import annotations

import re
from difflib import SequenceMatcher

from . import conflicts, references

_TOKEN = re.compile(r"\d[\d,.]*|[A-Za-z]+|[ァ-ヶー]+|[\u3400-\u9fff々]+|.", re.S)


def words(old: str, new: str) -> list[dict]:
    """[{op: same | del | add, text}] for showing the change inside a clause"""
    a, b = _TOKEN.findall(old), _TOKEN.findall(new)
    out: list[dict] = []

    def put(op: str, text: str) -> None:
        if text:
            if out and out[-1]["op"] == op:
                out[-1]["text"] += text
            else:
                out.append({"op": op, "text": text})
    for op, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            put("same", "".join(a[i1:i2]))
        else:
            put("del", "".join(a[i1:i2]))
            put("add", "".join(b[j1:j2]))
    return out


def pair(old: list[dict], new: list[dict]) -> list[tuple[dict | None, dict | None]]:
    """The same clause in both versions: by its heading, then by its number, then by its text."""
    left, right, out = list(old), list(new), {}
    for same in (lambda a, b: a["topic"] and a["topic"] == b["topic"] and a["no"] == b["no"], lambda a, b: a["topic"] and a["topic"] == b["topic"],
                 lambda a, b: a["no"] and a["no"] == b["no"] and SequenceMatcher(None, a["text"], b["text"]).ratio() > .45, lambda a, b: SequenceMatcher(None, a["text"], b["text"]).ratio() > .75):
        for b in list(right):
            a = next((x for x in left if same(x, b)), None)
            if a:
                out[b["clause"]] = a
                left.remove(a)
                right.remove(b)
    result: list[tuple[dict | None, dict | None]] = [(out.get(b["clause"]), b) for b in new]
    for a in left:      # removed clauses stand where they were
        at = next((i for i, (x, _) in enumerate(result) if x and old.index(x) > old.index(a)), len(result))
        result.insert(at, (a, None))
    return result


def compare(old: list[dict], new: list[dict]) -> list[dict]:
    """Only what changed: [{kind: changed | added | removed | moved, old, new, words}]"""
    out = []
    for a, b in pair(old, new):
        if a is None:
            out.append({"kind": "added", "old": None, "new": b, "words": []})
        elif b is None:
            out.append({"kind": "removed", "old": a, "new": None, "words": []})
        elif a["text"] != b["text"] or a["topic"] != b["topic"]:
            out.append({"kind": "changed", "old": a, "new": b, "words": words(a["text"], b["text"])})
        elif a["no"] != b["no"]:
            out.append({"kind": "moved", "old": a, "new": b, "words": []})
    return out


_AMOUNT = re.compile(r"\d[\d,]*(?:\.\d+)?\s*(?:円|営業日|か月|ヶ月|日|年|時間|時|分|回|文字|%|％|割|人|名|歳|km|キロメートル)")


def amounts(text: str) -> set[str]:
    return {re.sub(r"[\s,]", "", m).replace("％", "%").replace("ヶ月", "か月") for m in _AMOUNT.findall(text)}


def impact(changes: list[dict], title: str, others: list[dict], near) -> list[dict]:
    """Clauses of other valid documents that may have to change as well.

    reference: names a clause that changed; old_value: is about the same thing and still has the amount from before.
    near(row, rows) -> [(similarity, row)]"""
    out, seen = [], set()

    def add(why: str, row: dict, change: dict, **more) -> None:
        key = (why, row["clause"], (change["old"] or change["new"])["no"])
        if key not in seen:
            seen.add(key)
            out.append({"why": why, "clause": row, "change": change["kind"], "about": (change["new"] or change["old"])["heading"], **more})
    refs = [(row, ref) for row in others for ref in references.find(row) if references._resolve(ref["title"], [{"id": 0, "title": title}])]
    for change in changes:
        old, new = change["old"], change["new"]
        if old:
            for row, ref in refs:
                if ref["no"] == old["no"]:
                    add("reference", row, change, words=ref["words"], now=new["heading"] if new else "")
        if old and new:
            gone = amounts(old["text"]) - amounts(new["text"])
            if gone:
                about = conflicts.items(new["topic"], "")
                for score, row in near(new, others):
                    if about and (other := conflicts.items(row["topic"], "")) and not about & other:
                        continue        # 10,000 yen for a night and 10,000 yen for a dinner
                    still = gone & amounts(row["text"])
                    if still:
                        add("old_value", row, change, values=[re.sub(r"^\d{4,}", lambda m: f"{int(m[0]):,}", v) for v in sorted(still)], score=round(score, 3))
    return out
