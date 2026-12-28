"""The memory must never give a wrong old answer. No model and no network is needed for these tests."""
import json
import re
import sys
import threading
import time
from array import array
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ai_core.errors import AIError
from stratadb import ask, costs, match, samples
from stratadb.library import Library
from stratadb.memory import Memory, passage_id
from stratadb.store import Native, Plain, StoreError, library, open_store

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import quality  # noqa: E402

NOW = datetime(2026, 12, 27, 10, 0)
TODAY = NOW.date()
CTX = "0" * 32
ENGINES = ["python", *(["rust"] if library() else [])]
ALWAYS = array("f", [1.0, 0, 0, 0])          # the worst case: the vectors find every question similar to every other


def same(a, b, lang="ja", day=TODAY, day_b=None):
    return match.compare(match.read(a, lang, day), match.read(b, lang, day_b or day))


# ---------------------------------------------------------------- are two questions the same?
@pytest.mark.parametrize("a, b", [
    ("出張の宿泊費の上限はいくらですか", "出張のホテル代っていくらまで？"), ("有給休暇は何日前までに申請すればいいですか", "有休の申請期限は何日前？"), ("5万円の領収書に収入印紙は必要ですか", "50,000円の領収書に収入印紙は要りますか？"),
    ("第2四半期の売上を教えて", "Q2の売上はいくらですか"), ("３号機の非常停止ボタンはどこにありますか", "三号機の非常停止ボタンの場所を教えてください"), ("半年後の有給は何日ですか", "6か月後の有給の日数を教えてください")])
def test_other_words_same_question(a, b):
    assert same(a, b)["same"], same(a, b)


@pytest.mark.parametrize("a, b, why", [
    ("勤続10年の退職金はいくらですか", "勤続20年の退職金はいくらですか", "number"), ("3日前までに申請できますか", "3か月前までに申請できますか", "number"), ("1.5倍の割増になるのはどんなとき", "15倍の割増になるのはどんなとき", "number"),
    ("11月の売上はいくらですか", "12月の売上はいくらですか", "number"), ("今月の売上はいくらですか", "先月の売上はいくらですか", "time"), ("2025年4月の売上を教えて", "2024年4月の売上を教えて", "number"),
    ("田中さんの内線番号を教えて", "田口さんの内線番号を教えて", "words"), ("大阪支店の住所はどこですか", "名古屋支店の住所はどこですか", "words"),
    ("USBメモリは使えますか", "USBメモリが使えないのはどんなときですか", "negation"), ("領収書がある場合の精算方法は？", "領収書がない場合の精算方法は？", "negation"),
    ("宿泊費の上限はいくらですか", "日当の上限はいくらですか", "words"), ("出張の宿泊費はいくらですか", "出張の宿泊費はいつ振り込まれますか", "kind"), ("名古屋から福岡への送料はいくらですか", "福岡から名古屋への送料はいくらですか", "direction"),
    ("契約社員から正社員になれますか", "正社員から契約社員になれますか", "direction"), ("鈴木さんが佐藤さんに渡した資料はどれですか", "佐藤さんが鈴木さんに渡した資料はどれですか", "direction"),
    ("「弊社」の使い方を教えて", "「小社」の使い方を教えて", "quote"), ("見積もりを断るメールを書いて", "見積もりを断られたときのメールを書いて", "direction"), ("80人に増えた理由は何ですか", "80人増えた理由は何ですか", "number"),
    ("研修は何日間ですか", "研修は何日からですか", "kind"), ("原価1000円の商品の売価はいくらですか", "売価1000円の商品の原価はいくらですか", "direction")])
def test_a_small_difference_is_a_difference(a, b, why):
    for x, y in ((a, b), (b, a)):
        c = same(x, y)
        assert not c["same"], c
        assert why in c["hard"] + c["soft"] + (["words"] if any(c["words"]) else []), c


