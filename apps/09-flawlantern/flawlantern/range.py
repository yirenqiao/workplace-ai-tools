"""The only door through which this program attacks anything.

There is no place, here or elsewhere, where an address can be entered: ``send`` takes a path, nothing else. The connection goes to 127.0.0.1 and
to the port of the process that this module started itself. Before anything is sent, that process has to prove that it is the practice shop
(HMAC over a random number, with a key that is made anew at every start). If it has ended, or if something else answers, nothing is sent.
"""
from __future__ import annotations

import hashlib
import hmac
import http.client
import json
import re
import secrets
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlencode

from ai_core.errors import AIError

from . import shop

HOST = "127.0.0.1"
_PATH = re.compile(r"/(?![/\\])[\x21-\x7e]{0,3000}|/")          # a path on the shop: no host, no space, no line break
MAX_BODY = 200_000


@dataclass
class Answer:
    method: str
    path: str
    status: int
    headers: dict
    body: str
    size: int
    line: int = 0          # where it stands in the log of the shop
    sent: dict = field(default_factory=dict)


class Range:
    def __init__(self, folder: Path):
        folder.mkdir(parents=True, exist_ok=True)
        self.log = folder / "harbour_access.log"
        self.log.touch()
        self.fixed: set[str] = set()
        self.marker = ""
        self._lock = threading.RLock()
        self._proc: subprocess.Popen | None = None
        self._port, self._key = 0, b""

    # -- the process
    def start(self, fixed: set[str]) -> None:
        with self._lock:
            self.stop()
            self._key, self.marker, self.fixed = secrets.token_bytes(32), f"DOJO-{secrets.token_hex(5)}", set(fixed) & set(shop.HOLES)
            flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
            self._proc = subprocess.Popen([sys.executable, "-m", "flawlantern.shop"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8", **flags)
            self._proc.stdin.write(json.dumps({"key": self._key.hex(), "marker": self.marker, "fixed": sorted(self.fixed), "log": str(self.log)}) + "\n")
            self._proc.stdin.flush()
            line = self._proc.stdout.readline()
            if not line:
                self.stop()
                raise AIError("range_gone")
            self._port = int(json.loads(line)["port"])
            self._check()

    def stop(self) -> None:
        with self._lock:
            if self._proc:
                try:
                    self._proc.stdin.close()
                    self._proc.wait(5)
                except (OSError, subprocess.TimeoutExpired):
                    self._proc.kill()
                    self._proc.wait(5)
                self._proc.stdout.close()
            self._proc, self._port, self._key = None, 0, b""

    def alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def _connect(self) -> http.client.HTTPConnection:
        if not self.alive() or not self._port:
            raise AIError("range_gone")
        return http.client.HTTPConnection(HOST, self._port, timeout=20)

    def _check(self) -> None:
        """Is it really the shop that was started here? The key itself is not sent for this."""
        nonce = secrets.token_hex(16)
        try:
            c = self._connect()
            c.request("GET", "/__dojo", headers={"X-Dojo-Nonce": nonce})
            proof = c.getresponse().read(200)
            c.close()
        except (OSError, http.client.HTTPException) as exc:
            raise AIError("range_gone") from exc
        if not hmac.compare_digest(proof, hmac.new(self._key, nonce.encode(), hashlib.sha256).hexdigest().encode()):
            raise AIError("range_gone")

    # -- one request
    def send(self, method: str, path: str, form: dict | None = None, cookie: str = "", visitor: str = "", agent: str = "Mozilla/5.0 (FlawLantern practice)", referer: str = "") -> Answer:
        if method not in ("GET", "POST") or not isinstance(path, str) or not _PATH.fullmatch(path):
            raise AIError("not_the_range")
        with self._lock:
            self._check()
            headers = {"X-Dojo-Key": self._key.hex(), "User-Agent": agent, "X-Dojo-From": visitor, "Connection": "close"}
            if cookie:
                headers["Cookie"] = cookie
            if referer:
                headers["Referer"] = referer
            body = urlencode(form).encode() if form is not None else None
            if body is not None:
                headers["Content-Type"] = "application/x-www-form-urlencoded"
            try:
                c = self._connect()
                c.request(method, path, body, headers)
                r = c.getresponse()          # a redirect is an answer like any other: it is never followed
                raw = r.read(MAX_BODY)
                got = Answer(method, path, r.status, {k.lower(): v for k, v in r.getheaders()}, raw.decode("utf-8", "replace"), len(raw), sent=dict(form or {}))
                c.close()
            except (OSError, http.client.HTTPException) as exc:
                raise AIError("range_gone") from exc
            got.line = self._lines()
            return got

    def _lines(self) -> int:
        """The shop writes its log right after the answer; this waits for the line."""
        before, end = getattr(self, "_seen", None), time.monotonic() + 2
        while True:
            with open(self.log, "rb") as f:
                n = sum(chunk.count(b"\n") for chunk in iter(lambda: f.read(1 << 20), b""))
            if before is None or n > before or time.monotonic() > end:
                self._seen = n
                return n
            time.sleep(.005)

    def log_line(self, n: int) -> str:
        with open(self.log, encoding="ascii", errors="replace") as f:
            return next((x.rstrip("\n") for i, x in enumerate(f, 1) if i == n), "")
