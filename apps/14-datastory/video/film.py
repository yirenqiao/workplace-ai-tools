"""Records real use of the running app: one film (the article is read, a number is opened, a wrong number is caught), then the still pictures.

    python film.py <work folder>      (DataStory without any article on 127.0.0.1:8778)

The film runs by a timetable, because the template cuts it into three scenes: reading from second 0, the number from 12, the editor from 24.
"""
import base64
import json
import os
import shutil
import sys
import time

from playwright.sync_api import sync_playwright

S, U, B = sys.argv[1] + "/raw/", os.environ.get("APP_URL", "http://127.0.0.1:8778/"), {}
READ, PROVE, WRITE, END = 0, 12, 24, 37
WRONG = "2024年6月の朝市の来場者数は17,861人だった。"

with sync_playwright() as p:
    b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM"), args=["--lang=ja-JP", "--disable-features=IsolateSandboxedIframes"], env=dict(os.environ, LANGUAGE="ja_JP"))
    c = b.new_context(viewport={"width": 1280, "height": 720}, device_scale_factor=1.5, locale="ja-JP")
    ask = c.request

    def make(sample, lang):
        sid = ask.post(f"{U}api/samples/{sample}", data={"lang": lang}).json()["id"]
        return ask.post(f"{U}api/stories", data={"source": sid, "lang": lang}).json()["id"], sid
    story, sid = make("visitors", "ja")
    view = ask.get(f"{U}api/stories/{story}").json()
    part = next(x["id"] for x in view["chapters"] if x["kind"] == "break")
    ask.put(f"{U}api/stories/{story}", data={"order": [part] + [x["id"] for x in view["chapters"] if x["id"] != part]})

    f = c.new_page()
    f.set_default_timeout(60000)
    f.goto(f"{U}#stories")
    f.locator(".nav a").first.wait_for()
    f.goto(f"{U}api/stories/{story}/page")
    f.locator("h1").wait_for()
    f.wait_for_timeout(2500)
    folder = S + "ask"
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    cdp, frames, boxes = c.new_cdp_session(f), [], {}

    def on(e):
        frames.append((e["metadata"]["timestamp"], len(frames)))
        with open(f"{folder}/{len(frames) - 1:05d}.jpg", "wb") as out:
            out.write(base64.b64decode(e["data"]))
        cdp.send("Page.screencastFrameAck", {"sessionId": e["sessionId"]})
    cdp.on("Page.screencastFrame", on)
    cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 95, "maxWidth": 1920, "maxHeight": 1080, "everyNthFrame": 1})
    zero = time.time()

    def until(t):
        left = zero + t - time.time()
        assert left > -.25, f"{t}: {-left:.1f} s late"
        f.wait_for_timeout(max(0, left * 1000))

    def scroll(top, ms):
        f.evaluate("""([top, ms]) => new Promise((done) => { const from = scrollY, t0 = performance.now(); const step = (t) => { const k = Math.min(1, (t - t0) / ms), e = k < .5 ? 2 * k * k : 1 - (2 - 2 * k) ** 2 / 2; scrollTo(0, from + (top - from) * e); k < 1 ? requestAnimationFrame(step) : done(); }; requestAnimationFrame(step); })""", [top, ms])

    def top_of(i):
        return f.evaluate("([p, i]) => { const r = document.querySelectorAll(`#${p} .step`)[i].getBoundingClientRect(); return scrollY + r.top + r.height / 2 - innerHeight / 2; }", [part, i])
    # 1: reading
    until(1.2)
    scroll(top_of(0), 1900)
    until(4.4)
    scroll(top_of(1), 1100)
    until(7.4)
    scroll(top_of(2), 1100)
    until(10.6)
    scroll(top_of(1), 500)
    # 2: where the number comes from
    number = f.locator(f"[data-key='{part}.1'] .n").nth(1)
    boxes["number"] = number.bounding_box()
    until(PROVE + 1.6)
    number.click()
    f.wait_for_timeout(500)
    boxes["formula"] = f.locator("dialog .formula").bounding_box()
    boxes["same"] = f.locator("dialog .same").bounding_box()
    boxes["rows"] = f.locator("dialog summary").first.bounding_box()
    until(PROVE + 4.6)
    f.locator("dialog summary").first.click()
    until(PROVE + 10)
    # 3: writing
    f.goto(f"{U}#story/{story}")
    field = f.locator(".part").nth(1).locator("textarea").nth(1)
    field.wait_for()
    f.wait_for_timeout(700)
    f.evaluate("scrollBy(0, document.querySelectorAll('.part')[1].getBoundingClientRect().top - 130)")
    f.wait_for_timeout(200)
    boxes["field"] = field.bounding_box()
    until(WRITE + .9)
    field.click()
    f.keyboard.press("Control+A")
    until(WRITE + 1.3)
    field.press_sequentially(WRONG, delay=70)
    fix = f.locator(".issue button").first
    fix.wait_for()
    f.wait_for_timeout(250)
    boxes["issue"], boxes["fix"] = f.locator(".issue").first.bounding_box(), fix.bounding_box()
    caught = time.time() - zero
    until(WRITE + 8.2)
    fix.click()
    until(END)
    now = time.time()
    cdp.send("Page.stopScreencast")
    marks = {"start": zero, "type": zero + 1, "send": zero + 2, "done": zero + 3, "cite": zero + 4, "end": now, "typing": 1.0, "wait": 1.0, "boxes": boxes}
    json.dump({"frames": frames, "marks": marks}, open(folder + ".json", "w"))
    print(len(frames), "frames; caught at", round(caught, 1))
    f.close()

    # still pictures
    c2 = b.new_context(viewport={"width": 1280, "height": 720}, device_scale_factor=2, locale="ja-JP")
    g = c2.new_page()
    g.set_default_timeout(60000)

    def shot(n, **loc):
        g.wait_for_timeout(900)
        g.screenshot(path=S + n + ".png")
        B[n] = {k: v.bounding_box() for k, v in loc.items()}
        print(n, flush=True)
    for lang in ("zh", "en", "ja"):
        i, _ = make("visitors", lang)
        g.goto(f"{U}api/stories/{i}/page?lang={lang}")
        g.locator("h1").wait_for()
        g.wait_for_timeout(1500)
        shot("look_" + lang)
    # the cover shows the picture from (280, 150) on, 1020 x 820: the article at just that size, put at just that place
    k = b.new_context(viewport={"width": 1020, "height": 820}, device_scale_factor=2, locale="ja-JP").new_page()
    k.goto(f"{U}api/stories/{story}/page")
    k.locator("h1").wait_for()
    k.wait_for_timeout(1500)
    k.evaluate("([p]) => { const r = document.querySelectorAll(`#${p} .step`)[1].getBoundingClientRect(); scrollBy(0, r.top + r.height / 2 - innerHeight / 2); }", [part])
    k.wait_for_timeout(2500)
    seen = base64.b64encode(k.screenshot()).decode()
    k.set_viewport_size({"width": 1500, "height": 970})
    k.set_content(f'<body style="margin:0;background:#fff"><img style="position:absolute;left:280px;top:150px;width:1020px" src="data:image/png;base64,{seen}">')
    k.wait_for_timeout(300)
    k.screenshot(path=S + "cover.png")
    g.goto(f"{U}?x#read/{sid}")
    g.locator(".roles").wait_for()
    shot("read", table=g.locator(".reading"))
    ph = b.new_context(viewport={"width": 390, "height": 720}, device_scale_factor=2, locale="ja-JP").new_page()
    ph.goto(f"{U}api/stories/{story}/page")
    ph.locator("h1").wait_for()
    ph.wait_for_timeout(1500)
    ph.evaluate("([p]) => { const r = document.querySelectorAll(`#${p} .step`)[1].getBoundingClientRect(); scrollBy(0, r.top - innerHeight * .58); }", [part])
    ph.wait_for_timeout(2200)
    ph.screenshot(path=S + "phone.png")
    ask.get(f"{U}api/stories/{story}/export")
    g.goto(f"{U}?y#savings")
    g.get_by_text("計算の中身").wait_for()
    g.add_style_tag(content=".top, .side { position: static !important; }")
    calc = g.locator("section.panel").nth(1)
    g.wait_for_timeout(600)
    g.screenshot(path=S + "savings.png", full_page=True)
    B["savings"] = {"calc": calc.bounding_box()}
    print(calc.inner_text())
    data = json.loads(g.request.get(f"{U}api/stories/{story}/export").text().split('id="story">')[1].split("</script>")[0])
    cells = data["cells"]["0"]
    B["numbers"] = [[data["times"][cells["t"][i]], *(f"{v:,}" for v in cells["v"][i:i + 5])] for i in range(0, 150, 5)]          # one month per line
    json.dump(B, open(S + "boxes.json", "w"))
    b.close()
