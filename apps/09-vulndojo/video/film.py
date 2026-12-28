"""Records real use of the running app: the four stages of one weak point playing through (frame by frame), and the stills for the other scenes.

    python film.py <work folder>      (VulnDojo with a model on 127.0.0.1:8773, and LogSentinel AI on 8772, with the sample)
"""
import base64
import json
import os
import shutil
import sys
import time

from playwright.sync_api import sync_playwright

S, U, B = sys.argv[1] + "/raw/", os.environ.get("APP_URL", "http://127.0.0.1:8773/"), {}
os.makedirs(S, exist_ok=True)

with sync_playwright() as b:
    br = b.chromium.launch(executable_path=os.environ.get("CHROMIUM"), args=["--lang=ja-JP"], env=dict(os.environ, LANGUAGE="ja_JP"))
    g = br.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=2, locale="ja-JP")
    g.set_default_timeout(180000)
    api = g.request

    def reset():
        api.post(U + "api/dojo/restart")
        api.post(U + "api/sentinel")          # let LogSentinel AI watch, so the film shows a real judgement
    reset()

    def shot(name, full=False, **loc):
        g.wait_for_timeout(600)
        if full:
            g.add_style_tag(content=".top, .side { position: static !important; }")
            g.evaluate("scrollTo(0, 0)")
            g.wait_for_timeout(300)
        g.screenshot(path=S + name + ".png", full_page=full)
        B[name] = {k: v.bounding_box() for k, v in loc.items()}
        print(name, flush=True)

    def page(hash_):
        g.goto(f"{U}?{time.time()}#{hash_}")
        g.locator(".page > *").first.wait_for()
        g.wait_for_timeout(500)

    # -- the film: the lesson playing through, recorded frame by frame --------------------------------------------------
    f = br.new_page(viewport={"width": 1920, "height": 1080}, locale="ja-JP")
    f.set_default_timeout(120000)
    folder = S + "ask"
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    f.add_init_script("addEventListener('DOMContentLoaded',()=>document.documentElement.style.zoom=1.5)")
    f.goto(f"{U}#lesson/sqli")
    f.locator(".four .stage").first.wait_for()
    f.wait_for_timeout(800)
    cdp, frames, marks = f.context.new_cdp_session(f), [], {}

    def on(e):
        frames.append((e["metadata"]["timestamp"], len(frames)))
        with open(f"{folder}/{len(frames) - 1:05d}.jpg", "wb") as out:
            out.write(base64.b64decode(e["data"]))
        cdp.send("Page.screencastFrameAck", {"sessionId": e["sessionId"]})

    def mark(k):
        marks[k] = time.time()
    stage = lambda n: f.locator(".four .stage").nth(n)          # noqa: E731
    boxes = {"s1": stage(0).bounding_box(), "s2": stage(1).bounding_box(), "s3": stage(2).bounding_box(), "s4": stage(3).bounding_box(), "play": f.get_by_role("button", name="通しで見る").bounding_box()}
    cdp.on("Page.screencastFrame", on)
    cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 92, "maxWidth": 1920, "maxHeight": 1080, "everyNthFrame": 1})
    mark("start")
    f.wait_for_timeout(900)
    mark("send")          # (build.py speeds up the stretch between send and done)
    f.get_by_role("button", name="通しで見る").click()
    f.locator(".four .stage").nth(0).get_by_text("攻撃が通りました").wait_for()
    mark("attacked")
    f.wait_for_timeout(200)
    boxes["proof"] = stage(0).locator("code.box.hit").bounding_box()
    f.locator(".four .stage").nth(2).get_by_text("店を起動し直しました").wait_for()
    mark("cite")          # (build.py's name for the moment the camera settles)
    f.wait_for_timeout(200)
    boxes["repair"] = stage(2).locator("pre.diff").bounding_box()
    f.locator(".note.ok", has_text="同じ攻撃が、もう通りません").wait_for()
    mark("done")
    f.wait_for_timeout(5500)          # LogSentinel AI's judgement arrives on the "again" step
    boxes["again"] = stage(3).locator(".verdict").first.bounding_box()
    f.wait_for_timeout(2500)
    mark("end")
    marks["type"], marks["typing"], marks["wait"] = marks["send"], 1.0, 3.3
    marks.update(boxes=boxes)
    cdp.send("Page.stopScreencast")
    json.dump({"frames": frames, "marks": marks}, open(folder + ".json", "w"))
    print(len(frames), {k: round(v - marks["start"], 1) for k, v in marks.items() if isinstance(v, float)})
    f.close()

    # -- the stills --------------------------------------------------------------------------------------------------
    api.post(U + "api/dojo/all")          # so the dojo picture shows results for all ten
    page("dojo")
    g.locator(".tile").first.wait_for()
    shot("dojo", True, tiles=g.locator(".tiles"), rows=g.locator(".holes"))

    page("report/1")
    api.post(U + "api/dojo/all")
    page("report/1")
    g.locator("details.finding").first.wait_for()
    g.locator("details.finding.ok", has_text="Application Error Disclosure").locator("summary").first.click()
    g.wait_for_timeout(400)
    shot("report", True, tiles=g.locator(".tiles"), false=g.locator("details.finding.ok", has_text="Application Error Disclosure"), top=g.locator("details.finding").first)

    page("paper/1")
    g.locator("textarea.paper-text").wait_for()
    g.wait_for_timeout(300)
    shot("paper", True, text=g.locator("textarea.paper-text"), page=g.locator(".paper-desk"))
    g.screenshot(path=S + "cover.png", full_page=True, clip={"x": 0, "y": 0, "width": 1280, "height": 900})
    json.dump(B, open(S + "boxes.json", "w"))
    api.delete(U + "api/sentinel")
    br.close()
