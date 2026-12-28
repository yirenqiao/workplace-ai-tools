import gzip
import io
import json
import os
import re
import subprocess
import sys
import time
import tomllib
import zipfile
from datetime import date
from pathlib import Path

import openpyxl
import pypdfium2 as pdfium
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from ai_core import i18n
from ai_core.errors import AIError
from kamizero import check, export, fields, mcp_app, models, page, words
from kamizero.ai import ACCOUNTS, compare, letter
from kamizero.app import LOCALES, create_app
from kamizero.ocr import Char, Line
from kamizero.tray import SAMPLES, Tray, alike, bare, read_value

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent / "scripts")]
import quality  # noqa: E402

LANGS = ("ja", "zh", "en")
TODAY = date(2026, 12, 21)
FILES = SAMPLES / "files"
NOVEMBER, DECEMBER = "ひばり運輸_11月分.pdf", "ひばり運輸_12月分.pdf"


def number(base12: str) -> str:
    return f"T{words.check_digit(base12)}{base12}"


REG = number("900000000001")


def sheet(*lines, sure=1., source="text", size=20., others=None) -> page.Page:
    """A page out of (x, y, text): every letter is as wide as in print, full or half."""
    out = []
    for x, y, text in lines:
        wide = [size * (1. if ord(c) > 0x2fff or c in "％（）" else .5) for c in text]
        total, at, chars = sum(wide), 0., []
        for n, (c, w) in enumerate(zip(text, wide)):
            chars.append(Char(c, sure, (others or {}).get((text, n), []), (at + w / 2) / total))
            at += w
        out.append(Line(text, sure, (x, y, x + total, y + size), chars))
    return page.Page(Image.new("1", (1654, 2339)), out, source)


def table(*rows, y=500, heads=("品名", "数量", "単位", "単価", "金額"), at=(100, 700, 800, 950, 1200)):
    lines = [(x, y, h) for x, h in zip(at, heads)]
    for n, r in enumerate(rows, 1):
        lines += [(x, y + 40 * n, str(c)) for x, c in zip(at, r) if c not in ("", None)]
    return lines


def invoice(base=10000, tax=1000, total=None, rate=10, extra=(), reg=REG, due="2027/01/31", rows=(("部品A", "10", "個", "1,000", "10,000"),), day="2026/11/30", **kw) -> page.Page:
    total = base + tax if total is None else total
    lines = [(700, 60, "請求書"), (100, 160, "みなと台精工株式会社 御中"), (1000, 160, "請求書番号：A-0042"), (1000, 200, f"発行日：{day}"), (1000, 260, "ためし商事株式会社"), (100, 300, f"ご請求金額 ¥{total:,}"), (100, 350, f"お支払期限：{due}"),
             *([(1000, 300, f"登録番号：{reg}")] if reg else []), *table(*rows), (800, 1000, f"{rate}%対象"), (1000, 1000, f"{base:,}"), (1150, 1000, "消費税"), (1300, 1000, f"{tax:,}"), (800, 1050, "合計（税込）"), (1300, 1050, f"{total:,}"), *extra]
    return sheet(*lines, **kw)


def judged(p, today=TODAY, again=None):
    return check.judge(fields.extract([p] if isinstance(p, page.Page) else p), again, today)


def codes(rec) -> list[str]:
    return [f["code"] for f in rec["findings"]]


def value(rec, key):
    return (rec["fields"].get(key) or {}).get("value")


# ---------------------------------------------------------------- numbers, days, registration numbers
def test_the_check_digit_follows_the_rule_of_the_ministry():
    assert words.good_number("T7000012050002")          # 国税庁: its own published number
    assert not words.good_number("T7000012050003") and not words.good_number("T1000012050002")
    assert words.good_number(REG) and REG[2] == "9"          # invented numbers of the tests start with 9: no company has one


@pytest.mark.parametrize("text", ["T７０００　０１２０　５０００２", "登録番号：Ｔ7000012050002", "T7-0000-1205-0002", "T7 0000 1205 0002", "登録番号 T 7000012050002"])
def test_registration_numbers_in_every_writing(text):
    assert read_value("reg_no", text) == "T7000012050002"


@pytest.mark.parametrize("text, want", [("¥12,345-", 12345), ("12,345円", 12345), ("￥１２，３４５", 12345), ("金壱萬弐阡参百円也", 12300), ("△1,200", -1200), ("合計 ¥7,780", 7780)])
def test_amounts_in_every_writing(text, want):
    assert read_value("total", text) == want


@pytest.mark.parametrize("text, want", [("令和8年12月1日", "2026-12-01"), ("R8.12.1", "2026-12-01"), ("2026/12/01", "2026-12-01"), ("２０２６年１２月１日", "2026-12-01"), ("26.12.1", "2026-12-01"), ("2026年13月1日", None)])
def test_days_in_every_writing(text, want):
    assert read_value("date", text) == want


@pytest.mark.parametrize("day, share", [("2026-09-30", 80), ("2026-10-01", 70), ("2028-09-30", 70), ("2028-10-01", 50), ("2030-10-01", 30), ("2031-09-30", 30), ("2031-10-01", 0)])
def test_the_share_that_can_be_deducted_changes_on_the_right_day(day, share):
    assert check.deductible(day) == share


