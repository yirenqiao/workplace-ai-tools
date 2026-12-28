"""Takes the pictures of the manual from a running PulseWatch AI, in English or in the languages named. The shop is really broken for them.

    python -m pulsewatch --no-browser      (with the sample, nothing recorded yet)
    python scripts/screenshots.py [http://127.0.0.1:8775/] [en ja zh]
"""
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8775/"
OUT = Path(__file__).resolve().parents[1] / "docs/img"
LOCALES = {"ja": "ja-JP", "zh": "zh-CN", "en": "en-GB"}
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def ask(path, body=None, method="GET"):
    r = urllib.request.Request(BASE + path, json.dumps(body).encode() if body is not None else None, {"Content-Type": "application/json"}, method=method)
    return json.load(opener.open(r))


def broken():
    return next((i for i in ask("api/now")["incidents"] if i["end"] is None), None)


ask("core/settings", {"setup_done": True}, "PUT")
time.sleep(12)
ask("api/play/disk", {}, "POST")
while not broken():
    time.sleep(.5)
time.sleep(3)
iid = broken()["id"]

with sync_playwright() as p:
    def pictures(shots):
        for lang in sys.argv[2:] or ["en"]:
            (OUT / lang).mkdir(parents=True, exist_ok=True)
            browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None, args=[f"--lang={LOCALES[lang]}"], env=dict(os.environ, LANGUAGE=LOCALES[lang].replace("-", "_")))
            page = browser.new_page(viewport={"width": 1280, "height": 800}, device_scale_factor=1.5, locale=LOCALES[lang])
            page.add_init_script(f"localStorage.setItem('lang', '{lang}')")
            for name, route, ready, last in shots:
                page.goto(f"{BASE}?{lang}{name}#{route}")
                page.locator(ready).first.wait_for()
                page.add_style_tag(content=".top, .side { position: static !important; max-height: none !important; } #toast { display: none; }")
                page.wait_for_timeout(1200)
                box = page.locator(last).last.bounding_box()
                page.screenshot(path=str(OUT / lang / f"{name}.png"), full_page=True, clip={"x": 236, "y": 0, "width": 1280 - 236, "height": min(1060, box["y"] + box["height"] + 14)})
            browser.close()
    pictures([("stopped", "now", "a.incident", ".desk.now"), ("cause", f"incident/{iid}", ".cand", ".cand")])
    for code in ("looked", "called"):
        ask(f"api/incidents/{iid}/acts", {"code": code}, "POST")
    ask("api/play/restore", {}, "POST")
    while broken():
        time.sleep(.5)
    time.sleep(1)
    ask(f"api/incidents/{iid}", {"facts": {"affect": "Customers could not place orders. Aisha took 14 orders by telephone.", "fix": "Moved the old logs to files01 to make room."}}, "PUT")
    pictures([("report", f"paper/{iid}-inner", "ul.checks", "textarea"), ("changes", "changes", "tbody tr", "tbody")])
