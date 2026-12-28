"""Records real use of the running app: one sentence, the steps, the stamp (frame by frame), then the screens for the other scenes.

    python film.py <work folder>      (AgentGate with a fresh sample and a model on 127.0.0.1:8776, some of the other apps running)
"""
import base64
import json
import os
import shutil
import sys
import time

from playwright.sync_api import sync_playwright

S, U, B = sys.argv[1] + "/raw/", os.environ.get("APP_URL", "http://127.0.0.1:8776/"), {}

with sync_playwright() as p:
    b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM"), args=["--lang=ja-JP"], env=dict(os.environ, LANGUAGE="ja_JP"))
    g = b.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=2, locale="ja-JP")
    g.set_default_timeout(180000)
    g.request.put(U + "api/settings", data={"name": "森"})

    # the film: one sentence with the real model
    f = b.new_page(viewport={"width": 1920, "height": 1080}, locale="ja-JP")
    f.set_default_timeout(180000)
    folder = S + "ask"
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    f.add_init_script("addEventListener('DOMContentLoaded',()=>document.documentElement.style.zoom=1.5)")
    f.goto(f"{U}#work")
    example, make = f.locator(".examples button").first, f.locator(".say button.primary")
    example.wait_for()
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
    boxes = {"example": example.bounding_box(), "send": make.bounding_box()}
    mark("start")
    f.wait_for_timeout(900)
    mark("type")
    example.click()
    f.wait_for_timeout(1100)
    mark("send")
    make.click()
    slip = f.locator(".slip.waiting")
    slip.wait_for()
    f.wait_for_timeout(400)
    mark("done")
    slip.scroll_into_view_if_needed()
    f.evaluate("scrollTo(0, document.querySelector('.slip.waiting').getBoundingClientRect().top + scrollY - 130)")
    f.wait_for_timeout(600)
    ack, press = f.locator(".ack input"), f.locator("button.seal")
    boxes |= {"slip": slip.bounding_box(), "ack": ack.bounding_box(), "seal": press.bounding_box()}
    f.wait_for_timeout(2600)
    mark("ack")
    ack.check()
    f.wait_for_timeout(900)
    mark("cite")
    press.click()
    f.locator(".seal.done").wait_for()
    f.wait_for_timeout(4500)
    mark("end")
    marks.update(boxes=boxes, typing=1.0, wait=2.2)
    cdp.send("Page.stopScreencast")
    json.dump({"frames": frames, "marks": marks}, open(folder + ".json", "w"))
    print(len(frames), {k: round(v - marks["start"], 1) for k, v in marks.items() if isinstance(v, float) and v > 1e6})
    f.close()

    def shot(n, full=False, **loc):
        g.wait_for_timeout(900)
        if full:
            g.add_style_tag(content=".top, .side { position: static !important; } .slip .result .scroll { max-height: none !important; }")
            g.evaluate("scrollTo(0, 0)")
            g.wait_for_timeout(300)
        g.screenshot(path=S + n + ".png", full_page=full)
        B[n] = {k: v.bounding_box() for k, v in loc.items()}
        print(n, flush=True)

    def page(hash_):
        g.goto(f"{U}?{time.time()}#{hash_}")          # another address, so that the page is really loaded again
        g.locator(".page > *").first.wait_for()
        g.wait_for_timeout(600)

    def drill(name):
        return g.request.post(f"{U}api/drills/{name}", data={"lang": "ja"}).json()

    page(f"run/{drill('fooled')['run']}")
    g.locator(".slip.stopped").wait_for()
    stopped = g.locator(".slip.stopped")
    shot("fooled", True, order=g.locator("mark.odd").first, slip=stopped, notes=stopped.locator(".notes li.stop").first, seal=stopped.locator(".seal"), mail=g.locator(".slip").nth(1), page=g.locator(".page"))
    swap = drill("swap")["run"]
    page(f"run/{swap}")
    g.locator(".diff ins").first.wait_for()
    shot("swap", True, note=g.locator(".slip .note.bad"), new=g.locator(".diff ins").first, slip=g.locator(".slip"), page=g.locator(".page"))
    page("drill")
    forge = g.locator(".drills > section").nth(3)
    forge.get_by_role("button").click()
    forge.locator(".note.ok").wait_for()
    shot("forge", True, found=forge.locator(".note.ok"), page=g.locator(".page"))
    g.request.post(f"{U}api/requests/{g.request.get(f'{U}api/runs/{swap}').json()['requests'][0]['id']}/refuse", data={})
    page("tools")
    g.locator(".app-box").nth(1).wait_for()
    g.evaluate("document.querySelectorAll('.app-box')[1].scrollIntoView(); scrollBy(0, -80)")
    shot("tools")
    for lang in ("zh", "en", "ja"):
        page("work")
        g.evaluate(f"localStorage.setItem('lang','{lang}')")
        page(f"run/{swap}")
        g.locator(".slip").wait_for()
        shot("look_" + lang)
    g.request.put(U + "core/settings", data={"engine": "none"})
    page("do/office.change_price")
    g.get_by_label("商品（番号か名前）").fill("トナー 黒")
    g.get_by_label("値段（円）").fill("13200")
    shot("noai")
    g.request.put(U + "core/settings", data={"engine": "local"})
    page("savings")
    g.get_by_text("計算の中身").wait_for()
    shot("savings", True, calc=g.locator("section.panel").nth(1))
    print(g.locator("section.panel").nth(1).inner_text(), flush=True)
    json.dump(B, open(S + "boxes.json", "w"))
    b.close()