# ---------------------------------------------------------------- the rules on whole papers
def test_a_clean_invoice_needs_nobody():
    r = judged(invoice())
    assert (r["type"]["value"], value(r, "issuer"), value(r, "reg_no"), value(r, "number"), value(r, "date"), value(r, "due"), value(r, "total")) == ("請求書", "ためし商事株式会社", REG, "A-0042", "2026-11-30", "2027-01-31", 11000)
    assert value(r, "recipient") == "みなと台精工株式会社" and r["items_ok"] and r["total_ok"] and not r["findings"]
    assert all(c["ok"] for c in r["fields"].values()) and all(t["ok"] for t in r["taxes"]) and all(i["ok"] for i in r["items"])


@pytest.mark.parametrize("tax, fine", [(1000, True), (1001, True), (999, False), (1002, False)])
def test_the_tax_may_be_rounded_up_or_down_once(tax, fine):
    r = judged(invoice(base=10005, tax=tax, rows=(("部品A", "1", "個", "10,005", "10,005"),)))
    assert ("tax_wrong" in codes(r)) is not fine and r["taxes"][0]["ok"] is fine


def test_rounding_line_by_line_is_named():
    r = judged(invoice(base=5997, tax=597, rows=[(f"部品{x}", "1", "個", "1,999", "1,999") for x in "ABC"]))          # 199.9 yen each, cut off three times
    assert codes(r) == ["line_rounding"] and r["findings"][0]["params"] == {"rate": 10, "tax": 597, "right": 599}


def test_a_wrong_total_and_a_wrong_line_are_found():
    assert "total_wrong" in codes(judged(invoice(total=12000)))
    r = judged(invoice(rows=(("部品A", "10", "個", "1,000", "10,000"), ("部品B", "1", "個", "500", "500"))))
    assert "items_wrong" in codes(r) and not r["items_ok"]
    assert "line_wrong" in codes(judged(invoice(rows=(("部品A", "9", "個", "1,000", "10,000"),))))


def test_missing_wrong_and_late():
    assert "reg_missing" in codes(judged(invoice(reg=None)))
    bad = "T1" + REG[2:] if REG[1] != "1" else "T2" + REG[2:]
    r = judged(invoice(reg=bad))
    assert "reg_wrong" in codes(r) and not r["fields"]["reg_no"]["ok"]
    assert "due_before" in codes(judged(invoice(due="2026/10/31")))
    assert judged(invoice(reg=None))["share"] == 70 and judged(invoice())["share"] == 100


def test_a_digit_is_repaired_only_when_the_sums_leave_one_way():
    def scan(others, total=11000):
        return judged(invoice(tax=1900, total=total, source="ocr", sure=.99, others={("1,900", 2): others}))
    r = scan([("0", .3)])
    assert r["taxes"][0]["tax"]["value"] == 1000 and r["taxes"][0]["tax"]["read"] == 1900 and r["taxes"][0]["why"] == ["fixed"] and not r["taxes"][0]["ok"]          # a proposal: a person looks at it
    r = scan([("3", .3)])          # the second reading does not fit either: nothing is made up
    assert r["taxes"][0]["tax"]["value"] == 1900 and not r["taxes"][0]["ok"] and "read" not in r["taxes"][0]["tax"]


def test_a_misread_registration_number_is_only_proposed():
    n = 5
    wrong = REG[:n] + ("8" if REG[n] != "8" else "3") + REG[n + 1:]
    text = f"登録番号：{wrong}"
    r = judged(invoice(reg=wrong, source="ocr", sure=.99, others={(text, 5 + n): [(REG[n], .2)]}))
    assert value(r, "reg_no") == REG and not r["fields"]["reg_no"]["ok"] and r["fields"]["reg_no"]["why"] == ["fixed"]


def test_every_line_gets_its_rate_only_if_there_is_one_way():
    def two(rows):
        low, high = 1080, 2000
        return judged(sheet((700, 60, "請求書"), (1000, 260, "ためし商事株式会社"), (1000, 300, f"登録番号：{REG}"), *table(*rows), (700, 1000, "10%対象"), (900, 1000, f"{high:,}"), (1100, 1000, "消費税"), (1300, 1000, "200"), (700, 1040, "8%対象"), (900, 1040, f"{low:,}"), (1100, 1040, "消費税"), (1300, 1040, "86"), (800, 1100, "合計"), (1300, 1100, "3,366")))
    rates = [i["cells"]["rate"]["value"] for i in two((("お茶", "1", "箱", "1,080", "1,080"), ("封筒", "2", "箱", "1,000", "2,000")))["items"]]
    assert rates == [8, 10]
    r = two((("お茶", "1", "箱", "1,080", "1,080"), ("水", "1", "箱", "1,080", "1,080"), ("封筒", "1", "箱", "920", "920")))
    assert all("rate" not in i["cells"] for i in r["items"])          # tea or water? Both would do


def test_a_short_name_is_not_taken_for_a_note_in_the_margin():
    """The heading stands in the middle of a wide column: the name ends long before it."""
    rows = (("長い名前の部品セット一式（青・大）", "4", "式", "1,000", "4,000"), ("便", "6", "回", "1,000", "6,000"))
    lines = table(*rows, at=(420, 700, 800, 950, 1200))
    lines = [(120 if x == 420 and y > 500 else x, y, t) for x, y, t in lines]
    p = sheet((700, 60, "請求書"), (1000, 260, "ためし商事株式会社"), (1000, 300, f"登録番号：{REG}"), *lines, (800, 1000, "10%対象"), (1000, 1000, "10,000"), (1150, 1000, "消費税"), (1300, 1000, "1,000"), (800, 1050, "合計"), (1300, 1050, "11,000"))
    assert [i["cells"]["name"]["value"] for i in judged(p)["items"]] == [r[0] for r in rows]


