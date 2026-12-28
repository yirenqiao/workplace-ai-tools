import csv
import io
import json
import re
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ai_core import i18n, keys, sensitivity
from ai_core.core import Core
from ai_core.errors import AIError
from helpdesk import drafts, insight, triage, urgent
from helpdesk.app import LOCALES, create_app
from helpdesk.consult import consult, reply
from helpdesk.desk import SAMPLES, Desk, parse_manual

ROOT = Path(__file__).resolve().parents[3]
VOICE = "nobody hears my microphone when I am in online calls"
PHONE = "I've left my work phone on the train"


@pytest.fixture
def core():
    c = Core("helpdesk")
    yield c
    c.close()


@pytest.fixture
def desk():
    return Desk()


@pytest.fixture
def http():
    with TestClient(create_app(autostart=False), base_url="http://127.0.0.1:8766") as client:
        yield client


def run(events):
    out = list(events)
    return out, {e["type"]: e for e in out}, "".join(e.get("text", "") for e in out if e["type"] == "delta")


def ready(core, model_id):
    core.runtime.start(model_id)
    for _ in range(100):
        if core.gateway.local_ready():
            return
        time.sleep(0.05)
    raise AssertionError("the stand-in model did not start")


def person(desk, role):
    return next(p["id"] for p in desk.people() if p["role"] == role)


# ---------------------------------------------------------------- emergencies
EMERGENCIES = """lost|I've left my work phone on the train
lost|My bag was stolen from the car, the laptop was in it
lost|cant find my door pass anywhere
lost|has anyone handed in a set of warehouse keys? can't find mine
lost|I got off the bus without my briefcase, the signed contracts were in there
phishing|I clicked on a strange link and typed my password in
phishing|got a dodgy looking email from "the bank"
phishing|Someone rang, said he was from Microsoft and wanted the code on my phone
phishing|I scanned a QR code on the parking meter and it wanted my card details, then nothing happened
malware|There's a ransom note on my screen, pay 2 bitcoin
malware|everything on the S drive ends in .locked since this morning
malware|A man from Microsoft rang about my slow PC, he's on it now fixing things
malware|the mouse is moving by itself
malware|big red page says my PC is infected and I must call this number, it won't close
leak|I've sent the customer list to the wrong person
leak|Put all the customers in Cc instead of Bcc
leak|Everybody in the warehouse can open the salary folder
intrusion|My phone keeps asking me to approve a sign-in, I'm not signing in anywhere
intrusion|there are mails in my sent items that I didn't write
outage|Nobody on the second floor can get online
outage|internet's down for the whole office
outage|website's down, customers are ringing
fraud|Tindlewood have emailed new bank details, can you change them in the system?
fraud|The managing director wants gift cards for a client, send her the codes, she's in a meeting
fraud|an invoice from a firm that nobody here has ever heard of
danger|There's smoke coming out of the UPS
danger|funny burning smell from the plug under my desk
danger|water is dripping onto the server cabinet
danger|the printer is on fire
stranger|There's someone in the server room and nobody knows who he is
stranger|the lock on the back door has been forced"""
ORDINARY = """How do I spot a phishing email? Is there a course?
Where is the loss report form?
What do I do if my phone gets stolen on holiday?
Found my pass again, it was in my other coat
Can I borrow a USB stick?
I've lost my password
I've lost the will to live with this spreadsheet
The VPN won't connect from home
How do I update the virus scanner?
I'd like to order a mouse for everyone on my team
I want to send a large file to a customer
the printer is on fire today, 500 pages and not a single jam!
Is the fire drill at 11 still on?
Everyone else is fine, only my Wi-Fi is slow
Nobody can hear me on Teams
My bank has changed, where do I give payroll my new account number?
A burning question: does the label printer do A5?
The laptop you lent me is in my bag, when do you need it back?
We had a phishing mail last year, do we still have the poster?
Off sick, I've caught a virus. Can somebody change my out of office?"""


