"""The second small model (search by meaning) and the numbers that Word only counts, but does not store as text."""
import io
import threading
import time
import zipfile
from datetime import date

import pytest
from starlette.testclient import TestClient

from ai_core import catalog, files, periods
from ai_core.core import Core
from ai_core.embed import similarity
from ai_core.errors import AIError
from ai_core.server import create_app

SEARCH = "embeddinggemma-2"


# ---------------------------------------------------------------- search by meaning
def test_search_model_is_small_open_and_not_offered_as_a_language_model():
    m = catalog.get(SEARCH)
    assert m["license"] == "apache-2.0" and m["size"] < 400_000_000 and len(m["files"][0]["sha256"]) == 64
    assert SEARCH not in [x["id"] for x in catalog.models()]
    assert "{text}" in m["document"] and "{title}" in m["document"] and "{text}" in m["query"]


def test_setup_of_the_search_model_and_meaning(model):
    core = Core("test")
    assert not core.embedder.available()
    core.begin_setup(model(SEARCH), purpose="search")
    assert core.setup["state"] == "done" and core.embedder.available() and core.settings["fast_model"] == "" and not core.runtime.running()
    hotel, holiday = core.embedder.documents([("出張旅費規程", "宿泊費は、1泊12,000円までとする。"), ("就業規則", "結婚したときは、5日の特別休暇を与える。")])
    q = core.embedder.query("ホテル代はいくら？")
    assert len(q) == 256 and similarity(q, q) == pytest.approx(1, abs=1e-5) and similarity(q, hotel) > similarity(q, holiday)
    assert core.status()["search"] == {"model": SEARCH, "ready": True, "running": True}
    core.settings.update({"engine": "none"})
    assert not core.embedder.available()            # 「AIを使わない」 means no model at all
    core.settings.update({"engine": "local"})
    core.remove_model(SEARCH)
    assert not core.embedder.running() and core.settings["search_model"] == "" and not core.embedder.available()


def test_two_models_run_next_to_each_other(model):
    core = Core("test")
    core.begin_setup(model("qwen3.5-2b"), check=False)
    core.begin_setup(model(SEARCH), purpose="search")           # pressed while the first one is still starting
    core._setup_thread.join(30)
    assert core.settings["search_model"] == SEARCH and core.settings["fast_model"] == "qwen3.5-2b"
    results = []
    work = [threading.Thread(target=lambda: results.append(core.embedder.query("旅費"))) for _ in range(4)]
    [w.start() for w in work], [w.join(30) for w in work]
    assert len(results) == 4 and core.runtime.running() and core.embedder.running()
    assert core.gateway.text([{"role": "user", "content": "こんにちは"}], "ask")[0].startswith("テスト")
    core.close()
    assert not core.runtime.running() and not core.embedder.running()


def test_search_model_that_cannot_start_is_reported(model, monkeypatch):
    core = Core("test")
    core.settings.update({"search_model": model(SEARCH)})
    monkeypatch.setenv("FAKE_LLAMA", "crash")
    with pytest.raises(AIError):
        core.embedder.query("旅費")


def test_search_model_over_http(model):
    with TestClient(create_app(), base_url="http://127.0.0.1") as http:
        assert [(m["id"], m["installed"], m["chosen"]) for m in http.get("/core/search-models").json()] == [(SEARCH, False, False)]
        model(SEARCH)
        http.post("/core/setup", json={"model": SEARCH, "accept_license": True, "purpose": "search"})
        while http.get("/core/status").json()["setup"]["state"] == "running":
            time.sleep(.05)
        assert http.get("/core/search-models").json()[0]["chosen"] and http.get("/core/status").json()["search"]["ready"]


