"""Reading, calculating, finding, writing, checking. No model and no browser needed."""
import csv
import io
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from datastory import calc, find, page, read, samples, when, write
from datastory.check import Checker, base_unit
from datastory.words import LOCALES, words

TABLES = Path(__file__).parent / "tables"
LANGS = sorted(p.stem for p in LOCALES.glob("*.json"))


def cube(text, name="t.csv", lang="ja", **change):
    raw = text if isinstance(text, bytes) else text.encode()
    w = words(lang)
    table = read.clean(read.sheets(name, raw)[0])
    return calc.Cube(table, calc.guess(table, w("calc.money"), name) | change, w("calc.count"), w("calc.count_unit"), w("calc.group"), w("calc.value"))


def book(rows, merge=()):
    import openpyxl
    b = openpyxl.Workbook()
    for r in rows:
        b.active.append(r)
    for m in merge:
        b.active.merge_cells(m)
    out = io.BytesIO()
    b.save(out)
    return out.getvalue()


SHOPS = "年度,店,売上（万円）,客数（人）\n" + "\n".join(f"{y}年度,{s},{v},{n}" for y, row in {
    2021: ((400, 900), (300, 800), (200, 500)), 2022: ((410, 890), (310, 790), (230, 480)), 2023: ((405, 880), (150, 400), (290, 470)), 2024: ((420, 870), (140, 390), (350, 460))}.items() for s, (v, n) in zip(("東店", "西店", "南店"), row))


# ---------------------------------------------------------------- periods and cells
@pytest.mark.parametrize("text, key", [("2024年4月", "2024-04"), ("令和6年度", "FY2024"), ("令和元年度", "FY2019"), ("H30年度", "FY2018"), ("2024/04", "2024-04"), ("2024-04-01", "2024-04-01"), ("Apr 2024", "2024-04"), ("FY2024", "FY2024"), ("2024年度第1四半期", "FY2024-Q1"),
                                       ("Q3 2023", "2023-Q3"), ("2023年度1月", "2024-01"), ("4月", "M04"), ("202404", "2024-04"), (2024, "2024"), ("２０２４年度", "FY2024"), ("東京", None), ("12,000", None), ("1234", None)])
def test_periods(text, key):
    assert when.period(text) == key


def test_periods_know_their_length():
    assert when.end("FY2024").isoformat() == "2025-04-01" and when.start("FY2024-Q4").isoformat() == "2025-01-01" and when.end("2024-12").isoformat() == "2025-01-01"
    assert [m[2] for m in when.mentions("2023年度から2024年4月、前年11月まで")] == ["FY2023", "2024-04", "M11"]


def test_reading_keeps_the_place_of_every_cell():
    raw = book([["店舗別 来客数（架空）"], ["単位：人", None, None, None], ["店", "2022年度", "2023年度", "2024年度"], ["東店", "１，２００", 1300, 1400], ["西店", 800, 700, "－"], [], ["南店", 500, 510, 530], ["合計", 2500, 2510, 1930], ["※臨時休業を含む"]])
    table = read.clean(read.sheets("a.xlsx", raw)[0])
    assert [r for r, _ in table["rows"]] == [3, 4, 6] and table["unit"] == "人" and table["notes"] == ["※臨時休業を含む"]
    assert table["totals"] == [{"label": "合計", "row": 8, "wrong": []}] and table["fixes"]["number"]["count"] == 1
    q = calc.Cube(table, calc.guess(table))
    x = find.val(0, [0, 0], {"0": [q.dims[0]["groups"].index("東店")]})
    assert q.value(x) == 1200 and page.ranges(q, 0, q.cells_of(x)) == "B4"
    assert q.value(find.val(0, [2, 2])) == 1930 and page.ranges(q, 0, q.cells_of(find.val(0, [2, 2]))) == "D4, D7"          # the dash is no zero, the blank row stays counted


