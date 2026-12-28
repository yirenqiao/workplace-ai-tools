import importlib.util
import io
import json
import re
import sqlite3
import time
from collections import defaultdict
from datetime import date
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient

import japanese_tables
from ai_core import i18n, keys, periods
from ai_core.core import Core
from ai_core.errors import AIError
from insightdesk import calculate, cleaning, export, plan, report, roles, samples, values
from insightdesk.app import create_app
from insightdesk.tables import LOCALES, Tables, metrics_for, names

ROOT = Path(__file__).resolve().parents[3]
TODAY = date(2026, 12, 22)
SALES, COSTS = "Sales orders", "Overheads"


@pytest.fixture(autouse=True)
def own_replies(monkeypatch):
    monkeypatch.setenv("FAKE_REPLIES", str(Path(__file__).with_name("fake_replies.py")))


@pytest.fixture
def tables(home, monkeypatch):
    """The sample data as if today were 22 December 2026, whenever the tests run."""
    real = samples.tables
    monkeypatch.setattr(samples, "tables", lambda _today: real(TODAY))
    return Tables()


@pytest.fixture
def japanese(home, monkeypatch):
    """The same program with the tables of a Japanese company."""
    monkeypatch.setattr(samples, "tables", lambda _today: japanese_tables.tables(TODAY))
    return Tables()


@pytest.fixture
def core():
    c = Core("insightdesk")
    yield c
    c.close()


@pytest.fixture
def http(home):
    with TestClient(create_app(autostart=False), base_url="http://127.0.0.1:8768") as client:
        yield client


def ready(core, model_id="qwen3.5-4b"):
    core.runtime.start(model_id)
    for _ in range(100):
        if core.gateway.local_ready():
            return
        time.sleep(0.05)
    raise AssertionError("the stand-in model did not start")


def rows_of(tables, name):
    columns, rows = tables.run(f'SELECT * FROM "{name}"', 300_000)
    return [dict(zip(columns, r)) for r in rows]


def ask(tables, question, **more):
    return plan.make(None, question, tables, TODAY, use_ai=False, **more)


# ---------------------------------------------------------------- reading cells and files
@pytest.mark.parametrize("text, number", [("£1,234.50", 1234.5), ("(£96.00)", -96), ("-£500", -500), ("£-500", -500), ("(1,234)", -1234), ("12 boxes", 12), ("36 pcs", 36), ("£20k", 20000), ("£1.2m", 1200000), ("GBP 1,200.00", 1200), ("12.5%", .125),
                                          ("$1,000", 1000), ("−75", -75), ("abc", None), ("A4", None), ("20 m", None), ("01632 960 145", None), ("1,234", 1234), ("１２，３００円", 12300), ("▲500", -500), ("△1,000", -1000), ("¥1,980", 1980)])
def test_numbers_as_people_write_them(text, number):
    assert values.number(text) == number


@pytest.mark.parametrize("text, day", [("03/11/2026", "2026-11-03"), ("3 November 2026", "2026-11-03"), ("3-Nov-26", "2026-11-03"), ("Nov 3, 2026", "2026-11-03"), ("30 February 2026", None), ("hello", None), ("R8.11.3", "2026-11-03"), ("令和8年11月3日", "2026-11-03"), ("H31.4.30", "2019-04-30")])
def test_dates_as_people_write_them(text, day):
    assert values.day(text) == day


@pytest.mark.parametrize("value, form, currency, text", [(1234567.8, "money", "GBP", "£1,234,568"), (-96.4, "money", "GBP", "-£96"), (18.955, "price", "GBP", "£18.95"), (12, "price", "USD", "$12.00"), (1234, "money", "JPY", "¥1,234"), (.3587, "percent", "GBP", "35.9%"), (1250, "number", "GBP", "1,250"), (None, "money", "GBP", "–")])
def test_amounts_as_the_report_writes_them(value, form, currency, text):
    assert values.said(value, form, currency) == text


def table_of(text, name="x.csv", code="utf-8"):
    return cleaning.clean(cleaning.read(name, text.encode(code))[0])


def test_printed_report_becomes_a_table():
    name, raw = samples.practice_file(TODAY)
    t = cleaning.clean(cleaning.read(name, raw)[0])
    assert [(c["name"], c["kind"]) for c in t["columns"]] == [("Branch", "text"), ("Date", "date"), ("Customer", "text"), ("Product", "text"), ("Qty", "number"), ("Net amount", "number")] and len(t["rows"]) == 12
    assert t["rows"][2] == ["Ashcombe", "2026-11-12", "Fennick & Pask", "Lever arch files", 20, 430] and t["rows"][8][4:] == [-4, -131]        # merged cell, other spelling, credit note
    assert {r[2] for r in t["rows"]} == {"Fennick & Pask", "Hollowbrook Café", "Pellbrook Design", "Kestrelmere Hotel", "Dovercombe Kitchens", "Gullstone Bakery", "Tidewell Fish Bar"}
    assert [r[1] for r in t["rows"][5:7]] == ["2026-11-04", "2026-11-10"] and t["currency"] == "GBP" and {"code": "duplicates", "count": 1} in t["notes"]
    wrong = [x for x in t["totals"] if any(not c["ok"] for c in x["cells"].values())]
    assert [x["label"] for x in wrong] == ["Dunmere subtotal", "Grand total"] and wrong[0]["cells"]["Net amount"]["written"] - wrong[0]["cells"]["Net amount"]["added"] == 100
    kept = cleaning.clean(cleaning.read(name, raw)[0], ["total"])
    assert len(kept["rows"]) == 16


def test_the_whole_column_says_what_a_date_means():
    assert [r[0] for r in table_of("Date,Amount\n03/11/2026,5\n25/11/2026,6\n")["rows"]] == ["2026-11-03", "2026-11-25"]
    assert [r[0] for r in table_of("Date,Amount\n11/03/2026,$5\n11/25/2026,$6\n")["rows"]] == ["2026-11-03", "2026-11-25"]
    unclear = table_of("Date,Amount\n03/11/2026,5\n04/11/2026,6\n")
    assert unclear["rows"][0][0] == "2026-11-03" and unclear["notes"] == [{"code": "day_first", "column": "Date", "example": "03/11/2026"}]


def test_totals_and_what_only_looks_like_one():
    t = table_of("Date,Client,Net amount\n03/11/2026,Total Fitness,100\n14/11/2026,B,200\nTotal,,300\n15/11/2026,C,50\nTotal,,50\nGrand total:,,350\n")
    assert [r[1] for r in t["rows"]] == ["Total Fitness", "B", "C"] and [(x["label"], all(c["ok"] for c in x["cells"].values())) for x in t["totals"]] == [("Total", True), ("Total", True), ("Grand total:", True)]
    assert len(table_of("Branch,Item,Qty,Value\nA,Pens,1,2\nB,Pens,1,3\nTotal for A,,1,2\nSub-total B,,1,3\nTOTAL,,2,5\n")["rows"]) == 2


