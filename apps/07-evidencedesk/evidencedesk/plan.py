"""What to do next, in which order, and until when. Counted, not guessed: the hours are assumptions that the user can see and change.

Work that belongs together (one policy, one list) is one task, because one paper often settles several questions at once. The
order is simple: the task that settles the most questions per hour comes first; what others build on comes before them.
"""
from __future__ import annotations

from datetime import date, timedelta

from . import topics
from .judge import unsure

# a list or a rule must exist before others can build on it
AFTER = {"mfa": ("cloud",), "settings": ("devices", "passwords"), "support": ("devices",), "updates": ("devices",), "malware": ("devices",), "rules": ("firewall",), "admin": ("accounts",), "apps": ("devices",), "tidy": ("accounts",), "recovery": ("backup",), "training": ("incident",)}


# "Are you certified?" and "Did something happen?" are answered, not worked on
FACTS = ("certificate", "breach-history", "development", "cards", "data-centre")


def is_open(state: str, found: dict) -> bool:
    """What a person has decided counts. Without a decision, what is missing in the papers counts."""
    if state in ("yes", "out"):
        return False
    return state in ("partly", "no") or found["status"] != "met" and not unsure(found)


def hours_left(topic: str, found: dict) -> float:
    """Half the hours when a part is there already."""
    full = topics.about(topic)["hours"]
    return max(.5, full / 2) if found["status"] == "partly" else full


def tasks(items: list[dict], findings: list[dict], answers: dict[str, dict], start: date, per_week: float) -> list[dict]:
    groups: dict[str, dict] = {}
    for x, found in zip(items, findings):
        a = answers.get(x["key"]) or {}
        if not found["topic"] or found["topic"] in FACTS or not is_open(a.get("state", ""), found):          # a question about the address or the turnover is no work on security
            continue
        about = topics.about(found["topic"])
        g = groups.setdefault(about["product"], {"product": about["product"], "items": [], "topics": [], "hours": 0.0, "owner": "", "due": "", "drafts": 0})
        g["items"].append(x["n"])
        if found["topic"] not in g["topics"]:          # two questions about the same thing are one piece of work
            g["topics"].append(found["topic"])
            g["hours"] += hours_left(found["topic"], found)
            g["drafts"] += found["topic"] in topics.clauses()
        g["owner"] = g["owner"] or a.get("owner", "")
        g["due"] = min(filter(None, (g["due"], a.get("due", ""))), default="")
    left, order = dict(groups), []
    while left:
        ready = [k for k in left if all(x not in left for x in AFTER.get(k, ()))] or list(left)
        order.append(left.pop(max(ready, key=lambda x: (len(left[x]["items"]) / left[x]["hours"], x))))
    used = 0.0
    for g in order:
        g["from"] = (start + timedelta(days=int(used / per_week * 7))).isoformat()
        used += g["hours"]
        g["to"] = (start + timedelta(days=max(1, -(-used * 7 // per_week)))).isoformat()
    return order


def summary(items: list[dict], findings: list[dict], answers: dict[str, dict], start: date, target: date | None, per_week: float) -> dict:
    """The figures for the plan. ``fits``: does the work end before the questionnaire is due?"""
    todo = tasks(items, findings, answers, start, per_week)
    total = sum(t["hours"] for t in todo)
    end = date.fromisoformat(todo[-1]["to"]) if todo else start
    weeks = max(0.0, (target - start).days / 7) if target else 0
    return {"tasks": todo, "hours": total, "start": start.isoformat(), "end": end.isoformat(), "target": target.isoformat() if target else "", "per_week": per_week,
            "fits": not target or end <= target, "needed_per_week": round(total / weeks, 1) if target and weeks > 0 else None}


def drafts(items: list[dict], findings: list[dict], answers: dict[str, dict]) -> dict[str, list[str]]:
    """product -> topics for which there is a draft that could close the gap. Text in [ ] has to be decided by the company."""
    out: dict[str, list[str]] = {}
    for x, found in zip(items, findings):
        topic = found["topic"]
        if topic in topics.clauses() and is_open((answers.get(x["key"]) or {}).get("state", ""), found) and topic not in out.setdefault(topics.about(topic)["product"], []):
            out[topics.about(topic)["product"]].append(topic)
    return {k: v for k, v in out.items() if v}
