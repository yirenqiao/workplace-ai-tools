import io
import json
import re
import time
import zipfile
from datetime import date, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ai_core import files, i18n, keys
from ai_core.core import Core
from ai_core.errors import AIError
from ai_core.files import read_file
from ai_core.passages import split
from localmind import app as app_module
from localmind import rules
from localmind.app import LOCALES, create_app
from localmind.ask import ask
from localmind.documents import Documents
from localmind.night import Night, candidate_pairs

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def core():
    c = Core("localmind")
    yield c
    c.close()


@pytest.fixture
def http():
    with TestClient(create_app(autostart=False), base_url="http://127.0.0.1:8765") as client:
        yield client


def events(core, docs, question, **kwargs):
    out = list(ask(core, docs, question, **kwargs))
    return out, {e["type"]: e for e in out}, "".join(e.get("text", "") for e in out if e["type"] == "delta")


# ---------------------------------------------------------------- reading files
def test_reads_every_format(tmp_path):
    import openpyxl
    from docx_sample import docx
    book = openpyxl.Workbook()
    book.active.append(["部門", "12月"])
    book.active.append(["東京", 1200])
    buffer = io.BytesIO()
    book.save(buffer)
    assert "| 東京 | 1200 |" in read_file("a.xlsx", buffer.getvalue())
    text = read_file("a.docx", docx([("Heading2", "第1条 目的"), ("", "この規程は出張に適用します。")], [["項目", "金額"], ["日当", "2,000円"]]))
    assert "## 第1条 目的" in text and "| 日当 | 2,000円 |" in text
    assert read_file("a.txt", "出張の手引き".encode("cp932")) == "出張の手引き"
    assert "| 東京 | 5 |" in read_file("a.csv", "支店,数\n東京,5\n".encode("utf-8-sig"))


@pytest.mark.parametrize("name,raw,code", [
    ("a.exe", b"x", "doc_type"), ("a.pdf", b"not a pdf", "doc_broken"), ("a.docx", b"PK broken", "doc_broken"), ("a.txt", b"  ", "doc_empty"),
    ("a.txt", b"\xff\xfe\x81\x00\xfd", "doc_encoding")])
def test_bad_files_give_a_reason(name, raw, code):
    with pytest.raises(AIError) as e:
        read_file(name, raw)
    assert e.value.code == code


def test_zip_bomb_is_refused(monkeypatch):
    monkeypatch.setattr(files, "MAX_UNPACKED", 1000)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", "0" * 100_000)
    with pytest.raises(AIError) as e:
        read_file("a.docx", buffer.getvalue())
    assert e.value.code == "doc_too_big"


def test_passages_keep_headings_and_table_heads():
    parts = split("# 規程\n## 第1条\n" + "この条文は長い文章です。" * 60 + "\n## 表\n| 部門 | 額 |\n|---|---|\n" + "| 東京 | 1,000 |\n" * 60)
    assert {p["heading"] for p in parts} == {"第1条", "表"} and all(len(p["text"]) < 520 for p in parts)
    assert all(p["text"].startswith("| 部門 | 額 |") for p in parts if p["heading"] == "表")


# ---------------------------------------------------------------- documents
def test_samples_and_levels():
    docs = Documents()
    levels = {d["name"]: d["level"] for d in docs.list()}
    assert len(levels) == 6 and levels["取引条件メモ_社外秘.md"] == "confidential" and levels["出張旅費規程.md"] == "internal"
    for d in docs.list():
        docs.delete(d["id"])
    assert Documents().list() == []     # deleted samples do not come back by themselves
    docs.load_samples()
    docs.load_samples()
    assert len(docs.list()) == 6


@pytest.mark.parametrize("question,doc", [
    ("大阪に出張するとき、ホテルは1泊いくらまでですか？", "出張旅費規程.md"), ("出張費の精算はいつまでですか？", "出張旅費規程.md"),
    ("会社のパソコンをなくしたら？", "在宅勤務ガイド.md"), ("テレワークは週何日まで？", "在宅勤務ガイド.md"),
    ("去大阪出差，酒店一晚最多多少钱？", "出張旅費規程.md"), ("What is the hotel limit per night for a trip to Osaka?", "出張旅費規程.md")])