def test_wrong_total_is_told():
    table = read.clean(read.sheets("a.csv", "店,2023年度,2024年度\n東,10,20\n西,30,40\n合計,40,99\n".encode())[0])
    assert table["totals"][0]["wrong"] == [{"column": "2024年度", "written": 99, "added": 60}]


def test_two_rows_of_headings():
    raw = book([["店", "2023年度", None, "2024年度", None], [None, "売上", "客数", "売上", "客数"], ["東", 10, 1, 20, 2], ["西", 30, 3, 40, 4], ["南", 5, 1, 6, 1]], ["A1:A2", "B1:C1", "D1:E1"])
    q = cube(raw, "a.xlsx")
    assert [m["name"] for m in q.measures] == ["売上", "客数"] and q.times == ["FY2023", "FY2024"] and q.value(find.val(1, [1, 1])) == 7


def test_cp932_and_groups_as_columns():
    q = cube("年月,東店,西店,南店\n2024年1月,1,2,3\n2024年2月,4,5,6\n2024年3月,7,8,9\n".encode("cp932"))
    assert q.config["layout"] == "groups" and q.dims[0]["groups"] == ["南店", "西店", "東店"] and q.value(find.val(0, [1, 1])) == 15


def test_unfinished_month_is_left_out():
    rows = [f"2024-{m:02d}-{d:02d},A,{10 + d}" for m in range(1, 7) for d in range(1, 29 if m < 6 else 9)]
    q = cube("日付,店,数\n" + "\n".join(rows))
    assert q.times[-1] == "2024-05" and q.notes[0]["code"] == "partial" and q.notes[0]["until"] == "2024-06-08"


def test_a_total_in_disguise_does_not_count():
    q = cube("年,区,件数\n" + "\n".join(f"{y},{g},{v}" for y in range(2018, 2024) for g, v in (("北", 10 + y % 7), ("南", 20), ("東", 5), ("市全体", 35 + y % 7))))
    assert "市全体" not in q.dims[0]["groups"] and q.notes[0] == {"code": "whole", "group": "市全体"}


def test_missing_month_is_a_gap():
    q = cube("年月,数\n2024-01,1\n2024-02,2\n2024-04,4\n2024-05,5\n")
    assert q.times == ["2024-01", "2024-02", "2024-03", "2024-04", "2024-05"] and q.line(0)[2] is None


@pytest.mark.parametrize("name, unit, agg", [("売上", "円", "sum"), ("不良率", "%", "mean"), ("人口", "人", "last"), ("平均単価", "円", "mean"), ("crates", "", "sum"), ("Members", "", "last"), ("気温", "℃", "mean")])
def test_how_numbers_are_combined(name, unit, agg):
    assert calc._agg(name, unit) == agg


@pytest.mark.parametrize("name, raw, code", [("a.docx", b"x", "table_type"), ("a.xlsx", b"PK\x03\x04broken", "doc_broken"), ("a.csv", b"", "table_empty"), ("a.csv", b"only one line", "table_empty")])
def test_files_that_are_no_table(name, raw, code):
    with pytest.raises(Exception) as e:
        read.sheets(name, raw)
    assert e.value.code == code


# ---------------------------------------------------------------- calculating
def test_expressions():
    q = cube(SHOPS)
    g = q.dims[0]["groups"].index
    v = lambda t, *s: find.val(0, t, {"0": [g(x) for x in s]} if s else {})          # noqa: E731
    assert q.value(v([0, 0])) == 900 and q.value(find.two("pct", v([3, 3]), v([0, 0]))) == pytest.approx(10 / 900 * 100)
    assert q.value(find.two("share", v([3, 3], "南店"), v([3, 3]))) == pytest.approx(350 / 910 * 100) and q.value(find.per(0, [0, 3], {"0": [g("東店")]})) == pytest.approx(1635 / 4)
    assert q.value({"op": "rank", "m": 0, "dim": 0, "t": [3, 3], "d": {"0": [g("南店")]}}) == 2
    assert q.value({"op": "streak", "m": 0, "t": [0, 3], "d": {"0": [g("南店")]}}) == 3 and q.value({"op": "n", "of": "groups", "m": 0, "dim": 0}) == 3
    assert q.value(find.two("pct", v([3, 3]), {"op": "val", "m": 0, "t": [9, 9], "d": {}})) is None


