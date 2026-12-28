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
from localmind.night import Night, _whole, candidate_pairs

ROOT = Path(__file__).resolve().parents[3]
LONDON = "How much can I spend on a hotel in London?"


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
    book.active.append(["Branch", "December (£)"])
    book.active.append(["Dunmere", 1200])
    buffer = io.BytesIO()
    book.save(buffer)
    assert "| Dunmere | 1200 |" in read_file("a.xlsx", buffer.getvalue())
    text = read_file("a.docx", docx([("Heading2", "1. Purpose"), ("", "This policy applies to business travel.")], [["Item", "Amount"], ["Day trip", "£12"]]))
    assert "## 1. Purpose" in text and "| Day trip | £12 |" in text
    assert read_file("a.txt", "Travel – a guide".encode("utf-8-sig")) == "Travel – a guide" and read_file("a.txt", "出張の手引き".encode("cp932")) == "出張の手引き"
    assert "| Dunmere | 5 |" in read_file("a.csv", "Branch,Number\nDunmere,5\n".encode("utf-8-sig"))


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
    parts = split("# Policy\n## 1. Purpose\n" + "This section is a rather long text. " * 40 + "\n## Table\n| Branch | Amount |\n|---|---|\n" + "| Dunmere | 1,000 |\n" * 60)
    assert {p["heading"] for p in parts} == {"1. Purpose", "Table"} and all(len(p["text"]) < 520 for p in parts)
    assert all(p["text"].startswith("| Branch | Amount |") for p in parts if p["heading"] == "Table")


# ---------------------------------------------------------------- documents
def test_samples_and_levels():
    docs = Documents()
    levels = {d["name"]: d["level"] for d in docs.list()}
    assert len(levels) == 6 and levels["Trading terms - commercial in confidence.md"] == "confidential" and levels["Travel policy.md"] == "internal"
    for d in docs.list():
        docs.delete(d["id"])
    assert Documents().list() == []     # deleted samples do not come back by themselves
    docs.load_samples()
    docs.load_samples()
    assert len(docs.list()) == 6


@pytest.mark.parametrize("question,doc", [
    ("How much can I spend on a hotel in London?", "Travel policy.md"), ("By when do I have to claim my travel expenses?", "Travel policy.md"), ("By when do I have to claim my travel expenses?", "How to claim expenses.md"),
    ("What do I do if I lose my work laptop?", "Working from home guide.md"), ("how many days can i wfh", "Working from home guide.md"), ("I can't find the receipt", "How to claim expenses.md"),
    ("What is the forecast for Dunmere?", "December sales forecast.csv"), ("When does the last delivery before Christmas go out?", "Sales meeting minutes 2026-12-14.md")])
def test_search_finds_the_right_document(question, doc):
    assert doc in [h["doc"] for h in Documents().search(question)]


@pytest.mark.parametrize("question", ["Is there a dress code?", "What is on the canteen menu?", "How much is a parking space?"])
def test_search_admits_what_is_missing(question):
    assert Documents().search(question) == []


# ---------------------------------------------------------------- questions
def test_answer_has_sources_and_checked_numbers(core, model):
    core.runtime.start(model())
    out, by, text = events(core, Documents(), LONDON)
    assert [e["type"] for e in out][:3] == ["start", "sources", "route"]
    assert "£155 a night" in text and by["checked"]["ok"] and by["checked"]["sentences"] == 1 and by["route"]["destination"] == "local"


def test_a_model_also_gets_weaker_passages_but_no_more_confidential_ones(core, model):
    docs, vague = Documents(), "Hi, I only started here a fortnight ago. Can I work from home yet?"
    sources = lambda q: events(core, docs, q)[1].get("sources", {}).get("sources", [])  # noqa: E731
    before = sources(vague), sources(LONDON)
    core.runtime.start(model())
    after = sources(vague), sources(LONDON)
    assert not any("three months" in s["text"] for s in before[0]) and any("three months" in s["text"] for s in after[0])
    assert len(after[1]) > len(before[1]) and {s["level"] for s in after[1]} == {"internal"}          # the minutes, which also speak of hotels, are confidential


def test_invented_number_is_reported(core, model, monkeypatch):
    monkeypatch.setenv("FAKE_LLAMA", "wrong")
    core.runtime.start(model())
    _, by, _ = events(core, Documents(), LONDON)
    assert by["checked"]["unknown_numbers"] == [{"number": "98,765"}] and not by["checked"]["ok"]


def test_without_a_model_the_passages_are_shown(core):
    _, by, _ = events(core, Documents(), LONDON)
    assert by["no_ai"]["code"] == "no_model" and "£155" in json.dumps(by["sources"], ensure_ascii=False)
    assert events(core, Documents(), "What is on the canteen menu?")[0][-1]["type"] == "not_found"


