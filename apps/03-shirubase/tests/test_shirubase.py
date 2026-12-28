import json
import re
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ai_core import i18n, keys, regulation
from ai_core.core import Core
from ai_core.errors import AIError
from shirubase import conflicts, english, japanese, references, revisions, samples_file
from shirubase.app import LOCALES, create_app
from shirubase.ask import Ask, day_of
from shirubase.checks import Checks
from shirubase.library import Library
from shirubase.search import Search

ROOT = Path(__file__).resolve().parents[3]
TODAY = date(2026, 12, 22)
SEARCH = "embeddinggemma-2"
TRAVEL, CLAIM = "Travel and Expenses Policy", "How to Claim Expenses"
RULE = """# {title}

Document no.: {number}
Owner: Finance
Effective from: {start}
Version: {version}
Audience: {scope}

## 1. Purpose
1.1 This document is here for a test.

## 2. {topic}
2.1 {text}
"""
KEYS_7, KEYS_10 = ("Return the key to reception within {n} days after you have used it.".replace("{n}", n) for n in ("7", "10"))


class App:
    """Everything behind the screens, with a fixed day."""

    def __init__(self, today=TODAY):
        self.core = Core("shirubase")
        self.library = Library(today=lambda: today)
        self.search = Search(self.core, self.library)
        self.checks = Checks(self.core, self.library, self.search)
        self.ask = Ask(self.core, self.library, self.search, self.checks)

    def question(self, text, dept="Sales", **more):
        return list(self.ask.stream(text, dept, **more))

    def hits(self, text, dept="Sales", day=None):
        return self.search.run(text, self.library.in_force(dept, day), 5)["hits"]

    def add(self, title, text, dept="Finance", learn=True, **more):
        fields = {"number": f"T-{sum(map(ord, title)) % 900 + 100}", "start": "1 April 2026", "version": "1", "scope": "All staff", "topic": "Rule"} | more
        d = self.library.add(f"{title} v{fields['version']}.md", RULE.format(title=title, text=text, **fields).encode(), dept)
        if learn and self.core.embedder.available():
            self.search.vectors(self.search.rows([d]))
        return d


@pytest.fixture
def app(home):
    a = App()
    yield a
    a.core.close()


@pytest.fixture
def smart(app, model, monkeypatch):
    """With both stand-in models."""
    monkeypatch.setenv("FAKE_REPLIES", str(Path(__file__).with_name("fake_replies.py")))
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


# ---------------------------------------------------------------- reading a policy
def test_head_and_clauses():
    r = regulation.parse(RULE.format(title="Key Policy", number="T-099", start="1 April 2026", version="3", scope="Operations and Sales", topic="Cost", text="A lost key costs £15.\n2.2 The amount is taken from your salary."))
    assert (r["title"], r["number"], r["owner"], r["effective"], r["version"], r["scope"]) == ("Key Policy", "T-099", "Finance", "2026-04-01", "3", ["Operations", "Sales"])
    assert [(c["no"], c["chapter"], c["text"]) for c in r["clauses"]][1:] == [("2.1", "Cost", "A lost key costs £15."), ("2.2", "Cost", "The amount is taken from your salary.")]


@pytest.mark.parametrize("text,no,heading", [
    ("12. Career break\n12.1 A career break may last up to 6 months.", "12.1", "12.1 (Career break)"), ("## 12. Career break\nA career break may last up to 6 months.", "12", "12 Career break"),
    ("Section 12 - Career break\nA career break may last up to 6 months.\nSection 13 - Notice\nOne month.", "Section 12", "Section 12: Career break"), ("3.2 How long a career break is\nA career break may last up to 6 months.", "3.2", "3.2 How long a career break is")])
def test_ways_to_write_a_clause_number(text, no, heading):
    found = [c for c in regulation.parse(f"Leave Policy\nEffective from: 1 April 2026\n\n{text}")["clauses"] if "6 months" in c["text"]]
    assert [(c["no"], regulation.label(c)) for c in found] == [(no, heading)]


def test_text_without_any_number_is_kept():
    r = regulation.parse("A note to all staff\n\nThe office is closed from 25 December.\n\nPlease return your keys to reception.")
    assert "25 December" in " ".join(c["text"] for c in r["clauses"])


def test_word_file_whose_numbers_are_only_counted(app):
    name, raw = samples_file.word_file(TODAY)
    d = app.library.add(name, raw, "Finance")
    rows = app.search.rows([app.library.get(d["id"])])
    assert (d["title"], d["number"], d["effective"], d["scope"]) == ("Car Park Policy", "OPS-041", "2026-10-01", None)
    assert [(r["no"], r["topic"]) for r in rows][2:5] == [("2.2", "Who can have a space"), ("3.1", "Applying"), ("4.1", "Cost")] and "£15" in rows[4]["text"]


# ---------------------------------------------------------------- which version is valid
def test_versions_are_chosen_by_date(app):
    d = lambda day: [x["version"] for x in app.library.in_force("Sales", day) if x["title"] == TRAVEL]      # noqa: E731
    assert d("2025-12-31") == ["4"] and d("2026-12-22") == ["5"] and d("2027-04-01") == ["6"] and d("2010-01-01") == []
    states = app.library.states(app.library.all())
    assert sorted(states[x["id"]] for x in app.library.all() if x["title"] == TRAVEL) == ["coming", "current", "old"]
    assert "expired" in states.values()


def test_expired_and_withdrawn_documents_are_not_used(app):
    titles = {d["title"] for d in app.library.in_force("Sales")}
    over = [d for d in app.library.all() if app.library.states(app.library.all())[d["id"]] == "expired"]
    assert over and not titles & {d["title"] for d in over}
    d = next(d for d in app.library.in_force("Sales") if d["title"] == "Company Car Policy")
    app.library.update(d["id"], {"withdrawn": True})
    assert "Company Car Policy" not in {x["title"] for x in app.library.in_force("Sales")}


