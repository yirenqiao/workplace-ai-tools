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

from ai_core import settings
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


def same(a, b, lang="en", day=TODAY, day_b=None):
    return match.compare(match.read(a, lang, day), match.read(b, lang, day_b or day))


# ---------------------------------------------------------------- are two English questions the same?
@pytest.mark.parametrize("a, b", [
    ("How much may a hotel cost in London?", "What's the London hotel limit?"), ("What is the limit for hotel costs on a business trip?", "How much can I spend on a hotel when I travel for work?"), ("When do I have to hand in my timesheet?", "What's the deadline for timesheets?"),
    ("How many days' holiday do I get?", "What is my annual leave entitlement?"), ("Is a client lunch reimbursed?", "Can I claim lunch with a customer?"), ("Do I need my manager's approval for purchases over £2,000?", "do purchases of more than 2k pounds need manager approval"),
    ("My laptop won't turn on, what should I do?", "What do I do if my laptop doesn't power on?"), ("What were the sales last month?", "Sales in November 2026?"), ("What was our turnover in the third quarter of this financial year?", "How much were sales in Q3 of FY2026/27?"),
    ("Must visitors wear a hard hat?", "Are guests required to wear a helmet?"), ("Did Karen send the contract to Northmere?", "Was the contract sent to Northmere by Karen?"), ("How long do we have to keep invoices?", "What's the retention period for invoices?"),
    ("Who approves overtime?", "Whose approval is needed for overtime?"), ("Hi, quick question: where can visitors park? Thanks", "Where can visitors park?"), ("Can I take the van home for two weeks?", "can i take the van home for 14 days"), ("Which customers haven't paid?", "Which clients have not paid yet?"),
    ("How do I set up an out-of-office reply?", "What are the steps to set up an out of office message?"), ("Are we closed on Christmas Eve?", "Is the company closed on 24 December?")])
def test_other_words_same_question(a, b):
    assert same(a, b)["same"] and same(b, a)["same"], same(a, b)


@pytest.mark.parametrize("a, b, why", [
    ("How much may a hotel cost in London?", "How much may a hotel cost in Leeds?", "words"), ("Who is Aisha's manager?", "Who is Amina's manager?", "words"), ("Do I need a receipt for £20?", "Do I need a receipt for £200?", "number"), ("Is 3 days' notice enough?", "Is 3 weeks' notice enough?", "number"),
    ("What were the sales in 2025?", "What were the sales in 2026?", "time"), ("What were the sales in March?", "What were the sales in May?", "time"), ("Is the shop open on Friday?", "Is the shop open on Fridays?", "time"), ("Can staff join the pension?", "Do staff have to join the pension?", "kind"),
    ("Which customers have paid?", "Which customers have not paid?", "negation"), ("Can I claim without a receipt?", "Can I claim with a receipt?", "negation"), ("Do I sign before the check?", "Do I sign after the check?", "direction"), ("Is approval needed over £500?", "Is approval needed under £500?", "number"),
    ("Who checks the ladders?", "When are the ladders checked?", "kind"), ("How much is the training?", "How long is the training?", "kind"), ("How do I get to Dunmere?", "How do I get from Dunmere?", "direction"), ("Did Karen send the contract to Northmere?", "Did Northmere send the contract to Karen?", "direction"),
    ("Who does Tom report to?", "Who reports to Tom?", "kind"), ("You must not use the lift, right?", "You need not use the lift, right?", "kind"), ("What does SUMIF do?", "What does SUMIFS do?", "words"), ('What does "net 30" mean?', 'What does "net 60" mean?', "quote"), ("Can I use the company car at weekends?", "Can I use my car at weekends?", "words"),
    ("What is 15% of 640?", "640 is 15% of what?", "direction"), ("How many people work in Sales?", "How many people worked in Sales?", "kind"), ("Do we get paid for parking?", "Do we pay for parking?", "order"), ("Is there a limit on hotel costs?", "What is the limit on hotel costs?", "kind")])
