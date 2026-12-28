"""The texts of the report come from the same files as the texts of the screens."""
from __future__ import annotations

import datetime as dt
import re
from functools import lru_cache
from pathlib import Path

from ai_core import i18n

LANGS = ("en", "ja", "zh")


@lru_cache(maxsize=8)
def _texts(lang: str) -> dict:
    return i18n.bundle(lang, Path(__file__).resolve().parent / "locales")


def say(key: str, lang: str = "en", **params) -> str:
    """"{n} {n?alert was|alerts were} removed" -> "1 alert was removed", "3 alerts were removed"."""
    text = re.sub(r"\{(\w+)\?([^|{}]*)\|([^{}]*)\}", lambda m: m[2] if str(params.get(m[1])) == "1" else m[3], _texts(lang).get(key, key))
    for k, v in params.items():
        text = text.replace(f"{{{k}}}", str(v))
    return text


def day(iso: str, lang: str = "en") -> str:
    """"2026-12-14" -> "14 December 2026", for people who read English. ``iso`` may carry a time, or be something else, which stays as it is."""
    try:
        d = dt.date.fromisoformat(iso[:10])
    except ValueError:
        return iso
    return f"{d.day} {d:%B} {d.year}" if lang == "en" else iso[:10]