@pytest.mark.parametrize("lang, a, b", [
    ("zh", "上海到成都的运费是多少", "成都到上海的运费是多少"), ("zh", "员工增加到80人的原因是什么", "员工增加了80人的原因是什么"), ("zh", "这个月的销售额是多少", "上个月的销售额是多少"), ("zh", "U盘可以用吗", "U盘不可以用吗"), ("zh", "王敏的分机号是多少", "王明的分机号是多少"),
    ("en", "Can part-time staff join the plan?", "Do part-time staff have to join the plan?"), ("en", "Did Karen send the contract to Northgate?", "Did Northgate send the contract to Karen?"), ("en", "Translate this email into German", "Translate this email from German"),
    ("en", "What does the SUMIF function do?", "What does the SUMIFS function do?"), ("en", "Which customers have paid?", "Which customers have not paid?"), ("en", "What was the revenue in March?", "What was the revenue in May?")])
def test_differences_in_chinese_and_english(lang, a, b):
    assert not same(a, b, lang)["same"] and not same(b, a, lang)["same"]


@pytest.mark.parametrize("lang, question", [("ja", "先月の売上はいくらですか"), ("ja", "今日の会議は何時からですか"), ("ja", "金曜日の会議は何時からですか"), ("ja", "最新の規程はどれですか"), ("zh", "上个月的销售额是多少"), ("en", "What was our revenue last month?")])
def test_the_same_words_on_another_day(lang, question):
    assert same(question, question, lang)["same"] is True
    assert "time" in same(question, question, lang, TODAY, TODAY + timedelta(days=40))["hard"]


def test_a_month_without_a_year_is_another_one_next_year():
    q = "11月の売上はいくらですか"
    assert same(q, q, day=date(2026, 12, 1), day_b=date(2026, 12, 20))["same"]
    assert not same(q, q, day=date(2026, 12, 1), day_b=date(2027, 12, 1))["same"]


def test_three_sets_of_independent_questions_do_not_get_worse():
    """1,720 pairs that need another answer, with vectors that find everything similar. See scripts/quality.py for what was measured blind."""
    least = {"a": 100, "b": 38, "c": 100}
    for name in "abc":
        rows = json.loads((Path(__file__).parent / f"pairs/{name}.json").read_text(encoding="utf-8"))
        out, wrong = quality.judge(rows)
        assert not wrong and out["all", "same", "used"] >= least[name], (name, wrong, out["all", "same", "used"])


# ---------------------------------------------------------------- the store
@pytest.fixture(params=ENGINES)
def engine(request):
    return request.param


@pytest.fixture
def store(engine, tmp_path):
    s, _ = open_store(tmp_path / "s", sync=False, engine=engine)
    yield s
    s.close()


def test_store_reads_what_was_written(store):
    store.write([(b"a:1", b"one", 0), (b"a:2", "二".encode(), 0), (b"b:1", b"", 0)])
    assert store.get(b"a:2").decode() == "二" and store.get(b"b:1") == b"" and store.get(b"zz") is None
    assert [k for k, _ in store.scan(b"a:")] == [b"a:1", b"a:2"] and len(store.scan(b"a:", 1)) == 1
    store.write([(b"a:1", None, 0), (b"a:3", b"x", 0)])
    assert [k for k, _ in store.scan(b"a:")] == [b"a:2", b"a:3"]
    assert store.verify()["ok"] and store.stats()["bytes"] > 0


def test_store_forgets_in_time(store):
    store.write([(b"k", b"v", int(time.time() * 1000) + 250), (b"old", b"v", 1)])
    assert store.get(b"k") == b"v" and store.get(b"old") is None
    time.sleep(.4)
    assert store.get(b"k") is None and store.scan(b"") == []


def test_store_writes_all_or_nothing(store):
    with pytest.raises(StoreError):
        store.write([(b"x", b"1", 0), (b"v:bad", b"abc", 0)])          # no vector: 3 bytes
    assert store.get(b"x") is None