def test_a_small_difference_is_a_difference(a, b, why):
    for x, y in ((a, b), (b, a)):
        c = same(x, y)
        assert not c["same"] and why in c["hard"] + c["soft"] + (["words"] if any(c["words"]) else []), c


def test_look_alikes_are_never_the_same():
    """Written together with the rules, to find their holes. The independent sets are further down."""
    pairs = [x.split("|") for x in (Path(__file__).parent / "pairs/en_lookalikes.txt").read_text(encoding="utf-8").splitlines()]
    assert len(pairs) > 350 and [p for p in pairs if same(*p)["same"] or same(*p[::-1])["same"]] == []
    assert [q for p in pairs for q in p if not same(q, q)["same"]] == []          # every question is the same as itself


def test_any_text_can_be_read():
    for q in ("", " ", "?", "#1 #2", "\x01 0 \x01", "May I?", "31/02/2026", "99:99", "Q9 H7 FY", "last may next march", "1,2,3.4.5", "half an a couple of and a half", "' '' \" ' \"", "WHAT IS THE LIMIT", "naïve café", "日本", "a" * 5000):
        c = same(q, q)
        assert not c["hard"] and not c["words"][0], (q, c)


# ---------------------------------------------------------------- in Japanese and Chinese
@pytest.mark.parametrize("a, b", [
    ("出張の宿泊費の上限はいくらですか", "出張のホテル代っていくらまで？"), ("有給休暇は何日前までに申請すればいいですか", "有休の申請期限は何日前？"), ("5万円の領収書に収入印紙は必要ですか", "50,000円の領収書に収入印紙は要りますか？"),
    ("第2四半期の売上を教えて", "Q2の売上はいくらですか"), ("３号機の非常停止ボタンはどこにありますか", "三号機の非常停止ボタンの場所を教えてください"), ("半年後の有給は何日ですか", "6か月後の有給の日数を教えてください")])
def test_other_words_same_question_in_japanese(a, b):
    assert same(a, b, "ja")["same"], same(a, b, "ja")


@pytest.mark.parametrize("a, b, why", [
    ("勤続10年の退職金はいくらですか", "勤続20年の退職金はいくらですか", "number"), ("3日前までに申請できますか", "3か月前までに申請できますか", "number"), ("1.5倍の割増になるのはどんなとき", "15倍の割増になるのはどんなとき", "number"),
    ("11月の売上はいくらですか", "12月の売上はいくらですか", "number"), ("今月の売上はいくらですか", "先月の売上はいくらですか", "time"), ("2025年4月の売上を教えて", "2024年4月の売上を教えて", "number"),
    ("田中さんの内線番号を教えて", "田口さんの内線番号を教えて", "words"), ("大阪支店の住所はどこですか", "名古屋支店の住所はどこですか", "words"),
    ("USBメモリは使えますか", "USBメモリが使えないのはどんなときですか", "negation"), ("領収書がある場合の精算方法は？", "領収書がない場合の精算方法は？", "negation"),
    ("宿泊費の上限はいくらですか", "日当の上限はいくらですか", "words"), ("出張の宿泊費はいくらですか", "出張の宿泊費はいつ振り込まれますか", "kind"), ("名古屋から福岡への送料はいくらですか", "福岡から名古屋への送料はいくらですか", "direction"),
    ("契約社員から正社員になれますか", "正社員から契約社員になれますか", "direction"), ("鈴木さんが佐藤さんに渡した資料はどれですか", "佐藤さんが鈴木さんに渡した資料はどれですか", "direction"),
    ("「弊社」の使い方を教えて", "「小社」の使い方を教えて", "quote"), ("見積もりを断るメールを書いて", "見積もりを断られたときのメールを書いて", "direction"), ("80人に増えた理由は何ですか", "80人増えた理由は何ですか", "number"),
    ("研修は何日間ですか", "研修は何日からですか", "kind"), ("原価1000円の商品の売価はいくらですか", "売価1000円の商品の原価はいくらですか", "direction")])
def test_a_small_difference_is_a_difference_in_japanese(a, b, why):
    for x, y in ((a, b), (b, a)):
        c = same(x, y, "ja")
        assert not c["same"], c
        assert why in c["hard"] + c["soft"] + (["words"] if any(c["words"]) else []), c


