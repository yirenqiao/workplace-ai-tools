"""Reading, calculating, finding, writing, checking. No model and no browser needed."""
import csv
import io
import json
import re
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from chartlantern import calc, find, page, read, samples, values, when, write
from chartlantern.check import Checker, base_unit
from chartlantern.words import LOCALES, words

TABLES = Path(__file__).parent / "tables"
LANGS = sorted(p.stem for p in LOCALES.glob("*.json"))


def cube(text, name="t.csv", lang="en", **change):
    raw = text if isinstance(text, bytes) else text.encode()
    w = words(lang)
    table = read.clean(read.sheets(name, raw)[0])
    return calc.Cube(table, calc.guess(table, w("calc.money"), name) | change, w("calc.count"), w("calc.count_unit"), w("calc.group"), w("calc.value"))


def book(rows, merge=(), money=""):
    import openpyxl
    b = openpyxl.Workbook()
    for r in rows:
        b.active.append(r)
    for m in merge:
        b.active.merge_cells(m)
    for c in b.active[money] if money else ():
        c.number_format = '"£"#,##0'
    out = io.BytesIO()
    b.save(out)
    return out.getvalue()


# three branches: Dunmere halves in 2024/25, Wexcliffe passes it, Ashcombe stays
SHOPS = "Year,Branch,Sales (£000),Orders\n" + "\n".join(f"{y}/{y - 1999},{s},{v},{n}" for y, row in {
    2022: ((400, 900), (300, 800), (200, 500)), 2023: ((410, 890), (310, 790), (230, 480)), 2024: ((405, 880), (150, 400), (290, 470)), 2025: ((420, 870), (140, 390), (350, 460))}.items() for s, (v, n) in zip(("Ashcombe", "Dunmere", "Wexcliffe"), row))
SHOPS_JA = "年度,店,売上（万円）,客数（人）\n" + "\n".join(f"{y}年度,{s},{v},{n}" for y, row in {
    2021: ((400, 900), (300, 800), (200, 500)), 2022: ((410, 890), (310, 790), (230, 480)), 2023: ((405, 880), (150, 400), (290, 470)), 2024: ((420, 870), (140, 390), (350, 460))}.items() for s, (v, n) in zip(("東店", "西店", "南店"), row))


# ---------------------------------------------------------------- periods and cells
@pytest.mark.parametrize("text, key", [
    ("Nov-26", "2026-11"), ("Nov 26", "2026-11"), ("Nov '26", "2026-11"), ("November 2026", "2026-11"), ("11/2026", "2026-11"), ("Q3 2026", "2026-Q3"), ("Q3 2025/26", "FY2025-Q3"), ("2025/26 Q3", "FY2025-Q3"), ("FY26 Q3", "FY2026-Q3"), ("2025/26", "FY2025"), ("2025-26", "FY2025"),
    ("FY2025/26", "FY2025"), ("25/26", "FY2025"), ("FY26", "FY2026"), ("H1 2025/26", "FY2025-H1"), ("w/c 14 Dec 2026", "W2026-12-14"), ("week commencing 14 December 2026", "W2026-12-14"), ("w/e 20/12/2026", "W2026-12-14"), ("14/12/2026", "2026-12-14"), ("14/12/26", "2026-12-14"),
    ("14-Dec-26", "2026-12-14"), ("Mon 14 December 2026", "2026-12-14"), ("December 14, 2026", "2026-12-14"), ("14 Dec", "D12-14"), ("2025/26 Jan", "2026-01"), ("Q1", "N1"), ("Dec", "M12"), ("year ended 31 March 2026", "FY2025"), ("2026 (provisional)", "2026"), ("Q1 (Apr-Jun)", "N1"),
    ("Apr-Jun 2025", "2025-Q2"), ("2025/26 Apr-Jun", "FY2025-Q1"), ("Y/E Mar-26", "FY2025"), ("Apr-Jul 2025", None), ("2025/12", "2025-12"), ("Ashcombe", None), ("12,000", None), ("1234", None), ("£2,026", None), ("3 people", None), (2024, "2024"),
    ("2024年4月", "2024-04"), ("令和6年度", "FY2024"), ("令和元年度", "FY2019"), ("H30年度", "FY2018"), ("2024/04", "2024-04"), ("2024-04-01", "2024-04-01"), ("2024年度第1四半期", "FY2024-Q1"), ("2023年度1月", "2024-01"), ("4月", "M04"), ("202404", "2024-04"), ("２０２４年度", "FY2024"), ("東京", None)])
def test_periods(text, key):
    assert when.period(text) == key


def test_periods_know_their_length():
    assert when.end("FY2024").isoformat() == "2025-04-01" and when.start("FY2024-Q4").isoformat() == "2025-01-01" and when.end("2024-12").isoformat() == "2025-01-01" and when.end("W2026-12-14").isoformat() == "2026-12-21"
    found = lambda text: [m[2] for m in when.mentions(text)]          # noqa: E731
    assert found("From 2023/24 to April 2025 and in the week commencing 14 December 2026") == ["FY2023", "2025-04", "W2026-12-14"]
    assert found("It may rise in May, by 2,026 or £2026") == ["M05"] and found("in the year to March 2026") == ["FY2025"] and found("2023年度から2024年4月、前年11月まで") == ["FY2023", "2024-04", "M11"]


@pytest.mark.parametrize("cells, heading, year, keys, said", [
    (["07/12/2026", "14/12/2026"], "Date", None, ["2026-12-07", "2026-12-14"], "date_day"), (["04/13/2026", "04/02/2026"], "Date", None, ["2026-04-13", "2026-04-02"], "date_month"),          # one 13th tells the order of all
    (["02/03/2026", "03/03/2026"], "Date", None, ["2026-03-02", "2026-03-03"], "date_day"), (["01/04/2026", "01/05/2026", "01/06/2026"], "Month", None, ["2026-04", "2026-05", "2026-06"], "date_day"),
    (["02/11/26", "09/11/26", "16/11/26", "23/11/26", "30/11/26"], "Date", None, ["W2026-11-02", "W2026-11-09", "W2026-11-16", "W2026-11-23", "W2026-11-30"], "date_day"),          # always a Monday: weeks
    (["14 Dec", "21 Dec", "4 Jan"], "Week commencing", "FY2025", ["W2025-12-14", "W2025-12-21", "W2026-01-04"], "date_year"), (["31/03/2024", "31/03/2025", "31/03/2026"], "Year end", None, ["FY2023", "FY2024", "FY2025"], "date_day"),
    (["3 Nov", "30 Dec"], "Date", None, ["2025-11-03", "2025-12-30"], "date_year"), (["31/12/2025", "31/03/2026", "30/06/2026"], "Quarter ending", None, ["2025-Q4", "2026-Q1", "2026-Q2"], "date_day")])
def test_a_column_of_dates_is_read_as_a_whole(cells, heading, year, keys, said):
    got = when.column(cells, heading, year, today=date(2026, 12, 14))
    assert got[0] == keys and list(got[1]) == [said]


