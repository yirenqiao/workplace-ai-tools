"""Builds the three sample workbooks (all data is fictional) and records what the old macro makes of the first one.

    python scripts/make_samples.py

Needs XlsxWriter and LibreOffice. The macros stand in scripts/samples_src as text.
"""
from __future__ import annotations

import datetime as dt
import random
import sys
import tempfile
from pathlib import Path

import openpyxl
import xlsxwriter

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE), str(HERE / "libreoffice")]
import run as libreoffice  # noqa: E402
import vba_writer  # noqa: E402

from macrorescue import extract  # noqa: E402

OUT = HERE.parent / "macrorescue" / "sample_data"
SOURCE = HERE / "samples_src"
CLOCK = dt.datetime(2026, 7, 1, 10, 0)
CUSTOMERS = [("T001", "ひいらぎ工務店"), ("T003", "かえで建材"), ("T004", "はやぶさ運輸"), ("T007", "みなも食品"), ("T009", "あけぼの印刷"), ("T012", "しらかば家具"), ("T015", "つばめ電機"), ("T018", "ほたる薬局"), ("T021", "いちょう文具")]
GOODS = [("コピー用紙 A4", 495), ("ボールペン 黒", 85), ("クリアファイル", 45), ("封筒 長3", 335), ("ホチキス針", 125), ("電卓", 1980), ("事務椅子", 15800), ("ラベルシール", 715)]


def book(name: str, macros: list[tuple[str, str, str]], sheets, buttons=()) -> Path:
    """sheets: [(sheet name, function that fills it)]"""
    path = OUT / f"{name}.xlsm"
    with tempfile.TemporaryDirectory() as folder:
        project = Path(folder) / "vbaProject.bin"
        project.write_bytes(vba_writer.project([("ThisWorkbook", "workbook", ""), *((f"Sheet{i}", "sheet", "") for i in range(1, len(sheets) + 1)), *macros]))
        with xlsxwriter.Workbook(path) as wb:
            wb.set_properties({"title": name, "comments": "架空データ（MacroRescue の見本）", "created": dt.datetime(2026, 6, 1)})
            wb.set_vba_name("ThisWorkbook")
            wb.add_vba_project(str(project))
            for i, (title, fill) in enumerate(sheets, 1):
                ws = wb.add_worksheet(title)
                ws.set_vba_name(f"Sheet{i}")
                fill(wb, ws)
                for sheet, cell, macro, caption in buttons:
                    if sheet == title:
                        ws.insert_button(cell, {"macro": macro, "caption": caption, "width": 130, "height": 32})
    return path


def table(wb, ws, heads: list[str], rows: list[list], widths: list[int], first: int = 0, formats: dict[int, str] | None = None) -> None:
    head = wb.add_format({"bold": True, "bg_color": "#DCE6F1", "border": 1})
    styles = {c: wb.add_format({"num_format": f}) for c, f in (formats or {}).items()}
    for c, (h, w) in enumerate(zip(heads, widths)):
        ws.set_column(c, c, w)
        ws.write(first, c, h, head)
    for r, row in enumerate(rows, first + 1):
        for c, v in enumerate(row):
            if isinstance(v, dt.date):
                ws.write_datetime(r, c, dt.datetime(v.year, v.month, v.day), styles.get(c))
            elif v is not None:
                ws.write(r, c, v, styles.get(c))


def sales() -> list[list]:
    rnd = random.Random(7)
    day, rows, number = dt.date(2026, 5, 15), [], 4101
    while day <= dt.date(2026, 7, 6):
        for _ in range(rnd.choice([0, 1, 1, 2, 3]) if day.weekday() < 5 else 0):
            code, name = rnd.choice(CUSTOMERS)
            goods, price = rnd.choice(GOODS)
            n = rnd.choice([1, 2, 3, 4]) if price > 5000 else rnd.choice([3, 5, 7, 9, 10, 20, 30, 50, 100, 120, 200])
            rows.append([day, number, code, name, rnd.choice(["佐藤", "田村", "小林"]), goods, n, price])
            if rnd.random() < .16:
                rows.append([day, number, code, name, rows[-1][4], "送料", 1, 850])
            number += 1
        day += dt.timedelta(days=1)
    return rows