def test_a_newer_closed_version_does_not_bring_back_the_old_one(app):
    """Somebody who may not see version 2 must not be told that version 1 is still valid."""
    app.add("Key Policy", KEYS_10, number="T-777", version="1", start="1 April 2025")
    app.add("Key Policy", KEYS_7, number="T-777", version="2", start="1 April 2026", scope="HR")
    assert "Key Policy" not in {d["title"] for d in app.library.in_force("Sales")}
    assert [d["version"] for d in app.library.in_force("HR") if d["title"] == "Key Policy"] == ["2"]
    old = next(d for d in app.library.visible("Sales") if d["title"] == "Key Policy")
    assert app.library.states(app.library.all())[old["id"]] == "old"


@pytest.mark.parametrize("question,day", [
    ("What was the hotel limit for a trip to Edinburgh last December?", "2025-12-31"), ("How much can a hotel cost?", "2026-12-22"), ("What will a hotel cost in the next financial year?", "2027-04-01"), ("hotel limit next April", "2027-04-01"),
    ("the limit in March 2025", "2025-03-31"), ("may I go in december?", "2026-12-22"), ("did we get any money for it back in may 2025", "2025-05-31"), ("I stayed in York in February. What was the limit?", "2026-02-28"),
    ("I'm going to Leeds in March. What can the hotel cost?", "2027-03-01"), ("What is the hotel limit in March?", "2026-12-22"), ("I'm booking a room for May 2027", "2027-05-01"), ("How many days a week could we work from home in summer 2024?", "2024-07-31"),
    ("By when do I send in this month's expenses?", "2026-12-22"), ("How far ahead do I have to ask for leave?", "2026-12-22"), ("What if I cannot claim within 7 days?", "2026-12-22"), ("What was the limit two years ago?", "2024-12-31"),
    ("去年の12月に出張したときの、ホテル代の上限は？", "2025-12-31"), ("来年度のホテル代は？", "2027-04-01"), ("去年12月出差时，酒店费上限是多少？", "2025-12-31"), ("明年4月出差的酒店费？", "2027-04-01")])
def test_the_day_is_taken_from_the_question(question, day):
    assert day_of(question, TODAY)[0] == day


# ---------------------------------------------------------------- who may see what
def test_a_department_never_gets_a_closed_document(app):
    """Whatever is asked: no title, no clause, no count of a document that is closed to the department."""
    everything = app.library.all()
    for dept in ("Sales", "Operations", "HR", "Finance"):
        closed = [d for d in everything if d["scope"] is not None and dept not in d["scope"]]
        assert closed
        titles, texts = {d["title"] for d in closed} - {d["title"] for d in app.library.visible(dept)}, [c["text"] for c in app.library.clauses([d["id"] for d in closed])]
        for q in [*titles, *(t[:60] for t in texts), "multipliers of the bonus", "how long to keep quotations"]:
            out = json.dumps(app.question(q, dept), ensure_ascii=False)
            assert not any(t in out.replace(q, "") for t in titles), (dept, q)
            assert not any(t[:40] in out.replace(q, "") for t in texts if len(t) > 40), (dept, q)
        found = json.dumps(app.checks.findings(dept), ensure_ascii=False)
        assert not any(t in found for t in titles), dept


def test_word_weights_do_not_tell_about_closed_documents(app):
    """The index of a department is the same whether the closed document exists or not."""
    before = [(h["heading"], h["score"]) for h in app.hits("what is the multiplier of the bonus")]
    app.add("Multipliers", "The multiplier of the bonus follows the table of multipliers. Multiplier. Multiplier.", scope="HR")
    assert before and [(h["heading"], h["score"]) for h in app.hits("what is the multiplier of the bonus")] == before


def test_document_that_does_not_say_who_may_see_it(app):
    """Nobody but the department that brought it."""
    d = app.library.add("note.md", b"# Keys at night\n\nEffective from: 1 April 2026\n\n1. Keys\n1.1 At night the keys are in the safe of the gatehouse.", "Finance")
    assert d["scope"] == ["Finance"] and d["id"] not in {x["id"] for x in app.library.visible("Sales")}


def test_http_answers_the_same_for_closed_and_missing(http):
    sales, hr = who(http, "Sales"), who(http, "HR")
    closed = next(d for d in http.get(f"/api/docs?me={hr}").json() if d["scope"] == ["HR"])
    a, b = (http.get(f"/api/docs/{i}?me={sales}") for i in (closed["id"], 99999))
    assert a.status_code == b.status_code == 404 and a.json() == b.json()
    assert http.get(f"/api/docs/{closed['id']}/changes?me={sales}").status_code == 404
    own = next(d for d in http.get(f"/api/docs?me={sales}").json() if d["title"] == TRAVEL)
    assert http.get(f"/api/docs/{own['id']}/changes?me={sales}&before={closed['id']}").status_code == 404
    assert http.put(f"/api/docs/{own['id']}?me={sales}", json={"title": "x"}).status_code == 403 and http.delete(f"/api/docs/{own['id']}?me={sales}").status_code == 403
    assert http.get(f"/api/folders?me={sales}").status_code == 403 and http.post(f"/api/checks/start?me={sales}").status_code == 403
    assert http.get(f"/api/checks?me={sales}").json()["missed"] == []


# ---------------------------------------------------------------- finding clauses
def test_words_find_clauses_and_an_address_wins(app):
    assert app.hits("limit for accommodation")[0]["topic"] == "Accommodation"
    for q in ("What does section 9.1 of the Travel and Expenses Policy say?", "travel and expenses policy, clause 9", "FIN-012 9.1"):
        assert (app.hits(q)[0]["title"], app.hits(q)[0]["no"]) == (TRAVEL, "9.1"), q


def test_meaning_finds_other_words_and_every_text_is_calculated_once(smart, monkeypatch):
    calls, real = [], smart.core.embedder.documents
    monkeypatch.setattr(smart.core.embedder, "documents", lambda rows: calls.append(len(rows)) or real(rows))
    smart.library.reset()
    with smart.library._open() as db:
        db.execute("DELETE FROM vectors")
        db.commit()
    assert any(h["topic"] == "Accommodation" for h in smart.hits("What is the limit for a hotel?"))
    assert sum(calls) > 100
    n = len(calls)
    smart.hits("When do I have to claim?")
    assert len(calls) == n


