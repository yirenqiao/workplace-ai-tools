"""<app>/docs/manual.<lang>.md -> dist/manual/<App>_manual_<lang>.pdf

    python scripts/build_manual.py localmind [en]       (needs: pip install markdown playwright)
"""
import json
import os
import sys
from pathlib import Path

import markdown
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
APP = json.loads((ROOT / "scripts/apps.json").read_text(encoding="utf-8"))[sys.argv[1] if len(sys.argv) > 1 else "localmind"]
HERE, OUT = ROOT / APP["dir"], ROOT / "dist" / "manual"
FONT = {"ja": '"Noto Sans JP","Noto Sans CJK JP","Yu Gothic UI",sans-serif', "zh": '"Noto Sans SC","Noto Sans CJK SC","Microsoft YaHei",sans-serif',
        "en": '"Noto Sans","Segoe UI","Noto Sans CJK JP",sans-serif'}
CSS = """
@page { size: A4; margin: 18mm 17mm 18mm; }
body { font-family: %s; font-size: 10.5pt; line-height: 1.75; color: #1d2530; }
h1 { font-size: 21pt; margin: 0 0 10pt; padding-bottom: 8pt; border-bottom: 2pt solid #23497f; }
h2 { font-size: 14.5pt; margin: 20pt 0 6pt; color: #183762; break-after: avoid; }
h3 { font-size: 11.5pt; margin: 13pt 0 4pt; break-after: avoid; }
p, ul, ol { margin: 5pt 0; } li { margin: 2pt 0; } ul, ol { padding-left: 18pt; }
img { display: block; max-width: 100%%; max-height: 165mm; margin: 8pt auto; border: .7pt solid #b9c1cc; border-radius: 3pt; break-inside: avoid; }
table { border-collapse: collapse; width: 100%%; margin: 8pt 0; } th, td { border: .7pt solid #d9dee5; padding: 4.5pt 7pt; text-align: left; vertical-align: top; }
th { background: #f4f6f8; } tr { break-inside: avoid; }
code { font-family: "Cascadia Mono","Noto Sans Mono CJK JP",monospace; font-size: 9.5pt; background: #f4f6f8; padding: 0 3pt; border-radius: 2pt; overflow-wrap: anywhere; }
pre { background: #f4f6f8; padding: 7pt 10pt; border-radius: 3pt; }
blockquote { margin: 8pt 0; padding: 4pt 11pt; border-left: 3pt solid #c98a1f; background: #fbf1de; }
"""

OUT.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None)
    for lang in sys.argv[2:] or [x for x in FONT if (HERE / "docs" / f"manual.{x}.md").exists()]:
        source = HERE / "docs" / f"manual.{lang}.md"
        body = markdown.markdown(source.read_text(encoding="utf-8"), extensions=["tables", "fenced_code", "sane_lists"])
        page_file = source.with_suffix(".tmp.html")
        page_file.write_text(f'<!DOCTYPE html><html lang="{lang}"><meta charset="utf-8"><title>{APP["name"]}</title><style>{CSS % FONT[lang]}</style>{body}</html>', encoding="utf-8")
        try:
            page = browser.new_page()
            page.goto(page_file.as_uri())
            missing = page.evaluate("[...document.images].filter(i => !i.naturalWidth).map(i => i.src)")
            if missing:
                raise SystemExit(f"missing pictures: {missing}")
            target = OUT / f"{APP['file']}_manual_{lang}.pdf"
            page.pdf(path=str(target), prefer_css_page_size=True, print_background=True, display_header_footer=True, header_template="<span></span>",
                     footer_template='<div style="font-size:8pt;width:100%;text-align:center;color:#66717f"><span class="pageNumber"></span> / <span class="totalPages"></span></div>')
            print(target)
        finally:
            page_file.unlink()
    browser.close()
