"""What to do next, in which order, and until when. Counted, not guessed: the hours are assumptions that the user can see and change.

Work that belongs together (one regulation, one list) is one task, because one paper often settles several criteria at once. The
order is simple: the task that settles the most criteria per hour comes first; what others build on comes before them.
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
# a rule must exist before it can be announced, applied or reviewed
AFTER = {"announce": ("policy", "password", "incident"), "settings": ("password",), "review": ("security", "contacts", "device_rule", "info_rule", "incident", "training", "services"), "admin": ("account",), "info_list": ("info_rule",), "monitor": ("firewall",), "bcp": ("backup",)}


@lru_cache(maxsize=1)
def guide() -> dict:
    return json.loads((HERE / "guide.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def clauses() -> dict:
    return json.loads((HERE / "clauses.json").read_text(encoding="utf-8"))


def about(key: str) -> dict:
    """The program's own short title for a check. A check of a newer sheet that is not known yet has none."""
    return guide().get(key) or {"product": "other", "kind": "rule", "hours": 2, "title": {}}


def is_open(state: str, found: dict) -> bool:
    """What a person has decided counts. Without a decision, what is missing in the papers counts."""
    if state in ("ok", "out"):
        return False
    return state == "ng" or found["status"] != "met"


def hours_left(key: str, found: dict) -> float:
    """Half the hours when a part is there already."""
    full = about(key)["hours"]
    return max(.5, full / 2) if found["status"] == "partly" else full


def tasks(checks: list[dict], findings: dict[str, dict], answers: dict[str, dict], start: date, per_week: float) -> list[dict]:
    groups: dict[str, dict] = {}
    for c in checks:
        found, a = findings[c["key"]], answers.get(c["key"]) or {}
        if not is_open(a.get("state", ""), found):
            continue
        g = groups.setdefault(about(c["key"])["product"], {"product": about(c["key"])["product"], "keys": [], "hours": 0.0, "criteria": set(), "owner": "", "due": "", "drafts": 0, "decided": 0})
        g["keys"].append(c["key"])
        g["criteria"].add(c["no"])
        g["hours"] += hours_left(c["key"], found)
        g["drafts"] += c["key"] in clauses() and about(c["key"])["kind"] in ("rule", "notice")
        g["decided"] += a.get("state") == "ng"
        g["owner"] = g["owner"] or a.get("owner", "")
        g["due"] = min(filter(None, (g["due"], a.get("due", ""))), default="")
    left, order, done = dict(groups), [], set()
    while left:
        ready = [k for k in left if all(x not in left for x in AFTER.get(k, ()))] or list(left)
        k = max(ready, key=lambda x: (len(left[x]["criteria"]) / left[x]["hours"], x))
        order.append(left.pop(k))
        done.add(k)
    day, used = start, 0.0
    for g in order:
        begin = used
        used += g["hours"]
        g["criteria"] = len(g["criteria"])
        g["from"] = (day + timedelta(days=int(begin / per_week * 7))).isoformat()
        g["to"] = (day + timedelta(days=max(1, -(-used * 7 // per_week)))).isoformat()
    return order


def summary(checks: list[dict], findings: dict[str, dict], answers: dict[str, dict], start: date, target: date | None, per_week: float) -> dict:
    """The figures for the plan. ``fits``: does the work end before the target day?"""
    todo = tasks(checks, findings, answers, start, per_week)
    total = sum(t["hours"] for t in todo)
    end = date.fromisoformat(todo[-1]["to"]) if todo else start
    weeks = max(0.0, (target - start).days / 7) if target else 0
    return {"tasks": todo, "hours": total, "start": start.isoformat(), "end": end.isoformat(), "target": target.isoformat() if target else "", "per_week": per_week,
            "fits": not target or end <= target, "needed_per_week": round(total / weeks, 1) if target and weeks > 0 else None}


def drafts(checks: list[dict], findings: dict[str, dict], answers: dict[str, dict]) -> dict[str, list[dict]]:
    """product -> clauses that could close the gaps. Text with ［ ］ has to be decided by the company."""
    out: dict[str, list[dict]] = {}
    for c in checks:
        if is_open((answers.get(c["key"]) or {}).get("state", ""), findings[c["key"]]) and c["key"] in clauses():
            out.setdefault(about(c["key"])["product"], []).append({"key": c["key"], "no": c["no"], "text": clauses()[c["key"]]})
    return out