def test_a_question_in_another_language_finds_the_english_documents(core, model):
    """The model on this PC turns it into search words. Without a model nothing is found, and nothing is guessed."""
    assert events(core, Documents(), "ロンドンのホテルは1泊いくらまで？", lang="ja")[0][-1]["type"] == "not_found"
    core.runtime.start(model())
    for question, lang in (("ロンドンのホテルは1泊いくらまで？", "ja"), ("去伦敦出差，酒店一晚最多多少钱？", "zh")):
        _, by, text = events(core, Documents(), question, lang=lang)
        assert by["sources"]["sources"][0]["doc"] == "Travel policy.md" and "[1]" in text, lang


def test_follow_up_questions(core):
    docs, history = Documents(), [{"role": "user", "content": "By when do I have to claim my travel expenses?"}, {"role": "assistant", "content": "Within 14 days."}]
    found = lambda q: "sources" in events(core, docs, q, history=history)[1]  # noqa: E731
    assert found("And what if I miss it?") and found("In London?") and found("それを過ぎたら？") and not found("What is on the canteen menu?")


def test_the_model_is_told_which_question_a_follow_up_goes_on_from(core, monkeypatch):
    asked, history = [], [{"role": "user", "content": "How much did Wexcliffe take in November?"}, {"role": "assistant", "content": "£98,000."}]
    monkeypatch.setattr(core.gateway, "run", lambda messages, *a, **k: asked.append(messages[-1]["content"]) or iter([]))
    for question in ("And online?", "What is the forecast for December?"):
        events(core, Documents(), question, history=history)
    assert '(The question before was: "How much did Wexcliffe take in November?") The new question is: And online?' in asked[0] and "The question before" not in asked[1]


def test_without_documents_the_model_is_asked_in_the_language_of_the_page(core, monkeypatch):
    asked = []
    monkeypatch.setattr(core.gateway, "run", lambda messages, *a, **k: asked.append(messages[0]["content"]) or iter([]))
    for lang in ("en", "zh", "ja"):
        events(core, Documents(), "Write a thank-you note", lang=lang, use_docs=False)
    assert not re.search(r"[\u3040-\u9fff]", asked[0]) and "in English" in asked[0] and "简体中文" in asked[1] and "日本語" in asked[2]


@pytest.mark.parametrize("answer,found", [
    ("Not found.", False), ("The documents do not contain this information.", False), ("The number of days is not mentioned in the sources [1].", False), ("見つかりませんでした。", False), ("资料中没有提及。", False),
    ("Send in your claim within one month [1].", True)])
def test_not_found_in_other_words(core, monkeypatch, answer, found):
    monkeypatch.setattr(core.gateway, "run", lambda *a, **k: iter([{"type": "delta", "text": answer}]))
    out, _, _ = events(core, Documents(), "By when do I have to claim my travel expenses?")
    assert (out[-1]["type"] == "checked") is found


def test_confidential_documents_never_reach_an_api(core, api):
    keys.save("compatible", "test-key-1")
    core.settings.update({"engine": "auto", "provider": "compatible", "provider_model": "m", "provider_url": api.url + "/v1",
                          "external_max": "internal", "confirm_external": False})
    docs = Documents()
    _, by, _ = events(core, docs, "What discount does Hollowbrook Café get?")
    assert by["no_ai"]["code"] == "confidential_no_model" and not api.requests
    _, by, text = events(core, docs, "How many days a week can I work from home?")
    assert by["route"]["destination"] == "external" and text == api.reply
    assert "How many days a week" in api.sent and "Hollowbrook" not in api.sent and "48,000" not in api.sent


# ---------------------------------------------------------------- checks without AI
def test_the_wrong_total_of_the_sample_is_found():
    text = next(p["text"] for p in Documents().passages() if p["doc"].endswith(".csv"))
    assert [(t["column"], t["written"], t["computed"], t["difference"]) for t in rules.check_totals(text) if not t["ok"]] == [("December forecast (£)", "294200", "292400", "1800")]


