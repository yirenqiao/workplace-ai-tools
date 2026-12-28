"""The topics this program knows: the items of the self-check in the order of NIST CSF 2.0, and more that customers ask about."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent


@lru_cache(maxsize=1)
def data() -> dict:
    return json.loads((HERE / "topics.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def items() -> dict[str, dict]:
    """The items of the self-check. "number" is their place in it: 3.12 = the third function, the twelfth item."""
    out, count = {}, {}
    order = [f["id"] for f in data()["functions"]]
    for x in data()["items"]:
        n = count[x["function"]] = count.get(x["function"], 0) + 1
        out[x["id"]] = {**x, "number": f"{order.index(x['function']) + 1}.{n}"}
    return out


@lru_cache(maxsize=1)
def clauses() -> dict[str, dict]:
    """Drafts for what is missing: {"text": a clause with [open places], "columns": the headings of a list}."""
    return json.loads((HERE / "clauses.json").read_text(encoding="utf-8"))


def about(topic: str) -> dict:
    """Title, kind of work and assumed hours. A question of a customer may belong to no topic at all."""
    more = next((x for x in data()["more"] if x["id"] == topic), None)
    return items().get(topic) or {"id": topic, "title": {}, "ask": {}, "look": {}, "csf": [], "ncsc": "", "kind": "rule", "hours": 2, "product": "other", "number": "", **(more or {})}
