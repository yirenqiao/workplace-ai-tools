"""Makes the sample papers: one month at a fictional factory. Every company, person, number and account is invented.

    python scripts/make_samples.py        (needs Playwright's Chromium and the Noto CJK fonts)
The registration numbers start with 9 after the check digit. The tax agency has reserved that range and gives it to nobody.
"""
import io
import json
import os
import random
import sys
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]
import paperlook  # noqa: E402

from kamizero.words import check_digit  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "kamizero" / "sample_data"
ME = "みなと台精工株式会社"
SANS, SERIF, MONO = "'Noto Sans CJK JP'", "'Noto Serif CJK JP'", "'IPAGothic'"


def reg(seed: str) -> str:
    rng = random.Random(seed)
    base = "9" + "".join(rng.choice("0123456789") for _ in range(11))
    return f"T{check_digit(base)}{base}"


def yen(n) -> str:
    return f"{int(n):,}" if n >= 0 else f"▲{abs(int(n)):,}"


SELLERS = {
    "hibari": dict(name="ひばり運輸株式会社", post="〒000-0011", address="架空県みなと台市流通町2-4-1", tel="000-0000-0101", bank=("うみかぜ銀行", "流通支店", "普通", "0012841", "ヒバリウンユ（カ")),
    "kurumi": dict(name="株式会社くるみ工具", post="〒000-0042", address="架空県みなと台市東工業団地8-3", tel="000-0000-0142", bank=("みなと台信用金庫", "東支店", "当座", "0104477", "カ）クルミコウグ")),
    "asagiri": dict(name="有限会社あさぎり食品", post="〒000-0025", address="架空県みなと台市朝霧1-12", tel="000-0000-0125", bank=("みなと台信用金庫", "本店", "普通", "0220915", "ユ）アサギリシヨクヒン")),
    "kamome": dict(name="かもめ電設株式会社", post="〒000-0033", address="架空県みなと台市港南5-7-2", tel="000-0000-0133", bank=("うみかぜ銀行", "港南支店", "普通", "0087316", "カモメデンセツ（カ")),
    "tsukimi": dict(name="つきみデザイン", post="〒000-0077", address="架空県みなと台市西町3-9 201号", tel="000-0000-0177", bank=("うみかぜ銀行", "西町支店", "普通", "0051203", "ツキミ ハルカ")),
    "tsubame": dict(name="つばめ産業株式会社", post="〒000-0066", address="架空県すずかけ市中央2-2-8", tel="000-0000-0166", bank=None),
    "tomarigi": dict(name="喫茶とまりぎ", post="〒000-0012", address="架空県みなと台市駅前1-1", tel="000-0000-0112", bank=None),
}


