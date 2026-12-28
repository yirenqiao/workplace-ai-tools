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

from ai_core import i18n, keys, periods
from ai_core.core import Core
from ai_core.errors import AIError
from insightdesk import calculate, cleaning, export, plan, report, samples, values
from insightdesk.app import LOCALES, create_app
from insightdesk.tables import Tables, metrics_for

ROOT = Path(__file__).resolve().parents[3]
TODAY = date(2026, 12, 22)


@pytest.fixture
def tables(home, monkeypatch):
    """The sample data as if today were 22 December 2026, whenever the tests run."""
    real = samples.tables
    monkeypatch.setattr(samples, "tables", lambda _today: real(TODAY))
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


def names(item):
    return {m["id"]: plan.metric_name(m) for m in item["metrics"]}


# ---------------------------------------------------------------- reading cells and files
@pytest.mark.parametrize("text, number", [("1,234", 1234), ("１２，３００円", 12300), ("▲500", -500), ("△1,000", -1000), ("(300)", -300), ("¥1,980", 1980), ("12.5%", .125), ("abc", None), ("090-1234-5678", None)])
def test_numbers_as_people_write_them(text, number):
    assert values.number(text) == number


@pytest.mark.parametrize("text, day", [("R8.11.3", "2026-11-03"), ("令和8年11月3日", "2026-11-03"), ("2026/11/3", "2026-11-03"), ("H31.4.30", "2019-04-30"), ("2026年2月30日", None), ("hello", None)])
def test_dates_as_people_write_them(text, day):
    assert values.day(text) == day


def test_printed_report_becomes_a_table():
    name, raw = samples.practice_file(TODAY)
    t = cleaning.clean(cleaning.read(name, raw)[0])
    assert [c["name"] for c in t["columns"]] == ["営業所", "日付", "得意先", "品目", "数量", "金額"] and len(t["rows"]) == 11
    assert t["rows"][2] == ["神戸営業所", "2026-11-12", "六甲ホテル", "ペーパータオル", 8, 36800]        # merged cell, Japanese date, wide digits
    wrong = [x for x in t["totals"] if any(not c["ok"] for c in x["cells"].values())]
    assert [x["label"] for x in wrong] == ["京都営業所 小計", "合計"] and wrong[0]["cells"]["金額"]["written"] - wrong[0]["cells"]["金額"]["added"] == 1000
    kept = cleaning.clean(cleaning.read(name, raw)[0], ["total"])
    assert len(kept["rows"]) == 15


def test_csv_in_shift_jis_and_files_that_are_no_tables():
    raw = "日付,店,金額\n2026/11/1,東京,\"1,000\"\n2026/11/2,大阪,900\n".encode("cp932")
    t = cleaning.clean(cleaning.read("売上.csv", raw)[0])
    assert t["rows"] == [["2026-11-01", "東京", 1000], ["2026-11-02", "大阪", 900]]
    for name, data, code in (("a.pdf", b"%PDF-1.4", "table_type"), ("a.csv", b"", "table_empty")):
        with pytest.raises(AIError) as e:
            cleaning.read(name, data)
        assert e.value.code == code


# ---------------------------------------------------------------- queries cannot change anything
@pytest.mark.parametrize("sql", ["DELETE FROM 売上明細", "DROP TABLE 売上明細", "UPDATE 売上明細 SET 金額=0", "INSERT INTO 売上明細 VALUES (1)", "PRAGMA journal_mode=DELETE", "ATTACH 'x.db' AS x", "SELECT 1; DELETE FROM 売上明細",
                                 "WITH a AS (SELECT 1) DELETE FROM 売上明細", "SELECT load_extension('x')", "SELECT * FROM sqlite_master", "SELECT readfile('/etc/passwd')", "/* SELECT */ VACUUM"])
def test_sql_is_read_only(tables, sql):
    before = len(rows_of(tables, "売上明細"))
    with pytest.raises(AIError) as e:
        tables.run(sql)
    assert e.value.code in ("sql_read_only", "sql_one", "sql_error")
    assert len(rows_of(tables, "売上明細")) == before


def test_endless_query_is_stopped(tables):
    start = time.monotonic()
    with pytest.raises(AIError) as e:
        tables.run("WITH RECURSIVE a(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM a) SELECT COUNT(*) FROM a", seconds=.5)
    assert e.value.code == "sql_slow" and time.monotonic() - start < 5