@pytest.mark.parametrize("cell, number", [("£1,234.50", 1234.5), ("(£1,234)", -1234), ("£(1,234)", -1234), ("-£5", -5), ("£1.2m", 1200000), ("£350k", 350000), ("12.5%", 12.5), ("(3.2%)", -3.2), ("1,234*", 1234), ("nil", 0), ("1.2 million", 1200000), ("45 mins", 45), ("n/a", None), ("Ashcombe", None), ("▲500", -500), ("１，２３４円", 1234)])
def test_numbers_in_cells(cell, number):
    assert values.number(cell) == number


@pytest.mark.parametrize("words_, unit", [("£", "£"), ("£'000", "£000"), ("£ thousands", "£000"), ("£ million", "£m"), ("per cent", "%"), ("number", ""), ("thousand kWh", "thousand kWh"), ("mins", "minutes"), ("adults", None), ("31 March", None)])
def test_what_is_a_unit(words_, unit):
    assert values.unit_of(words_) == unit


def test_reading_keeps_the_place_of_every_cell():
    raw = book([["Visitors by site (made-up data)"], ["Unit: people", None, None, None], ["Site", "2022/23", "2023/24", "2024/25"], ["Ashcombe", "1,200", 1300, 1400], ["Dunmere", 800, 700, "n/a"], [], ["Wexcliffe", 500, 510, 530], ["Total", 2500, 2510, 1930], ["* Closed for repairs in July"]])
    table = read.clean(read.sheets("a.xlsx", raw)[0])
    assert [r for r, _ in table["rows"]] == [3, 4, 6] and table["unit"] == "people" and table["notes"] == ["* Closed for repairs in July"]
    assert table["totals"] == [{"label": "Total", "row": 8, "wrong": []}] and table["fixes"]["number"]["count"] == 1
    q = calc.Cube(table, calc.guess(table))
    x = find.val(0, [0, 0], {"0": [q.dims[0]["groups"].index("Ashcombe")]})
    assert q.measures[0]["name"] == "Visitors" and q.value(x) == 1200 and page.ranges(q, 0, q.cells_of(x)) == "B4"
    assert q.value(find.val(0, [2, 2])) == 1930 and page.ranges(q, 0, q.cells_of(find.val(0, [2, 2]))) == "D4, D7"          # "n/a" is no zero, the blank row stays counted


def test_wrong_total_is_told():
    table = read.clean(read.sheets("a.csv", b"Site,2023/24,2024/25\nNorth,10,20\nSouth,30,40\nTotal,40,99\n")[0])
    assert table["totals"][0]["wrong"] == [{"column": "2024/25", "written": 99, "added": 60}]


def test_totals_of_years_rounded_totals_and_averages():
    """A total under its own three months is right, "£1.2k" was rounded, and an average is no group."""
    raw = "Month,Gas,Water\n" + "".join(f"{m} {y},{100 + i},{10 + i}\n" + (f"Total {y},{303 if y == 2025 else 303},{33}\n" if i == 2 else "") for y in (2025, 2026) for i, m in enumerate(("April", "May", "June")))
    table = read.clean(read.sheets("a.csv", raw.encode())[0])
    assert [t["wrong"] for t in table["totals"]] == [[], []] and len(table["rows"]) == 6
    table = read.clean(read.sheets("a.csv", "Shop,Sales,Waste (%)\nA,£403,5\nB,£396,7\nC,£420,6\nAll shops,£1.2k,\nAverage,£406,6\n".encode())[0])
    assert [(t["label"], t["wrong"], t.get("result", False)) for t in table["totals"]] == [("All shops", [], False), ("Average", [], True)] and len(table["rows"]) == 3


def test_two_rows_of_headings():
    raw = book([["Branch", "2023/24", None, "2024/25", None], [None, "Sales", "Orders", "Sales", "Orders"], ["Ashcombe", 10, 1, 20, 2], ["Dunmere", 30, 3, 40, 4], ["Wexcliffe", 5, 1, 6, 1]], ["A1:A2", "B1:C1", "D1:E1"])
    q = cube(raw, "a.xlsx")
    assert [m["name"] for m in q.measures] == ["Sales", "Orders"] and q.times == ["FY2023", "FY2024"] and q.value(find.val(1, [1, 1])) == 7
    raw = book([["Item", "2025", None, "2026", None], [None, "Q1", "Q2", "Q1", "Q2"], ["Cask", None, None, None, None], ["Bitter", 10, 11, 12, 13], ["Mild", 5, 5, 4, 4], ["Cask total", 15, 16, 16, 17], ["Keg", None, None, None, None], ["Lager", 20, 25, 21, 26], ["Pale", 8, 8, 9, 9], ["Keg total", 28, 33, 30, 35], ["All beers", 43, 49, 46, 52]], ["A1:A2", "B1:C1", "D1:E1"])
    q = cube(raw, "a.xlsx")
    assert q.times[0] == "2025-Q1" and [d["name"] for d in q.dims] == ["Item", "Section"] and set(q.dims[1]["groups"]) == {"Cask", "Keg"} and q.value(find.val(0, [0, 0])) == 43


def test_income_and_spending_are_not_added_up():
    q = cube("Item,2022/23,2023/24,2024/25\nIncome,,,\nDonations,10,11,12\nGrants,20,21,9\nShops,5,6,8\nTotal income,35,38,29\nExpenditure,,,\nStaff,20,21,22\nRent,8,8,9\nTotal expenditure,28,29,31\nSurplus / (deficit),7,9,(2)\n")
    assert set(q.dims[0]["groups"]) == {"Donations", "Grants", "Shops"} and q.table["fixes"]["section"]["examples"] == ["Income"] and q.value(find.val(0, [2, 2])) == 29


def test_months_down_the_side_and_years_across():
    q = cube("Month,2024/25,2025/26\nApr,10,20\nMay,11,21\nJun,12,22\nJan,13,23\n")
    assert q.times[0] == "2024-04" and "2026-01" in q.times and q.value(find.val(0, [q.times.index("2026-01")] * 2)) == 23


def test_years_down_the_side_and_months_across():
    q = cube("Monthly rainfall (mm) at Thornbeck, a town that does not exist\nYear,Jan,Feb,Mar,Apr,May,Jun,Jul,Aug,Sep,Oct,Nov,Dec,Annual\n" + "".join(f"{y}," + ",".join(str(50 + m) for m in range(12)) + ",666\n" for y in (2024, 2025)))
    assert q.n == 24 and q.times[0] == "2024-01" and q.value(find.val(0, [0, 11])) == 666 and q.measures[0] == {"name": "Rainfall", "unit": "mm", "agg": "sum", "count": False} and q.table["title"].startswith("Monthly rainfall at Thornbeck, a town")