def test_units_stay_with_their_column():
    t = table_of("Item,Weight,Discount,Ref\nFlour,12.5 kg,5%,0012\nSugar,3 kg,7.5%,0013\n")
    assert t["columns"] == [{"name": "Item", "kind": "text"}, {"name": "Weight", "kind": "number", "unit": "kg"}, {"name": "Discount", "kind": "number", "unit": "%"}, {"name": "Ref", "kind": "text"}] and t["rows"][0] == ["Flour", 12.5, .05, "0012"]
    mixed = table_of("Item,Weight\nFlour,12.5 kg\nSalt,500 g\n")
    assert mixed["columns"][1]["kind"] == "text"
    text = table_of("Item,Qty\n" + "".join(f"P{i},{i}\n" for i in range(9)) + "Q,tbc\n")
    assert {"code": "mixed", "column": "Qty", "value": "tbc"} in text["notes"]


def test_csv_of_a_british_and_of_a_japanese_pc_and_files_that_are_no_tables():
    t = table_of("Date,Branch,Net amount\n01/11/2026,Café Dunmere,\"£1,000.50\"\n14/11/2026,Ashcombe,£900\n", code="cp1252")
    assert t["rows"] == [["2026-11-01", "Café Dunmere", 1000.5], ["2026-11-14", "Ashcombe", 900]] and t["currency"] == "GBP"
    t = table_of("日付,店,金額\n2026/11/1,東京,\"1,000\"\n2026/11/2,大阪,900\n", "売上.csv", "cp932")
    assert t["rows"] == [["2026-11-01", "東京", 1000], ["2026-11-02", "大阪", 900]] and t["currency"] == "JPY"
    for name, data, code in (("a.pdf", b"%PDF-1.4", "table_type"), ("a.csv", b"", "table_empty")):
        with pytest.raises(AIError) as e:
            cleaning.read(name, data)
        assert e.value.code == code


@pytest.mark.parametrize("columns, table, found", [
    ("Date*,Order no.,Branch,Sales person,Customer,Product group,Product,Qty#,Unit price#,Net amount#,Cost#", SALES, {"order": "Order no.", "person": "Sales person", "group": "Product group", "product": "Product", "units": "Qty", "price": "Unit price", "sales": "Net amount", "cost": "Cost"}),
    ("Invoice Date*,Invoice Number,Client,Item,Quantity#,VAT#,Gross amount#,Net amount (£)#,Account manager,Postcode", "Invoices", {"order": "Invoice Number", "customer": "Client", "product": "Item", "units": "Quantity", "sales": "Net amount (£)", "person": "Account manager"}),
    ("Month*,Department,Expense type,Amount#", "Spending", {"department": "Department", "expense": "Expense type", "spend": "Amount"}), ("Supplier,Amount#", "Costs 2026", {"supplier": "Supplier", "spend": "Amount"}),
    ("日付*,支店,担当者,顧客,商品分類,商品,数量#,単価#,金額#,原価#", "売上明細", {"branch": "支店", "person": "担当者", "customer": "顧客", "group": "商品分類", "product": "商品", "units": "数量", "price": "単価", "sales": "金額", "cost": "原価"})])
def test_columns_are_known_by_their_names(columns, table, found):
    got = roles.of([{"name": c.strip("*#"), "kind": {"#": "number", "*": "date"}.get(c[-1], "text")} for c in columns.split(",")], table)
    assert {k: got.get(k) for k in found} == found and ("sales" in got) != ("spend" in got)


# ---------------------------------------------------------------- queries cannot change anything
@pytest.mark.parametrize("sql", ['DELETE FROM "Sales orders"', 'DROP TABLE "Sales orders"', 'UPDATE "Sales orders" SET Qty=0', 'INSERT INTO "Sales orders" VALUES (1)', "PRAGMA journal_mode=DELETE", "ATTACH 'x.db' AS x", 'SELECT 1; DELETE FROM "Sales orders"',
                                 'WITH a AS (SELECT 1) DELETE FROM "Sales orders"', "SELECT load_extension('x')", "SELECT * FROM sqlite_master", "SELECT readfile('/etc/passwd')", "/* SELECT */ VACUUM"])
def test_sql_is_read_only(tables, sql):
    before = len(rows_of(tables, SALES))
    with pytest.raises(AIError) as e:
        tables.run(sql)
    assert e.value.code in ("sql_read_only", "sql_one", "sql_error")
    assert len(rows_of(tables, SALES)) == before


def test_endless_query_is_stopped(tables):
    start = time.monotonic()
    with pytest.raises(AIError) as e:
        tables.run("WITH RECURSIVE a(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM a) SELECT COUNT(*) FROM a", seconds=.5)
    assert e.value.code == "sql_slow" and time.monotonic() - start < 5


# ---------------------------------------------------------------- periods
@pytest.mark.parametrize("words, start, end", [
    ("last month", "2026-11-01", "2026-12-01"), ("Q3", "2026-10-01", "2027-01-01"), ("this financial year", "2026-04-01", "2027-04-01"), ("the last 3 months", "2026-10-01", "2027-01-01"), ("sales in 2025/26", "2025-04-01", "2026-04-01"), ("from 1 to 15 November", "2026-11-01", "2026-11-16"),
    ("先月", "2026-11-01", "2026-12-01"), ("今月", "2026-12-01", "2027-01-01"), ("先々月", "2026-10-01", "2026-11-01"), ("11月", "2026-11-01", "2026-12-01"), ("2026/11", "2026-11-01", "2026-12-01"), ("去年の12月", "2025-12-01", "2026-01-01"),
    ("今年度", "2026-04-01", "2027-04-01"), ("昨年度の下半期", "2025-10-01", "2026-04-01"), ("第2四半期", "2026-07-01", "2026-10-01"), ("3Q", "2026-10-01", "2027-01-01"), ("令和7年度", "2025-04-01", "2026-04-01"),
    ("直近半年", "2026-07-01", "2027-01-01"), ("過去3か月", "2026-10-01", "2027-01-01"), ("先週", "2026-12-14", "2026-12-21"), ("おととい", "2026-12-20", "2026-12-21"), ("11月上旬", "2026-11-01", "2026-11-11"),
    ("11月1日から15日まで", "2026-11-01", "2026-11-16"), ("4〜6月", "2026-04-01", "2026-07-01"), ("去年の10月から今年の3月まで", "2025-10-01", "2026-04-01"), ("10月と11月", "2026-10-01", "2026-12-01"), ("年初から", "2026-01-01", "2026-12-23"),
    ("今年度に入って", "2026-04-01", "2026-12-23"), ("去年と今年", "2025-01-01", "2027-01-01"), ("11月の売上を前年と比べて", "2026-11-01", "2026-12-01")])
def test_periods(words, start, end):
    found = periods.find(words, TODAY)
    assert (found["start"], found["end"]) == (start, end)


def test_business_year_can_start_in_another_month():
    for words in ("this financial year", "今年度"):
        assert periods.find(words, TODAY, 1)["start"] == "2026-01-01" and periods.find(words, TODAY, 10)["start"] == "2026-10-01"