def test_a_line_without_a_name_is_shown():
    r = judged(invoice(rows=(("", "10", "個", "1,000", "10,000"),)))
    assert r["items"][0]["why"] == ["no_name"] and not r["items"][0]["ok"]


@pytest.mark.parametrize("kept, least, wrong", [("a", 232, 2), ("b", 232, 2)])
def test_the_sixty_test_papers_stay_as_good_as_they_were(kept, least, wrong):
    """Letters as the reader saw them on 30 + 30 papers that were made without knowledge of the rules (README: how it was measured)."""
    data = json.loads(gzip.decompress((HERE / "papers" / f"{kept}.json.gz").read_bytes()))
    rows, missed = [], []
    for name, want in data["labels"].items():
        r, result, _ = quality.from_letters(name, data["papers"][name], want, date(2026, 12, 31))
        rows += r
        if want.get("problems") and not codes(result):
            missed.append(name)
    head = [x for x in rows if not x["field"].startswith(("item", "bank"))]
    assert sum(x["right"] for x in head) >= least and sum(x["state"] == "ok" and not x["right"] for x in head) <= wrong
    assert all(x["right"] for x in rows if x["field"].startswith("bank")) and not missed
    assert sum(x["state"] == "ok" and not x["right"] for x in rows if x["field"] == "item") <= 3


# ---------------------------------------------------------------- files
class NoReader:
    """Stands in for the reading models: the papers of these tests are PDFs that carry their own letters."""
    def __getattr__(self, name):
        raise AssertionError("the pictures of this test need no reading")


@pytest.fixture
def tray(home, monkeypatch):
    monkeypatch.setattr(Tray, "load_samples", lambda self: self.meta("samples", "1"))
    return Tray(reader=NoReader)


def put(tray, *names) -> list[int]:
    out = []
    for name in names:
        out.append(tray.add(name, (FILES / name).read_bytes()))
        tray.read(out[-1])
    return out


def pile(*names) -> bytes:
    new = pdfium.PdfDocument.new()
    for n in names:
        new.import_pages(pdfium.PdfDocument(FILES / n))
    out = io.BytesIO()
    new.save(out)
    return out.getvalue()


def blank(pages=1, size=(595, 842)) -> bytes:
    doc = pdfium.PdfDocument.new()
    for _ in range(pages):
        doc.new_page(*size)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def state(tray, pid):
    r = tray.row(pid)
    return r["state"], json.loads(r["error"])["code"] if r["error"] else None


@pytest.mark.parametrize("name, raw, code", [("a.pdf", b"%PDF-1.7 broken", "doc_broken"), ("a.jpg", b"\xff\xd8\xff not a picture", "doc_broken"), ("a.png", b"GIF89a", "doc_broken"), ("long.pdf", blank(61), "doc_too_long")])
def test_strange_files_say_what_is_wrong_and_the_next_one_is_read(tray, name, raw, code):
    bad = tray.add(name, raw)
    tray.read(bad)
    assert state(tray, bad) == ("error", code)
    assert state(tray, put(tray, NOVEMBER)[0]) == ("read", None)


@pytest.mark.parametrize("name, raw, code", [("a.exe", b"MZ", "doc_type"), ("a.pdf", b"", "doc_empty"), ("noending", b"x", "doc_type")])
def test_files_that_are_not_taken_at_all(tray, name, raw, code):
    with pytest.raises(AIError) as e:
        tray.add(name, raw)
    assert e.value.code == code and not tray.all()


def test_a_huge_picture_and_a_huge_page_do_not_fill_the_memory(tray):
    out = io.BytesIO()
    Image.new("1", (20000, 20000)).save(out, "PNG")
    assert len(out.getvalue()) < 200_000
    bomb = tray.add("bomb.png", out.getvalue())
    tray.read(bomb)
    assert state(tray, bomb) == ("error", "doc_too_big")
    doc = pdfium.PdfDocument(blank(1, (14400, 14400)))
    w, h = doc[0].get_size()
    assert min(page.DPI / 72, (page.MAX_PIXELS / 4 / (w * h)) ** .5) ** 2 * w * h <= page.MAX_PIXELS / 4 + 1


def test_the_name_of_a_file_cannot_leave_the_folder(tray):
    pid = tray.add("..\\..\\evil/../請求書.pdf", (FILES / NOVEMBER).read_bytes())
    assert tray.row(pid)["name"] == "請求書.pdf" and tray.source(pid).resolve().is_relative_to(tray.folder.resolve())


def test_a_pile_in_one_file_becomes_single_papers(tray):
    pid = tray.add("まとめ.pdf", pile(NOVEMBER, DECEMBER))
    tray.read(pid)
    found = tray.all()
    assert [p["number"] if "number" in p else tray.row(p["id"])["number"] for p in found] == ["HB-26110031", "HB-26120038"] or [p["total"] for p in found] == [175945, 127930]
    assert all(p["part"] for p in found) and all(tray.picture(p["id"], 0).exists() for p in found)
    tray._set(found[1]["id"], state="waiting")
    tray.read(found[1]["id"])          # read again: still the same part of the pile
    assert [p["total"] for p in tray.all()] == [175945, 127930]
    with zipfile.ZipFile(io.BytesIO(export.store(tray, tray._rows()))) as z:
        index = openpyxl.load_workbook(io.BytesIO(z.read("索引簿.xlsx"))).active
        assert index["G3"].value.endswith("（まとめたファイルの2ページ目）")


