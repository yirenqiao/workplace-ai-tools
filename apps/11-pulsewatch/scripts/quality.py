"""How often does it find the right change? Runs over invented outages, written by an AI that never saw this program.

    python scripts/quality.py [tests/records/a.json tests/records/b.json] [-v]

a: used while the rules were written. b: was looked at only after the rules had stood still; the numbers of that first run are in the README.
ja/a.json and ja/b.json are the same in Japanese, from the first version of the program.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from pulsewatch import cause

KEYS = ("with_cause", "first", "first3", "silent", "last_change_first", "without_cause", "said_nothing_found", "false_strong", "similar", "similar_found", "similar_none", "similar_none_kept")


def past_of(company: dict) -> list[dict]:
    return [{**p, "text": p["error_text"]} for p in company["past"]]


def score(path: str | Path, talk: bool = False) -> dict:
    total = dict.fromkeys(KEYS, 0)
    for company in json.loads(Path(path).read_text(encoding="utf-8"))["companies"]:
        depends, past = {s["name"]: s["depends_on"] for s in company["services"]}, past_of(company)
        for o in company["outages"]:
            failure = {"service": o["service"], "started_at": o["started_at"], "symptom": o["symptom"], "text": o["error_text"]}
            r = cause.judge(failure, o["changes"], depends, past)
            order, found = [c["id"] for c in r["candidates"]], r["found"]
            good = True
            if o["answer"]:
                total["with_cause"] += 1
                total["silent"] += not found
                total["first"] += (good := found and order[0] in o["answer"])
                total["first3"] += found and bool(set(order[:3]) & set(o["answer"]))
                total["last_change_first"] += max(o["changes"], key=lambda c: c["at"])["id"] in o["answer"]          # the simplest guess: whatever came last
            else:
                total["without_cause"] += 1
                total["said_nothing_found"] += (good := not found)
                total["false_strong"] += found and r["candidates"][0]["level"] == "strong"
            top = next((c for c in o["changes"] if found and c["id"] == order[0]), None)
            alike = [s["id"] for s in cause.similar(failure | {"changed": top["text"] if top else ""}, past, top["kind"] if top else "")]
            if talk and bool(o["similar_past"]) != bool(set(alike) & set(o["similar_past"])):
                print("    similar:", o["id"], o["service"], o["symptom"], o["error_text"][:60], "| wanted", o["similar_past"], "shown", alike)
            elif talk and alike and not o["similar_past"]:
                print("    similar:", o["id"], "| none wanted, shown", alike)
            if o["similar_past"]:
                total["similar"] += 1
                total["similar_found"] += bool(set(alike) & set(o["similar_past"]))
            else:
                total["similar_none"] += 1
                total["similar_none_kept"] += not alike
            if talk and not good:
                print(o["id"], o["service"], o["symptom"], o["error_text"][:90], "| answer", o["answer"], "|", o["why"][:90])
                for c in r["candidates"][:4]:
                    print("    ", c["id"], c["points"], next(x["text"] for x in o["changes"] if x["id"] == c["id"])[:60], [(w["code"], w["points"]) for w in c["why"]])
    return total


if __name__ == "__main__":
    here = Path(__file__).resolve().parents[1] / "tests" / "records"
    for f in [a for a in sys.argv[1:] if a != "-v"] or (here / "a.json", here / "b.json"):
        print(f, "\n ", score(f, "-v" in sys.argv), "\n")