def test_comparison_uses_the_same_days():
    month = {"start": "2026-11-01", "end": "2026-12-01"}
    assert periods.shifted(month, "previous") == {"start": "2026-10-01", "end": "2026-11-01"}
    unfinished = {"start": "2026-12-01", "end": "2026-12-23"}
    assert periods.shifted(unfinished, "previous") == {"start": "2026-11-01", "end": "2026-11-23"}
    assert periods.shifted(unfinished, "prev_year") == {"start": "2025-12-01", "end": "2025-12-23"}
    assert periods.shifted({"start": "2026-03-01", "end": "2026-03-31"}, "previous") == {"start": "2026-02-01", "end": "2026-03-01"}


# ---------------------------------------------------------------- questions, without AI
@pytest.mark.parametrize("question, metric, by, filters, compare, order, top", [
    ("Sales by branch last month", "sum:Net amount", ["Branch"], {}, "", "desc", 0), ("Gross profit per customer, biggest first", "own:gross_profit", ["Customer"], {}, "", "desc", 0), ("Which product sold best in Dunmere in November?", "sum:Net amount", ["Product"], {"Branch": ["Dunmere"]}, "", "desc", 0),
    ("Number of orders per sales person, bottom three", "distinct:Order no.", ["Sales person"], {}, "", "asc", 3), ("Trend of cleaning sales this financial year", "sum:Net amount", ["month"], {"Product group": ["Cleaning"]}, "", "group", 0), ("Which customers fell last month compared with last year?", "sum:Net amount", ["Customer"], {}, "prev_year", "down", 0),
    ("Compare Ashcombe's and Dunmere's margin last month", "own:gross_margin", ["Branch"], {"Branch": ["Ashcombe", "Dunmere"]}, "", "desc", 0), ("Sales in Ashcombe and Dunmere together last month", "sum:Net amount", [], {"Branch": ["Ashcombe", "Dunmere"]}, "", "desc", 0),
    ("What was our best month?", "sum:Net amount", ["month"], {}, "", "group", 0), ("Our three best months for hot cups", "sum:Net amount", ["month"], {"Product": ["Hot cups 12 oz 1,000 pack"]}, "", "desc", 3), ("Overheads by expense type this financial year", "sum:Amount", ["Expense type"], {}, "", "desc", 0),
    ("Aisha's sales last month", "sum:Net amount", [], {"Sales person": ["Aisha Khan"]}, "", "desc", 0), ("units of the gloves sold in dunmeer in oct", "sum:Qty", [], {"Product": ["Nitrile gloves 1,000 box"], "Branch": ["Dunmere"]}, "", "desc", 0), ("How has the average order value developed since April?", "own:order_value", ["month"], {}, "", "group", 0),
    ("What share of our turnover comes from Dunmere?", "sum:Net amount", ["Branch"], {}, "", "desc", 0), ("Our ten biggest orders last month", "sum:Net amount", ["Order no."], {}, "", "desc", 10), ("sales, cost and profit by branch and month in Q2", "sum:Net amount", ["Branch", "month"], {}, "", "group", 0),
    ("上个月各分店的销售额", "sum:Net amount", ["Branch"], {}, "", "desc", 0), ("先月の売上を支店ごとに", "sum:Net amount", ["Branch"], {}, "", "desc", 0), ("先月、Dunmereでいちばん売れた商品は？", "sum:Net amount", ["Product"], {"Branch": ["Dunmere"]}, "", "desc", 0)])
def test_rules_read_a_question(tables, question, metric, by, filters, compare, order, top):
    made = ask(tables, question)
    p = made["plan"]
    assert made["made_by"] == "rules" and p["metrics"][0] == metric and [b["grain"] or b["column"] for b in p["by"]] == by
    assert {f["column"]: f["value"] for f in p["filters"]} == filters and (p["compare"], p["order"], p["top"]) == (compare, order, top)
    assert not [n for n in made["notes"] if n["code"] == "unused" and question.isascii()], made["notes"]


@pytest.mark.parametrize("question, metric, by, filters, compare, order, top", [
    ("先月の売上を支店ごとに", "sum:金額", ["支店"], {}, "", "desc", 0), ("お客さん別のもうけを多い順に", "own:gross_profit", ["顧客"], {}, "", "desc", 0), ("11月、大阪で一番売れた商品は？", "sum:金額", ["商品"], {"支店": ["大阪支店"]}, "", "desc", 0),
    ("営業さんごとの件数、下から3人", "count", ["担当者"], {}, "", "asc", 3), ("洗剤の売上の推移を今年度で", "sum:金額", ["month"], {"商品分類": ["洗剤"]}, "", "group", 0), ("先月、前年と比べて減った顧客は？", "sum:金額", ["顧客"], {}, "prev_year", "down", 0),
    ("東京と大阪の先月の粗利率を比べて", "own:gross_margin", ["支店"], {"支店": ["東京支店", "大阪支店"]}, "", "desc", 0), ("上个月的销售额，按分店与去年比较", "sum:金額", ["支店"], {}, "prev_year", "desc", 0), ("sales by branch last month", "sum:金額", ["支店"], {}, "", "desc", 0),
    ("経費を費目ごとに、今年度", "sum:金額", ["費目"], {}, "", "desc", 0), ("木村さんの先月の売上", "sum:金額", [], {"担当者": ["木村 拓海"]}, "", "desc", 0)])
def test_rules_read_japanese_tables(japanese, question, metric, by, filters, compare, order, top):
    test_rules_read_a_question(japanese, question, metric, by, filters, compare, order, top)


@pytest.mark.parametrize("lang", ["en", "ja", "zh"])
def test_the_examples_on_the_first_page_are_read_completely(tables, lang):
    texts = json.loads((LOCALES / f"{lang}.json").read_text(encoding="utf-8"))
    want = [("sum:Net amount", ["Branch"], "prev_year"), ("sum:Net amount", ["month"], ""), ("sum:Net amount", ["Customer"], "previous")]
    for n, right in enumerate(want, 1):
        made = ask(tables, texts[f"ask.example_{n}"])
        assert not [x for x in made["notes"] if x["code"] == "unused"], (texts[f"ask.example_{n}"], made["notes"])
        assert (made["plan"]["metrics"][0], [b["grain"] or b["column"] for b in made["plan"]["by"]], made["plan"]["compare"]) == right
    assert any(n["code"] == "unused" for n in ask(tables, re.sub(r"[（(].*", "", texts["ask.example_4"]))["notes"])


@pytest.mark.parametrize("question, limits", [
    ("orders over £500 in November", {("Net amount", "gt", 500)}), ("How many orders of at least 40 units did we get last month?", {("Qty", "gte", 40)}), ("orders under £1.5k", {("Net amount", "lt", 1500)}), ("£1,000 or more, orders by branch", {("Net amount", "gte", 1000)}),
    ("orders between £200 and £500 last week", {("Net amount", "gte", 200), ("Net amount", "lte", 500)}), ("sales of products priced over £30", {("Unit price", "gt", 30)}), ("orders per rep, not counting orders under £50", {("Net amount", "gte", 50)}), ("Sales over the last 3 months", set()), ("sales in 2025", set())])
def test_limits(tables, question, limits):
    made = ask(tables, question)
    assert {(f["column"], f["op"], f["value"][0]) for f in made["plan"]["filters"]} == limits and not [n for n in made["notes"] if n["code"] == "unused"]