def test_the_same_paper_twice_and_a_changed_account(tray):
    a, b, c = put(tray, NOVEMBER, DECEMBER, NOVEMBER)
    found = {p["id"]: [f["code"] for f in p["findings"]] for p in tray.all()}
    assert found == {a: ["twice"], b: ["bank_changed"], c: ["twice"]}
    tray.delete(c)
    assert [f["code"] for f in tray.all()[0]["findings"]] == []


def test_a_paper_for_somebody_else(tray):
    pid, = put(tray, NOVEMBER)
    tray.meta("own", "べつの会社株式会社")
    assert codes(tray.record(tray.row(pid))) == ["other_company"]
    tray.meta("own", "みなと台精工㈱")
    assert codes(tray.record(tray.row(pid))) == []


# ---------------------------------------------------------------- corrections, and what is learned from them
def test_corrections_are_counted_again_and_the_first_reading_is_kept(tray):
    pid, = put(tray, NOVEMBER)
    first = tray.row(pid)["result"]
    tray.change(pid, {"tax.10": {"value": {"base": "159,950", "tax": "15,000"}}}, [])
    rec = tray.record(tray.row(pid))
    assert "tax_wrong" in codes(rec) and "total_wrong" in codes(rec)
    tray.change(pid, {"tax.10": {"value": {"base": 159950, "tax": 15995}}}, [])
    assert codes(tray.record(tray.row(pid))) == [] and tray.row(pid)["result"] == first
    tray.change(pid, {"item.0": {"value": None}}, [])
    rec = tray.record(tray.row(pid))
    assert len(rec["items"]) == 2 and "items_wrong" in codes(rec) and not rec["items_ok"]
    tray.change(pid, {"item.9": {"value": {"name": "追加の便", "qty": 4, "price": 28500, "amount": 114000, "rate": 10}}}, [])
    rec = tray.record(tray.row(pid))
    assert rec["items_ok"] and [i["cells"]["name"]["value"] for i in rec["items"]][-1] == "追加の便"


@pytest.mark.parametrize("key, v", [("total", "たくさん"), ("date", "2026-02-30"), ("type", "ラブレター"), ("nothing", 1), ("tax.9", {"base": 1, "tax": 1}), ("total", 1e15), ("item.0", {"name": "x", "amount": "abc"})])
def test_nonsense_is_refused(tray, key, v):
    pid, = put(tray, NOVEMBER)
    with pytest.raises(AIError) as e:
        tray.change(pid, {key: {"value": v}}, [])
    assert e.value.code == "bad_input" and tray.row(pid)["edits"] == "{}"


def test_a_number_that_a_person_typed_wrong_is_still_checked(tray):
    pid, = put(tray, NOVEMBER)
    tray.change(pid, {"reg_no": {"value": "T1234567890123"}}, [])
    assert "reg_wrong" in codes(tray.record(tray.row(pid)))


def test_finished_means_that_everything_was_looked_at(tray):
    pid, = put(tray, NOVEMBER)
    tray.change(pid, {"reg_no": {"value": None}}, [])
    tray.change(pid, {"reg_no": {"value": "T1234567890123"}}, [])
    left = [x["key"] for x in tray.looks(tray.record(tray.row(pid)))]
    if left:
        with pytest.raises(AIError) as e:
            tray.finish(pid)
        assert e.value.code == "still_open" and e.value.params["n"] == len(left)
        tray.change(pid, {}, left)
    tray.finish(pid, 12)
    with pytest.raises(AIError) as e:
        tray.change(pid, {"total": {"value": 1}}, [])
    assert e.value.code == "paper_done"
    tray.reopen(pid)
    tray.change(pid, {"total": {"value": 175945}}, [])


def test_a_place_that_was_shown_once_is_found_again(tray):
    """A person points at the order number of a vendor who prints it without a word beside it. The next paper of this vendor needs nobody."""
    def paper(no, day):
        return sheet((700, 60, "請求書"), (1000, 100, no), (100, 160, "みなと台精工株式会社 御中"), (1000, 200, f"発行日：{day}"), (1000, 260, "ためし商事株式会社"), (1000, 300, f"登録番号：{REG}"), *table(("部品A", "10", "個", "1,000", "10,000")), (800, 1000, "10%対象"), (1000, 1000, "10,000"), (1150, 1000, "消費税"), (1300, 1000, "1,000"), (800, 1050, "合計"), (1300, 1050, "11,000"))
    ids = []
    for no, day in (("X-881/a", "2026/11/30"), ("X-902/a", "2026/12/20")):
        pid = tray.add("p.pdf", b"%PDF-")
        tray._keep(pid, [paper(no, day)], None)
        ids.append(pid)
        if len(ids) == 1:
            rec = tray.record(tray.row(pid))
            q = next(x for x in rec["pieces"] if x["text"] == no)
            tray.change(pid, {"number": {"value": no, "page": 0, "box": q["box"]}}, [])
            tray.change(pid, {}, [x["key"] for x in tray.looks(tray.record(tray.row(pid)))], account="消耗品費")
            tray.finish(pid)
    rec = tray.record(tray.row(ids[1]))
    assert value(rec, "number") == "X-902/a" and rec["fields"]["number"]["ok"]
    v, = tray.vendors()
    assert (v["name"], v["reg_no"], v["account"], v["papers"]) == ("ためし商事株式会社", REG, "消耗品費", 2)
    tray.forget(v["vkey"])
    assert not tray.vendors()


