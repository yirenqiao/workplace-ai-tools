"""References between regulations: 「出張旅費規程第9条の金額」「車両管理規程に定める」. Rules only, no AI.

Three things go wrong in real companies: the document was renamed, the clause does not exist, or a revision has moved
the clause so that the number now stands for something else. The last one is found with the version that was valid when
the reference was written.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

from ai_core import regulation

_KIND = r"(?:就業規則|[\u3400-\u9fff々ァ-ヶー・A-Za-z]{2,24}?(?:規程|規則|規定|基準|細則|要領|マニュアル|手引き|手引|手順|ガイドライン|しおり))"
_NO = r"第\s*[0-9０-９一二三四五六七八九十百]+\s*条(?:\s*の\s*[0-9０-９]+)?|\d{1,2}\.\d{1,2}"
_REF = re.compile(rf"[「『]?(?P<title>{_KIND})[」』]?(?:（[^）]*）)?(?:の|\s)*(?P<no>{_NO})?")
_OWN = re.compile(r"^(?:この|本|当該|各|会社の|関係する|関係|上記の?|他の|ほかの|そのほかの|別の|次の|新しい|旧)")


def _clause_no(text: str) -> str:
    m = re.match(r"第\s*(\S+?)\s*条(?:\s*の\s*(\S+))?$", text)
    return (f"第{regulation.number(m[1])}条" + (f"の{regulation.number(m[2])}" if m[2] else "")) if m else text


def find(row: dict) -> list[dict]:
    """[{title, no, words}] in the text of one clause"""
    out = []
    for m in _REF.finditer(row["text"]):
        title = re.sub(r"^(?:については|による|および|及び|または|又は|は|を|に|が|と|の|や|、)+", "", m["title"])
        title = re.split(r"(?:については|および|及び|または|又は|として|には|では)", title)[-1]
        if len(title) < 4 or _OWN.match(title) or title in ("規程", "規則", "関係規程"):
            continue
        out.append({"title": title, "no": _clause_no(m["no"]) if m["no"] else "", "words": m.group().strip("「『")})
    return out


def _resolve(title: str, docs: list[dict]) -> list[dict]:
    """All versions of the document that is meant."""
    t = regulation.norm(title)
    names = {d["id"]: regulation.norm(d["title"]) for d in docs}
    exact = [d for d in docs if names[d["id"]] == t] or [d for d in docs if names[d["id"]].startswith(t) or t.endswith(names[d["id"]]) and len(names[d["id"]]) >= 4]
    return exact


def check(rows: list[dict], docs: list[dict], current: list[dict], clauses_of, similar) -> list[dict]:
    """rows: valid clauses that this person may see. clauses_of(doc_id) -> rows; similar(text, rows) -> best row or None.

    -> [{code: no_document | no_clause | moved, from: row, title, no, words, suggestion: row or None, …}]"""
    out, valid = [], {d["id"] for d in current}
    for row in rows:
        for ref in find(row):
            versions = _resolve(ref["title"], docs)
            base = {"from": row, "title": ref["title"], "no": ref["no"], "words": ref["words"], "suggestion": None}
            now = next((d for d in versions if d["id"] in valid), None)
            if any(d["family"] == row["family"] for d in versions):
                continue
            if now is None:
                state = "no_document" if not versions else "not_valid"
                others = [r for r in rows if r["family"] != row["family"]]
                out.append({**base, "code": state, "suggestion": similar(f"{row['topic']} {row['text']}", others)})
                continue
            if not ref["no"]:
                continue
            target = clauses_of(now["id"])
            hit = next((c for c in target if c["no"] == ref["no"]), None)
            if hit is None:
                out.append({**base, "code": "no_clause", "target": now["title"], "suggestion": similar(f"{row['topic']} {row['text']}", target)})
                continue
            # the version that was in force when the reference was written
            older = [d for d in versions if d["effective"] and d["effective"] <= row["effective"] and d["id"] != now["id"]]
            old = max(older, key=lambda d: d["effective"], default=None)
            if old is None or now["effective"] <= row["effective"]:
                continue
            was = next((c for c in clauses_of(old["id"]) if c["no"] == ref["no"]), None)
            if was and _different(was, hit):
                moved = next((c for c in target if c["topic"] and c["topic"] == was["topic"]), None) or similar(f"{was['topic']} {was['text']}", target)
                out.append({**base, "code": "moved", "target": now["title"], "was": was, "is": hit, "suggestion": moved})
    return out


def _different(a: dict, b: dict) -> bool:
    """Another topic, not just a changed amount."""
    if a["topic"] and b["topic"]:
        return SequenceMatcher(None, a["topic"], b["topic"]).ratio() < .5
    return SequenceMatcher(None, a["text"], b["text"]).ratio() < .3