def test_store_finds_near_vectors(store):
    for i, v in enumerate(([1, 0], [.8, .6], [0, 1])):
        store.write([(f"v:c:ja:{i}".encode(), array("f", v).tobytes(), 0)])
    store.write([(b"v:c:en:9", array("f", [1, 0]).tobytes(), 0)])
    near = store.nearest(b"v:c:ja:", array("f", [1, 0]), 2)
    assert [k[-1:] for k, _ in near] == [b"0", b"1"] and near[1][1] == pytest.approx(.8)
    store.write([(b"v:c:ja:0", None, 0)])
    assert store.nearest(b"v:c:ja:", array("f", [1, 0]), 1)[0][0] == b"v:c:ja:1"


def test_store_survives_a_restart_and_only_one_may_open_it(engine, tmp_path):
    s, _ = open_store(tmp_path / "s", engine=engine)
    s.write([(b"k", b"v", 0), (b"v:c:ja:1", array("f", [1, 0]).tobytes(), 0)])
    with pytest.raises(StoreError) as e:
        open_store(tmp_path / "s", engine=engine)
    assert e.value.code == "locked"
    s.close()
    with pytest.raises(StoreError):
        s.get(b"k")
    s, _ = open_store(tmp_path / "s", engine=engine)
    assert s.get(b"k") == b"v" and len(s.nearest(b"v:", array("f", [1, 0]), 5)) == 1
    s.backup(tmp_path / "copy")
    s.close()
    assert any((tmp_path / "copy").iterdir())


def test_store_with_several_threads(store):
    def work(n):
        for i in range(60):
            store.write([(f"t:{n}:{i:03}".encode(), b"x" * 50, 0)])
            store.scan(b"t:", 5)
    threads = [threading.Thread(target=work, args=(n,)) for n in range(4)]
    [t.start() for t in threads], [t.join() for t in threads]
    assert len(store.scan(b"t:")) == 240


@pytest.mark.skipif(not library(), reason="the Rust engine is not built on this computer")
def test_moving_from_the_spare_engine_to_rust(tmp_path):
    spare = Plain(tmp_path / "python")
    spare.write([(b"k", b"v", 0), (b"soon", b"v", int(time.time() * 1000) + 60_000)])
    spare.close()
    s, why = open_store(tmp_path)
    assert isinstance(s, Native) and why == "" and s.get(b"k") == b"v" and s.get(b"soon") == b"v"
    s.close()
    s, why = open_store(tmp_path, engine="python")
    assert why == "left_behind"
    s.close()


# ---------------------------------------------------------------- the memory
def source(text, doc="規程", level="internal"):
    return {"id": passage_id(doc, "", text), "doc": doc, "heading": "", "text": text, "level": level}


A, B = source("宿泊費は12,000円まで。"), source("日当は2,500円。")
SECRET = source("評価Aの昇給率は4％。", level="confidential")


@pytest.fixture
def memory(engine, tmp_path):
    m = Memory(tmp_path / "m", lambda _t: ALWAYS, sync=False, engine=engine)
    m._put([(f"p:{s['id']}", (NOW - timedelta(days=30)).isoformat().encode()) for s in (A, B, SECRET)])
    yield m
    m.close()


def keep(m, question="宿泊費の上限はいくらですか", text="12,000円です[1]。", app="stratadb", src=(A,), when=NOW - timedelta(days=3), **more):
    return m.remember(app, question, text, lang="ja", context=CTX, sources=list(src), seen=list(src), cited=[1], when=when, **{"model": "claude-opus-5-6", "place": "external", "tokens_in": 1_000_000, "tokens_out": 100_000, "seconds": 5, **more})


def look(m, question="宿泊費の上限はいくらですか", now=(A, B), app="stratadb", today=NOW, **more):
    return m.lookup(app, question, lang="ja", context=more.pop("context", CTX), now=list(now), today=today, **more)


def test_the_same_question_gets_the_old_answer(memory):
    eid = keep(memory)
    r = look(memory)
    assert (r["kind"], r["how"], r["entry"]["id"], r["entry"]["asked_at"]) == ("hit", "exact", eid, "2026-12-24T10:00:00")
    r = look(memory, "ホテル代っていくらまで？")
    assert (r["kind"], r["how"]) == ("hit", "same") and r["entry"]["question"] == "宿泊費の上限はいくらですか"