@pytest.mark.parametrize("lang, a, b", [
    ("zh", "上海到成都的运费是多少", "成都到上海的运费是多少"), ("zh", "员工增加到80人的原因是什么", "员工增加了80人的原因是什么"), ("zh", "这个月的销售额是多少", "上个月的销售额是多少"), ("zh", "U盘可以用吗", "U盘不可以用吗"), ("zh", "王敏的分机号是多少", "王明的分机号是多少"),
    ("zh", "年假要提前几天申请", "年假要提前几个月申请")])
def test_differences_in_chinese(lang, a, b):
    assert not same(a, b, lang)["same"] and not same(b, a, lang)["same"]


@pytest.mark.parametrize("lang, question", [("en", x) for x in ("What was our revenue last month?", "When does today's meeting start?", "What time is the meeting on Friday?", "Which is the latest price list?", "How much holiday do I have left?", "Is Karen in this week?", "What are the sales so far?", "When do we close for Christmas?", "What was the profit in the last quarter?")]
                         + [("ja", "先月の売上はいくらですか"), ("ja", "今日の会議は何時からですか"), ("ja", "金曜日の会議は何時からですか"), ("ja", "最新の規程はどれですか"), ("zh", "上个月的销售额是多少")])
def test_the_same_words_on_another_day(lang, question):
    assert same(question, question, lang)["same"] is True
    assert "time" in same(question, question, lang, TODAY, TODAY + timedelta(days=400))["hard"]


@pytest.mark.parametrize("lang, question", [("en", "What were the sales in November?"), ("ja", "11月の売上はいくらですか")])
def test_a_month_without_a_year_is_another_one_next_year(lang, question):
    assert same(question, question, lang, date(2026, 12, 1), date(2026, 12, 20))["same"]
    assert not same(question, question, lang, date(2026, 12, 1), date(2027, 12, 1))["same"]


@pytest.mark.parametrize("name", list(quality.SETS))
def test_the_sets_of_independent_questions_do_not_get_worse(name):
    """With vectors that find everything similar. See scripts/quality.py for what was measured blind."""
    out, wrong = quality.judge(*quality.load(name))
    assert len(wrong) == quality.SETS[name].get("wrong", 0) and all(out[lang, "same", "used"] >= n for lang, n in quality.SETS[name]["least"].items()), wrong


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
def source(text, doc="Policy", level="internal"):
    return {"id": passage_id(doc, "", text), "doc": doc, "heading": "", "text": text, "level": level}


A, B = source("Hotels: up to £95 a night."), source("The daily allowance is £25.")
SECRET = source("Staff rated A get 4%.", level="confidential")
HOTEL, RISE = "What is the limit for a hotel?", "What pay rise do staff rated A get?"


@pytest.fixture
def memory(engine, tmp_path):
    m = Memory(tmp_path / "m", lambda _t: ALWAYS, sync=False, engine=engine)
    m._put([(f"p:{s['id']}", (NOW - timedelta(days=30)).isoformat().encode()) for s in (A, B, SECRET)])
    yield m
    m.close()


def keep(m, question=HOTEL, text="The limit is £95 a night [1].", app="stratadb", src=(A,), when=NOW - timedelta(days=3), **more):
    return m.remember(app, question, text, lang="en", context=CTX, sources=list(src), seen=list(src), cited=[1], when=when, **{"model": "claude-opus-5-6", "place": "external", "tokens_in": 1_000_000, "tokens_out": 100_000, "seconds": 5, **more})


def look(m, question=HOTEL, now=(A, B), app="stratadb", today=NOW, **more):
    return m.lookup(app, question, lang="en", context=more.pop("context", CTX), now=list(now), today=today, **more)


def test_the_same_question_gets_the_old_answer(memory):
    eid = keep(memory)
    r = look(memory)
    assert (r["kind"], r["how"], r["entry"]["id"], r["entry"]["asked_at"]) == ("hit", "exact", eid, "2026-12-24T10:00:00")
    r = look(memory, "How much can I spend on a hotel?")
    assert (r["kind"], r["how"]) == ("hit", "same") and r["entry"]["question"] == HOTEL


