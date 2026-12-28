"""Reads a report of ZAP: the template "traditional-json-plus" (with requests and answers), and "traditional-json", where most has to stay open."""
from __future__ import annotations

import json
import re

from ai_core.errors import AIError

from .triage import Case

MAX_BYTES, MAX_CASES, MAX_BODY = 60 * 1024 ** 2, 20000, 60_000


def _text(v) -> str:
    return v if isinstance(v, str) else "" if v is None else str(v)


def _number(v) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def read(raw: bytes) -> tuple[dict, list[Case]]:
    """({"tool", "version", "at", "sites"}, cases)"""
    if len(raw) > MAX_BYTES:
        raise AIError("report_too_big", mb=MAX_BYTES // 1024 ** 2)
    try:
        d = json.loads(raw.decode("utf-8-sig"))
        sites = d["site"] if isinstance(d["site"], list) else [d["site"]]
        about = {"tool": "ZAP", "version": _text(d.get("@version"))[:20], "at": _text(d.get("created") or d.get("@generated"))[:40], "sites": [_text(s.get("@name"))[:200] for s in sites]}
        cases = []
        for s in sites:
            for a in s.get("alerts") or []:
                for n, i in enumerate(a.get("instances") or [], 1):
                    head = _text(i.get("response-header")).replace("\r\n", "\n").split("\n")
                    m = re.match(r"HTTP/[\d.]+\s+(\d{3})", head[0])
                    pairs = [(k.strip().lower(), v.strip()) for k, colon, v in (x.partition(":") for x in head[1:]) if colon]
                    plugin = re.sub(r"\D.*", "", _text(a.get("pluginid"))) or "0"
                    cases.append(Case(plugin, _text(a.get("alertRef")) or plugin, _text(a.get("name") or a.get("alert"))[:200], _number(a.get("riskcode")), _number(a.get("confidence")), _text(a.get("cweid")), _text(i.get("method"))[:10], _text(i.get("uri"))[:4000], _text(i.get("param"))[:200], _text(i.get("attack"))[:4000], _text(i.get("evidence"))[:4000],
                                      _text(i.get("otherinfo"))[:4000], _text(i.get("request-header"))[:8000], _text(i.get("request-body"))[:8000], int(m[1]) if m else 0, pairs, _text(i.get("response-body"))[:MAX_BODY], _text(i.get("id")) or f"{plugin}-{n}"))
                    if len(cases) > MAX_CASES:
                        raise AIError("report_too_big", mb=MAX_BYTES // 1024 ** 2)
    except (UnicodeDecodeError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise AIError("report_unread") from exc
    return about, cases
