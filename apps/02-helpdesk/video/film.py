"""Records real use of the running app: a question (frame by frame), then the screens for the other scenes.

    python film.py <work folder>      (HelpDesk AI with a model and fresh sample data on 127.0.0.1:8766)
"""
import base64
import json
import os
import shutil
import sys
import time

from playwright.sync_api import sync_playwright

S, U, B = sys.argv[1] + "/raw/", "http://127.0.0.1:8766/", {}
QUESTION, AGAIN = "家からVPNにつながりません", "Web会議で、自分の声だけ相手に聞こえません"

with sync_playwright() as p:
    b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM"), args=["--lang=ja-JP"], env=dict(os.environ, LANGUAGE="ja_JP"))
    g = b.new_page(viewport={"width": 1920, "height": 1080}, locale="ja-JP")
    g.set_default_timeout(90000)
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
    t.press_sequentially(QUESTION, delay=50)
    g.wait_for_timeout(250)
    send = g.get_by_role("button", name="相談する", exact=True)
    box = lambda l: l.bounding_box()  # noqa: E731
    boxes = {"send": box(send)}
    mark("send")
    send.click()
    g.get_by_role("button", name="解決した", exact=True).wait_for()
    mark("done")
    g.wait_for_timeout(700)
    mark("cite")
    boxes.update(body=box(g.locator(".a .body")), check=box(g.locator(".note.ok").first), cite=box(g.locator("button.cite").first), solved=box(g.get_by_role("button", name="解決した", exact=True)))
    g.wait_for_timeout(1500)
    mark("end")
    marks.update(boxes=boxes, wait=2.6)
    cdp.send("Page.stopScreencast")
    json.dump({"frames": frames, "marks": marks}, open(folder + ".json", "w"))
    print(len(frames), {k: round(v - marks["start"], 1) for k, v in marks.items() if isinstance(v, float) and v > 1e6})
    g.get_by_role("button", name="解決した", exact=True).click()

    g = b.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=2, locale="ja-JP")
    g.set_default_timeout(90000)

    def shot(n, full=False, **loc):
        g.wait_for_timeout(700)
        g.screenshot(path=S + n + ".png", full_page=full)
        B[n] = {k: v.bounding_box() for k, v in loc.items()}
        print(n, flush=True)

    def button(n, exact=False):
        return g.get_by_role("button", name=n, exact=exact)
    g.goto(U + "#insight")
    g.get_by_text("くり返し来るのに").wait_for()
    shot("insight", True, row=g.locator("tbody tr").filter(has_text="オンライン会議").last)
    button("手順書の下書きを作る").first.click()
    g.get_by_text("公開すると、次から同じ相談に").wait_for()
    shot("draft", True, note=g.locator(".note").first, editor=g.locator(".desk .panel").first, source=g.locator(".desk > .panel").last, publish=button("公開する", True))
    button("公開する", True).click()
    g.get_by_text("試しに、もとの相談").wait_for()
    g.wait_for_timeout(4600)       # the short message at the bottom goes away
    shot("published", False, note=g.locator(".note.ok").first)
    g.goto(U + "#ask")
    g.locator(".composer textarea").fill(AGAIN)
    g.keyboard.press("Enter")
    button("解決した", True).wait_for()
    print(g.locator(".a .body").inner_text())
    shot("again", False, body=g.locator(".a .body"), card=g.locator(".a"))
    button("解決した", True).click()
    g.reload()
    g.locator(".composer textarea").fill("会社のスマホを、電車に置き忘れました")
    g.keyboard.press("Enter")
    g.locator(".phone").wait_for()
    g.locator(".siren").wait_for()
    shot("alarm", True, phone=g.locator(".phone"), head=g.locator(".alarm > header"), card=g.locator(".alarm"))
    g.goto(U + "#inbox")
    g.locator("tr.hot").wait_for()
    shot("inbox", False, siren=g.locator(".siren"), row=g.locator("tr.hot"))
    g.goto(U + "#savings")
    g.get_by_text("計算の中身").wait_for()
    shot("savings", True, calc=g.locator("section.panel").nth(1))
    g.goto(U + "#settings")
    g.locator("section.panel").first.wait_for()
    g.wait_for_timeout(500)
    g.locator("section.panel").first.screenshot(path=S + "settings_top.png")
    waiting = g.request.get(U + "api/pulse").json()["urgent"][0]["id"]
    g.request.put(U + f"api/tickets/{waiting}", data={"version": g.request.get(U + f"api/tickets/{waiting}").json()["version"], "status": "answered", "answer": "端末を止めました。"})
    for l in ("zh", "en", "ja"):
        g.evaluate(f"localStorage.setItem('lang','{l}')")
        g.goto(U + "?" + l + "#ask")
        g.locator(".examples button").first.wait_for()
        shot("ask_" + l)
    g.request.put(U + "core/settings", data={"engine": "none"})
    g.goto(U + "?n#ask")
    button("パスワードを何回か").click()
    g.locator(".a .source").first.wait_for()
    shot("noai")
    g.request.put(U + "core/settings", data={"engine": "local"})
    json.dump(B, open(S + "boxes.json", "w"))
    b.close()
