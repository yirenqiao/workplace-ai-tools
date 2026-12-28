"""Pictures for the README and the manuals, from the running app with a real model.

    python scripts/screenshots.py [ja zh en]      (AgentGate with a fresh sample and a model on 127.0.0.1:8776)
"""
import os
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE, OUT = os.environ.get("APP_URL", "http://127.0.0.1:8776/"), Path(__file__).resolve().parents[1] / "docs" / "img"
LOCALES = {"ja": "ja-JP", "zh": "zh-CN", "en": "en-US"}
NAMES = {"ja": "森", "zh": "森", "en": "Mori"}

with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None)
    for lang in sys.argv[1:] or LOCALES:
        (OUT / lang).mkdir(parents=True, exist_ok=True)
        page = browser.new_page(viewport={"width": 1280, "height": 800}, device_scale_factor=1.5, locale=LOCALES[lang])
        page.set_default_timeout(240000)
        page.request.post(BASE + "api/office/reset")
        page.request.put(BASE + "api/settings", data={"name": NAMES[lang]})
        page.goto(BASE)
        page.locator(".nav a").first.wait_for()
        page.evaluate(f"localStorage.setItem('lang', '{lang}')")

        def still(name, first, last, left=236, route="", more=16):
            """From the top of the first element down to the end of the last one."""
            if route:
                page.goto(f"{BASE}?{lang}{name}{time.time()}#{route}")
            last(page).wait_for()
            page.add_style_tag(content=".top, .side { position: static !important; max-height: none !important; } #toast { display: none }")          # they would stand in the middle of a long picture
            page.wait_for_timeout(900)
            page.evaluate("document.activeElement?.blur(); scrollTo(0, 0)")
            a, b = first(page).bounding_box() if first else {"y": 0}, last(page).bounding_box()
            top = max(0, a["y"] - more)
            page.screenshot(path=str(OUT / lang / f"{name}.png"), full_page=True, clip={"x": left, "y": top, "width": 1280 - left, "height": b["y"] + b["height"] + more - top})
            print(lang, name, flush=True)

        page.goto(f"{BASE}?{lang}#work")
        page.locator(".examples button").first.click()
        page.locator(".say button.primary").click()
        page.locator(".slip.waiting").wait_for()
        still("stamp", None, lambda g: g.locator(".slip.waiting"))
        run = page.request.post(BASE + "api/drills/fooled", data={"lang": lang}).json()["run"]
        still("fooled", lambda g: g.locator(".slip.stopped"), lambda g: g.locator(".slip.stopped"), route=f"run/{run}")
        still("record", None, lambda g: g.locator("table.chain tr").nth(9), route="record")
        page.close()
    browser.close()