def test_the_same_company_in_other_writings():
    assert bare("㈱ためし商事") == bare("株式会社 ためし商事") and alike("ためし商事㈱", "ためし商事（株）") == 1
    assert alike("ためし商事株式会社", "はずれ工業株式会社") < .8


def test_a_paper_that_was_being_read_when_the_program_closed(tray):
    pid = tray.add(NOVEMBER, (FILES / NOVEMBER).read_bytes())
    tray._set(pid, state="reading")
    again = Tray(tray.folder, reader=NoReader)
    again.start()
    for _ in range(100):
        if again.row(pid)["state"] == "read":
            break
        time.sleep(.1)
    again.close()
    assert again.row(pid)["state"] == "read"


# ---------------------------------------------------------------- handing on
def test_excel_and_csv(tray):
    put(tray, NOVEMBER, "つきみデザイン_請求書.pdf")
    rows = tray._rows()
    book = openpyxl.load_workbook(io.BytesIO(export.to_excel(tray, rows)))
    assert book.sheetnames == ["一覧", "明細"]
    head = [c.value for c in book["一覧"][1]]
    first = dict(zip(head, [c.value for c in book["一覧"][2]]))
    assert first["発行元"] == "ひばり運輸株式会社" and first["合計"] == 175945 and first["10%消費税"] == 15995 and first["確認"] == "未"
    second = dict(zip(head, [c.value for c in book["一覧"][3]]))
    assert second["控除できる割合(%)"] == 70 and second["気づいたこと"] == "登録番号がない"
    raw = export.to_csv(*export.lines(tray, rows))
    assert raw.startswith(b"\xef\xbb\xbf") and "混載便" in raw.decode("utf-8-sig")


@pytest.mark.parametrize("text, safe", [("=HYPERLINK(1)", "'=HYPERLINK(1)"), ("+81", "+81"), ("-1200", "-1200"), ("@SUM(A1)", "'@SUM(A1)"), ("-cmd|' /C calc'!A0", "'-cmd|' /C calc'!A0"), ("普通", "普通"), (5, 5)])
def test_texts_of_strangers_never_become_formulas(text, safe):
    got = export.harmless(text)
    assert got == safe or text == "+81" and got == "'+81"


def test_the_folder_for_electronic_invoices(tray):
    ids = put(tray, NOVEMBER, NOVEMBER, DECEMBER)
    tray.change(ids[2], {"issuer": {"value": "../../ひばり:運輸*株式会社"}}, [])
    with zipfile.ZipFile(io.BytesIO(export.store(tray, tray._rows()))) as z:
        names = z.namelist()
        assert names[:3] == ["2026-11/20261130_ひばり運輸㈱_175945.pdf", "2026-11/20261130_ひばり運輸㈱_175945_2.pdf", "2026-12/20261218_ひばり運輸㈱_127930.pdf"]
        assert z.read(names[0]) == (FILES / NOVEMBER).read_bytes()
        index = openpyxl.load_workbook(io.BytesIO(z.read("索引簿.xlsx"))).active
        assert [c.value for c in index[2]][:6] == [1, "2026-11-30", 175945, "ひばり運輸株式会社", "請求書", names[0]]
        assert "スキャナ保存" in z.read("はじめにお読みください.txt").decode("utf-8-sig")
    assert not any(".." in n or n.startswith("/") for n in names)


# ---------------------------------------------------------------- the letter
def test_the_letter_names_only_what_the_vendor_has_to_correct(tray):
    pid, = put(tray, NOVEMBER)
    rec = tray.record(tray.row(pid))
    assert letter(rec, "みなと台精工株式会社") is None
    r = judged(invoice(base=10005, tax=1002, total=12000, rows=(("部品A", "1", "個", "10,005", "10,005"),)))
    m = letter(r, "みなと台精工株式会社")
    assert "1,002円" in m["body"] and "1,000円（1円未満切り捨ての場合）" in m["body"] and "12,000円" in m["body"] and "2026年11月30日付の請求書（番号：A-0042）" in m["body"]
    assert not m["phone_first"]


# ---------------------------------------------------------------- the web application
@pytest.fixture
def client(home, monkeypatch):
    monkeypatch.setattr(Tray, "load_samples", lambda self: self.meta("samples", "1"))
    with TestClient(create_app(autostart=False, reader=NoReader), base_url="http://127.0.0.1:8770") as c:
        yield c


def send(client, *names) -> list[int]:
    ids = [client.post("/api/papers", files={"file": (n, (FILES / n).read_bytes())}).json()["id"] for n in names]
    for _ in range(150):
        if all(p["state"] in ("read", "error") for p in client.get("/api/papers").json()["papers"]):
            break
        time.sleep(.1)
    return ids


