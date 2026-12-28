"""Records real use of the running app: the way from a question to the old answer (frame by frame), then the screens for the other scenes.

    python film.py <work folder>      (StrataDB with a fresh sample, the search model and a language model on 127.0.0.1:8777)
"""
import base64
import json
import os
import shutil
import sys
import time

from playwright.sync_api import sync_playwright

S, U, B = sys.argv[1] + "/raw/", os.environ.get("APP_URL", "http://127.0.0.1:8777/"), {}

with sync_playwright() as p:
    b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM"), args=["--lang=ja-JP"], env=dict(os.environ, LANGUAGE="ja_JP"))
    g = b.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=2, locale="ja-JP")
    g.set_default_timeout(180000)

    def shot(n, full=False, **loc):
        g.wait_for_timeout(700)
        if full:
            g.add_style_tag(content=".top, .side { position: static !important; }")
            g.evaluate("scrollTo(0, 0)")
            g.wait_for_timeout(300)
        g.screenshot(path=S + n + ".png", full_page=full)
        B[n] = {k: v.bounding_box() for k, v in loc.items()}
        print(n, flush=True)

    def page(hash_):
        g.goto(f"{U}?{time.time()}#{hash_}")          # another address, so that the page is really loaded again
        g.locator(".page > *").first.wait_for()
        g.wait_for_timeout(500)

    # the month first, while nothing is asked yet
    page("home")
    g.locator("details.panel summary").first.click()
    shot("home", True, amount=g.locator(".hero .yen"), formula=g.locator(".formula"), table=g.locator("details.panel table"), page=g.locator(".main"))
    print(g.locator(".hero").inner_text(), g.locator(".facts").inner_text(), flush=True)
    assert "954" in g.locator(".hero .yen").inner_text() and "362" in g.locator(".facts").inner_text(), "text.json names these numbers"

    for lang in ("zh", "en", "ja"):
        g.evaluate(f"localStorage.setItem('lang','{lang}')")
        page("home")
        shot("look_" + lang)

    f = b.new_page(viewport={"width": 1920, "height": 1080}, locale="ja-JP")
    f.set_default_timeout(60000)
    folder = S + "ask"
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    f.add_init_script("addEventListener('DOMContentLoaded',()=>document.documentElement.style.zoom=1.5)")
    f.goto(f"{U}#ask")
    button = f.locator(".tries button").nth(1)
    button.wait_for()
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
    boxes = {"send": button.bounding_box()}
    mark("start")
    f.wait_for_timeout(1300)
    mark("type")
    f.wait_for_timeout(1500)
    mark("send")
    button.click()
    old = f.locator("article.old")
    old.wait_for()
    mark("done")
    f.evaluate("scrollTo(0, document.body.scrollHeight)")
    f.wait_for_timeout(900)
    boxes |= {"card": old.bounding_box(), "body": old.locator(".body").bounding_box(), "was": old.locator(".was").bounding_box()}
    f.wait_for_timeout(1600)
    mark("cite")
    f.wait_for_timeout(8000)
    mark("end")
    marks.update(boxes=boxes, typing=1.0, wait=.3)
    cdp.send("Page.stopScreencast")
    json.dump({"frames": frames, "marks": marks}, open(folder + ".json", "w"))
    print(len(frames), {k: round(v - marks["start"], 1) for k, v in marks.items() if isinstance(v, float) and v > 1e6})
    f.close()

    # alike, but another thing
    page("ask")
    g.locator(".tries button").nth(2).click()
    g.locator("article.near").wait_for()
    shot("near", True, now=g.locator("article.near .pair > div").nth(1), card=g.locator("article.near"), page=g.locator(".main"))
    # 「今月」, asked last month: the real model reads the text again
    page("ask")
    asked = time.time()
    month = g.locator(".tries button").nth(4)
    month.click()
    g.get_by_text("この答えを覚えました").wait_for()
    print("the model needed", round(time.time() - asked), "s:", g.locator("article .body").inner_text(), flush=True)
    assert "18日" in g.locator("article .body").inner_text()
    shot("month", True, answer=g.locator("article .body"), button=month, card=g.locator("article"), page=g.locator(".main"))
    page("home")
    shot("held", True, first=g.locator("ul.held li").first, page=g.locator(".main"))
    shutil.copy(S + "home.png", S + "result.png")          # for the cover

    # two cards of the last scene, from a narrow window so that the letters stay large
    n = b.new_page(viewport={"width": 520, "height": 900}, device_scale_factor=2, locale="ja-JP")
    n.goto(U + "#settings")
    n.get_by_role("button", name="こわれていないか点検する").click()
    n.get_by_text("すべて正しいことを確かめました").wait_for()
    n.wait_for_timeout(5000)
    n.locator("section.panel", has_text="こわれていないか点検する").evaluate("(e) => scrollBy(0, e.getBoundingClientRect().top - 12)")
    n.wait_for_timeout(300)
    n.screenshot(path=S + "engine.png")
    n.goto(U + "#connect")
    n.locator("table.switches").wait_for()
    n.wait_for_timeout(500)
    n.locator("table.switches").evaluate("(t) => t.scrollIntoView()")
    n.wait_for_timeout(300)
    n.screenshot(path=S + "connect.png")
    json.dump(B, open(S + "boxes.json", "w"))
    b.close()
