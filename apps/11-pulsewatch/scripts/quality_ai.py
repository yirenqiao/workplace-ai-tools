"""Does the language model help? Gives it the same outages as quality.py, exactly as the program would, and counts what comes back.

    python scripts/quality_ai.py tests/records/b.json [answers.json] [en|ja|zh] [1-5: which companies]      (a model has to be set up in the program; takes about 20 seconds per outage)
"""
from __future__ import annotations

import json
import sys
import time
from collections import Counter
from pathlib import Path

from ai_core.core import Core
from pulsewatch import ai, cause
from pulsewatch.desk import when_ts
from quality import past_of

LANG = sys.argv[3] if len(sys.argv) > 3 else "en"
first, last = (int(x) for x in (sys.argv[4] if len(sys.argv) > 4 else "1-99").split("-"))
core = Core("pulsewatch")
core.runtime.start(core.settings["fast_model"], has_gpu=False)
total, log = Counter(), []
for company in json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))["companies"][first - 1:last]:
    depends, past = {s["name"]: s["depends_on"] for s in company["services"]}, past_of(company)
    for o in company["outages"]:
        failure = {"service": o["service"], "started_at": o["started_at"], "symptom": o["symptom"], "text": o["error_text"]}
        r = cause.judge(failure, o["changes"], depends, past)
        texts = {c["id"]: c for c in o["changes"]}
        for c in r["candidates"]:
            c["change"] = {"target": texts[c["id"]]["target"], "code": "", "text": texts[c["id"]]["text"]}
        top = r["candidates"][0] if r["found"] else None
        alike = cause.similar(failure | {"changed": top["change"]["text"] if top else ""}, past, top["kind"] if top else "")
        known = {p["id"]: {"id": p["id"], "members": [{"name": p["service"], "symptom": p["symptom"]}], "cause": {"text": p["cause"]}, "facts": {"fix": p["fix"]}, "start": when_ts(p["started_at"])} for p in past}
        back = {**r, "root": {"name": o["service"], "symptom": o["symptom"], "text": o["error_text"]}, "similar": [{**s, "case": known[s["id"]]} for s in alike]}
        started = time.time()
        said = ai.weigh(core.gateway, {}, back, LANG)
        total["seconds"] += round(time.time() - started)
        total["outages"] += 1
        rule = r["found"] and r["candidates"][0]["id"] in o["answer"] or not r["found"] and not o["answer"]
        total["rules_right"] += rule
        if said["dropped"]:
            total[f"dropped_{said['dropped']}"] += 1
        else:
            right = said["pick"] in o["answer"] if o["answer"] else said["pick"] == 0
            total["ai_right"] += right
            total["ai_right_with_cause"] += right and bool(o["answer"])
            total["ai_nothing_right"] += right and not o["answer"]
            total["both_same"] += said["same"]
            total["both_same_right"] += said["same"] and right
            total["differs_ai_right"] += not said["same"] and right
            total["differs_rules_right"] += not said["same"] and rule
        log.append({"id": o["id"], "answer": o["answer"], "said": {k: said.get(k) for k in ("pick", "why", "look", "dropped")}, "rules": r["candidates"][0]["id"] if r["found"] else 0})
        print(dict(total), flush=True)
Path(sys.argv[2] if len(sys.argv) > 2 else "quality_ai.json").write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")
core.close()
