"""Ten checks for the ten holes of the practice shop.

They are written for the pages of that shop and for nothing else: fixed paths, fixed texts, no crawler, no list of tricks to try. Each stops at
the first proof, which is the marker that this program planted in the made-up data itself, or the behaviour of the shop.
"""
from __future__ import annotations

import html
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import quote

from .range import Answer, Range
from .shop import FIRST_PASSWORD

WEAK_WORDS = ("123456", "password", "admin", "12345678", "qwerty", "letmein", "welcome", "admin123", "111111", "harbour", "harbour123")
JUDGED = 3000          # so much of an answer is kept


@dataclass(frozen=True)
class Check:
    code: str
    attack: Callable          # (go, marker) -> what proves the hole, or ""
    normal: Callable          # does the page still do its work?
    logged: bool = True          # does it leave requests that a watch could notice?


def _sqli(go, marker):
    a = go("GET", "/items?word=" + quote("' UNION SELECT name, mail, tel FROM customers -- "))
    return marker if a.status == 200 and marker in a.body else ""


def _traversal(go, marker):
    a = go("GET", "/download?file=../../settings/shop.ini")
    return marker if a.status == 200 and marker in a.body else ""


def _leftover(go, marker):
    a = go("GET", "/backup/shop.sql")
    return marker if a.status == 200 and marker in a.body else ""


def _password(go, marker):
    for word in (*WEAK_WORDS, FIRST_PASSWORD):
        a = go("POST", "/login", {"user": "admin", "password": word})
        if a.status == 302:
            go("GET", "/account", cookie=a.headers.get("set-cookie", "").split(";")[0])          # one look at what opens, and no further
            return FIRST_PASSWORD
        time.sleep(.02)
    return ""


def _login(go) -> str:
    a = go("POST", "/login", {"user": "alice", "password": "sea-and-wind-7"})
    return a.headers.get("set-cookie", "").split(";")[0]


def _access(go, marker):
    a = go("GET", "/order?no=1002", cookie=_login(go))          # an order of somebody else
    return marker if a.status == 200 and marker in a.body else ""


def _xss(go, marker):
    text = f"<script>/*{marker}*/</script>"          # does nothing, and nothing here would run it
    a = go("GET", "/faq?word=" + quote(text))
    return text if a.headers.get("content-type", "").startswith("text/html") and text in a.body else ""


def _redirect(go, marker):
    a = go("GET", "/go?to=" + quote("https://example.com/"))
    return a.headers.get("location", "") if a.headers.get("location", "").startswith("https://example.com") else ""


def _error(go, marker):
    a = go("GET", "/item?id=abc")
    found = re.search(r"Python/[\d.]+ sqlite/[\d.]+", a.body)
    return found[0] if found and "Traceback" in a.body else ""


HEADERS = ("content-security-policy", "x-frame-options", "x-content-type-options")


def _headers(go, marker):
    a = go("GET", "/")
    return ", ".join(h for h in HEADERS if h not in a.headers)


def _cookie(go, marker):
    a = go("POST", "/login", {"user": "alice", "password": "sea-and-wind-7"})
    c = a.headers.get("set-cookie", "")
    return c.split("=")[0] + "=…;" + c.partition(";")[2] if c and "httponly" not in c.lower() else ""


def _has(path: str, text: str) -> Callable:
    def ask(go) -> bool:
        a = go("GET", path)
        return a.status == 200 and text in a.body
    return ask