# ---------------------------------------------------------------- periods
@pytest.mark.parametrize("words, start, end", [
    ("先月", "2026-11-01", "2026-12-01"), ("今月", "2026-12-01", "2027-01-01"), ("先々月", "2026-10-01", "2026-11-01"), ("11月", "2026-11-01", "2026-12-01"), ("2026/11", "2026-11-01", "2026-12-01"), ("去年の12月", "2025-12-01", "2026-01-01"),
    ("今年度", "2026-04-01", "2027-04-01"), ("昨年度の下半期", "2025-10-01", "2026-04-01"), ("第2四半期", "2026-07-01", "2026-10-01"), ("3Q", "2026-10-01", "2027-01-01"), ("令和7年度", "2025-04-01", "2026-04-01"),
    ("直近半年", "2026-07-01", "2027-01-01"), ("過去3か月", "2026-10-01", "2027-01-01"), ("先週", "2026-12-14", "2026-12-21"), ("おととい", "2026-12-20", "2026-12-21"), ("11月上旬", "2026-11-01", "2026-11-11"),
    ("11月1日から15日まで", "2026-11-01", "2026-11-16"), ("4〜6月", "2026-04-01", "2026-07-01"), ("去年の10月から今年の3月まで", "2025-10-01", "2026-04-01"), ("10月と11月", "2026-10-01", "2026-12-01"), ("年初から", "2026-01-01", "2026-12-23"),
    ("今年度に入って", "2026-04-01", "2026-12-23"), ("去年と今年", "2025-01-01", "2027-01-01"), ("11月の売上を前年と比べて", "2026-11-01", "2026-12-01")])
def test_periods(words, start, end):
    found = periods.find(words, TODAY)
    assert (found["start"], found["end"]) == (start, end)


def test_business_year_can_start_in_another_month():
    assert periods.find("今年度", TODAY, 1)["start"] == "2026-01-01" and periods.find("今年度", TODAY, 10)["start"] == "2026-10-01"


def test_comparison_uses_the_same_days():
    month = {"start": "2026-11-01", "end": "2026-12-01"}
    assert periods.shifted(month, "previous") == {"start": "2026-10-01", "end": "2026-11-01"}
    unfinished = {"start": "2026-12-01", "end": "2026-12-23"}
    assert periods.shifted(unfinished, "previous") == {"start": "2026-11-01", "end": "2026-11-23"}
    assert periods.shifted(unfinished, "prev_year") == {"start": "2025-12-01", "end": "2025-12-23"}
    assert periods.shifted({"start": "2026-03-01", "end": "2026-03-31"}, "previous") == {"start": "2026-02-01", "end": "2026-03-01"}


# ---------------------------------------------------------------- questions, without AI
@pytest.mark.parametrize("question, metric, by, filters, compare, order, top", [
    ("先月の売上を支店ごとに", "sum:金額", ["支店"], {}, "", "desc", 0), ("お客さん別のもうけを多い順に", "own:粗利", ["顧客"], {}, "", "desc", 0), ("11月、大阪で一番売れた商品は？", "sum:金額", ["商品"], {"支店": ["大阪支店"]}, "", "desc", 0),
    ("営業さんごとの件数、下から3人", "count", ["担当者"], {}, "", "asc", 3), ("洗剤の売上の推移を今年度で", "sum:金額", ["month"], {"商品分類": ["洗剤"]}, "", "group", 0), ("先月、前年と比べて減った顧客は？", "sum:金額", ["顧客"], {}, "prev_year", "down", 0),
    ("東京と大阪の先月の粗利率を比べて", "own:粗利率", ["支店"], {"支店": ["東京支店", "大阪支店"]}, "", "desc", 0), ("東京と大阪を合わせた先月の売上", "sum:金額", [], {"支店": ["東京支店", "大阪支店"]}, "", "desc", 0),
    ("一番売上がよかった月はいつ", "sum:金額", ["month"], {}, "", "group", 0), ("sales by branch last month", "sum:金額", ["支店"], {}, "", "desc", 0), ("上个月各分店的销售额", "sum:金額", ["支店"], {}, "", "desc", 0),
    ("上个月的销售额，按分店与去年比较", "sum:金額", ["支店"], {}, "prev_year", "desc", 0), ("上个月各分店的销售额，与去年同期相比", "sum:金額", ["支店"], {}, "prev_year", "desc", 0),
    ("経費を費目ごとに、今年度", "sum:金額", ["費目"], {}, "", "desc", 0), ("木村さんの先月の売上", "sum:金額", [], {"担当者": ["木村 拓海"]}, "", "desc", 0)])