# ---------------------------------------------------------------- Word
W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def word(paragraphs, levels, styles="") -> bytes:
    """paragraphs: (text, level or None, style or "")"""
    def p(text, level, style=""):
        number = f'<w:numPr><w:ilvl w:val="{level}"/><w:numId w:val="7"/></w:numPr>' if level is not None else ""
        name = f'<w:pStyle w:val="{style}"/>' if style else ""
        return f"<w:p><w:pPr>{name}{number}</w:pPr><w:r><w:t>{text}</w:t></w:r></w:p>"
    lv = "".join(f'<w:lvl w:ilvl="{i}"><w:start w:val="{start}"/><w:numFmt w:val="{form}"/><w:lvlText w:val="{text}"/></w:lvl>' for i, (text, form, start) in enumerate(levels))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("word/document.xml", f"<w:document {W}><w:body>{''.join(p(*x) for x in paragraphs)}</w:body></w:document>")
        z.writestr("word/numbering.xml", f'<w:numbering {W}><w:abstractNum w:abstractNumId="3">{lv}</w:abstractNum><w:num w:numId="7"><w:abstractNumId w:val="3"/></w:num></w:numbering>')
        if styles:
            z.writestr("word/styles.xml", f"<w:styles {W}>{styles}</w:styles>")
    return out.getvalue()


def test_word_numbers_become_text():
    """「第3条」 is only a counter in most Word files. Without it nobody could cite the clause."""
    raw = word([("目的", 0), ("この規程は出張に適用する。", None), ("宿泊費", 0), ("上限は12,000円とする。", 1), ("超えた分は本人が払う。", 1), ("領収書を付ける。", 2), ("名前を書く。", 2), ("精算", 0), ("7日以内とする。", 1)],
               [("第%1条", "decimal", 1), ("%2", "decimal", 2), ("(%3)", "decimal", 1)])
    text = files.read_file("a.docx", raw)
    assert [x for x in text.split("\n") if x.strip()] == ["第1条 目的", "この規程は出張に適用する。", "第2条 宿泊費", "2 上限は12,000円とする。", "3 超えた分は本人が払う。", "(1) 領収書を付ける。", "(2) 名前を書く。", "第3条 精算", "2 7日以内とする。"]


@pytest.mark.parametrize("form,expected", [("japaneseCounting", ["第一章", "第二章"]), ("decimalEnclosedCircle", ["第①章", "第②章"]), ("aiueo", ["第ア章", "第イ章"]), ("decimalFullWidth", ["第１章", "第２章"])])
def test_word_number_forms(form, expected):
    text = files.read_file("a.docx", word([("総則", 0), ("雑則", 0)], [("第%1章", form, 1)]))
    assert [line.split(" ")[0].split("　")[0] for line in text.strip().split("\n") if line] == expected


def test_word_numbers_from_the_style_and_switched_off():
    style = '<w:style w:type="paragraph" w:styleId="Jo"><w:pPr><w:numPr><w:numId w:val="7"/></w:numPr></w:pPr></w:style>'
    raw = word([("目的", None, "Jo"), ("本文", None), ("範囲", None, "Jo")], [("第%1条", "decimal", 1)], style)
    text = files.read_file("a.docx", raw)
    assert "第1条" in text and "第2条" in text and "本文" in text and "第3条" not in text


# ---------------------------------------------------------------- periods (moved here from InsightDesk)
def test_periods_are_found_in_questions():
    p = periods.find("去年の12月に出張したとき", date(2026, 12, 22), 4)
    assert (p["start"], p["end"]) == ("2025-12-01", "2026-01-01") and "12月" in p["words"]
    assert periods.find("ホテル代はいくら？", date(2026, 12, 22), 4) is None


@pytest.mark.parametrize("form,sign", [("lowerLetter", "(a) x|(b) x"), ("upperLetter", "(A) x|(B) x"), ("lowerRoman", "(i) x|(ii) x")])
def test_letters_and_roman_numbers_that_word_counts(form, sign):
    """British policies number their points (a), (b) or (i), (ii); "(1)" would be another place."""
    assert "|".join(line for line in files.read_file("a.docx", word([("x", 0), ("x", 0)], [("(%1)", form, 1)])).split("\n") if line) == sign
    assert (files._letters(27), files._roman(14), files._roman(49)) == ("aa", "xiv", "xlix")
