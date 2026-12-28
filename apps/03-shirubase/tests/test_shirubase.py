import json
import re
import threading
import time
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ai_core import i18n, keys
from ai_core.core import Core
from ai_core.errors import AIError
from ai_core import regulation
from shirubase import conflicts, references, revisions, samples_file
from shirubase.app import LOCALES, create_app
from shirubase.ask import Ask, day_of
from shirubase.checks import Checks
from shirubase.library import Library
from shirubase.search import Search

ROOT = Path(__file__).resolve().parents[3]
TODAY = date(2026, 12, 22)
SEARCH = "embeddinggemma-2"
RULE = """# {title}

文書番号：{number}
所管：総務部
施行日：{start}
版：{version}
公開範囲：{scope}

第1条（目的）
この規程は、テストのために置く。

第2条（{topic}）
{text}
"""


class App:
    """Everything behind the screens, with a fixed day."""

    def __init__(self, today=TODAY):
        self.core = Core("shirubase")
        self.library = Library(today=lambda: today)
        self.search = Search(self.core, self.library)
        self.checks = Checks(self.core, self.library, self.search)
        self.ask = Ask(self.core, self.library, self.search, self.checks)

    def question(self, text, dept="営業部", **more):
        return list(self.ask.stream(text, dept, **more))

    def hits(self, text, dept="営業部", day=None):
        return self.search.run(text, self.library.in_force(dept, day), 5)["hits"]

    def add(self, title, text, dept="総務部", learn=True, **more):
        fields = {"number": f"試-{abs(hash(title)) % 900 + 100}", "start": "2026年4月1日", "version": "第1版", "scope": "全社", "topic": "決まり"} | more
        d = self.library.add(f"{title}{fields['version']}.md", RULE.format(title=title, text=text, **fields).encode(), dept)
        if learn and self.core.embedder.available():
            self.search.vectors(self.search.rows([d]))
        return d


@pytest.fixture
def app(home):
    a = App()
    yield a
    a.core.close()


@pytest.fixture
def smart(app, model):
    """With both stand-in models."""
    app.core.settings.update({"search_model": model(SEARCH)})
    app.search.vectors(app.search.rows(app.library.all()))
    app.core.runtime.start(model("qwen3.5-4b"))
    return app


@pytest.fixture
def http(home):
    with TestClient(create_app(autostart=False), base_url="http://127.0.0.1:8767") as client:
        yield client


def who(http, dept):
    return next(p["id"] for p in http.get("/api/info").json()["people"] if p["dept"] == dept)


def kind(findings, name):
    return [f for f in findings["findings"] if f["kind"] == name]


# ---------------------------------------------------------------- reading a regulation
def test_head_and_clauses():
    r = regulation.parse(RULE.format(title="駐車場規程", number="総-099", start="令和8年4月1日", version="第3版", scope="工事部、営業部", topic="料金", text="料金は、1か月3,000円とする。\n2 前項の料金は、給与から引く。"))
    assert (r["title"], r["number"], r["owner"], r["effective"], r["version"], r["scope"]) == ("駐車場規程", "総-099", "総務部", "2026-04-01", "第3版", ["工事部", "営業部"])
    assert [(c["no"], c["heading"]) for c in r["clauses"]] == [("第1条", "目的"), ("第2条", "料金")] and "2 前項" in r["clauses"][1]["text"]


@pytest.mark.parametrize("text,no,heading", [
    ("第十二条（休職）\n休職は、6か月までとする。", "第12条", "休職"), ("（休職）\n第12条　休職は、6か月までとする。", "第12条", "休職"),
    ("第1条（目的）\n休職について定める。\n第１２条の２（休職）\n休職は、6か月までとする。", "第12条の2", "休職"), ("3.2 休職\n休職は、6か月までとする。", "3.2", "休職"), ("## 3.2　休職\n休職は、6か月までとする。", "3.2", "休職")])
def test_ways_to_write_a_clause_number(text, no, heading):
    found = [c for c in regulation.parse(f"休職規程\n\n{text}")["clauses"] if "6か月" in c["text"]]
    assert [(c["no"], c["heading"]) for c in found] == [(no, heading)]


def test_text_without_any_number_is_kept():
    r = regulation.parse("お知らせ\n\n年末は12月29日から休みです。\n\n鍵は総務部に返してください。")
    assert "12月29日" in " ".join(c["text"] for c in r["clauses"])


def test_word_file_whose_numbers_are_only_counted(app):
    name, raw = samples_file.word_file(TODAY)
    d = app.library.add(name, raw, "総務部")
    rows = app.search.rows([app.library.get(d["id"])])
    assert (d["number"], d["effective"], d["scope"]) == ("総-041", "2026-10-01", None)
    assert [(r["no"], r["topic"]) for r in rows][2:4] == [("第3条", "申請"), ("第4条", "利用料")] and "2 工事部の社員" in rows[1]["text"]


