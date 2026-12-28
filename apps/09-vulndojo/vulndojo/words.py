"""The Japanese texts of the report come from the same file as the texts of the screens."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=8)
def _texts(lang: str) -> dict:
    return json.loads((Path(__file__).resolve().parent / "locales" / f"{lang}.json").read_text(encoding="utf-8"))


def say(key: str, lang: str = "ja", **params) -> str:
    text = _texts(lang).get(key, key)
    for k, v in params.items():
        text = text.replace(f"{{{k}}}", str(v))
    return text
