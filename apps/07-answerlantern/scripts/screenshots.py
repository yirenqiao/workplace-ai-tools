"""Takes the pictures of the README and the manual from a running copy, in every language that is asked for.

    python -m answerlantern --no-browser      (with the sample)
    python scripts/screenshots.py [http://127.0.0.1:8771/] [en ja zh]
"""
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8771/"
OUT = Path(__file__).resolve().parents[1] / "docs/img"
LOCALES = {"en": "en-GB", "ja": "ja-JP", "zh": "zh-CN"}

with sync_playwright() as p:
    for lang in sys.argv[2:] or LOCALES:
        (OUT / lang).mkdir(parents=True, exist_ok=True)
        browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None, args=[f"--lang={LOCALES[lang]}"], env=dict(os.environ, LANGUAGE=LOCALES[lang].replace("-", "_")))
        page = browser.new_page(viewport={"width": 1180, "height": 760}, device_scale_factor=1.5, locale=LOCALES[lang])
        page.goto(BASE)
        page.locator(".nav a").first.wait_for()
        page.evaluate(f"localStorage.setItem('lang', '{lang}')")

        def shot(name, route, ready, last, left=236, first=None):
            """From the top of the page (or of the first element) down to the end of the last one."""
            page.goto(f"{BASE}?{lang}{name}#{route}")
            page.locator(ready).first.wait_for()
            page.add_style_tag(content=".top, .side { position: static !important; }")          # they would stand in the middle of a long picture
            page.wait_for_timeout(900)
            box, top = last(page).bounding_box(), page.locator(first).bounding_box()["y"] - 14 if first else 0
            page.screenshot(path=str(OUT / lang / f"{name}.png"), full_page=True, clip={"x": left, "y": top, "width": 1180 - left, "height": box["y"] + box["height"] + 14 - top})

        shot("questions", "questions/2", ".lineto", lambda g: g.locator("section.req").nth(1), 0)
        shot("question", "question/2-9", ".verdict", lambda g: g.locator("section.panel", has=g.locator(".decide")))
        shot("found", "question/2-24", ".others .proof", lambda g: g.locator(".others"))
        shot("review", "review", ".views a", lambda g: g.locator("#v-consistent"), first="#v-exact")
        shot("plan", "plan", "details.task", lambda g: g.locator("details.task").nth(4))
        browser.close()