def test_an_alike_question_is_only_shown_as_a_question(memory):
    keep(memory)
    r = look(memory, "What is the limit for a hotel abroad?")
    assert r["kind"] == "near" and r["differs"] == [[], ["abroad"]]
    assert look(memory, "When did the limit for a hotel change?")["kind"] == "none"
    assert memory.saved(now=NOW)["hits"] == 0


def test_without_the_search_model_only_the_very_same_question(tmp_path):
    m = Memory(tmp_path / "m", None, sync=False)
    m._put([(f"p:{A['id']}", b"2026-01-01T00:00:00")])
    keep(m)
    assert look(m, "what is the  limit for a hotel", now=[A])["kind"] == "hit"          # capital letters, spaces and the question mark do not count
    assert look(m, "How much can I spend on a hotel?", now=[A])["kind"] == "none"
    m._embed = lambda _t: ALWAYS          # the model arrives later
    assert m.add_missing_vectors() == 1 and look(m, "How much can I spend on a hotel?", now=[A])["kind"] == "hit"
    m.close()


def test_a_changed_text_ends_the_old_answer(memory):
    keep(memory)
    changed = source("Hotels: up to £110 a night.")
    assert look(memory, now=[changed, B])["kind"] == "none" and memory.log(1)[0]["how"] == "source_changed"
    assert look(memory)["kind"] == "hit"
    assert memory.outdate({A["id"]}) == 1
    assert look(memory)["kind"] == "none" and memory.entries()[0]["state"] == "stale"


def test_a_newer_text_ends_the_old_answer(memory):
    keep(memory)
    late = source("From January, hotels are paid back up to £120.")
    assert look(memory, now=[A, late])["kind"] == "none" and memory.log(1)[0]["how"] == "source_new"
    keep(memory, text="The limit is £120 [1].", src=(A, late), when=NOW + timedelta(hours=1))
    r = look(memory, now=[A, late], today=NOW + timedelta(hours=2))
    assert r["entry"]["text"] == "The limit is £120 [1]." and len(memory.entries()) == 1          # one question, one answer


def test_who_may_not_read_the_text_does_not_get_the_answer(memory):
    keep(memory, RISE, "They get 4% [1].", src=(SECRET,), place="local")
    r = look(memory, RISE, now=[A, B])
    assert r == {"kind": "none"} == look(memory, "Does anybody know this?", now=[A, B])          # no sign that something is there
    row = next(x for x in memory.log() if x["how"] == "no_access")
    assert row["question"] == "" and row["old"] == ""
    assert look(memory, RISE, now=[A, B, SECRET])["kind"] == "hit"


def test_hr_and_the_others_have_answers_of_their_own(memory):
    """Somebody without the right asks the same: what he is told must neither replace the answer for HR nor be given to HR."""
    q = RISE
    hr = keep(memory, q, "They get 4% [1].", src=(SECRET,), place="local")
    other = keep(memory, q, "The policy does not say [1].", when=NOW - timedelta(days=1))
    assert {e["id"] for e in memory.entries()} == {hr, other}
    assert look(memory, q, now=[A, B, SECRET], shown=[SECRET, A])["entry"]["id"] == hr
    assert look(memory, q, now=[A, B], shown=[A])["entry"]["id"] == other


def test_a_text_that_was_seen_but_not_quoted_counts_too(memory):
    memory.remember("stratadb", "How are pay rises decided?", "The policy says it [1].", lang="en", context=CTX, sources=[A, SECRET], seen=[A, SECRET], cited=[1], when=NOW - timedelta(days=1))
    assert look(memory, "How are pay rises decided?", now=[A])["kind"] == "none"