def test_from_the_file_to_the_finished_paper(client):
    pid, = send(client, NOVEMBER)
    p = client.get(f"/api/papers/{pid}").json()
    assert p["total"] == 175945 and p["looks"] == 0 and p["todo"] == [] and p["letter"] is None and len(p["record"]["pages"]) == 1
    assert client.get(f"/api/papers/{pid}/page/0.jpg").headers["content-type"] == "image/jpeg"
    box = p["record"]["fields"]["total"]["box"]
    assert client.get(f"/api/papers/{pid}/crop/0", params=dict(zip(("x0", "y0", "x1", "y1"), box))).content[:2] == b"\xff\xd8"
    assert client.get(f"/api/papers/{pid}/file").content == (FILES / NOVEMBER).read_bytes()
    assert client.get("/api/export.csv").status_code == 409          # nothing is finished yet
    assert client.post("/api/done", json={"seconds": 6}).json() == {"done": [pid]}
    assert "ひばり運輸株式会社" in client.get("/api/export.csv").content.decode("utf-8-sig")
    assert client.put(f"/api/papers/{pid}", json={"values": {"total": {"value": 1}}}).status_code == 409
    assert client.get("/api/vendors").json()[0]["name"] == "ひばり運輸株式会社"


def test_warnings_are_never_finished_in_one_go(client):
    a, b = send(client, NOVEMBER, DECEMBER)
    assert client.post("/api/done", json={}).json() == {"done": [a]}          # the other one has a new bank account
    assert client.get(f"/api/papers/{b}").json()["letter"]["phone_first"]


def test_savings_are_minutes_of_typing_minus_the_real_time(client):
    pid, = send(client, NOVEMBER)
    def saved():
        return {r["feature"]: r for r in client.get("/core/savings").json()["rows"]}
    lines = client.get(f"/api/papers/{pid}").json()["items"]
    client.put(f"/api/papers/{pid}", json={"seconds": 30})
    client.post(f"/api/papers/{pid}/done", json={"seconds": 30})
    client.post(f"/api/papers/{pid}/done", json={"seconds": 30})          # a second click changes nothing
    row = saved()["paper_done"]
    assert row["count"] == 1 and row["total_minutes"] == pytest.approx(3 + .4 * lines - 1, abs=.06)          # 60 seconds were really spent
    client.delete(f"/api/papers/{pid}/done")
    assert saved() == {}


def test_unknown_papers_and_bad_input(client):
    for path in ("/api/papers/99", "/api/papers/99/page/0.jpg", "/api/papers/99/file"):
        assert client.get(path).json()["error"]["code"] == "paper_missing"
    pid, = send(client, NOVEMBER)
    assert client.get(f"/api/papers/{pid}/page/7.jpg").status_code == 404
    assert client.get(f"/api/papers/{pid}/crop/0?x0=0&y0=0&x1=-5000&y1=-5000").status_code == 400
    assert client.put(f"/api/papers/{pid}", json={"right": ["../x"]}).status_code == 400
    assert client.post("/api/papers", files={"file": ("x.html", b"<script>")}).json()["error"]["code"] == "doc_type"


def test_samples_can_be_removed_and_come_back(home):
    with TestClient(create_app(autostart=False, reader=NoReader), base_url="http://127.0.0.1:8770") as c:
        info = c.get("/api/papers").json()
        assert len(info["papers"]) >= 11 and info["own"] == ["みなと台精工株式会社"] and all(p["sample"] for p in info["papers"])
        c.delete("/api/samples")
        assert c.get("/api/papers").json()["papers"] == [] and c.get("/api/papers").json()["own"] == []


# ---------------------------------------------------------------- AI
def events(reply) -> dict:
    return [json.loads(x) for x in reply.text.splitlines()][-1]


@pytest.fixture
def unclear(client):
    """A paper on which the rules find no number: it stands under a word that they do not know."""
    tray = client.app.state.tray
    pid = tray.add("p.pdf", b"%PDF-")
    tray._set(pid, state="read")
    tray._keep(pid, [sheet((700, 60, "請求書"), (100, 100, "整理札：ナ-77-イ"), (100, 160, "みなと台精工株式会社 御中"), (1000, 200, "発行日：2026/11/30"), (1000, 260, "ためし商事株式会社"), (1000, 300, f"登録番号：{REG}"), *table(("部品A", "10", "個", "1,000", "10,000")), (800, 1000, "10%対象"), (1000, 1000, "10,000"), (1150, 1000, "消費税"), (1300, 1000, "1,000"), (800, 1050, "合計"), (1300, 1050, "11,000"))], None)
    return pid


def test_the_ai_can_only_point_at_letters_of_the_paper(client, model, unclear):
    client.app.state.core.runtime.start(model("qwen3.5-2b"))
    e = events(client.post(f"/api/papers/{unclear}/find", json={}))
    assert e["type"] == "result" and "number" in e["asked"]
    for k, v in e["found"].items():
        assert v["text"] in [q["text"] for q in client.get(f"/api/papers/{unclear}").json()["record"]["pieces"]], k
    assert value(client.get(f"/api/papers/{unclear}").json()["record"], "number") != "ナ-77-イ"          # nothing is filled in before a person says so


def test_what_the_ai_makes_up_is_dropped(client, model, unclear, monkeypatch):
    monkeypatch.setenv("FAKE_LLAMA", "wrong")
    client.app.state.core.runtime.start(model("qwen3.5-2b"))
    e = events(client.post(f"/api/papers/{unclear}/find", json={}))
    assert e["found"] == {} and e["dropped"] == len(e["asked"]) > 0