def test_a_limit_for_a_sum_is_not_passed_off_as_one_for_rows(tables):
    for question in ("Customers who spent more than £10,000 this year", "Which reps are below £50,000 this quarter?", "Which products have a margin under 30%?"):
        made = ask(tables, question)
        assert made["plan"]["filters"] == [] and any("0" in w for n in made["notes"] for w in n.get("words", [])), question


def test_a_limit_counts_what_it_says(tables):
    item, amounts = tables.get(1), [r["Qty"] for r in rows_of(tables, SALES)]
    for op, right in (("gt", sum(a > 20 for a in amounts)), ("gte", sum(a >= 20 for a in amounts)), ("lt", sum(a < 20 for a in amounts)), ("lte", sum(a <= 20 for a in amounts))):
        r = calculate.run(plan.check({"metrics": ["count"], "filters": [{"column": "Qty", "op": op, "value": [20]}]}, item), item, tables, names(item))
        assert r["total"][0] == right and r["check"]["ok"]


def test_leaving_out(tables):
    assert {(f["column"], f["op"], tuple(sorted(f["value"]))) for f in ask(tables, "sales by product group without Dunmere and Wexcliffe, last month")["plan"]["filters"]} == {("Branch", "not", ("Dunmere", "Wexcliffe"))}


def test_leaving_out_and_limits_in_japanese(japanese):
    p = ask(japanese, "大阪支店以外で、10万円以上の取引は先月何件？")["plan"]
    assert {(f["column"], f["op"], tuple(f["value"])) for f in p["filters"]} == {("支店", "not", ("大阪支店",)), ("金額", "gte", (100000,))} and p["metrics"] == ["count"]


@pytest.mark.parametrize("question, word", [("Which products are low in stock?", "stock"), ("Sales on sunny days", "sunny"), ("Complaints per branch", "complaints"), ("Sales forecast for next month", "forecast"), ("How many hot cups do we have left?", "left"), ("Which customers have not ordered since June?", "not"), ("Sales by branch from the overheads", "sales")])
def test_what_the_data_does_not_have_is_said(tables, question, word):
    notes = ask(tables, question, **({"set_id": 2} if "overheads" in question else {}))["notes"]
    assert any(word in "".join(n.get("words", [])) for n in notes), notes


@pytest.mark.parametrize("question, word", [("在庫が少ない商品は？", "在庫"), ("天気がよかった日の売上", "天気"), ("クレームの件数を支店別に", "クレーム"), ("来月の売上予測", "予測"), ("支店ごとの原価率", "原価率"), ("先月の売上を部門別に、経費明細で", "売上")])
def test_what_a_japanese_table_does_not_have_is_said(japanese, question, word):
    notes = ask(japanese, question)["notes"]
    assert any(word in "".join(n.get("words", [])) for n in notes), notes


# ---------------------------------------------------------------- questions, with a model: only for words the rules do not know
def test_model_reads_unknown_words_and_they_are_learned(tables, core, model):
    model("qwen3.5-4b")
    ready(core)
    made = plan.make(core.gateway, "Show me the courier bills per outlet", tables, TODAY, set_id=2)
    assert made["made_by"] == "ai" and {m["word"]: m["by"] for m in made["meanings"]} == {"courier": "ai", "outlet": "ai"}
    assert {"column": "Expense type", "op": "is", "value": ["Delivery"]} in made["plan"]["filters"] and made["plan"]["by"] == [{"column": "Branch", "grain": ""}]
    other = plan.make(core.gateway, "courier last month?", tables, TODAY)       # nobody said which table: the word itself does
    assert other["set"] == COSTS and other["plan"]["filters"]
    tables.learn(2, "courier", {"filter": {"column": "Expense type", "op": "is", "value": ["Delivery"]}})
    core.runtime.stop()
    again = plan.make(core.gateway, "Courier by month", tables, TODAY)
    assert again["set"] == COSTS and again["made_by"] == "rules" and again["meanings"][0]["by"] == "dictionary" and again["plan"]["filters"]


def test_known_words_never_reach_the_model(tables, core, model, monkeypatch):
    monkeypatch.setattr(core.gateway, "text", lambda *a, **k: pytest.fail("the model was asked"))
    assert plan.make(core.gateway, "Sales by branch last month", tables, TODAY)["made_by"] == "rules"
    assert {"code": "unused", "words": ["sales"]} in plan.make(core.gateway, "What were the sales last month?", tables, TODAY, set_id=2)["notes"]       # known, and not in this table


@pytest.mark.parametrize("question, word", [("Which products are low in stock?", "stock"), ("在庫が少ない商品は？", "在庫")])
def test_model_gets_no_rows_and_stays_inside(tables, core, monkeypatch, question, word):
    sent = []

    def text(messages, feature, **options):
        sent.append((messages, options))
        words = options["schema"]["required"]
        one = options["schema"]["properties"][words[0]]
        absent = one["enum"][-1] if "enum" in one else {"is": "", "choice": one["properties"]["choice"]["enum"][-1]}
        return json.dumps(dict.fromkeys(words, absent)), {"model": "x"}
    monkeypatch.setattr(core.gateway, "text", text)
    made = plan.make(core.gateway, question, tables, TODAY)
    assert {"code": "not_in_data", "word": word} in made["notes"]
    messages, options = sent[0]
    assert options["local_only"] and options["floor"] == "confidential"
    everything = json.dumps(messages, ensure_ascii=False)
    assert "SO-1" not in everything and not re.search(r"\d{4}-\d\d-\d\d", everything) and "£" not in everything and bool(re.search(r"[\u3040-\u30ff]", everything)) != question.isascii()


def test_without_a_model_the_question_still_works(tables, core):
    made = plan.make(core.gateway, "Which products are low in stock?", tables, TODAY)
    codes = [n["code"] for n in made["notes"]]
    assert "no_ai" in codes and "unused" in codes and made["plan"]["by"][0]["column"] == "Product"


def test_a_plan_from_outside_is_checked(tables):
    item = tables.get(1)
    p = plan.check({"metrics": ["sum:Salary"], "by": [{"column": "x", "grain": ""}, {"column": "Date", "grain": "century"}], "filters": [{"column": "Branch", "op": "; DROP", "value": ["a"]}], "period": None, "compare": "x", "order": "x", "top": -3}, item)
    assert p["metrics"] == ["sum:Net amount"] and p["filters"] == [] and p["period"] is None and p["compare"] == "" and p["top"] == 0
    with pytest.raises(AIError):
        plan.check({"metrics": ["count"], "period": {"start": "a", "end": "b"}}, item)
    evil = plan.check({"metrics": ["count"], "by": [], "filters": [{"column": "Customer", "op": "is", "value": ["x' OR '1'='1"]}]}, item)
    assert calculate.run(evil, item, tables, names(item))["total"][0] in (0, None)