def test_search_falls_back_to_words_when_the_small_model_breaks(smart, monkeypatch):
    monkeypatch.setattr(smart.core.embedder, "query", lambda _t: (_ for _ in ()).throw(AIError("model_crashed", model=SEARCH)))
    r = smart.search.run("limit for accommodation", smart.library.in_force("Sales"), 5)
    assert r["by"] == "words" and r["problem"] == "model_crashed" and r["hits"][0]["topic"] == "Accommodation"


# ---------------------------------------------------------------- answers
def test_answer_with_source_and_what_will_change(smart):
    events = smart.question("How much can a hotel cost under section 7.1 of the Travel and Expenses Policy?")
    kinds = [e["type"] for e in events]
    assert kinds[0] == "valid" and kinds.index("sources") < kinds.index("notices") < kinds.index("delta") and "checked" in kinds
    assert events[0]["today"] and events[0]["day"] == "2026-12-22" and events[0]["by"] == "meaning"
    sources = next(e for e in events if e["type"] == "sources")["sources"]
    n = next(s["n"] for s in sources if s["title"] == TRAVEL and s["no"] == "7.1")
    assert sources[n - 1]["doc"] == "Travel and Expenses Policy (version 5)"
    coming = [x for x in next(e for e in events if e["type"] == "notices")["notices"] if x["code"] == "coming" and x["n"] == n]
    assert coming and coming[0]["date"] == "2027-04-01" and [w["text"] for w in coming[0]["words"] if w["op"] != "same"] == ["£110", "£120"]


def test_answer_for_a_day_in_the_past_uses_the_old_version(smart):
    events = smart.question("What was the limit for accommodation last December?")
    assert events[0]["day"] == "2025-12-31" and not events[0]["today"]
    top = next(s for s in next(e for e in events if e["type"] == "sources")["sources"] if s["title"] == TRAVEL and "Accommodation" in s["heading"])
    assert "version 4" in top["doc"]
    assert any(n["code"] == "changed_since" for n in next(e for e in events if e["type"] == "notices")["notices"])
    assert smart.question("limit for accommodation", day="2025-12-31")[0]["day"] == "2025-12-31"


def test_without_a_model_the_clauses_are_shown_as_they_are(app):
    events = app.question("What is the limit for accommodation?")
    assert events[-1]["type"] in ("no_ai", "ended") and any(e["type"] == "no_ai" and e["code"] == "no_model" for e in events)
    assert next(e for e in events if e["type"] == "sources")["sources"][0]["no"] in ("7.1", "7.2") and events[0]["by"] == "words"


def test_the_model_is_asked_in_english_unless_the_answer_is_japanese(smart, monkeypatch):
    seen, real = [], smart.core.gateway.run
    monkeypatch.setattr(smart.core.gateway, "run", lambda messages, *a, **k: seen.append("\n".join(m["content"] for m in messages)) or real(messages, *a, **k))
    for lang in ("en", "zh", "ja"):
        smart.question("What was the limit for accommodation last December?", lang=lang)
    # an answer in Chinese needs its language, the agreed "nothing found" and the reminder at the end in Chinese; the rules themselves are English
    assert not re.search(r"[\u3040-\u30ff\u3400-\u9fff]", seen[0]) and seen[1].startswith("You are the person who answers") and "规程" not in seen[1] and "社内規程の案内係" in seen[2] and "2025-12-31" in seen[0]


def test_question_without_an_answer_is_kept_for_the_document_managers(smart, monkeypatch):
    monkeypatch.setattr("ai_core.answer.stream", lambda *a, **k: iter([{"type": "sources", "sources": []}, {"type": "not_found"}]))
    for _ in range(2):
        smart.question("What is on the canteen menu?")
    smart.question("What is on the canteen menu?", day="2025-01-01")
    monkeypatch.setattr("ai_core.answer.stream", lambda *a, **k: iter([{"type": "sources", "sources": []}, {"type": "not_found", "dropped": "Something made up"}]))
    smart.question("What is for dinner?")         # the policies may well answer this: not a gap
    assert [(m["question"], m["n"]) for m in smart.library.missed()] == [("What is on the canteen menu?", 2)]


def test_a_better_fitting_document_that_is_over_is_named(smart):
    over = next(d for d in smart.library.all() if d["expires"] and d["expires"] < "2026-12-22")
    row = smart.search.rows([over])[-1]
    ended = [e for e in smart.question(row["text"].split(".")[0]) if e["type"] == "ended"]
    assert ended and ended[0]["doc"] == over["title"] and ended[0]["expires"] == over["expires"]


def test_what_may_go_to_a_commercial_api(smart, api):
    keys.save("compatible", "test-key-1")
    smart.core.runtime.stop()
    question = "What is the limit for accommodation?"
    base = {"engine": "auto", "provider": "compatible", "provider_model": "m", "provider_url": api.url + "/v1", "confirm_external": False}
    smart.core.settings.update(base | {"external_max": "public"})
    assert any(e["type"] == "no_ai" for e in smart.question(question)) and not api.requests        # company rules are not public
    smart.core.settings.update({"external_max": "internal"})
    events = smart.question("What is the multiplier of the base amount for an A?", "HR")
    assert any(s["level"] == "confidential" for e in events if e["type"] == "sources" for s in e["sources"]) and not api.requests
    assert next(e for e in smart.question(question) if e["type"] == "route")["destination"] == "external" and "Accommodation" in api.sent
    # nothing is sent before the person has seen the text
    n = len(api.requests)
    smart.core.settings.update({"confirm_external": True})
    assert any(e["type"] == "confirm" for e in smart.question(question)) and len(api.requests) == n
    assert not any(e["type"] == "confirm" for e in smart.question(question, confirmed=True)) and len(api.requests) == n + 1


