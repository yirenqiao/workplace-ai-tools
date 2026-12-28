"""Takes the pictures of the manual from a running LocalMind, in every language.

    python -m localmind --no-browser      (with a model and a finished night report)
    python scripts/screenshots.py [http://127.0.0.1:8765/]
"""
import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765/"
HERE = Path(__file__).resolve().parents[1]
LOCALES = {"ja": "ja-JP", "zh": "zh-CN", "en": "en-GB"}


def texts(lang: str) -> dict:
    core = HERE.parents[1] / "packages/ai-core/ai_core/locales" / f"{lang}.json"
    app = HERE / "localmind/locales" / f"{lang}.json"
    return json.loads(core.read_text(encoding="utf-8")) | json.loads(app.read_text(encoding="utf-8"))


with sync_playwright() as p:
    for lang in sys.argv[2:] or LOCALES:
        t, out = texts(lang), HERE / "docs/img" / lang
        out.mkdir(parents=True, exist_ok=True)
        browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None, args=[f"--lang={LOCALES[lang]}"],
                                    env=dict(os.environ, LANGUAGE=LOCALES[lang].replace("-", "_")))
        page = browser.new_page(viewport={"width": 1180, "height": 720}, device_scale_factor=1.5, locale=LOCALES[lang])
        page.add_init_script(f"localStorage.setItem('lang', '{lang}')")
        page.set_default_timeout(40000)

        def shot(name, height=0):       # height: more than the window, cut there so that it stays readable in print
            page.wait_for_timeout(500)
            clip = {"x": 0, "y": 0, "width": 1180, "height": height} if height else None
            page.screenshot(path=str(out / f"{name}.png"), full_page=bool(height), clip=clip)

        page.goto(BASE)
        page.locator(".examples button").first.click()
        page.get_by_role("button", name=t["ask.useful"]).wait_for()
        page.locator("button.cite").first.click()
        shot("answer")
        page.goto(BASE + "#docs")
        page.get_by_text(t["docs.add_title"]).wait_for()
        shot("docs")
        page.goto(BASE + "#night")
        page.get_by_text(t["night.reports"], exact=True).wait_for()
        page.locator("tbody a").first.click()
        page.get_by_text(t["night.fig_conflicts"]).first.wait_for()
        shot("report", height=1030)
        page.goto(BASE + "#settings")
        page.get_by_text(t["settings.engine"]).wait_for()
        shot("settings")
        page.get_by_role("button", name=t["settings.again"]).click()
        page.get_by_role("button", name=t["setup.see_recommend"]).click()
        page.get_by_role("button", name=t["setup.use_installed"]).first.wait_for()
        shot("recommend")
        page.request.put(BASE + "core/settings", data={"setup_done": True})
        browser.close()
        print(lang)