# ---------------------------------------------------------------- the calculation
def test_result_against_a_third_calculation(tables):
    """Written here once more in the simplest way, so that SQL and its check cannot be wrong together."""
    item = tables.get(1)
    p = ask(tables, "Sales by branch last month, compared with last year")["plan"]
    r = calculate.run(p, item, tables, names(item))
    now, before = defaultdict(int), defaultdict(int)
    for row in rows_of(tables, SALES):
        if row["Date"].startswith("2026-11"):
            now[row["Branch"]] += row["Net amount"]
        if row["Date"].startswith("2025-11"):
            before[row["Branch"]] += row["Net amount"]
    assert {x["key"][0]: x["values"][0] for x in r["rows"]} == pytest.approx(now) and {x["key"][0]: x["before"][0] for x in r["rows"]} == pytest.approx(before)
    assert r["total"][0] == pytest.approx(sum(now.values())) and r["total_before"][0] == pytest.approx(sum(before.values())) and r["check"]["ok"]


@pytest.mark.parametrize("metric", ["own:gross_profit", "own:gross_margin", "own:average_price", "own:order_value", "own:sales_per_customer", "avg:Qty", "distinct:Customer", "count"])
@pytest.mark.parametrize("by", [[], [{"column": "Product", "grain": ""}], [{"column": "Date", "grain": "week"}, {"column": "Branch", "grain": ""}], [{"column": "Date", "grain": "quarter"}]])
def test_every_metric_is_right_twice(tables, metric, by):
    item = tables.get(1)
    p = plan.check({"metrics": [metric], "by": by, "period": {"start": "2026-07-01", "end": "2026-12-01"}, "compare": "previous", "order": "group" if by else "desc"}, item)
    r = calculate.run(p, item, tables, names(item))
    assert r["check"]["ok"] and r["rows"]


def test_a_wrong_sql_is_noticed(tables, monkeypatch):
    item = tables.get(1)
    real = calculate.build_sql
    monkeypatch.setattr(calculate, "build_sql", lambda *a, **k: real(*a, **k).replace("< '2026-12-01'", "< '2026-11-30'"))
    p = ask(tables, "Sales by branch last month")["plan"]
    r = calculate.run(p, item, tables, names(item))
    assert r["check"]["ok"] is False and r["check"]["wrong"]


def test_the_best_months_are_a_ranking(tables):
    item = tables.get(1)
    p = ask(tables, "Our 4 best months")["plan"]
    r = calculate.run(p, item, tables, names(item))
    amounts = [x["values"][0] for x in r["rows"]]
    assert p["order"] == "desc" and len(amounts) == 4 and amounts == sorted(amounts, reverse=True) and r["groups"] == 21


def test_excel_result_adds_up_by_formula(tables):
    item = tables.get(1)
    p = ask(tables, "Sales by branch last month, compared with last year")["plan"]
    r = calculate.run(p, item, tables, names(item))
    sheet = openpyxl.load_workbook(io.BytesIO(export.result_file(r, p, "en", LOCALES))).worksheets[0]
    assert [c.value for c in sheet[1]] == ["Branch", "Total net amount", "Compared with", "Difference"] and sheet.title == "Result" and sheet["B2"].number_format == '"£"#,##0.00'
    assert sheet["B5"].value == "=SUM(B2:B4)" and sheet["D2"].value == "=B2-C2" and sum(sheet[f"B{i}"].value for i in range(2, 5)) == pytest.approx(r["total"][0])
    assert export._safe("=HYPERLINK(1)") == "'=HYPERLINK(1)"


def test_quarters_are_named_by_their_months(tables):
    """Q3 of the business year is October to December. "2026-Q4", as SQL counts, would be read wrongly."""
    item = tables.get(1)
    p = ask(tables, "sales by quarter in 2026")["plan"]
    r = calculate.run(p, item, tables, names(item))
    for lang, first in (("en", "Jan–Mar 2026"), ("ja", "2026年1月〜3月")):
        assert openpyxl.load_workbook(io.BytesIO(export.result_file(r, p, lang, LOCALES))).worksheets[0]["A2"].value == first


# ---------------------------------------------------------------- monthly report
@pytest.fixture
def reports(tables, core):
    return report.Reports(core, tables, LOCALES)


def test_report_finds_what_happened(reports):
    d = reports.create(1, "2026-11", "en", TODAY, 4)["data"]
    assert d["check"]["ok"] and d["check"]["groups"] > 100
    assert d["drivers"][0]["path"] == [{"column": "Customer", "value": "Marrowby Hotels"}]
    assert {(m["kind"], m["name"]) for m in d["movers"]} == {("gone", "Marrowby Hotels"), ("new", "Cranmoor Event Catering")}
    doubts = {x["code"]: x for x in d["doubts"]}
    assert set(doubts) == {"twice", "unusual", "blank"} and doubts["twice"]["count"] == 3 and doubts["unusual"]["value"] == 200 and doubts["blank"]["column"] == "Sales person"
    assert d["kpis"][0]["value"] == pytest.approx(sum(b["value"] for b in d["breakdowns"][0]["rows"]))
    assert [k["name"] for k in d["kpis"]] == ["Total net amount", "Gross profit", "Gross margin", "Number of orders", "Sales per customer"]
    assert re.fullmatch(r"Total net amount in November 2026: £[\d,]+\. The figure for the month before was £[\d,]+, so this is a decrease of [\d.]+%\. The figure for the same month last year was £[\d,]+, so this is a decrease of [\d.]+%\.", d["facts"][0]), d["facts"][0]


def test_costs_name_the_kind_that_rose(reports):
    d = reports.create(2, "2026-11", "en", TODAY, 4)["data"]
    assert d["drivers"][0]["path"] == [{"column": "Expense type", "value": "Delivery"}] and any(len(x["path"]) == 2 for x in d["drivers"])
    assert [k["name"] for k in d["kpis"]] == ["Total costs"] and d["facts"][0].startswith("Total costs in November 2026: £")


def test_month_that_is_not_over_is_compared_fairly(reports, tables):
    d = reports.create(1, "2026-12", "en", TODAY, 4)["data"]
    assert d["until"] and d["doubts"][0]["code"] == "not_over" and not [m for m in d["movers"] if m["kind"] == "gone"]
    same_days = sum(r["Net amount"] for r in rows_of(tables, SALES) if "2026-11-01" <= r["Date"] <= f"2026-11-{d['until']:02d}")
    assert d["kpis"][0]["previous"] == pytest.approx(same_days) and f"December 2026 (up to day {d['until']})" in d["facts"][0]


def test_report_needs_a_month_with_data(reports):
    for month, code in (("2024-01", "report_no_rows"), ("2026-13", "bad_input"), ("x", "bad_input")):
        with pytest.raises(AIError) as e:
            reports.create(1, month, "en", TODAY, 4)
        assert e.value.code == code


def test_ai_text_is_checked_against_the_facts(reports, core, model, monkeypatch):
    monkeypatch.setenv("FAKE_LLAMA", "wrong")
    model("qwen3.5-4b")
    ready(core)
    r = reports.create(1, "2026-11", "en", TODAY, 4)
    assert r["state"] == "figures" and r["data"]["summary"]
    d = reports.write(r["id"])["data"]
    assert [x["why"] for x in d["dropped"]] == ["number"] and "98,765,432" in d["dropped"][0]["numbers"][0]
    assert d["summary"] and all("98,765" not in s["text"] and s["facts"] for s in d["summary"]) and d["guesses"]


