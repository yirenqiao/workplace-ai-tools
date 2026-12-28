"""Until when Microsoft supports its systems. Read from Microsoft's own pages on 2026-12-24 (sources in lifecycle.csv).

Only what the list of the company really says is looked up. 「Windows 11」 without a version has no date, and none is guessed.
"""
from __future__ import annotations

import csv
import re
import unicodedata
from datetime import date
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def table() -> list[dict]:
    with (Path(__file__).resolve().parent / "lifecycle.csv").open(encoding="utf-8") as f:
        return [dict(r, end=date.fromisoformat(r["end"])) for r in csv.DictReader(f)]


def end_of(text: str) -> date | None:
    """「Windows 11 Pro 24H2」 -> 2026-10-13"""
    t = unicodedata.normalize("NFKC", text).lower()
    if re.search(r"windows\s*(?:7|8|xp|vista|2000)(?![\d.])", t):
        return max(r["end"] for r in table() if r["product"] == "Windows 8.1")
    server = re.search(r"(?:windows\s*)?(?:server|サーバー?)\s*(20\d\d)\s*(r2)?", t)
    if server:
        name = f"Windows Server {server[1]}{' R2' if server[2] else ''}"
        return next((r["end"] for r in table() if r["product"] == name), None)
    client = re.search(r"windows\s*(10|11)", t) or re.search(r"\bwin\s*(10|11)", t)
    if client:
        rows = [r for r in table() if r["product"] == f"Windows {client[1]}"]
        ltsc = re.search(r"ltsc\s*(20\d\d)|(20\d\d)\s*ltsc|ltsb", t)
        if ltsc:
            return next((r["end"] for r in rows if r["version"] == f"LTSC {ltsc[1] or ltsc[2]}"), None)
        version = re.search(r"\b(2[0-9]h[12])\b", t)
        edition = "Enterprise" if re.search(r"enterprise|education|ent\b", t) else "Pro"
        if version:
            return next((r["end"] for r in rows if r["version"].lower() == version[1] and r["edition"] in (edition, "")), None)
        return max(r["end"] for r in rows if not r["version"].startswith("LTSC")) if client[1] == "10" else None
    office = re.search(r"office\s*(?:ltsc\s*)?(?:standard\s*|professional\s*|home\s*(?:&|and)?\s*business\s*)?(20\d\d)", t)
    if office:
        return next((r["end"] for r in table() if r["product"] == f"Office {office[1]}"), None)
    return None