@pytest.mark.parametrize("line", EMERGENCIES.split("\n"))
def test_emergencies_are_found_by_rules(line):
    kind, text = line.split("|")
    found = urgent.find(text)
    assert found and found["kind"] == kind and all(w.lower() in text.lower() for w in found["word"].split(", ")), found


@pytest.mark.parametrize("text", ORDINARY.split("\n"))
def test_ordinary_questions_raise_no_alarm(text):
    assert urgent.find(text) is None


@pytest.mark.parametrize("text,kind", [
    ("会社のスマホを、電車に置き忘れました", "lost"), ("怪しいメールの添付を開いてしまいました", "phishing"), ("マウスが勝手に動いています", "malware"), ("間違えて、別のお客様に見積書を送ってしまいました", "leak"),
    ("身に覚えのない承認の通知が、スマホに来ました", "intrusion"), ("フロアの全員がネットにつながりません", "outage"), ("取引先から、振込先の変更のメールが来ました", "fraud"), ("サーバー室から煙が出ています", "danger"), ("倉庫に知らない人がいます", "stranger"),
    ("我的手机丢了", "lost"), ("所有人都连不上网络", "outage"), ("插座冒烟了", "danger"),
    ("パスワードを忘れました", None), ("怪しいメールの見分け方の研修はいつですか", None), ("なくしたと思った社員証が見つかりました", None), ("密码忘了", None)])
def test_japanese_and_chinese_are_read_as_well(text, kind):
    assert (urgent.find(text) or {}).get("kind") == kind


def test_sample_data_is_judged_as_labelled():
    for line in (SAMPLES / "tickets.txt").read_text(encoding="utf-8").splitlines():
        if not line.startswith("#"):
            field = line.split("|")
            assert bool(urgent.find(field[7])) == (field[3] in urgent.KINDS), field[7]


@pytest.mark.parametrize("which,least", [("a", 45), ("own", 160)])
def test_the_measured_messages_stay_right(which, least):
    """The messages of scripts/quality.py, with the rules alone. A change of the rules must not lose what they could do."""
    rows = [json.loads(line) for line in (Path(__file__).parent / "material" / f"messages_{which}.jsonl").read_text(encoding="utf-8").splitlines()]
    assert sum(r["kind"] != "none" and urgent.find(r["text"]) is not None for r in rows) >= least
    assert [r["text"] for r in rows if r["kind"] == "none" and urgent.find(r["text"])] == []


def test_every_card_is_complete_in_three_languages():
    for kind, card in urgent.CARDS.items():
        assert card["contact"]["name"] and card["contact"]["phone"] and all(x["name"] and x["url"].startswith("https://") for x in card["sources"]) and card["sources"], kind
        for part in ("steps", "tell", "after"):
            assert set(card[part]) == {"ja", "zh", "en"} and len({len(v) for v in card[part].values()}) == 1, (kind, part)


def test_an_emergency_never_reaches_a_model(core, desk, model):
    """Not the local one and not an external one: the text is not even read by AI."""
    ready(core, model())
    out, by, text = run(consult(core, desk, PHONE, person(desk, "employee")))
    assert [e["type"] for e in out] == ["start", "urgent"] and by["urgent"]["by"] == "rule" and by["urgent"]["card"]["contact"]["phone"]
    assert not core.store.audit_rows() and text == ""
    ticket = desk.ticket(by["urgent"]["id"])
    assert ticket["status"] == "new" and ticket["urgent"] == "lost" and desk.pulse()["urgent"][0]["id"] == ticket["id"]
    assert run(reply(core, desk, ticket["id"]))[1]["no_ai"]["code"] == "urgent_no_ai"
    desk.update(ticket["id"], status="answered", answer="Phone locked.")
    with pytest.raises(AIError) as e:
        drafts.make(core, desk, [ticket["id"]])
    assert e.value.code == "manual_no_answer" and not core.store.audit_rows()