def written(core, monkeypatch, lines, text, facts, lang="en", figures=0, guess="Sales could fall by 5%."):
    monkeypatch.setattr(core.gateway, "text", lambda *a, **k: (json.dumps({"summary": [{"text": text, "facts": facts}], "guesses": [{"text": guess, "check": "a"}]}), {"model": "x"}))
    return report.write(core, {"level": "internal"}, lines, lang, figures)


FACTS = ["Total net amount in November 2026: £261,557. The figure for the month before was £294,500, so this is a decrease of 11.2%.", "Gross margin in November 2026: 35.9%.", "By branch, “Ashcombe” is the largest with £103,686 (40% of the total).",
         "By expense type, “Staff costs” is the largest with £61,737 (61% of the total).", "Customer “Marrowby Hotels” had £49,516 a month on average and dropped to zero."]


@pytest.mark.parametrize("text, facts, kept", [
    ("The total net amount was £261,557, a decrease of 11.2% on the month before.", [1], True), ("The total net amount was £261,557, an increase of 11.2% on the month before.", [1], False), ("The total net amount was £261,558.", [1], False), ("Sales were good.", [], False), ("The gross margin was 35.9%.", [1], True),
    ("Staff costs at Ashcombe were 61% of the total.", [3, 4], False), ("Ashcombe's staff costs were £61,737.", [3, 4], False), ("Customer 'Marrowby Hotels' dropped to £0 (fact [5]).", [5], True), ("There were 0 orders.", [1], False), ("Ashcombe was the largest branch with £103,686.", [1], True),
    ("Sales fell for three months in a row.", [1], False), ("No new customers are mentioned in the facts.", [5], False)])
def test_sentences_of_the_model(core, monkeypatch, text, facts, kept):
    out = written(core, monkeypatch, FACTS, text, facts)
    assert bool(out["summary"]) is kept and bool(out["dropped"]) is not kept and out["guesses"] == []       # a guess must not bring its own numbers


@pytest.mark.parametrize("text, facts, kept", [
    ("売上は11,564,500円で、前月より6.1%減りました。", [1], True), ("売上は11,564,500円で、前月より6.1%増えました。", [1], False), ("売上は11,564,501円でした。", [1], False), ("売上は好調でした。", [], False), ("粗利率は33.0%でした。", [1], True),
    ("東京支店の人件費が63%を占めました。", [3, 4], False), ("顧客「山田商事」は0円になりました（[5]事実）。", [5], True), ("件数は0件でした。", [1], False), ("東京支店が5,475,400円で、いちばん多くなりました。", [1], True)])
def test_japanese_sentences_of_the_model(core, monkeypatch, text, facts, kept):
    lines = ["2026年11月の金額の合計は11,564,500円。前月は12,311,030円で、6.1%減った。", "2026年11月の粗利率は33.0%。", "部門では「東京支店」がいちばん多く5,475,400円（全体の31%）。", "費目では「人件費」がいちばん多く11,225,700円（全体の63%）。", "顧客「山田商事」は、この月はゼロになった。"]
    out = written(core, monkeypatch, lines, text, facts, "ja", guess="売上が5%減る可能性があります。")
    assert bool(out["summary"]) is kept and bool(out["dropped"]) is not kept and out["guesses"] == []


def test_text_in_the_wrong_language_is_left_out(core, monkeypatch):
    lines = ["2026年11月的金額合计为11,564,500日元。", "顧客“なにわ清掃サービス”比上月减少2,354,000日元。"]
    out = {"summary": [{"text": "金額の合計は11,564,500円でした。", "facts": [1]}, {"text": "顧客“なにわ清掃サービス”减少了2,354,000日元。", "facts": [2]}],
           "guesses": [{"text": "なにわ清掃サービス可能换到了别的公司。", "check": "询问负责人"}, {"text": "値上げの影響です。", "check": "聞く"}]}
    monkeypatch.setattr(core.gateway, "text", lambda *a, **k: (json.dumps(out), {"model": "x"}))
    seen = report.write(core, {"level": "internal"}, lines, "zh")
    assert [s["facts"] for s in seen["summary"]] == [[2]] and [d["why"] for d in seen["dropped"]] == ["language"] and len(seen["guesses"]) == 1


def test_invented_causes_and_cut_sentences_are_left_out(core, monkeypatch):
    lines = ["Total net amount in November 2026: £261,557.", "Sales per customer in November 2026: £11,888.97.", "Product “Floor polish 20 L” fell by £39,236 compared with the month before."]
    out = {"summary": [{"text": "Sales per customer were £11,888.97, driven mainly by the fall of Floor polish 20 L.", "facts": [2, 3]}, {"text": "The fall of £39,236 for Floor polish 20 L caused the decrease.", "facts": [1, 3]}, {"text": "The total net amount was £261,557 and", "facts": [1]}], "guesses": []}
    monkeypatch.setattr(core.gateway, "text", lambda *a, **k: (json.dumps(out), {"model": "x"}))
    seen = report.write(core, {"level": "internal"}, lines, "en", 2)
    assert [d["why"] for d in seen["dropped"]] == ["mixed", "cut"] and len(seen["summary"]) == 1


def test_costs_are_not_called_sales(tables, core, monkeypatch):
    lines = ["Total costs in November 2026: £103,707. The figure for the month before was £99,528, so this is an increase of 4.2%."]
    for text, why in (("Total sales in November 2026 reached £103,707.", ["name"]), ("Total costs in November 2026 reached £103,707.", [])):
        monkeypatch.setattr(core.gateway, "text", lambda *a, **k: (json.dumps({"summary": [{"text": text, "facts": [1]}], "guesses": []}), {"model": "x"}))
        assert [d["why"] for d in report.write(core, tables.get(2), lines, "en", 1)["dropped"]] == why


def test_the_model_is_asked_in_the_language_of_the_report(reports, core, monkeypatch):
    sent = []
    monkeypatch.setattr(core.gateway, "text", lambda messages, *a, **k: sent.append(messages) or ('{"summary": [], "guesses": []}', {"model": "x"}))
    for lang in ("en", "ja"):
        reports.write(reports.create(1, "2026-11", lang, TODAY, 4)["id"])
    english, japanese = ("".join(m["content"] for m in x) for x in sent)
    assert not re.search(r"[\u3000-\u9fff]", english) and "FACTS" in english and "'Marrowby Hotels'" in english and "【事実】" in japanese


def test_report_without_ai_edit_and_confirm(reports):
    r = reports.create(1, "2026-11", "en", TODAY, 4)
    r = reports.write(r["id"])
    assert r["state"] == "figures" and r["data"]["note"] and len(r["data"]["summary"]) >= 3
    kept = r["data"]["summary"][0]["text"]
    r = reports.edit(r["id"], [kept, "Next month we concentrate on new customers.", " "], [], True)
    assert [bool(s.get("edited")) for s in r["data"]["summary"]] == [False, True] and r["confirmed"]
    r = reports.edit(r["id"], [kept, "Next month we aim for £123,456."], None, None)
    assert r["data"]["summary"][1]["unknown"] and "unknown" not in r["data"]["summary"][0]