def sums(items: list, how: str = "floor", per_line: bool = False) -> dict:
    """items: (name, quantity, unit, price, rate). Tax once per rate, as the law asks, unless per_line."""
    turn = {"floor": lambda n: n // 100, "round": lambda n: (n + 50) // 100}[how]
    out = {}
    for rate in (10, 8):
        lines = [round(q * p) for _, q, _, p, r in items if r == rate]
        if lines:
            out[rate] = (sum(lines), sum(turn(a * rate) for a in lines) if per_line else turn(sum(lines) * rate))
    return out


CSS = """*{margin:0;padding:0;box-sizing:border-box}@page{size:A4;margin:0}body{font-family:%s;font-size:10.5pt;color:#111}.p{width:210mm;height:296.5mm;padding:16mm 17mm;position:relative;page-break-after:always;overflow:hidden}
table{border-collapse:collapse}.r{text-align:right}.c{text-align:center}.t td,.t th{border:1px solid #333;padding:1.6mm 2mm;font-weight:400}.t th{background:#e9edf2}.h td,.h th{border-bottom:1px solid #888;padding:1.7mm 2mm;font-weight:400}.h th{border-bottom:2px solid #333}"""


def invoice_a(s, no, day, due, items, how="floor", per_line=False, font=SANS, title="請求書", bank=None, note="") -> str:
    """The usual form: total on top, a table with lines, the sums below."""
    t = sums(items, how, per_line)
    total = sum(a + b for a, b in t.values())
    rows = "".join(f"<tr><td>{n}{' ※' if r == 8 else ''}</td><td class=r>{q:g}</td><td class=c>{u}</td><td class=r>{yen(p)}</td><td class=r>{yen(round(q * p))}</td></tr>" for n, q, u, p, r in items)
    rows += "<tr><td>&nbsp;</td><td></td><td></td><td></td><td></td></tr>" * max(0, 9 - len(items))
    tax = "".join(f"<tr><th>{r}%対象</th><td class=r style='width:30mm'>{yen(a)}</td><th>消費税</th><td class=r style='width:26mm'>{yen(b)}</td></tr>" for r, (a, b) in t.items())
    b = bank or s["bank"]
    pay = f"<p style='margin-top:9mm'>お振込先：{b[0]}　{b[1]}　{b[2]}　{b[3]}<br>口座名義：{b[4]}</p>" if b and title == "請求書" else ""
    return f"""<div class=p style="font-family:{font}"><h1 class=c style="font-size:21pt;letter-spacing:.6em;font-weight:600">{title}</h1>
<div style="display:flex;justify-content:space-between;margin-top:10mm"><div style="width:92mm"><p style="font-size:14pt;border-bottom:1px solid #111;padding-bottom:1mm">{ME}　御中</p><p style="margin-top:7mm">下記のとおりご{title[:2]}申し上げます。</p>
<p style="margin-top:5mm;font-size:16pt;border-bottom:3px double #111;padding-bottom:1mm">{'ご請求金額' if title == '請求書' else '合計金額'}　<b>¥{yen(total)}-</b></p>{f'<p style="margin-top:3mm">お支払期限：{due}</p>' if due else ''}</div>
<div style="width:72mm"><p>{title}番号：{no}</p><p>発行日：{day}</p><p style="font-size:13pt;margin-top:6mm" class=seal>{s['name']}</p><p>{s['post']}</p><p>{s['address']}</p><p>TEL {s['tel']}</p>{f"<p>登録番号：{s['reg']}</p>" if s.get('reg') else ''}</div></div>
<table class=t style="width:100%;margin-top:9mm"><tr><th style="width:78mm">品名</th><th>数量</th><th>単位</th><th>単価</th><th>金額</th></tr>{rows}</table>
<div style="display:flex;justify-content:flex-end;margin-top:4mm"><table class=t>{tax}<tr><th colspan=3>合計（税込）</th><td class=r><b>{yen(total)}</b></td></tr></table></div>
{'<p style="margin-top:2mm">※は軽減税率（8%）対象です。</p>' if 8 in t else ''}{pay}<p style="margin-top:4mm">{note}</p></div>"""


def invoice_b(s, no, day, due, items, how="floor", font=SERIF) -> str:
    """No lines around the table, sums on the right, the sender at the top left."""
    t = sums(items, how)
    base, tax = sum(a for a, _ in t.values()), sum(b for _, b in t.values())
    rows = "".join(f"<tr><td style='width:20mm'>{d}</td><td>{n}</td><td class=r>{q:g}{u}</td><td class=r>{yen(p)}</td><td class=r>{yen(round(q * p))}</td></tr>" for (n, q, u, p, r), d in zip(items, ["11/04", "11/09", "11/12", "11/16", "11/20", "11/24", "11/27"]))
    b = s["bank"]
    return f"""<div class=p style="font-family:{font}"><div style="display:flex;justify-content:space-between"><div><p style="font-size:15pt" class=seal>{s['name']}</p><p>{s['post']} {s['address']}</p><p>電話 {s['tel']}</p>{f"<p>登録番号 {s['reg']}</p>" if s.get('reg') else ''}</div><div class=r><h1 style="font-size:24pt;font-weight:600">御請求書</h1><p>No. {no}</p><p>{day}</p></div></div>
<p style="font-size:14pt;margin-top:14mm">{ME} 御中</p><table class=h style="width:100%;margin-top:10mm"><tr><th>日付</th><th style="text-align:left">摘要</th><th class=r>数量</th><th class=r>単価</th><th class=r>金額</th></tr>{rows}</table>
<table style="margin:8mm 0 0 auto;width:80mm" class=h><tr><td>小計</td><td class=r>{yen(base)}</td></tr><tr><td>消費税（10%）</td><td class=r>{yen(tax)}</td></tr><tr><td style="font-size:13pt">ご請求額</td><td class=r style="font-size:15pt">¥{yen(base + tax)}</td></tr></table>
<p style="margin-top:12mm">お支払期日　{due}</p><p>振込先　{b[0]} {b[1]}（{b[2]}）{b[3]}　{b[4]}</p></div>"""


def order(s, no, day, want, items) -> str:
    t = sums(items)
    total = sum(a + b for a, b in t.values())
    rows = "".join(f"<tr><td class=c>{i}</td><td>{c}</td><td>{n}</td><td class=r>{q:g}</td><td class=c>{u}</td><td class=r>{yen(p)}</td><td class=r>{yen(q * p)}</td><td class=c>{want}</td></tr>" for i, ((n, q, u, p, r), c) in enumerate(zip(items, ["SH-1204", "BR-0077", "FL-3310", "SP-0092"]), 1))
    return f"""<div class=p style="font-family:{MONO}"><h1 class=c style="font-size:22pt;letter-spacing:.4em">注文書</h1><div style="display:flex;justify-content:space-between;margin-top:9mm"><div><p style="font-size:14pt">{ME} 御中</p><p style="margin-top:6mm">下記のとおり注文いたします。</p></div><div><p>注文番号：{no}</p><p>注文日：{day}</p><p style="font-size:13pt;margin-top:4mm">{s['name']}</p><p>{s['address']}</p><p>TEL {s['tel']}</p><p>担当：資材課　早川</p></div></div>
<table class=t style="width:100%;margin-top:9mm;font-size:9.5pt"><tr><th>No.</th><th>品番</th><th>品名</th><th>数量</th><th>単位</th><th>単価</th><th>金額</th><th>納期</th></tr>{rows}</table>
<table class=t style="margin:5mm 0 0 auto"><tr><th>税抜合計</th><td class=r style="width:32mm">{yen(t[10][0])}</td></tr><tr><th>消費税(10%)</th><td class=r>{yen(t[10][1])}</td></tr><tr><th>注文合計</th><td class=r>{yen(total)}</td></tr></table></div>"""


def receipt(s, day, items) -> str:
    base = {r: sum(q * p for _, q, _, p, x in items if x == r) for r in (10, 8)}
    tax = {r: a * r // (100 + r) for r, a in base.items()}
    total = sum(base.values())
    rows = "".join(f"<tr><td>{n}{'※' if r == 8 else ''}</td><td class=r>{q}点</td><td class=r>¥{yen(q * p)}</td></tr>" for n, q, _, p, r in items)
    return f"""<div style="width:80mm;padding:6mm 5mm;font-family:{MONO};font-size:9.5pt;background:#fff" id=slip><p class=c style="font-size:15pt">{s['name']}</p><p class=c>{s['address']}</p><p class=c>TEL {s['tel']}</p><p class=c>登録番号 {s['reg']}</p><p class=c style="font-size:13pt;margin:3mm 0">領収書</p><p>{day}　レジ01　No.004182</p>
<table style="width:100%;margin-top:2mm;border-top:1px dashed #000">{rows}</table><table style="width:100%;border-top:1px dashed #000"><tr style="font-size:14pt"><td>合計</td><td class=r>¥{yen(total)}</td></tr>
<tr><td>(10%対象　¥{yen(base[10])})</td><td class=r>内消費税 ¥{yen(tax[10])}</td></tr><tr><td>(8%対象　¥{yen(base[8])})</td><td class=r>内消費税 ¥{yen(tax[8])}</td></tr><tr><td>お預り</td><td class=r>¥{yen(-(-total // 1000) * 1000)}</td></tr><tr><td>お釣り</td><td class=r>¥{yen(-(-total // 1000) * 1000 - total)}</td></tr></table><p style="margin-top:2mm">※は軽減税率対象です</p></div>"""


def main() -> None:
    for k in ("hibari", "kurumi", "asagiri", "kamome", "tomarigi"):
        SELLERS[k]["reg"] = reg(k)
    files = OUT / "files"
    files.mkdir(parents=True, exist_ok=True)
    for f in files.iterdir():
        f.unlink()
    s, note = SELLERS, {}
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None)
        page = browser.new_page(device_scale_factor=1)

        def pdf(*bodies) -> bytes:
            page.set_content(f"<html lang=ja><style>{CSS % SANS}</style>{''.join(bodies)}</html>")
            return page.pdf(format="A4", print_background=True)

        def picture(body: str) -> Image.Image:
            doc = pdfium.PdfDocument(pdf(body))
            return doc[0].render(scale=200 / 72).to_pil().convert("RGB")

        def save(name: str, img: Image.Image, why: str, quality: int = 82) -> None:
            img.save(files / name, quality=quality) if name.endswith("jpg") else img.save(files / name)
            note[name] = why

        trucks = [("チャーター便（みなと台→すずかけ）", 4, "便", 28500, 10), ("混載便", 11, "件", 3850, 10), ("時間指定料", 3, "件", 1200, 10)]
        first = invoice_a(s["hibari"], "HB-26110042", "2026年11月30日", "2026年12月31日", trucks)
        (files / "ひばり運輸_11月分.pdf").write_bytes(pdf(first))
        note["ひばり運輸_11月分.pdf"] = "a clean PDF from a mail: nothing to look at"
        other = ("うみかぜ銀行", "すずかけ支店", "普通", "0733902", "ヒバリウンユ（カ")
        december = invoice_a(s["hibari"], "HB-26120038", "2026年12月18日", "2027年1月31日", [("チャーター便（みなと台→すずかけ）", 3, "便", 28500, 10), ("混載便", 8, "件", 3850, 10)], bank=other)
        (files / "ひばり運輸_12月分.pdf").write_bytes(pdf(december))
        note["ひばり運輸_12月分.pdf"] = "the account differs from the one of last month"

        tools = [("超硬エンドミル φ6", 12, "本", 3480, 10), ("ハイスドリル φ3.2", 30, "本", 265, 10), ("切削油 18L", 2, "缶", 14800, 10), ("軍手（12双入）", 5, "袋", 720, 10), ("研磨布 #400", 40, "枚", 95, 10)]
        page_ = picture(invoice_b(s["kurumi"], "2611-0385", "2026年11月25日", "2026年12月25日", tools))
        page_ = paperlook.stamp(page_, (470, 95), "株式会社くるみ工具之印", 165, seed=3)
        save("scan_001.jpg", paperlook.scan(page_, 11, "normal"), "a scan with a seal over the name")

        tea = [("緑茶ティーバッグ 100袋", 7, "箱", 1185, 8), ("レギュラーコーヒー 500g", 6, "袋", 1870, 8), ("紙コップ 100個", 6, "本", 336, 10), ("クリーナー", 3, "本", 459, 10), ("スティックシュガー", 2, "袋", 941, 8), ("ミルクポーション", 5, "袋", 374, 8), ("紅茶 25袋", 2, "箱", 841, 8)]
        save("scan_002.jpg", paperlook.scan(picture(invoice_a(s["asagiri"], "A-1127", "令和8年11月20日", "令和8年12月20日", tea, "round", True, SERIF)), 12, "normal"), "the tax was rounded line by line and added up")

        work = [("第2工場 分電盤更新工事", 1, "式", 186000, 10), ("ブレーカー 3P 60A", 4, "個", 7350, 10), ("電線 CV 8sq-3C", 35, "m", 640, 10), ("廃材処分費", 1, "式", 12000, 10)]
        save("IMG_0412.jpg", paperlook.photo(picture(invoice_a(s["kamome"], "K26-118", "2026/11/28", "2026/12/28", work)), 21, "normal").rotate(90, expand=True), "a photo, taken sideways", 80)

        leaflet = [("会社案内 デザイン・修正", 1, "式", 68000, 10), ("名刺データ作成", 6, "名", 2500, 10)]
        (files / "つきみデザイン_請求書.pdf").write_bytes(pdf(invoice_a(s["tsukimi"], "2026-19", "2026年12月1日", "2026年12月31日", leaflet, font=SERIF)))
        note["つきみデザイン_請求書.pdf"] = "no registration number: only 70% of the tax can be deducted"

        parts = [("シャフト A型 φ12×180", 120, "本", 840, 10), ("ブラケット 左右組", 60, "組", 1260, 10), ("フランジ SUS304", 45, "個", 2150, 10), ("スペーサー t2.0", 400, "枚", 38, 10)]
        save("fax_1203.png", paperlook.fax(picture(order(s["tsubame"], "TB-26-1207", "2026年12月3日", "12/22", parts)), 31).convert("1"), "an order that came by fax")

        # the scanner makes one PDF out of a pile
        pile = []
        for k, (no, day, items) in enumerate([("N-20488", "2026年11月9日", tools[:3]), ("N-20513", "2026年11月16日", tools[3:]), ("N-20561", "2026年11月25日", [("超硬エンドミル φ10", 4, "本", 6980, 10), ("砥石 WA60", 2, "個", 4350, 10)])]):
            pile.append(paperlook.scan(picture(invoice_a(s["kurumi"], no, day, "", items, title="納品書")), 41 + k, "light"))
        pile[0].save(files / "スキャン_納品書まとめ.pdf", save_all=True, append_images=pile[1:], resolution=200, quality=72)
        note["スキャン_納品書まとめ.pdf"] = "three delivery notes in one file"

        page.set_content(f"<html lang=ja><style>{CSS % SANS}</style>{receipt(s['tomarigi'], '2026年12月8日 12:41', [('日替わり弁当', 6, '', 780, 8), ('お茶 500ml', 6, '', 150, 8), ('会議室利用', 1, '', 2200, 10)])}</html>")
        slip = Image.open(io.BytesIO(browser.new_page(device_scale_factor=3).screenshot() if False else page.locator("#slip").screenshot())).convert("RGB")
        slip = slip.resize((slip.width * 2, slip.height * 2), Image.LANCZOS)
        save("IMG_0420.jpg", paperlook.photo(slip, 23, "light"), "a photo of a till receipt", 85)

        # a flake of toner is missing in one digit of the tax: it is read as 15,500, and the sums tell that it was 15,600
        lamps = [("LED照明 取替（事務所）", 14, "台", 8900, 10), ("高所作業車 使用料", 1, "日", 23000, 10), ("照明器具 処分費", 14, "台", 600, 10)]
        page_ = picture(invoice_a(s["kamome"], "K26-125", "2026/12/10", "2027/1/10", lamps))
        ImageDraw.Draw(page_).line(FLAKE, fill=(255, 255, 255), width=11)
        save("scan_003.jpg", paperlook.scan(page_, 13, "normal"), "a flake of toner is missing in the tax")

        save("scan_004.jpg", paperlook.scan(picture(first), 14, "light"), "the same invoice came once more on paper")
        browser.close()
    (OUT / "samples.json").write_text(json.dumps({"company": ME, "today": "2026-12-21", "files": note}, ensure_ascii=False, indent=1) + "\n", "utf-8")
    print(sum(f.stat().st_size for f in files.iterdir()) // 1024, "KB", len(note), "files")


FLAKE = (1436, 1556, 1468, 1572)

if __name__ == "__main__":
    main()
