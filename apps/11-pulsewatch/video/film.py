"""Records real use of the running app: the shop is really broken while the camera runs (frame by frame), then the screens for the scenes.

    python film.py <work folder>      (PulseWatch AI with a fresh sample and a model on 127.0.0.1:8775)
"""
import base64
import json
import os
import shutil
import sys
import time

from playwright.sync_api import sync_playwright

S, U, B = sys.argv[1] + "/raw/", os.environ.get("APP_URL", "http://127.0.0.1:8775/"), {}

with sync_playwright() as p:
    b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM"), args=["--lang=ja-JP"], env=dict(os.environ, LANGUAGE="ja_JP"))
    f = b.new_page(viewport={"width": 1920, "height": 1080}, locale="ja-JP")
    f.set_default_timeout(60000)
    folder = S + "ask"
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    f.add_init_script("addEventListener('DOMContentLoaded',()=>document.documentElement.style.zoom=1.5)")
    f.goto(f"{U}#now")
    f.locator(".all-fine:not(.wait)").wait_for()
    button = f.locator("button.scene", has_text="ディスクをいっぱいにする")
    button.wait_for()
    f.wait_for_timeout(9000)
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
    boxes = {"send": button.bounding_box(), "tile": f.locator(".all-fine").bounding_box()}
    mark("start")
    f.wait_for_timeout(1300)
    mark("type")
    f.wait_for_timeout(1400)
    mark("send")
    button.click()
    card = f.locator("a.incident", has_text="100%").first
    card.wait_for()
    mark("done")
    f.wait_for_timeout(400)
    boxes["line"] = card.bounding_box()
    f.wait_for_timeout(2300)
    mark("cite")
    card.click()
    f.locator(".cand").first.wait_for()
    f.wait_for_timeout(500)
    boxes["log"] = f.locator(".verdict").bounding_box()
    f.wait_for_timeout(5000)
    mark("end")
    marks.update(boxes=boxes, typing=1.0, wait=2.4)
    cdp.send("Page.stopScreencast")
    json.dump({"frames": frames, "marks": marks}, open(folder + ".json", "w"))
    print(len(frames), {k: round(v - marks["start"], 1) for k, v in marks.items() if isinstance(v, float) and v > 1e6})
    f.close()

    g = b.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=2, locale="ja-JP")
    g.set_default_timeout(240000)
    iid = next(i["id"] for i in g.request.get(U + "api/now").json()["incidents"] if i["end"] is None)

    def shot(n, full=False, **loc):
        g.wait_for_timeout(700)
        if full:
            g.add_style_tag(content=".top, .side { position: static !important; } #toast { display: none; }")
            g.evaluate("scrollTo(0, 0)")
            g.wait_for_timeout(300)
        g.screenshot(path=S + n + ".png", full_page=full)
        B[n] = {k: v.bounding_box() for k, v in loc.items()}
        print(n, flush=True)

    def page(hash_):
        g.goto(f"{U}?{time.time()}#{hash_}")          # another address, so that the page is really loaded again
        g.locator(".page > *").first.wait_for()
        g.wait_for_timeout(700)

    def running(what):
        while bool([i for i in g.request.get(U + "api/now").json()["incidents"] if i["end"] is None]) != what:
            time.sleep(.5)
    page(f"incident/{iid}")
    g.locator(".cand").nth(3).wait_for()
    shot("story", True, one=g.locator(".cand").nth(0), four=g.locator(".cand", has_text="2.4.0-1"), graph=g.locator("figure.chart"), alike=g.locator(".alike"), page=g.locator(".desk"))
    page("now")
    g.locator("a.incident").wait_for()
    g.screenshot(path=S + "result.png", full_page=True, clip={"x": 0, "y": 0, "width": 1280, "height": 950})          # for the cover
    page(f"incident/{iid}")
    g.get_by_role("button", name="AIに聞く").click()          # takes a while with the real model
    a = g.locator(".a", has_text="AIの推測")
    a.wait_for()
    g.wait_for_timeout(300)
    a.screenshot(path=S + "ai.png")
    print(a.inner_text(), flush=True)
    g.request.post(f"{U}api/incidents/{iid}/acts", data={"code": "looked"})
    g.request.post(U + "api/play/restore")
    running(False)
    g.request.put(f"{U}api/incidents/{iid}", data={"facts": {"affect": "お客様が、ご注文できませんでした。", "fix": "古いログを別の場所へ移し、空きを作った。", "prevent": "ログを7日で消す設定にした。"}})
    page(f"paper/{iid}-inner")
    text = g.locator("textarea.paper-text")
    text.wait_for()
    text.evaluate("(t) => { t.style.height = t.scrollHeight + 'px'; }")
    rows = text.input_value().split("\n")
    start = next(n for n, r in enumerate(rows) if r.startswith("■ 原因"))
    shot("report", True, text=text, page=g.locator(".paper-desk"))
    B["report"]["guess"] = g.evaluate("""([start, count]) => {          // where a line of the text field stands: measured with a copy
        const t = document.querySelector('textarea.paper-text'), s = getComputedStyle(t), d = document.createElement('div');
        for (const k of ['font', 'lineHeight', 'padding', 'width', 'boxSizing', 'border', 'letterSpacing']) d.style[k] = s[k];
        Object.assign(d.style, { position: 'absolute', whiteSpace: 'pre-wrap', overflowWrap: 'break-word', left: '0', top: '0' });
        const rows = t.value.split('\\n'), a = document.createElement('span'), z = document.createElement('span');
        a.textContent = rows.slice(0, start).join('\\n') + '\\n'; z.textContent = rows.slice(start, start + count).join('\\n');
        d.append(a, z); document.body.append(d);
        const r = z.getBoundingClientRect(), o = d.getBoundingClientRect(), b = t.getBoundingClientRect(); d.remove();
        return { x: b.x + 6, y: b.y + scrollY + r.y - o.y - 2, width: b.width - 14, height: r.height + 4 };
    }""", [start, 6])
    for lang in ("zh", "en", "ja"):
        page("now")
        g.evaluate(f"localStorage.setItem('lang','{lang}')")
        page(f"incident/{iid}")
        g.locator(".cand").first.wait_for()
        shot("look_" + lang)

    # one outage worked through, for the savings
    first = g.request.get(f"{U}api/incidents/{iid}").json()["candidates"][0]["id"]
    g.request.put(f"{U}api/incidents/{iid}/cause", data={"id": first, "text": "ログでディスクがいっぱいになった。"})
    g.request.put(f"{U}api/incidents/{iid}", data={"facts": {"public": "森"}})
    for kind in ("inner", "notice"):
        assert g.request.get(f"{U}api/incidents/{iid}/papers/{kind}/word").ok
    page("savings")
    g.get_by_text("計算の中身").wait_for()
    shot("savings", True, calc=g.locator("section.panel").nth(1))
    print(g.locator("section.panel").nth(1).inner_text(), flush=True)

    g.request.post(U + "api/play/stop")
    running(True)
    page("now")
    g.locator("a.incident", has_text="見つかりませんでした").wait_for()
    shot("noai")
    g.request.post(U + "api/play/restore")
    json.dump(B, open(S + "boxes.json", "w"))
    b.close()