# ---------------------------------------------------------------- references and revisions
def test_broken_references_of_the_samples(app):
    found = {(f["a"]["title"], f["a"]["no"]): f for f in kind(app.checks.findings("Finance"), "reference")}
    assert {k: f["code"] for k, f in found.items()} == {(CLAIM, "3.3"): "moved", ("Laptop and Phone Guide", "3.2"): "no_clause", ("Staff Handbook", "22.1"): "no_document"}
    moved = found[CLAIM, "3.3"]
    assert (moved["no"], moved["was"], moved["is"], moved["suggestion"]["no"]) == ("section 9", "9 Daily allowance", "9 Cancelled trips", "8.1")


@pytest.mark.parametrize("text,found", [
    ("Pay the amount set out in section 9 of the Travel and Expenses Policy.", [(TRAVEL, "9", "section 9 of the Travel and Expenses Policy")]),
    ("See How to Claim Expenses, section 3.2.", [(CLAIM, "3.2", "How to Claim Expenses, section 3.2")]), ("Travel and Expenses Policy (section 7.2)", [(TRAVEL, "7.2", "Travel and Expenses Policy (section 7.2)")]),
    ("as set out in the Purchasing Policy", [("Purchasing Policy", "", "Purchasing Policy")]), ("Sections 8 and 9 of the travel and expenses policy apply.", [(TRAVEL, "8", "Sections 8 and 9 of the travel and expenses policy"), (TRAVEL, "9", "Sections 8 and 9 of the travel and expenses policy")]),
    ("See clause 12 and Appendix A.", [("", "12", "clause 12"), ("", "Appendix A", "Appendix A")]), ("Our data protection rules follow the Data Protection Policy.", [("Data Protection Policy", "", "Data Protection Policy")]),
    ("section 4 of the Companies Act", []), ("Your insurance policy must cover business use.", []), ("This policy replaces all other policies and guides.", []), ("The Highway Code applies.", [])])
def test_ways_to_refer_to_a_document(text, found):
    assert [(r["title"], r["no"], r["words"]) for r in references.find({"text": text}, [TRAVEL, CLAIM])] == found


def test_reference_to_an_existing_clause_is_fine(app):
    d = app.add("Parking Policy", "Follow section 7.1 of the Travel and Expenses Policy, the expenses policy and the Information Security Policy. See also section 1 and clause 2.1.")
    assert not [f for f in kind(app.checks.findings("Finance"), "reference") if f["a"]["doc_id"] == d["id"]]


def test_reference_to_a_missing_place_in_the_same_document(app):
    d = app.add("Parking Policy", "The spaces are listed in Appendix A. The cost is set out in clause 12.")
    assert [(f["code"], f["title"], f["no"]) for f in kind(app.checks.findings("Finance"), "reference") if f["a"]["doc_id"] == d["id"]] == [("no_clause", "Parking Policy", "Appendix A"), ("no_clause", "Parking Policy", "section 12")]


def test_reference_does_not_reveal_a_closed_document(app):
    """The clause names a document of another department: this person must not learn whether it exists."""
    app.add("Report Policy", "Ratings follow the Secret Rating Standard.")
    a = [f["code"] for f in kind(app.checks.findings("Sales"), "reference") if f["a"]["title"] == "Report Policy"]
    app.add("Secret Rating Standard", "There are five ratings.", scope="HR")
    b = [f["code"] for f in kind(app.checks.findings("Sales"), "reference") if f["a"]["title"] == "Report Policy"]
    assert a == b == ["no_document"] and not [f for f in kind(app.checks.findings("HR"), "reference") if f["a"]["title"] == "Report Policy"]


def test_changes_between_versions(app):
    docs = [d for d in app.library.all() if d["title"] == TRAVEL]
    old, new, coming = (app.search.rows([d]) for d in sorted(docs, key=lambda d: d["effective"]))
    changes = revisions.compare(old, new)
    assert {c["kind"] for c in changes} == {"changed", "added", "removed", "moved"}
    for c in changes:
        if c["kind"] == "changed":        # the marked words give back both texts
            assert "".join(w["text"] for w in c["words"] if w["op"] != "add") == c["old"]["text"] and "".join(w["text"] for w in c["words"] if w["op"] != "del") == c["new"]["text"]
    assert [(c["old"]["no"], c["new"]["no"]) for c in changes if c["kind"] == "moved"] == [("9.2", "8.2")]
    assert revisions.compare(new, new) == [] and [c["new"]["no"] for c in revisions.compare(new, coming)] == ["7.1", "7.2", "8.3"]


def test_a_paragraph_that_is_put_in_does_not_shift_the_others():
    """The paragraphs of a section share its heading. The new 7.2 is new; the old 7.2 is found again as 7.3."""
    row = lambda n, no, text: {"clause": n, "no": no, "topic": "Accommodation", "heading": no, "text": text}       # noqa: E731
    old = [row(1, "7.1", "Hotels cost up to £95 a night."), row(2, "7.2", "In London the limit is £140 a night.")]
    new = [row(3, "7.1", "Hotels cost up to £95 a night."), row(4, "7.2", "Ask your line manager before you book a room abroad."), row(5, "7.3", "In London the limit is £140 a night.")]
    assert [(c["kind"], c["new"]["no"]) for c in revisions.compare(old, new)] == [("added", "7.2"), ("moved", "7.3")]


def test_a_change_of_several_words_is_shown_as_one():
    assert [(w["op"], w["text"]) for w in revisions.words("after two years of work", "after six months of work")] == [("same", "after "), ("del", "two years"), ("add", "six months"), ("same", " of work")]


def test_impact_of_a_revision(app):
    others = [r for r in app.search.rows(app.library.in_force("Finance")) if r["title"] != TRAVEL]
    docs = sorted((d for d in app.library.all() if d["title"] == TRAVEL), key=lambda d: d["effective"])
    changes = revisions.compare(app.search.rows([docs[0]]), app.search.rows([docs[1]]))
    found = revisions.impact(changes, TRAVEL, others, lambda row, rows: [(1.0, r) for r in rows if r["title"] == CLAIM])
    assert {(x["why"], x["clause"]["no"], *x.get("values", ())) for x in found if x["clause"]["title"] == CLAIM} == {("reference", "3.3"), ("old_value", "3.2", "£95"), ("old_value", "3.4", "10 days")}