def test_periods_with_a_name_but_no_date():
    q = cube("Attendance by year group (%)\nYear group,Autumn 2024,Spring 2025,Summer 2025,Autumn 2025,Spring 2026\nYear 7,95.1,94.2,93.8,95.0,94.9\nYear 8,94.0,93.5,92.9,93.8,88.1\nYear 9,92.8,92.0,91.1,90.2,90.0\n")
    s, judge = write.compose(q, words("en")), Checker(q, words("en"))
    assert q.grain == "step" and q.n == 5 and "Spring 2026" in json.dumps(s) and "T00" not in json.dumps(s)
    assert [n["status"] for n in judge.check("Attendance in Year 8 was 93.8% in Autumn 2025 and 88.1% in Spring 2026.")["numbers"]] == ["ok", "ok"]
    assert [n["status"] for n in judge.check("Attendance in Year 8 was 93.8% in Spring 2026.")["numbers"]] == ["period"]
    q = cube("Period,Branch,Sales\n" + "".join(f"P{p} 2025/26,{b},{100 + p * 3}\n" for p in range(1, 9) for b in ("Ashcombe", "Dunmere", "Wexcliffe")))
    assert q.grain == "step" and q.times[7] == "T007P8 2025/26" and all(n["status"] == "ok" for c in write.compose(q, words("en"))["chapters"] for x in c["steps"] for n in Checker(q, words("en")).check(x["text"], c["facts"], c["subject"], c["head"])["numbers"])


def test_old_windows_files_and_groups_as_columns():
    q = cube("Month,Ashcombe,Café,Wexcliffe,Total\nJan-26,£1,£2,£3,£6\nFeb-26,£4,£5,£6,£15\nMar-26,£7,£8,£9,£24\n".encode("cp1252"))
    assert q.config["layout"] == "groups" and q.dims[0]["groups"] == ["Wexcliffe", "Café", "Ashcombe"] and q.value(find.val(0, [1, 1])) == 15 and q.measures[0]["unit"] == "£"
    q = cube("年月,東店,西店,南店\n2024年1月,1,2,3\n2024年2月,4,5,6\n2024年3月,7,8,9\n".encode("cp932"), lang="ja")
    assert q.config["layout"] == "groups" and q.dims[0]["groups"] == ["南店", "西店", "東店"] and q.value(find.val(0, [1, 1])) == 15


def test_pounds_come_from_the_format_of_the_cells():
    q = cube(book([["Month", "Branch", "Takings"], *[[f"{m} 2026", b, 100 + i] for i, m in enumerate(("Jan", "Feb", "Mar")) for b in ("Ashcombe", "Dunmere")]], money="C"), "a.xlsx")
    assert q.measures[0]["unit"] == "£" and cube("Month,Branch,Sales\nJan 2026,A,5\nFeb 2026,A,6\nMar 2026,B,7\n").measures[0]["unit"] == ""          # nothing says that it is money


def test_unfinished_month_is_left_out():
    rows = [f"{d:02d}/{m:02d}/2026,Ashcombe,{10 + d}" for m in range(1, 7) for d in range(1, 29 if m < 6 else 9)]
    q = cube("Date,Branch,Orders\n" + "\n".join(rows))
    assert q.times[-1] == "2026-05" and q.notes[0]["code"] == "partial" and q.notes[0]["until"] == "2026-06-08"


def test_a_total_in_disguise_does_not_count():
    q = cube("Year,Area,Calls\n" + "\n".join(f"{y},{g},{v}" for y in range(2018, 2024) for g, v in (("North", 10 + y % 7), ("South", 20), ("East", 5), ("County", 35 + y % 7))))
    assert "County" not in q.dims[0]["groups"] and q.notes[0] == {"code": "whole", "group": "County"}


def test_missing_month_is_a_gap():
    q = cube("Month,Orders\nJan-26,1\nFeb-26,2\nApr-26,4\nMay-26,5\n")
    assert q.times == ["2026-01", "2026-02", "2026-03", "2026-04", "2026-05"] and q.line(0)[2] is None


@pytest.mark.parametrize("name, unit, agg", [("Sales", "£", "sum"), ("Late rate", "%", "mean"), ("Unit price", "£", "mean"), ("crates", "", "sum"), ("Members", "", "last"), ("Rainfall", "mm", "sum"), ("Average call time", "minutes", "mean"), ("Days to complete", "days", "mean"), ("Business rates", "£", "sum"), ("売上", "円", "sum"), ("不良率", "%", "mean"), ("人口", "人", "last")])
def test_how_numbers_are_combined(name, unit, agg):
    assert calc._agg(name, unit) == agg


@pytest.mark.parametrize("title, name", [("Brackenmoor Trading Ltd: Monthly sales by branch, 2023/24 to 2025/26", "Sales"), ("Number of loans by type of item", "Loans"), ("Cost of repairs per estate (£)", "Cost of repairs"), ("店舗別 来客数の推移", "来客数")])
def test_the_title_names_the_numbers(title, name):
    assert calc._title_measure({"title": title}) == name


@pytest.mark.parametrize("name, raw, code", [("a.docx", b"x", "table_type"), ("a.xlsx", b"PK\x03\x04broken", "doc_broken"), ("a.csv", b"", "table_empty"), ("a.csv", b"only one line", "table_empty")])
def test_files_that_are_no_table(name, raw, code):
    with pytest.raises(Exception) as e:
        read.sheets(name, raw)
    assert e.value.code == code


# ---------------------------------------------------------------- calculating and writing
def test_expressions():
    q = cube(SHOPS)
    g = q.dims[0]["groups"].index
    v = lambda t, *s: find.val(0, t, {"0": [g(x) for x in s]} if s else {})          # noqa: E731
    assert q.value(v([0, 0])) == 900 and q.value(find.two("pct", v([3, 3]), v([0, 0]))) == pytest.approx(10 / 900 * 100)
    assert q.value(find.two("share", v([3, 3], "Wexcliffe"), v([3, 3]))) == pytest.approx(350 / 910 * 100) and q.value(find.per(0, [0, 3], {"0": [g("Ashcombe")]})) == pytest.approx(1635 / 4)
    assert q.value({"op": "rank", "m": 0, "dim": 0, "t": [3, 3], "d": {"0": [g("Wexcliffe")]}}) == 2
    assert q.value({"op": "streak", "m": 0, "t": [0, 3], "d": {"0": [g("Wexcliffe")]}}) == 3 and q.value({"op": "n", "of": "groups", "m": 0, "dim": 0}) == 3
    assert q.value(find.two("pct", v([3, 3]), {"op": "val", "m": 0, "t": [9, 9], "d": {}})) is None


@pytest.mark.parametrize("v, unit, text", [(1234567, "£", "£1.23m"), (845, "£000", "£845,000"), (1204.3, "£000", "£1.2m"), (123.45, "£m", "£123.5m"), (12.5, "£", "£12.50"), (12345.6, "£", "£12,346"), (-1234, "£", "−£1,234"), (9123456, "people", "9.12 million people"), (812.4, "thousand kWh", "812,400 kWh"), (1, "days", "1 day"), (71.23, "%", "71.2%")])
def test_numbers_as_in_britain(v, unit, text):
    assert words("en").number(v, "level", unit) == text


