"""Takes the pictures of the manual from a running MacroRescue, in every language.

    python -m macrorescue --no-browser      (with the samples)
    python scripts/screenshots.py [http://127.0.0.1:8769/] [en ja zh]
"""
import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8769/"
HERE = Path(__file__).resolve().parents[1]
LOCALES = {"ja": "ja-JP", "zh": "zh-CN", "en": "en-GB"}


def texts(lang: str) -> dict:
    files = (HERE.parents[1] / "packages/ai-core/ai_core/locales", HERE / "macrorescue/locales")
    return {k: v for f in files for k, v in json.loads((f / f"{lang}.json").read_text(encoding="utf-8")).items()}


with sync_playwright() as p:
    for lang in sys.argv[2:] or LOCALES:
        t, out = texts(lang), HERE / "docs/img" / lang
        out.mkdir(parents=True, exist_ok=True)
        browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None, args=[f"--lang={LOCALES[lang]}"], env=dict(os.environ, LANGUAGE=LOCALES[lang].replace("-", "_")))
        page = browser.new_page(viewport={"width": 1180, "height": 760}, device_scale_factor=1.5, locale=LOCALES[lang])
        page.set_default_timeout(60000)
        page.goto(BASE)
        page.locator(".nav a").first.wait_for()
        page.evaluate(f"localStorage.setItem('lang', '{lang}')")
        number = next(m["id"] for m in page.request.get(BASE + "api/macros").json() if m["title"] == "Monthly sales summary")

        def visit(tab):
            page.goto(f"{BASE}?{lang}{tab}#macro/{number}:{tab}")
            page.locator(".tabs a[aria-current]").wait_for()

        def shot(name, top, bottom, left=236):       # a part of a long page, so that it stays readable in print
            page.wait_for_timeout(900)
            page.evaluate("scrollTo(0, 0)")
            page.wait_for_timeout(200)
            page.screenshot(path=str(out / f"{name}.png"), full_page=True, clip={"x": left, "y": top, "width": 1180 - left, "height": bottom - top})

        def end(selector, nth=0):
            box = page.locator(selector).nth(nth).bounding_box()
            return box["y"] + page.evaluate("scrollY") + box["height"]

        visit("compare")
        page.locator("input[value=rewritten]").check()
        page.get_by_role("button", name=t["cmp.run"], exact=True).click()
        page.locator("td.diff").first.wait_for()
        page.wait_for_timeout(900)
        first = page.locator(".verdict").bounding_box()["y"] + page.evaluate("scrollY")
        page.add_style_tag(content=".top, .side { position: static !important; }")          # they would stand in the middle of a long picture
        shot("compare", first - 14, end(".cause", 1) + 14)
        visit("code")
        page.locator(".code [data-line='47']").wait_for()
        page.add_style_tag(content=".top, .side, .code .h { position: static !important; }")
        head = page.locator(".code [data-line='31']").bounding_box()["y"]
        shot("code", head - 6, end(".code [data-line]", 56))
        visit("rules")
        page.locator("article.rule").nth(4).wait_for()
        shot("rules", 0, end("article.rule", 4) + 12, 0)
        browser.close()