def test_the_account_comes_from_memory_before_the_ai_is_asked(client, model):
    a, b = send(client, NOVEMBER, DECEMBER)
    assert events(client.post(f"/api/papers/{a}/account", json={}))["type"] == "error"          # no model, and nothing remembered
    client.put(f"/api/papers/{a}", json={"account": "荷造運賃"})
    client.post(f"/api/papers/{a}/done", json={})
    assert events(client.post(f"/api/papers/{b}/account", json={})) == {"type": "result", "account": "荷造運賃", "by": "vendor"}
    client.app.state.core.runtime.start(model("qwen3.5-2b"))
    t, = send(client, "つきみデザイン_請求書.pdf")
    e = events(client.post(f"/api/papers/{t}/account", json={}))
    assert e["by"] == "ai" and e["account"] in ACCOUNTS


@pytest.mark.parametrize("mode, ok", [("", True), ("wrong", False)])
def test_the_polished_letter_is_compared_with_the_draft(client, model, monkeypatch, mode, ok):
    monkeypatch.setenv("FAKE_LLAMA", mode)
    client.app.state.core.runtime.start(model("qwen3.5-2b"))
    a, b = send(client, NOVEMBER, DECEMBER)
    draft = client.get(f"/api/papers/{b}").json()["letter"]["body"] + "\n合計は127,930円です。"
    e = events(client.post(f"/api/papers/{b}/mail", json={"draft": draft}))
    assert e["ok"] is ok and "平素より" in e["text"]
    if not ok:
        assert "99,999" in json.dumps(e["new_numbers"], ensure_ascii=False)


def test_spaces_between_figures_and_units_are_no_difference():
    draft = "2026年11月20日付の請求書です。消費税が1,998円、番号はT7000012050002です。"
    out = compare("2026 年 11 月 20 日付の請求書です。消費税が 1,998 円、番号は T7000012050002 です。", draft)
    assert out["ok"] and "1,998円" in out["text"]
    assert compare(draft.replace("1,998", "1,989"), draft)["missing"] == ["1,998円"] and not compare(draft.replace("20日", "21日"), draft)["ok"]


def test_nothing_leaves_the_pc(client, api, unclear):
    """Even with a commercial model set up: papers are confidential, and there is no other model here."""
    from ai_core import keys
    client.app.state.core.settings.update({"engine": "auto", "external_max": "internal", "confirm_external": False, "provider": "openai", "provider_url": api.url, "provider_model": "fake-1"})
    keys.save("openai", "sk-test-1234567890")
    for path in ("find", "account", "mail"):
        e = events(client.post(f"/api/papers/{unclear}/{path}", json={"confirmed": True, "draft": "ひばり運輸株式会社 175,945円"}))
        assert e["type"] == "error", (path, e)
    assert not api.requests


def test_other_programs_learn_only_counts(client):
    import asyncio
    send(client, NOVEMBER, DECEMBER)
    client.post("/api/done", json={})
    server = mcp_app.create(client.app.state.tray)
    out = ""
    for name in ("paper_status", "monthly_sums"):
        out += str(asyncio.run(server.call_tool(name, {})))
    assert "175945" in out and "ひばり" not in out and "0012841" not in out and "HB-" not in out
    assert client.post("/mcp/", json={}, headers={"host": "evil.example"}).status_code in (400, 403, 421)


# ---------------------------------------------------------------- texts, packing
def test_languages_have_the_same_keys_and_places():
    all_ = {lang: json.loads((LOCALES / f"{lang}.json").read_text("utf-8")) for lang in LANGS}
    assert all_["ja"].keys() == all_["zh"].keys() == all_["en"].keys()
    for k in all_["ja"]:
        assert len({tuple(sorted(re.findall(r"\{(\w+)\}", all_[lang][k]))) for lang in LANGS}) == 1, k
        assert all(all_[lang][k].strip() for lang in LANGS), k


def test_every_text_that_is_used_exists():
    have = i18n.bundle("ja", LOCALES)
    have = have.get("texts", have)
    src = (HERE.parent / "kamizero" / "static" / "app.js").read_text("utf-8")
    code = "".join((HERE.parent / "kamizero" / f).read_text("utf-8") for f in ("check.py", "tray.py", "fields.py"))
    used = set(re.findall(r'\bt\(\s*"([a-z_]+\.[\w.]+)"', src))
    used |= {f"finding.{c}" for c in export.NOTES} | {f"short.{c}" for c in export.NOTES} | {f"field.{k}" for k in ("issuer", "reg_no", "number", "date", "due", "recipient", "total", "name", "qty", "unit", "price", "amount", "rate", "bank.bank", "bank.branch", "bank.kind", "bank.number", "bank.holder")}
    used |= {f"why.{w}" for w in re.findall(r'why(?:\.append\(|\s*[+=]+\s*\[|"\]\s*=\s*\[)"(\w+)"', code)}
    assert not sorted(k for k in used if k not in have)
    assert set(export.NOTES) == set(re.findall(r'(?:say\(|"code": )"(\w+)"', code)) | {"tax_wrong", "line_rounding"}