# ---------------------------------------------------------------- which version is valid
def test_versions_are_chosen_by_date(app):
    d = lambda day: [x["version"] for x in app.library.in_force("営業部", day) if x["title"] == "出張旅費規程"]      # noqa: E731
    assert d("2025-12-31") == ["第4版"] and d("2026-12-22") == ["第5版"] and d("2027-04-01") == ["第6版"] and d("2010-01-01") == []
    states = app.library.states(app.library.all())
    assert sorted(states[x["id"]] for x in app.library.all() if x["title"] == "出張旅費規程") == ["coming", "current", "old"]
    assert "expired" in states.values()


def test_expired_and_withdrawn_documents_are_not_used(app):
    titles = {d["title"] for d in app.library.in_force("営業部")}
    over = [d for d in app.library.all() if app.library.states(app.library.all())[d["id"]] == "expired"]
    assert over and not titles & {d["title"] for d in over}
    d = next(d for d in app.library.in_force("営業部") if d["title"] == "社用車利用規程")
    app.library.update(d["id"], {"withdrawn": True})
    assert "社用車利用規程" not in {x["title"] for x in app.library.in_force("営業部")}


def test_a_newer_closed_version_does_not_bring_back_the_old_one(app):
    """Somebody who may not see version 2 must not be told that version 1 is still valid."""
    app.add("鍵管理規程", "鍵は7日以内に返す。", number="試-777", version="第1版", start="2025年4月1日")
    app.add("鍵管理規程", "鍵は3日以内に返す。", number="試-777", version="第2版", start="2026年4月1日", scope="人事部")
    assert "鍵管理規程" not in {d["title"] for d in app.library.in_force("営業部")}
    assert [d["version"] for d in app.library.in_force("人事部") if d["title"] == "鍵管理規程"] == ["第2版"]
    old = next(d for d in app.library.visible("営業部") if d["title"] == "鍵管理規程")
    assert app.library.states(app.library.all())[old["id"]] == "old"


@pytest.mark.parametrize("question,day", [
    ("去年の12月に京都へ出張したときの、ホテル代の上限は？", "2025-12-31"), ("ホテル代はいくら？", "2026-12-22"), ("来年度のホテル代は？", "2027-04-01"), ("来年4月の出張のホテル代は？", "2027-04-01"),
    ("What was the hotel limit for a trip to Kyoto last December?", "2025-12-31"), ("the limit in March 2025", "2025-03-31"), ("hotel limit next April", "2027-04-01"), ("may I go in december?", "2026-12-22"), ("How much is paid?", "2026-12-22"),
    ("去年12月去京都出差时，酒店费上限是多少？", "2025-12-31"), ("明年4月出差的酒店费？", "2027-04-01"), ("2025年6月の出張の精算は？", "2025-06-30"), ("今月の経費はいつまでに出す？", "2026-12-22"), ("有休は何日前までに申請？", "2026-12-22"), ("7日以内に出せないときは？", "2026-12-22")])
def test_the_day_is_taken_from_the_question(question, day):
    assert day_of(question, TODAY)[0] == day


# ---------------------------------------------------------------- who may see what
CLOSED = {"人事部": ["人事評価", "慶弔"], "工事部": [], "営業部": []}


def test_a_department_never_gets_a_closed_document(app):
    """Whatever is asked: no title, no clause, no count of a document that is closed to the department."""
    everything = app.library.all()
    for dept in ("営業部", "工事部", "人事部", "総務部"):
        closed = [d for d in everything if d["scope"] is not None and dept not in d["scope"]]
        assert closed
        titles, texts = {d["title"] for d in closed} - {d["title"] for d in app.library.visible(dept)}, [c["text"] for c in app.library.clauses([d["id"] for d in closed])]
        for q in [*titles, *(t[:60] for t in texts), "賞与の評価の係数", "見積書の保存"]:
            out = json.dumps(app.question(q, dept), ensure_ascii=False)
            assert not any(t in out.replace(q, "") for t in titles), (dept, q)
            assert not any(t[:40] in out.replace(q, "") for t in texts if len(t) > 40), (dept, q)
        found = json.dumps(app.checks.findings(dept), ensure_ascii=False)
        assert not any(t in found for t in titles), dept


def test_word_weights_do_not_tell_about_closed_documents(app):
    """The index of a department is the same whether the closed document exists or not."""
    before = [(h["heading"], h["score"]) for h in app.hits("評価の係数を教えて")]
    app.add("係数表", "評価の係数は、係数表の係数による。係数。係数。", scope="人事部")
    assert [(h["heading"], h["score"]) for h in app.hits("評価の係数を教えて")] == before