def test_the_model_can_raise_an_alarm_that_the_rules_missed(core, desk, model):
    ready(core, model())
    text = "The chair was still warm and my files were open when I came back from lunch"
    assert urgent.find(text) is None
    _, by, answer = run(consult(core, desk, text, None))
    assert by["urgent"]["by"] == "ai" and by["urgent"]["kind"] == "intrusion" and not answer


def test_only_a_person_can_call_an_alarm_off(core, desk):
    _, by, _ = run(consult(core, desk, PHONE, None))
    tid = by["urgent"]["id"]
    desk.set_calm(tid, None)
    out, by, _ = run(consult(core, desk, "", None, ticket_id=tid, calm=True))
    assert "urgent" not in by and desk.ticket(tid)["urgent"] == "" and any(e["what"] == "calm" for e in desk.ticket(tid)["events"])
    with pytest.raises(AIError):        # nobody can switch it off once the staff has it
        desk.set_calm(tid, None)


def test_company_words_and_edited_cards(desk):
    card = desk.cards()["outage"]
    desk.save_card("outage", {**card, "words": ["Orderbook"], "contact": {"name": "Support firm", "phone": "ext. 777", "night": ""}})
    assert desk.find_urgent("orderbook will not open")["kind"] == "outage"
    assert desk.cards()["outage"]["contact"]["phone"] == "ext. 777" and desk.cards()["outage"]["sources"] and desk.cards()["lost"]["contact"]["phone"] == "ext. 210"


# ---------------------------------------------------------------- answers
def test_answer_comes_from_the_manual(core, desk, model):
    ready(core, model())
    out, by, text = run(consult(core, desk, "I can't connect to the VPN from home", person(desk, "employee")))
    kinds = [e["type"] for e in out]
    assert kinds.index("nearest") < kinds.index("triage") < kinds.index("sources") < kinds.index("checked")
    assert by["nearest"]["title"] == "The VPN will not connect" and by["checked"]["ok"] and "[1]" in text
    assert desk.ticket(by["start"]["id"])["manual_title"] == "The VPN will not connect"


def test_unknown_question_is_not_guessed(core, desk, model):
    ready(core, model())
    _, by, text = run(consult(core, desk, "When is the staff summer outing?", None))
    assert "not_found" in by and not text and desk.ticket(by["start"]["id"])["manual_id"] is None


def test_a_question_in_other_words_still_reaches_the_right_manual(core, desk, model):
    """Too few of its words are in the manuals for a search by words alone, so the model on this PC is asked for others and reads weaker finds as well."""
    text = "家からVPNにつながりません"
    assert desk.search(text.replace("VPN", "")) == []
    ready(core, model())
    _, by, _ = run(consult(core, desk, text, None, lang="ja"))
    assert by["sources"]["sources"][0]["doc"] == "The VPN will not connect" and by["triage"]["category"] == "network"


def test_the_model_reads_the_steps_and_not_only_the_symptoms(desk):
    hits = desk.search("I cannot open the intranet or shared folders at home")
    assert hits[0]["heading"] == "When to use this"
    read = desk.material(hits)
    assert read[0]["doc"] == "The VPN will not connect" and "\nSteps:\n" in read[0]["text"] and "hotspot" in read[0]["text"]
    long = desk.add_manual("A very long manual", "## Overview\n" + "This describes the manual. " * 40 + "\n## Steps\n1. Press the approval stamp.\n## Appendix\n" + "More about the appendix. " * 40)
    read = desk.material(desk.search("approval stamp of the very long manual"))
    assert read[0]["manual_id"] == long["id"] and len("".join(p["text"] for p in read)) < 1600 and any("Press the approval stamp" in p["text"] for p in read)


