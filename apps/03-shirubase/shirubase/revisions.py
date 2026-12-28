"""What a revision changes, clause by clause, and which other documents have to be looked at because of it."""
from __future__ import annotations

import re
from difflib import SequenceMatcher

from .conflicts import rules_for
from . import references

_TOKEN = re.compile(r"£?\d+(?:[.,]\d+)*%?|[A-Za-z'’]+|[ァ-ヶー]+|[\u3400-\u9fff々]+|.", re.S)


def words(old: str, new: str) -> list[dict]:
    """[{op: same | del | add, text}] for showing the change inside a clause"""
    a, b = _TOKEN.findall(old), _TOKEN.findall(new)
    out, gone, come = [], "", ""
    steps = SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
    for n, (op, i1, i2, j1, j2) in enumerate(steps):
        before, after = "".join(a[i1:i2]), "".join(b[j1:j2])
        if op == "equal" and not (before.isspace() and 0 < n < len(steps) - 1):          # "two years" -> "six months" is one change, not two with a space between
            out += [{"op": o, "text": t} for o, t in (("del", gone), ("add", come)) if t] + [{"op": "same", "text": before}]
            gone = come = ""
        else:
            gone, come = gone + before, come + after
    return out + [{"op": o, "text": t} for o, t in (("del", gone), ("add", come)) if t]


def pair(old: list[dict], new: list[dict]) -> list[tuple[dict | None, dict | None]]:
    """The same clause in both versions: by its heading, then by its number, then by its text."""
    left, right, out = list(old), list(new), {}
    alike = lambda a, b: SequenceMatcher(None, a["text"], b["text"]).ratio()       # noqa: E731
    topics = [[c["topic"] for c in rows] for rows in (old, new)]

    def topic(a: dict, b: dict) -> bool:
        """The same heading. The paragraphs of an English section share one, so their texts must be alike as well."""
        return bool(a["topic"]) and a["topic"] == b["topic"] and (all(t.count(a["topic"]) == 1 for t in topics) or alike(a, b) > .45)
    for same in (lambda a, b: a["topic"] == b["topic"] and a["text"] == b["text"], lambda a, b: a["no"] == b["no"] and topic(a, b), topic,
                 lambda a, b: a["no"] and a["no"] == b["no"] and alike(a, b) > .45, lambda a, b: alike(a, b) > .75):
        for b in list(right):
            a = max((x for x in left if same(x, b)), key=lambda x: alike(x, b), default=None)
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


def impact(changes: list[dict], title: str, others: list[dict], near) -> list[dict]:
    """Clauses of other valid documents that may have to change as well.

    reference: names a clause that changed, or its section; old_value: is about the same thing and still has the amount from before.
    near(row, rows) -> [(similarity, row)]"""
    out, seen = [], set()

    def add(why: str, row: dict, change: dict, about: str, **more) -> None:
        if (why, row["clause"], about) not in seen:
            seen.add((why, row["clause"], about))
            out.append({"why": why, "clause": row, "change": change["kind"], "about": (change["new"] or change["old"])["heading"], **more})
    refs = [(row, ref) for row in others for ref in references.find(row, [title]) if ref["title"] and ref["no"] and references._resolve(ref["title"], [{"id": 0, "title": title}])]
    for change in changes:
        old, new = change["old"], change["new"]
        for row, ref in refs if old else []:
            if references.clause(ref["no"], [old]):
                add("reference", row, change, ref["no"], words=ref["words"], now=new["heading"] if new else "")
        gone = rules_for(old["text"]).amounts(old["text"]) - rules_for(new["text"]).amounts(new["text"]) if old and new else set()
        if gone:
            about = rules_for(new["text"]).items(new["topic"], "")
            for score, row in near(new, others):
                r = rules_for(row["text"])
                if about and (other := r.items(row["topic"], "")) and not about & other:
                    continue        # £95 for a night and £95 for a dinner
                if still := gone & r.amounts(row["text"]):
                    add("old_value", row, change, old["no"], values=sorted(still), score=round(score, 3))
    return out
