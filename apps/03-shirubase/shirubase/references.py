"""References between policies: "section 9 of the Travel and Expenses Policy", "as set out in the Purchasing Policy", "see clause 12". Rules only, no AI.

Three things go wrong in real companies: the document was renamed, the clause does not exist, or a revision has moved
the clause so that the number now stands for something else. The last one is found with the version that was valid when
the reference was written.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

from ai_core import regulation, words_en

from . import conflicts, english


def find(row: dict, titles: list[str] = ()) -> list[dict]:
    """[{title, no, words}] in the text of one clause. An empty title means the document of the clause itself."""
    return conflicts.rules_for(row["text"]).references(row["text"], titles)


def _resolve(title: str, docs: list[dict]) -> list[dict]:
    """All versions of the document that is meant. People shorten: the "Expenses Policy" is the Travel and Expenses Policy."""
    plain = lambda s: re.sub(r"^the |[\"“”]", "", regulation.norm(s).casefold().replace("&", "and"))        # noqa: E731
    t, names = plain(title), {d["id"]: plain(d["title"]) for d in docs}
    exact = [d for d in docs if names[d["id"]] == t]
    if exact or not words_en.is_english(title):
        return exact or [d for d in docs if names[d["id"]].startswith(t) or t.endswith(names[d["id"]]) and len(names[d["id"]]) >= 4]
    words = t.split()
    return [d for d in docs if (own := names[d["id"]].split())[-1] == words[-1] and set(words) <= set(own)]


def _plain(no: str) -> str:
    """The clause "Section 12" is found under 12; "Appendix A" keeps its word."""
    return re.sub(r"^(?:Section|Clause|Article|Rule)\s+", "", no)


def clause(no: str, rows: list[dict]) -> dict | None:
    """The clause with this number, or, for "section 9", the first one of the section with the heading of the section."""
    hit = next((c for c in rows if c["no"] == no or _plain(c["no"]) == no), None)
    inside = next((c for c in rows if no and _plain(c["no"]).startswith(f"{no}.")), None) if hit is None else None
    if inside is None:
        return hit
    name = inside["chapter"].split(" > ")[-1] or inside["topic"]
    return {**inside, "topic": name, "heading": f"{no} {name}".strip()}


def check(rows: list[dict], docs: list[dict], current: list[dict], clauses_of, similar) -> list[dict]:
    """rows: valid clauses that this person may see. clauses_of(doc_id) -> rows; similar(text, rows) -> best row or None.

    -> [{code: no_document | not_valid | no_clause | moved, from: row, title, no, words, suggestion: row or None, …}]"""
    out, valid, titles = [], {d["id"] for d in current}, [d["title"] for d in docs]
    for row in rows:
        for ref in find(row, titles):
            base = {"from": row, "title": ref["title"], "no": ref["no"], "words": ref["words"], "suggestion": None}
            if not ref["title"]:
                if clause(ref["no"], own := clauses_of(row["doc_id"])) is None and any(c["no"] for c in own):
                    out.append({**base, "title": row["title"], "code": "no_clause", "target": row["title"], "suggestion": None})
                continue
            versions = _resolve(ref["title"], docs)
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
            hit = clause(ref["no"], target)
            if hit is None:
                out.append({**base, "code": "no_clause", "target": now["title"], "suggestion": similar(f"{row['topic']} {row['text']}", target)})
                continue
            # the version that was in force when the reference was written
            older = [d for d in versions if d["effective"] and d["effective"] <= row["effective"] and d["id"] != now["id"]]
            old = max(older, key=lambda d: d["effective"], default=None)
            if old is None or now["effective"] <= row["effective"]:
                continue
            was = clause(ref["no"], clauses_of(old["id"]))
            if was and _different(was, hit):
                moved = next((c for c in target if c["topic"] and c["topic"] == was["topic"]), None) or similar(f"{was['topic']} {was['text']}", target)
                out.append({**base, "code": "moved", "target": now["title"], "was": was, "is": hit, "suggestion": moved})
    return out


def _different(a: dict, b: dict) -> bool:
    """Another topic, not just a changed amount."""
    if a["topic"] and b["topic"]:
        if words_en.is_english(a["topic"] + b["topic"]) and english.content(a["topic"]) & english.content(b["topic"]):
            return False
        return SequenceMatcher(None, a["topic"], b["topic"]).ratio() < .5
    return SequenceMatcher(None, a["text"], b["text"]).ratio() < .3
