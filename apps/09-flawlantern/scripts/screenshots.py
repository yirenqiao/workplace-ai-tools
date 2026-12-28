"""Takes the pictures of the manual from a running FlawLantern, in every language.

    python -m flawlantern --no-browser      (with the samples, and BreachLantern watching the log of the shop)
    python scripts/screenshots.py [http://127.0.0.1:8773/] [ja zh en]
"""
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8773/"
OUT = Path(__file__).resolve().parents[1] / "docs/img"
LOCALES = {"ja": "ja-JP", "zh": "zh-CN", "en": "en-GB"}
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def ask(path, body=None, method="GET"):
    r = urllib.request.Request(BASE + path, json.dumps(body).encode() if body is not None else None, {"Content-Type": "application/json", "Origin": BASE.rstrip("/")}, method=method)
    return json.load(opener.open(r))


# a hole attacked, repaired, attacked again, so that the picture of the practice shows all three
ask("api/dojo/sqli/attack", {}, "POST")
ask("api/dojo/sqli/repair", {"on": True}, "POST")
ask("api/dojo/sqli/attack", {}, "POST")
for code in ("traversal", "leftover", "password", "access", "xss"):
    ask(f"api/dojo/{code}/attack", {}, "POST")
while any(x["logged"] and x["through"] and not x["sight"] for x in ask("api/dojo")["lessons"]):          # what the monitoring says changes the order of the report
    time.sleep(1)

with sync_playwright() as p:
    for lang in sys.argv[2:] or LOCALES:
        (OUT / lang).mkdir(parents=True, exist_ok=True)
        browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None, args=[f"--lang={LOCALES[lang]}"], env=dict(os.environ, LANGUAGE=LOCALES[lang].replace("-", "_")))
        page = browser.new_page(viewport={"width": 1280, "height": 800}, device_scale_factor=1.5, locale=LOCALES[lang])
        page.goto(BASE)
        page.locator(".nav a").first.wait_for()
        page.evaluate(f"localStorage.setItem('lang', '{lang}')")

        def shot(name, route, ready, last, prep=None, left=236, height=None):
            page.goto(f"{BASE}?{lang}{name}#{route}")
            page.locator(ready).first.wait_for()
            if prep:
                prep()
            page.add_style_tag(content=".top, .side { position: static !important; max-height: none !important; }")
            page.wait_for_timeout(1200)
            page.evaluate("document.activeElement?.blur()")
            box = last(page).bounding_box()
            page.screenshot(path=str(OUT / lang / f"{name}.png"), full_page=True, clip={"x": left, "y": 0, "width": 1280 - left, "height": height or box["y"] + box["height"] + 14})

        shot("lesson", "lesson/sqli", ".four .stage", lambda g: g.locator(".note.ok").first,
             lambda: (page.wait_for_selector(".four .stage:nth-child(4) .verdict:not(.busy)", timeout=60000), page.wait_for_timeout(1200)))
        open_alert = {"ja": "エラーの画面に内部の情報が出る", "zh": "报错页面泄露内部信息", "en": "Error pages give away internal details"}[lang]
        shot("report", "report/1", "details.finding", lambda g: g.locator("details.finding").nth(5),
             lambda: (page.locator("details.finding", has_text=open_alert).locator("summary").first.click(), page.wait_for_timeout(300)), height=1200)
        browser.close()
print("done")