def test_the_same_amount_for_something_else_is_no_impact(app):
    old = [{"clause": 1, "no": "7.1", "topic": "Accommodation", "heading": "7.1 (Accommodation)", "text": "Hotels cost up to £95 a night."}]
    new = [dict(old[0], clause=2, text="Hotels cost up to £110 a night.")]
    others = [{"clause": 3, "no": "3.2", "topic": "Hotels", "text": "You can spend up to £95 a night."}, {"clause": 4, "no": "2.1", "topic": "Entertaining customers", "text": "A dinner may cost up to £95 a head."}]
    assert [x["clause"]["clause"] for x in revisions.impact(revisions.compare(old, new), TRAVEL, others, lambda row, rows: [(1.0, r) for r in rows])] == [3]


# ---------------------------------------------------------------- contradictions
@pytest.mark.parametrize("a,b,differs", [
    ("Send in the claim within 7 days.", "Send in the claim within 10 days.", ["number"]), ("Send it in within two weeks.", "Send it in within 14 days.", []), ("Up to £1,000 is allowed.", "Up to £1k is allowed.", []), ("within four weeks", "within one month", []),
    ("Enter it by 5 pm on the day before.", "Enter it by 9 am on the same day.", ["number"]), ("Deliveries are accepted until noon.", "Deliveries are accepted until 12 pm.", []), ("The office opens at 9 am.", "The office opens at 9.30 am.", ["number"]),
    ("Meetings are held four times a year.", "Meetings are held twice a year.", ["number"]), ("Change it every three months.", "Change it quarterly.", []), ("The stock is counted monthly.", "The stock is counted once a year.", ["number"]), ("You get half of the fee back.", "You get 50% back.", []),
    ("The bonus is paid in June and December.", "The bonus is paid in July and December.", ["number"]), ("Valid from 1 April 2025.", "Valid from 1 April 2026.", []), ("The daily allowance is £30 a day.", "Send in the claim within 10 days.", []),
    ("Hotels cost up to £95 a night.", "Hotels cost up to £95 a night, in London £140.", []), ("You may work from home on up to three days a week.", "Enter the day by 9 am on the same day.", []), ("You may work from home on up to three days a week.", "Working from home is possible on two days per week.", ["number"]), ("Invoices are kept for five years.", "The check takes five working days.", []), ("Animals above 20 kg are lifted by two people.", "Two people lift any animal above 15 kg.", ["number"]),
    ("The Finance Manager approves it.", "The Sales Manager approves it.", ["who"]), ("Tell your manager.", "Tell your line manager.", []), ("Lost keys are reported to IT.", "Lost keys are reported to reception.", ["who"]),
    ("You must not use your own phone for work.", "You may use your own phone for work.", ["allowed"]), ("You are not required to change your password.", "Change your password every three months.", ["allowed"]), ("If you cannot find a room, ask your line manager.", "Ask your line manager for a room.", []),
    ("Claims cost no more than £50.", "Claims cost up to £50.", []), ("Everyone wears a helmet at all times.", "You can decide for yourself about the helmet.", ["allowed"]),
    ("Wash your hands first, then put on the apron.", "Put on your apron first and then wash your hands.", ["order"]), ("Wash your hands first, then put on the apron.", "Put on the apron after you have washed your hands.", []),
    ("Ask for leave by phone.", "Ask for leave by email.", ["way"]), ("Attach the receipt.", "Attach the receipt and send in the claim.", []), ("Parking is free for staff.", "Staff pay £2 a day for parking.", ["number"]),
    ("Food may be eaten at your desk.", "Eating at your desk is not permitted.", ["allowed"]), ("Overtime is paid at 1.5 times the normal rate.", "Overtime is paid at double the normal rate.", ["number"]),
    ("Claims are paid by bank transfer.", "Claims are paid in cash.", ["way"]), ("Interviews are held by two people.", "One person holds the interview.", ["number"])])
def test_what_differs_between_two_clauses(a, b, differs):
    assert conflicts.tension(a, b) == differs


def test_the_same_kind_of_amount_for_two_things_is_no_contradiction():
    row = lambda title, heading, text: {"title": title, "heading": heading, "topic": heading, "text": text}        # noqa: E731
    a, b = row("Filing Procedure", "Quotations", "Keep quotations for three years from the date of issue."), row("Sales Guide", "How long a quotation is valid", "A quotation is valid for 30 days from the date of issue.")
    assert conflicts.confirmed(a, b, a["text"], b["text"]) is None and conflicts.suspicion(a, b) is None
    hotel, meal = row(TRAVEL, "Accommodation", "The limit is £110 a night."), row("Entertaining Policy", "Meals", "The limit is £60 a head.")
    assert conflicts.confirmed(hotel, meal, hotel["text"], meal["text"]) is None
    knows = row("Parental Guide", "Working from home", "You may work from home on four days a week, see section 3 of the Working from Home Policy.")
    assert conflicts.confirmed(row("Working from Home Policy", "How often", "x"), knows, "You may work from home on up to three days a week.", knows["text"]) is None


def test_japanese_regulations_are_still_read():
    """The rules for Japanese are as they were. The sample and the measurements are English."""
    t = conflicts.tension
    assert conflicts.rules_for("領収書を付ける。") is japanese and conflicts.rules_for("Attach the receipt.") is english
    assert t("7日以内に出す。", "10日以内に出す。") == ["number"] and t("2週間以内に出す。", "14日以内に出す。") == [] and t("1万円までとする。", "10,000円までとする。") == []
    assert "allowed" in t("私物の端末を使ってはならない。", "私物の端末を使うことができる。") and "who" in t("総務部長が承認する。", "経理部長が承認する。")
    assert t("午前11時で締め切る。", "正午までに受け付ける。") == ["number"] and t("年四回開く。", "年2回開く。") == ["number"] and t("5年間保管する。", "審査に5営業日かかる。") == []
    assert "order" in t("先に手袋を外し、その後でエプロンを外す。", "まずエプロンを外し、最後に手袋を外す。") and t("2 年次有給休暇は、3営業日前までに申請する。", "申請は、3営業日前までです。") == []
    assert [(r["title"], r["no"]) for r in references.find({"text": "日当は、出張旅費規程第9条の金額とする。この規程第1条も参照する。"})] == [("出張旅費規程", "第9条")]
    assert japanese.amounts("1泊10000円、7日以内") == {"10,000円", "7日"}