def test_story_of_the_shops():
    s = write.compose(cube(SHOPS), words("en"))
    heads = " ".join(c["head"] for c in s["chapters"] if c["on"])
    assert "Only Dunmere saw sales fall" in heads and "Wexcliffe overtook Dunmere in 2024/25" in heads
    assert all(2 <= len(c["steps"]) <= 4 for c in s["chapters"])
    text = json.dumps(s, ensure_ascii=False)
    assert not re.search(r"\{\w+\}|[\u3040-\u30ff\u4e00-\u9fff]|  | [.,]|\ba total total", text), text
    heads = " ".join(c["head"] for c in write.compose(cube(SHOPS_JA, lang="ja"), words("ja"))["chapters"] if c["on"])
    assert "西店だけが、減っていた" in heads and "南店が、2023年度に西店を上回った" in heads


def test_a_table_that_says_fy2026_gets_an_article_that_says_fy2026():
    s = write.compose(cube(re.sub(r"20\d\d/(\d\d)", r"FY20\1", SHOPS)), words("en"))
    assert "FY2026" in s["lead"] and "2026/27" not in json.dumps(s)


def test_quarters_that_are_called_by_their_months():
    names = ("Apr-Jun 2024", "Jul-Sep 2024", "Oct-Dec 2024", "Jan-Mar 2025", "Apr-Jun 2025", "Jul-Sep 2025", "Oct-Dec 2025", "Jan-Mar 2026")
    q = cube("Quarter,Branch,Orders\n" + "\n".join(f"{t},{b},{100 + i * 9 - (60 if b == 'Dunmere' and i > 4 else 0)}" for i, t in enumerate(names) for b in ("Ashcombe", "Dunmere", "Wexcliffe")))
    s, judge = write.compose(q, words("en")), Checker(q, words("en"))
    assert "July–September 2025" in json.dumps(s, ensure_ascii=False) and "Q3" not in json.dumps(s)
    assert [n["status"] for n in judge.check("From July to September 2025 Dunmere had 85 orders, against 136 at Ashcombe.")["numbers"]] == ["ok", "period"]
    assert all(n["status"] == "ok" for c in s["chapters"] for x in c["steps"] for n in judge.check(x["text"], c["facts"], c["subject"], c["head"])["numbers"])


def test_a_record_at_the_end():
    q = cube("Year,Loans\n" + "\n".join(f"{2015 + i}/{16 + i},{100 + i * 9 + i % 2 * 3}" for i in range(10)))
    assert "a peak since records in this table began" in json.dumps(write.compose(q, words("en")))


# ---------------------------------------------------------------- checking a sentence
RIGHT = """Dunmere's sales came to £140,000 in 2025/26.
Sales at Dunmere more than halved in 2024/25, from £310,000 to £150,000.
Dunmere took just £140,000 in 2025/26, against £420,000 at Ashcombe.
In 2025/26 Wexcliffe sold £350,000 worth, up from £290,000 the year before.
Wexcliffe is up 75% on 2022/23.
Wexcliffe grew by three quarters between 2022/23 and 2025/26.
Total sales stood at £910k in 2025/26.
The three branches together sold £910,000 in 2025/26.
Nearly half of all sales in 2025/26 came from Ashcombe.
About four in ten pounds came from Wexcliffe in 2025/26.
Wexcliffe sold no less than £350,000 worth in 2025/26.
Wexcliffe's share rose from 22% in 2022/23 to 38% in 2025/26.
Wexcliffe's share of sales rose by 16 percentage points between 2022/23 and 2025/26.
Dunmere sold £160,000 less in 2024/25 than in 2023/24.
Wexcliffe overtook Dunmere in 2024/25, with £290,000 against £150,000.
Orders at Dunmere fell from 800 in 2022/23 to 390 in 2025/26, a drop of 51%.
Over the four years Ashcombe sold £1.64m.
Ashcombe averaged £409,000 a year.
In 2023/24 and 2024/25 respectively, Dunmere sold £310,000 and £150,000.
Ashcombe, Dunmere and Wexcliffe sold £420,000, £140,000 and £350,000 respectively in 2025/26.
Year on year, Wexcliffe's sales rose 21% in 2025/26.
Sales went up by more than 7% in 2025/26.
Since 2022/23 Wexcliffe's sales have grown by 75%.
Ashcombe had the highest sales in 2025/26, at £420,000.
Dunmere was the smallest branch in 2025/26, with £140,000.
Excluding Dunmere, sales were £770,000 in 2025/26.
Compared with Dunmere, Ashcombe sold three times as much in 2025/26.
Average sales per branch were £303,000 in 2025/26.
Sales per order at Ashcombe were £483 in 2025/26.
Sales have risen in 2025/26 to £910,000, an increase of £65,000 on 2024/25.
Both Ashcombe (£420,000) and Wexcliffe (£350,000) beat Dunmere (£140,000) in 2025/26.
Wexcliffe has grown for three years in a row and was the second largest in 2025/26."""
WRONG = """value|Dunmere's sales came to £165,000 in 2025/26.
period|Dunmere's sales came to £150,000 in 2025/26.
subject|Dunmere's sales came to £420,000 in 2025/26.
unit|Dunmere's sales came to £14,000 in 2025/26.
direction|Wexcliffe's sales fell by 21% in 2025/26.
direction|Dunmere rose by more than 50% in 2024/25.
unit|Wexcliffe's share of sales rose by 16% between 2022/23 and 2025/26.
subject|Dunmere sales totalled £910,000 in 2025/26.
subject|Wexcliffe overtook Dunmere in 2024/25, with £150,000 against £290,000.
value|Total sales stood at £980k in 2025/26.
subject|Nearly half of all sales in 2025/26 came from Dunmere.
period|Dunmere sells three times as much as Ashcombe in 2025/26.
unsure|Ashcombe averaged £460,000 a year.
top|Dunmere had the highest sales in 2025/26.
top|Dunmere's highest year was 2025/26.
top|Ashcombe was the smallest branch in 2025/26.
unsure|The town has 12,000 people.
unsure|The old mill sold £140,000 worth in 2025/26.
unsure|In 2025/26 one customer alone spent £52,000."""


@pytest.fixture(scope="module")
def shops():
    return Checker(cube(SHOPS), words("en"))


@pytest.mark.parametrize("row", [*(f"ok|{x}" for x in RIGHT.split("\n")), *WRONG.split("\n")])
def test_sentences(shops, row):
    status, text = row.split("|", 1)
    got = [n["status"] for n in shops.check(text)["numbers"] if n["status"] != "skip"]
    assert got and next((s for s in got if s != "ok"), "ok") == status, shops.check(text)["numbers"]


