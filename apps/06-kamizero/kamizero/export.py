"""Hands the figures on: Excel, CSV, and a folder for storing invoices that came as data.

Texts from papers are other people's texts. A cell that starts with = + - @ would be run as a formula by Excel, so such cells get a '.
"""
from __future__ import annotations

import csv
import io
import re
import unicodedata
import zipfile

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .tray import Tray


def harmless(v):
    if isinstance(v, str):
        v = "".join(c for c in v if c == "\n" or ord(c) >= 32)
        if v[:1] in ("=", "+", "-", "@", "\t") and not re.fullmatch(r"-?\d[\d,.]*", v):
            return "'" + v
    return v


def _value(c):
    return (c or {}).get("value")


def heads(tray: Tray, rows: list[dict]) -> tuple[list[str], list[list]]:
    names = ["管理番号", "種類", "発行元", "登録番号", "番号", "日付", "支払期限", "宛名", "合計", "10%対象", "10%消費税", "8%対象", "8%消費税", "税込・税抜", "控除できる割合(%)", "勘定科目", "振込先", "確認", "気づいたこと", "ファイル"]
    out = []
    for r in rows:
        rec = tray.record(r)
        f, tax = rec["fields"], {t["rate"]: t for t in rec["taxes"]}
        bank = " ".join(str(_value(rec["bank"].get(k)) or "") for k in ("bank", "branch", "kind", "number", "holder")).strip()
        out.append([r["id"], rec["type"]["value"], *(_value(f.get(k)) for k in ("issuer", "reg_no", "number", "date", "due", "recipient", "total")), *(_value(tax[x][k]) if x in tax else None for x in (10, 8) for k in ("base", "tax")),
                    "・".join(dict.fromkeys("税込" if t["inclusive"] else "税抜" for t in rec["taxes"])), rec["share"], r["account"], bank, "済" if r["done"] else "未", "、".join(NOTES.get(x["code"], x["code"]) for x in rec["findings"]), r["name"]])
    return names, [[harmless(v) for v in row] for row in out]


NOTES = {"tax_wrong": "税額が合わない", "line_rounding": "税額の端数処理が明細ごと", "total_wrong": "合計が合わない", "items_wrong": "明細の合計が合わない", "line_wrong": "明細の計算が合わない", "reg_wrong": "登録番号の検査用数字が合わない", "reg_missing": "登録番号がない", "due_before": "支払期限が発行日より前", "bank_changed": "振込先が前回と違う", "twice": "同じ紙が2枚ある", "other_company": "宛名が自社ではない"}


def lines(tray: Tray, rows: list[dict]) -> tuple[list[str], list[list]]:
    names = ["管理番号", "発行元", "番号", "日付", "行", "品名", "数量", "単位", "単価", "金額", "税率(%)", "勘定科目"]
    out = []
    for r in rows:
        rec = tray.record(r)
        f = rec["fields"]
        for n, i in enumerate(rec["items"], 1):
            c = i["cells"]
            out.append([r["id"], _value(f.get("issuer")), _value(f.get("number")), _value(f.get("date")), n, *(_value(c.get(k)) for k in ("name", "qty", "unit", "price", "amount", "rate")), r["account"]])
    return names, [[harmless(v) for v in row] for row in out]


def to_csv(names: list[str], rows: list[list]) -> bytes:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(names)
    w.writerows([["" if v is None else int(v) if isinstance(v, float) and v == int(v) else v for v in row] for row in rows])
    return out.getvalue().encode("utf-8-sig")


def _sheet(ws, names: list[str], rows: list[list], widths: dict[str, int]) -> None:
    ws.append(names)
    for row in rows:
        ws.append(row)
    for c in ws[1]:
        c.font, c.fill, c.alignment = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="23497F"), Alignment(vertical="center", wrap_text=True)
    for n, name in enumerate(names, 1):
        ws.column_dimensions[get_column_letter(n)].width = widths.get(name, 12)
        if name in ("合計", "10%対象", "10%消費税", "8%対象", "8%消費税", "単価", "金額", "取引金額"):
            for c in ws[get_column_letter(n)][1:]:
                c.number_format = "#,##0;[Red]-#,##0"
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions


def to_excel(tray: Tray, rows: list[dict]) -> bytes:
    book = Workbook()
    wide = {"発行元": 28, "宛名": 26, "登録番号": 18, "番号": 18, "品名": 36, "振込先": 40, "気づいたこと": 30, "ファイル": 26}
    _sheet(book.active, *heads(tray, rows), wide)
    book.active.title = "一覧"
    _sheet(book.create_sheet("明細"), *lines(tray, rows), wide)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def file_name(day: str | None, issuer: str | None, total) -> str:
    """20261130_ひばり運輸㈱_175945, as the tax agency shows it in its questions and answers (電子取引関係 問19)."""
    who = unicodedata.normalize("NFKC", issuer or "").replace("株式会社", "㈱").replace("有限会社", "㈲")
    who = re.sub(r'[\\/:*?"<>|\s\x00-\x1f.]', "", who)[:40] or "不明"
    return f"{(day or '00000000').replace('-', '')}_{who}_{int(total) if total is not None else 0}"


def store(tray: Tray, rows: list[dict]) -> bytes:
    """The files under searchable names, and the index book: date, amount and party can be searched and combined."""
    out, used, index = io.BytesIO(), set(), []
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for r in rows:
            rec = tray.record(r)
            f = rec["fields"]
            path = tray.source(r["id"])
            name = base = file_name(_value(f.get("date")), _value(f.get("issuer")), _value(f.get("total")))
            n = 2
            while name in used:
                name, n = f"{base}_{n}", n + 1
            used.add(name)
            month = (_value(f.get("date")) or "0000-00")[:7]
            z.write(path, f"{month}/{name}{path.suffix}")
            index.append([len(index) + 1, _value(f.get("date")), _value(f.get("total")), _value(f.get("issuer")), rec["type"]["value"], f"{month}/{name}{path.suffix}", " ".join(x for x in (str(_value(f.get("number")) or ""), f"（まとめたファイルの{'・'.join(str(int(p) + 1) for p in r['pages'].split(','))}ページ目）" if r["pages"] else "") if x)])
        names = ["連番", "取引年月日", "取引金額", "取引先", "種類", "ファイル", "備考（番号）"]
        rows_ = [[harmless(v) for v in row] for row in index]
        book = Workbook()
        _sheet(book.active, names, rows_, {"取引先": 30, "ファイル": 50, "取引年月日": 14, "取引金額": 14, "備考（番号）": 18})
        book.active.title = "索引簿"
        buffer = io.BytesIO()
        book.save(buffer)
        z.writestr("索引簿.xlsx", buffer.getvalue())
        z.writestr("はじめにお読みください.txt", README.encode("utf-8-sig"))
    return out.getvalue()


README = """電子取引データの保存用フォルダー

・ファイル名は「日付_取引先_金額」です。索引簿.xlsx でも、日付、金額、取引先を組み合わせて探せます。
  （国税庁「電子帳簿保存法一問一答【電子取引関係】」問19、問50の例。令和8年7月版に合わせています）
・検索のほかに、訂正や削除を防ぐ措置が必要です。たとえば、事務処理規程を定めて、そのとおりに運用します。
  規程のひな形は、国税庁のサイトにあります。
・紙で受け取ったものをスキャンして、紙を捨てる場合（スキャナ保存）には、別の要件があります。
  このソフトは、その要件（タイムスタンプなど）には対応していません。紙は、そのまま保管してください。
・税務の判断は、税理士や税務署に確かめてください。
"""
