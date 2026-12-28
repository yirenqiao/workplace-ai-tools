"""Sends a short word to a chat (Slack, Mattermost, Google Chat: everything that takes {"text": "..."}) when something stops or comes back.

Switched off until somebody enters an address. Only the name, the time and the kind of failure go out: no addresses, no error texts.
The address itself is a secret and stays in the key store of the PC.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from urllib.parse import urlsplit

from ai_core import i18n, keys
from ai_core.errors import AIError

from .desk import say

NAME = "pulsewatch-webhook"


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None


class Alert:
    def __init__(self, locales, desk):
        self.locales, self.desk, self.log, self._lock = locales, desk, deque(maxlen=20), threading.Lock()
        desk.told.append(self.tell)

    def state(self) -> dict:
        url = keys.load(NAME)
        return {"on": bool(url), "host": urlsplit(url).hostname or "" if url else "", "lang": self.desk.meta("alert_lang") or "ja", "log": list(self.log)}

    def set(self, url: str, lang: str = "ja") -> dict:
        url = url.strip()
        self.desk.meta("alert_lang", lang if lang in {x["code"] for x in i18n.languages(self.locales)} else "ja")
        if not url:
            keys.delete(NAME)
        elif urlsplit(url).scheme != "https" or not urlsplit(url).hostname or urlsplit(url).username:
            raise AIError("bad_webhook")
        else:
            keys.save(NAME, url)
        return self.state()

    def tell(self, e: dict) -> None:
        if e["sample"] or not keys.load(NAME):          # playing with the sample never wakes anybody up
            return
        lang = self.desk.meta("alert_lang") or "ja"
        t = lambda key, **p: i18n.text(lang, key, self.locales, **p)          # noqa: E731
        clock = time.strftime("%m/%d %H:%M", time.localtime(e["start"]))
        self.send(t("hook.stop", name=say(e["name"], lang), at=clock, symptom=t(f"symptom.{e['symptom']}")) if e["what"] == "stop" else t("hook.back", name=say(e["name"], lang), at=clock, minutes=max(1, round((e["at"] - e["start"]) / 60))))

    def test(self) -> dict:
        if not keys.load(NAME):
            raise AIError("bad_webhook")
        self.send(i18n.text(self.desk.meta("alert_lang") or "ja", "hook.test", self.locales))
        return self.state()

    def send(self, text: str) -> None:
        with self._lock:
            ok, n = False, 0
            for n in range(3):
                try:
                    request = urllib.request.Request(keys.load(NAME), json.dumps({"text": text}).encode(), {"Content-Type": "application/json", "User-Agent": "PulseWatch/0.1"})
                    with urllib.request.build_opener(_Stay).open(request, timeout=8) as reply:
                        ok = reply.status < 300
                    break
                except urllib.error.HTTPError as exc:
                    if exc.code < 500 and exc.code != 429:
                        break
                except (OSError, ValueError):
                    pass
                time.sleep(1 + n)
            self.log.appendleft({"at": time.time(), "ok": ok, "tries": n + 1})
