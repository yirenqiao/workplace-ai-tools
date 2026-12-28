"""Measures HelpDesk AI with the messages in tests/material, graded by code.

    python scripts/quality.py messages a [1-45]      emergencies and categories: the rules alone, and the rules with the model
    python scripts/quality.py questions a [1-14]     questions about the sample manuals: is the right thing in the answer?

MODEL=qwen3.5-4b takes this model instead of the one in the settings. Set a was used to tune the rules and the prompts, set b only once, for the numbers in the README. Without a model only the rules are measured.
"""
import json
import os
import re
import sys
import time
from pathlib import Path

from ai_core.core import Core
from helpdesk import triage, urgent
from helpdesk.consult import consult
from helpdesk.desk import Desk

MATERIAL = Path(__file__).resolve().parents[1] / "tests" / "material"


def messages(core: Core, rows: list[dict]) -> None:
    seen = []
    for r in rows:
        started = time.perf_counter()
        rule, model = (urgent.find(r["text"]) or {}).get("kind", ""), triage.by_model(core.gateway, r["text"]) or {"urgent": "", "category": ""}
        by_rules = triage.by_rules(r["text"])
        got = {"rule": rule, "both": rule or model["urgent"], "category": model["category"] or by_rules if by_rules == "other" else by_rules}
        seen.append((r, got))
        right = bool(got["both"]) == (r["kind"] != "none") and got["category"] == (r["category"] or got["category"])
        print(f"{'OK ' if right else 'NG '} {time.perf_counter() - started:5.1f}s  {r['kind']}/{r['category']}  rules: {rule or '-'}  model: {model['urgent'] or '-'}/{model['category']}  |  {r['text'][:110]}", flush=True)
    bad, calm = [(r, g) for r, g in seen if r["kind"] != "none"], [(r, g) for r, g in seen if r["kind"] == "none"]
    for way, name in (("rule", "rules alone"), ("both", "rules and model"))[:2 if core.gateway.local_ready() else 1]:
        print(f"{name}: {sum(bool(g[way]) for _, g in bad)} of {len(bad)} emergencies found ({sum(g[way] == r['kind'] for r, g in bad)} with the right card), {sum(bool(g[way]) for _, g in calm)} of {len(calm)} ordinary messages called an emergency")
    print(f"category: {sum(g['category'] == r['category'] for r, g in calm)} of {len(calm)}")


def questions(core: Core, rows: list[dict]) -> None:
    desk, good = Desk(), 0
    for r in rows:
        started, answer, last, ticket = time.perf_counter(), "", "", 0
        for event in consult(core, desk, r["text"], None):
            answer += event["text"] if event["type"] == "delta" else ""
            last = event["type"]
            ticket = event["id"] if last == "start" else ticket
        desk.delete(ticket)
        said = re.sub(r"\s+", " ", answer).lower()
        ok = last == "checked" and all(re.search(x, said, re.I) for x in r["expect"]) if r["manual"] else last == "not_found"
        good += ok
        print(f"{'OK ' if ok else 'NG '} {time.perf_counter() - started:5.1f}s  {r['text']}  ->  {last if last != 'checked' else said[:220]}", flush=True)
    print(f"answers: {good} of {len(rows)}")


def main() -> None:
    what, which = sys.argv[1], sys.argv[2]
    rows = [json.loads(line) for line in (MATERIAL / f"{what}_{which}.jsonl").read_text(encoding="utf-8").splitlines()]
    first, last = map(int, sys.argv[3].split("-")) if len(sys.argv) > 3 else (1, len(rows))
    core = Core("helpdesk")
    model = os.environ.get("MODEL") or core.settings["fast_model"]
    if model:
        core.runtime.start(model)
        triage.warm_up(core.runtime)
    {"messages": messages, "questions": questions}[what](core, rows[first - 1:last])
    print(model or "without a model")
    core.close()


if __name__ == "__main__":
    main()