def test_an_alike_question_is_only_shown_as_a_question(memory):
    keep(memory)
    r = look(memory, "海外の宿泊費の上限はいくらですか")
    assert r["kind"] == "near" and r["differs"] == [[], ["海外"]]
    assert look(memory, "宿泊費の上限はいつ変わりましたか")["kind"] == "none"
    assert memory.saved(now=NOW)["hits"] == 0


def test_without_the_search_model_only_the_very_same_question(tmp_path):
    m = Memory(tmp_path / "m", None, sync=False)
    m._put([(f"p:{A['id']}", b"2026-01-01T00:00:00")])
    keep(m)
    assert look(m, "宿泊費の上限は いくらですか？", now=[A])["kind"] == "hit"          # spaces and the question mark do not count
    assert look(m, "ホテル代っていくらまで？", now=[A])["kind"] == "none"
    m._embed = lambda _t: ALWAYS          # the model arrives later
    assert m.add_missing_vectors() == 1 and look(m, "ホテル代っていくらまで？", now=[A])["kind"] == "hit"
    m.close()


def test_a_changed_text_ends_the_old_answer(memory):
    keep(memory)
    changed = source("宿泊費は15,000円まで。")
    assert look(memory, now=[changed, B])["kind"] == "none" and memory.log(1)[0]["how"] == "source_changed"
    assert look(memory)["kind"] == "hit"
    assert memory.outdate({A["id"]}) == 1
    assert look(memory)["kind"] == "none" and memory.entries()[0]["state"] == "stale"


def test_a_newer_text_ends_the_old_answer(memory):
    keep(memory)
    late = source("附則：1月から宿泊費は16,000円とする。")
    assert look(memory, now=[A, late])["kind"] == "none" and memory.log(1)[0]["how"] == "source_new"
    keep(memory, "宿泊費の上限はいくらですか", "16,000円です[1]。", src=(A, late), when=NOW + timedelta(hours=1))
    r = look(memory, now=[A, late], today=NOW + timedelta(hours=2))
    assert r["entry"]["text"] == "16,000円です[1]。" and len(memory.entries()) == 1          # one question, one answer


def test_who_may_not_read_the_text_does_not_get_the_answer(memory):
    keep(memory, "評価がAの昇給率は何%ですか", "4％です[1]。", src=(SECRET,), place="local")
    r = look(memory, "評価がAの昇給率は何%ですか", now=[A, B])
    assert r == {"kind": "none"} == look(memory, "だれも知らない質問ですか", now=[A, B])          # no sign that something is there
    row = next(x for x in memory.log() if x["how"] == "no_access")
    assert row["question"] == "" and row["old"] == ""
    assert look(memory, "評価がAの昇給率は何%ですか", now=[A, B, SECRET])["kind"] == "hit"


def test_hr_and_the_others_have_answers_of_their_own(memory):
    """Somebody without the right asks the same: what he is told must neither replace the answer for HR nor be given to HR."""
    q = "評価がAの昇給率は何%ですか"
    hr = keep(memory, q, "4％です[1]。", src=(SECRET,), place="local")
    other = keep(memory, q, "規程には書かれていません[1]。", when=NOW - timedelta(days=1))
    assert {e["id"] for e in memory.entries()} == {hr, other}
    assert look(memory, q, now=[A, B, SECRET], shown=[SECRET, A])["entry"]["id"] == hr
    assert look(memory, q, now=[A, B], shown=[A])["entry"]["id"] == other


def test_a_text_that_was_seen_but_not_quoted_counts_too(memory):
    memory.remember("stratadb", "昇給の決め方を教えて", "規程にあります[1]。", lang="ja", context=CTX, sources=[A, SECRET], seen=[A, SECRET], cited=[1], when=NOW - timedelta(days=1))
    assert look(memory, "昇給の決め方を教えて", now=[A])["kind"] == "none"


