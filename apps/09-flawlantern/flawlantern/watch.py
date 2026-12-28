"""Does the watch notice the attack? Asked is BreachLantern (apps/08), which reads the log of the practice shop while it grows.

It is asked only on this PC, only on its own port, and only after a person has pressed the button that adds the log to it. When it is not
running, a small check of this app (``simple``) takes its place; the screen says so, because it sees less.
"""
from __future__ import annotations

import os
import re
import statistics
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote_plus

import httpx

from ai_core.errors import AIError

HOST = "127.0.0.1"


def port() -> int:
    """8772 is where BreachLantern runs; its --port can be told here. Only a number: the address stays this PC."""
    try:
        n = int(os.environ.get("BREACHLANTERN_PORT", "8772"))
    except ValueError:
        return 8772
    return n if 1024 <= n <= 65535 else 8772


class Sentinel:
    def __init__(self, log: Path):
        self.log = log

    def _call(self, method: str, path: str, body: dict | None = None, timeout: float = 4.0):
        try:
            with httpx.Client(trust_env=False, timeout=timeout) as c:
                r = c.request(method, f"http://{HOST}:{port()}{path}", json=body)
        except httpx.HTTPError as exc:
            raise AIError("sentinel_gone") from exc
        if r.status_code >= 400:
            try:
                error = r.json()["error"]
            except (ValueError, KeyError, TypeError) as exc:
                raise AIError("sentinel_gone") from exc
            raise AIError("sentinel_refused", reason=str(error.get("code", ""))[:40])
        return r

    def running(self) -> bool:
        try:
            return b"<title>BreachLantern</title>" in self._call("GET", "/", timeout=1.5).content
        except AIError:
            return False

    def _mine(self) -> dict | None:
        return next((x for x in self._call("GET", "/api/logs").json()["logs"] if x["watch"] and Path(x["watch"]) == self.log), None)

    def status(self) -> str:
        """off: not running. ready: running, does not know this log yet. on: it is watching."""
        if not self.running():
            return "off"
        try:
            return "on" if self._mine() else "ready"
        except AIError:
            return "off"

    def begin(self) -> None:
        if not self._mine():
            self._call("POST", "/api/watch", {"path": str(self.log)}, timeout=20)

    def end(self) -> None:
        mine = self._mine()
        if mine:
            self._call("DELETE", f"/api/logs/{mine['id']}")

    def judged(self, visitor: str, line: int, paths: set[str]) -> dict | None:
        """What it says about this visitor, or None while it has not read that far."""
        mine = self._mine()
        if not mine:
            raise AIError("sentinel_gone")
        d = self._call("GET", "/api/incidents").json()
        if d["state"]["state"] != "done" or mine["info"].get("lines", 0) < line:
            return None
        found = []
        for i in d["incidents"]:
            who = i["who"] if i["addresses"] <= len(i["who"]) else self._call("GET", f"/api/incidents/{i['key']}").json()["incident"]["who"]
            if visitor in who:
                found.append(i)
        if not found:
            return {"by": "breachlantern", "got": "none"}
        i = min(found, key=lambda x: ("yes", "maybe", "watch", "no").index(x["got"]))
        if i["got"] == "watch" and i["addresses"] > 1 and not any(p.get("path") in paths for _, p in i["reasons"]):
            i = i | {"got": "no"}          # it sits in one list with other visitors, and what is odd was done by one of them
        return {"by": "breachlantern", "got": i["got"], "kind": i["kind"], "key": i["key"], "url": f"http://{HOST}:{port()}/#case/{i['key']}"}


# ---------------------------------------------------------------- the small check
_LINE = re.compile(r'^(\S+) \S+ \S+ \[([^\]]+)\] "(\S+) (\S+)[^"]*" (\d{3}) (\d+)')
_SIGNS = (("sqli", re.compile(r"(?i)\bunion\b.{0,20}\bselect\b|'\s*(?:or|and)\b.{0,20}=|sqlite_master|information_schema")), ("traversal", re.compile(r"(?:\.\./){2,}|/etc/passwd")), ("xss", re.compile(r"(?i)<\s*script|\bon(?:error|load)\s*=|javascript:")))
_LEFT = re.compile(r"(?i)/(?:backup|old|bak)/|\.(?:sql|bak|env|old|dump)$")


def simple(log: Path, visitor: str, since: float) -> dict:
    """Three signs of an attack, files that should not be there, and many wrong passwords. That is all it knows."""
    usual: dict[str, list[int]] = {}
    mine = []
    with open(log, encoding="ascii", errors="replace") as f:
        for text in f:
            m = _LINE.match(text)
            if not m:
                continue
            path, _, query = m[4].partition("?")
            row = (m[3], path, unquote_plus(query), int(m[5]), int(m[6]))
            if m[1] == visitor:
                if datetime.strptime(m[2], "%d/%b/%Y:%H:%M:%S %z").timestamp() >= since - 1.5:
                    mine.append(row)
            elif m[1].startswith("192.0.2.") and row[3] == 200:
                usual.setdefault(path, []).append(row[4])
    out = {"by": "simple", "got": "none"}
    for _, path, query, status, size in mine:
        kind = next((k for k, sign in _SIGNS if sign.search(query)), "")
        if kind:
            large = status == 200 and path in usual and size > 1.3 * max(usual[path])
            if large or out["got"] == "none":
                out |= {"got": "maybe" if large else "no", "kind": "web_attack"}
        elif _LEFT.search(path):
            out |= {"got": "yes" if status == 200 else "no", "kind": "exposed_file" if status == 200 else "probe"}
    tries = [r for r in mine if r[0] == "POST" and "login" in r[1]]
    if len(tries) >= 10:
        refused = statistics.mode(r[3] for r in tries)
        out |= {"got": "yes" if refused >= 400 and any(r[3] in (302, 303) for r in tries[5:]) else "no", "kind": "password"}
    return out
