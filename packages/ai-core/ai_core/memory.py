"""Optional: answers that StrataDB remembers for all apps. Off until a person switches an app on in StrataDB.

StrataDB then writes ``memory.json`` with its address and one key per app. Without that file nothing here does anything, and no
problem with StrataDB may ever reach the app: then the AI is asked, as always.
Only fingerprints of the texts are sent to it, never the texts. Everything stays on this PC.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
from urllib.parse import urlparse

import httpx

from .paths import data_dir


def _hash(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()[:32]


def _passages(hits: list[dict]) -> list[dict]:
    return [{"id": _hash(h["doc"], h["heading"], h["text"]), "level": h["level"]} for h in hits]


def _own_words(question: str) -> str:
    """Without the hints for the model that an app adds, such as （[1] が、質問にいちばん近い条文です。…）: the numbers change with every search."""
    return re.sub(r"\s*[（(]\[\d{1,2}\][^（）()]*[）)]\s*$", "", question) or question


def _call(app: str, path: str, body: dict) -> dict | None:
    try:
        there = json.loads((data_dir() / "memory.json").read_text(encoding="utf-8"))
        key, url = there["keys"][app], there["url"]
        if urlparse(url).hostname != "127.0.0.1":
            return None
        # the first question may start the small search model of StrataDB, which takes a few seconds
        with httpx.Client(trust_env=False, timeout=httpx.Timeout(12, connect=.5)) as http:
            r = http.post(url + path, json=body, headers={"X-Memory-Key": key})
        return r.json() if r.status_code == 200 else None
    except (OSError, ValueError, KeyError, TypeError, httpx.HTTPError):
        return None


def lookup(gateway, question: str, rules: str, hits: list[dict], lang: str) -> dict | None:
    """An old answer to exactly this question, made from texts that are all among ``hits``. Its source numbers are those of ``hits``."""
    now = _passages(hits)
    found = _call(getattr(gateway, "app", ""), "/memory/lookup", {"question": _own_words(question), "lang": lang, "context": _hash(rules), "passages": now})
    if not isinstance(found, dict) or not found.get("hit"):
        return None
    try:
        place = {p["id"]: n for n, p in enumerate(now, 1)}
        numbers = {n: place.get(i) for n, i in enumerate(found["sources"], 1)}
        if any(not numbers.get(int(n)) for n in re.findall(r"\[(\d{1,2})\]", found["text"])):
            return None
        return found | {"text": re.sub(r"\[(\d{1,2})\]", lambda m: f"[{numbers[int(m[1])]}]", found["text"])}
    except (KeyError, TypeError, AttributeError):
        return None


def remember(gateway, question: str, rules: str, hits: list[dict], lang: str, text: str, cited: list[int], route: dict, usage: dict, prompt: int, seconds: float) -> None:
    """In the background: the page has its answer already."""
    body = {"question": _own_words(question), "lang": lang, "context": _hash(rules), "passages": _passages(hits), "level": route.get("level", "internal"), "text": text, "cited": cited,
            "model": route.get("model", ""), "place": "external" if route.get("destination") == "external" else "local", "tokens_in": usage.get("prompt_tokens") or 0,
            "tokens_out": usage.get("completion_tokens") or 0, "prompt": prompt, "seconds": seconds}
    threading.Thread(target=_call, args=(getattr(gateway, "app", ""), "/memory/remember", body), daemon=True).start()


def forget(app: str, entry: str, log: str) -> bool:
    return _call(app, "/memory/forget", {"id": entry, "log": log}) is not None