def test_story_of_the_shops():
    q, w = cube(SHOPS), words("ja")
    s = write.compose(q, w)
    heads = " ".join(c["head"] for c in s["chapters"] if c["on"])
    assert "西店だけが、減っていた" in heads and "南店が、2023年度に西店を上回った" in heads
    assert all(2 <= len(c["steps"]) <= 4 for c in s["chapters"])
    assert not re.search(r"\{\w+\}", json.dumps(s, ensure_ascii=False))


# ---------------------------------------------------------------- checking a sentence
@pytest.mark.parametrize("text, status", [
    ("2024年度の西店の売上は140万円だった。", "ok"), ("2024年度の西店の売上は155万円だった。", "value"), ("2024年度の西店の売上は150万円だった。", "period"), ("2024年度の東店の売上は140万円だった。", "subject"), ("2023年度の西店の売上は140万円だった。", "period"),
    ("西店の売上は、2023年度に前の年度より51.6%減った。", "ok"), ("西店の売上は、2023年度に前の年度より51.6%増えた。", "direction"), ("2024年度の西店の売上は14万円だった。", "unit"), ("西店の売上は、2023年度に前の年度より51.6ポイント減った。", "unit"),
    ("2024年度の売上は、3店合わせて910万円。", "ok"), ("2024年度、南店は全体の約4割を占める。", "ok"), ("2024年度、東店は全体の約7割を占める。", "value"), ("南店の売上は2021年度から2024年度に1.8倍になった。", "ok"),
    ("2024年度の売上は、東店が420万円、西店が350万円だった。", "subject"), ("南店は3年連続で増えた。", "ok"), ("２０２４年度の西店の売上は１４０万円だった。", "ok"), ("2024年度の西店の客数は390人。", "ok"), ("2024年度の西店の客数は1,390人。", "value"),
    ("2024年度の売上は、東店が西店の3倍だった。", "ok"), ("2024年度の売上は、西店が東店の3倍だった。", "value"), ("2024年度、西店の売上は、東店の売上の約3倍にあたる。", "value"), ("2024年度の売上は南店が2位だった。", "ok"), ("2024年度の売上は西店が2位だった。", "subject"), ("この町には1万2,000人が住む。", "value")])
def test_sentences(text, status):
    judge = Checker(cube(SHOPS), words("ja"))
    got = [n["status"] for n in judge.check(text)["numbers"] if n["status"] != "skip"]
    assert next((s for s in got if s != "ok"), "ok" if got else "nothing") == status, judge.check(text)["numbers"]


def test_the_season_is_not_turned_round():
    w = words("ja")
    file, raw = samples.table("visitors", w)
    q = cube(raw, file)
    c = next(c for c in write.compose(q, w)["chapters"] if c["kind"] == "season")
    judge = Checker(q, w)
    status = lambda text: [n["status"] for n in judge.check(text, c["facts"], c["subject"], c["head"])["numbers"]]          # noqa: E731
    assert status("8月の来場者数は、1月の来場者数の約1.6倍にあたる。") == ["ok"] and status("1月の来場者数は、8月の来場者数の約1.6倍にあたる。") != ["ok"]


def test_the_right_number_is_offered():
    judge = Checker(cube(SHOPS), words("ja"))
    n = judge.check("2024年度の東店の売上は140万円だった。")["numbers"][0]
    assert n["whose"] == "西店" and n["right"] == "420万円" and n["text"] == "140万円"


def test_causes_are_marked():
    judge = Checker(cube(SHOPS), words("ja"))
    assert judge.check("西店の売上は、近くにできた大型店の影響で減った。")["causes"] and not judge.check("西店の売上は減った。")["causes"]
    q = cube("Year,Shop,Sales\n2021,A1x,5\n2022,A1x,6\n2023,A1x,7\n", lang="en")
    assert Checker(q, words("en")).check("Sales rose because of the weather.")["causes"]


