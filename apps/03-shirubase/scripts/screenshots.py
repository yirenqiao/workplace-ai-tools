"""Takes the pictures of the manual from a running ShiruBase, in every language.

    python -m shirubase --no-browser      (with both models, the sample data and all pairs compared)
    python scripts/screenshots.py [http://127.0.0.1:8767/] [en ja zh]
"""
import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ONLY = os.environ.get("ONLY", "").split()      # for example ONLY="answer checks" takes just these again
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8767/"
HERE = Path(__file__).resolve().parents[1]
LOCALES = {"en": "en-GB", "ja": "ja-JP", "zh": "zh-CN"}


def texts(lang: str) -> dict:
    files = (HERE.parents[1] / "packages/ai-core/ai_core/locales", HERE / "shirubase/locales")
    return {k: v for f in files for k, v in json.loads((f / f"{lang}.json").read_text(encoding="utf-8")).items()}


with sync_playwright() as p:
    for lang in sys.argv[2:] or LOCALES:
        t, out = texts(lang), HERE / "docs/img" / lang
        out.mkdir(parents=True, exist_ok=True)
        browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None, args=[f"--lang={LOCALES[lang]}"],
                                    env=dict(os.environ, LANGUAGE=LOCALES[lang].replace("-", "_")))
        page = browser.new_page(viewport={"width": 1180, "height": 760}, device_scale_factor=1.5, locale=LOCALES[lang])
        page.set_default_timeout(240000)
        people = {x["dept"]: x["id"] for x in page.request.get(BASE + "api/info").json()["people"]}

        def visit(dept, place):
            page.goto(BASE)
            page.locator(".who select").wait_for()       # the page writes its own choice first
            page.evaluate(f"localStorage.setItem('lang', '{lang}'); localStorage.setItem('shirubase.me', {people[dept]})")
            page.goto(f"{BASE}?{dept}#{place}")

        def shot(name, top=0, height=760):       # a part of a long page, so that it stays readable in print
            page.wait_for_timeout(500)
            page.evaluate("scrollTo(0, 0)")
            page.screenshot(path=str(out / f"{name}.png"), full_page=True, clip={"x": 0, "y": top, "width": 1180, "height": height})

        if not ONLY or "answer" in ONLY:
            visit("Sales", "ask")
            page.get_by_role("button", name=t["ask.example_1"]).click()
            page.locator(".a .note.ok").wait_for()
            end = page.locator(".a").bounding_box()
            shot("answer", 0, end["y"] + end["height"] + 20)
        if not ONLY or "checks" in ONLY:
            visit("Finance", "checks")
            page.locator(".finding").nth(3).wait_for()
            end = page.locator(".finding").nth(2).bounding_box()
            shot("checks", 0, end["y"] + end["height"] + 14)
        if not ONLY or "revision" in ONLY:
            visit("Finance", "docs")
            page.get_by_role("link", name="Travel and Expenses Policy").first.click()
            page.locator("ins").first.wait_for()
            box = page.locator("section.panel", has=page.locator("ins")).bounding_box()
            impact = page.get_by_role("heading", name=t["doc.impact"]).locator("..").bounding_box()
            shot("revision", box["y"] - 12, impact["y"] + impact["height"] - box["y"] + 24)
        browser.close()