def test_rules_read_a_question(tables, question, metric, by, filters, compare, order, top):
    made = plan.make(None, question, tables, TODAY, use_ai=False)
    p = made["plan"]
    assert made["made_by"] == "rules" and p["metrics"][0] == metric and [b["grain"] or b["column"] for b in p["by"]] == by
    assert {f["column"]: f["value"] for f in p["filters"]} == filters and (p["compare"], p["order"], p["top"]) == (compare, order, top)
    assert not [n for n in made["notes"] if n["code"] == "unused"], made["notes"]


@pytest.mark.parametrize("lang", ["ja", "zh", "en"])
def test_the_examples_on_the_first_page_are_read_completely(tables, lang):
    texts = json.loads((Path(plan.__file__).parent / "locales" / f"{lang}.json").read_text(encoding="utf-8"))
    for n in (1, 2, 3):
        made = plan.make(None, texts[f"ask.example_{n}"], tables, TODAY, use_ai=False)
        assert not [x for x in made["notes"] if x["code"] == "unused"], (texts[f"ask.example_{n}"], made["notes"])


def test_leaving_out_and_limits(tables):
    p = plan.make(None, "大阪支店以外で、10万円以上の取引は先月何件？", tables, TODAY, use_ai=False)["plan"]
    assert {(f["column"], f["op"], tuple(f["value"])) for f in p["filters"]} == {("支店", "not", ("大阪支店",)), ("金額", "gte", (100000,))} and p["metrics"] == ["count"]


@pytest.mark.parametrize("question, word", [("在庫が少ない商品は？", "在庫"), ("天気がよかった日の売上", "天気"), ("クレームの件数を支店別に", "クレーム"), ("来月の売上予測", "予測"), ("支店ごとの原価率", "原価率"), ("先月の売上を部門別に、経費明細で", "売上")])
def test_what_the_data_does_not_have_is_said(tables, question, word):
    notes = plan.make(None, question, tables, TODAY, use_ai=False)["notes"]
    assert any(word in "".join(n.get("words", [])) for n in notes), notes


# ---------------------------------------------------------------- questions, with a model: only for words the rules do not know
def test_model_reads_unknown_words_and_they_are_learned(tables, core, model):
    model("qwen3.5-4b")
    ready(core)
    made = plan.make(core.gateway, "運送代を売り場べつに見せて", tables, TODAY, set_id=2)
    assert made["made_by"] == "ai" and {m["word"]: m["by"] for m in made["meanings"]}.get("運送代") == "ai"
    assert {"column": "費目", "op": "is", "value": ["配送費"]} in made["plan"]["filters"]
    other = plan.make(core.gateway, "先月の運送代は？", tables, TODAY)       # nobody said which table: the word itself does
    assert other["set"] == "経費明細" and other["plan"]["filters"]
    tables.learn(2, "運送代", {"filter": {"column": "費目", "op": "is", "value": ["配送費"]}})
    core.runtime.stop()
    again = plan.make(core.gateway, "運送代を教えて", tables, TODAY)
    assert again["set"] == "経費明細" and again["made_by"] == "rules" and again["meanings"][0]["by"] == "dictionary" and again["plan"]["filters"]
    absent = plan.make(None, "在庫の金額", tables, TODAY, use_ai=False)
    assert absent["plan"]["metrics"] == ["sum:金額"]


def test_known_words_never_reach_the_model(tables, core, model, monkeypatch):
    monkeypatch.setattr(core.gateway, "text", lambda *a, **k: pytest.fail("the model was asked"))
    assert plan.make(core.gateway, "先月の売上を支店ごとに", tables, TODAY)["made_by"] == "rules"


def test_model_gets_no_rows_and_stays_inside(tables, core, monkeypatch):
    sent = []

    def text(messages, feature, **options):
        sent.append((messages, options))
        words = options["schema"]["required"]
        return json.dumps({w: options["schema"]["properties"][w]["enum"][-1] for w in words}), {"model": "x"}
    monkeypatch.setattr(core.gateway, "text", text)
    made = plan.make(core.gateway, "在庫が少ない商品は？", tables, TODAY)
    assert {"code": "not_in_data", "word": "在庫"} in made["notes"]
    (messages, options), = sent
    assert options["local_only"] and options["floor"] == "confidential"
    everything = json.dumps(messages, ensure_ascii=False)
    assert "S1" not in everything and not re.search(r"\d{4}-\d\d-\d\d", everything) and "11564500" not in everything


