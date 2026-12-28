"""Takes the pictures of the manual from a running HelpDesk AI, in every language.

    python -m helpdesk --no-browser      (with a model and the sample data)
    python scripts/screenshots.py [http://127.0.0.1:8766/] [en ja zh]
"""
import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ONLY = os.environ.get("ONLY", "").split()      # for example ONLY="answer ticket" takes just these again
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8766/"
HERE = Path(__file__).resolve().parents[1]
LOCALES = {"en": "en-GB", "ja": "ja-JP", "zh": "zh-CN"}


def texts(lang: str) -> dict:
    files = (HERE.parents[1] / "packages/ai-core/ai_core/locales", HERE / "helpdesk/locales")
    return {k: v for f in files for k, v in json.loads((f / f"{lang}.json").read_text(encoding="utf-8")).items()}


with sync_playwright() as p:
    for lang in sys.argv[2:] or LOCALES:
        t, out = texts(lang), HERE / "docs/img" / lang
        out.mkdir(parents=True, exist_ok=True)
        browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None, args=[f"--lang={LOCALES[lang]}"],
                                    env=dict(os.environ, LANGUAGE=LOCALES[lang].replace("-", "_")))
        page = browser.new_page(viewport={"width": 1180, "height": 720}, device_scale_factor=1.5, locale=LOCALES[lang])
        page.add_init_script(f"localStorage.setItem('lang', '{lang}')")
        page.set_default_timeout(90000)

        def button(name, **kw):
            return page.get_by_role("button", name=name, **kw)

        def shot(name, height=720):       # height: more than the window, cut there so that it stays readable in print
            page.wait_for_timeout(500)
            page.screenshot(path=str(out / f"{name}.png"), full_page=True, clip={"x": 0, "y": 0, "width": 1180, "height": height})

        if not ONLY or "answer" in ONLY:
            page.goto(BASE + "#ask")
            button(t["ask.example_1"]).click()
            button(t["ask.solved"], exact=True).wait_for()
            shot("answer")
        if not ONLY or "alarm" in ONLY:
            page.goto(BASE + "#ask")
            page.reload()
            button(t["ask.example_3"]).click()
            page.locator(".phone").wait_for()
            shot("alarm", 820)
            alarm = page.request.get(BASE + "api/pulse").json()["urgent"][0]["id"]
            page.request.delete(BASE + f"api/tickets/{alarm}")
        if not ONLY or "ticket" in ONLY:
            voice = next(x for x in page.request.get(BASE + "api/tickets?view=answered").json() if "online meetings" in x["text"])
            page.request.put(BASE + f"api/tickets/{voice['id']}", data={"version": voice["version"], "status": "doing"})      # as if it were waiting
            page.goto(BASE + f"#inbox/{voice['id']}")
            button(t["ticket.make_draft"]).click()
            button(t["ticket.use_draft"]).wait_for()
            shot("ticket", 900)
            voice = page.request.get(BASE + f"api/tickets/{voice['id']}").json()
            page.request.put(BASE + f"api/tickets/{voice['id']}", data={"version": voice["version"], "status": "answered"})
        if not ONLY or "insight" in ONLY:
            page.goto(BASE + "#insight")
            page.get_by_text(t["insight.repeated"]).wait_for()
            shot("insight", 1130)
            button(t["ticket.make_manual"]).first.click()
            page.get_by_text(t["draft.lead"]).wait_for()
            shot("draft", 900)
            page.request.delete(BASE + "api/manuals/" + page.url.rsplit("/", 1)[1])
        browser.close()
        print(lang, flush=True)
