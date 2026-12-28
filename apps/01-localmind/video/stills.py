"""Real screens for the video: night analysis, report, model check, savings, languages, no AI.

    python stills.py <work folder>    (LocalMind with a finished night report on 127.0.0.1:8765)
"""
import json,os,sys
from playwright.sync_api import sync_playwright
S=sys.argv[1]+'/raw/'; U='http://127.0.0.1:8765/'; B={}
with sync_playwright() as p:
    b=p.chromium.launch(executable_path=os.environ.get('CHROMIUM'),args=['--lang=ja-JP'],env=dict(os.environ,LANGUAGE='ja_JP'))
    g=b.new_page(viewport={'width':1280,'height':720},device_scale_factor=2,locale='ja-JP'); g.set_default_timeout(12000)
    def shot(n,full=False,**loc):
        g.wait_for_timeout(700); g.screenshot(path=S+n+'.png',full_page=full); B[n]={k:v.bounding_box() for k,v in loc.items()}
    btn=lambda n:g.get_by_role('button',name=n)
    g.goto(U+'#settings'); g.locator('section.panel').first.wait_for(); g.wait_for_timeout(500); g.locator('section.panel').first.screenshot(path=S+'settings_top.png')
    g.goto(U+'#night'); g.get_by_text('これまでのレポート').wait_for(); P=lambda t:g.locator('section.panel').filter(has=g.get_by_role('heading',name=t,exact=True)).first
    shot('night',model=P('夜に使うモデル'),go=btn('今すぐ分析する'),reports=P('これまでのレポート'))
    g.locator('tbody a').first.click(); g.get_by_text('資料ごとの要点').wait_for()
    if btn('内容を確認した').count(): btn('内容を確認した').click(); g.wait_for_timeout(4500)
    shot('report',True,top=g.locator('section.panel').nth(0),conf=g.locator('section.panel').nth(1),tot=g.locator('section.panel').nth(2),due=g.locator('section.panel').nth(3))
    B['report']['c1']=g.locator('section.panel').nth(1).locator('blockquote, .quote, .two').first.bounding_box() if g.locator('section.panel').nth(1).locator('.two').count() else None
    g.goto(U+'#savings'); g.get_by_text('計算').first.wait_for(); shot('savings',True,calc=g.locator('section.panel').nth(1),top=g.locator('section.panel').nth(0))
    g.goto(U+'#models'); g.get_by_text('健康診断').first.wait_for(); shot('models',True,health=g.locator('section.panel').last)
    g.goto(U+'#settings'); btn('最初の設定をやり直す').click(); btn('合うモデルを見る').wait_for(); g.wait_for_timeout(800); shot('check')
    btn('合うモデルを見る').click(); btn('このモデルを使う').first.wait_for(); shot('recommend',use=btn('このモデルを使う').first)
    g.request.put(U+'core/settings',data={'setup_done':True})
    for l in ('zh','en','ja'):
        g.evaluate(f"localStorage.setItem('lang','{l}')"); g.goto(U+'?'+l+'#ask'); g.locator('.examples button').first.wait_for(); shot('ask_'+l)
    g.request.put(U+'core/settings',data={'engine':'none'}); g.goto(U+'?n#ask'); btn('大阪に出張するとき').click(); g.locator('.a .source').first.wait_for(); shot('noai'); g.request.put(U+'core/settings',data={'engine':'local'})
    json.dump(B,open(S+'boxes.json','w')); print(json.dumps(B)); b.close()
