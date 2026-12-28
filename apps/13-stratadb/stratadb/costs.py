"""What an answer would have cost at a commercial API. Plain arithmetic: tokens / 1,000,000 x price x exchange rate."""
from __future__ import annotations

import json
import re
from pathlib import Path

TABLE = json.loads((Path(__file__).resolve().parent / "prices.json").read_text(encoding="utf-8"))
# what one US dollar costs, rounded: only an assumption for the first start, the user enters the rate of the day
RATES = {"GBP": .75, "USD": 1, "EUR": .86, "JPY": 150, "CNY": 7.1, "AUD": 1.5, "CAD": 1.4, "NZD": 1.7, "INR": 88, "SGD": 1.3, "HKD": 7.8, "CHF": .8}
MILLION = 1_000_000
# USD per 1,000,000 tokens for the invented models of the sample data
SAMPLE = {"large-model": {"in": 4, "out": 20}, "small-model": {"in": 2, "out": 10}}


def price(model: str, day: str = "", own: dict | None = None) -> dict | None:
    """{"id", "in", "out"} in USD; own = {model: {"in", "out"}} typed in by the user."""
    name = model.lower().removeprefix("models/")
    if own and model in own:
        return {"id": model, "from": "own", "in": own[model]["in"], "out": own[model]["out"]}
    if model in SAMPLE:
        return {"id": model, "from": "sample", **SAMPLE[model]}
    found = max((m for m in TABLE["models"] if name == m["id"] or name.startswith(m["id"]) and re.match(r"[-@](?:\d|preview|latest)", name[len(m["id"]):])), key=lambda m: len(m["id"]), default=None)
    if not found:
        return None
    later = found.get("later")
    now = later if later and day >= later["day"] else found
    return {"id": found["id"], "from": found["from"], "in": now["in"], "out": now["out"]}


def amount(tokens_in: int, tokens_out: int, p: dict, rate: float) -> float:
    return (tokens_in * p["in"] + tokens_out * p["out"]) / MILLION * rate


def tokens(text: str) -> int:
    """A rough count, only for when the API did not report one: Japanese and Chinese about 1 per character, others 1 per 4."""
    wide = sum(ch > "\u2e7f" for ch in text)
    return max(1, round(wide + (len(text) - wide) / 4)) if text else 0
