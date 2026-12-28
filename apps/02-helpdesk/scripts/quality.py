"""Measures HelpDesk AI with the messages in tests/material, graded by code.

    python scripts/quality.py messages a [1-45]      emergencies and categories: the rules alone, and the rules with the model
    python scripts/quality.py questions a [1-14]     questions about the sample manuals: is the right thing in the answer?
    python scripts/quality.py drafts own [1-4]       manuals and replies that the model drafts from the sample, to be read by a person

Sets a and b were written by somebody who did not know the program. Set a was used to tune the rules and the prompts, set b only for the numbers in the README.
Set own was written together with the rules. MODEL=qwen3.5-4b takes this model instead of the one in the settings. Without a model only the rules are measured.
"""
import json
import os
import re
import sys
import time
from pathlib import Path

from ai_core.core import Core
from helpdesk import drafts, insight, triage, urgent
from helpdesk.consult import consult, reply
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
    sorted_ = [(r, g) for r, g in calm if r["category"]]
    print(f"category: {sum(g['category'] == r['category'] for r, g in sorted_)} of {len(sorted_)}")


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


def drafted(core: Core, rows: list[dict]) -> None:
    desk = Desk()
    for group in insight.report(desk, 10)["repeated"]:
        started, m = time.perf_counter(), drafts.make(core, desk, [t["id"] for t in group["tickets"]])
        print(f"=== {time.perf_counter() - started:.0f}s from {group['count']} replies: {m['title']}\n{m['body']}\nnot in the replies: {m['info']['doubtful']} {m['info']['unknown_numbers']}  without AI: {m['info']['reason']}\n", flush=True)
        desk.delete_manual(m["id"])
    for r in rows:
        started, ticket = time.perf_counter(), desk.create(r["text"], None, "other")["id"]
        events = list(reply(core, desk, ticket))
        desk.delete(ticket)
        print(f"--- {time.perf_counter() - started:.0f}s {r['text']}\n{''.join(e['text'] for e in events if e['type'] == 'delta')}\n{ {k: v for k, v in events[-1].items() if k in ('type', 'ok', 'unsupported', 'unknown_numbers')} }\n", flush=True)


def main() -> None:
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    what, which = sys.argv[1], sys.argv[2]
    rows = [json.loads(line) for line in (MATERIAL / f"{what}_{which}.jsonl").read_text(encoding="utf-8").splitlines()]
    first, last = map(int, sys.argv[3].split("-")) if len(sys.argv) > 3 else (1, len(rows))
    core = Core("helpdesk")
    model = os.environ.get("MODEL") or core.settings["fast_model"]
    if model:
        core.runtime.start(model)
        triage.warm_up(core.runtime)
    {"messages": messages, "questions": questions, "drafts": drafted}[what](core, rows[first - 1:last])
    print(model or "without a model")
    core.close()


if __name__ == "__main__":
    main()
