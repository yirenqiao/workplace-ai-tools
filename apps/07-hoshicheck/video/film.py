"""Records real use of the running app: from the list to one check (frame by frame), then the screens for the other scenes.

    python film.py <work folder>      (HoshiCheck with a fresh sample and a model on 127.0.0.1:8771; LibreOffice and pdftoppm for the picture of the sheet)
"""
import base64
import json
import os
import shutil
import subprocess
import sys
import time

from playwright.sync_api import sync_playwright

S, U, B = sys.argv[1] + "/raw/", os.environ.get("APP_URL", "http://127.0.0.1:8771/"), {}
STAFF, READ = "1-2-3-1①", os.environ.get("READ", "4-1-2-6①")          # the check in the film, and the one that the AI reads

with sync_playwright() as p:
    b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM"), args=["--lang=ja-JP"], env=dict(os.environ, LANGUAGE="ja_JP"))
    g = b.new_page(viewport={"width": 1920, "height": 1080}, locale="ja-JP")
    g.set_default_timeout(60000)
    folder = S + "ask"
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    g.add_init_script("addEventListener('DOMContentLoaded',()=>document.documentElement.style.zoom=1.5)")
    g.goto(f"{U}#checks")
    g.get_by_text("モデル: Qwen").wait_for()
    g.get_by_role("button", name="足りない・見つからない").click()
    g.locator("details.req", has_text="守秘義務のルール").wait_for()
    g.evaluate("scrollTo(0, 0)")
    g.wait_for_timeout(600)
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
    g.wait_for_timeout(1300)
    mark("type")
    row = g.locator("details.req", has_text="守秘義務のルール").locator("summary")
    way = row.bounding_box()["y"] - 420
    for _ in range(20):         # down to the list
        g.mouse.wheel(0, way / 20)
        g.wait_for_timeout(35)
    g.wait_for_timeout(500)
    boxes = {"send": row.bounding_box()}
    mark("send")
    row.click()
    line = g.get_by_role("link", name="守秘義務のルールを決める（全員が対象）")
    line.wait_for()
    g.wait_for_timeout(900)
    mark("done")
    boxes["cite"] = line.bounding_box()
    mark("cite")
    line.click()
    g.locator(".verdict").wait_for()
    g.wait_for_timeout(300)
    boxes["missing"] = g.locator("li", has_text="対象に役員、派遣社員").bounding_box()
    boxes["quote"] = g.locator(".proof").first.bounding_box()
    g.wait_for_timeout(5500)
    mark("end")
    marks.update(boxes=boxes, typing=1.0, wait=9)
    cdp.send("Page.stopScreencast")
    json.dump({"frames": frames, "marks": marks}, open(folder + ".json", "w"))
    print(len(frames), {k: round(v - marks["start"], 1) for k, v in marks.items() if isinstance(v, float) and v > 1e6})

    g = b.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=2, locale="ja-JP")
    g.set_default_timeout(120000)

    def shot(n, full=False, **loc):
        g.wait_for_timeout(700)
        if full:
            g.evaluate("scrollTo(0, 0)")
            g.wait_for_timeout(300)
        g.screenshot(path=S + n + ".png", full_page=full)
        B[n] = {k: v.bounding_box() for k, v in loc.items()}
        print(n, flush=True)

    def page(hash_):
        g.goto(f"{U}?{time.time()}#{hash_}")          # another address, so that the page is really loaded again
        g.locator(".page > *").first.wait_for()
        g.wait_for_timeout(500)

    page("review")
    g.locator(".remark").first.wait_for()
    shot("review", True, views=g.locator(".views"), password=g.locator(".remark", has_text="決まりは8文字以上ですが"), group=g.locator("#v-consistent"), page=g.locator(".page > .stack"))
    g.screenshot(path=S + "result.png", full_page=True, clip={"x": 0, "y": 0, "width": 1280, "height": 950})          # for the cover
    page("papers")
    g.locator("tr", has_text="MSK-PC-07").last.wait_for()
    shot("pcs", True, row=g.locator("tr", has_text="6文字以上").last, table=g.locator("table", has_text="6文字以上").last, page=g.locator(".page > .stack"))
    page("plan")
    g.locator("details.task").first.wait_for()
    shot("plan", True, end=g.locator(".note.ok").first, first=g.locator("details.task").first, fourth=g.locator("details.task").nth(3), page=g.locator(".page > .stack"))
    page(f"check/{READ}")
    g.get_by_role("button", name="AIに読み直してもらう").click()
    g.get_by_role("heading", name="AIが見つけた文").wait_for()
    panel = g.locator("section.panel", has=g.get_by_role("button", name="AIに読み直してもらう"))
    g.evaluate("scrollTo(0, 0)")
    g.wait_for_timeout(400)
    panel.screenshot(path=S + "ai.png")
    print(panel.inner_text(), flush=True)

    # one whole assessment, so that the savings page shows what the film says
    g.request.post(f"{U}api/projects/1/accept")
    for c in [c for a in g.request.get(f"{U}api/projects/1").json()["areas"] for r in a["reqs"] for c in r["checks"]]:
        g.request.put(f"{U}api/projects/1/checks/{c['key']}", data={"state": c["state"] or ("ok" if c["found"] == "met" else "ng")})
    g.request.post(f"{U}api/projects/1/review")
    g.request.get(f"{U}api/projects/1/plan.docx")
    with open(S + "sheet.xlsx", "wb") as f:
        f.write(g.request.get(f"{U}api/projects/1/sheet.xlsx").body())
    subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", S, S + "sheet.xlsx"], check=True, capture_output=True)
    subprocess.run(["pdftoppm", "-r", "300", "-f", "5", "-l", "5", "-x", "2747", "-y", "700", "-W", "2136", "-H", "1202", "-singlefile", "-png", S + "sheet.pdf", S + "sheet"], check=True)          # the columns that were filled in
    page("savings")
    g.get_by_text("計算の中身").wait_for()
    shot("savings", True, calc=g.locator("section.panel").nth(1))
    print(g.locator("section.panel").nth(1).inner_text(), flush=True)
    for lang in ("zh", "en", "ja"):
        page("checks")
        g.evaluate(f"localStorage.setItem('lang','{lang}')")
        page(f"check/{STAFF}")
        g.locator(".verdict").wait_for()
        shot("check_" + lang)
    g.request.put(U + "core/settings", data={"engine": "none"})
    page(f"check/{READ}")
    g.get_by_role("button", name="AIに読み直してもらう").click()
    g.get_by_text("AIを使えないため").wait_for()
    shot("noai")
    g.request.put(U + "core/settings", data={"engine": "local"})
    json.dump(B, open(S + "boxes.json", "w"))
    b.close()