def test_without_a_model_the_question_still_works(tables, core):
    made = plan.make(core.gateway, "在庫が少ない商品は？", tables, TODAY)
    codes = [n["code"] for n in made["notes"]]
    assert "no_ai" in codes and "unused" in codes and made["plan"]["by"][0]["column"] == "商品"


def test_a_plan_from_outside_is_checked(tables):
    item = tables.get(1)
    p = plan.check({"metrics": ["sum:給与"], "by": [{"column": "x", "grain": ""}, {"column": "日付", "grain": "century"}], "filters": [{"column": "支店", "op": "; DROP", "value": ["a"]}], "period": None, "compare": "x", "order": "x", "top": -3}, item)
    assert p["metrics"] == ["sum:金額"] and p["filters"] == [] and p["period"] is None and p["compare"] == "" and p["top"] == 0
    with pytest.raises(AIError):
        plan.check({"metrics": ["count"], "period": {"start": "a", "end": "b"}}, item)
    evil = plan.check({"metrics": ["count"], "by": [], "filters": [{"column": "顧客", "op": "is", "value": ["x' OR '1'='1"]}]}, item)
    assert calculate.run(evil, item, tables, names(item))["total"][0] in (0, None)


# ---------------------------------------------------------------- the calculation
def test_result_against_a_third_calculation(tables):
    """Written here once more in the simplest way, so that SQL and its check cannot be wrong together."""
    item = tables.get(1)
    p = plan.make(None, "先月の売上を支店ごとに前年と比べて", tables, TODAY, use_ai=False)["plan"]
    r = calculate.run(p, item, tables, names(item))
    now, before = defaultdict(int), defaultdict(int)
    for row in rows_of(tables, "売上明細"):
        if row["日付"].startswith("2026-11"):
            now[row["支店"]] += row["金額"]
        if row["日付"].startswith("2025-11"):
            before[row["支店"]] += row["金額"]
    assert {x["key"][0]: x["values"][0] for x in r["rows"]} == now and {x["key"][0]: x["before"][0] for x in r["rows"]} == before
    assert r["total"][0] == sum(now.values()) and r["total_before"][0] == sum(before.values()) and r["check"]["ok"]


@pytest.mark.parametrize("metric", ["own:粗利", "own:粗利率", "own:平均単価", "own:客単価", "avg:数量", "distinct:顧客", "count"])
@pytest.mark.parametrize("by", [[], [{"column": "商品", "grain": ""}], [{"column": "日付", "grain": "week"}, {"column": "支店", "grain": ""}], [{"column": "日付", "grain": "quarter"}]])
def test_every_metric_is_right_twice(tables, metric, by):
    item = tables.get(1)
    p = plan.check({"metrics": [metric], "by": by, "period": {"start": "2026-07-01", "end": "2026-12-01"}, "compare": "previous", "order": "group" if by else "desc"}, item)
    r = calculate.run(p, item, tables, names(item))
    assert r["check"]["ok"] and r["rows"]


def test_a_wrong_sql_is_noticed(tables, monkeypatch):
    item = tables.get(1)
    real = calculate.build_sql
    monkeypatch.setattr(calculate, "build_sql", lambda *a, **k: real(*a, **k).replace("< '2026-12-01'", "< '2026-11-30'"))
    p = plan.make(None, "先月の売上を支店ごとに", tables, TODAY, use_ai=False)["plan"]
    r = calculate.run(p, item, tables, names(item))
    assert r["check"]["ok"] is False and r["check"]["wrong"]


def test_excel_result_adds_up_by_formula(tables):
    item = tables.get(1)
    p = plan.make(None, "先月の売上を支店ごとに前年と比べて", tables, TODAY, use_ai=False)["plan"]
    r = calculate.run(p, item, tables, names(item))
    sheet = openpyxl.load_workbook(io.BytesIO(export.result_file(r, p, "ja", LOCALES))).worksheets[0]
    assert sheet["B6"].value == "=SUM(B2:B5)" and sheet["D2"].value == "=B2-C2" and sum(sheet[f"B{i}"].value for i in range(2, 6)) == r["total"][0]
    assert export._safe("=HYPERLINK(1)") == "'=HYPERLINK(1)"