def test_apps_are_separate_until_both_share(memory):
    memory.connect("localmind", True, False, False), memory.connect("shirubase", True, False, False)
    keep(memory, app="localmind")
    assert look(memory, app="localmind")["kind"] == "hit"
    assert look(memory, app="shirubase")["kind"] == "none"
    memory.connect("localmind", True, True, True)
    assert look(memory, app="shirubase")["kind"] == "none"
    memory.connect("shirubase", True, True, True)
    assert look(memory, app="shirubase")["kind"] == "hit"
    keep(memory, RISE, "They get 4% [1].", app="localmind", src=(SECRET,), place="local")
    assert look(memory, RISE, now=[SECRET], app="localmind")["kind"] == "hit"
    assert look(memory, RISE, now=[SECRET], app="shirubase")["kind"] == "none"          # confidential: never in another app
    memory.connect("localmind", False, True, True)
    assert look(memory, app="localmind")["kind"] == look(memory, app="shirubase")["kind"] == "none"


def test_confidential_answers_are_kept_only_where_a_person_allowed_it(memory):
    memory.connect("localmind", True, False, False)
    assert keep(memory, app="localmind", src=(SECRET,)) is None
    assert keep(memory, "What is the private phone number of Tom Baker?", "It is 07700 900123 [1].", app="localmind") is None          # found by the rules, whatever the app says
    assert keep(memory, app="helpdesk") is None          # not connected
    assert memory.entries() == []


def test_an_app_is_known_by_its_key(memory):
    memory.connect("localmind", True, False, False), memory.connect("shirubase", False, False, False)
    key = memory.keys()["localmind"]
    assert memory.app_of(key) == "localmind" and list(memory.keys()) == ["localmind"]
    for wrong in ("", "localmind", key + "x", "café"):
        with pytest.raises((AIError, TypeError)):
            memory.app_of(wrong)


def test_other_instructions_are_other_answers(memory):
    keep(memory)
    assert look(memory, context="1" * 32)["kind"] == "none"


def test_a_person_can_say_that_it_is_the_same(memory):
    eid = keep(memory)
    r = look(memory, "What is the limit for a UK hotel?")
    assert r["kind"] == "near"
    got = memory.same(eid, "What is the limit for a UK hotel?", "stratadb", lang="en", now=[A, B], shown=[A], log=r["log"], today=NOW)
    assert got["entry"]["text"] == "The limit is £95 a night [1]."
    assert look(memory, "What is the limit for a UK hotel?")["how"] == "exact"
    assert look(memory, "What is the limit for a hotel abroad?")["kind"] == "near"          # only this wording was learnt, no rule
    for bad in ("What is the limit for a hotel for 3 nights?", "When does the limit for a hotel change?"):
        with pytest.raises(AIError):
            memory.same(eid, bad, "stratadb", lang="en", now=[A, B], shown=[A], today=NOW)


def test_asking_again_replaces_the_answer_and_takes_the_saving_back(memory):
    eid = keep(memory)
    r = look(memory)
    assert memory.saved(now=NOW)["amount"] > 0
    memory.rejected(r["log"])
    s = memory.saved(now=NOW)
    assert s["amount"] == 0 and s["hits"] == 0 and s["again"] == 1
    new = keep(memory, text="The limit is £100 [1].", when=NOW, replaces=eid)
    assert [e["id"] for e in memory.entries()] == [new] and look(memory, today=NOW + timedelta(minutes=1))["entry"]["text"].startswith("The limit is £100")


def test_answers_expire(memory):
    memory.settings({"days": 5})
    keep(memory, when=NOW - timedelta(days=4000))
    time.sleep(.02)
    assert look(memory)["kind"] == "none"


# ---------------------------------------------------------------- money
def test_the_saving_is_the_formula(memory):
    keep(memory)          # 1,000,000 tokens in, 100,000 out, 4 and 20 dollars, £0.75 for a dollar
    look(memory), look(memory)
    s = memory.saved(now=NOW)
    assert s["amount"] == 2 * (4 + 2) * .75 == 9 and s["currency"] == "GBP" and s["hits"] == 2 and s["rows"][0]["count"] == 2 and s["waited"] == 10
    assert sum(d["amount"] for d in s["days"]) == s["amount"] and len(s["days"]) == 30
    memory.settings({"rates": {"GBP": .8}})
    assert memory.saved(now=NOW)["amount"] == 9.6
    memory.currency = lambda: "USD"          # another currency in the settings: the rate for pounds does not count for it
    assert (memory.rate(), memory.saved(now=NOW)["amount"]) == (1, 12)
    memory.settings({"prices": {"claude-opus-5-6": {"in": 1, "out": 0}}})
    assert memory.saved(now=NOW)["amount"] == 2
    assert memory.saved(now=NOW + timedelta(days=31))["amount"] == 0


