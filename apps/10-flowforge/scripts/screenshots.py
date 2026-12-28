"""Takes the pictures of the manual from a running FlowForge AI with a fresh sample, in every language.

    python -m flowforge --no-browser
    python scripts/screenshots.py [http://127.0.0.1:8774/] [ja zh en]
"""
import json
import os
import sys
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8774/"
OUT = Path(__file__).resolve().parents[1] / "docs/img"
LOCALES = {"ja": "ja-JP", "zh": "zh-CN", "en": "en-US"}
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def ask(path, body=None, method="GET"):
    r = urllib.request.Request(BASE + path, json.dumps(body).encode() if body is not None else None, {"Content-Type": "application/json", "Origin": BASE.rstrip("/")}, method=method)
    return json.load(opener.open(r))


ask("core/settings", {"setup_done": True}, "PUT")
with sync_playwright() as p:
    for lang in sys.argv[2:] or LOCALES:
        ask(f"api/samples?lang={lang}", {}, "POST")
        flows = {json.dumps(f["flow"]["steps"][0]["set"]["names"]): f for f in ask(f"api/home?lang={lang}")["flows"]}
        stock = next(f for f in flows.values() if len(f["flow"]["steps"]) == 6)
        (OUT / lang).mkdir(parents=True, exist_ok=True)
        browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None, args=[f"--lang={LOCALES[lang]}"], env=dict(os.environ, LANGUAGE=LOCALES[lang].replace("-", "_")))
        page = browser.new_page(viewport={"width": 1280, "height": 800}, device_scale_factor=1.5, locale=LOCALES[lang])
        page.goto(BASE)
        page.locator(".nav a").first.wait_for()
        page.evaluate(f"localStorage.setItem('lang', '{lang}')")

        def shot(name, route, ready, last, left=236):
            """From the top of the page down to the end of the last element."""
            page.goto(f"{BASE}?{lang}{name}#{route}")
            page.locator(ready).first.wait_for()
            page.add_style_tag(content=".top, .side, .editor { position: static !important; max-height: none !important; }")          # they would stand in the middle of a long picture
            page.wait_for_timeout(900)
            page.evaluate("document.activeElement?.blur()")
            box = page.locator(last).first.bounding_box()
            page.screenshot(path=str(OUT / lang / f"{name}.png"), full_page=True, clip={"x": left, "y": 0, "width": 1280 - left, "height": box["y"] + box["height"] + 14})

        shot("flows", "flows", ".flow-card", ".cards", 0)
        shot("make", "make", ".template", ".examples ~ .row")
        shot("flow", f"flow/{stock['id']}", ".step", ".gates")
        ask(f"api/flows/{stock['id']}/rehearse", {}, "POST")
        run = ask(f"api/flows/{stock['id']}/preview", {}, "POST")
        shot("look", f"run/{run['id']}", ".deed-table", "section.panel:has(.deed-table)")
        broken = json.loads(json.dumps(stock["flow"]))
        keep = next(s for s in broken["steps"] if s["do"] == "keep")
        keep["set"]["column"] = {"ja": "在庫の数", "zh": "库存数量", "en": "Stock"}[lang]          # as somebody would mistype it
        ask(f"api/flows/{stock['id']}", {"flow": broken}, "PUT")
        ask(f"api/flows/{stock['id']}/rehearse", {}, "POST")
        run = ask(f"api/flows/{stock['id']}/preview", {}, "POST")
        shot("mend", f"run/{run['id']}", ".trouble", ".verdict-box")
        ask(f"api/samples?lang={lang}", {}, "POST")
        browser.close()
