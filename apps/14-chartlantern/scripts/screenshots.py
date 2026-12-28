"""Takes the pictures of the manual from a running ChartLantern, in every language.

    python -m chartlantern --no-browser
    python scripts/screenshots.py [http://127.0.0.1:8778/] [en ja zh]
"""
import json
import os
import sys
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8778/"
OUT = Path(__file__).resolve().parents[1] / "docs/img"
LOCALES = {"en": "en-GB", "ja": "ja-JP", "zh": "zh-CN"}
# the preview is a frame of its own process, which does not learn of the larger scale of these pictures: hence --disable-features
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
# a true number at the wrong place: what the check has to catch
WRONG = {"ja": "2024年6月のHarbour MarketのVisitorsは17,861だった。", "zh": "2024年6月Harbour Market的Visitors为17,861。", "en": "In June 2024, Harbour Market had 17,861 visitors."}


def ask(path, body=None, method="POST"):
    r = urllib.request.Request(BASE + path, json.dumps(body or {}).encode() if method != "GET" else None, {"Content-Type": "application/json"}, method=method)
    return json.load(opener.open(r))


ask("core/settings", {"setup_done": True}, "PUT")          # the pictures show the program after its first start
with sync_playwright() as p:
    for lang in sys.argv[2:] or LOCALES:
        (OUT / lang).mkdir(parents=True, exist_ok=True)
        sid = ask("api/samples/visitors")["id"]
        story = ask("api/stories", {"source": sid, "lang": lang})["id"]
        view = ask(f"api/stories/{story}?lang={lang}", method="GET")
        part = next(c["id"] for c in view["chapters"] if c["kind"] == "break")
        browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None, args=[f"--lang={LOCALES[lang]}", "--disable-features=IsolateSandboxedIframes"], env=dict(os.environ, LANGUAGE=LOCALES[lang].replace("-", "_")))
        page = browser.new_page(viewport={"width": 1366, "height": 820}, device_scale_factor=1.5, locale=LOCALES[lang])
        page.goto(BASE)
        page.locator(".nav a").first.wait_for()
        page.evaluate(f"localStorage.setItem('lang', '{lang}')")

        def shot(name, clip=None):
            page.wait_for_timeout(1800)
            page.screenshot(path=str(OUT / lang / f"{name}.png"), clip=clip)

        page.goto(f"{BASE}?{lang}#read/{sid}")
        page.locator(".roles").wait_for()
        shot("read")
        page.goto(f"{BASE}?{lang}2#story/{story}")
        field = page.locator(".part").nth(3).locator("textarea").nth(1)
        field.click()
        field.fill(WRONG[lang])
        page.locator(".issue .row").first.wait_for()
        page.evaluate("scrollBy(0, document.querySelector('.issue').getBoundingClientRect().top - 330)")
        shot("check")
        ask(f"api/stories/{story}/again")
        page.goto(f"{BASE}api/stories/{story}/page?lang={lang}")
        page.locator("h1").wait_for()
        shot("article")
        page.evaluate(f"(() => {{ const s = document.querySelectorAll('#{part} .step')[1].getBoundingClientRect(); scrollBy(0, s.top + s.height / 2 - innerHeight / 2); }})()")
        shot("chapter")
        page.locator(f"[data-key='{part}.1'] .n").nth(1).click()
        page.locator("dialog summary").first.click()
        shot("proof")
        browser.close()
        ask(f"api/stories/{story}", method="DELETE")
