"""Locale files. Adding a language = adding one file.

ai-core has its own ``locales/<lang>.json`` and every app has one too. An app may put the shared
texts into its own file as well, so one new file in the app is enough for a new language.
"""
from __future__ import annotations

import json
from pathlib import Path

DEFAULT = "en"
_CORE = Path(__file__).resolve().parent / "locales"


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def languages(app_dir: Path | None = None) -> list[dict]:
    codes = sorted({p.stem for p in (app_dir or _CORE).glob("*.json")}, key=lambda c: (c != DEFAULT, c != "ja", c))
    name = lambda c: next((n for d in (app_dir or _CORE, _CORE) if (n := _read(d / f"{c}.json").get("language.name"))), c)          # noqa: E731
    return [{"code": c, "name": name(c)} for c in codes]


def bundle(lang: str, app_dir: Path | None = None) -> dict:
    """All texts of one language. Missing keys fall back to English instead of showing a key."""
    if not lang.replace("-", "").isalnum():
        lang = DEFAULT
    texts: dict = {}
    for code in (DEFAULT, lang):
        texts.update(_read(_CORE / f"{code}.json"))
        if app_dir:
            texts.update(_read(app_dir / f"{code}.json"))
    return texts


def text(lang: str, key: str, app_dir: Path | None = None, **params) -> str:
    value = bundle(lang, app_dir).get(key, key)
    for name, param in params.items():
        value = value.replace("{" + name + "}", str(param))
    return value