def test_local_answers_save_no_money_and_unknown_prices_are_named(memory):
    keep(memory, place="local", model="Qwen3.5 4B")
    look(memory)
    keep(memory, "How much is the daily allowance?", src=(B,), model="mystery-1")
    look(memory, "How much is the daily allowance?")
    s = memory.saved(now=NOW)
    assert s["amount"] == 0 and s["hits"] == 2 and s["local_hits"] == 1 and s["unknown"] == {"mystery-1": 1}


def test_prices():
    assert costs.price("claude-haiku-5-5")["in"] == .1 and costs.price("claude-opus-5-6-20261101")["out"] == 20
    assert costs.price("claude-opus-5") is None and costs.price("gpt-6-lunar") is None and costs.price("") is None
    assert costs.price("large-model") == {"id": "large-model", "from": "sample", "in": 4, "out": 20} and costs.price("large-model-2") is None          # the invented models of the sample data
    assert costs.price("small-model", own={"small-model": {"in": 1, "out": 1}})["in"] == 1
    assert costs.price("gemini-3.8-flash", "2026-12-31")["in"] == .75 and costs.price("models/gemini-3.8-flash", "2027-01-01")["in"] == 1.5
    assert costs.tokens("") == 0 and costs.tokens("宿泊費") == 3 and costs.tokens("abcdefgh") == 2 and set(costs.RATES) == settings._CHOICES["currency"]


# ---------------------------------------------------------------- the invented company
class NoModel:
    class embedder:
        available = staticmethod(lambda: False)


@pytest.mark.parametrize("now", [NOW, datetime(2027, 3, 31, 23, 50), datetime(2028, 2, 29, 0, 5)])
def test_the_sample_behaves_as_announced_in_every_language(tmp_path, now):
    m = Memory(tmp_path / "m", lambda _t: ALWAYS, sync=False)
    lib = Library(m, NoModel)
    samples.load(m, lib, now)
    assert {e["lang"] for e in m.entries()} == {"en"}          # an English visitor never meets the Japanese and Chinese ones
    for lang in ("en", "ja", "zh"):
        for x in samples.tries(m, lib, lang, now):
            rows = lib.readable(x["person"])
            r = m.lookup("stratadb", x["question"], lang=lang, context=ask.context(lang), now=rows, shown=lib.search(x["question"], rows), today=now)
            assert r["kind"] == x["expect"], (lang, x, m.log(1))
    many, first = len(m.entries()), next(e for e in m.entries() if e["lang"] == "ja")
    m.forget(first["id"])
    samples.tries(m, lib, "ja", now)
    assert len(m.entries()) == many - 1          # what a person deleted does not come back by itself
    assert m.saved(now=now)["amount"] > 1
    samples.load(m, lib, now)          # again: nothing twice
    assert len(m.entries()) == len(samples.DATA["answers"]) and len(lib.docs()) == len(samples.DATA["docs"])
    samples.remove(m, lib)
    assert not m.entries() and not lib.docs() and m.saved(now=now)["asked"] == 0
    samples.tries(m, lib, "ja", now)
    assert not m.entries()
    m.close()


# ---------------------------------------------------------------- the app
@pytest.fixture
def client(home, model, engine):
    from stratadb.app import create_app
    model("qwen3.5-2b")
    with TestClient(create_app(autostart=False, engine=engine), base_url="http://127.0.0.1") as c:
        yield c


HOTELS = "What is the limit for hotel costs on a business trip?"


def events(client, **body):
    return [json.loads(x) for x in client.post("/api/ask", json=body).text.splitlines()]