def test_apps_are_separate_until_both_share(memory):
    memory.connect("localmind", True, False, False), memory.connect("shirubase", True, False, False)
    keep(memory, app="localmind")
    assert look(memory, app="localmind")["kind"] == "hit"
    assert look(memory, app="shirubase")["kind"] == "none"
    memory.connect("localmind", True, True, True)
    assert look(memory, app="shirubase")["kind"] == "none"
    memory.connect("shirubase", True, True, True)
    assert look(memory, app="shirubase")["kind"] == "hit"
    keep(memory, "昇給率は何%ですか", "4％です[1]。", app="localmind", src=(SECRET,), place="local")
    assert look(memory, "昇給率は何%ですか", now=[SECRET], app="localmind")["kind"] == "hit"
    assert look(memory, "昇給率は何%ですか", now=[SECRET], app="shirubase")["kind"] == "none"          # confidential: never in another app
    memory.connect("localmind", False, True, True)
    assert look(memory, app="localmind")["kind"] == look(memory, app="shirubase")["kind"] == "none"


def test_confidential_answers_are_kept_only_where_a_person_allowed_it(memory):
    memory.connect("localmind", True, False, False)
    assert keep(memory, app="localmind", src=(SECRET,)) is None
    assert keep(memory, "山田太郎さんの電話番号は？", "090-1234-5678です[1]。", app="localmind") is None          # found by the rules, whatever the app says
    assert keep(memory, app="helpdesk") is None          # not connected
    assert memory.entries() == []


def test_an_app_is_known_by_its_key(memory):
    memory.connect("localmind", True, False, False), memory.connect("shirubase", False, False, False)
    key = memory.keys()["localmind"]
    assert memory.app_of(key) == "localmind" and list(memory.keys()) == ["localmind"]
    for wrong in ("", "localmind", key + "x", "日本"):
        with pytest.raises((AIError, TypeError)):
            memory.app_of(wrong)


def test_other_instructions_are_other_answers(memory):
    keep(memory)
    assert look(memory, context="1" * 32)["kind"] == "none"


def test_a_person_can_say_that_it_is_the_same(memory):
    eid = keep(memory)
    r = look(memory, "国内の宿泊費の上限はいくらですか")
    assert r["kind"] == "near"
    got = memory.same(eid, "国内の宿泊費の上限はいくらですか", "stratadb", lang="ja", now=[A, B], shown=[A], log=r["log"], today=NOW)
    assert got["entry"]["text"] == "12,000円です[1]。"
    assert look(memory, "国内の宿泊費の上限はいくらですか")["how"] == "exact"
    assert look(memory, "海外の宿泊費の上限はいくらですか")["kind"] == "near"          # only this wording was learnt, no rule
    for bad in ("宿泊費の上限は3泊でいくらですか", "宿泊費の上限はいつ変わりますか"):
        with pytest.raises(AIError):
            memory.same(eid, bad, "stratadb", lang="ja", now=[A, B], shown=[A], today=NOW)


def test_asking_again_replaces_the_answer_and_takes_the_saving_back(memory):
    eid = keep(memory)
    r = look(memory)
    assert memory.saved(now=NOW)["yen"] > 0
    memory.rejected(r["log"])
    s = memory.saved(now=NOW)
    assert s["yen"] == 0 and s["hits"] == 0 and s["again"] == 1
    new = keep(memory, text="13,000円です[1]。", when=NOW, replaces=eid)
    assert [e["id"] for e in memory.entries()] == [new] and look(memory, today=NOW + timedelta(minutes=1))["entry"]["text"].startswith("13,000")


def test_answers_expire(memory):
    memory.settings({"days": 5})
    keep(memory, when=NOW - timedelta(days=4000))
    time.sleep(.02)
    assert look(memory)["kind"] == "none"