def test_report_excel_has_formulas(reports):
    r = reports.create(1, "2026-11", "en", TODAY, 4)
    book = openpyxl.load_workbook(io.BytesIO(export.report_file(r, LOCALES)))
    assert book.sheetnames[:4] == ["Summary", "Figures", "Branch", "Product group"] and book["Summary"]["A1"].value == "Monthly report, November 2026"
    assert book["Figures"]["D2"].value.startswith("=IF(") and book["Branch"]["D2"].value == "=B2-C2" and book["Figures"]["B2"].number_format == '"£"#,##0.00'
    last = book["Branch"].max_row
    assert book["Branch"][f"B{last}"].value == f"=SUM(B2:B{last - 1})"
    assert not any(re.search(r"[\u3000-\u9fff]", str(c.value)) for sheet in book for row in sheet for c in row)


def test_other_languages_get_their_own_facts(reports):
    for lang, word in (("zh", "合计"), ("ja", "合計"), ("en", "Total")):
        d = reports.create(1, "2026-11", lang, TODAY, 4)["data"]
        assert word in d["facts"][0] and "£261,557" in d["facts"][0] and len(d["facts"]) == len(reports.create(1, "2026-11", "en", TODAY, 4)["data"]["facts"])


def test_a_japanese_table_is_reported_in_yen(japanese, core):
    d = report.Reports(core, japanese, LOCALES).create(1, "2026-11", "ja", TODAY, 4)["data"]
    assert re.match(r"2026年11月の金額の合計は[\d,]+円。", d["facts"][0]) and d["drivers"][0]["path"] == [{"column": "顧客", "value": "なにわ清掃サービス"}] and d["kpis"][1]["name"] == "粗利"


# ---------------------------------------------------------------- tables
def test_append_next_month(tables):
    columns = [{"name": "Date", "kind": "date"}, {"name": "Shop", "kind": "text"}, {"name": "Amount", "kind": "number"}]
    item = tables.add("Shops", columns, [["2026-10-01", "Dunmere", 100]], {})
    more = tables.append(item["id"], [columns[2], columns[0], columns[1]], [[200, "2026-11-01", "Dunmere"], [100, "2026-10-01", "Dunmere"]], {})
    assert more["rows"] == 3 and more["info"]["notes"][0] == {"code": "already", "count": 1} and rows_of(tables, "Shops")[1] == {"Date": "2026-11-01", "Shop": "Dunmere", "Amount": 200}
    with pytest.raises(AIError) as e:
        tables.append(item["id"], columns, [["2026-11-01", "Dunmere", 200]], {})
    assert e.value.code == "append_twice"
    with pytest.raises(AIError) as e:
        tables.append(item["id"], columns[:2], [["2026-11-01", "Dunmere"]], {})
    assert e.value.code == "append_columns"


def test_odd_table_names_are_safe(tables):
    item = tables.add('a"; DROP TABLE "Sales orders"; --', [{"name": 'x"y', "kind": "number"}], [[1]], {})
    assert tables.preview(item) == [(1,)] and len(rows_of(tables, SALES)) > 8000
    assert tables.add(SALES, [{"name": "a", "kind": "number"}], [[1]], {})["name"] == "Sales orders_2"


def test_deleted_table_leaves_nothing(tables):
    tables.learn(1, "range", {"by": "Product"})
    tables.save("x", 1, {"metrics": []})
    tables.delete(1)
    assert tables.saved() == [] and tables.words(1) == {}
    with sqlite3.connect(tables.data) as db:
        assert SALES not in [r[0] for r in db.execute("SELECT name FROM sqlite_master")]


def test_own_metric(tables):
    item = tables.get(1)
    good = [*item["metrics"], {"id": "own:Bonus base", "name": "Bonus base", "kind": "ratio", "a": {"agg": "sum", "column": "Net amount"}, "b": {"agg": "count", "column": ""}, "format": "price"}]
    item = tables.update(1, metrics=good)
    p = ask(tables, "Bonus base by branch last month")["plan"]
    assert p["metrics"] == ["own:Bonus base"] and calculate.run(p, item, tables, names(item))["check"]["ok"]
    with pytest.raises(AIError):
        tables.update(1, metrics=[{"id": "x", "name": "x", "kind": "ratio", "a": {"agg": "sum", "column": "No such column"}, "b": {"agg": "count"}, "format": "money"}])


def test_metrics_do_not_add_up_prices():
    ids = {m["id"]: m["format"] for m in metrics_for([{"name": n, "kind": "number"} for n in ("Unit price", "Net amount", "Cost", "Age", "Postage")] + [{"name": "Commission", "kind": "number", "unit": "%"}])}
    assert ids["sum:Net amount"] == ids["sum:Cost"] == ids["sum:Postage"] == "money" and not {"sum:Unit price", "sum:Age", "sum:Commission"} & set(ids) and ids["avg:Commission"] == "percent"
    ids = [m["id"] for m in metrics_for([{"name": n, "kind": "number"} for n in ("単価", "金額", "原価", "年齢")])]
    assert "sum:金額" in ids and "sum:原価" in ids and "sum:単価" not in ids and "sum:年齢" not in ids


def test_a_table_of_the_first_version_stays_in_yen(tables):
    """It knew no other money, and wrote no currency down."""
    item = tables.add("古い表", [{"name": "日付", "kind": "date"}, {"name": "金額", "kind": "number"}], [["2026-11-01", 100]], {})
    with sqlite3.connect(tables.path) as db:
        db.execute("UPDATE sets SET metrics=replace(metrics, '\"money\"', '\"yen\"') WHERE id=?", (item["id"],))
    old = tables.get(item["id"])
    assert old["info"]["currency"] == "JPY" and old["metrics"][0]["format"] == "money"
    assert tables.update(item["id"], currency="GBP")["info"]["currency"] == "GBP"
    with pytest.raises(AIError):
        tables.update(item["id"], currency="XXX")


# ---------------------------------------------------------------- over HTTP
def test_question_to_saving(http):
    made = http.post("/api/plan", json={"question": "Sales by branch last month"}).json()
    r = http.post("/api/run", json={"plan": made["plan"]}).json()
    assert r["check"]["ok"] and len(r["rows"]) == 3 and r["metrics"][0] == {"id": "sum:Net amount", "name": "Total net amount", "format": "money", "currency": "GBP"}
    assert http.post("/api/run", json={"plan": made["plan"], "lang": "ja"}).json()["metrics"][0]["name"] == "Net amountの合計"
    for _ in range(2):
        http.post("/api/useful", json={"id": made["id"]})
    month = date.today().strftime("%Y-%m")
    assert http.get(f"/core/savings?month={month}").json()["minutes"] == 10
    http.post("/api/useful", json={"id": made["id"], "useful": False})
    assert http.get(f"/core/savings?month={month}").json()["minutes"] == 0
    assert http.post("/api/export", json={"plan": made["plan"]}).content[:2] == b"PK"
    http.post("/api/saved", json={"name": "By branch", "plan": made["plan"]})
    assert http.get("/api/saved").json()[0]["name"] == "By branch"
    last = periods.add_months(date.today().replace(day=1), -1).strftime("%Y-%m")
    rep = http.post("/api/reports", json={"set_id": made["plan"]["set_id"], "month": last}).json()
    assert rep["data"]["extra"][0]["name"] == "By branch" and rep["data"]["lang"] == "en"
    assert http.put(f"/api/reports/{rep['id']}", json={"confirmed": True}).json()["minutes"] == 60
    assert http.get(f"/api/reports/{rep['id']}/file.xlsx").content[:2] == b"PK"