def test_an_installed_copy_has_every_file():
    pats = tomllib.loads((HERE.parent / "pyproject.toml").read_text("utf-8"))["tool"]["setuptools"]["package-data"]["kamizero"]
    root = HERE.parent / "kamizero"
    packed = {f for p in pats for f in root.glob(p) if f.is_file()}
    assert {f for f in root.rglob("*") if f.is_file() and f.suffix not in (".py", ".pyc") and "reading" not in f.parts} == packed
    about = json.loads((SAMPLES / "samples.json").read_text("utf-8"))
    assert set(about["files"]) == {f.name for f in FILES.iterdir()}


def test_the_download_is_fixed_to_one_version(home, monkeypatch):
    monkeypatch.delenv("KAMIZERO_MODELS", raising=False)
    for f, i in zip(models.FILES, models.items()):
        assert re.fullmatch(r"[0-9a-f]{40}", f["revision"]) and re.fullmatch(r"[0-9a-f]{64}", f["sha256"]) and f["revision"] in i["url"] and i["url"].startswith("https://huggingface.co/PaddlePaddle/")


# ---------------------------------------------------------------- with the real reading models
def test_the_samples_show_what_they_were_made_for(home, reading):
    """Reads all 11 files. The numbers are the ones that scripts/make_samples.py printed on them."""
    t = Tray()
    t.start()
    for _ in range(1200):
        if all(r["state"] in ("read", "error") for r in t._rows()):
            break
        time.sleep(.2)
    t.close()
    got = {}
    for p in t.all():
        got.setdefault(p["name"], []).append((p["type"], p["issuer"], p["total"], p["looks"], [f["code"] for f in p["findings"]]))
    assert got[NOVEMBER] == [("請求書", "ひばり運輸株式会社", 175945, 0, ["twice"])]
    assert got[DECEMBER] == [("請求書", "ひばり運輸株式会社", 127930, 0, ["bank_changed"])]
    assert got["scan_002.jpg"][0][:3] == ("請求書", "有限会社あさぎり食品", 30680) and got["scan_002.jpg"][0][4] == ["line_rounding"]
    assert got["IMG_0412.jpg"][0][:3] == ("請求書", "かもめ電設株式会社", 274780)          # taken sideways
    assert got["fax_1203.png"][0][:3] == ("注文書", "つばめ産業株式会社", 317185)
    assert got["IMG_0420.jpg"][0][:3] == ("レシート", "喫茶とまりぎ", 7780)
    assert sorted(x[2] for x in got["スキャン_納品書まとめ.pdf"]) == [8140, 40282, 87241]
    assert got["scan_004.jpg"][0][4] == ["twice"] and got["つきみデザイン_請求書.pdf"][0][4] == ["reg_missing"]
    seal = next(x for x in t.looks(t.record(next(r for r in t._rows() if r["name"] == "scan_001.jpg"))) if x["key"] == "issuer")
    assert seal["value"] == "株式会社くるみ工具" and seal["why"] == ["under_seal"]
    flake = t.record(next(r for r in t._rows() if r["name"] == "scan_003.jpg"))
    assert flake["taxes"][0]["tax"]["value"] == 15600 and flake["taxes"][0]["tax"]["read"] == 15500 and flake["taxes"][0]["why"] == ["fixed"]


def test_a_picture_is_turned_and_read(reader):
    img = Image.open(FILES / "scan_002.jpg").convert("RGB")
    for angle in (90, 180, 270):
        p = page.read_picture(img.rotate(angle, expand=True), reader)
        assert "有限会社あさぎり食品" in "".join(x.text for x in p.lines).replace(" ", ""), angle


def test_a_picture_without_letters(reader):
    p = page.read_picture(Image.new("RGB", (800, 1000), "white"), reader)
    assert p.lines == []
    r = check.judge(fields.extract([p]), today=TODAY)
    assert r["type"]["value"] == "不明" and not r["type"]["ok"]


def test_only_letters_of_a_japanese_pc(reader):
    from kamizero.ocr import _japanese
    assert _japanese("録") and not _japanese("錄") and _japanese("¥")


def test_without_the_reading_models_pdfs_with_letters_are_read(home, monkeypatch):
    monkeypatch.setattr(models, "folder", lambda: home / "nowhere")
    t = Tray()
    t.start()
    for _ in range(150):
        if sum(r["state"] == "read" for r in t._rows()) == 3:
            break
        time.sleep(.1)
    time.sleep(.5)
    t.close()
    assert sorted(r["name"] for r in t._rows() if r["state"] == "read") == ["つきみデザイン_請求書.pdf", NOVEMBER, DECEMBER]
    assert {r["state"] for r in t._rows()} == {"read", "waiting"}


def test_the_reader_reports_to_nobody(reading, tmp_path):
    """Without the switch, onnxruntime makes a folder Microsoft/DeveloperTools with a device number and a queue of events."""
    env = {k: v for k, v in os.environ.items() if k != "ORT_DISABLE_TELEMETRY"} | {k: str(tmp_path) for k in ("HOME", "XDG_CACHE_HOME", "LOCALAPPDATA", "APPDATA", "USERPROFILE")}
    code = "import os; from kamizero import models; r = models.reader(); from PIL import Image; r.find(Image.new('RGB', (200, 200), 'white')); print(os.environ['ORT_DISABLE_TELEMETRY'])"
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120)
    assert out.stdout.strip().endswith("1"), out.stderr
    assert not [p for p in tmp_path.rglob("*") if "onnxruntime" in p.name.lower() or p.name == "deviceid"]