def test_a_quote_that_the_model_changed_is_shown_as_it_stands():
    text = "They are not taken on private journeys, whether that is the weekly shop or a day out. Fuel is paid by the company."
    assert conflicts._as_written("The vans are not taken on private journeys, whether that is the weekly shop or a day out.", text) == "They are not taken on private journeys, whether that is the weekly shop or a day out."
    assert conflicts._as_written("Fuel is paid by the company.", text) == "Fuel is paid by the company." and conflicts._as_written("Nobody may drive a van at night.", text) == "" == conflicts._as_written("", text)


def test_the_examples_for_the_model_are_right():
    """What code sees in the worked examples has to fit what they teach, and their quotes have to stand in their clauses."""
    from shirubase import comparisons
    for a, b, (qa, qb), _, (same, both), difference, topic in comparisons._EXAMPLES:
        assert qa in a[1] and qb in b[1] and set(difference) == set(topic) == {"en", "ja", "zh"}, a
        assert both == "yes" or same == "yes" and conflicts.tension(qa, qb), a
    assert len(comparisons.messages("en")) == 2 * len(comparisons._EXAMPLES) and "休憩の長さ" in comparisons.messages("ja")[1]["content"]


def test_topics_are_nouns_and_documents_have_names():
    a, b = {"title": TRAVEL, "topic": "Accommodation"}, {"title": CLAIM, "topic": "Hotels"}
    assert [conflicts._topic(t, a, b) for t in ("Hotel limit.", "The topic is the hotel limit", "how to claim expenses", "")] == ["Hotel limit", "The hotel limit", "Accommodation", "Accommodation"]


def keys_of(smart, learn=True, **more):
    return smart.add("Key Policy", KEYS_7, topic="Returning keys", learn=learn), smart.add("Key Guide", KEYS_10, topic="Returning keys", learn=learn, **more)


def test_comparison_finds_marks_and_remembers(smart):
    keys_of(smart)
    first = smart.checks.findings("Sales")
    assert first["unread"] >= 1 and not kind(first, "conflict") and not kind(first, "suspect")
    smart.checks.start()
    smart.checks.wait(60)
    assert smart.checks.progress["state"] == "done" and smart.checks.progress["done"] == smart.checks.progress["total"]
    f = next(f for f in kind(smart.checks.findings("Sales"), "conflict") if {f["a"]["title"], f["b"]["title"]} == {"Key Policy", "Key Guide"})
    assert {f["a"]["quote"], f["b"]["quote"]} == {KEYS_7, KEYS_10}
    assert f[f["first"]["side"]]["title"] == "Key Policy" and f["first"]["why"] == "rank" and "“Key " in f["why"] and "lause A" not in f["why"]
    smart.checks.start()
    smart.checks.wait(60)
    assert smart.checks.progress["total"] == 0              # nothing is read twice
    n = [x for x in next(e for e in smart.question("Until when do I return the key to reception after I have used it?") if e["type"] == "notices")["notices"] if x["code"] == "conflict"]
    assert any(x["other"]["title"].startswith("Key") for x in n)


def test_invented_quotes_are_never_shown(smart, monkeypatch, model):
    smart.core.runtime.stop()
    monkeypatch.setenv("FAKE_LLAMA", "wrong")
    smart.core.runtime.start(model("qwen3.5-4b"))
    keys_of(smart)
    smart.checks.start()
    smart.checks.wait(60)
    assert smart.checks.progress["done"] >= 1 and not kind(smart.checks.findings("Finance"), "conflict") and not kind(smart.checks.findings("Finance"), "suspect")


def test_a_difference_that_code_cannot_see_is_only_a_suspicion(smart, monkeypatch):
    """The model may call two very similar clauses different. Without a visible difference that is never shown as a contradiction."""
    a, b = "Keys are kept in the blue cabinet by the door of the gatehouse.", "Keys are kept in the tall cabinet by the door of the gatehouse."
    smart.add("Key Policy", a, topic="Keeping keys"), smart.add("Key Guide", b, topic="Keeping keys")
    monkeypatch.setattr(smart.core.gateway, "text", lambda *_a, **_k: (json.dumps({"a_rule": a, "b_rule": b, "a_case": "keeping keys", "b_case": "keeping keys", "same_case": "yes", "both": "no", "difference": "Another cabinet.", "topic": "Place of the keys"}), {"model": "m"}))
    smart.checks.start()
    smart.checks.wait(60)
    f = smart.checks.findings("Finance")
    assert [x["topic"] for x in kind(f, "suspect") if x["a"]["title"].startswith("Key")] == ["Place of the keys"] and not [x for x in kind(f, "conflict") if x["a"]["title"].startswith("Key")]


def test_contradiction_with_a_closed_document_is_only_for_those_who_see_both(smart):
    keys_of(smart, scope="HR")
    smart.checks.start()
    smart.checks.wait(60)
    see = lambda dept: [f for f in kind(smart.checks.findings(dept), "conflict") if {f["a"]["title"], f["b"]["title"]} == {"Key Policy", "Key Guide"}]      # noqa: E731
    assert len(see("HR")) == 1 and see("Sales") == [] and see("Finance") == []
    key = see("HR")[0]["key"]
    with pytest.raises(AIError) as e:
        smart.checks.set_state(key, "fixed", "", "x", "Finance")
    assert e.value.code == "finding_missing"
    out = json.dumps(smart.question("Until when do I return the key to reception after I have used it?", "Sales"), ensure_ascii=False)
    assert "Key Policy" in out and "Key Guide" not in out and KEYS_10 not in out