def test_the_old_answer_comes_with_its_day_and_question(client):
    e = events(client, question="what is the limit for hotel costs on a business trip")[-1]
    assert e["type"] == "memory" and "£130" in e["text"] and e["question"] == HOTELS and e["asked_at"] < datetime.now().isoformat() and e["saved"] > 0
    e = events(client, question=HOTELS, mode="again", replaces=e["id"], log=e["log"])
    assert not any(x["type"] == "memory" for x in e) and e[-1]["type"] == "no_ai"          # no model here: the passages are shown instead
    assert client.get("/api/overview").json()["saved"]["again"] == 1


def test_new_answers_are_remembered_only_when_the_check_is_fine(client, monkeypatch):
    core = client.app.state.core
    core.settings.update({"engine": "local"})
    said = {"text": "The stocktake is on the last working day of March and September [1]."}

    def run(messages, feature, **kw):
        yield {"type": "route", "destination": "external", "model": "claude-opus-5-6", "level": "internal", "why": "allowed", "reasons": []}
        yield {"type": "delta", "text": said["text"]}
        yield {"type": "usage", "prompt_tokens": 1000, "completion_tokens": 100}
    monkeypatch.setattr(core.gateway, "run", run)
    e = events(client, question="When is the stocktake?")
    assert e[-1]["type"] == "remembered" and e[-1]["id"]
    assert events(client, question="when is the stocktake")[-1]["type"] == "memory"
    said["text"] = "The stocktake is on 17 July [1]."          # a number that is in no text
    e = events(client, question="On which day do we count the stock?", mode="new")
    assert not any(x["type"] == "remembered" for x in e)


def test_the_model_is_told_the_date_when_the_question_needs_it():
    now = datetime(2026, 12, 28, 9, 0)
    assert [ask.dated(q, "en", now) for q in ("When is the stocktake?", "What is the latest price list?", "When is the cut-off this month?", "Is the office open tomorrow?")] == \
        ["When is the stocktake?", "What is the latest price list?", "When is the cut-off this month? (It is December 2026 now.)", "Is the office open tomorrow? (Today is 28 December 2026.)"]
    assert ask.dated("今月の締め日はいつですか", "ja", now).endswith("（今月は2026年12月です。）") and ask.dated("明天上班吗", "zh", now).endswith("（今天是2026年12月28日。）")


def test_changing_a_text_takes_its_answers_out_of_use(client):
    d = next(x for x in client.get("/api/docs").json()["rows"] if x["title"] == "Travel and Expenses Policy")
    assert client.put(f"/api/docs/{d['id']}", json={"title": d["title"], "text": d["text"], "readers": "all"}).json()["outdated"] == 0
    r = client.put(f"/api/docs/{d['id']}", json={"title": d["title"], "text": d["text"].replace("£95", "£99"), "readers": "all"}).json()
    assert r["outdated"] == 2          # the hotels, and the daily allowance: it stands in the same document
    assert not any(x["type"] == "memory" for x in events(client, question="How much is the daily allowance?"))
    d = next(x for x in client.get("/api/docs").json()["rows"] if x["title"] == "Using Our IT")
    assert client.delete(f"/api/docs/{d['id']}").json()["outdated"] == 2
    assert not any(x["type"] == "memory" for x in events(client, question="Can I use my own USB stick?"))


def test_secrets_stay_with_those_who_may_read_them(client):
    q = "What pay rise do staff rated A get?"
    assert events(client, question=q, person="hr")[-1]["type"] == "memory"
    for person in ("staff", "nobody", ""):
        out = client.post("/api/ask", json={"question": q, "person": person}).text
        assert '"memory"' not in out and "4%" not in out and "Bonus" not in out
    for page in ("entries", "docs"):
        staff, hr = client.get(f"/api/{page}"), client.get(f"/api/{page}?person=hr")
        assert "pay rise" not in staff.text.lower() and staff.json()["hidden"] == 1 and "pay rise" in hr.text.lower() and hr.json()["hidden"] == 0
    assert "pay rise" not in client.get("/api/overview").text.lower()


