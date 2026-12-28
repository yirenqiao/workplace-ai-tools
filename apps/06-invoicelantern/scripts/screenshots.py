"""Takes the pictures of the manual from the running program, in every language.

    python -m invoicelantern --no-browser      (with the sample, every paper read)
    python scripts/screenshots.py [http://127.0.0.1:8770/] [en ja zh]
"""
import json
import os
import sys
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8770/"
OUT = Path(__file__).resolve().parents[1] / "docs/img"
LOCALES = {"en": "en-GB", "ja": "ja-JP", "zh": "zh-CN"}
papers = {p["name"]: p["id"] for p in json.load(urllib.request.build_opener(urllib.request.ProxyHandler({})).open(BASE + "api/papers"))["papers"]}

with sync_playwright() as p:
    for lang in sys.argv[2:] or LOCALES:
        (OUT / lang).mkdir(parents=True, exist_ok=True)
        browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None, args=[f"--lang={LOCALES[lang]}"], env=dict(os.environ, LANGUAGE=LOCALES[lang].replace("-", "_")))
        page = browser.new_page(viewport={"width": 1280, "height": 800}, device_scale_factor=1.5, locale=LOCALES[lang])
        page.goto(BASE)
        page.locator(".nav a").first.wait_for()
        page.evaluate(f"localStorage.setItem('lang', '{lang}')")

        def shot(name, route, ready, last, left=236, height=None):
            """From the top of the page down to the end of the last element."""
            page.goto(f"{BASE}?{lang}{name}#{route}")
            page.locator(ready).first.wait_for()
            page.add_style_tag(content=".top, .side, .sheet { position: static !important; max-height: none !important; }")          # they would stand in the middle of a long picture
            page.wait_for_timeout(1200)
            page.evaluate("document.activeElement?.blur()")
            box = last(page).bounding_box()
            page.screenshot(path=str(OUT / lang / f"{name}.png"), full_page=True, clip={"x": left, "y": 0, "width": 1280 - left, "height": height or box["y"] + box["height"] + 14})

        shot("papers", "papers", "table.papers tbody tr", lambda g: g.locator("table.papers tbody tr").nth(9), 0)
        shot("look", "todo", ".shot img", lambda g: g.locator("form.look"))
        shot("repaired", f"paper/{papers['scan_003.jpg']}", ".sheet img", lambda g: g.locator("table.taxes"))
        shot("account", f"paper/{papers['Quillmere_2026-12.pdf']}", ".stop", lambda g: g.locator(".stop"), height=780)
        shot("compared", f"paper/{papers['Northmere_NP-30418.pdf']}", ".match", lambda g: g.locator(".match"))
        shot("out", "out", ".files", lambda g: g.locator(".files").last)
        browser.close()
