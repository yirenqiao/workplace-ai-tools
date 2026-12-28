"""Records real use of the running app: the code page (frame by frame), then the screens for the other scenes.

    python film.py <work folder>      (MacroRescue with fresh samples on 127.0.0.1:8769; LibreOffice and pdftoppm for the picture of the Word file)
"""
import base64
import json
import os
import shutil
import subprocess
import sys
import time

from playwright.sync_api import sync_playwright

S, U, B = sys.argv[1] + "/raw/", "http://127.0.0.1:8769/", {}

with sync_playwright() as p:
    b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM"), args=["--lang=ja-JP"], env=dict(os.environ, LANGUAGE="ja_JP"))
    g = b.new_page(viewport={"width": 1920, "height": 1080}, locale="ja-JP")
    g.set_default_timeout(60000)
    number = {m["title"]: m["id"] for m in g.request.get(U + "api/macros").json()}
    first, bills = number["月次売上集計"], number["請求書作成"]
    folder = S + "ask"
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    g.add_init_script("addEventListener('DOMContentLoaded',()=>document.documentElement.style.zoom=1.5)")
    g.goto(f"{U}#macro/{first}:code")
    g.get_by_text("モデル: Qwen").wait_for()
    g.locator(".code [data-line='57']").wait_for()
    g.evaluate("scrollTo(0, document.querySelector(\".code [data-line='32']\").getBoundingClientRect().top - 170)")
    g.wait_for_timeout(600)
    cdp, frames, marks = g.context.new_cdp_session(g), [], {}

    def on(e):
        frames.append((e["metadata"]["timestamp"], len(frames)))
        with open(f"{folder}/{len(frames) - 1:05d}.jpg", "wb") as f:
            f.write(base64.b64decode(e["data"]))
        cdp.send("Page.screencastFrameAck", {"sessionId": e["sessionId"]})

    def mark(k):
        marks[k] = time.time()
    cdp.on("Page.screencastFrame", on)
    cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 94, "maxWidth": 1920, "maxHeight": 1080, "everyNthFrame": 1})
    mark("start")
    mark("type")
    button = g.locator(".code .h").get_by_role("button", name="Python", exact=True)
    boxes = {"send": button.bounding_box(), "row": g.locator(".code .x", has_text="「返品」").first.bounding_box(), "vba": g.locator(".code .v", has_text="返品").first.bounding_box()}
    for _ in range(26):         # slowly down, line by line
        g.mouse.wheel(0, 9)
        g.wait_for_timeout(90)
    g.wait_for_timeout(1900)
    mark("send")
    button.click()
    g.wait_for_timeout(350)
    mark("done")
    mark("cite")
    boxes["python"] = g.locator(".code .x", has_text='== "返品"').first.bounding_box()
    boxes["vba"] = g.locator(".code .v", has_text="返品").first.bounding_box()
    g.wait_for_timeout(3800)
    mark("end")
    marks.update(boxes=boxes, typing=1.0, wait=.4)
    cdp.send("Page.stopScreencast")
    json.dump({"frames": frames, "marks": marks}, open(folder + ".json", "w"))
    print(len(frames), {k: round(v - marks["start"], 1) for k, v in marks.items() if isinstance(v, float) and v > 1e6})

    g = b.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=2, locale="ja-JP")
    g.set_default_timeout(60000)

    def shot(n, full=False, **loc):
        g.wait_for_timeout(700)
        if full:
            g.evaluate("scrollTo(0, 0)")
            g.wait_for_timeout(300)
        g.screenshot(path=S + n + ".png", full_page=full)
        B[n] = {k: v.bounding_box() for k, v in loc.items()}
        print(n, flush=True)

    def page(hash_):
        g.goto(f"{U}?{time.time()}#{hash_}")          # another address, so that the page is really loaded again
        g.locator(".nav a").first.wait_for()

    page(f"macro/{first}:compare")
    g.get_by_label("よくある間違いを2つ入れた版の結果").check()
    g.get_by_role("button", name="動かして比べる").click()
    g.locator("td.diff").first.wait_for()
    g.wait_for_timeout(1200)
    shot("differ", True, verdict=g.locator(".verdict"), discount=g.locator(".cause").nth(0), rule=g.locator(".cause").nth(0).locator(".behind li").first, tax=g.locator(".cause").nth(1), round=g.locator(".cause").nth(1).locator(".behind li").nth(1), grid=g.locator(".grid table"), page=g.locator(".page > .stack"))
    g.screenshot(path=S + "result.png", full_page=True, clip={"x": 0, "y": B["differ"]["verdict"]["y"] - 165, "width": 1280, "height": 950})          # for the cover
    g.get_by_label("変換した Python を動かす").check()
    g.get_by_role("button", name="動かして比べる").click()
    g.locator(".verdict.ok").wait_for()
    g.wait_for_timeout(1200)
    shot("same", True, verdict=g.locator(".verdict"), missed=g.locator("section", has_text="このデータでは確かめられていない行").last, page=g.locator(".page > .stack"))
    page(f"macro/{first}:rules")
    g.locator("article.rule").first.wait_for()
    shot("rules", True, rule=g.locator("article.rule", has_text="T015"), page=g.locator(".page > .stack"))
    g.request.put(f"{U}api/macros/{first}", data={"notes": {"purpose": "毎月21日に、得意先ごとの請求額を出す", "owner": "営業管理課", "when": "毎月21日"}})
    with open(S + "handover.docx", "wb") as f:
        f.write(g.request.get(f"{U}api/macros/{first}/handover.docx").body())
    subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", S, S + "handover.docx"], check=True, capture_output=True)
    subprocess.run(["pdftoppm", "-r", "110", "-png", S + "handover.pdf", S + "word"], check=True)
    page(f"macro/{bills}:compare")
    g.get_by_text("自動では動かしません").wait_for()
    shot("outside", note=g.locator(".note.warn").first)
    g.request.post(f"{U}api/macros/{first}/read", data={"read": True})
    page("savings")
    g.get_by_text("計算の中身").wait_for()
    shot("savings", True, calc=g.locator("section.panel").nth(1))
    for lang in ("zh", "en", "ja"):
        page("macros")
        g.evaluate(f"localStorage.setItem('lang','{lang}')")
        page(f"macro/{first}:code")
        g.locator(".code .x p").first.wait_for()
        g.evaluate("scrollTo(0, document.querySelector(\".code [data-line='50']\").getBoundingClientRect().top - 110)")
        shot("code_" + lang)
    g.request.put(U + "core/settings", data={"engine": "none"})
    page(f"macro/{first}:summary")
    g.locator(".flow").wait_for()
    shot("noai")
    g.request.put(U + "core/settings", data={"engine": "local"})
    json.dump(B, open(S + "boxes.json", "w"))
    b.close()
