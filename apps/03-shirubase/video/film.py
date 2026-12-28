"""Records real use of the running app: a question (frame by frame), then the screens for the other scenes.

    python film.py <work folder>      (ShiruBase with both models, fresh sample data and all pairs compared, on 127.0.0.1:8767)
"""
import base64
import json
import os
import shutil
import sys
import time

from playwright.sync_api import sync_playwright

S, U, B = sys.argv[1] + "/raw/", "http://127.0.0.1:8767/", {}
QUESTION = "京都に出張します。ホテル代はいくらまで出ますか？"

with sync_playwright() as p:
    b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM"), args=["--lang=ja-JP"], env=dict(os.environ, LANGUAGE="ja_JP"))
    g = b.new_page(viewport={"width": 1920, "height": 1080}, locale="ja-JP")
    g.set_default_timeout(240000)
    people = {x["dept"]: x["id"] for x in g.request.get(U + "api/info").json()["people"]}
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
    cdp.on("Page.screencastFrame", on)
    cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 94, "maxWidth": 1920, "maxHeight": 1080, "everyNthFrame": 1})
    mark("start")
    g.wait_for_timeout(300)
    t = g.locator(".composer textarea")
    t.click()
    mark("type")
    t.press_sequentially(QUESTION, delay=45)
    g.wait_for_timeout(250)
    send = g.get_by_role("button", name="調べる", exact=True)
    boxes = {"send": send.bounding_box()}
    mark("send")
    send.click()
    g.locator(".a .note.ok").wait_for()
    g.wait_for_timeout(700)
    mark("done")
    mark("cite")
    boxes.update(body=g.locator(".a .body").bounding_box(), clause=g.locator(".a .clause").first.bounding_box(), coming=g.locator(".a .notice", has_text="から変わります").first.bounding_box())
    g.wait_for_timeout(1500)
    mark("end")
    marks.update(boxes=boxes, typing=.8, wait=2.2)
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

    def look_as(dept):
        g.goto(U)
        g.locator(".who select").wait_for()       # the page writes its own choice first
        g.evaluate(f"localStorage.setItem('shirubase.me', {people[dept]})")
    look_as("営業部")
    g.goto(U + "?a#ask")
    g.locator(".composer textarea").fill(QUESTION)
    g.keyboard.press("Enter")
    g.locator(".a .note.ok").wait_for()
    shot("answer", True, body=g.locator(".a .body"))
    button("役に立った").click()
    look_as("総務部")
    g.goto(U + "?b#checks")
    g.locator(".finding").first.wait_for()
    shot("conflicts", True, both=g.locator(".finding .both", has_text="10日以内").first, second=g.locator(".finding .both", has_text="1泊").first, moved=g.locator(".finding", has_text="改定で「").first, page=g.locator(".page > .stack"))
    g.goto(U + "?c#docs")
    g.get_by_role("link", name="出張旅費規程").first.click()
    g.locator("ins").first.wait_for()
    shot("revision", True, changed=g.locator(".clause", has_text="第7条（宿泊費）").first, impact=g.locator("section", has_text="ほかの規程").last, page=g.locator(".page > .stack"))
    look_as("人事部")
    g.goto(U + "?d#docs")
    g.locator("tbody tr").first.wait_for()
    shot("docs_hr", hr=g.locator("tr", has_text="人事評価・賞与の運用要領"), who=g.locator(".who"))
    look_as("営業部")
    g.goto(U + "?e#docs")
    g.locator("tbody tr").first.wait_for()
    shot("docs_sales", who=g.locator(".who"), table=g.locator("table"))
    look_as("総務部")
    g.goto(U + "?f#checks")
    card = g.locator(".finding", has_text="1泊").first
    card.get_by_role("combobox").select_option("fixed")
    g.get_by_text("30分の削減として記録しました").wait_for()
    g.goto(U + "#savings")
    g.get_by_text("計算の中身").wait_for()
    g.wait_for_timeout(4600)       # the short message at the bottom goes away
    shot("savings", True, calc=g.locator("section.panel").nth(1))
    g.goto(U + "#settings")
    g.locator("section.panel").first.wait_for()
    g.wait_for_timeout(500)
    g.locator("section.panel").first.screenshot(path=S + "settings_top.png")
    look_as("営業部")
    for l in ("zh", "en", "ja"):
        g.locator(".who select").wait_for()
        g.evaluate(f"localStorage.setItem('lang','{l}')")
        g.goto(U + "?" + l + "#ask")
        g.locator(".examples button").first.wait_for()
        shot("ask_" + l)
    g.request.put(U + "core/settings", data={"engine": "none"})
    g.goto(U + "?n#ask")
    g.locator(".composer textarea").fill("宿泊費の上限は？")
    g.keyboard.press("Enter")
    g.locator(".a .clause").first.wait_for()
    g.wait_for_timeout(400)
    g.evaluate("scrollTo(0, 0)")
    shot("noai")
    g.request.put(U + "core/settings", data={"engine": "local"})
    json.dump(B, open(S + "boxes.json", "w"))
    b.close()