def test_document_that_does_not_say_who_may_see_it(app):
    """Nobody but the department that brought it."""
    d = app.library.add("メモ.md", "# 夜間の鍵の扱い\n\n施行日：2026年4月1日\n\n第1条（鍵）\n夜間の鍵は、守衛室の金庫に入れる。".encode(), "総務部")
    assert d["scope"] == ["総務部"] and d["id"] not in {x["id"] for x in app.library.visible("営業部")}


def test_http_answers_the_same_for_closed_and_missing(http):
    sales, hr = who(http, "営業部"), who(http, "人事部")
    closed = next(d for d in http.get(f"/api/docs?me={hr}").json() if d["scope"] == ["人事部"])
    a, b = (http.get(f"/api/docs/{i}?me={sales}") for i in (closed["id"], 99999))
    assert a.status_code == b.status_code == 404 and a.json() == b.json()
    assert http.get(f"/api/docs/{closed['id']}/changes?me={sales}").status_code == 404
    own = next(d for d in http.get(f"/api/docs?me={sales}").json() if d["title"] == "出張旅費規程")
    assert http.get(f"/api/docs/{own['id']}/changes?me={sales}&before={closed['id']}").status_code == 404
    assert http.put(f"/api/docs/{own['id']}?me={sales}", json={"title": "x"}).status_code == 403 and http.delete(f"/api/docs/{own['id']}?me={sales}").status_code == 403
    assert http.get(f"/api/folders?me={sales}").status_code == 403 and http.post(f"/api/checks/start?me={sales}").status_code == 403
    assert http.get(f"/api/checks?me={sales}").json()["missed"] == []


# ---------------------------------------------------------------- finding clauses
def test_words_find_clauses_and_an_address_wins(app):
    assert app.hits("宿泊費の上限")[0]["topic"] == "宿泊費"
    assert (app.hits("出張旅費規程の第9条には何が書いてある？")[0]["title"], app.hits("出張旅費規程の第9条には何が書いてある？")[0]["no"]) == ("出張旅費規程", "第9条")


def test_meaning_finds_other_words_and_every_text_is_calculated_once(smart, monkeypatch):
    calls, real = [], smart.core.embedder.documents
    monkeypatch.setattr(smart.core.embedder, "documents", lambda rows: calls.append(len(rows)) or real(rows))
    smart.library.reset()
    with smart.library._open() as db:
        db.execute("DELETE FROM vectors")
        db.commit()
    assert any(h["topic"] == "宿泊費" for h in smart.hits("ホテル代の上限はいくら？"))
    assert sum(calls) > 100
    n = len(calls)
    smart.hits("精算はいつまで？")
    assert len(calls) == n


def test_search_falls_back_to_words_when_the_small_model_breaks(smart, monkeypatch):
    monkeypatch.setattr(smart.core.embedder, "query", lambda _t: (_ for _ in ()).throw(AIError("model_crashed", model=SEARCH)))
    r = smart.search.run("宿泊費の上限", smart.library.in_force("営業部"), 5)
    assert r["by"] == "words" and r["problem"] == "model_crashed" and r["hits"][0]["topic"] == "宿泊費"


# ---------------------------------------------------------------- answers
def test_answer_with_source_and_what_will_change(smart):
    events = smart.question("出張旅費規程の第7条では、宿泊費はいくらまで？")
    kinds = [e["type"] for e in events]
    assert kinds[0] == "valid" and kinds.index("sources") < kinds.index("notices") < kinds.index("delta") and "checked" in kinds
    assert events[0]["today"] and events[0]["day"] == "2026-12-22" and events[0]["by"] == "meaning"
    sources = next(e for e in events if e["type"] == "sources")["sources"]
    n = next(s["n"] for s in sources if s["title"] == "出張旅費規程" and "宿泊費" in s["heading"])
    coming = [x for x in next(e for e in events if e["type"] == "notices")["notices"] if x["code"] == "coming" and x["n"] == n]
    assert coming and coming[0]["date"] == "2027-04-01" and {w["op"] for w in coming[0]["words"]} == {"same", "add", "del"}


def test_answer_for_a_day_in_the_past_uses_the_old_version(smart):
    events = smart.question("去年の12月に出張したときの宿泊費の上限は？")
    assert events[0]["day"] == "2025-12-31" and not events[0]["today"]
    top = next(s for s in next(e for e in events if e["type"] == "sources")["sources"] if s["title"] == "出張旅費規程" and "宿泊費" in s["heading"])
    assert "第4版" in top["doc"]
    assert any(n["code"] == "changed_since" for n in next(e for e in events if e["type"] == "notices")["notices"])
    assert smart.question("宿泊費の上限は？", day="2025-12-31")[0]["day"] == "2025-12-31"