@pytest.mark.parametrize("text, status", [
    ("2024年度の西店の売上は140万円だった。", "ok"), ("2024年度の西店の売上は155万円だった。", "value"), ("2024年度の西店の売上は150万円だった。", "period"), ("2024年度の東店の売上は140万円だった。", "subject"), ("2023年度の西店の売上は140万円だった。", "period"),
    ("西店の売上は、2023年度に前の年度より51.6%減った。", "ok"), ("西店の売上は、2023年度に前の年度より51.6%増えた。", "direction"), ("2024年度の西店の売上は14万円だった。", "unit"), ("西店の売上は、2023年度に前の年度より51.6ポイント減った。", "unit"),
    ("2024年度の売上は、3店合わせて910万円。", "ok"), ("2024年度、南店は全体の約4割を占める。", "ok"), ("2024年度、東店は全体の約7割を占める。", "value"), ("南店の売上は2021年度から2024年度に1.8倍になった。", "ok"),
    ("2024年度の売上は、東店が420万円、西店が350万円だった。", "subject"), ("南店は3年連続で増えた。", "ok"), ("２０２４年度の西店の売上は１４０万円だった。", "ok"), ("2024年度の西店の客数は390人。", "ok"), ("2024年度の西店の客数は1,390人。", "value"),
    ("2024年度の売上は、東店が西店の3倍だった。", "ok"), ("2024年度の売上は、西店が東店の3倍だった。", "value"), ("2024年度、西店の売上は、東店の売上の約3倍にあたる。", "value"), ("2024年度の売上は南店が2位だった。", "ok"), ("2024年度の売上は西店が2位だった。", "subject"), ("この町には1万2,000人が住む。", "value")])
def test_japanese_sentences(text, status):
    judge = Checker(cube(SHOPS_JA, lang="ja"), words("ja"))
    got = [n["status"] for n in judge.check(text)["numbers"] if n["status"] != "skip"]
    assert next((s for s in got if s != "ok"), "ok" if got else "nothing") == status, judge.check(text)["numbers"]


def sample(name, lang="en"):
    file, raw = samples.table(name)
    q, w = cube(raw, file, lang), words(lang)
    return q, write.compose(q, w), Checker(q, w)


def test_the_season_is_not_turned_round():
    for lang, right, wrong in (("en", "Visitors in August were 1.6 times as many as in January.", "Visitors in January were 1.6 times as many as in August."), ("ja", "8月のVisitorsは、1月のVisitorsの約1.6倍にあたる。", "1月のVisitorsは、8月のVisitorsの約1.6倍にあたる。")):
        _q, story, judge = sample("visitors", lang)
        c = next(c for c in story["chapters"] if c["kind"] == "season")
        status = lambda text: [n["status"] for n in judge.check(text, c["facts"], c["subject"], c["head"])["numbers"]]          # noqa: B023, E731
        assert status(right) == ["ok"] and status(wrong) != ["ok"], lang


def test_people_shorten_names():
    _q, _s, judge = sample("visitors")
    status = lambda text: [n["status"] for n in judge.check(text)["numbers"]]          # noqa: E731
    assert status("In June 2025 the aquarium had 9,123 visitors, 49% fewer than a year earlier.") == ["ok", "ok"] and status("In June 2025 the market had 9,123 visitors.") == ["subject"]
    assert status("The market welcomed 133,149 people in 2025/26, and about 595,000 came to all five attractions.")[:2] == ["ok", "ok"]


def test_a_number_of_the_total_is_not_given_to_one_place():
    """Two sentences that the real model wrote: the number is right, but it belongs to all five attractions."""
    _q, s, judge = sample("visitors")
    chapter = lambda kind: next(c for c in s["chapters"] if c["kind"] == kind)          # noqa: E731
    status = lambda c, text: [n["status"] for n in judge.check(text, c["facts"], c["subject"], c["head"])["numbers"]]          # noqa: E731
    assert status(chapter("driver"), "Total visitors at Wexcliffe Aquarium dropped by 39,994 between 2023/24 and 2025/26.") == ["subject"]
    assert status(chapter("apart"), "Visitors at the market fell by 6.3% from 2023/24 to 2025/26.") != ["ok"]
    assert status(chapter("overall"), "Visitors came to 595,413 in 2025/26, 6.3% lower than in 2023/24.") == ["ok", "ok"] and status(chapter("overall"), "Visitors came to 595,413 in 2025/26, 6.3% lower than the previous year.") == ["ok", "value"]
    assert status(chapter("driver"), "Total visitors dropped by 39,994 between 2023/24 and 2025/26.") == ["ok"]


def test_the_right_number_is_offered(shops):
    n = shops.check("Ashcombe's sales came to £140,000 in 2025/26.")["numbers"][0]
    assert n["whose"] == "Dunmere" and n["right"] == "£420,000" and n["text"] == "£140,000"


@pytest.mark.parametrize("text, cause", [("Sales rose because of the weather.", True), ("Dunmere fell due to roadworks.", True), ("The rise is down to the new catalogue.", True), ("Thanks to the new round, Wexcliffe grew.", True), ("Customers left once the car park closed, hence the slump.", True), ("The new website pushed up orders.", True),
                                         ("Dunmere was down to £140,000 in 2025/26.", False), ("Dunmere fell while Wexcliffe rose.", False), ("Sales have been falling since 2023/24.", False), ("Dunmere fell behind Wexcliffe.", False), ("The growth was driven by Wexcliffe.", False), ("This does not prove that one causes the other.", False)])
def test_causes_are_marked(shops, text, cause):
    assert bool(shops.check(text)["causes"]) == cause
    judge = Checker(cube(SHOPS_JA, lang="ja"), words("ja"))
    assert judge.check("西店の売上は、近くにできた大型店の影響で減った。")["causes"] and not judge.check("西店の売上は減った。")["causes"]


def test_units():
    assert base_unit("£000") == ("£", 1000) and base_unit("tonnes") == ("kg", 1000) and base_unit("hours") == ("minute", 60) and base_unit("p") == ("£", .01)
    assert base_unit("千円") == ("yen", 1000) and base_unit("トン") == ("kg", 1000) and base_unit("百万円") == ("yen", 1e6)


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("name", samples.NAMES)
def test_samples_in_every_language(name, lang):
    """The program must find the calculation of every number that it wrote itself."""
    from chartlantern.desk import Desk
    _q, s, judge = sample(name, lang)
    count = 0
    for key, (text, facts, subject, heading) in Desk.texts(s).items():
        assert "{" not in text and "story." not in text and (lang != "en" or not re.search(r"[\u3040-\u30ff\u4e00-\u9fff]|  ", text)), text
        for n in judge.check(text, facts, subject, heading)["numbers"]:
            assert n["status"] == "ok", (key, text, n)
            count += 1
    assert count >= 5 and sum(c["on"] for c in s["chapters"]) >= 2