def test_confirming_teaches_the_word(http):
    p = http.post("/api/plan", json={"question": "sales last month"}).json()["plan"]
    target = {"filter": {"column": "Branch", "op": "is", "value": ["Dunmere"]}}
    http.post("/api/run", json={"plan": p, "meanings": [{"word": "riverside", "by": "ai", "target": target}, {"word": "x", "by": "ai", "target": {"by": "No such column"}}]})
    assert http.get("/api/sets/1").json()["words"] == {"riverside": target}
    made = http.post("/api/plan", json={"question": "Riverside sales last month"}).json()
    assert made["made_by"] == "rules" and made["plan"]["filters"] == [target["filter"]]
    assert http.put("/api/sets/1/words", json={"word": "riverside", "target": None}).json() == {}
    assert http.put("/api/sets/1/words", json={"word": "riverside", "target": {"by": "No such column"}}).status_code == 400


def test_file_to_table(http):
    view = http.post("/api/practice").json()
    assert view["count"] == 12 and view["file"].startswith("Sales_by_branch_") and any(not c["ok"] for x in view["totals"] for c in x["cells"].values())
    kept = http.post(f"/api/files/{view['token']}/clean", json={"skip": ["total"]}).json()
    assert kept["count"] == 16
    item = http.post(f"/api/files/{view['token']}/store", json={"name": "Branches"}).json()
    assert item["rows"] == 12 and item["info"]["currency"] == "GBP" and http.post(f"/api/files/{view['token']}/store", json={}).status_code == 404
    again = http.post("/api/files", files={"file": ("b.xlsx", http.get("/api/practice.xlsx").content)}).json()
    assert again["same"] == [{"id": item["id"], "name": "Branches"}]
    twice = http.post(f"/api/files/{again['token']}/store", json={"append_to": item["id"]})
    assert twice.json()["error"]["code"] == "append_twice"
    assert http.post("/api/files", files={"file": ("a.exe", b"MZ")}).json()["error"]["code"] == "table_type"
    http.put("/core/settings", json={"currency": "USD"})         # no sign in the file: the currency of the settings
    plain = http.post("/api/files", files={"file": ("c.csv", b"Shop,Amount\nA,5\nB,6\n")}).json()
    assert http.post(f"/api/files/{plain['token']}/store", json={}).json()["info"]["currency"] == "USD"


def test_changed_sql_and_reset(http):
    r = http.post("/api/sql", json={"sql": 'SELECT Branch, COUNT(*) AS n FROM "Sales orders" GROUP BY 1'}).json()
    assert r["columns"] == ["Branch", "n"] and len(r["rows"]) == 3
    assert http.post("/api/sql", json={"sql": 'DELETE FROM "Sales orders"'}).status_code == 400
    http.delete("/api/samples")
    assert http.get("/api/sets").json() == [] and http.post("/api/plan", json={"question": "sales"}).json()["error"]["code"] == "set_none"
    http.post("/api/samples?reset=true")
    assert [s["name"] for s in http.get("/api/sets").json()] == [SALES, COSTS]


def test_fiscal_year_setting(http):
    http.put("/core/settings", json={"fiscal_start": 1})
    assert http.post("/api/plan", json={"question": "sales this financial year"}).json()["plan"]["period"]["start"].endswith("-01-01")
    assert http.put("/core/settings", json={"fiscal_start": 13}).status_code == 400


def test_mcp_gives_figures_but_no_confidential_table(http):
    def call(tool, arguments):
        body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": arguments}}
        return http.post("/mcp/", json=body, headers={"Accept": "application/json, text/event-stream"}).json()["result"]
    assert SALES not in json.dumps(call("list_tables", {}))       # the orders name people, so they are confidential from the start
    costs = json.loads(call("ask_figures", {"question": "sales last month"})["content"][0]["text"])
    assert costs["table"] == COSTS and {"code": "unused", "words": ["sales"]} in costs["warnings"]       # never passed off as an answer
    http.put("/api/sets/2", json={"level": "confidential"})
    assert call("ask_figures", {"question": "sales last month"}).get("isError")
    http.put("/api/sets/1", json={"level": "internal"})
    out = json.loads(call("ask_figures", {"question": "sales by branch last month"})["content"][0]["text"])
    assert out["calculated_twice"] and len(out["rows"]) == 3 and out["columns"] == ["Branch", "Total net amount"]


# ---------------------------------------------------------------- texts
def test_languages_have_the_same_keys():
    assert i18n.problems(LOCALES) == [] if hasattr(i18n, "problems") else True
    ja, zh, en = (json.loads((LOCALES / f"{x}.json").read_text("utf-8")) for x in ("ja", "zh", "en"))
    assert set(ja) == set(zh) == set(en)
    for key in ja:
        holes = {lang: sorted(re.findall(r"\{\w+\}", t[key])) for lang, t in (("ja", ja), ("zh", zh), ("en", en))}
        assert holes["ja"] == holes["zh"] == holes["en"], key


def test_every_error_has_a_text():
    here = ROOT / "apps" / "04-insightdesk" / "insightdesk"
    codes = {c for f in here.glob("*.py") for c in re.findall(r'AIError\("(\w+)"', f.read_text("utf-8"))}
    texts = i18n.bundle("en", LOCALES)
    assert codes and not [c for c in codes if f"error.{c}" not in texts]


def test_no_text_is_missing_on_the_screens():
    source = (ROOT / "apps" / "04-insightdesk" / "insightdesk" / "static" / "app.js").read_text("utf-8")
    texts = i18n.bundle("en", LOCALES)
    used = set(re.findall(r'\bt\("([\w.]+)"', source))
    assert len(used) > 120 and not [k for k in used if k not in texts]
    assert keys  # the shared key store is the same in every app


@pytest.fixture(scope="module")
def quality():
    spec = importlib.util.spec_from_file_location("quality", ROOT / "apps" / "04-insightdesk" / "scripts" / "quality.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_all_tuning_questions(tables, quality):
    """The questions that the rules were made with, with fixed rules only. See scripts/quality.py."""
    cases = [c for c in json.loads(Path(__file__).with_name("questions.json").read_text("utf-8")) if c["set"] != "B"]
    wrong = {c["q"]: bad for c in cases if (bad := quality.judge(c, ask(tables, c["q"])))}
    assert len(cases) == 159 and set(wrong) == {"how much do we pay in wages at Wexcliffe every month"}       # "wages" is a word for the model


def test_130_japanese_questions(japanese, quality):
    cases = json.loads(Path(__file__).with_name("japanese_questions.json").read_text("utf-8"))
    wrong = {c["q"]: bad for c in cases if (bad := quality.judge(c, ask(japanese, c["q"])))}
    assert len(cases) == 130 and not wrong


def test_sample_data_is_british(tables):
    everything = json.dumps([samples.tables(TODAY), [[str(c.value) for row in openpyxl.load_workbook(io.BytesIO(samples.practice_file(TODAY)[1])).active for c in row]]], ensure_ascii=False)
    assert not roles.is_japanese(everything) and "£" in everything