def test_without_a_model_the_clauses_are_shown_as_they_are(app):
    events = app.question("宿泊費の上限は？")
    assert events[-1]["type"] in ("no_ai", "ended") and any(e["type"] == "no_ai" and e["code"] == "no_model" for e in events)
    assert next(e for e in events if e["type"] == "sources")["sources"][0]["no"] == "第7条" and events[0]["by"] == "words"


def test_question_without_an_answer_is_kept_for_the_keepers(smart, monkeypatch):
    monkeypatch.setattr("ai_core.answer.stream", lambda *a, **k: iter([{"type": "sources", "sources": []}, {"type": "not_found"}]))
    for _ in range(2):
        smart.question("社員食堂のメニューは？")
    smart.question("社員食堂のメニューは？", day="2025-01-01")
    monkeypatch.setattr("ai_core.answer.stream", lambda *a, **k: iter([{"type": "sources", "sources": []}, {"type": "not_found", "dropped": "作り話"}]))
    smart.question("夕食のメニューは？")         # the rules may well answer this: not a gap
    assert [(m["question"], m["n"]) for m in smart.library.missed()] == [("社員食堂のメニューは？", 2)]


def test_a_better_fitting_document_that_is_over_is_named(smart):
    over = next(d for d in smart.library.all() if d["expires"] and d["expires"] < "2026-12-22")
    row = smart.search.rows([over])[-1]
    ended = [e for e in smart.question(row["text"].split("。")[0]) if e["type"] == "ended"]
    assert ended and ended[0]["doc"] == over["title"] and ended[0]["expires"] == over["expires"]


def test_what_may_go_to_a_commercial_api(smart, api):
    keys.save("compatible", "test-key-1")
    smart.core.runtime.stop()
    base = {"engine": "auto", "provider": "compatible", "provider_model": "m", "provider_url": api.url + "/v1", "confirm_external": False}
    smart.core.settings.update(base | {"external_max": "public"})
    assert any(e["type"] == "no_ai" for e in smart.question("宿泊費の上限は？")) and not api.requests        # company rules are not public
    smart.core.settings.update({"external_max": "internal"})
    events = smart.question("賞与の評価の係数は？", "人事部")
    assert any(s["level"] == "confidential" for e in events if e["type"] == "sources" for s in e["sources"]) and not api.requests
    assert next(e for e in smart.question("宿泊費の上限は？") if e["type"] == "route")["destination"] == "external" and "宿泊費" in api.sent
    # nothing is sent before the person has seen the text
    n = len(api.requests)
    smart.core.settings.update({"confirm_external": True})
    assert any(e["type"] == "confirm" for e in smart.question("宿泊費の上限は？")) and len(api.requests) == n
    assert not any(e["type"] == "confirm" for e in smart.question("宿泊費の上限は？", confirmed=True)) and len(api.requests) == n + 1


# ---------------------------------------------------------------- references and revisions
def test_broken_references_of_the_samples(app):
    found = {(f["a"]["title"], f["a"]["no"]): f for f in kind(app.checks.findings("総務部"), "reference")}
    assert {k: f["code"] for k, f in found.items()} == {("経費精算マニュアル", "3.3"): "moved", ("パソコン・スマートフォン利用手順", "3.2"): "no_clause", ("就業規則", "第22条"): "no_document"}
    assert found["経費精算マニュアル", "3.3"]["suggestion"]["no"] == "第8条"


def test_reference_to_an_existing_clause_is_fine(app):
    d = app.add("駐車場規程", "出張旅費規程第7条および情報セキュリティ規程による。この規程第1条も参照する。")
    assert not [f for f in kind(app.checks.findings("総務部"), "reference") if f["a"]["doc_id"] == d["id"]]


def test_reference_does_not_reveal_a_closed_document(app):
    """The clause names a document of another department: this person must not learn whether it exists."""
    app.add("報告規程", "評価は、秘密評価基準による。")
    a = [f["code"] for f in kind(app.checks.findings("営業部"), "reference") if f["a"]["title"] == "報告規程"]
    app.add("秘密評価基準", "評価は5段階とする。", scope="人事部")
    b = [f["code"] for f in kind(app.checks.findings("営業部"), "reference") if f["a"]["title"] == "報告規程"]
    assert a == b == ["no_document"] and not [f for f in kind(app.checks.findings("人事部"), "reference") if f["a"]["title"] == "報告規程"]


