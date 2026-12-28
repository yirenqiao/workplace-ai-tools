"""Takes the pictures of the manual from a running InsightDesk AI, in every language.

    python -m insightdesk --no-browser      (with a model and the sample data)
    python scripts/screenshots.py [http://127.0.0.1:8768/] [ja zh en]
"""
import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ONLY = os.environ.get("ONLY", "").split()      # for example ONLY="result report" takes just these again
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8768/"
HERE = Path(__file__).resolve().parents[1]
LOCALES = {"ja": "ja-JP", "zh": "zh-CN", "en": "en-US"}


def texts(lang: str) -> dict:
    files = (HERE.parents[1] / "packages/ai-core/ai_core/locales", HERE / "insightdesk/locales")
    return {k: v for f in files for k, v in json.loads((f / f"{lang}.json").read_text(encoding="utf-8")).items()}


with sync_playwright() as p:
    for lang in sys.argv[2:] or LOCALES:
        t, out = texts(lang), HERE / "docs/img" / lang
        out.mkdir(parents=True, exist_ok=True)
        browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None, args=[f"--lang={LOCALES[lang]}"],
                                    env=dict(os.environ, LANGUAGE=LOCALES[lang].replace("-", "_")))
        page = browser.new_page(viewport={"width": 1180, "height": 760}, device_scale_factor=1.5, locale=LOCALES[lang])
        page.add_init_script(f"localStorage.setItem('lang', '{lang}')")
        page.set_default_timeout(240000)

        def button(name, **kw):
            return page.get_by_role("button", name=name, **kw)

        def shot(name, height=760):       # height: more than the window, cut there so that it stays readable in print
            page.wait_for_timeout(500)
            page.evaluate("scrollTo(0, 0)")
            page.screenshot(path=str(out / f"{name}.png"), full_page=True, clip={"x": 0, "y": 0, "width": 1180, "height": height})

        if not ONLY or "result" in ONLY or "conditions" in ONLY:
            page.goto(BASE + "#ask")
            button(t["ask.example_1"]).click()
            page.locator(".conditions").wait_for()
            shot("conditions", 730)
            button(t["plan.run"]).click()
            page.locator(".said").wait_for()
            shot("result", 960)
        if not ONLY or "clean" in ONLY:
            page.goto(BASE + "#data")
            button(t["data.practice"]).click()
            page.locator(".fixes").wait_for()
            shot("clean", 1330)
            button(t["clean.cancel"], exact=True).click()
        if not ONLY or "report" in ONLY:
            page.goto(BASE + "#monthly")
            page.locator("button.primary").last.click()
            page.locator(".guess").first.wait_for()
            shot("report", 1320)
            page.request.delete(BASE + "api/reports/" + page.url.rsplit("/", 1)[1])
        browser.close()
        print(lang, flush=True)