def test_search_finds_the_right_document(question, doc):
    assert doc in [h["doc"] for h in Documents().search(question)]


@pytest.mark.parametrize("question", ["育児休業は何日取れますか？", "社員食堂のメニューは？", "駐車場の料金は？"])
def test_search_admits_what_is_missing(question):
    assert Documents().search(question) == []


# ---------------------------------------------------------------- questions
def test_answer_has_sources_and_checked_numbers(core, model):
    core.runtime.start(model())
    out, by, text = events(core, Documents(), "大阪に出張するとき、ホテルは1泊いくらまでですか？")
    assert [e["type"] for e in out][:3] == ["start", "sources", "route"]
    assert "13,000円" in text and by["checked"]["ok"] and by["route"]["destination"] == "local"


def test_invented_number_is_reported(core, model, monkeypatch):
    monkeypatch.setenv("FAKE_LLAMA", "wrong")
    core.runtime.start(model())
    _, by, _ = events(core, Documents(), "大阪に出張するとき、ホテルは1泊いくらまでですか？")
    assert by["checked"]["unknown_numbers"] == [{"number": "98,765"}] and not by["checked"]["ok"]


def test_without_a_model_the_passages_are_shown(core):
    _, by, _ = events(core, Documents(), "大阪に出張するとき、ホテルは1泊いくらまでですか？")
    assert by["no_ai"]["code"] == "no_model" and "13,000円" in json.dumps(by["sources"], ensure_ascii=False)
    assert events(core, Documents(), "社員食堂のメニューは？")[0][-1]["type"] == "not_found"


def test_follow_up_questions(core):
    docs, history = Documents(), [{"role": "user", "content": "出張費の精算はいつまでですか？"}, {"role": "assistant", "content": "14日以内です。"}]
    found = lambda q: "sources" in events(core, docs, q, history=history)[1]  # noqa: E731
    assert found("それを過ぎたら？") and found("東京は？") and not found("社員食堂のメニューは？")


@pytest.mark.parametrize("answer,found", [
    ("見つかりませんでした。", False), ("育児休業の日数は資料にありませんでした。", False), ("育児休業の日数は資料に書かれていませんでした[1]。", False), ("资料中没有提及。", False),
    ("The documents do not contain this information.", False), ("上限は13,000円です[1]。", True), ("期限を過ぎた場合は精算できません[1]。", True)])
def test_not_found_in_other_words(core, monkeypatch, answer, found):
    monkeypatch.setattr(core.gateway, "run", lambda *a, **k: iter([{"type": "delta", "text": answer}]))
    out, _, _ = events(core, Documents(), "出張費の精算はいつまでですか？")
    assert (out[-1]["type"] == "checked") is found


def test_confidential_documents_never_reach_an_api(core, api):
    keys.save("compatible", "test-key-1")
    core.settings.update({"engine": "auto", "provider": "compatible", "provider_model": "m", "provider_url": api.url + "/v1",
                          "external_max": "internal", "confirm_external": False})
    docs = Documents()
    _, by, _ = events(core, docs, "かもめ食品の値引き率の上限は？")
    assert by["no_ai"]["code"] == "confidential_no_model" and not api.requests
    _, by, text = events(core, docs, "在宅勤務は週何日までですか？")
    assert by["route"]["destination"] == "external" and text == api.reply
    assert "かもめ" not in api.sent and "480" not in api.sent


# ---------------------------------------------------------------- checks without AI
def test_totals_and_due_dates():
    text = Documents().passages() and next(p["text"] for p in Documents().passages() if p["doc"].endswith(".csv"))
    wrong = [t for t in rules.check_totals(text) if not t["ok"]]
    assert [(t["written"], t["computed"]) for t in wrong] == [("29420", "29240")]
    due = rules.find_due("2026年12月14日 会議\n- 青木：様式を確認（期限：12月18日）\n- 森：手順書を12月25日までに作る\n- 済み：連絡（完了）期限 12/21\n- 雑談",
                         date(2026, 12, 22))
    assert [(d["due"], d["state"]) for d in due] == [("2026-12-18", "overdue"), ("2026-12-25", "soon"), ("2026-12-21", "done")]
    assert rules.check_totals("| 部門 | 額 |\n|---|---|\n| A | 10 |\n| 小計 | 10 |\n| B | 5 |\n| 合計 | 15 |")[0]["ok"]