def test_changes_between_versions(app):
    docs = [d for d in app.library.all() if d["title"] == "出張旅費規程"]
    old, new, coming = (app.search.rows([d]) for d in sorted(docs, key=lambda d: d["effective"]))
    changes = revisions.compare(old, new)
    assert changes and {c["kind"] for c in changes} <= {"changed", "added", "removed", "moved"}
    for c in changes:
        if c["kind"] == "changed":        # the marked words give back both texts
            assert "".join(w["text"] for w in c["words"] if w["op"] != "add") == c["old"]["text"] and "".join(w["text"] for w in c["words"] if w["op"] != "del") == c["new"]["text"]
    assert revisions.compare(new, new) == [] and revisions.compare(new, coming)


def test_impact_of_a_revision(app):
    http_like = [r for r in app.search.rows(app.library.in_force("総務部")) if r["title"] != "出張旅費規程"]
    docs = sorted((d for d in app.library.all() if d["title"] == "出張旅費規程"), key=lambda d: d["effective"])
    changes = revisions.compare(app.search.rows([docs[0]]), app.search.rows([docs[1]]))
    found = revisions.impact(changes, "出張旅費規程", http_like, lambda row, rows: [(1.0, r) for r in rows if r["title"] == "経費精算マニュアル"])
    assert {(x["why"], x["clause"]["no"]) for x in found if x["clause"]["title"] == "経費精算マニュアル"} >= {("reference", "3.3"), ("old_value", "3.2")}


def test_the_same_amount_for_something_else_is_no_impact(app):
    old = [{"clause": 1, "no": "第7条", "topic": "宿泊費", "heading": "第7条（宿泊費）", "text": "1泊10,000円とする。"}]
    new = [dict(old[0], clause=2, text="1泊12,000円とする。")]
    others = [{"clause": 3, "no": "3.2", "topic": "ホテル代", "text": "1泊10,000円までです。"}, {"clause": 4, "no": "第2条", "topic": "交際費", "text": "1人10,000円までとする。"}]
    assert [x["clause"]["clause"] for x in revisions.impact(revisions.compare(old, new), "出張旅費規程", others, lambda row, rows: [(1.0, r) for r in rows])] == [3]


# ---------------------------------------------------------------- contradictions
def test_what_differs_between_two_clauses():
    t = conflicts.tension
    assert t("7日以内に出す。", "10日以内に出す。") == ["number"] and t("2週間以内に出す。", "14日以内に出す。") == [] and t("1万円までとする。", "10,000円までとする。") == []
    assert "allowed" in t("私物の端末を使ってはならない。", "私物の端末を使うことができる。") and "who" in t("総務部長が承認する。", "経理部長が承認する。")
    assert t("領収書を付ける。", "領収書を付けて出す。") == []
    assert t("午前11時で締め切る。", "正午までに受け付ける。") == ["number"] and t("前日までに申請する。", "当日の朝に申請する。") == ["number"] and t("午後5時まで", "17時まで") == []
    assert t("年四回開く。", "年2回開く。") == ["number"] and t("毎月1回変える。", "1か月ごとに1回変える。") == [] and t("半額を払う。", "50%を払う。") == []
    assert t("賞与は7月と12月に支給する。", "賞与は6月と12月に支給する。") == ["number"] and t("2025年4月1日から適用する。", "2026年4月1日から適用する。") == []
    assert conflicts.items("第6条（日当）", "宿泊を伴う出張は2,500円") != conflicts.items("2.1 ホテル代", "1泊11,000円まで") and conflicts.items("第5条（宿泊費）", "") == conflicts.items("2.1 ホテル代", "")
    assert t("日当は、1日2,500円とする。", "10日以内に精算する。") == [] and t("変更は求めない。", "3か月ごとに変更してください。") == ["allowed"]
    assert t("5営業日以内に出す。", "2週間以内に出す。") == ["number"] and t("5年間保管する。", "審査に5営業日かかる。") == []
    assert "order" in t("先に手袋を外し、その後でエプロンを外す。", "まずエプロンを外し、最後に手袋を外す。") and "order" not in t("先に手袋を外し、その後でエプロンを外す。", "手袋を外してから、エプロンを外す。")
    assert "allowed" in t("飲食のもてなしを受けてはならない。", "お茶は、その場でいただいてよい。")
    assert t("2 年次有給休暇は、3営業日前までに申請する。", "申請は、3営業日前までです。") == [] and t("18 歳以上なら運転してよい。", "満 21 歳以上に限る。") == ["number"]
    assert t("有給休暇は、1日又は半日を単位として取得できる。", "有給休暇は、10日を与える。") == []
    assert t("統一の書式を使う。一般の社員も同じ。", "一部の社員は書式を使う。") == []