# ---------------------------------------------------------------- monthly report
@pytest.fixture
def reports(tables, core):
    return report.Reports(core, tables, LOCALES)


def test_report_finds_what_happened(reports):
    d = reports.create(1, "2026-11", "ja", TODAY, 4)["data"]
    assert d["check"]["ok"] and d["check"]["groups"] > 100
    assert d["drivers"][0]["path"] == [{"column": "顧客", "value": "なにわ清掃サービス"}]
    assert {(m["kind"], m["name"]) for m in d["movers"]} == {("gone", "なにわ清掃サービス"), ("new", "博多フードサービス")}
    doubts = {x["code"]: x for x in d["doubts"]}
    assert set(doubts) == {"twice", "unusual", "blank"} and doubts["twice"]["count"] == 3 and doubts["unusual"]["value"] == 80 and doubts["blank"]["column"] == "担当者"
    assert d["kpis"][0]["value"] == sum(b["value"] for b in d["breakdowns"][0]["rows"])


def test_costs_name_the_kind_that_rose(reports):
    d = reports.create(2, "2026-11", "ja", TODAY, 4)["data"]
    assert d["drivers"][0]["path"] == [{"column": "費目", "value": "配送費"}] and any(len(x["path"]) == 2 for x in d["drivers"])


def test_month_that_is_not_over_is_compared_fairly(reports, tables):
    d = reports.create(1, "2026-12", "ja", TODAY, 4)["data"]
    assert d["until"] and d["doubts"][0]["code"] == "not_over" and not [m for m in d["movers"] if m["kind"] == "gone"]
    same_days = sum(r["金額"] for r in rows_of(tables, "売上明細") if f"2026-11-01" <= r["日付"] <= f"2026-11-{d['until']:02d}")
    assert d["kpis"][0]["previous"] == same_days and f"{d['until']}日まで" in d["facts"][0]


def test_report_needs_a_month_with_data(reports):
    for month, code in (("2024-01", "report_no_rows"), ("2026-13", "bad_input"), ("x", "bad_input")):
        with pytest.raises(AIError) as e:
            reports.create(1, month, "ja", TODAY, 4)
        assert e.value.code == code


def test_ai_text_is_checked_against_the_facts(reports, core, model, monkeypatch):
    monkeypatch.setenv("FAKE_LLAMA", "wrong")
    model("qwen3.5-4b")
    ready(core)
    r = reports.create(1, "2026-11", "ja", TODAY, 4)
    assert r["state"] == "figures" and r["data"]["summary"]
    d = reports.write(r["id"])["data"]
    assert [x["why"] for x in d["dropped"]] == ["number"] and "98,765,432" in d["dropped"][0]["numbers"][0]
    assert d["summary"] and all("98,765" not in s["text"] and s["facts"] for s in d["summary"]) and d["guesses"]


@pytest.mark.parametrize("text, facts, kept", [
    ("売上は11,564,500円で、前月より6.1%減りました。", [1], True), ("売上は11,564,500円で、前月より6.1%増えました。", [1], False), ("売上は11,564,501円でした。", [1], False), ("売上は好調でした。", [], False), ("粗利率は33.0%でした。", [1], True),
    ("東京支店の人件費が63%を占めました。", [3, 4], False), ("顧客「山田商事」は0円になりました（[5]事実）。", [5], True), ("件数は0件でした。", [1], False), ("東京支店が5,475,400円で、いちばん多くなりました。", [1], True)])
def test_sentences_of_the_model(core, monkeypatch, text, facts, kept):
    lines = ["2026年11月の金額の合計は11,564,500円。前月は12,311,030円で、6.1%減った。", "2026年11月の粗利率は33.0%。", "部門では「東京支店」がいちばん多く5,475,400円（全体の31%）。", "費目では「人件費」がいちばん多く11,225,700円（全体の63%）。", "顧客「山田商事」は、この月はゼロになった。"]
    monkeypatch.setattr(core.gateway, "text", lambda *a, **k: (json.dumps({"summary": [{"text": text, "facts": facts}], "guesses": [{"text": "売上が5%減る可能性があります。", "check": "a"}]}), {"model": "x"}))
    out = report.write(core, {"level": "internal"}, lines, "ja")
    assert bool(out["summary"]) is kept and bool(out["dropped"]) is not kept and out["guesses"] == []       # a guess must not bring its own numbers


