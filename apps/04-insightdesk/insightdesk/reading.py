"""What the two rule sets, words_en.py and words_ja.py, hand over to plan.py."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date


@dataclass
class Reading:
    plan: dict                  # what the words themselves say
    assumed: bool               # no word of the question named a figure
    remaining: Callable[[dict, list[str]], tuple[list[str], list[str]]]        # (plan, words understood since) -> words that ended up nowhere, those of them that the model may be asked about


def date_column(item: dict) -> str:
    return next((c["name"] for c in item["columns"] if c["kind"] == "date"), "")


def grain_for(period: dict | None) -> str:
    """How fine a line over time should be."""
    if not period:
        return "month"
    days = (date.fromisoformat(period["end"]) - date.fromisoformat(period["start"])).days
    return "day" if days <= 45 else "week" if days <= 100 else "month"
