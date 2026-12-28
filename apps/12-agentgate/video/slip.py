"""One stamped slip for the cover picture, from the running app (without AI): python slip.py <work folder>, after film.py."""
import os
import subprocess
import sys
import tempfile
import time

from playwright.sync_api import sync_playwright
from PIL import Image

env = dict(os.environ,GENBA_AI_HOME=tempfile.mkdtemp(),NO_PROXY="127.0.0.1")
p0 = subprocess.Popen([sys.executable,"-m","agentgate","--no-browser","--port","9145"],env=env)
U = "http://127.0.0.1:9145/"
time.sleep(5)
try:
  with sync_playwright() as p:
    b=p.chromium.launch(executable_path=os.environ.get("CHROMIUM")); g=b.new_page(viewport={"width":1280,"height":900},device_scale_factor=2,locale="ja-JP")
    R=g.request; R.put(U+"api/settings",data={"name":"森"}); R.put(U+"core/settings",data={"engine":"none","setup_done":True})
    a=R.post(U+"api/ask",data={"app":"office","tool":"list_stock","args":{"only_low":True},"why":"足りない品を調べるため"}).json()
    r=R.post(U+"api/ask",data={"app":"office","tool":"send_mail","run":a["run"],"why":"総務に注文を頼むため","args":{"to":"soumu@aozora-shoji.example","subject":"在庫が少ない品","body":"在庫が少ない品をお知らせします。\n・トナー 黒：3（最低数 5）\n・クリアファイル：40（最低数 60）\n・名札ケース：12（最低数 30）"}}).json()
    q=R.get(U+f"api/runs/{r['run']}").json()["requests"][1]; assert R.post(U+f"api/requests/{q['id']}/approve",data={"digest":q["digest"],"ack":True}).ok
    g.goto(U+f"#run/{r['run']}"); s=g.locator(".slip").nth(1); s.locator(".seal.done").wait_for(); g.add_style_tag(content=".top,.side{position:static!important}"); g.wait_for_timeout(1200); s.screenshot(path=sys.argv[1] + "/raw/slip.png")
finally: p0.terminate()
s=Image.open(sys.argv[1] + "/raw/slip.png").convert("RGB"); print(s.size)
c=Image.new("RGB",(3000,2200),"#f4f6f8"); c.paste(s,(590,360)); c.save(sys.argv[1] + "/raw/result.png")