def test_without_a_model_there_are_only_suspicions(app):
    f = app.checks.findings("Sales")
    assert kind(f, "suspect") and not kind(f, "conflict") and all(x["why"] == "" and x["a"]["quote"] in x["a"]["text"] and x["b"]["quote"] in x["b"]["text"] for x in kind(f, "suspect"))
    assert {("10.1", "3.4"), ("7.1", "3.2"), ("4.1", "2.1"), ("2.1", "12.1")} <= {(x["a"]["no"], x["b"]["no"]) for x in kind(f, "suspect")}
    with pytest.raises(AIError) as e:
        app.checks.start()
    assert e.value.code == "check_no_model"


def test_findings_wait_until_the_meaning_is_known(smart):
    smart.add("Key Policy", KEYS_7, topic="Returning keys", learn=False)
    first = smart.checks.findings("Sales")
    assert not first["ready"] and first["unread"] == 0          # the screen says "reading", not "nothing found"
    smart.search._thread.join(20)
    assert smart.checks.findings("Sales")["ready"]


def test_state_and_note_are_kept_and_a_changed_clause_opens_again(smart):
    a, _ = keys_of(smart)
    smart.checks.start()
    smart.checks.wait(60)
    f = next(f for f in kind(smart.checks.findings("Finance"), "conflict") if {f["a"]["title"], f["b"]["title"]} == {"Key Policy", "Key Guide"})
    smart.checks.set_state(f["key"], "fine", "Checked", "Priya Nair", "Finance")
    f = next(x for x in smart.checks.findings("Finance")["findings"] if x["key"] == f["key"])
    assert (f["state"], f["note"], f["who"]) == ("fine", "Checked", "Priya Nair")
    assert not [n for e in smart.question("Until when do I return the key to reception?") if e["type"] == "notices" for n in e["notices"] if n["code"] == "conflict" and n["key"] == f["key"]]
    smart.library.delete(a["id"])
    before = smart.checks.findings("Finance")["unread"]
    smart.add("Key Policy", KEYS_7.replace("7", "5"), topic="Returning keys")
    assert smart.checks.findings("Finance")["unread"] > before       # the new text has to be read


def test_dates_that_need_attention(app):
    f = app.checks.findings("Finance")
    assert {x["kind"] for x in f["findings"]} >= {"expired", "review", "reference"}
    app.library.add("undated.md", b"# Noticeboard Rules\n\nAudience: All staff\n\n1. Notices\n1.1 A notice may hang for one month.", "Finance")
    assert [x["doc"]["title"] for x in kind(app.checks.findings("Sales"), "no_date")] == ["Noticeboard Rules"]


# ---------------------------------------------------------------- files, folders, corrections
def test_the_same_file_twice(app):
    app.add("Key Policy", "Return the key.")
    with pytest.raises(AIError) as e:
        app.add("Key Policy", "Return the key.")
    assert e.value.code == "doc_duplicate"


def test_versions_without_a_number_belong_together(app):
    for start, text in (("1 April 2025", "£5"), ("1 April 2026", "£8")):
        app.library.add(f"{start}.md", f"# Locker {'policy' if '2025' in start else 'Policy'}\n\nEffective from: {start}\nAudience: All staff\n\n1. Cost\n1.1 A locker costs {text} a month. The amount is taken from your salary.\n".encode(), "Finance")
    assert [app.search.rows([d])[0]["text"] for d in app.library.in_force("Sales") if d["title"].startswith("Locker")] == ["A locker costs £8 a month. The amount is taken from your salary."]


def test_folder_is_read_again_and_never_changed(app, tmp_path):
    root = tmp_path / "Policies"
    (root / "HR").mkdir(parents=True)
    a, b, c = root / "a.md", root / "HR" / "b.md", root / "c.md"
    a.write_text(RULE.format(title="Alpha Policy", number="A-1", start="1 April 2026", version="1", scope="All staff", topic="Keys", text=KEYS_7), "utf-8")
    b.write_text("# Beta Guidelines\n\nEffective from: 1 April 2026\n\n1. Ratings\n1.1 There are five ratings.", "utf-8")
    c.write_text("# Gamma Guidelines\n\nEffective from: 1 April 2026\n\n1. Desks\n1.1 Desks are cleared every evening.", "utf-8")
    (root / "broken.docx").write_bytes(b"PK broken")
    f = app.library.add_folder(str(root), "Finance")
    assert (f["result"]["added"], [x["code"] for x in f["result"]["failed"]]) == (3, ["doc_broken"])
    scope = {d["title"]: d["scope"] for d in app.library.all()}
    assert (scope["Alpha Policy"], scope["Beta Guidelines"], scope["Gamma Guidelines"]) == (None, ["HR"], ["Finance"])          # what does not say who may read it stays with the department that brought it
    d = next(d for d in app.library.all() if d["title"] == "Alpha Policy")
    app.library.update(d["id"], {"owner": "Operations"})
    a.write_text(a.read_text("utf-8").replace("7 days", "3 days"), "utf-8")
    b.unlink()
    r = app.library.sync(f["id"], "Finance")["result"]
    assert (r["added"], r["updated"], r["removed"], r["same"]) == (0, 1, 1, 1)
    d = next(d for d in app.library.all() if d["title"] == "Alpha Policy")
    assert d["owner"] == "Operations" and "3 days" in app.library.text(d["id"])            # the correction by hand stays
    assert sorted(p.name for p in root.rglob("*") if p.is_file()) == ["a.md", "broken.docx", "c.md"]


@pytest.mark.parametrize("path,code", [(Path.cwd().anchor, "folder_wide"), (str(Path.home()), "folder_wide"), ("relative", "folder_missing"), (str(Path.cwd() / "nowhere" / "at" / "all"), "folder_missing")])
def test_folders_that_are_refused(app, path, code):
    with pytest.raises(AIError) as e:
        app.library.add_folder(path)
    assert e.value.code == code