def test_a_manual_learns_the_words_of_the_people(desk):
    m = desk.add_manual("Microphone in Teams", "## Steps\n1. Open \"Device settings\".")
    odd = "they reckon I sound like a goldfish"
    assert not any(h["manual_id"] == m["id"] for h in desk.search(odd))
    t = desk.create(odd, None, "mail")
    desk.update(t["id"], status="self", manual_id=m["id"])
    assert desk.search(odd)[0]["manual_id"] == m["id"] and odd not in desk.search(odd)[0]["text"]
    assert not any(h["manual_id"] == m["id"] for h in desk.search(odd, learned=False))


def test_without_ai_the_manual_itself_is_shown(core, desk):
    _, by, _ = run(consult(core, desk, "I have forgotten my password", None))
    assert by["triage"] == {"type": "triage", "category": "account", "by": "rule"}
    assert by["no_ai"]["code"] == "no_model" and "Reset password" in "".join(s["text"] for s in by["sources"]["sources"])


@pytest.mark.parametrize("text,category", [
    ("The VPN won't connect from home", "network"), ("I can't sign in", "account"), ("The printer is out of paper", "device"), ("How do I freeze a row in Excel?", "software"),
    ("I want to change my email signature", "mail"), ("I need a parking space for a visitor", "other"), ("家からVPNにつながりません", "network"), ("密码忘了", "account")])
def test_category_by_rules(text, category):
    assert triage.by_rules(text) == category


def test_personal_data_stays_inside(core, desk, api, model):
    """Splitting by sensitivity is on: an inquiry with a name and a number is only read by the local model."""
    ready(core, model())
    keys.save("compatible", "test-key-12345")
    core.settings.update({"engine": "auto", "provider": "compatible", "provider_url": api.url + "/v1", "provider_model": "fake-1", "external_max": "internal", "confirm_external": False})
    _, by, _ = run(consult(core, desk, "This is Daniel Marsh, please ring me back on 07700 900123. I have forgotten my password", None))
    assert by["route"]["destination"] == "local" and "900123" not in api.sent and "Marsh" not in api.sent
    _, by, _ = run(consult(core, desk, "I have forgotten my password", None))
    assert by["route"]["destination"] == "external"
    rows = {r["feature"]: r["destination"] for r in core.store.audit_rows()}
    assert rows["triage"] == "local"        # sorting never goes outside
    tid = by["start"]["id"]
    desk.update(tid, status="new")
    desk.update(tid, status="answered", answer="Change it on the reset screen.")
    drafts.make(core, desk, [tid])
    assert {r["feature"]: r["destination"] for r in core.store.audit_rows()}["manual_draft"] == "local"


# ---------------------------------------------------------------- answer -> manual -> answer
def test_one_answer_makes_the_next_inquiry_unnecessary(core, desk, model):
    ready(core, model())
    asker, staff = person(desk, "employee"), person(desk, "staff")
    _, by, _ = run(consult(core, desk, VOICE, asker))
    tid = by["start"]["id"]
    assert by.get("nearest", {}).get("title") != "Nobody can hear your microphone"
    desk.update(tid, asker, status="new")
    desk.update(tid, staff, status="answered", staff=staff, answer='Open "Device settings" in Teams. Set the microphone to your headset.')
    m = drafts.make(core, desk, [tid])
    assert m["state"] == "draft" and m["info"]["ai"] and not m["info"]["doubtful"]
    assert all(h["manual_id"] != m["id"] for h in desk.search(VOICE))        # drafts are not used
    done = desk.publish(m["id"], m["version"], m["title"], m["body"])
    assert done["state"] == "public" and done["trial"] == {"asked": 1, "found": 1} and desk.ticket(tid)["manual_id"] == m["id"]
    _, by, text = run(consult(core, desk, "On Teams calls nobody hears my microphone", asker))
    assert by["sources"]["sources"][0]["manual_id"] == m["id"] and by["checked"]["ok"] and text