def test_topics_are_nouns_and_documents_have_names():
    a, b = {"title": "出張旅費規程", "topic": "宿泊費"}, {"title": "経費精算マニュアル", "topic": "ホテル代"}
    assert [conflicts._topic(t, a, b) for t in ("旅費の精算期限です。", "在宅勤務の制限についてです。", "経費精算マニュアルです。", "宿泊費の上限", "")] == ["旅費の精算期限", "在宅勤務の制限", "宿泊費", "宿泊費の上限", "宿泊費"]


def test_comparison_finds_marks_and_remembers(smart):
    smart.add("鍵の規程", "鍵は、使い終わった日から7日以内に総務部へ返す。", topic="鍵の返却")
    smart.add("鍵の手順", "鍵は、使い終わった日から10日以内に総務部へ返す。", topic="鍵の返却")
    first = smart.checks.findings("営業部")
    assert first["unread"] >= 1 and not kind(first, "conflict") and not kind(first, "suspect")
    smart.checks.start()
    smart.checks.wait(60)
    assert smart.checks.progress["state"] == "done" and smart.checks.progress["done"] == smart.checks.progress["total"]
    f = next(f for f in kind(smart.checks.findings("営業部"), "conflict") if f["a"]["title"].startswith("鍵"))
    assert {f["a"]["quote"], f["b"]["quote"]} == {"鍵は、使い終わった日から7日以内に総務部へ返す。", "鍵は、使い終わった日から10日以内に総務部へ返す。"}
    assert f[f["first"]["side"]]["title"] == "鍵の規程" and f["first"]["why"] == "rank"
    smart.checks.start()
    smart.checks.wait(60)
    assert smart.checks.progress["total"] == 0              # nothing is read twice
    n = [x for x in next(e for e in smart.question("使い終わった鍵は、いつまでに総務部へ返す？") if e["type"] == "notices")["notices"] if x["code"] == "conflict"]
    assert n and "鍵" in n[0]["other"]["title"]


def test_invented_quotes_are_never_shown(smart, monkeypatch, model):
    smart.core.runtime.stop()
    monkeypatch.setenv("FAKE_LLAMA", "wrong")
    smart.core.runtime.start(model("qwen3.5-4b"))
    smart.add("鍵の規程", "鍵は、使い終わった日から7日以内に総務部へ返す。", topic="鍵の返却")
    smart.add("鍵の手順", "鍵は、使い終わった日から10日以内に総務部へ返す。", topic="鍵の返却")
    smart.checks.start()
    smart.checks.wait(60)
    assert smart.checks.progress["done"] >= 1 and not kind(smart.checks.findings("総務部"), "conflict")


def test_contradiction_with_a_closed_document_is_only_for_those_who_see_both(smart):
    smart.add("鍵の規程", "鍵は、使い終わった日から7日以内に総務部へ返す。", topic="鍵の返却")
    smart.add("鍵の内規", "鍵は、使い終わった日から10日以内に総務部へ返す。", topic="鍵の返却", scope="人事部")
    smart.checks.start()
    smart.checks.wait(60)
    see = lambda dept: [f for f in kind(smart.checks.findings(dept), "conflict") if "鍵の内規" in (f["a"]["title"], f["b"]["title"])]      # noqa: E731
    assert len(see("人事部")) == 1 and see("営業部") == [] and see("総務部") == []
    key = see("人事部")[0]["key"]
    with pytest.raises(AIError) as e:
        smart.checks.set_state(key, "fixed", "", "x", "総務部")
    assert e.value.code == "finding_missing"
    out = json.dumps(smart.question("使い終わった鍵は、いつまでに総務部へ返す？", "営業部"), ensure_ascii=False)
    assert "内規" not in out and "10日" not in out


def test_without_a_model_there_are_only_suspicions(app):
    f = app.checks.findings("営業部")
    assert kind(f, "suspect") and not kind(f, "conflict") and all(x["why"] == "" and x["a"]["quote"] in x["a"]["text"] and x["b"]["quote"] in x["b"]["text"] for x in kind(f, "suspect"))
    assert ("第10条", "3.4") in {(x["a"]["no"], x["b"]["no"]) for x in kind(f, "suspect")} and "年次有給休暇" not in {x["topic"] for x in kind(f, "suspect")}
    with pytest.raises(AIError) as e:
        app.checks.start()
    assert e.value.code == "check_no_model"


def test_findings_wait_until_the_meaning_is_known(smart):
    smart.add("鍵の規程", "鍵は、使い終わった日から7日以内に総務部へ返す。", topic="鍵の返却", learn=False)
    first = smart.checks.findings("営業部")
    assert not first["ready"] and first["unread"] == 0          # not 「0件」 but 「準備中」 on the screen
    smart.search._thread.join(20)
    assert smart.checks.findings("営業部")["ready"]