def test_other_apps_through_their_key(client, home):
    assert not (home / "memory.json").exists()          # nobody is connected at first
    client.put("/api/apps/localmind", json={"on": True, "share": False, "confidential": False})
    file = json.loads((home / "memory.json").read_text(encoding="utf-8"))
    assert list(file["keys"]) == ["localmind"]
    if sys.platform != "win32":
        assert (home / "memory.json").stat().st_mode & 0o077 == 0
    head = {"X-Memory-Key": file["keys"]["localmind"]}
    body = {"question": "Where do I book the company van?", "context": CTX, "passages": [{"id": A["id"], "level": "internal"}]}
    assert client.post("/memory/lookup", json=body).status_code == 403
    assert client.post("/memory/lookup", json=body, headers=head).json() == {"hit": False}
    assert client.post("/memory/remember", json=body | {"text": "At reception [1].", "cited": [1], "model": "claude-opus-5-6", "place": "external", "tokens_in": 10, "tokens_out": 5}, headers=head).json()["id"]
    r = client.post("/memory/lookup", json=body, headers=head).json()
    assert r["hit"] and r["text"] == "At reception [1]." and r["sources"] == [A["id"]]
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
    assert client.put("/api/prices", json={"rate": .79, "days": 30}).json()["rate"] == .79
    p = client.put("/api/prices", json={"model": "own-1", "price_in": 1, "price_out": 2}).json()
    assert p["own"] == {"own-1": {"in": 1, "out": 2}} and client.put("/api/prices", json={"model": "own-1"}).json()["own"] == {}


def test_csv_backup_and_care(client):
    text = client.get("/api/saved.csv").content.decode("utf-8-sig")
    assert text.startswith("App,Model,Times,") and "GBP" in text.split("\n")[0] and ",large-model," in text and "claude" not in text
    assert client.get("/api/saved.csv?lang=ja").content.decode("utf-8-sig").startswith("ソフト,モデル,回数")
    assert client.post("/api/verify").json()["ok"] and Path(client.post("/api/backup").json()["path"]).is_dir()
    client.delete("/api/samples")
    assert client.get("/api/overview").json()["saved"]["amount"] == 0 and client.get("/api/entries").json()["rows"] == []
    client.post("/api/samples")
    assert len(client.get("/api/entries?person=hr").json()["rows"]) == len(samples.DATA["answers"])
    client.delete("/api/entries")
    assert client.get("/api/entries").json() == {"rows": [], "hidden": 0}


def test_other_programs_learn_only_numbers(client):
    import asyncio

    from stratadb import mcp_app
    server = mcp_app.create(client.app.state.memory)
    out = "".join(str(asyncio.run(server.call_tool(name, {}))) for name in ("memory_status", "saved_last_30_days", "held_back"))
    assert "GBP" in out and "no_access" in out and not re.search(r"[ぁ-んァ-ヶ一-龥]", out)


def test_a_useful_answer_counts_once(client):
    log = events(client, question="How much is the daily allowance?")[-1]["log"]
    assert client.post(f"/api/useful/{log}").json()["counted"] and not client.post(f"/api/useful/{log}").json()["counted"]


def test_languages_have_the_same_texts():
    from stratadb.app import LOCALES
    all_ = {f.stem: json.loads(f.read_text(encoding="utf-8")) for f in LOCALES.glob("*.json")}
    assert set(all_) == {"ja", "zh", "en"} and set(all_["ja"]) == set(all_["zh"]) == set(all_["en"])
    for k, text in all_["ja"].items():
        for lang in ("zh", "en"):
            assert set(re.findall(r"\{\w+\}", text)) == set(re.findall(r"\{\w+\}", all_[lang][k])), (lang, k)
    codes = {f"held.{c}" for c in ("number", "time", "negation", "kind", "direction", "order", "quote", "words", "language", "source_changed", "source_new", "no_access")} | {f"try.{x['about']}" for t in (samples.DATA, *samples.OTHER.values()) for x in t["tries"]}
    page = (LOCALES.parent / "static/app.js").read_text(encoding="utf-8")
    assert codes <= set(all_["ja"]) and not re.search(r"[ぁ-んァ-ヶ一-龥]", page)          # no text is fixed in the page