def test_units():
    assert base_unit("千円") == ("円", 1000) and base_unit("トン") == ("kg", 1000) and base_unit("百万円") == ("円", 1e6)


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("name", samples.NAMES)
def test_samples_in_every_language(name, lang):
    """The program must find the calculation of every number that it wrote itself."""
    w = words(lang)
    file, raw = samples.table(name, w)
    q = cube(raw, file, lang)
    s = write.compose(q, w)
    judge = Checker(q, w)
    from datastory.desk import Desk
    count = 0
    for key, (text, facts, subject, heading) in Desk.texts(s).items():
        assert "{" not in text and "story." not in text, text
        for n in judge.check(text, facts, subject, heading)["numbers"]:
            assert n["status"] == "ok", (key, text, n)
            count += 1
    assert count >= 5 and sum(c["on"] for c in s["chapters"]) >= 2


def test_measured_tables_do_not_get_worse():
    """The tables in tests/tables were made by a generative AI that had not seen the program. Set b is only a guard here: it was measured once before."""
    import subprocess
    import sys
    for part, least in (("a", (31, 72, 0)), ("b", (32, 72, 1))):
        if not (TABLES / part).exists():
            continue
        out = subprocess.run([sys.executable, str(Path(__file__).parents[1] / "scripts/quality.py"), part], capture_output=True, text=True, encoding="utf-8", check=True, env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"}).stdout
        told, stopped, alarm = int(re.search(r"must be told: (\d+)", out)[1]), int(re.search(r"stopped: (\d+)", out)[1]), int(re.search(r"by mistake: (\d+)", out)[1])
        assert told >= least[0] and stopped >= least[1] and alarm <= least[2], out


# ---------------------------------------------------------------- languages
def test_every_language_has_the_same_keys():
    texts = {f.stem: json.loads(f.read_text("utf-8")) for f in LOCALES.glob("*.json")}
    assert {"ja", "zh", "en"} <= set(texts)
    for lang, t in texts.items():
        assert set(t) - {"time.span.year"} == set(texts["ja"]) - {"time.span.year"}, (lang, set(t) ^ set(texts["ja"]))
        for k, v in t.items():
            if not k.startswith("check."):
                assert set(re.findall(r"\{(\w+)\}", v)) <= set(re.findall(r"\{(\w+)\}", texts["ja"][k])) | {"mon", "yy", "y", "m", "th", "what", "who", "t"}, (lang, k)
            else:
                re.compile(v)
        for k in ("sample.visitors.groups", "sample.visitors.columns", "sample.energy.groups", "sample.lunch.groups", "sample.lunch.columns"):
            assert len(t[k].split("|")) == len(texts["ja"][k].split("|")), (lang, k)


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
    from datastory.app import create_app
    with TestClient(create_app(autostart=False), base_url="http://127.0.0.1:8778") as c:
        yield c


def start(client, name="visitors", lang="ja"):
    sid = client.post(f"/api/samples/{name}", json={"lang": lang}).json()["id"]
    return client.post("/api/stories", json={"source": sid, "lang": lang}).json()["id"]


def test_from_file_to_article(client):
    r = client.post("/api/sources", files={"file": ("売上.csv", SHOPS.encode("utf-8-sig"), "text/csv")}).json()
    look = client.post(f"/api/sources/{r['id']}/look", json={}).json()
    assert look["times"]["n"] == 4 and look["measures"][0]["name"] == "売上" and look["source"]["level"] in ("internal", "confidential")
    config = look["config"] | {"main": 1}
    story = client.post("/api/stories", json={"source": r["id"], "sheet": 0, "config": config}).json()["id"]
    view = client.get(f"/api/stories/{story}").json()
    assert "客数" in view["blocks"]["title"]["text"] and view["bad"] == 0 and view["numbers"] > 10
    html = client.get(f"/api/stories/{story}/export")
    assert html.status_code == 200 and html.text.startswith("<!DOCTYPE html>") and "売上.csv" in html.text
    assert "http" not in re.sub(r"https://d3js\.org|http://www\.w3\.org/\S+|http-equiv", "", html.text), "the file must not load anything"
    assert "default-src 'none'" in html.text and "架空データ" not in html.text.split("<main")[1].split("</header>")[0]          # a file of the user is not marked as fictional


def test_a_wrong_number_stops_the_export(client):
    story = start(client)
    view = client.get(f"/api/stories/{story}").json()
    c = next(c["id"] for c in view["chapters"] if c["kind"] == "break")
    key, text = f"{c}.0", "2024年6月の朝市の来場者数は17,861人だった。"
    got = client.put(f"/api/stories/{story}/text", json={"key": key, "text": text}).json()
    issue = got["view"]["blocks"][key]["bad"][0]
    assert issue["status"] == "subject" and "水族館" in issue["why"] and issue["right"].endswith("人") and got["view"]["bad"] == 1
    r = client.get(f"/api/stories/{story}/export")
    assert r.status_code == 409 and r.json()["error"]["code"] == "numbers_left"
    fixed = text[:issue["a"]] + issue["right"] + text[issue["b"]:]
    assert client.put(f"/api/stories/{story}/text", json={"key": key, "text": fixed}).json()["view"]["bad"] == 0
    assert fixed in re.sub(r"<[^>]+>", "", client.get(f"/api/stories/{story}/export").text)


def test_a_number_from_elsewhere_needs_a_source(client):
    story = start(client)
    client.put(f"/api/stories/{story}/text", json={"key": "lead", "text": "水族館は開館から52年になる。"})
    assert client.get(f"/api/stories/{story}/export").status_code == 409
    assert client.post(f"/api/stories/{story}/own", json={"key": "lead", "number": "52年", "note": " "}).status_code == 400
    number = client.get(f"/api/stories/{story}").json()["blocks"]["lead"]["bad"][0]["text"]
    view = client.post(f"/api/stories/{story}/own", json={"key": "lead", "number": number, "note": "町の広報で確認"}).json()["view"]
    assert view["bad"] == 0 and view["own"] == 1
    html = client.get(f"/api/stories/{story}/export").text
    assert 'data-note="町の広報で確認"' in html


def test_chapters_can_be_moved_and_left_out(client):
    story = start(client)
    view = client.get(f"/api/stories/{story}").json()
    ids = [c["id"] for c in view["chapters"] if c["on"]]
    client.put(f"/api/stories/{story}", json={"order": ids[::-1], "on": {ids[0]: False}, "author": "調査係", "no_rows": True})
    html = client.get(f"/api/stories/{story}/export").text
    assert re.findall(r'<section class="chapter" id="(c\d+)"', html) == ids[:0:-1] and "調査係" in html
    data = json.loads(re.search(r'id="story">(.+?)</script>', html, re.S)[1])
    assert data["cells"] is None and all("where" in x or "a" in x or x["op"] in ("n", "rank", "streak", "r") for x in data["exprs"].values())
    assert client.put(f"/api/stories/{story}", json={"on": {i: False for i in ids}}).status_code == 409


def test_only_the_used_columns_travel(client):
    text = "年度,店,売上,担当者メモ\n" + "\n".join(f"{y}年度,{s},{100 + i * 7 + y % 5 * 9},秘密のメモ{y}{s}" for y in range(2019, 2025) for i, s in enumerate(("東店", "西店", "南店")))
    sid = client.post("/api/sources", files={"file": ("a.csv", text.encode(), "text/csv")}).json()["id"]
    story = client.post("/api/stories", json={"source": sid}).json()["id"]
    assert "秘密のメモ" not in client.get(f"/api/stories/{story}/export").text


def test_no_line_begins_with_a_punctuation_mark():
    from datastory.page import _text
    assert _text(["来客数は", {"text": "6.3%", "x": "a"}, "、減りました。"]) == '来客数は<span class="keep"><button type="button" class="n" data-x="a">6.3%</button>、</span>減りました。'
    assert _text(["水族館（", {"text": "9,123人"}, "）は"]) == '水族館<span class="keep">（<button type="button" class="n">9,123人</button>）</span>は'
    assert _text([{"text": "3人", "note": "<b>「聞いた」</b>"}, "が"]).endswith("</button>が")


def test_text_of_the_file_is_never_code(client):
    evil = "</script><img src=x onerror=alert(1)>"
    text = "年度,店,売上\n" + "\n".join(f"{y}年度,{s},{v + y % 7 * 30}" for y in range(2019, 2025) for s, v in ((evil, 500), ("西店", 200), ("南店", 100)))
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
    """Puts sentences into the mouth of the model."""
    def text(messages, feature, **kwargs):
        lines = re.findall(r"^\[(\d+)\] (.+)$", messages[1]["content"], re.M)
        return json.dumps({"head": re.search(r"【見出し】(.+)", messages[1]["content"])[1], **{f"s{n}": make(int(n), x) for n, x in lines}}, ensure_ascii=False), {"model": "test"}
    monkeypatch.setattr(client.app.state.core.gateway, "text", text)


def test_ai_text_is_checked(client, monkeypatch):
    story = start(client)
    answer(client, monkeypatch, lambda n, x: x.replace("だった", "である") if n == 1 else x + "観光客が離れたことが原因だ。" if n == 2 else x + "差は99,999人である。")
    got = events(client.post(f"/api/stories/{story}/draft", json={}))[-1]
    view = client.get(f"/api/stories/{story}").json()
    assert got["type"] == "result" and got["dropped"] >= 8 and view["bad"] == 0 and view["causes"] == 0 and view["by"] == "ai"
    assert any("99,999人" in d["why"] for d in view["dropped"]) and any("原因" in d["why"] for d in view["dropped"])
    assert "である" in view["blocks"]["c1.0"]["text"]


def test_ai_never_touches_what_a_person_wrote(client, monkeypatch):
    story = start(client)
    mine = "2023年度は、5つの施設に635,407人が来た。"
    client.put(f"/api/stories/{story}/text", json={"key": "c1.0", "text": mine})
    answer(client, monkeypatch, lambda n, x: x.replace("だった", "である"))
    client.post(f"/api/stories/{story}/draft", json={})
    assert client.get(f"/api/stories/{story}").json()["blocks"]["c1.0"]["text"] == mine


def test_a_sentence_that_lost_its_subject_is_dropped(client, monkeypatch):
    story = start(client)
    answer(client, monkeypatch, lambda n, x: x.replace("水族館の", "").replace("水族館は", ""))
    client.post(f"/api/stories/{story}/draft", json={})
    view = client.get(f"/api/stories/{story}").json()
    assert any("だれの数字か" in d["why"] for d in view["dropped"]) and view["bad"] == 0


def test_turned_direction_and_lost_numbers_are_dropped(client, monkeypatch):
    story = start(client)
    answer(client, monkeypatch, lambda n, x: "この期間に、来場者数は動いていったのである。" if n == 1 else x.replace("減った", "増えた"))
    client.post(f"/api/stories/{story}/draft", json={})
    why = " ".join(d["why"] for d in client.get(f"/api/stories/{story}").json()["dropped"])
    assert "消えていました" in why and "逆" in why


# ---------------------------------------------------------------- MCP
def test_mcp_checks_a_sentence(client):
    import asyncio
    story = start(client)
    from datastory import mcp_app
    server = mcp_app.create(client.app.state.desk)
    def call(name, **args):
        r = asyncio.run(server.call_tool(name, args))
        return json.dumps(r, default=lambda o: getattr(o, "model_dump", lambda: str(o))(), ensure_ascii=False)
    assert "6.3%" in call("story_numbers", story=story)
    said = call("check_sentence", story=story, sentence="2024年6月の朝市の来場者数は17,861人だった。")
    assert "水族館" in said and "false" in said.lower()
