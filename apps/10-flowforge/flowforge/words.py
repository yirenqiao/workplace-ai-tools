"""Texts that end up inside files (headings of a sum, names of samples) come from the language files too, so a new language is one new file."""
from __future__ import annotations

from collections.abc import Callable
from functools import lru_cache
from pathlib import Path

from ai_core import i18n

LOCALES = Path(__file__).resolve().parent / "locales"


@lru_cache(maxsize=16)
def _bundle(lang: str) -> dict:
    return i18n.bundle(lang, LOCALES)


def of(lang: str) -> Callable[..., str]:
    def say(key: str, **params) -> str:
        text = _bundle(lang)[key]
        for name, value in params.items():
            text = text.replace(f"{{{name}}}", str(value))
        return text
    return say


def known(lang: str) -> str:
    return lang if lang in {x["code"] for x in i18n.languages(LOCALES)} else i18n.DEFAULT