@pytest.mark.parametrize("rows,want", [
    ("| Item | Cost |\n|---|---|\n| A | £1,240.50 |\n| B | (120.50) |\n| Total | £1,120.00 |", [True]),                              # brackets: minus
    ("| Item | Net |\n|---|---|\n| A | 60 |\n| B | 40 |\n| Subtotal | 100 |\n| VAT | 20 |\n| Total incl. VAT | 120 |", [True, True]),
    ("| Team | Cost |\n|---|---|\n| A | 10 |\n| B | 5 |\n| Total | 15 |\n| C | 7 |\n| D | 8 |\n| Total | 15 |\n| Grand total | 31 |", [True, True, False]),
    ("| No. | Item | Cost | Growth % |\n|---|---|---|---|\n| 1 | A | 10 | 3 |\n| 2 | B | – | 4 |\n| | **Total** | **10** | 5 |", [True]),       # a dash is nothing, rates are not added up
    ("| Item | Cost |\n|---|---|\n| Hire | 300 |\n| Food | 200 |\n| Less deposit | 100 |\n| Total to pay | 400 |", [True]),
    ("| Part | Number |\n|---|---|\n| Filters | 14 |\n| Bulbs | 48 |\n| All together | 63 |", [False]),
    ("| Item | Cost |\n|---|---|\n| Hire | 300 |\n| Food | tbc |\n| Total | 300 |", []), ("| Firm | Cost |\n|---|---|\n| A | 1 |\n| B | 2 |\n| Total Fitness Ltd | 5 |", []),
    ("| Income | £ |\n|---|---|\n| A | 10 |\n| B | 20 |\n| Total income | 30 |\n| Costs | |\n| C | 5 |\n| D | 6 |\n| TOTAL COSTS | 12 |", [True, False]),
    ("| 部門 | 額 |\n|---|---|\n| A | 10 |\n| 小計 | 10 |\n| B | 5 |\n| 合計 | 15 |", [True])])
def test_totals_as_people_write_them(rows, want):
    assert [t["ok"] for t in rules.check_totals(rows)] == want


ACTIONS = """Minutes of 14 December 2026
## Actions
- Tom Baker: order the labels (18 Dec)|2026-12-18 overdue
- Aisha to send the list by 5 pm on Friday 8 January|2027-01-08 open
- Aisha to send the list by 23/12|2026-12-23 soon
- Dilys has already had the tyres changed (deadline was 11 December)|2026-12-11 done
- [x] Tom to call the supplier by 18th December|2026-12-18 done
- Priya to complete the form by 21 December|2026-12-21 overdue
- The count is to be completed by December 21, 2026|2026-12-21 overdue
- Report due 10 December, extended to 7 January - not done yet|2027-01-07 open
- Liam to renew the licence. Deadline: 31/01/2027 – completed|2027-01-31 done
- Tom to count the stock by the end of January|2027-01-31 open
- Hollowbrook have until 31 January to decide|2027-01-31 open
- Tom to tidy the store by Friday|None
- Helen signed off the budget on 10 December|None
- Owen will ring Quillmere on 23 December|2026-12-23 soon
## Other points
Action: Liam to fix the printer by 18 December|2026-12-18 overdue
ACTION - Tom to test the alarm by 5 January|2027-01-05 open
**Action:** Priya to pay the deposit by 19 December. Paid 18/12.|2026-12-19 done
- The training was run by Aisha on 14 December|None
- Expenses are sent in by 5 January every year|None
- [ ] Order lead aprons (Bethan, 05.01.2027)|2027-01-05 open
The machine comes on 9 February. Imran still has to sign the contract, by 23/12/26 please, because the offer runs out.|2026-12-23 soon
Deadline for the application: 5 February 2027 (Imran).|2027-02-05 open
Lewis to put a notice in the newsletter by 15 Feb 2027.|2027-02-15 open
Karen and Tom to clear the store by 20 December. This has been done.|2026-12-20 done
Can you let Priya have the figures by Wednesday 6 January?|2027-01-06 open
Return your locker key by 31 December.|2026-12-31 open
I want the draft on my desk on 8 January at the latest.|2027-01-08 open
The parcel should arrive by 5 January.|None
By 10 December we had sold 300 trees.|None
- Chase the credit note (Tom, deadline moved from 18 December to 8 January)|2027-01-08 open
- First aid course: book by 18/12, booked on 15/12|2026-12-18 done
**Star cloth.** They are finished with it. Please collect it from the vicarage by Thursday 7 January.|2027-01-07 open
The builders are here from 11 to 29 January 2027, and we are closed until 4 January.|None
The notice period was changed to four weeks on 1 April 2025.|None
Tom will be back by 18 December.|None"""


@pytest.mark.parametrize("n", [i for i, x in enumerate(ACTIONS.split("\n")) if "|" in x])
def test_deadlines_as_people_write_them(n):
    lines = ACTIONS.split("\n")
    text, want = "\n".join(x for i, x in enumerate(lines[:n + 1]) if i == n or "|" not in x).rsplit("|", 1)
    assert (" ".join(f"{d['due']} {d['state']}" for d in rules.find_due(text, date(2026, 12, 22))) or "None") == want