def test_added_content_is_pointed_out(core, desk, model, monkeypatch):
    monkeypatch.setenv("FAKE_LLAMA", "wrong")
    ready(core, model())
    t = next(t for t in desk.tickets("answered") if "online meetings" in t["text"])
    info = drafts.make(core, desk, [t["id"]])["info"]
    assert info["doubtful"] == ["Pay the administrator £39.80."] and info["unknown_numbers"] == [{"number": "39.80"}]


def test_names_never_get_into_a_manual(core, desk, model):
    ready(core, model())
    t = desk.create("Tom Baker here, my number is 07700 900123. Nobody can hear me in meetings", None, "mail")
    desk.update(t["id"], status="new")
    desk.update(t["id"], status="answered", answer="Dear Tom Baker, set the microphone to your headset.")
    m = drafts.make(core, desk, [t["id"]])
    everything = json.dumps(m, ensure_ascii=False)
    assert "Baker" not in everything and "900123" not in everything and m["info"]["masked"] >= 3


def test_a_password_in_a_question_stays_inside_and_out_of_the_manuals(core, desk, model):
    """People do write such things. One of the sample questions has a password in it."""
    ready(core, model())
    t = next(t for t in desk.tickets("answered") if "Forklift-77" in t["text"])
    assert sensitivity.classify(t["text"])["level"] == "confidential"
    m = drafts.make(core, desk, [t["id"]])
    assert "Forklift-77" not in json.dumps(m) and m["info"]["masked"] == 1


@pytest.mark.parametrize("text,lang", [("The printer eats paper", "en"), ("印刷すると紙が詰まります", "ja"), ("打印机一直卡纸", "zh")])
def test_the_draft_of_a_reply_is_in_the_language_of_the_question(core, desk, monkeypatch, text, lang):
    asked = []
    monkeypatch.setattr("ai_core.answer.stream", lambda *a, **k: asked.append(k["lang"]) or iter(()))
    list(reply(core, desk, desk.create(text, None, "device")["id"]))
    assert asked == [lang]


def test_draft_without_ai(core, desk):
    t = next(t for t in desk.tickets("answered") if "online meetings" in t["text"])
    m = drafts.make(core, desk, [t["id"]])
    assert not m["info"]["ai"] and m["info"]["reason"]["code"] == "no_model" and '1. In Teams open "Device settings"' in m["body"] and m["body"].startswith("## When to use this\n")


def test_adding_to_a_similar_manual(desk):
    target = next(m for m in desk.manuals() if m["title"] == "The VPN will not connect")
    draft = desk.add_manual("VPN drops after 5 minutes", "## Steps\n1. Switch off power saving.", "draft")
    done = desk.publish(draft["id"], draft["version"], draft["title"], draft["body"], target["id"])
    assert done["id"] == target["id"] and "## VPN drops after 5 minutes" in done["body"] and len(done["revisions"]) == 1
    assert all(m["id"] != draft["id"] for m in desk.manuals())
    assert desk.search("VPN drops after 5 minutes")[0]["heading"] == "VPN drops after 5 minutes"
    assert "## VPN drops after 5 minutes" not in desk.restore(done["id"], done["revisions"][0]["id"])["body"]


# ---------------------------------------------------------------- the desk
def test_states_and_versions(desk):
    t = desk.create("I need help", None, "other")
    with pytest.raises(AIError) as e:
        desk.update(t["id"], status="closed")
    assert e.value.code == "ticket_state"
    t = desk.update(t["id"], status="new")
    with pytest.raises(AIError) as e:
        desk.update(t["id"], status="answered")
    assert e.value.code == "answer_empty"
    desk.update(t["id"], version=t["version"], status="doing")
    with pytest.raises(AIError) as e:       # a second window still has the old version
        desk.update(t["id"], version=t["version"], category="mail")
    assert e.value.code == "ticket_changed" and desk.ticket(t["id"])["category"] == "other"


def test_csv_cannot_run_formulas(desk):
    desk.create("=HYPERLINK(\"http://example.com\")", None, "other")
    text = desk.csv(["Number"])
    rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))
    assert text.startswith("\ufeff") and rows[1][8].startswith("'=") and len(rows) == len(desk.tickets("all")) + 1


