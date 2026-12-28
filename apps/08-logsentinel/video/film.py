"""Records real use of the running app: the screens for the scenes, then the way from the list to a line of the log (frame by frame).

    python film.py <work folder>      (LogSentinel AI with a fresh sample and a model on 127.0.0.1:8772)
"""
import base64
import json
import os
import shutil
import sys
import time

from playwright.sync_api import sync_playwright

S, U, B = sys.argv[1] + "/raw/", os.environ.get("APP_URL", "http://127.0.0.1:8772/"), {}
FACTS = {"noticed": "2026-12-09T08:15", "personal": "yes", "data": "氏名、住所、電話番号", "people": "約1,200人", "business": "共有フォルダーを止めています。", "next": "12月11日 17時"}

with sync_playwright() as p:
    b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM"), args=["--lang=ja-JP"], env=dict(os.environ, LANGUAGE="ja_JP"))
    g = b.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=2, locale="ja-JP")
    g.set_default_timeout(180000)
    key = next(i["key"] for i in g.request.get(U + "api/incidents").json()["incidents"] if i["kind"] == "password")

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

    # the film first, while nothing is recorded yet
    f = b.new_page(viewport={"width": 1920, "height": 1080}, locale="ja-JP")
    f.set_default_timeout(60000)
    folder = S + "ask"
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    f.add_init_script("addEventListener('DOMContentLoaded',()=>document.documentElement.style.zoom=1.5)")
    f.goto(f"{U}#watch")
    case = f.locator("a.case", has_text="パスワードを当てられた")
    case.wait_for()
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
    boxes = {"send": case.bounding_box(), "tile": f.locator(".tile").first.bounding_box()}
    mark("start")
    f.wait_for_timeout(1300)
    mark("type")
    f.wait_for_timeout(1600)
    mark("send")
    case.click()
    line = f.locator("ol.story li.entry button").first
    line.wait_for()
    f.wait_for_timeout(300)
    mark("done")
    f.evaluate("scrollTo(0, 0)")
    f.wait_for_timeout(200)
    line.scroll_into_view_if_needed()
    f.wait_for_timeout(500)
    boxes["line"] = line.bounding_box()
    f.wait_for_timeout(1700)
    mark("cite")
    line.click()
    f.locator(".loglines .l.on").wait_for()
    f.wait_for_timeout(400)
    boxes["log"] = f.locator("dialog").bounding_box()
    f.wait_for_timeout(5000)
    mark("end")
    marks.update(boxes=boxes, typing=1.0, wait=.5)
    cdp.send("Page.stopScreencast")
    json.dump({"frames": frames, "marks": marks}, open(folder + ".json", "w"))
    print(len(frames), {k: round(v - marks["start"], 1) for k, v in marks.items() if isinstance(v, float) and v > 1e6})
    f.close()

    # what was filled in and done
    g.request.put(f"{U}api/incidents/{key}", data={"facts": FACTS})
    if not g.request.get(f"{U}api/incidents/{key}").json()["case"]["acts"]:
        for code, at in (("keep_logs", "2026-12-09T08:25"), ("disconnect", "2026-12-09T08:31"), ("lock_account", "2026-12-09T08:40")):
            g.request.post(f"{U}api/incidents/{key}/acts", data={"code": code, "at": at})
    page(f"case/{key}")
    step = lambda text: g.locator("ol.story li", has_text=text).first          # noqa: E731
    shot("story", True, share=step("顧客名簿"), admin=step("新しい利用者"), cleared=step("記録（ログ）を消しました"), page=g.locator(".desk"))
    g.screenshot(path=S + "result.png", full_page=True, clip={"x": 0, "y": 0, "width": 1280, "height": 950})          # for the cover
    if not os.path.exists(S + "ai.png"):          # takes half a minute with the real model
        entry = step("記録（ログ）を消しました")
        entry.get_by_role("button", name="AIで説明").click()
        entry.get_by_text("判定には使っていません").wait_for()
        g.wait_for_timeout(300)
        entry.locator(".note").screenshot(path=S + "ai.png")
    page(f"paper/{key}-boss")
    text = g.locator("textarea.paper-text")
    text.wait_for()
    t, line_height = text.bounding_box(), 28.8
    rows = text.input_value().split("\n")
    start = rows.index("■ 決めていただきたいこと")
    shot("boss", True, text=text, page=g.locator(".paper-desk"))
    text.evaluate("(t) => { t.style.height = t.scrollHeight + 'px'; }")
    B["boss"]["decide"] = g.evaluate("""([start, count]) => {          // where a line of the text field stands: measured with a copy
        const t = document.querySelector('textarea.paper-text'), s = getComputedStyle(t), d = document.createElement('div');
        for (const k of ['font', 'lineHeight', 'padding', 'width', 'boxSizing', 'border', 'letterSpacing']) d.style[k] = s[k];
        Object.assign(d.style, { position: 'absolute', whiteSpace: 'pre-wrap', overflowWrap: 'break-word', left: '0', top: '0' });
        const rows = t.value.split('\\n'), a = document.createElement('span'), z = document.createElement('span');
        a.textContent = rows.slice(0, start).join('\\n') + '\\n'; z.textContent = rows.slice(start, start + count).join('\\n');
        d.append(a, z); document.body.append(d);
        const r = z.getBoundingClientRect(), o = d.getBoundingClientRect(), b = t.getBoundingClientRect(); d.remove();
        return { x: b.x + 6, y: b.y + scrollY + r.y - o.y - 2, width: b.width - 14, height: r.height + 4 };
    }""", [start, 5])
    shot2 = B["boss"]
    g.screenshot(path=S + "boss.png", full_page=True)
    shot2["page"] = g.locator(".paper-desk").bounding_box()
    draft = g.request.delete(f"{U}api/incidents/{key}/papers/customer").json()["body"]
    g.request.put(f"{U}api/incidents/{key}/papers/customer", data={"text": draft.replace("■ お客様の情報について", "・FILESV01 は 203.0.113.58 に入られました。漏えいはありません。\n\n■ お客様の情報について")})
    page(f"paper/{key}-customer")
    g.locator("ul.checks").wait_for()
    shot("customer", True, checks=g.locator("ul.checks"), page=g.locator(".paper-desk"))
    g.request.delete(f"{U}api/incidents/{key}/papers/customer")
    for lang in ("zh", "en", "ja"):
        page("watch")
        g.evaluate(f"localStorage.setItem('lang','{lang}')")
        page(f"case/{key}")
        g.locator("ol.story").wait_for()
        shot("look_" + lang)
    g.request.put(U + "core/settings", data={"engine": "none"})
    page("watch")
    g.locator("a.case").first.wait_for()
    shot("noai")
    g.request.put(U + "core/settings", data={"engine": "local"})

    # one day of logs looked at, four papers written
    g.request.post(U + "api/review")
    g.request.put(f"{U}api/incidents/{key}", data={"facts": {"customer": "森"}})
    for kind in ("tech", "boss", "customer", "form"):
        assert g.request.get(f"{U}api/incidents/{key}/papers/{kind}/word").ok
    page("savings")
    g.get_by_text("計算の中身").wait_for()
    shot("savings", True, calc=g.locator("section.panel").nth(1))
    print(g.locator("section.panel").nth(1).inner_text(), flush=True)
    json.dump(B, open(S + "boxes.json", "w"))
    b.close()
