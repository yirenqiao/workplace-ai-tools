"""Records a real question in the running app, frame by frame with time stamps.

    python film.py <work folder>      (LocalMind with a model on 127.0.0.1:8765)
"""
import base64,json,os,shutil,sys,time
from playwright.sync_api import sync_playwright
S=sys.argv[1]+'/raw/'; U='http://127.0.0.1:8765/'
with sync_playwright() as p:
    b=p.chromium.launch(executable_path=os.environ.get('CHROMIUM'),args=['--lang=ja-JP'],env=dict(os.environ,LANGUAGE='ja_JP'))
    g=b.new_page(viewport={'width':1920,'height':1080},locale='ja-JP'); g.set_default_timeout(40000)
    d=S+'ask'; shutil.rmtree(d,ignore_errors=True); os.makedirs(d)
    g.add_init_script("addEventListener('DOMContentLoaded',()=>document.documentElement.style.zoom=1.5)"); g.goto(U); g.locator('.examples button').first.wait_for(); g.wait_for_timeout(500)
    c=g.context.new_cdp_session(g); fr=[]
    def on(e):
        fr.append((e['metadata']['timestamp'],len(fr))); open(f'{d}/{len(fr)-1:05d}.jpg','wb').write(base64.b64decode(e['data'])); c.send('Page.screencastFrameAck',{'sessionId':e['sessionId']})
    c.on('Page.screencastFrame',on); c.send('Page.startScreencast',{'format':'jpeg','quality':94,'maxWidth':1920,'maxHeight':1080,'everyNthFrame':1})
    marks={}; m=lambda k:marks.__setitem__(k,time.time())
    m('start'); g.wait_for_timeout(400); t=g.locator('textarea'); t.click(); m('type'); t.press_sequentially('大阪に出張するとき、ホテルは1泊いくらまで？',delay=55); g.wait_for_timeout(350); m('send'); g.get_by_role('button',name='質問する').click()
    g.locator('.a .body').first.wait_for(); g.get_by_role('button',name='役に立った').wait_for(); m('done'); g.wait_for_timeout(900)
    m('cite'); g.locator('button.cite').first.click(); g.wait_for_timeout(1600); m('end')
    box=lambda l:l.bounding_box()
    marks['boxes']={'textarea':box(t),'send':box(g.get_by_role('button',name='質問する')),'cite':box(g.locator('button.cite').first),'check':box(g.locator('.note.ok').first),'src':box(g.locator('.source.on').first)}
    c.send('Page.stopScreencast'); print(g.locator('.a .body').first.inner_text())
    json.dump({'frames':fr,'marks':marks},open(d+'.json','w')); print(len(fr),fr[-1][0]-fr[0][0],marks)
    b.close()