def test_text_in_the_wrong_language_is_left_out(core, monkeypatch):
    lines = ["2026年11月的金額合计为11,564,500日元。", "顧客“なにわ清掃サービス”比上月减少2,354,000日元。"]
    out = {"summary": [{"text": "金額の合計は11,564,500円でした。", "facts": [1]}, {"text": "顧客“なにわ清掃サービス”减少了2,354,000日元。", "facts": [2]}],
           "guesses": [{"text": "なにわ清掃サービス可能换到了别的公司。", "check": "询问负责人"}, {"text": "値上げの影響です。", "check": "聞く"}]}
    monkeypatch.setattr(core.gateway, "text", lambda *a, **k: (json.dumps(out), {"model": "x"}))
    seen = report.write(core, {"level": "internal"}, lines, "zh")
    assert [s["facts"] for s in seen["summary"]] == [[2]] and [d["why"] for d in seen["dropped"]] == ["language"] and len(seen["guesses"]) == 1


def test_invented_causes_and_cut_sentences_are_left_out(core, monkeypatch):
    lines = ["2026年11月の金額の合計は11,564,500円。", "2026年11月の客単価は428,315円。", "商品「床用ワックス 18L」が前月より1,225,000円減った。"]
    out = {"summary": [{"text": "客単価428,315円は、「床用ワックス 18L」の減少が要因です。", "facts": [2, 3]}, {"text": "「床用ワックス 18L」が1,225,000円減ったことが、減少の要因です。", "facts": [1, 3]}, {"text": "金額の合計は11,564,500円で、", "facts": [1]}], "guesses": []}
    monkeypatch.setattr(core.gateway, "text", lambda *a, **k: (json.dumps(out), {"model": "x"}))
    seen = report.write(core, {"level": "internal"}, lines, "ja", 2)
    assert [d["why"] for d in seen["dropped"]] == ["mixed", "cut"] and len(seen["summary"]) == 1


def test_report_without_ai_edit_and_confirm(reports):
    r = reports.create(1, "2026-11", "ja", TODAY, 4)
    r = reports.write(r["id"])
    assert r["state"] == "figures" and r["data"]["note"] and len(r["data"]["summary"]) >= 3
    kept = r["data"]["summary"][0]["text"]
    r = reports.edit(r["id"], [kept, "来月は新しい顧客に力を入れます。", " "], [], True)
    assert [bool(s.get("edited")) for s in r["data"]["summary"]] == [False, True] and r["confirmed"]
    r = reports.edit(r["id"], [kept, "来月は12,345,678円を目標にします。"], None, None)
    assert r["data"]["summary"][1]["unknown"] and "unknown" not in r["data"]["summary"][0]


def test_report_excel_has_formulas(reports):
    r = reports.create(1, "2026-11", "ja", TODAY, 4)
    book = openpyxl.load_workbook(io.BytesIO(export.report_file(r, LOCALES)))
    assert book["数字"]["D2"].value.startswith("=IF(") and book["支店"]["D2"].value == "=B2-C2"
    last = book["支店"].max_row
    assert book["支店"][f"B{last}"].value == f"=SUM(B2:B{last - 1})"


def test_other_languages_get_their_own_facts(reports):
    for lang, word in (("zh", "合计"), ("en", "Total")):
        d = reports.create(1, "2026-11", lang, TODAY, 4)["data"]
        assert word in d["facts"][0] and len(d["facts"]) == len(reports.create(1, "2026-11", "ja", TODAY, 4)["data"]["facts"])


# ---------------------------------------------------------------- tables
def test_append_next_month(tables):
    columns = [{"name": "日付", "kind": "date"}, {"name": "店", "kind": "text"}, {"name": "金額", "kind": "number"}]
    item = tables.add("店舗", columns, [["2026-10-01", "東京", 100]], {})
    more = tables.append(item["id"], [columns[2], columns[0], columns[1]], [[200, "2026-11-01", "東京"], [100, "2026-10-01", "東京"]], {})
    assert more["rows"] == 3 and more["info"]["notes"][0] == {"code": "already", "count": 1} and rows_of(tables, "店舗")[1] == {"日付": "2026-11-01", "店": "東京", "金額": 200}
    with pytest.raises(AIError) as e:
        tables.append(item["id"], columns, [["2026-11-01", "東京", 200]], {})
    assert e.value.code == "append_twice"
    with pytest.raises(AIError) as e:
        tables.append(item["id"], columns[:2], [["2026-11-01", "東京"]], {})
    assert e.value.code == "append_columns"