# ---------------------------------------------------------------- night
def test_night_finds_the_planted_conflicts_first():
    passages = Documents().passages()
    pairs = [{passages[i]["heading"] for i in p} for p in candidate_pairs(passages)]
    assert {"第3条 宿泊費", "出張の宿泊費"} in pairs[:4] and {"第6条 精算の期限", "出張費の精算期限"} in pairs[:4]


def test_night_report(core, model):
    core.settings.update({"fast_model": model()})
    night = Night(core, Documents())
    rid = night.start()
    night.wait(60)
    r = night.report(rid)
    assert r["state"] == "done" and r["ai"] and len(r["summaries"]) == 6
    assert "9,000円" in r["conflicts"][0]["a"]["quote"] + r["conflicts"][0]["b"]["quote"]
    assert r["counts"]["totals"] == 1 and all(row["destination"] == "local" for row in core.store.audit_rows())


def test_night_rejects_quotes_that_do_not_exist(core, model, monkeypatch):
    monkeypatch.setenv("FAKE_LLAMA", "wrong")
    core.settings.update({"fast_model": model()})
    night = Night(core, Documents())
    rid = night.start()
    night.wait(60)
    r = night.report(rid)
    assert r["conflicts"] == [] and r["rejected"]


def test_night_without_a_model_still_checks_numbers(core):
    night = Night(core, Documents())
    rid = night.start()
    night.wait(20)
    r = night.report(rid)
    assert r["state"] == "done" and not r["ai"] and r["ai_error"]["code"] == "no_model" and r["counts"]["totals"] == 1


def test_night_continues_where_it_stopped(core, model, monkeypatch):
    core.settings.update({"fast_model": model()})
    docs = Documents()
    night, calls = Night(core, docs), []
    real = night._summary

    def dies_at_third(doc, *a):
        calls.append(doc["id"])
        if len(calls) == 3:
            raise AIError("model_crashed", model="x")
        real(doc, *a)
    monkeypatch.setattr(night, "_summary", dies_at_third)
    rid = night.start()
    night.wait(60)
    first = night.report(rid)
    assert first["state"] == "interrupted" and first["ai_error"]["code"] == "model_crashed" and len(first["summaries"]) == 2
    night.start(resume=rid)
    night.wait(60)
    r = night.report(rid)
    assert r["state"] == "done" and r["ai_error"] is None and len(r["summaries"]) == 6 and calls.count(1) == 1
    assert r["counts"]["totals"] == 1      # the checks by code are not repeated either


def test_night_schedule(core):
    now = [datetime(2026, 12, 22, 21, 59)]
    night = Night(core, Documents(), clock=lambda: now[0])
    night.set_schedule(True, "22:00", "zh")
    assert not night.tick()
    now[0] = datetime(2026, 12, 23, 1, 30)      # the PC was asleep until half past one
    assert night.tick()
    night.wait(20)
    assert night.report(1)["lang"] == "zh" and not night.tick()
    now[0] = datetime(2026, 12, 24, 9, 0)       # too late: nobody wants the PC to be slow in the morning
    assert not night.tick()


# ---------------------------------------------------------------- HTTP and MCP
def test_http_flow(http, model):
    assert http.get("/").status_code == 200 and "frame-ancestors 'none'" in http.get("/").headers["content-security-policy"]
    doc = http.post("/api/docs", files={"file": ("新しい規程.txt", "駐車場の料金は1日500円です。".encode())}).json()
    assert doc["level"] == "internal"
    assert http.post("/api/docs", files={"file": ("copy.txt", "駐車場の料金は1日500円です。".encode())}).json()["error"]["code"] == "doc_duplicate"
    body = http.post("/api/ask", json={"question": "駐車場の料金は？"}).text
    assert "500円" in body and '"no_ai"' in body
    http.put(f"/api/docs/{doc['id']}", json={"level": "confidential"})
    assert http.get(f"/api/docs/{doc['id']}").json()["level"] == "confidential"
    ref = "a" * 32
    http.post("/api/useful", json={"id": ref})
    assert http.get("/core/savings").json()["minutes"] == 5
    http.post("/api/useful", json={"id": ref, "useful": False})
    assert http.get("/core/savings").json()["minutes"] == 0
    rid = http.post("/api/night", json={}).json()["report"]
    while http.get("/api/night").json()["progress"]["state"] == "running":
        time.sleep(0.05)
    assert http.put(f"/api/night/{rid}", json={"confirmed": True}).json()["confirmed"]
    assert http.get("/core/savings").json()["minutes"] == 70
    http.delete(f"/api/night/{rid}")
    assert http.get(f"/api/night/{rid}").json()["error"]["code"] == "report_missing"