# ---------------------------------------------------------------- money
def test_the_saving_is_the_formula(memory):
    keep(memory)          # 1,000,000 tokens in, 100,000 out, 4 and 20 dollars, 150 yen
    look(memory), look(memory)
    s = memory.saved(now=NOW)
    assert s["yen"] == 2 * (4 + 2) * 150 == 1800 and s["hits"] == 2 and s["rows"][0]["count"] == 2 and s["waited"] == 10
    assert sum(d["yen"] for d in s["days"]) == s["yen"] and len(s["days"]) == 30
    memory.settings({"rate": 100})
    assert memory.saved(now=NOW)["yen"] == 1200
    memory.settings({"prices": {"claude-opus-5-6": {"in": 1, "out": 0}}})
    assert memory.saved(now=NOW)["yen"] == 200
    assert memory.saved(now=NOW + timedelta(days=31))["yen"] == 0


def test_local_answers_save_no_money_and_unknown_prices_are_named(memory):
    keep(memory, place="local", model="Qwen3.5 4B")
    look(memory)
    keep(memory, "日当はいくらですか", src=(B,), model="mystery-1")
    look(memory, "日当はいくらですか")
    s = memory.saved(now=NOW)
    assert s["yen"] == 0 and s["hits"] == 2 and s["local_hits"] == 1 and s["unknown"] == {"mystery-1": 1}


def test_prices():
    assert costs.price("claude-haiku-5-5")["in"] == .1 and costs.price("claude-opus-5-6-20261101")["out"] == 20
    assert costs.price("claude-opus-5") is None and costs.price("gpt-6-lunar") is None and costs.price("") is None
    assert costs.price("gemini-3.8-flash", "2026-12-31")["in"] == .75 and costs.price("models/gemini-3.8-flash", "2027-01-01")["in"] == 1.5
    assert costs.tokens("") == 0 and costs.tokens("宿泊費") == 3 and costs.tokens("abcdefgh") == 2


# ---------------------------------------------------------------- the invented company
class NoModel:
    class embedder:
        available = staticmethod(lambda: False)


@pytest.mark.parametrize("now", [NOW, datetime(2027, 3, 31, 23, 50), datetime(2028, 2, 29, 0, 5)])
def test_the_sample_behaves_as_announced_in_every_language(tmp_path, now):
    m = Memory(tmp_path / "m", lambda _t: ALWAYS, sync=False)
    lib = Library(m, NoModel)
    samples.load(m, lib, now)
    for lang, tries in samples.DATA["tries"].items():
        for x in tries:
            rows = lib.readable(x["person"])
            r = m.lookup("stratadb", x["question"], lang=lang, context=ask.context(lang), now=rows, shown=lib.search(x["question"], rows, lang), today=now)
            assert r["kind"] == x["expect"], (lang, x, m.log(1))
    assert m.saved(now=now)["yen"] > 100
    samples.load(m, lib, now)          # again: nothing twice
    assert len(m.entries()) == len(samples.DATA["answers"]) and len(lib.docs()) == len(samples.DATA["docs"])
    samples.remove(m, lib)
    assert not m.entries() and not lib.docs() and m.saved(now=now)["asked"] == 0
    m.close()


# ---------------------------------------------------------------- the app
@pytest.fixture
def client(home, model, engine):
    from stratadb.app import create_app
    model("qwen3.5-2b")
    with TestClient(create_app(autostart=False, engine=engine), base_url="http://127.0.0.1") as c:
        yield c


def events(client, **body):
    return [json.loads(x) for x in client.post("/api/ask", json=body).text.splitlines()]


def test_the_old_answer_comes_with_its_day_and_question(client):
    e = events(client, question="出張の宿泊費の上限はいくらですか？")[-1]
    assert e["type"] == "memory" and "15,000円" in e["text"] and e["question"] == "出張の宿泊費の上限はいくらですか" and e["asked_at"] < datetime.now().isoformat() and e["saved"] > 0
    e = events(client, question="出張の宿泊費の上限はいくらですか", mode="again", replaces=e["id"], log=e["log"])
    assert not any(x["type"] == "memory" for x in e) and e[-1]["type"] == "no_ai"          # no model here: the passages are shown instead
    assert client.get("/api/overview").json()["saved"]["again"] == 1


