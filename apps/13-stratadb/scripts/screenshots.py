"""Takes the pictures of the manual from a running StrataDB, in every language.

    python -m stratadb --no-browser      (with a fresh sample; the first picture shows the invented month as it is)
    python scripts/screenshots.py [http://127.0.0.1:8777/] [ja zh en]
"""
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8777/"
OUT = Path(__file__).resolve().parents[1] / "docs/img"
LOCALES = {"ja": "ja-JP", "zh": "zh-CN", "en": "en-GB"}

with sync_playwright() as p:
    for lang in sys.argv[2:] or LOCALES:
        (OUT / lang).mkdir(parents=True, exist_ok=True)
        browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None, args=[f"--lang={LOCALES[lang]}"], env=dict(os.environ, LANGUAGE=LOCALES[lang].replace("-", "_")))
        page = browser.new_page(viewport={"width": 1280, "height": 800}, device_scale_factor=1.5, locale=LOCALES[lang])
        page.set_default_timeout(120000)
        page.goto(BASE)
        page.locator(".nav a").first.wait_for()
        page.evaluate(f"localStorage.setItem('lang', '{lang}')")

        def shot(name, route, ready, last, before=None, left=236):
            """From the top of the page down to the end of the last element."""
            page.goto(f"{BASE}?{lang}{name}#{route}")
            page.locator(ready).first.wait_for()
            if before:
                before()
            page.add_style_tag(content=".top, .side { position: static !important; max-height: none !important; }")          # they would stand in the middle of a long picture
            page.wait_for_timeout(900)
            page.evaluate("document.activeElement?.blur(); scrollTo(0, 0)")
            box = page.locator(last).bounding_box()
            page.screenshot(path=str(OUT / lang / f"{name}.png"), full_page=True, clip={"x": left, "y": 0, "width": 1280 - left, "height": box["y"] + box["height"] + 14})

        def ask(n, ready):
            def do():
                page.locator(".tries button").nth(n).click()
                page.locator(ready).wait_for()
            return do

        shot("home", "home", ".hero", "details.panel >> nth=0", lambda: page.locator("details.panel summary").first.click(), 0)
        shot("held", "home", "ul.held li", "ul.held li >> nth=4")
        shot("hit", "ask", ".tries", "article.old", ask(1, "article.old"))
        shot("near", "ask", ".tries", "article.near", ask(2, "article.near"))
        shot("docs", "docs", ".main .panel", "section.panel.stack", lambda: page.locator("section.panel button").nth(2).click())
        shot("connect", "connect", "table.switches", "section.panel.stack")
        browser.close()
