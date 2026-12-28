"""Records real use of the running app: from words to a flow (frame by frame), then the screens for the scenes.

    python film.py <work folder>      (FlowForge AI with a fresh sample and a model on 127.0.0.1:8774)
"""
import base64
import json
import os
import shutil
import sys
import time

from playwright.sync_api import sync_playwright

S, U, B = sys.argv[1] + "/raw/", os.environ.get("APP_URL", "http://127.0.0.1:8774/"), {}
SAY = "毎週月曜の8時半に、在庫表で在庫数が発注点より少ない品物を探して、あれば発注メールの下書きを作って。なければ「発注はありません」とお知らせして。"

with sync_playwright() as p:
    b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM"), args=["--lang=ja-JP"], env=dict(os.environ, LANGUAGE="ja_JP"))
    g = b.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=2, locale="ja-JP")
    g.set_default_timeout(180000)

    def call(path, method="get", **data):
        r = getattr(g.request, method)(U + path, data=data) if method != "get" else g.request.get(U + path)
        assert r.ok, (path, r.text())
        return r.json()

    def shot(n, **loc):
        g.wait_for_timeout(700)
        g.add_style_tag(content=".top, .side, .editor { position: static !important; } .editor { max-height: none !important; }")
        g.evaluate("scrollTo(0, 0)")
        g.wait_for_timeout(300)
        g.screenshot(path=S + n + ".png", full_page=True)
        B[n] = {k: v.bounding_box() for k, v in loc.items()}
        print(n, flush=True)

    def page(hash_):
        g.goto(f"{U}?{time.time()}#{hash_}")          # another address, so that the page is really loaded again
        g.locator(".page > *").first.wait_for()
        g.wait_for_timeout(500)

    f = b.new_page(viewport={"width": 1920, "height": 1080}, locale="ja-JP")
    f.set_default_timeout(400000)
    folder = S + "ask"
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    f.add_init_script("addEventListener('DOMContentLoaded',()=>document.documentElement.style.zoom=1.5)")
    f.goto(f"{U}#make")
    wish = f.locator("textarea.wish")
    wish.wait_for()
    f.wait_for_timeout(1000)
    cdp, frames, marks = f.context.new_cdp_session(f), [], {}

    def on(e):
        frames.append((e["metadata"]["timestamp"], len(frames)))
        with open(f"{folder}/{len(frames) - 1:05d}.jpg", "wb") as out:
            out.write(base64.b64decode(e["data"]))
        cdp.send("Page.screencastFrameAck", {"sessionId": e["sessionId"]})

    def mark(k):
        marks[k] = time.time()
    cdp.on("Page.screencastFrame", on)
    cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 94, "maxWidth": 1920, "maxHeight": 1080, "everyNthFrame": 1})
    send = f.get_by_role("button", name="流れを作る", exact=True)
    boxes = {"wish": wish.bounding_box(), "send": send.bounding_box()}
    mark("start")
    wish.click()
    mark("type")
    f.keyboard.type(SAY, delay=45)
    f.wait_for_timeout(700)
    mark("send")
    send.click()
    step = f.locator(".step", has_text="行をしぼる")
    step.wait_for()
    f.wait_for_timeout(300)
    mark("done")
    f.evaluate("scrollTo(0, 0)")
    f.wait_for_timeout(200)
    f.evaluate("document.querySelector('.bench').scrollIntoView({ block: 'start' }); scrollBy(0, -120)")
    f.wait_for_timeout(900)
    boxes["step"] = step.bounding_box()
    mark("cite")
    step.click()
    quote = f.locator(".editor .quote")
    quote.wait_for()
    f.wait_for_timeout(300)
    boxes["quote"] = quote.bounding_box()
    f.wait_for_timeout(5000)
    mark("end")
    marks.update(boxes=boxes, typing=2.2, wait=1.6)
    cdp.send("Page.stopScreencast")
    json.dump({"frames": frames, "marks": marks}, open(folder + ".json", "w"))
    print(len(frames), {k: round(v - marks["start"], 1) for k, v in marks.items() if isinstance(v, float) and v > 1e6})
    fid = f.url.split("/")[-1]
    f.close()

    page(f"flow/{fid}")
    g.get_by_role("button", name="練習を始める").click()
    g.locator(".rehearsal").wait_for()
    shot("rehearsal", made=g.locator(".files li.new").first, days=g.locator("table.days"), page=g.locator(".rehearsal"))
    g.locator(".gates").get_by_role("button", name="下見する").click()
    g.locator(".verdict-box.warn").wait_for()
    shot("look", list=g.locator("section.panel:has(.deed-table)"), page=g.locator(".page"))
    g.get_by_role("button", name="この内容で実行する").first.click()
    g.locator("dialog").get_by_role("button", name="この内容で実行する").click()
    g.locator(".verdict-box.ok").wait_for()
    shot("done", undo=g.get_by_role("button", name="実行を取り消す"), page=g.locator(".page"))

    # once a week, for a month: three more runs
    for _ in range(3):
        r = call(f"api/flows/{fid}/preview", "post")
        assert call(f"api/runs/{r['id']}/approve", "post", digest=r["digest"])["state"] == "done"
    page("savings")
    g.get_by_text("計算の中身").wait_for()
    shot("savings", calc=g.locator("section.panel").nth(1))
    print(g.locator("section.panel").nth(1).inner_text(), flush=True)
    page("folders")
    shot("folders")
    for lang, name in (("zh", "库存不足"), ("en", "Draft an order"), ("ja", "在庫が少ない")):
        call(f"api/samples?lang={lang}", "post")
        g.evaluate(f"localStorage.setItem('lang','{lang}')")
        page("flows")
        g.locator(".flow-card a", has_text=name).first.click()
        g.locator(".step").first.wait_for()
        g.wait_for_timeout(500)
        g.evaluate("document.querySelector('.bench').scrollIntoView({ block: 'start' }); scrollBy(0, -90)")
        g.wait_for_timeout(300)
        g.screenshot(path=S + f"look_{lang}.png")
    g.request.put(U + "core/settings", data={"engine": "none"})
    page("make")
    g.locator(".template").first.scroll_into_view_if_needed()
    g.evaluate("document.querySelector('.page h2').scrollIntoView({ block: 'start' }); scrollBy(0, -90)")
    g.wait_for_timeout(2500)
    g.screenshot(path=S + "noai.png")
    g.request.put(U + "core/settings", data={"engine": "local"})
    json.dump(B, open(S + "boxes.json", "w"))
    b.close()
