"""Records real use of the running app: the screens for the scenes, then the way from the list through the doubtful places (frame by frame).

    python film.py <work folder>      (KamiZero with a fresh sample, every paper read, and a model on 127.0.0.1:8770)
"""
import base64
import json
import os
import shutil
import sys
import time

from playwright.sync_api import sync_playwright

S, U, B = sys.argv[1] + "/raw/", os.environ.get("APP_URL", "http://127.0.0.1:8770/"), {}

with sync_playwright() as p:
    b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM"), args=["--lang=ja-JP"], env=dict(os.environ, LANGUAGE="ja_JP"))
    g = b.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=2, locale="ja-JP")
    g.set_default_timeout(120000)
    papers = g.request.get(U + "api/papers").json()["papers"]
    ids = {x["name"]: x["id"] for x in papers}

    def shot(n, full=False, **loc):
        g.wait_for_timeout(900)
        if full:
            g.add_style_tag(content=".sheet { position: static !important; max-height: none !important; }")
            g.evaluate("scrollTo(0, 0)")
            g.wait_for_timeout(300)
        g.screenshot(path=S + n + ".png", full_page=full)
        B[n] = {k: v.bounding_box() for k, v in loc.items()}
        print(n, flush=True)

    def page(hash_):
        g.goto(f"{U}?{time.time()}#{hash_}")          # another address, so that the page is really loaded again
        g.locator(".page > *").first.wait_for()
        g.wait_for_timeout(500)

    page(f"paper/{ids['scan_003.jpg']}")
    g.locator(".sheet img").wait_for()
    shot("repaired", True, digit=g.locator(".frame.open").nth(1), base=g.locator(".frame.open").first, row=g.locator("tr.open", has_text="計算が合いません"), values=g.locator("tr.open").first, page=g.locator(".desk"))
    g.screenshot(path=S + "result.png", full_page=True, clip={"x": 0, "y": 0, "width": 1280, "height": 950})          # for the cover
    page("papers")
    g.get_by_role("button", name="注意あり").click()
    g.locator("tr", has_text="scan_001").wait_for(state="detached")
    shot("warnings", True, twice=g.locator("tr", has_text="scan_004.jpg"), bank=g.locator("tr", has_text="ひばり運輸_12月分"), page=g.locator(".page > .stack"))
    page(f"paper/{ids['ひばり運輸_12月分.pdf']}")
    g.locator(".finding").wait_for()
    shot("account", True, finding=g.locator(".finding"), page=g.locator(".desk"))
    g.locator("details.letter summary").click()
    g.get_by_role("button", name="AIで文面を整える").click()
    g.locator(".letter .note.ok").wait_for()
    g.add_style_tag(content=".top, .side { position: static !important; }")
    g.wait_for_timeout(300)
    g.locator("details.letter").screenshot(path=S + "ai.png")
    for lang in ("zh", "en", "ja"):
        page("papers")
        g.evaluate(f"localStorage.setItem('lang','{lang}')")
        page("todo")
        g.locator(".shot img").wait_for()
        shot("look_" + lang)
    g.request.put(U + "core/settings", data={"engine": "none"})
    page("papers")
    g.locator("table.papers").wait_for()
    g.evaluate("scrollTo(0, 0)")
    shot("noai")
    g.request.put(U + "core/settings", data={"engine": "local"})

    # the film
    f = b.new_page(viewport={"width": 1920, "height": 1080}, locale="ja-JP")
    f.set_default_timeout(60000)
    folder = S + "ask"
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    f.add_init_script("addEventListener('DOMContentLoaded',()=>document.documentElement.style.zoom=1.5)")
    f.goto(f"{U}#papers")
    f.get_by_text("すべて 13").wait_for()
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
    tile = f.locator("a.tile").first
    boxes = {"send": tile.bounding_box()}
    mark("start")
    f.wait_for_timeout(1500)
    mark("type")
    f.wait_for_timeout(1700)
    mark("send")
    tile.click()
    f.locator(".shot img").wait_for()
    f.wait_for_timeout(700)
    mark("done")
    boxes["shot"], boxes["ok"], boxes["form"] = f.locator(".shot").bounding_box(), f.get_by_role("button", name="これでよい").bounding_box(), f.locator("form.look").bounding_box()
    f.wait_for_timeout(2300)
    mark("cite")
    for n in (2, 3, 4):
        f.keyboard.press("Enter")
        f.get_by_text(f"{n} / 4").wait_for()
        f.wait_for_timeout(1500)
    f.keyboard.press("Enter")
    f.get_by_text("すべて見ました").wait_for()
    f.wait_for_timeout(4000)
    mark("end")
    marks.update(boxes=boxes, typing=1.0, wait=2)
    cdp.send("Page.stopScreencast")
    json.dump({"frames": frames, "marks": marks}, open(folder + ".json", "w"))
    print(len(frames), {k: round(v - marks["start"], 1) for k, v in marks.items() if isinstance(v, float) and v > 1e6})

    # all papers finished in four minutes, as the film assumes
    for x in papers:
        g.request.post(f"{U}api/papers/{x['id']}/done", data={"seconds": 240 / len(papers)})
    page("savings")
    g.get_by_text("計算の中身").wait_for()
    shot("savings", True, calc=g.locator("section.panel").nth(1))
    print(g.locator("section.panel").nth(1).inner_text(), flush=True)
    json.dump(B, open(S + "boxes.json", "w"))
    b.close()