def test_deadlines_in_a_table_and_in_japanese():
    table = "Plan of 14 December 2026\n| Who | What | By when | Status |\n|---|---|---|---|\n| Tom | Labels | 18 Dec | Done |\n| Aisha | List | Fri 8 Jan | Open |\n| Liam | Printer | asap | Open |\n\n| Date | Place |\n|---|---|\n| 12 January 2027 | Dunmere |"
    assert [(d["line"], d["due"], d["state"]) for d in rules.find_due(table, date(2026, 12, 22))] == [("Tom · Labels · Done", "2026-12-18", "done"), ("Aisha · List · Open", "2027-01-08", "open")]
    assert rules.find_due("14 December 2026\n| Date | What for | Amount |\n|---|---|---|\n| 2 Dec | float | 100.00 |", date(2026, 12, 22)) == []          # money that was spent
    due = rules.find_due("2026年12月14日 会議\n- 青木：様式を確認（期限：12月18日）\n- 森：手順書を12月25日までに作る\n- 済み：連絡（完了）期限 12/21\n- 雑談", date(2026, 12, 22))
    assert [(d["due"], d["state"]) for d in due] == [("2026-12-18", "overdue"), ("2026-12-25", "soon"), ("2026-12-21", "done")]


# ---------------------------------------------------------------- night
def test_night_finds_the_planted_conflicts_first():
    passages = Documents().passages()
    pairs = [{passages[i]["heading"] for i in p} for p in candidate_pairs(passages)]
    assert {"3. Accommodation", "Hotels on business trips"} in pairs[:4] and {"6. Deadline for travel expenses", "When to claim for a business trip"} in pairs[:4]


def test_night_report(core, model):
    core.settings.update({"fast_model": model()})
    night = Night(core, Documents())
    rid = night.start()
    night.wait(60)
    r = night.report(rid)
    assert r["state"] == "done" and r["ai"] and len(r["summaries"]) == 6
    assert len(r["conflicts"]) == 1 and "£95" in r["conflicts"][0]["a"]["quote"] + r["conflicts"][0]["b"]["quote"]
    assert r["counts"]["totals"] == 1 and all(row["destination"] == "local" for row in core.store.audit_rows())
    assert r["lang"] == "en" and [(d["due"], d["state"] == "done") for d in r["due"]] == [("2026-12-18", False), ("2027-01-04", False), ("2026-12-21", True)]


def test_the_night_model_is_asked_in_the_language_of_the_report(core, monkeypatch):
    night, asked = Night(core, Documents()), []
    monkeypatch.setattr(night, "_json", lambda system, user, *a, **k: asked.append(system + user) or {})
    a, b = night.docs.passages()[1:3]
    for lang in ("en", "zh", "ja"):
        night._summary(night.docs.list()[1], lang, {}), night._pair(a, b, lang, {})
    english = "".join(asked[:2])
    assert not re.search(r"[\u3040-\u9fff]", english) and english.count("in English") == 3 and "PASSAGE B: " in english
    assert all("简体中文" in x for x in asked[2:4]) and all("日本語" in x for x in asked[4:]) and "【文書B】" in asked[5]


def test_a_long_document_is_cut_and_the_report_says_so(core, model):
    docs = Documents()
    for d in docs.list():
        docs.delete(d["id"])
    docs.add("Long.txt", b"The store is open today. " * 600), docs.add("Short.txt", b"The store is open today. " * 500), docs.add("長い.txt", "倉庫は今日も開いています。".encode() * 500)
    core.settings.update({"fast_model": model()})
    night = Night(core, docs)
    rid = night.start()
    night.wait(60)
    assert {s["doc"]: s["cut"] for s in night.report(rid)["summaries"]} == {"Long.txt": True, "Short.txt": False, "長い.txt": True}


@pytest.mark.parametrize("quote,whole", [
    ("send in the request within two working days", "If a trip comes up at short notice, send in the request within two working days of getting back."), ("Ask before you book.", "Ask before you book."),
    ("Ask before you book. Hotels cost £95.", "Ask before you book. Hotels cost £95."), ("not in the text", "not in the text")])
def test_a_quote_is_shown_as_a_whole_sentence(quote, whole):
    assert _whole(quote, "- Ask before you book. Hotels cost £95.\n- If a trip comes up at short notice, send in the request  within two working days of getting back.") == whole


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
    doc = http.post("/api/docs", files={"file": ("Parking.txt", b"A parking space costs 5 pounds a day.")}).json()
    assert doc["level"] == "internal"
    assert http.post("/api/docs", files={"file": ("copy.txt", b"A parking space costs 5 pounds a day.")}).json()["error"]["code"] == "doc_duplicate"
    body = http.post("/api/ask", json={"question": "How much is a parking space?"}).text
    assert "5 pounds a day" in body and '"no_ai"' in body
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
    assert "Travel policy.md" in call("list_documents", {}) and "Trading terms" not in call("list_documents", {})
    assert "Hollowbrook" not in call("search_documents", {"query": "discount for Hollowbrook Café"})
    assert "£155" in call("search_documents", {"query": "hotel limit in London"})
    assert "Hollowbrook" not in call("ask_documents", {"question": "What discount do they get?"})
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