def main() -> None:
    OUT.mkdir(exist_ok=True)
    text = {n: (SOURCE / f"{n}.bas").read_text("utf-8") for n in ("月次集計", "請求書作成", "名簿整形")}

    def summary(wb, ws) -> None:
        ws.write("A1", "得意先別 月次集計", wb.add_format({"bold": True, "font_size": 14}))
        ws.write("A2", "対象月")
        ws.write_datetime("B2", dt.datetime(2026, 6, 1), wb.add_format({"num_format": "yyyy年m月", "bg_color": "#FFF9DB", "border": 1}))
        table(wb, ws, ["コード", "得意先名", "税抜金額", "値引", "消費税", "請求額", "備考"], [], [10, 20, 13, 11, 11, 13, 12], 3)
    first = book("月次売上集計", [("集計", "standard", text["月次集計"])], [("売上明細", lambda wb, ws: table(wb, ws, ["日付", "伝票No", "コード", "得意先名", "担当", "商品", "数量", "単価"], sales(), [12, 9, 9, 18, 8, 18, 8, 10], 0, {0: "yyyy/m/d", 7: "#,##0"})), ("月次集計", summary)],
                 [("月次集計", "I2", "月次集計", "集計する")])

    masters = [["T001", "ひいらぎ工務店", "hiiragi@example.com", 128700, 0], ["T004", "はやぶさ運輸", "hayabusa@example.com", 0, 0], ["T015", "つばめ電機", "tsubame@example.com", 432300, 1], ["T021", "いちょう文具", "icho@example.com", 58410, 0]]

    def form(wb, ws) -> None:
        ws.set_column(0, 3, 16)
        for cell, v in (("A1", "請求書"), ("C3", "発行日"), ("C10", "ご請求額"), ("C11", "お支払期限")):
            ws.write(cell, v)
        ws.protect("keiri2015")
    book("請求書作成", [("Module1", "standard", text["請求書作成"])], [("得意先", lambda wb, ws: table(wb, ws, ["コード", "得意先名", "メール", "請求額", "支払区分"], masters, [10, 20, 26, 12, 10], 0, {3: "#,##0"})), ("雛形", form)], [("得意先", "G2", "請求書作成", "請求書を送る")])

    members = [["M0001", "佐々木 花", "ササキ ハナ", "03-0000-0101", dt.date(2012, 4, 1)], ["M0002", " 大野　健太", "オオノ ケンタ", "(045)000-0142", dt.date(2021, 10, 5)], ["M0003", "Lee Minho", "リー ミンホ", "０９０－００００－０１７３", dt.date(2016, 2, 29)], ["M0004", "藤井 葵 ", "フジイ アオイ", 300000188, dt.date(2024, 7, 15)], ["M0005", "村上　さくら", "ムラカミ サクラ", "06-0000-0119", dt.date(2009, 12, 25)]]
    book("会員名簿", [("Module1", "standard", 'Attribute 名簿整形.VB_ProcData.VB_Invoke_Func = "M\\n14"\n' + text["名簿整形"])], [("名簿", lambda wb, ws: table(wb, ws, ["会員番号", "氏名", "フリガナ", "電話番号", "入会日", "年数", "区分"], members, [10, 18, 20, 18, 12, 8, 10], 0, {4: "yyyy/m/d"}))])

    macros = extract.read(first)
    out = OUT / "月次売上集計_実行後.xlsx"
    done = libreoffice.run([m for m in macros.modules if m.name == "集計"], "月次集計", first, out, CLOCK)
    print("LibreOffice:", done["status"], done.get("error"), done.get("messages"))
    wb = openpyxl.load_workbook(out)
    for r in wb["月次集計"].iter_rows(values_only=True, max_col=7, max_row=16):
        print(r)

    rewritten(first, macros)


def rewritten(first: Path, macros) -> None:
    """What a person might write anew, with two mistakes on purpose: ordinary rounding, and the rule for T015 overlooked"""
    from macrorescue import convert, run_new
    done = convert.convert([m for m in macros.modules if m.name == "集計"], macros.sheets, "月次集計")
    code = done.code
    for old, new in (("Round(金額 * 税率(CDate(out.Range(\"B2\").Value)), 0)", "int(金額 * 税率(CDate(out.Range(\"B2\").Value)) + 0.5)"), ('if コード == "T015":', 'if コード == "":')):
        if code.count(old) != 1:
            raise SystemExit(f"not found: {old}\n{code}")
        code = code.replace(old, new)
    with tempfile.TemporaryDirectory() as folder:
        out = run_new.run(code, done.lines, done.names["月次集計"], first, Path(folder), CLOCK)
        if out["status"] != "ok":
            raise SystemExit(out["error"])
        (OUT / "月次売上集計_書き直した版.xlsx").write_bytes(Path(out["output"]).read_bytes())


if __name__ == "__main__":
    main()
