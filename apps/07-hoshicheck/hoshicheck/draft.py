"""Drafts for the answers, made from the evidence. No AI: sentences, names, dates and numbers are copied.

A draft is written in English, like the papers and the questionnaires. "Yes" is proposed only when the papers show it completely.
"""
from __future__ import annotations

import re

from .judge import MET, NO, NONE, PARTLY, Material
from .reading import norm

# how customers name their choices, in the order in which they are looked for
_CHOICES = (
    ("out", r"\b(?:n/?a|not applicable|not relevant|does not apply|out of scope)\b"),
    ("partly", r"\b(?:part\w*|in progress|planned|some\w*|under way|ongoing|limited|mostly|to be improved)\b"),
    ("no", r"\b(?:no|not|non-?\w+|none|never|missing|absent|fail\w*|red)\b"),
    ("yes", r"\b(?:yes|fully|full|fulfilled|complian(?:t|ce)|in place|implemented|met|true|done|complete\w*|conform\w*|pass\w*|agree\w*|always|established|green)\b"),
)
LEAD = {"yes": "Yes.", "partly": "Partly.", "no": "No.", "out": "Not applicable."}


def meaning(choice: str) -> str:
    """"Partly fulfilled" -> partly, "Not in place" -> no"""
    said = norm(choice).strip().lower()
    if said in ("y", "n"):
        return {"y": "yes", "n": "no"}[said]
    return next((state for state, p in _CHOICES if re.search(p, said)), "")


def choose(state: str, choices: list[str]) -> str:
    """The customer's own word for a state. Empty when his list has none that fits: "partly" in a list of yes and no is left to a person."""
    return next((c for c in choices if meaning(c) == state), "")


def cite(m: Material, e: dict) -> str:
    """Access Policy (version 3.0), 4.2"""
    paper = m.by_id.get(e["doc"])
    if paper is None:
        return "check of the PCs"
    label = re.sub(r"\s*\(.*\)$", "", e["label"]) if re.match(r"\d", e["label"]) else e["label"]
    title = paper.cite()
    return title if not label or norm(label).lower() in norm(title).lower() or len(label) > 50 else f"{title}, {label}"


def _sentence(e: dict) -> str:
    if whole := re.fullmatch(r"([^:]+): .*\((\d+) rows\)", e["quote"], re.S):          # the evidence is a whole list
        return f"We keep a list of this: “{whole[1]}”, {whole[2]} {'entry' if whole[2] == '1' else 'entries'}."
    parts = e["quote"].split(" / ")          # one row of a list; the customer need not know whose row it is
    if len(parts) > 1 and all(": " in x for x in parts):
        parts = [x for x in parts if not re.match(r"(?:(?:full |first |last |sur)?name|employee|person|staff|user|attendee|who|signed)\b[^:]*:", x, re.I)] or parts
    text = re.sub(r"^\s*(?:[-*•▪◦]|\d{1,2}[.)])\s+", "", re.sub(r"\*\*|__", "", "; ".join(parts))).strip()
    return text if re.search(r"[.!?…]$", text) else text + "."


def make(item: dict, about: dict, found: dict, m: Material) -> dict:
    """{"state", "choice", "text", "group"}. group: "ready" to be confirmed, needs a "look", or "none" (no evidence)."""
    status, facts = found["status"], found["facts"]
    good = [e for e in found["evidence"] if e["need"] != "concern"]
    bad = [e for e in found["evidence"] if e["need"] == "concern"]
    unsure = status == PARTLY and all(code in ("one_sign", "only_similar") for code, _ in found["why"])          # it may well be a yes, and that is for a person to say
    state = "" if status == NONE or unsure else "no" if status == NO or facts.get("denied") else "yes" if status == MET else "partly"
    if "pcs" in facts:
        head = [f"{facts['pcs_ok']} of {facts['pcs']} checked computers are set this way."]
    else:
        head = []
    shown = [e for e in (good if status != NO else bad) if e["source"] != "pc"][:3 if about["open"] else 2]
    lines = head + [_sentence(e) for e in shown]
    text = "\n".join(dict.fromkeys(lines)) if state or unsure else ""
    return {"state": state, "choice": choose(state, item["choices"]) if state else "", "text": text, "sources": list(dict.fromkeys(cite(m, e) for e in shown)),
            "group": "none" if status == NONE else "ready" if status == MET else "look"}


def cells(item: dict, a: dict, sources: list[str], with_sources: bool) -> dict[str, str]:
    """What goes into the file for a confirmed answer: {place: text}."""
    text, source = a["text"].strip(), f"Source: {'; '.join(sources)}" if sources and with_sources and a["state"] != "out" else ""
    said = "\n".join(filter(None, (text, source)))
    if item["choices"]:
        choice = a["choice"] or choose(a["state"], item["choices"])
        return {k: v for k, v in ((item["answer"], choice), (item["comment"], said)) if k and v}
    lead = "" if item.get("open") or re.match(r"(?:yes|no|partly|not applicable|n/a)\b", text, re.I) else LEAD[a["state"]]
    if item["comment"]:
        return {k: v for k, v in ((item["answer"], f"{lead} {text}".strip()), (item["comment"], source)) if v}
    return {item["answer"]: f"{lead} {said}".strip()}


def gaps(found: dict) -> bool:
    return found["status"] in (PARTLY, NO, NONE)