def test_state_and_note_are_kept_and_a_changed_clause_opens_again(smart):
    a = smart.add("鍵の規程", "鍵は、使い終わった日から7日以内に総務部へ返す。", topic="鍵の返却")
    smart.add("鍵の手順", "鍵は、使い終わった日から10日以内に総務部へ返す。", topic="鍵の返却")
    smart.checks.start()
    smart.checks.wait(60)
    f = next(f for f in kind(smart.checks.findings("総務部"), "conflict") if f["a"]["title"].startswith("鍵"))
    smart.checks.set_state(f["key"], "fine", "確認済み", "担当", "総務部")
    f = next(x for x in smart.checks.findings("総務部")["findings"] if x["key"] == f["key"])
    assert (f["state"], f["note"], f["who"]) == ("fine", "確認済み", "担当")
    assert not [n for e in smart.question("使い終わった鍵は、いつまでに総務部へ返す？") if e["type"] == "notices" for n in e["notices"] if n["code"] == "conflict"]
    smart.library.delete(a["id"])
    smart.add("鍵の規程", "鍵は、使い終わった日から5日以内に総務部へ返す。", topic="鍵の返却")
    assert smart.checks.findings("総務部")["unread"] >= 1       # the new text has to be read


def test_dates_that_need_attention(app):
    f = app.checks.findings("総務部")
    assert {x["kind"] for x in f["findings"]} >= {"expired", "review", "reference"}
    app.library.add("日付なし.md", "# 掲示板の使い方\n\n公開範囲：全社\n\n第1条（掲示）\n掲示は1か月までとする。".encode(), "総務部")
    assert [x["doc"]["title"] for x in kind(app.checks.findings("営業部"), "no_date")] == ["掲示板の使い方"]


# ---------------------------------------------------------------- files, folders, corrections
def test_the_same_file_twice(app):
    app.add("鍵の規程", "鍵を返す。")
    with pytest.raises(AIError) as e:
        app.add("鍵の規程", "鍵を返す。")
    assert e.value.code == "doc_duplicate"


def test_folder_is_read_again_and_never_changed(app, tmp_path):
    root = tmp_path / "規程"
    (root / "人事部").mkdir(parents=True)
    a, b = root / "a.md", root / "人事部" / "b.md"
    a.write_text(RULE.format(title="甲規程", number="甲-1", start="2026年4月1日", version="第1版", scope="全社", topic="鍵", text="鍵は7日以内に返す。"), "utf-8")
    b.write_text("# 乙の内規\n\n施行日：2026年4月1日\n\n第1条（評価）\n評価は5段階とする。", "utf-8")
    (root / "壊れた.docx").write_bytes(b"PK broken")
    f = app.library.add_folder(str(root))
    assert (f["result"]["added"], [x["code"] for x in f["result"]["failed"]]) == (2, ["doc_broken"])
    assert next(d for d in app.library.all() if d["title"] == "乙の内規")["scope"] == ["人事部"]
    d = next(d for d in app.library.all() if d["title"] == "甲規程")
    app.library.update(d["id"], {"owner": "経理部"})
    a.write_text(a.read_text("utf-8").replace("7日", "3日"), "utf-8")
    b.unlink()
    r = app.library.sync(f["id"])["result"]
    assert (r["added"], r["updated"], r["removed"], r["same"]) == (0, 1, 1, 0)
    d = next(d for d in app.library.all() if d["title"] == "甲規程")
    assert d["owner"] == "経理部" and "3日" in app.library.text(d["id"])            # the correction by hand stays
    assert sorted(p.name for p in root.rglob("*") if p.is_file()) == ["a.md", "壊れた.docx"]


@pytest.mark.parametrize("path,code", [(Path.cwd().anchor, "folder_wide"), (str(Path.home()), "folder_wide"), ("relative", "folder_missing"), (str(Path.cwd() / "nowhere" / "at" / "all"), "folder_missing")])
def test_folders_that_are_refused(app, path, code):
    with pytest.raises(AIError) as e:
        app.library.add_folder(path)
    assert e.value.code == code


# ---------------------------------------------------------------- HTTP, texts, samples
def test_ask_over_http_saves_only_what_helped(http):
    me = who(http, "営業部")
    lines = [json.loads(x) for x in http.post("/api/ask", json={"question": "宿泊費の上限は？", "me": me}).text.splitlines()]
    assert lines[0]["type"] == "start" and lines[1]["type"] == "valid"
    assert http.get("/core/savings").json()["minutes"] == 0
    for _ in range(2):
        http.post("/api/useful", json={"id": lines[0]["id"], "useful": True})
    assert http.get("/core/savings").json()["minutes"] == 8
    http.post("/api/useful", json={"id": lines[0]["id"], "useful": False})
    assert http.get("/core/savings").json()["minutes"] == 0
    assert http.post("/api/ask", json={"question": "x", "me": me, "day": "2026-1-1"}).status_code == 400 and http.post("/api/ask", json={"question": "x", "me": 999}).status_code == 404