def test_repeated_questions_and_load(desk):
    r = insight.report(desk, 10)
    assert r["repeated"][0]["count"] >= 6 and "microphone" in r["repeated"][0]["question"]
    assert r["repeated"][0]["minutes"] == r["repeated"][0]["count"] * 10
    assert r["staff"][0]["name"] == "Liam Doyle" and r["staff"][0]["share"] >= 60 and abs(sum(s["share"] for s in r["staff"]) - 100) <= 1
    first, last = r["weeks"][:4], r["weeks"][-4:]
    rate = [sum(w["self"] for w in ws) / sum(w["self"] + w["staff"] for w in ws) for ws in (first, last)]
    assert rate[0] < 0.4 < 0.55 < rate[1]


def test_unfinished_inquiries_are_not_counted_as_solved(desk):
    before = insight.report(desk, 10)["weeks"][-1]
    desk.create("It does not print", None, "device")
    assert insight.report(desk, 10)["weeks"][-1] == before


def test_removing_the_sample_keeps_own_data(desk):
    own = desk.create("My own question", None, "other")
    mine = desk.add_manual("My own manual", "## Steps\n1. Press it.")
    desk.remove_samples()
    assert [t["id"] for t in desk.tickets("all")] == [own["id"]] and [m["id"] for m in desk.manuals()] == [mine["id"]]
    assert {p["role"] for p in desk.people()} == {"staff", "employee"} and not Desk().has_samples()
    desk.load_samples()
    assert len(desk.manuals()) == 9 and desk.ticket(own["id"])


def test_reset_for_the_next_demonstration(desk):
    desk.create("My own question", None, "other")
    desk.add_manual("My own manual", "## Steps\n1. Press it.")
    desk.save_card("lost", {**desk.cards()["lost"], "contact": {"name": "Reception", "phone": "ext. 1", "night": ""}})
    desk.reset()
    fresh = {"tickets": len(desk.tickets("all")), "manuals": len(desk.manuals()), "people": len(desk.people())}
    assert fresh == {"tickets": 70, "manuals": 8, "people": 13} and desk.tickets("all")[-1]["id"] == 1
    assert desk.cards()["lost"]["contact"]["phone"] == "ext. 1"


def test_manual_files_are_read():
    assert parse_manual("# Title\n\n## Steps\n1. Press") == ("Title", "## Steps\n1. Press")


# ---------------------------------------------------------------- HTTP
def test_http_flow(http):
    people = http.get("/api/people").json()
    asker = next(p["id"] for p in people if p["role"] == "employee")
    staff = next(p["id"] for p in people if p["role"] == "staff")
    events = [json.loads(x) for x in http.post("/api/consult", json={"text": "I have forgotten my password", "asker": asker}).text.splitlines()]
    tid = events[0]["id"]
    assert http.post(f"/api/tickets/{tid}/solved", json={"solved": True}).json()["minutes"] == 10
    month = time.strftime("%Y-%m")
    assert http.get(f"/core/savings?month={month}").json()["minutes"] == 10
    sent = http.post(f"/api/tickets/{tid}/send", json={"note": "The reset screen does not appear"}).json()
    assert sent["status"] == "new" and http.get(f"/core/savings?month={month}").json()["minutes"] == 0       # not solved after all
    full = http.get(f"/api/tickets/{tid}").json()
    assert any(e["what"] == "not_solved" for e in full["events"]) and full["near"] and full["manual_id"] is None
    assert next(m for m in http.get("/api/manuals").json() if m["id"] == full["tried_id"])["failed"] == 1
    r = http.put(f"/api/tickets/{tid}", json={"version": full["version"], "who": staff, "staff": staff, "status": "answered", "answer": "Please open it in Edge.", "from_draft": True})
    assert r.json()["status"] == "answered" and http.get(f"/core/savings?month={month}").json()["minutes"] == 5
    assert http.put(f"/api/tickets/{tid}", json={"version": full["version"], "category": "mail"}).status_code == 409
    m = http.post("/api/manuals/draft", json={"tickets": [tid]}).json()
    assert http.post(f"/api/manuals/{m['id']}/publish", json={"title": m["title"], "body": m["body"], "version": m["version"]}).json()["state"] == "public"
    with zipfile.ZipFile(io.BytesIO(http.get("/api/manuals.zip").content)) as z:
        assert len(z.namelist()) == 9 and all(n.endswith(".md") for n in z.namelist())
    table = http.get("/api/tickets.csv")
    assert table.headers["content-type"].startswith("text/csv") and table.text.lstrip("\ufeff").startswith("Number,Received,From,") and http.get("/api/tickets.csv?lang=ja").text.lstrip("\ufeff").startswith("番号,受付日時,")
    assert http.get("/api/tickets/99999").status_code == 404 and http.post("/api/consult", json={"text": "  "}).status_code == 400


