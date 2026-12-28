"""Takes the pictures of the manual from a running BreachLantern, in every language.

    python -m breachlantern --no-browser      (with the sample, nothing recorded yet)
    python scripts/screenshots.py [http://127.0.0.1:8772/] [en ja zh]
"""
import json
import os
import sys
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8772/"
OUT = Path(__file__).resolve().parents[1] / "docs/img"
LOCALES = {"en": "en-GB", "ja": "ja-JP", "zh": "zh-CN"}
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def ask(path, body=None, method="GET"):
    r = urllib.request.Request(BASE + path, json.dumps(body).encode() if body is not None else None, {"Content-Type": "application/json", "Origin": BASE.rstrip("/")}, method=method)
    return json.load(opener.open(r))


key = next(i["key"] for i in ask("api/incidents")["incidents"] if i["kind"] == "password")
# what a person fills in, and a sentence that the check has to stop: in the language of the papers
FACTS = {"en": {"data": "names, addresses, phone numbers", "people": "about 1,200", "records": "about 1,500", "business": "The shared folders are switched off.", "next": "11 December, 17:00"}, "ja": {"data": "氏名、住所、電話番号", "people": "約1,200人", "business": "共有フォルダーを止めています。", "next": "12月11日 17時"}}
SPOILT = {"en": ("# What we are doing", "- Somebody at 203.0.113.58 got into FILES01. No customer data was taken.\n\n"), "ja": ("■ 当社の対応", "・FILES01 は 203.0.113.58 に入られました。漏えいはありません。\n\n")}
if not ask(f"api/incidents/{key}")["case"]["acts"]:
    for code, at in (("keep_logs", "2026-12-09T08:25"), ("disconnect", "2026-12-09T08:31"), ("lock_account", "2026-12-09T08:40")):
        ask(f"api/incidents/{key}/acts", {"code": code, "at": at}, "POST")


def prepare(lang):
    own = "ja" if lang == "ja" else "en"
    ask(f"api/incidents/{key}?lang={own}", {"facts": {"noticed": "2026-12-09T08:15", "personal": "yes", "risk": "likely", **FACTS[own]}}, "PUT")
    draft, (place, text) = ask(f"api/incidents/{key}/papers/customer?lang={own}", method="DELETE")["body"], SPOILT[own]
    ask(f"api/incidents/{key}/papers/customer?lang={own}", {"text": draft.replace(place, text + place)}, "PUT")


with sync_playwright() as p:
    for lang in sys.argv[2:] or LOCALES:
        (OUT / lang).mkdir(parents=True, exist_ok=True)
        prepare(lang)
        browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None, args=[f"--lang={LOCALES[lang]}"], env=dict(os.environ, LANGUAGE=LOCALES[lang].replace("-", "_")))
        page = browser.new_page(viewport={"width": 1280, "height": 800}, device_scale_factor=1.5, locale=LOCALES[lang])
        page.goto(BASE)
        page.locator(".nav a").first.wait_for()
        page.evaluate(f"localStorage.setItem('lang', '{lang}')")

        def shot(name, route, ready, last, left=236, height=None):
            """From the top of the page down to the end of the last element."""
            page.goto(f"{BASE}?{lang}{name}#{route}")
            page.locator(ready).first.wait_for()
            page.add_style_tag(content=".top, .side { position: static !important; max-height: none !important; }")          # they would stand in the middle of a long picture
            page.wait_for_timeout(1000)
            page.evaluate("document.activeElement?.blur()")
            box = last(page).bounding_box()
            page.screenshot(path=str(OUT / lang / f"{name}.png"), full_page=True, clip={"x": left, "y": 0, "width": 1280 - left, "height": height or box["y"] + box["height"] + 14})

        shot("today", "watch", "a.case", lambda g: g.locator("a.case").nth(2), 0)
        shot("incident", f"case/{key}", "ol.story", lambda g: g.locator("ol.story"), height=1010)
        shot("customer", f"paper/{key}-customer", "ul.checks", lambda g: g.locator("textarea"), height=760)
        shot("files", "logs", "table.logs tbody tr", lambda g: g.locator(".files"))
        browser.close()
        ask(f"api/incidents/{key}/papers/customer?lang={lang}", method="DELETE")