def mcp(http, method, params):
    r = http.post("/mcp/", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
                  headers={"Accept": "application/json, text/event-stream"})
    assert r.status_code == 200, r.text
    return r.json()["result"]


def test_mcp_hides_confidential_documents(http, home):
    hello = mcp(http, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}})
    assert hello["serverInfo"]["name"] == "LocalMind"
    assert {t["name"] for t in mcp(http, "tools/list", {})["tools"]} == {"list_documents", "search_documents", "ask_documents"}
    call = lambda name, args: json.dumps(mcp(http, "tools/call", {"name": name, "arguments": args}), ensure_ascii=False)  # noqa: E731
    assert "出張旅費規程.md" in call("list_documents", {}) and "取引条件メモ" not in call("list_documents", {})
    assert "かもめ" not in call("search_documents", {"query": "かもめ食品の値引き率の上限"})
    assert "13,000円" in call("search_documents", {"query": "大阪の宿泊費の上限"})
    assert "かもめ" not in call("ask_documents", {"question": "かもめ食品の値引き率の上限は？"})
    assert "localmind" in json.loads((home / "mcp-apps.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- languages
def bundles():
    return {c["code"]: i18n.bundle(c["code"], LOCALES) for c in i18n.languages(LOCALES)}


def test_three_languages_have_the_same_keys():
    raw = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in LOCALES.glob("*.json")}
    assert set(raw) == {"ja", "zh", "en"}
    for lang, data in raw.items():
        assert data.keys() == raw["ja"].keys(), lang
        for key, value in data.items():
            assert value.strip() and sorted(re.findall(r"{\w+}", value)) == sorted(re.findall(r"{\w+}", raw["ja"][key])), (lang, key)


def test_no_text_is_written_in_the_code():
    """Every visible text comes from a locale file, and every key that the code uses exists."""
    texts, used = bundles()["ja"], set()
    for path in [*(ROOT / "packages/ui").glob("*.js"), *(ROOT / "apps/01-localmind/localmind/static").glob("*")]:
        if path.suffix not in (".js", ".html"):
            continue
        source = path.read_text(encoding="utf-8")
        code = re.sub(r"(?m)//.*$|/\*.*?\*/", "", source)
        assert not re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", code), path
        prefixes = {k.split(".")[0] for k in texts}
        used |= {k for k in re.findall(r"""["'`]([a-z]+\.\w+)["'`]""", code) if k.split(".")[0] in prefixes and k != "nav.nav"}
    assert used and not used - texts.keys()


def test_every_error_code_has_a_text():
    texts = bundles()["ja"]
    for path in [*(ROOT / "packages/ai-core/ai_core").glob("*.py"), *(ROOT / "apps/01-localmind/localmind").glob("*.py")]:
        for code in re.findall(r'AIError\("(\w+)"', path.read_text(encoding="utf-8")):
            assert f"error.{code}" in texts or path.name == "errors.py", (path.name, code)


def test_a_new_language_needs_only_one_file(tmp_path, monkeypatch):
    for p in LOCALES.glob("*.json"):
        (tmp_path / p.name).write_bytes(p.read_bytes())
    (tmp_path / "vi.json").write_text(json.dumps({"language.name": "Tiếng Việt", "nav.ask": "Hỏi", "common.save": "Lưu"}), encoding="utf-8")
    monkeypatch.setattr(app_module, "LOCALES", tmp_path)
    with TestClient(create_app(autostart=False), base_url="http://127.0.0.1") as http:
        assert {"code": "vi", "name": "Tiếng Việt"} in http.get("/api/languages").json()
        texts = http.get("/api/locale/vi").json()
    assert texts["nav.ask"] == "Hỏi" and texts["common.save"] == "Lưu" and texts["nav.docs"] == "Documents"