def test_new_answers_are_remembered_only_when_the_check_is_fine(client, monkeypatch):
    core = client.app.state.core
    core.settings.update({"engine": "local"})
    said = {"text": "棚卸しは3月と9月の最後の営業日です[1]。"}

    def run(messages, feature, **kw):
        yield {"type": "route", "destination": "external", "model": "claude-opus-5-6", "level": "internal", "why": "allowed", "reasons": []}
        yield {"type": "delta", "text": said["text"]}
        yield {"type": "usage", "prompt_tokens": 1000, "completion_tokens": 100}
    monkeypatch.setattr(core.gateway, "run", run)
    e = events(client, question="棚卸しはいつですか")
    assert e[-1]["type"] == "remembered" and e[-1]["id"]
    assert events(client, question="棚卸しはいつですか？")[-1]["type"] == "memory"
    said["text"] = "棚卸しは7月99日です[1]。"          # a number that is in no text
    e = events(client, question="棚卸しをする日はどの日ですか", mode="new")
    assert not any(x["type"] == "remembered" for x in e)


def test_changing_a_text_takes_its_answers_out_of_use(client):
    d = next(x for x in client.get("/api/docs").json()["rows"] if x["title"] == "出張旅費規程")
    assert client.put(f"/api/docs/{d['id']}", json={"title": d["title"], "text": d["text"], "readers": "all"}).json()["outdated"] == 0
    r = client.put(f"/api/docs/{d['id']}", json={"title": d["title"], "text": d["text"].replace("12,000円", "13,000円"), "readers": "all"}).json()
    assert r["outdated"] == 4          # two Japanese, one Chinese, one English
    assert not any(x["type"] == "memory" for x in events(client, question="出張の日当はいくらですか"))
    d = next(x for x in client.get("/api/docs").json()["rows"] if x["title"] == "情報システムの使い方")
    assert client.delete(f"/api/docs/{d['id']}").json()["outdated"] == 3
    assert not any(x["type"] == "memory" for x in events(client, question="個人のUSBメモリは使えますか"))


def test_secrets_stay_with_those_who_may_read_them(client):
    q = "評価がAのときの昇給率は何%ですか"
    assert events(client, question=q, person="hr")[-1]["type"] == "memory"
    for person in ("staff", "nobody", ""):
        out = client.post("/api/ask", json={"question": q, "person": person}).text
        assert '"memory"' not in out and "4％" not in out and "昇給と賞与" not in out
    for page in ("entries", "docs"):
        staff, hr = client.get(f"/api/{page}"), client.get(f"/api/{page}?person=hr")
        assert "昇給" not in staff.text and staff.json()["hidden"] == 1 and "昇給" in hr.text and hr.json()["hidden"] == 0
    assert "昇給" not in client.get("/api/overview").text


def test_other_apps_through_their_key(client, home):
    assert not (home / "memory.json").exists()          # nobody is connected at first
    client.put("/api/apps/localmind", json={"on": True, "share": False, "confidential": False})
    file = json.loads((home / "memory.json").read_text(encoding="utf-8"))
    assert list(file["keys"]) == ["localmind"]
    if sys.platform != "win32":
        assert (home / "memory.json").stat().st_mode & 0o077 == 0
    head = {"X-Memory-Key": file["keys"]["localmind"]}
    body = {"question": "社用車の予約はどこでしますか", "context": CTX, "passages": [{"id": A["id"], "level": "internal"}]}
    assert client.post("/memory/lookup", json=body).status_code == 403
    assert client.post("/memory/lookup", json=body, headers=head).json() == {"hit": False}
    assert client.post("/memory/remember", json=body | {"text": "総務です[1]。", "cited": [1], "model": "claude-opus-5-6", "place": "external", "tokens_in": 10, "tokens_out": 5}, headers=head).json()["id"]
    r = client.post("/memory/lookup", json=body, headers=head).json()
    assert r["hit"] and r["text"] == "総務です[1]。" and r["sources"] == [A["id"]]
    assert client.post("/memory/lookup", json=body, headers=head | {"Origin": "https://evil.example"}).status_code == 403
    client.post("/memory/forget", json={"id": r["id"], "log": r["log"]}, headers=head)
    assert client.post("/memory/lookup", json=body, headers=head).json() == {"hit": False}
    client.put("/api/apps/localmind", json={"on": False})
    assert not (home / "memory.json").exists() and client.post("/memory/lookup", json=body, headers=head).status_code == 403