def test_measured_tables_do_not_get_worse():
    """The tables in tests/tables were made by generative AIs that had not seen the program. en-b and b are only a guard here: they were measured once before."""
    import subprocess
    import sys
    for part, told, open_, alarm in (("en-a", 36, 24, 2), ("en-b", 29, 28, 0), ("en-c", 32, 19, 9), ("a", 31, 0, 0), ("b", 32, 0, 0)):
        out = subprocess.run([sys.executable, str(Path(__file__).parents[1] / "scripts/quality.py"), part], capture_output=True, text=True, encoding="utf-8", check=True, env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"}).stdout
        number = lambda pattern: int(re.search(pattern, out)[1])          # noqa: B023, E731
        assert number(r"must be told: (\d+)") >= told and number(r'wrong numbers: .*?(\d+) passed') == 0, out
        assert number(r'right numbers: .*?(\d+) "could') <= open_ and number(r"(\d+) called wrong by mistake") <= alarm and re.search(r"calculation: (\d+) of \1\n", out), out


# ---------------------------------------------------------------- languages
def test_every_language_has_the_same_keys():
    texts = {f.stem: json.loads(f.read_text("utf-8")) for f in LOCALES.glob("*.json")}
    assert {"ja", "zh", "en"} <= set(texts)
    for lang, t in texts.items():
        assert set(t) - {"time.span.year"} == set(texts["ja"]) - {"time.span.year"}, (lang, set(t) ^ set(texts["ja"]))
        for k, v in t.items():
            if not k.startswith("check."):
                assert set(re.findall(r"\{(\w+)\}", v)) <= set(re.findall(r"\{(\w+)\}", texts["ja"][k])) | {"mon", "mmm", "yy", "y", "m", "d", "next", "first", "b", "th", "what", "who", "whose", "whos", "t", "A", "B", "on_t", "on_A", "on_B", "on_hi", "on_lo", "on_base", "on_next", "on_first", "on_last", "each", "base", "more", "noun", "change", "then", "total", "dims", "one", "names", "v", "a", "n"}, (lang, k)
            else:
                re.compile(v)


def test_no_text_is_written_into_the_screens():
    here = LOCALES.parent
    for f in (here / "static/app.js", here / "article/story.js", here / "page.py"):
        code = re.sub(r"//[^\n]*|/\*.*?\*/|\"\"\".*?\"\"\"|(?<=\s)#[^\n]*", "", f.read_text("utf-8"), flags=re.S)
        assert not [x for x in re.findall(r"[\u3041-\u30fa\u4e00-\u9fff]+", code) if x not in ("月", "百", "万", "千", "億")], f.name
    keys = set(json.loads((LOCALES / "ja.json").read_text("utf-8")))
    used = set(re.findall(r"""\bt\("([a-z_.]+[a-z_])"[,)]""", (here / "static/app.js").read_text("utf-8")))
    core = set(json.loads((Path(calc.__file__).parents[3] / "packages/ai-core/ai_core/locales/ja.json").read_text("utf-8"))) if (Path(calc.__file__).parents[3] / "packages").exists() else set()
    assert not core or used <= keys | core, used - keys - core
    page_keys = set(re.findall(r"""say\("(page\.[a-z_.]+[a-z_])"[,)]""", (here / "article/story.js").read_text("utf-8")))
    assert page_keys <= keys, page_keys - keys


# ---------------------------------------------------------------- the server
@pytest.fixture
def client(home):
    from chartlantern.app import create_app
    with TestClient(create_app(autostart=False), base_url="http://127.0.0.1:8778") as c:
        yield c


def start(client, name="visitors", lang="en"):
    sid = client.post(f"/api/samples/{name}").json()["id"]
    return client.post("/api/stories", json={"source": sid, "lang": lang}).json()["id"]


def test_from_file_to_article(client):
    r = client.post("/api/sources", files={"file": ("Branch sales.csv", SHOPS.encode("cp1252"), "text/csv")}).json()
    look = client.post(f"/api/sources/{r['id']}/look", json={}).json()
    assert look["times"]["n"] == 4 and look["times"]["first"] == "2022/23" and look["measures"][0] == {"name": "Sales", "unit": "£000", "agg": "sum", "count": False} and look["source"]["level"] in ("internal", "confidential")
    story = client.post("/api/stories", json={"source": r["id"], "sheet": 0, "config": look["config"] | {"main": 1}}).json()["id"]
    view = client.get(f"/api/stories/{story}").json()
    assert "Orders" in view["blocks"]["title"]["text"] and view["bad"] == 0 and view["numbers"] > 10 and view["lang"] == "en"
    html = client.get(f"/api/stories/{story}/export")
    assert html.status_code == 200 and html.text.startswith("<!DOCTYPE html>") and "Branch sales.csv" in html.text and '<html lang="en">' in html.text
    assert "http" not in re.sub(r"https://d3js\.org|http://www\.w3\.org/\S+|http-equiv", "", html.text), "the file must not load anything"
    assert "default-src 'none'" in html.text and "Made-up data" not in html.text.split("<main")[1].split("</header>")[0]          # a file of the user is not marked as fictional
    assert not re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", re.sub(r"<script>.*?</script>", "", html.text, flags=re.S)) and re.search(r"<time>\d{1,2} [A-Z][a-z]+ 20\d\d</time>", html.text)


@pytest.mark.parametrize("lang, sentence, whose, page_word", [("ja", "2024年6月のHarbour MarketのVisitorsは17,861だった。", "は「Wexcliffe Aquarium」の数字です", "このデータだけでは分からないこと"), ("zh", "2024年6月Harbour Market的Visitors为17,861。", "Wexcliffe Aquarium", "仅凭这些数据无法知道的事")])
def test_the_article_in_japanese_and_chinese(client, lang, sentence, whose, page_word):
    """The sample tables are English in every language; the article around them is not."""
    story = start(client, lang=lang)
    got = client.put(f"/api/stories/{story}/text", json={"key": "lead", "text": sentence, "lang": lang}).json()["view"]
    assert got["blocks"]["lead"]["bad"][0]["status"] == "subject" and whose in got["blocks"]["lead"]["bad"][0]["why"]
    client.post(f"/api/stories/{story}/again?lang={lang}")
    html = client.get(f"/api/stories/{story}/export").text
    assert f'<html lang="{lang}">' in html and page_word in html and "Wexcliffe Aquarium" in html


def test_a_wrong_number_stops_the_export(client):
    story = start(client)
    view = client.get(f"/api/stories/{story}").json()
    c = next(c["id"] for c in view["chapters"] if c["kind"] == "break")
    key, text = f"{c}.0", "In June 2024, Harbour Market had 17,861 visitors."
    got = client.put(f"/api/stories/{story}/text", json={"key": key, "text": text}).json()
    issue = got["view"]["blocks"][key]["bad"][0]
    assert issue["status"] == "subject" and 'belongs to "Wexcliffe Aquarium"' in issue["why"] and issue["right"] == "7,814 visitors" and got["view"]["bad"] == 1
    r = client.get(f"/api/stories/{story}/export")
    assert r.status_code == 409 and r.json()["error"]["code"] == "numbers_left"
    fixed = text[:issue["a"]] + issue["right"] + text[issue["b"]:]
    assert client.put(f"/api/stories/{story}/text", json={"key": key, "text": fixed}).json()["view"]["bad"] == 0
    assert fixed in re.sub(r"<[^>]+>", "", client.get(f"/api/stories/{story}/export").text)
    got = client.put(f"/api/stories/{story}/text", json={"key": key, "text": "In June 2024, Harbour Market had the highest visitors."}).json()["view"]["blocks"][key]["bad"][0]
    assert got["status"] == "top" and "in the table it is Wexcliffe Aquarium" in got["why"]          # a claim without a number


RIGHT_NUMBER_WRONG_WORDS = """\
ok|Road stone fell from 185,500 tonnes in 2017/18 to 153,700 tonnes in 2025/26.
direction|Road stone rose from 185,500 tonnes in 2017/18 to 153,700 tonnes in 2025/26.
direction|Road stone climbed to 37% of all tonnage in 2025/26.
ok|By 2025/26, the share of Road stone in tonnes sold had fallen to 37.0%.
unsure|Tonnes sold were 4.9% rosier in 2025/26 than in 2024/25.
period|Road stone was 37% higher in 2025/26 than in 2024/25.
unsure|Tonnes sold were 1.0% lower in 2025/26 than in 2015/16.
period|Road stone averaged 153,700 tonnes a year from 2017/18 to 2025/26.
value|Road stone came to just over 149,000 tonnes in 2025/26."""


@pytest.mark.parametrize("line", RIGHT_NUMBER_WRONG_WORDS.splitlines())
def test_a_right_number_with_the_wrong_words(line):
    """The number is in the table, but the sentence around it says something else: the other direction, a year that is missing, an average."""
    want, text = line.split("|")
    folder = Path(__file__).parent / "tables/en-b"
    table = read.clean(read.sheets("06.xlsx", (folder / "06.xlsx").read_bytes())[0])
    judge = Checker(calc.Cube(table, calc.guess(table, "", "06.xlsx"), "records", "records", "group", "value"), words("en"))
    got = judge.check(text)["numbers"]
    assert got[-1]["status"] == want, got


def test_what_could_not_be_checked_is_not_called_wrong(client):
    """"The pool" may well be the Aquarium, but only a person knows. The export asks, and the article says that nobody could check the number."""
    story = start(client)
    view = client.put(f"/api/stories/{story}/text", json={"key": "lead", "text": "The pool had 9,123 visitors in June 2025."}).json()["view"]
    n = view["blocks"]["lead"]["unsure"][0]
    assert view["bad"] == 0 and view["unsure"] == 1 and "could not be checked" in n["why"] and "It would fit Wexcliffe Aquarium." in n["why"]
    r = client.get(f"/api/stories/{story}/export")
    assert r.status_code == 409 and r.json()["error"]["code"] == "numbers_open"
    html = client.get(f"/api/stories/{story}/export?unsure=1").text
    assert re.search(r'<button type="button" class="n own" data-why="The program could not check this number against the table.">9,123 visitors</button>', html)
    assert "could not be checked" in client.get(f"/api/stories/{story}/numbers.csv").text
    view = client.post(f"/api/stories/{story}/own", json={"key": "lead", "number": n["text"], "note": "The pool is the aquarium: asked Aisha Khan"}).json()["view"]
    assert view["unsure"] == 0 and client.get(f"/api/stories/{story}/export").status_code == 200


def test_a_number_from_elsewhere_needs_a_source(client):
    story = start(client)
    client.put(f"/api/stories/{story}/text", json={"key": "lead", "text": "The aquarium opened 52 years ago."})
    assert client.get(f"/api/stories/{story}/export").status_code == 409
    number = client.get(f"/api/stories/{story}").json()["blocks"]["lead"]["unsure"][0]["text"]
    assert client.post(f"/api/stories/{story}/own", json={"key": "lead", "number": number, "note": " "}).status_code == 400
    view = client.post(f"/api/stories/{story}/own", json={"key": "lead", "number": number, "note": "Asked the town archive"}).json()["view"]
    assert view["bad"] == 0 and view["own"] == 1
    html = client.get(f"/api/stories/{story}/export").text
    assert 'data-note="Asked the town archive"' in html


def test_chapters_can_be_moved_and_left_out(client):
    story = start(client)
    view = client.get(f"/api/stories/{story}").json()
    ids = [c["id"] for c in view["chapters"] if c["on"]]
    client.put(f"/api/stories/{story}", json={"order": ids[::-1], "on": {ids[0]: False}, "author": "Research team", "no_rows": True})
    html = client.get(f"/api/stories/{story}/export").text
    assert re.findall(r'<section class="chapter" id="(c\d+)"', html) == ids[:0:-1] and "Research team" in html
    data = json.loads(re.search(r'id="story">(.+?)</script>', html, re.S)[1])
    assert data["cells"] is None and all("where" in x or "a" in x or x["op"] in ("n", "rank", "streak", "r") for x in data["exprs"].values())
    assert client.put(f"/api/stories/{story}", json={"on": {i: False for i in ids}}).status_code == 409


def test_only_the_used_columns_travel(client):
    text = "Year,Branch,Sales,Comment by staff\n" + "\n".join(f"{y}/{y - 1999},{s},{100 + i * 7 + y % 5 * 9},secret note {y}{s}" for y in range(2019, 2025) for i, s in enumerate(("Ashcombe", "Dunmere", "Wexcliffe")))
    sid = client.post("/api/sources", files={"file": ("a.csv", text.encode(), "text/csv")}).json()["id"]
    story = client.post("/api/stories", json={"source": sid}).json()["id"]
    assert "secret note" not in client.get(f"/api/stories/{story}/export").text


def test_no_line_begins_with_a_punctuation_mark():
    from chartlantern.page import _text
    assert _text(["Visitors fell by ", {"text": "6.3%", "x": "a"}, ", from "]) == 'Visitors fell by <span class="keep"><button type="button" class="n" data-x="a">6.3%</button>,</span> from '
    assert _text(["The aquarium (", {"text": "9,123"}, ") fell"]) == 'The aquarium <span class="keep">(<button type="button" class="n">9,123</button>)</span> fell'
    assert _text(["来客数は", {"text": "6.3%", "x": "a"}, "、減りました。"]) == '来客数は<span class="keep"><button type="button" class="n" data-x="a">6.3%</button>、</span>減りました。'
    assert _text([{"text": "3", "note": "<b>heard</b>"}, " people"]).endswith("</button> people")


def test_text_of_the_file_is_never_code(client):
    evil = "</script><img src=x onerror=alert(1)>"
    text = "Year,Branch,Sales\n" + "\n".join(f"{y}/{y - 1999},{s},{v + y % 7 * 30}" for y in range(2019, 2025) for s, v in ((evil, 500), ("Dunmere", 200), ("Wexcliffe", 100)))
    sid = client.post("/api/sources", files={"file": ("a.csv", text.encode(), "text/csv")}).json()["id"]
    story = client.post("/api/stories", json={"source": sid}).json()["id"]
    html = client.get(f"/api/stories/{story}/export").text
    assert "<img" not in html and "&lt;/script&gt;" in html and html.count("</script>") == 3
    rows = list(csv.reader(io.StringIO(client.get(f"/api/stories/{story}/numbers.csv").text)))
    assert not any(c[:1] in "=+-@" and c[:1] and not re.fullmatch(r"-?[\d.e-]+", c) for r in rows for c in r)


def test_delete_takes_the_file_along(client):
    story = start(client)
    sid = client.get(f"/api/stories/{story}").json()["source"]["id"]
    client.delete(f"/api/stories/{story}")
    assert client.post(f"/api/sources/{sid}/look", json={}).status_code == 404 and client.get(f"/api/stories/{story}").status_code == 404


def test_savings_count_once(client):
    story = start(client)
    for _ in range(2):
        client.get(f"/api/stories/{story}/export")
    rows = {r["feature"]: r for r in client.get("/core/savings").json()["rows"]}
    assert rows["story"]["count"] == 1 and rows["number"]["count"] >= 10


# ---------------------------------------------------------------- AI
def events(r):
    return [json.loads(x) for x in r.text.splitlines()]


def test_without_a_model_the_article_stays(client):
    story = start(client)
    before = client.get(f"/api/stories/{story}").json()["blocks"]
    got = events(client.post(f"/api/stories/{story}/draft", json={}))
    assert got[-1]["type"] == "error" and got[-1]["code"] in ("engine_none", "no_model")
    assert client.get(f"/api/stories/{story}").json()["blocks"] == before


def answer(client, monkeypatch, make):
    """Puts sentences into the mouth of the model, and keeps what it was asked."""
    asked = []

    def text(messages, feature, **kwargs):
        asked.append(messages)
        lines = re.findall(r"^\[(\d+)\] (.+)$", messages[1]["content"], re.M)
        return json.dumps({"head": re.search(r"(?:HEADING: |【見出し】)(.+)", messages[1]["content"])[1], **{f"s{n}": make(int(n), x) for n, x in lines}}, ensure_ascii=False), {"model": "test"}
    monkeypatch.setattr(client.app.state.core.gateway, "text", text)
    return asked


def dropped(client, story):
    return " | ".join(d["why"] for d in client.get(f"/api/stories/{story}").json()["dropped"])


def test_ai_text_is_checked(client, monkeypatch):
    story = start(client)
    asked = answer(client, monkeypatch, lambda n, x: x.replace("totalled", "came to a total of") if n == 1 else x + " This was because tourists stayed away." if n == 2 else x + " The difference is 99,999 people.")
    got = events(client.post(f"/api/stories/{story}/draft", json={}))[-1]
    view = client.get(f"/api/stories/{story}").json()
    assert got["type"] == "result" and got["dropped"] >= 8 and view["bad"] == 0 and view["causes"] == 0 and view["by"] == "ai"
    assert '"99,999 people"' in dropped(client, story) and "because" in dropped(client, story)
    assert "came to a total of" in view["blocks"]["c1.0"]["text"]
    assert not re.search(r"[\u3040-\u9fff]", json.dumps(asked, ensure_ascii=False)) and "British English" in asked[0][0]["content"]          # English article, English prompt


@pytest.mark.parametrize("every, last", [(2, "result"), (1, "error")])
def test_an_answer_that_breaks_off_costs_one_chapter(client, monkeypatch, every, last):
    story, asked = start(client), answer(client, monkeypatch, lambda n, x: x.replace("totalled", "came to a total of"))
    whole = client.app.state.core.gateway.text
    monkeypatch.setattr(client.app.state.core.gateway, "text", lambda *a, **k: (whole(*a, **k)[0][:20 if len(asked) % every == 0 else None], {"model": "test"}))
    before = {k: b["text"] for k, b in client.get(f"/api/stories/{story}").json()["blocks"].items()}
    got = events(client.post(f"/api/stories/{story}/draft", json={}))[-1]
    view = client.get(f"/api/stories/{story}").json()
    assert got["type"] == last and "broke off" in dropped(client, story) and (last == "error" or got["kept"] > 5)
    assert all(view["blocks"][d["key"]]["text"] == before[d["key"]] for d in view["dropped"])


def test_a_japanese_article_is_asked_for_in_japanese(client, monkeypatch):
    story = start(client, lang="ja")
    asked = answer(client, monkeypatch, lambda n, x: x.replace("だった", "である"))
    assert events(client.post(f"/api/stories/{story}/draft", json={"lang": "ja"}))[-1]["kept"] >= 8 and "あなたは" in asked[0][0]["content"] and "【事実】" in asked[0][1]["content"]


def test_ai_never_touches_what_a_person_wrote(client, monkeypatch):
    story = start(client)
    mine = "In 2023/24, 635,407 people came to the five attractions."
    client.put(f"/api/stories/{story}/text", json={"key": "c1.0", "text": mine})
    answer(client, monkeypatch, lambda n, x: x.replace("totalled", "came to a total of"))
    client.post(f"/api/stories/{story}/draft", json={})
    assert client.get(f"/api/stories/{story}").json()["blocks"]["c1.0"]["text"] == mine


@pytest.mark.parametrize("make, why", [
    (lambda n, x: x.replace("Wexcliffe Aquarium ", "").replace("Wexcliffe Aquarium", "it"), "it is not clear whose number it is"),
    (lambda n, x: "Over the years, the visitors came and went as they liked." if n == 1 else x, "It lost the number"),
    (lambda n, x: re.sub(r"\bfell\b", "rose", x), "direction"),
    (lambda n, x: x.rstrip(".") + ", the biggest change ever.", "claims more than the program found"),
    (lambda n, x: x.replace("the highest of all", "the highest figure recorded"), "claims more than the program found"),
    (lambda n, x: x + " 数字です。", "another language"), (lambda n, x: re.sub(r"(\d,\d{3})\b", r"\1 orders", x), "what was counted"), (lambda n, x: x.replace("1.6 times that figure", "1.6 times higher"), "two ways"), (lambda n, x: x.replace("2025/26", "2024/25"), "another time"), (lambda n, x: x.rstrip(".") + ", also at Town Museum.", "which this passage is not about"), (lambda n, x: x.replace("visitors totalled", "visitors at Harbour Market totalled").replace("Visitors totalled", "Visitors at Harbour Market totalled"), "The table gives")])
def test_what_the_ai_may_not_do(client, monkeypatch, make, why):
    story = start(client)
    answer(client, monkeypatch, make)
    client.post(f"/api/stories/{story}/draft", json={})
    assert why in dropped(client, story) and client.get(f"/api/stories/{story}").json()["bad"] == 0


# ---------------------------------------------------------------- MCP
def test_mcp_checks_a_sentence(client):
    import asyncio
    story = start(client)
    from chartlantern import mcp_app
    server = mcp_app.create(client.app.state.desk)

    def call(name, **args):
        r = asyncio.run(server.call_tool(name, args))
        return json.dumps(r, default=lambda o: getattr(o, "model_dump", lambda: str(o))(), ensure_ascii=False)
    assert "6.3%" in call("story_numbers", story=story)
    said = call("check_sentence", story=story, sentence="In June 2024, Harbour Market had 17,861 visitors.")
    assert "Wexcliffe Aquarium" in said and "false" in said.lower()
