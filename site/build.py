"""Builds the portfolio page, one folder per language. Another language is one more file in text/.

    python site/build.py [output folder]        (default: site/dist)
"""
import html
import json
import shutil
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT, REPO = HERE.parent, "https://github.com/yirenqiao/workplace-ai-tools"
WORKS = [("localmind", "apps/01-localmind", "answer"), ("helpdesk", "apps/02-helpdesk", "insight"), ("shirubase", "apps/03-shirubase", "checks"),
         ("insightdesk", "apps/04-insightdesk", "result"), ("macrorescue", "apps/05-macrorescue", "compare"), ("invoicelantern", "apps/06-invoicelantern", "account"),
         ("answerlantern", "apps/07-answerlantern", "question"), ("breachlantern", "apps/08-breachlantern", "incident"), ("flawlantern", "apps/09-flawlantern", "lesson"),
         ("flowforge", "apps/10-flowforge", "look"), ("pulsewatch", "apps/11-pulsewatch", "cause"), ("agentgate", "apps/12-agentgate", "stamp"), ("stratadb", "apps/13-stratadb", "home"),
         ("chartlantern", "apps/14-chartlantern", "article")]
esc = html.escape


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "dist"
    texts = {f.stem: json.loads(f.read_text("utf-8")) for f in sorted(HERE.glob("text/*.json"), key=lambda f: (f.stem != "en", f.stem != "ja"))}
    keys = set(texts["en"])
    (out / "video").mkdir(parents=True, exist_ok=True)
    for key, app, _ in WORKS:          # English for every language of the page
        shutil.copy(ROOT / app / "docs/intro.en.mp4", out / "video" / f"{key}.mp4")
        shutil.copy(ROOT / app / "docs/intro.en.png", out / "video" / f"{key}.png")
    template = (HERE / "template.html").read_text("utf-8")
    for lang, t in texts.items():
        assert set(t) == keys, (lang, keys ^ set(t))
        folder = out if lang == "en" else out / lang
        (folder / "img").mkdir(parents=True, exist_ok=True)
        root = "" if lang == "en" else "../"
        index, works = "", ""
        for key, app, picture in WORKS:
            w = t["works"][key]
            source = ROOT / app / "docs/img" / lang / f"{picture}.png"
            shutil.copy(source, folder / "img" / f"{key}.png")
            wide, high = struct.unpack(">II", source.read_bytes()[16:24])          # the browser keeps the place free, so a link to #name stays where it should
            index += f'<li><a href="#{key}"><span>{esc(w["short"])}</span><b>{esc(w["name"])}</b></a></li>'
            links, film = [(f"{REPO}/tree/main/{app}#readme", t["link_code"]), (f"{REPO}/blob/main/{app}/docs/manual.{lang}.md", t["link_manual"])], f"{root}video/{key}"
            works += (f'<section class="work" id="{key}"><div class="top"><div class="head"><h2>{esc(w["name"])}</h2><p class="trouble">{esc(w["trouble"])}</p><p class="what">{esc(w["what"])}</p></div>'
                      f'<div class="media"><figure><video controls playsinline preload="none" width="1920" height="1080" poster="{film}.png" src="{film}.mp4" aria-label="{esc(t["video_label"].format(name=w["name"]))}">'
                      f'<a href="{film}.mp4">{esc(t["video_fallback"])}</a></video><figcaption>{esc(t["video_note"])}</figcaption></figure>'
                      f'<figure><a href="img/{key}.png"><img src="img/{key}.png" alt="{esc(w["alt"])}" width="{wide}" height="{high}" loading="lazy"></a><figcaption>{esc(w["caption"])}</figcaption></figure></div>'
                      f'<div class="more"><ul>{"".join(f"<li>{esc(x)}</li>" for x in w["points"])}</ul><p class="links">{"".join(f"<a href={chr(34)}{u}{chr(34)}>{esc(x)}</a>" for u, x in links)}</p></div></div></section>\n')
        fill = {**{k: esc(v) for k, v in t.items() if isinstance(v, str)}, "lang": lang, "root": root, "here": "" if lang == "en" else f"{lang}/", "repo": REPO, "index": index, "works": works,
                "languages": "" if len(texts) == 1 else "".join(f'<a href="{root}{"" if x == "en" else x + "/"}" lang="{x}" hreflang="{x}"{" aria-current=" + chr(34) + "true" + chr(34) if x == lang else ""}>{esc(y["language"])}</a>' for x, y in texts.items()).replace('href=""', 'href="./"'),
                "alternates": "\n".join(f'<link rel="alternate" hreflang="{x}" href="{root}{"" if x == "en" else x + "/"}">' for x in texts if x != lang).replace('href=""', 'href="./"'),
                "promises": "".join(f"<div><dt>{esc(a)}</dt><dd>{esc(b)}</dd></div>" for a, b in t["promises"]), "measured_head": "".join(f"<th>{esc(x)}</th>" for x in t["measured_head"]),
                "measured_rows": "".join(f"<tr><td>{esc(a)}</td><td>{esc(b)}</td><td><b>{esc(c)}</b></td><td>{esc(d)}</td></tr>" for a, b, c, d in t["measured_rows"]),
                "how": "".join(f"<p>{esc(x)}</p>" for x in t["how"])}
        page = template
        for key, value in fill.items():
            page = page.replace("{{" + key + "}}", value)
        assert "{{" not in page, page[page.index("{{"):][:60]
        (folder / "index.html").write_text(page, "utf-8")
    shutil.copy(HERE / "site.css", out / "site.css")
    shutil.copy(HERE / "icon.svg", out / "icon.svg")
    shutil.copy(ROOT / "packages/ui/tokens.css", out / "tokens.css")
    print("built", ", ".join(texts), "->", out)


main()
