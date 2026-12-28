"""Records real use of the running app: a question (frame by frame), then the screens for the other scenes.

    python film.py <work folder>      (InsightDesk AI with a model and fresh sample data on 127.0.0.1:8768)
"""
import base64
import json
import os
import shutil
import sys
import time

from playwright.sync_api import sync_playwright

S, U, B = sys.argv[1] + "/raw/", "http://127.0.0.1:8768/", {}
QUESTION = "先月の売上を、支店ごとに前年と比べて"

with sync_playwright() as p:
    b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM"), args=["--lang=ja-JP"], env=dict(os.environ, LANGUAGE="ja_JP"))
    g = b.new_page(viewport={"width": 1920, "height": 1080}, locale="ja-JP")
    g.set_default_timeout(240000)
    folder = S + "ask"
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    g.add_init_script("addEventListener('DOMContentLoaded',()=>document.documentElement.style.zoom=1.5)")
    g.goto(U)
    g.locator(".examples button").first.wait_for()
    g.wait_for_timeout(500)
    cdp, frames, marks = g.context.new_cdp_session(g), [], {}

    def on(e):
        frames.append((e["metadata"]["timestamp"], len(frames)))
        with open(f"{folder}/{len(frames) - 1:05d}.jpg", "wb") as f:
            f.write(base64.b64decode(e["data"]))
        cdp.send("Page.screencastFrameAck", {"sessionId": e["sessionId"]})

    def mark(k):
        marks[k] = time.time()

    def box(locator):
        return locator.bounding_box()
    cdp.on("Page.screencastFrame", on)
    cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 94, "maxWidth": 1920, "maxHeight": 1080, "everyNthFrame": 1})
    mark("start")
    g.wait_for_timeout(300)
    t = g.locator(".composer textarea")
    t.click()
    mark("type")
    t.press_sequentially(QUESTION, delay=45)
    g.wait_for_timeout(250)
    send = g.get_by_role("button", name="条件を確かめる")
    boxes = {"send": box(send)}
    mark("send")
    send.click()
    g.locator(".explain").wait_for()
    g.wait_for_timeout(300)
    run = g.get_by_role("button", name="この内容で集計する")
    boxes.update(explain=box(g.locator(".explain")), run=box(run))
    g.wait_for_timeout(2300)
    mark("done")
    run.click()
    g.locator(".said").wait_for()
    g.wait_for_timeout(400)
    mark("cite")
    boxes.update(said=box(g.locator(".said")), chart=box(g.locator("figure.chart")))
    g.wait_for_timeout(1500)
    mark("end")
    marks.update(boxes=boxes, typing=.7, wait=60)       # nothing is played faster: there is no waiting in this scene
    cdp.send("Page.stopScreencast")
    json.dump({"frames": frames, "marks": marks}, open(folder + ".json", "w"))
    print(len(frames), {k: round(v - marks["start"], 1) for k, v in marks.items() if isinstance(v, float) and v > 1e6})

    g = b.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=2, locale="ja-JP")
    g.set_default_timeout(240000)

    def shot(n, full=False, **loc):
        g.wait_for_timeout(700)
        if full:
            g.evaluate("scrollTo(0, 0)")
        g.screenshot(path=S + n + ".png", full_page=full)
        B[n] = {k: v.bounding_box() for k, v in loc.items()}
        print(n, flush=True)

    def button(n, exact=False):
        return g.get_by_role("button", name=n, exact=exact)

    def ask(q):
        g.locator(".composer textarea").fill(q)
        g.keyboard.press("Enter")
    g.goto(U + "#ask")
    ask(QUESTION)
    button("この内容で集計する").click()
    g.locator(".said").wait_for()
    shot("result", True, check=g.locator(".note.ok"), chart=g.locator("figure.chart"), table=g.locator("table").first)
    button("役に立った").click()
    button("画面から消す").click()
    ask("運送代を月ごとに")
    g.get_by_text("と読みました（AI）").wait_for()
    shot("word", True, note=g.locator(".card .note").first, explain=g.locator(".explain"))
    button("画面から消す").click()
    ask("在庫が少ない商品は？")
    g.get_by_text("このデータにはありません").wait_for()
    shot("absent", True, note=g.locator(".note.warn").first)
    button("画面から消す").click()
    g.goto(U + "#monthly")
    button("の月報を作る").click()
    g.locator(".guess").first.wait_for()
    shot("report", True, summary=g.locator(".summary"), twice=g.locator(".doubts .note").nth(0), digit=g.locator(".doubts .note").nth(1), drivers=g.locator(".sheet section").filter(has_text="増減を動かした所").last, page=g.locator(".sheet"))
    button("内容を確認した").click()
    g.get_by_role("dialog").get_by_role("button", name="内容を確認した").click()
    g.get_by_text("確認済み").first.wait_for()
    g.goto(U + "#savings")
    g.get_by_text("計算の中身").wait_for()
    g.wait_for_timeout(4600)       # the short message at the bottom goes away
    shot("savings", True, calc=g.locator("section.panel").nth(1))
    g.goto(U + "#settings")
    g.locator("section.panel").first.wait_for()
    g.wait_for_timeout(500)
    g.locator("section.panel").first.screenshot(path=S + "settings_top.png")
    for l in ("zh", "en", "ja"):
        g.evaluate(f"localStorage.setItem('lang','{l}')")
        g.goto(U + "?" + l + "#ask")
        g.locator(".examples button").first.wait_for()
        shot("ask_" + l)
    g.request.put(U + "core/settings", data={"engine": "none"})
    g.goto(U + "?n#ask")
    button("大阪の売上の推移").click()
    button("この内容で集計する").click()
    g.locator(".lineplot").wait_for()
    shot("noai")
    g.request.put(U + "core/settings", data={"engine": "local"})
    json.dump(B, open(S + "boxes.json", "w"))
    b.close()
