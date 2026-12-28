"""Where the work comes from: the trend, questions that repeat without a manual, and who carries the load."""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from ai_core.textindex import tokenize
from ai_core.verify import support

from .desk import Desk

ALIKE = 0.24
COVERED = 0.7       # share of the words of a reply that a manual contains
REVIEW_DAYS = 180


def _bag(ticket: dict) -> Counter:
    return Counter(tokenize(ticket["text"]) + tokenize(ticket["answer"]))


def groups(tickets: list[dict], everything: list[dict] | None = None, alike: float = ALIKE) -> list[list[dict]]:
    """Puts similar questions together: TF-IDF of the words of question and answer, compared by angle.
    How rare a word is comes from ``everything``, because a few tickets alone would say little about that."""
    bags = [_bag(t) for t in tickets]
    seen = Counter(w for t in everything or tickets for w in _bag(t))
    total = len(everything or tickets) or 1
    vectors = []
    for bag in bags:
        v = {w: (1 + math.log(n)) * math.log(1 + total / seen[w]) for w, n in bag.items()}
        size = math.sqrt(sum(x * x for x in v.values())) or 1.0
        vectors.append({w: x / size for w, x in v.items()})
    found: list[list[int]] = []
    for i, v in enumerate(vectors):
        best, score = None, alike
        for g in found:         # average similarity to the group, so that one odd member does not pull in others
            s = sum(sum(x * vectors[j].get(w, 0) for w, x in v.items()) for j in g) / len(g)
            if s >= score:
                best, score = g, s
        if best is None:
            found.append([i])
        else:
            best.append(i)
    return [[tickets[i] for i in g] for g in found]


def report(desk: Desk, minutes_per_ticket: float) -> dict:
    today = datetime.now()
    tickets = desk.tickets("all", limit=20_000)
    first = (today - timedelta(days=62)).replace(hour=0, minute=0, second=0)
    weeks = [{"start": (first + timedelta(days=7 * i)).date().isoformat(), "self": 0, "staff": 0, "urgent": 0} for i in range(9)]
    for t in tickets:
        i = (datetime.fromisoformat(t["created"]) - first).days // 7
        if not 0 <= i < 9 or t["status"] == "asked":        # "asked" = nobody said how it ended, so it is not counted as solved
            continue
        weeks[i]["urgent" if t["urgent"] else "self" if t["status"] == "self" else "staff"] += 1

    recent = [t for t in tickets if t["created"] >= (today - timedelta(days=90)).isoformat() and t["answer"] and not t["manual_id"] and not t["urgent"]]
    manuals = [f"{m['title']}\n{desk.manual(m['id'])['body']}" for m in desk.manuals() if m["state"] == "public"]
    uncovered = [t for t in recent if not _has_manual(t, manuals)]
    repeated = []
    for g in sorted(groups(uncovered, tickets), key=len, reverse=True):
        if len(g) >= 2:
            repeated.append({"question": max(g, key=lambda t: len(t["answer"]))["text"], "count": len(g), "minutes": round(len(g) * minutes_per_ticket),
                             "tickets": [{"id": t["id"], "text": t["text"], "created": t["created"], "staff": t["staff_name"]} for t in g]})

    load: dict[str, int] = defaultdict(int)
    month = (today - timedelta(days=30)).isoformat()
    for t in tickets:
        if t["staff_name"] and t["answered"] and t["answered"] >= month:
            load[t["staff_name"]] += 1
    everyone = sum(load.values())
    staff = [{"name": n, "count": c, "share": round(c / everyone * 100)} for n, c in sorted(load.items(), key=lambda x: -x[1])]
    old = (today - timedelta(days=REVIEW_DAYS)).isoformat()
    review = [{"id": m["id"], "title": m["title"], "reviewed": m["reviewed"], "failed": m["failed"], "old": m["reviewed"] < old}
              for m in desk.manuals() if m["state"] == "public" and (m["reviewed"] < old or m["failed"] >= 2)]
    return {"weeks": weeks, "repeated": repeated[:10], "staff": staff, "review": review, "minutes": minutes_per_ticket}


def _has_manual(ticket: dict, manuals: list[str]) -> bool:
    """Answered by hand, but the manuals say (nearly) the same by now."""
    return any(support(ticket["answer"], text) >= COVERED for text in manuals)