def test_bad_requests(client):
    assert client.post("/api/ask", json={"question": ""}).status_code == 422
    assert client.delete("/api/entries/nothing").status_code == 404 and client.get("/api/docs").status_code == 200
    assert client.put("/api/docs/nothing", json={"title": "a", "text": "b"}).status_code == 404
    assert client.put("/api/apps/unknown", json={"on": True}).status_code == 404
    assert client.put("/api/prices", json={"rate": 0}).status_code == 422
    assert client.put("/api/prices", json={"rate": 155.5, "days": 30}).json()["rate"] == 155.5
    p = client.put("/api/prices", json={"model": "own-1", "price_in": 1, "price_out": 2}).json()
    assert p["own"] == {"own-1": {"in": 1, "out": 2}} and client.put("/api/prices", json={"model": "own-1"}).json()["own"] == {}


def test_csv_backup_and_care(client):
    text = client.get("/api/saved.csv").content.decode("utf-8-sig")
    assert text.startswith("ソフト,モデル,回数") and "claude-opus-5-6" in text
    assert client.post("/api/verify").json()["ok"] and Path(client.post("/api/backup").json()["path"]).is_dir()
    client.delete("/api/samples")
    assert client.get("/api/overview").json()["saved"]["yen"] == 0 and client.get("/api/entries").json()["rows"] == []
    client.post("/api/samples")
    assert len(client.get("/api/entries?person=hr").json()["rows"]) == len(samples.DATA["answers"])
    client.delete("/api/entries")
    assert client.get("/api/entries").json() == {"rows": [], "hidden": 0}


def test_other_programs_learn_only_numbers(client):
    import asyncio

    from stratadb import mcp_app
    server = mcp_app.create(client.app.state.memory)
    out = "".join(str(asyncio.run(server.call_tool(name, {}))) for name in ("memory_status", "saved_last_30_days", "held_back"))
    assert "yen" in out and "no_access" in out and not re.search(r"[ぁ-んァ-ヶ一-龥]", out)


def test_a_useful_answer_counts_once(client):
    log = events(client, question="出張の日当はいくらですか")[-1]["log"]
    assert client.post(f"/api/useful/{log}").json()["counted"] and not client.post(f"/api/useful/{log}").json()["counted"]


def test_languages_have_the_same_texts():
    from stratadb.app import LOCALES
    all_ = {f.stem: json.loads(f.read_text(encoding="utf-8")) for f in LOCALES.glob("*.json")}
    assert set(all_) == {"ja", "zh", "en"} and set(all_["ja"]) == set(all_["zh"]) == set(all_["en"])
    for k, text in all_["ja"].items():
        for lang in ("zh", "en"):
            assert set(re.findall(r"\{\w+\}", text)) == set(re.findall(r"\{\w+\}", all_[lang][k])), (lang, k)
    codes = {f"held.{c}" for c in ("number", "time", "negation", "kind", "direction", "order", "quote", "words", "language", "source_changed", "source_new", "no_access")} | {f"try.{x['about']}" for t in samples.DATA["tries"].values() for x in t}
    page = (LOCALES.parent / "static/app.js").read_text(encoding="utf-8")
    assert codes <= set(all_["ja"]) and not re.search(r"[ぁ-んァ-ヶ一-龥]", page)          # no text is fixed in the page