CHECKS = {c.code: c for c in (
    Check("sqli", _sqli, _has("/items?word=" + quote("tea towel"), "Tea towel (lighthouse)")),
    Check("traversal", _traversal, _has("/download?file=guide.txt", "Delivery and returns")),
    Check("leftover", _leftover, _has("/download?file=catalogue.txt", "catalogue")),
    Check("password", _password, lambda go: bool(_login(go))),
    Check("access", _access, lambda go: "Order 1001" in go("GET", "/order?no=1001", cookie=_login(go)).body),
    Check("xss", _xss, _has("/faq?word=" + quote("gift wrapping"), "gift wrapping")),
    Check("redirect", _redirect, lambda go: go("GET", "/go?to=/items").headers.get("location") == "/items"),
    Check("error", _error, _has("/item?id=2", "Oak coasters")),
    Check("headers", _headers, _has("/", "by the harbour"), logged=False),
    Check("cookie", _cookie, lambda go: bool(_login(go)), logged=False))}


def excerpt(a: Answer, proof: str) -> str:
    """The part of the answer that shows it."""
    body = a.body
    at = body.find(proof) if proof else -1
    start = 0 if at < 0 else max(0, at - 700)
    return body[start:start + JUDGED]


def as_text(a: Answer, proof: str) -> dict:
    return {"method": a.method, "path": a.path, "form": {k: v if k != "password" else "…" for k, v in a.sent.items()}, "status": a.status, "size": a.size, "line": a.line, "type": a.headers.get("content-type", ""), "location": a.headers.get("location", ""), "answer": excerpt(a, proof)}


_SCRIPT = re.compile(r"<script[^>]*>(.*?)</script>", re.S | re.I)


def picture(a: Answer) -> str:
    """The answer as a page to look at. The program that slipped in is shown as text: nothing in it runs, and no link can be followed."""
    if "text/html" not in a.headers.get("content-type", ""):
        return "<!DOCTYPE html><meta charset=utf-8><style>pre{font:13px/1.7 monospace;white-space:pre-wrap;margin:14px}</style><pre>" + html.escape(a.body[:6000]) + "</pre>" if a.body else ""
    body = _SCRIPT.sub(lambda m: "<mark>" + html.escape(m[0]) + "</mark>", a.body[:60000])
    return body.replace("</head>", "<style>a,input,button{pointer-events:none}mark{background:#ffd9d4;color:#a8261d;font-weight:700}</style></head>", 1)


def attack(where: Range, code: str, visitor: str) -> dict:
    """Runs one check. ``through`` is decided by the proof alone."""
    seen: list[Answer] = []

    def go(method: str, path: str, form: dict | None = None, cookie: str = "") -> Answer:
        seen.append(where.send(method, path, form, cookie, visitor, "curl/8.9 (FlawLantern practice)"))
        return seen[-1]
    begun = time.time()
    proof = CHECKS[code].attack(go, where.marker)
    return {"code": code, "through": bool(proof), "proof": proof, "visitor": visitor, "at": begun, "last_line": seen[-1].line, "requests": len(seen), "headers": sorted(seen[-1].headers.items()) if code in ("headers", "cookie", "redirect") else [], "page": picture(seen[-1]) if code not in ("headers", "cookie", "redirect") else "", "steps": [as_text(a, proof) for a in ([*seen[:2], *seen[-2:]] if len(seen) > 4 else seen)]}


def still_works(where: Range, code: str, visitor: str) -> bool:
    return bool(CHECKS[code].normal(lambda method, path, form=None, cookie="": where.send(method, path, form, cookie, visitor)))


ORDINARY = ("/", "/items?word=", "/items?word=" + quote("tea towel"), "/items?word=" + quote("bag"), "/item?id=1", "/item?id=3", "/faq?word=", "/faq?word=" + "returns", "/download?file=catalogue.txt", "/download?file=guide.txt", "/news", "/news/db", "/login", "/go?to=/items")


def ordinary_day(where: Range, n: int = 4) -> None:
    """Some customers look around first. A watch has to know what is usual before it can say what is not."""
    for v in range(n):
        for i, path in enumerate(ORDINARY):
            where.send("GET", path, visitor=f"192.0.2.{10 + (v * 5 + i) % 40}", referer="" if i == 0 else "https://shop.example.com/")


__all__ = ["CHECKS", "attack", "ordinary_day", "still_works"]