def test_finding_marked_as_fixed_counts_once(http):
    me = who(http, "総務部")
    f = next(f for f in http.get(f"/api/checks?me={me}").json()["findings"] if f["kind"] == "reference")
    for state, minutes in (("fixed", 30), ("fixed", 30), ("fine", 0)):
        assert http.put(f"/api/checks/{f['key']}?me={me}", json={"state": state, "note": "確認"}).status_code == 200
        assert http.get("/core/savings").json()["minutes"] == minutes
    assert http.put(f"/api/checks/{f['key']}?me={me}", json={"state": "nonsense"}).status_code == 404


def test_practice_file_upload_correction_and_removal(http):
    me = who(http, "総務部")
    d = http.post(f"/api/practice?me={me}").json()
    assert d["title"] == "駐車場利用規程" and http.post(f"/api/practice?me={me}").json()["error"]["code"] == "doc_duplicate"
    assert http.put(f"/api/docs/{d['id']}?me={me}", json={"scope": ["総務部"], "level": "confidential"}).json()["scope"] == ["総務部"]
    assert http.get(f"/api/docs/{d['id']}?me={who(http, '営業部')}").status_code == 404
    assert http.delete(f"/api/docs/{d['id']}?me={me}").status_code == 200
    r = http.post(f"/api/docs?me={me}", files={"file": ("空.txt", b"  ")})
    assert r.status_code == 400 and r.json()["error"]["code"] == "doc_empty"


def test_samples_can_be_removed_and_restored(http):
    assert http.get("/api/info").json()["samples"]
    http.delete("/api/samples")
    me = who(http, "営業部")
    assert http.get(f"/api/docs?me={me}").json() == [] and http.get(f"/api/checks?me={me}").json()["findings"] == []
    lines = [json.loads(x) for x in http.post("/api/ask", json={"question": "宿泊費の上限は？", "me": me}).text.splitlines()]
    assert lines[-1]["type"] in ("no_ai", "not_found")
    http.post("/api/samples")
    assert len(http.get(f"/api/docs?me={me}").json()) > 10


def test_mcp_offers_only_what_is_open_to_everybody(home):
    import asyncio
    from shirubase import mcp_app
    app = App()
    server = mcp_app.create(app.library, app.search)
    call = lambda name, args: asyncio.run(server.call_tool(name, args))        # noqa: E731
    out = str(call("find_rule", {"question": "賞与の評価の係数"})) + str(call("list_rules", {}))
    assert "人事評価" not in out and "出張旅費規程" in out
    assert "第4版" in str(call("find_rule", {"question": "宿泊費の上限", "day": "2025-12-31"}))


def test_samples_work_on_any_day(tmp_path):
    """The years in the samples follow the calendar: every planted problem is there whenever the app is started."""
    for n, today in enumerate((date(2027, 1, 5), date(2027, 3, 31), date(2027, 4, 1), date(2028, 9, 30))):
        lib = Library(tmp_path / f"{n}.db", today=lambda: today)
        states = lib.states(lib.all())
        assert set(states.values()) == {"current", "old", "coming", "expired"}, today
        assert len([d for d in lib.in_force("営業部") if d["title"] == "出張旅費規程"]) == 1


def test_locales():
    texts = {c["code"]: json.loads((LOCALES / f"{c['code']}.json").read_text("utf-8")) for c in i18n.languages(LOCALES)}
    assert set(texts) == {"ja", "zh", "en"}
    for lang, data in texts.items():
        assert data.keys() == texts["ja"].keys(), lang
        for key, value in data.items():
            assert value.strip() and sorted(re.findall(r"{\w+}", value)) == sorted(re.findall(r"{\w+}", texts["ja"][key])), (lang, key)


def test_every_text_on_the_screen_exists():
    code = (ROOT / "apps/03-shirubase/shirubase/static/app.js").read_text("utf-8")
    known = set(json.loads((LOCALES / "ja.json").read_text("utf-8"))) | set(json.loads((ROOT / "packages/ai-core/ai_core/locales/ja.json").read_text("utf-8")))
    used = set(re.findall(r'\bt\("([a-z_.0-9]+)"', code)) | {f"error.{c}" for f in (ROOT / "apps/03-shirubase/shirubase").glob("*.py") for c in re.findall(r'AIError\("([a-z_]+)"', f.read_text("utf-8"))}
    assert not used - known
