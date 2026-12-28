"""Cover picture: python scripts/video/cover.py <app>/video <work folder> <name> <picture in raw/> [ja zh en]"""
import json, os, sys
from pathlib import Path
from playwright.sync_api import sync_playwright
app, work, name, picture = Path(sys.argv[1]), Path(sys.argv[2]).resolve(), sys.argv[3], sys.argv[4]
text = json.loads((app / "text.json").read_text(encoding="utf-8"))
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
    page = browser.new_page(viewport={"width": 1920, "height": 1080})
    for lang in sys.argv[5:] or ["ja", "zh", "en"]:
        html = work / f"cover_{lang}.html"
        html.write_text(f"""<!doctype html><html lang="{lang}"><meta charset="utf-8"><style>*{{margin:0;box-sizing:border-box}}body{{width:1920px;height:1080px;overflow:hidden;background:#f1f4f8;color:#1d2530;font-family:"Noto Sans CJK {'SC' if lang == 'zh' else 'JP'}",sans-serif}}
h1{{position:absolute;left:110px;top:330px;font-size:{min(138, 1240 // len(name))}px;font-weight:800;color:#183762}}p{{position:absolute;left:116px;top:530px;width:700px;font-size:50px;font-weight:600;line-height:1.5;word-break:auto-phrase;text-wrap:balance}}small{{position:absolute;left:900px;top:972px;font-size:28px;color:#5a6675}}hr{{position:absolute;left:116px;top:720px;width:200px;height:8px;border:0;background:#23497f}}
div{{position:absolute;left:900px;top:130px;width:1100px;height:820px;overflow:hidden;border-radius:14px;border:2px solid #cfd6df;box-shadow:0 18px 50px rgba(24,55,98,.18)}}img{{position:absolute;width:1500px;left:-280px;top:-150px}}</style>
<h1>{name}</h1><p>{text[lang]['tag']}</p><hr><small>{text[lang]['fict']}</small><div><img src="raw/{picture}"></div>""", encoding="utf-8")
        page.goto(html.as_uri())
        page.screenshot(path=str(work / "out" / f"cover_{lang}.png"))
        html.unlink()
    browser.close()