def test_upload_and_foreign_pages(http):
    r = http.post("/api/manuals/file", files={"file": ("Borrowing equipment.txt", "Write your name in the book at reception – it’s on the counter.\nSay when you bring it back.".encode("cp1252"))})
    assert r.json()["title"] == "Borrowing equipment" and "it’s on the counter" in r.json()["body"]
    assert http.post("/api/manuals/file", files={"file": ("x.exe", b"MZ")}).json()["error"]["code"] == "doc_type"
    assert http.get("/api/tickets", headers={"Origin": "http://evil.example"}).status_code == 403
    assert http.get("/api/tickets", headers={"Host": "evil.example"}).status_code == 403


def test_mcp_gives_out_manuals_but_no_inquiries(http, home):
    def call(name, args):
        r = http.post("/mcp/", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}},
                      headers={"Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-06-18"})
        return r.text
    assert "hotspot" in call("search_manuals", {"query": "VPN will not connect"})
    status = call("helpdesk_status", {})
    assert "emergencies" in status and "Hartley" not in status and "calendar" not in status
    assert "lost" in call("create_ticket", {"text": PHONE})
    assert http.get("/api/pulse").json()["urgent"][0]["urgent"] == "lost"
    assert "helpdesk" in json.loads((home / "mcp-apps.json").read_text(encoding="utf-8"))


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
    texts, used = bundles()["ja"], set()
    for path in (ROOT / "apps/02-helpdesk/helpdesk/static").glob("*"):
        if path.suffix not in (".js", ".html"):
            continue
        code = re.sub(r"(?m)//.*$|/\*.*?\*/", "", path.read_text(encoding="utf-8"))
        assert not re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", code), path
        prefixes = {k.split(".")[0] for k in texts}
        used |= {k for k in re.findall(r"""["'`]([a-z]+\.\w+)["'`]""", code) if k.split(".")[0] in prefixes}
    used |= {f"{group}.{name}" for group, names in {"kind": [*urgent.KINDS, *(f"{k}_title" for k in urgent.KINDS)], "cat": [*triage.CATEGORIES, "security"],
             "state": ["asked", "self", "new", "doing", "answered", "closed"], "event": ["created", "self", "asked", "new", "doing", "answered", "closed", "staff", "category", "urgent", "calm", "called", "not_solved", "manual"],
             "savings": ["minutes_selfsolve", "minutes_reply", "minutes_manual_draft"], "feature": ["triage", "consult", "reply", "manual_draft", "selfsolve", "mcp_ticket"]}.items() for name in names}
    assert not used - texts.keys()


def test_every_error_code_has_a_text():
    texts = bundles()["ja"]
    for path in (ROOT / "apps/02-helpdesk/helpdesk").glob("*.py"):
        for code in re.findall(r'(?:AIError\(|"code": )"(\w+)"', path.read_text(encoding="utf-8")):
            assert f"error.{code}" in texts, (path.name, code)