def test_odd_table_names_are_safe(tables):
    item = tables.add('a"; DROP TABLE 売上明細; --', [{"name": 'x"y', "kind": "number"}], [[1]], {})
    assert tables.preview(item) == [(1,)] and len(rows_of(tables, "売上明細")) > 8000
    assert tables.add("売上明細", [{"name": "a", "kind": "number"}], [[1]], {})["name"] == "売上明細_2"


def test_deleted_table_leaves_nothing(tables):
    tables.learn(1, "上物", {"by": "商品"})
    tables.save("x", 1, {"metrics": []})
    tables.delete(1)
    assert tables.saved() == [] and tables.words(1) == {}
    with sqlite3.connect(tables.data) as db:
        assert "売上明細" not in [r[0] for r in db.execute("SELECT name FROM sqlite_master")]


def test_own_metric(tables):
    item = tables.get(1)
    good = [*item["metrics"], {"id": "own:値引き", "name": "値引き", "kind": "ratio", "a": {"agg": "sum", "column": "金額"}, "b": {"agg": "count", "column": ""}, "format": "yen"}]
    item = tables.update(1, metrics=good)
    p = plan.make(None, "先月の値引きを支店別に", tables, TODAY, use_ai=False)["plan"]
    assert p["metrics"] == ["own:値引き"] and calculate.run(p, item, tables, names(item))["check"]["ok"]
    with pytest.raises(AIError):
        tables.update(1, metrics=[{"id": "x", "name": "x", "kind": "ratio", "a": {"agg": "sum", "column": "ない列"}, "b": {"agg": "count"}, "format": "yen"}])


def test_metrics_do_not_add_up_prices():
    ids = [m["id"] for m in metrics_for([{"name": n, "kind": "number"} for n in ("単価", "金額", "原価", "年齢")])]
    assert "sum:金額" in ids and "sum:原価" in ids and "sum:単価" not in ids and "sum:年齢" not in ids


# ---------------------------------------------------------------- over HTTP
def test_question_to_saving(http):
    made = http.post("/api/plan", json={"question": "先月の売上を支店ごとに"}).json()
    r = http.post("/api/run", json={"plan": made["plan"]}).json()
    assert r["check"]["ok"] and len(r["rows"]) == 4 and r["metrics"][0]["name"] == "金額の合計"
    assert http.post("/api/run", json={"plan": made["plan"], "lang": "en"}).json()["metrics"][0]["name"] == "Total 金額"
    for _ in range(2):
        http.post("/api/useful", json={"id": made["id"]})
    month = date.today().strftime("%Y-%m")
    assert http.get(f"/core/savings?month={month}").json()["minutes"] == 10
    http.post("/api/useful", json={"id": made["id"], "useful": False})
    assert http.get(f"/core/savings?month={month}").json()["minutes"] == 0
    assert http.post("/api/export", json={"plan": made["plan"]}).content[:2] == b"PK"
    http.post("/api/saved", json={"name": "支店別", "plan": made["plan"]})
    assert http.get("/api/saved").json()[0]["name"] == "支店別"
    last = periods.add_months(date.today().replace(day=1), -1).strftime("%Y-%m")
    rep = http.post("/api/reports", json={"set_id": made["plan"]["set_id"], "month": last}).json()
    assert rep["data"]["extra"][0]["name"] == "支店別"
    assert http.put(f"/api/reports/{rep['id']}", json={"confirmed": True}).json()["minutes"] == 60
    assert http.get(f"/api/reports/{rep['id']}/file.xlsx").content[:2] == b"PK"


def test_confirming_teaches_the_word(http):
    p = http.post("/api/plan", json={"question": "先月の売上"}).json()["plan"]
    target = {"filter": {"column": "支店", "op": "is", "value": ["大阪支店"]}}
    http.post("/api/run", json={"plan": p, "meanings": [{"word": "浪速", "by": "ai", "target": target}, {"word": "x", "by": "ai", "target": {"by": "ない列"}}]})
    assert http.get("/api/sets/1").json()["words"] == {"浪速": target}
    made = http.post("/api/plan", json={"question": "浪速の先月の売上"}).json()
    assert made["made_by"] == "rules" and made["plan"]["filters"] == [target["filter"]]
    assert http.put("/api/sets/1/words", json={"word": "浪速", "target": None}).json() == {}
    assert http.put("/api/sets/1/words", json={"word": "浪速", "target": {"by": "ない列"}}).status_code == 400


