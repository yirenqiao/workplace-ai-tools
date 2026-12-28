"""An invented company, so that everything can be tried at once. The days are counted from today."""
from __future__ import annotations

import json
import random
import secrets
from datetime import datetime, timedelta
from pathlib import Path

from ai_core.errors import AIError

from . import APP
from .ask import context
from .library import Library
from .memory import LOG_DAYS, Memory, _now, passage_id

DATA = json.loads((Path(__file__).resolve().parent / "sample_data/samples.json").read_text(encoding="utf-8"))
MODEL = "claude-opus-5-6"


def load(memory: Memory, library: Library, now: datetime | None = None) -> None:
    remove(memory, library)
    now = now or _now()
    ago = lambda days: now - timedelta(days=days)          # noqa: E731
    rows: dict[str, list[dict]] = {}
    for d in DATA["docs"]:
        # the day of a sample is in the past, also for "this text is new"
        for r in library.rows({"id": "", "title": d["title"], "text": d["text"], "readers": d["readers"]}):
            memory._put([(f"p:{r['id']}", ago(d["days_ago"]).isoformat().encode())])
        rows[d["key"]] = library.rows(library.save(d["title"], d["text"], d["readers"], when=ago(d["days_ago"]), sample=True)["doc"])
    for a in DATA["answers"]:
        sources = []
        for key, heading in a["from"]:
            found = next((r for r in rows[key] if r["heading"] == heading), None)
            if not found:          # quoted from a version that is gone
                found = {**rows[key][0], "heading": heading, "text": a["old_text"], "id": passage_id(rows[key][0]["doc"], heading, a["old_text"])}
            sources.append(found)
        eid = memory.remember(APP, a["question"], a["text"], lang=a["lang"], context=context(a["lang"]), sources=sources, seen=sources, cited=[1], level=sources[0]["level"], model=a.get("model", MODEL), place=a.get("place", "external"),
                              tokens_in=a["in"], tokens_out=a["out"], seconds=a["seconds"], when=ago(a["days_ago"]), sample=True)
        if a.get("stale_days_ago") and eid:
            e = memory.entry(eid)
            memory._save(e | {"state": "stale", "stale_at": ago(a["stale_days_ago"]).isoformat(), "stale_why": "source_changed"}, [(memory._vector_key(e), None)])
    dice, log = random.Random(13), []
    for day in range(29, -1, -1):
        for h in DATA["history"]["rows"]:
            weekend = ago(day).weekday() > 4
            for _ in range(0 if weekend else max(0, h["per_day"] + dice.randint(-2, 2))):
                at = ago(day).replace(hour=9, minute=0) + timedelta(minutes=dice.randint(0, 520))
                if at < now:
                    log.append((at, {"app": h["app"], "kind": "hit", "how": dice.choice(["exact", "exact", "same"]), "question": h["question"], "old": h["question"], "model": h["model"], "place": "external", "in": round(h["in"] * dice.uniform(.85, 1.15)), "out": round(h["out"] * dice.uniform(.8, 1.2)), "counted": True,
                                     "waited": round(h["waited"] * dice.uniform(.8, 1.2), 1), "asked_at": (at - timedelta(days=dice.randint(1, 9))).isoformat()}))
            for _ in range(0 if weekend else h["per_day"] // 2):
                at = ago(day).replace(hour=9, minute=0) + timedelta(minutes=dice.randint(0, 520))
                if at < now:
                    log.append((at, {"app": h["app"], "kind": "none", "how": "", "question": ""}))
    for r in DATA["history"]["refused"]:
        log.append((ago(r["days_ago"]) - timedelta(minutes=dice.randint(5, 200)), {"app": r["app"], "kind": "none", "how": r["how"], "question": r["question"], "old": r["old"], "differs": r.get("differs", []), "asked_at": ago(r["days_ago"] + 12).isoformat()}))
    memory._put([(memory._log_key(at, secrets.token_hex(3)), {"at": at.isoformat(), "score": 1, "ms": round(dice.uniform(12, 40), 1), "sample": True, **row}, LOG_DAYS) for at, row in log])


def remove(memory: Memory, library: Library) -> None:
    memory.remove_samples()
    for d in library.docs():
        if d.get("sample"):
            try:
                library.remove(d["id"])
            except AIError:
                pass
