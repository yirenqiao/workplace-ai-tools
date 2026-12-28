"""Do two questions ask for exactly the same thing? Plain rules, no AI.

Vectors find questions that look alike, but they cannot tell "3 days" from "4 days" or "may" from "must": such pairs are often
nearer to each other than two honest rewordings. So a vector only proposes. The rules decide, and they say no when in doubt.
Every language has rules of its own: english.py, and japanese_chinese.py for the other two languages of the screen.
"""
from __future__ import annotations

from datetime import date
from functools import lru_cache

from . import english, japanese_chinese
from .literal import language, normal  # noqa: F401


@lru_cache(maxsize=4096)
def read(question: str, lang: str, today: date, fiscal: int = 4) -> dict:
    """Takes a question apart. The parts differ from language to language; "times" (what "last month" means on this day) is in all of them."""
    return english.read(question, today, fiscal) if lang == "en" else japanese_chinese.read(question, lang, today, fiscal)


def compare(a: dict, b: dict) -> dict:
    """{"same", "hard": [what forbids it], "soft": [what a person has to decide], "words": [only in a, only in b]}"""
    if a["lang"] != b["lang"]:
        return {"same": False, "hard": ["language"], "soft": [], "words": [[], []]}
    return (english if a["lang"] == "en" else japanese_chinese).compare(a, b)