def test_file_to_table(http):
    view = http.post("/api/practice").json()
    assert view["count"] == 11 and any(not c["ok"] for x in view["totals"] for c in x["cells"].values())
    kept = http.post(f"/api/files/{view['token']}/clean", json={"skip": ["total"]}).json()
    assert kept["count"] == 15
    item = http.post(f"/api/files/{view['token']}/store", json={"name": "営業所"}).json()
    assert item["rows"] == 11 and http.post(f"/api/files/{view['token']}/store", json={}).status_code == 404
    again = http.post("/api/files", files={"file": ("b.xlsx", http.get("/api/practice.xlsx").content)}).json()
    assert again["same"] == [{"id": item["id"], "name": "営業所"}]
    twice = http.post(f"/api/files/{again['token']}/store", json={"append_to": item["id"]})
    assert twice.json()["error"]["code"] == "append_twice"
    assert http.post("/api/files", files={"file": ("a.exe", b"MZ")}).json()["error"]["code"] == "table_type"


def test_changed_sql_and_reset(http):
    r = http.post("/api/sql", json={"sql": 'SELECT 支店, COUNT(*) AS 件 FROM "売上明細" GROUP BY 1'}).json()
    assert r["columns"] == ["支店", "件"] and len(r["rows"]) == 4
    assert http.post("/api/sql", json={"sql": "DELETE FROM 売上明細"}).status_code == 400
    http.delete("/api/samples")
    assert http.get("/api/sets").json() == [] and http.post("/api/plan", json={"question": "売上"}).json()["error"]["code"] == "set_none"
    http.post("/api/samples?reset=true")
    assert [s["name"] for s in http.get("/api/sets").json()] == ["売上明細", "経費明細"]


def test_fiscal_year_setting(http):
    http.put("/core/settings", json={"fiscal_start": 1})
    assert http.post("/api/plan", json={"question": "今年度の売上"}).json()["plan"]["period"]["start"].endswith("-01-01")
    assert http.put("/core/settings", json={"fiscal_start": 13}).status_code == 400


def test_mcp_gives_figures_but_no_confidential_table(http):
    def call(tool, arguments):
        body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": arguments}}
        return http.post("/mcp/", json=body, headers={"Accept": "application/json, text/event-stream"}).json()["result"]
    assert "売上明細" not in json.dumps(call("list_tables", {}), ensure_ascii=False)       # sales are confidential from the start
    costs = json.loads(call("ask_figures", {"question": "先月の売上"})["content"][0]["text"])
    assert costs["table"] == "経費明細" and {"code": "unused", "words": ["売上"]} in costs["warnings"]       # never passed off as an answer
    http.put("/api/sets/2", json={"level": "confidential"})
    assert call("ask_figures", {"question": "先月の売上"}).get("isError")
    http.put("/api/sets/1", json={"level": "internal"})
    out = json.loads(call("ask_figures", {"question": "先月の売上を支店ごとに"})["content"][0]["text"])
    assert out["calculated_twice"] and len(out["rows"]) == 4 and out["columns"] == ["支店", "金額の合計"]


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
    texts = i18n.bundle("ja", LOCALES)
    assert codes and not [c for c in codes if f"error.{c}" not in texts]


def test_no_text_is_missing_on_the_screens():
    source = (ROOT / "apps" / "04-insightdesk" / "insightdesk" / "static" / "app.js").read_text("utf-8")
    texts = i18n.bundle("ja", LOCALES)
    used = set(re.findall(r'\bt\("([\w.]+)"', source))
    assert len(used) > 120 and not [k for k in used if k not in texts]
    assert keys  # the shared key store is the same in every app


def test_130_questions(tables):
    """The whole collection, with fixed rules only. See scripts/quality.py."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("quality", ROOT / "apps" / "04-insightdesk" / "scripts" / "quality.py")
    quality = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(quality)
    cases = json.loads(Path(__file__).with_name("questions.json").read_text("utf-8"))
    wrong = {c["q"]: bad for c in cases if (bad := quality.judge(c, plan.make(None, c["q"], tables, TODAY, use_ai=False)))}
    assert len(cases) == 130 and not wrong
