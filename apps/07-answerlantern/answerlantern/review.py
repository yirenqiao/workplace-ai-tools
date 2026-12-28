"""Looks at the finished answers the way a careful customer does, before they are sent.

Four points of view: complete, exact, in time, consistent. Everything here is plain code; every remark names the question it is
about and the reason.
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from ai_core.textindex import tokenize

from . import lifecycle
from .asked import _SPOKEN, limits
from .judge import MET, NO, NONE, PARTLY, YEAR, Material, unsure
from .reading import days, norm

VIEWS = ("complete", "exact", "timely", "consistent")
_EMPTY = re.compile(r"^(?:yes|no|ok|n/?a|tbc|tbd|to be confirmed|as (?:needed|required|appropriate|agreed)|see (?:above|policy|attached)|in progress|planned|unknown|various|done|partly|-+|\?+)[.! ]*$", re.I)
_HOLE = re.compile(r"\[[^\]]*\]|\bTODO\b|\bxx+\b|\?\?+|lorem ipsum", re.I)
_VERSION = re.compile(r"([A-Z][\w &'-]{3,50}?(?: [Pp]olicy| [Pp]rocedure| [Ss]tandard| [Hh]andbook| [Pp]lan| [Rr]ules)[\w &-]{0,30}?),? \(?(?:[Vv]ersion|v\.?) ?(\d+(?:\.\d+)*)\)?")
_BAD = {"low", "count", "expired", "says_no", "late", "late_removal", "concern", "shared"}


def look(form: dict, items: list[dict], findings: list[dict], answers: dict[str, dict], m: Material, target: date | None = None) -> list[dict]:
    """[{"view", "code", "n": question or -1, "params", "level": high / mid}]"""
    out: list[dict] = []

    def say(view: str, code: str, n: int, level: str = "mid", **params) -> None:
        out.append({"view": view, "code": code, "n": n, "level": level, "params": params})
    state = [(answers.get(x["key"]) or {}).get("state", "") for x in items]
    text = [norm((answers.get(x["key"]) or {}).get("text", "")).strip() for x in items]
    titles = {norm(p.title).lower() for p in m.papers} | {norm(re.sub(r"\.\w+$", "", p.name)).lower() for p in m.papers}

    # ---- complete
    open_ = [x["n"] for x, s in zip(items, state) if not s]
    if open_ and any(state):
        say("complete", "undecided", open_[0], count=len(open_), items=open_[:8])
    for x, f, s, t in zip(items, findings, state, text):
        if s and not t and (f["open"] and form["kind"] == "file" or s in ("partly", "no", "out")):
            say("complete", "no_text", x["n"], "high" if f["open"] else "mid")

    # ---- exact
    for x, f, s, t in zip(items, findings, state, text):
        n = x["n"]
        if not s:
            continue
        if hole := _HOLE.search(t):
            say("exact", "hole", n, "high", text=hole.group()[:30])
        elif t and f["open"] and _EMPTY.match(t):
            say("exact", "empty_words", n, "high", text=t[:30])
        elif t and s == "yes" and f["wants"] in _SPOKEN and not re.search(_SPOKEN[f["wants"]], t):
            say("exact", "not_said", n, what=f["wants"])
        if s == "yes" and f["status"] in (PARTLY, NO) and not unsure(f):
            code = f["why"][0][0] if f["why"] else "missing"
            say("exact", "evidence_short", n, "high" if code in _BAD or f["status"] == NO else "mid", why=f["why"][:2])
        elif s == "yes" and f["status"] == NONE and f["topic"] and m.papers:
            say("exact", "no_evidence", n, "high")
        for name, _ in _VERSION.findall(t):
            if titles and not any(norm(name).lower() in x or x in norm(name).lower() for x in titles):
                say("exact", "unknown_paper", n, text=name[:60])

    # ---- in time
    for x, f, s, t in zip(items, findings, state, text):
        if s not in ("yes", "partly"):
            continue
        last = date.fromisoformat(f["facts"]["last"]) if f["facts"].get("last") else None
        said = [d for d in days(t) if d > m.base + timedelta(days=1)]
        if said and re.search(r"\b(?:was|were|did|done|completed|tested|reviewed|held|took place)\b", t, re.I) and not re.search(r"\b(?:until|valid|next|by|expires?|planned|due)\b", t, re.I):
            say("timely", "future", x["n"], "high", day=min(said).isoformat())
        most = limits(x["text"]).get("age", YEAR) if form["kind"] == "file" else YEAR
        if last and s == "yes" and (m.base - last).days <= most and target and (target - last).days > most:
            say("timely", "will_expire", x["n"], day=last.isoformat(), target=target.isoformat(), until=(last + timedelta(days=int(most) - 1)).isoformat())
    if soon := _ends_soon(m, target or m.base + timedelta(days=90)):
        n = next((x["n"] for x, f in zip(items, findings) if f["topic"] in ("supported", "retire")), -1)
        say("timely", "support_ends", n, name=soon[0], day=soon[1].isoformat())
    for p in m.pcs:
        if (m.base - date.fromisoformat(p["checked"])).days > 60:
            say("timely", "pc_old", -1, name=p["name"], day=p["checked"])
            break

    # ---- consistent
    now = {norm(p.title).lower(): p for p in m.papers if p.version}
    for x, t in zip(items, text):
        for name, version in _VERSION.findall(t):
            p = next((p for k, p in now.items() if k == norm(name).strip().lower() or k in norm(name).lower()), None)
            if p and norm(p.version).lstrip("vV") != version:
                say("consistent", "old_version", x["n"], "high", paper=p.title, said=version, now=p.version)
    words = [frozenset(tokenize(norm(x["text"] if isinstance(x["text"], str) else ""))) for x in items]
    for i, x in enumerate(items):          # the same question twice, and two different answers
        for j in range(i):
            if form["kind"] == "file" and findings[i]["topic"] and findings[i]["topic"] == findings[j]["topic"] and state[i] and state[j] and state[i] != state[j] and findings[i]["open"] == findings[j]["open"] and len(words[i] & words[j]) >= 2:
                say("consistent", "two_answers", x["n"], "high", other=j)
                break
    by = {f["topic"]: (x, f, s) for x, f, s in reversed(list(zip(items, findings, state))) if f["topic"]}
    for x, f, s in zip(items, findings, state):
        if s == "out" and f["evidence"] and f["topic"] and f["status"] in (MET, PARTLY) and not f["facts"].get("not_here"):
            e = next((e for e in f["evidence"] if e["need"] != "concern"), f["evidence"][0])
            say("consistent", "out_but_found", x["n"], "high", paper=e["name"], text=e["quote"][:120])
        if f["before"] and s and f["before"]["state"] != s and "changed" not in {c for c, _ in f["before"]["stale"]}:
            say("consistent", "other_customer", x["n"], customer=f["before"]["customer"], said=f["before"]["state"])
    if "password-length" in by:
        x, f, s = by["password-length"]
        rule, real = f["facts"].get("rule"), [p["min_password"] for p in m.pcs if p.get("min_password") is not None and not p.get("server")]
        if rule and real and min(real) < rule:
            say("consistent", "rule_and_setting", x["n"], "high", rule=rule, setting=min(real), names=[p["name"] for p in m.pcs if p.get("min_password") == min(real)][:4])
    if "malware" in by:
        x, f, s = by["malware"]
        if f["facts"].get("devices") and f["facts"]["devices"] > f["facts"].get("rows", 0) > 0:
            say("consistent", "counts", x["n"], "high", ledger=f["facts"]["devices"], protected=f["facts"]["rows"])
    order = {"high": 0, "mid": 1}
    return sorted(out, key=lambda r: (VIEWS.index(r["view"]), order[r["level"]], r["n"]))


def _ends_soon(m: Material, until: date) -> tuple[str, date] | None:
    """The next system in the lists whose support ends before the answers are due (or in the next three months)."""
    found = [(e, first) for u in m.units if u.rows and not u.draft for x in u.rows if (e := lifecycle.end_of(norm(" ".join(x)))) and m.base <= e <= until for first in [next((c for c in x if c), "")]]
    return (min(found)[1], min(found)[0]) if found else None