# ---------------------------------------------------------------- HTTP, texts, samples
def test_ask_over_http_saves_only_what_helped(http):
    me = who(http, "Sales")
    lines = [json.loads(x) for x in http.post("/api/ask", json={"question": "What is the limit for accommodation?", "me": me}).text.splitlines()]
    assert lines[0]["type"] == "start" and lines[1]["type"] == "valid"
    assert http.get("/core/savings").json()["minutes"] == 0
    for _ in range(2):
        http.post("/api/useful", json={"id": lines[0]["id"], "useful": True})
    assert http.get("/core/savings").json()["minutes"] == 8
    http.post("/api/useful", json={"id": lines[0]["id"], "useful": False})
    assert http.get("/core/savings").json()["minutes"] == 0
    assert http.post("/api/ask", json={"question": "x", "me": me, "day": "2026-1-1"}).status_code == 400 and http.post("/api/ask", json={"question": "x", "me": 999}).status_code == 404


def test_finding_marked_as_fixed_counts_once(http):
    me = who(http, "Finance")
    f = next(f for f in http.get(f"/api/checks?me={me}").json()["findings"] if f["kind"] == "reference")
    for state, minutes in (("fixed", 30), ("fixed", 30), ("fine", 0)):
        assert http.put(f"/api/checks/{f['key']}?me={me}", json={"state": state, "note": "Checked"}).status_code == 200
        assert http.get("/core/savings").json()["minutes"] == minutes
    assert http.put(f"/api/checks/{f['key']}?me={me}", json={"state": "nonsense"}).status_code == 404


def test_practice_file_upload_correction_and_removal(http):
    me = who(http, "Finance")
    d = http.post(f"/api/practice?me={me}").json()
    assert d["title"] == "Car Park Policy" and http.post(f"/api/practice?me={me}").json()["error"]["code"] == "doc_duplicate"
    assert http.put(f"/api/docs/{d['id']}?me={me}", json={"scope": ["Finance"], "level": "confidential"}).json()["scope"] == ["Finance"]
    assert http.get(f"/api/docs/{d['id']}?me={who(http, 'Sales')}").status_code == 404
    assert http.delete(f"/api/docs/{d['id']}?me={me}").status_code == 200
    r = http.post(f"/api/docs?me={me}", files={"file": ("empty.txt", b"  ")})
    assert r.status_code == 400 and r.json()["error"]["code"] == "doc_empty"


def test_samples_can_be_removed_and_restored(http):
    assert http.get("/api/info").json()["samples"]
    http.delete("/api/samples")
    me = who(http, "Sales")
    assert http.get(f"/api/docs?me={me}").json() == [] and http.get(f"/api/checks?me={me}").json()["findings"] == []
    lines = [json.loads(x) for x in http.post("/api/ask", json={"question": "What is the limit for accommodation?", "me": me}).text.splitlines()]
    assert lines[-1]["type"] in ("no_ai", "not_found")
    http.post("/api/samples")
    assert len(http.get(f"/api/docs?me={me}").json()) > 10


def test_mcp_offers_only_what_is_open_to_everybody(home):
    import asyncio
    from shirubase import mcp_app
    app = App()
    server = mcp_app.create(app.library, app.search)
    call = lambda name, args: asyncio.run(server.call_tool(name, args))        # noqa: E731
    out = str(call("find_rule", {"question": "multiplier of the bonus"})) + str(call("list_rules", {}))
    assert "Appraisal" not in out and TRAVEL in out
    assert "version 4" in str(call("find_rule", {"question": "limit for accommodation", "day": "2025-12-31"}))


def test_samples_work_on_any_day(tmp_path):
    """The years in the samples follow the calendar: every planted problem is there whenever the app is started."""
    for n, today in enumerate((date(2027, 1, 5), date(2027, 3, 31), date(2027, 4, 1), date(2028, 9, 30))):
        lib = Library(tmp_path / f"{n}.db", today=lambda: today)
        states = lib.states(lib.all())
        assert set(states.values()) == {"current", "old", "coming", "expired"}, today
        assert len([d for d in lib.in_force("Sales") if d["title"] == TRAVEL]) == 1


def test_the_sample_is_british_and_made_up(app):
    text = "\n".join(app.library.text(d["id"]) for d in app.library.all())
    assert len(app.library.all()) == 25 and "£" in text and not re.search(r"[\u3040-\u30ff\u3400-\u9fff¥$]|\b(?:color|center|vacation)\b", text)
    assert set(re.findall(r"\b0\d{3,4}[ \d]{6,}\d", text)) <= {"01632 960 210", "01632 960 299"}         # numbers that Ofcom keeps free for fiction


def test_locales():
    texts = {c["code"]: json.loads((LOCALES / f"{c['code']}.json").read_text("utf-8")) for c in i18n.languages(LOCALES)}
    assert set(texts) == {"ja", "zh", "en"} and not re.search(r"[\u3040-\u30ff\u3400-\u9fff]", json.dumps(texts["en"], ensure_ascii=False))
    for lang, data in texts.items():
        assert data.keys() == texts["en"].keys(), lang
        for key, value in data.items():
            assert value.strip() and sorted(re.findall(r"{\w+}", value)) == sorted(re.findall(r"{\w+}", texts["en"][key])), (lang, key)


def test_every_text_on_the_screen_exists():
    code = (ROOT / "apps/03-shirubase/shirubase/static/app.js").read_text("utf-8")
    known = set(json.loads((LOCALES / "en.json").read_text("utf-8"))) | set(json.loads((ROOT / "packages/ai-core/ai_core/locales/en.json").read_text("utf-8")))
    used = set(re.findall(r'\bt\("([a-z_.0-9]+)"', code)) | {f"error.{c}" for f in (ROOT / "apps/03-shirubase/shirubase").glob("*.py") for c in re.findall(r'AIError\("([a-z_]+)"', f.read_text("utf-8"))}
    assert not used - known
