import csv
import io
import json
import re
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ai_core import i18n, keys
from ai_core.core import Core
from ai_core.errors import AIError
from helpdesk import drafts, insight, triage, urgent
from helpdesk.app import LOCALES, create_app
from helpdesk.consult import consult, reply
from helpdesk.desk import SAMPLES, Desk, parse_manual

ROOT = Path(__file__).resolve().parents[3]
VOICE = "オンライン会議で、自分の声が相手に届きません"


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
@pytest.mark.parametrize("text,kind", [
    ("会社のスマホを、電車に置き忘れました", "lost"), ("鞄ごと盗まれました。中にノートPCがあります", "lost"), ("社員証が見当たらないです", "lost"),
    ("怪しいメールの添付を開いてしまいました", "phishing"), ("宅配業者を名乗るSMSのリンクを押してしまった", "phishing"),
    ("警告の画面が出て、音が鳴っています。電話するように書いてあります", "malware"), ("マウスが勝手に動いています", "malware"),
    ("間違えて、別のお客様に見積書を送ってしまいました", "leak"), ("名簿を全社員に公開してしまいました", "leak"),
    ("身に覚えのない承認の通知が、スマホに来ました", "intrusion"), ("フロアの全員がネットにつながりません", "outage"),
    ("我的手机丢了", "lost"), ("I lost my company laptop", "lost"), ("I clicked a suspicious link", "phishing"), ("Everyone in the office is offline", "outage")])
def test_emergencies_are_found_by_rules(text, kind):
    assert urgent.find(text)["kind"] == kind


@pytest.mark.parametrize("text", [
    "スマホの機種変更をしたいです", "紛失届の用紙はどこですか", "怪しいメールの見分け方の研修はいつですか", "なくしたと思った社員証が見つかりました", "USBメモリを貸してください",
    "パスワードを忘れました", "VPNにつながりません", "ウイルス対策ソフトの更新はどうやりますか", "全員に配るマウスを注文したい", "大きなファイルを社外に送りたい"])
def test_ordinary_questions_raise_no_alarm(text):
    assert urgent.find(text) is None


def test_sample_data_is_judged_as_labelled():
    for line in (SAMPLES / "tickets.txt").read_text(encoding="utf-8").splitlines():
        if not line.startswith("#"):
            field = line.split("|")
            assert bool(urgent.find(field[7])) == (field[3] in urgent.KINDS), field[7]


def test_every_card_is_complete_in_three_languages():
    for kind, card in urgent.CARDS.items():
        assert card["contact"]["name"] and card["contact"]["phone"], kind
        for part in ("steps", "tell"):
            assert set(card[part]) == {"ja", "zh", "en"} and len({len(v) for v in card[part].values()}) == 1, (kind, part)


def test_an_emergency_never_reaches_a_model(core, desk, model):
    """Not the local one and not an external one: the text is not even read by AI."""
    ready(core, model())
    out, by, text = run(consult(core, desk, "会社のスマホを、電車に置き忘れました", person(desk, "employee")))
    assert [e["type"] for e in out] == ["start", "urgent"] and by["urgent"]["by"] == "rule" and by["urgent"]["card"]["contact"]["phone"]
    assert not core.store.audit_rows() and text == ""
    ticket = desk.ticket(by["urgent"]["id"])
    assert ticket["status"] == "new" and ticket["urgent"] == "lost" and desk.pulse()["urgent"][0]["id"] == ticket["id"]
    assert run(reply(core, desk, ticket["id"]))[1]["no_ai"]["code"] == "urgent_no_ai"
    desk.update(ticket["id"], status="answered", answer="端末を止めました。")
    with pytest.raises(AIError) as e:
        drafts.make(core, desk, [ticket["id"]])
    assert e.value.code == "manual_no_answer" and not core.store.audit_rows()


def test_the_model_can_raise_an_alarm_that_the_rules_missed(core, desk, model):
    ready(core, model())
    text = "席を外した間に、だれかが操作していたようです"
    assert urgent.find(text) is None
    _, by, answer = run(consult(core, desk, text, None))
    assert by["urgent"]["by"] == "ai" and by["urgent"]["kind"] == "intrusion" and not answer


def test_only_a_person_can_call_an_alarm_off(core, desk):
    _, by, _ = run(consult(core, desk, "会社のスマホを、電車に置き忘れました", None))
    tid = by["urgent"]["id"]
    desk.set_calm(tid, None)
    out, by, _ = run(consult(core, desk, "", None, ticket_id=tid, calm=True))
    assert "urgent" not in by and desk.ticket(tid)["urgent"] == "" and any(e["what"] == "calm" for e in desk.ticket(tid)["events"])
    with pytest.raises(AIError):        # nobody can switch it off once the staff has it
        desk.set_calm(tid, None)


def test_company_words_and_edited_cards(desk):
    card = desk.cards()["outage"]
    desk.save_card("outage", {**card, "words": ["受注システム"], "contact": {"name": "保守会社", "phone": "内線 777", "night": ""}})
    assert desk.find_urgent("受注システムが開きません")["kind"] == "outage"
    assert desk.cards()["outage"]["contact"]["phone"] == "内線 777" and desk.cards()["lost"]["contact"]["phone"] == "内線 555"


# ---------------------------------------------------------------- answers
def test_answer_comes_from_the_manual(core, desk, model):
    ready(core, model())
    out, by, text = run(consult(core, desk, "家からVPNにつながりません", person(desk, "employee")))
    kinds = [e["type"] for e in out]
    assert kinds.index("nearest") < kinds.index("triage") < kinds.index("sources") < kinds.index("checked")
    assert by["nearest"]["title"] == "VPNにつながらない" and by["checked"]["ok"] and "[1]" in text
    assert desk.ticket(by["start"]["id"])["manual_title"] == "VPNにつながらない"


def test_unknown_question_is_not_guessed(core, desk, model):
    ready(core, model())
    _, by, text = run(consult(core, desk, "忘年会はいつですか", None))
    assert "not_found" in by and not text and desk.ticket(by["start"]["id"])["manual_id"] is None


def test_the_model_reads_the_steps_and_not_only_the_symptoms(desk):
    hits = desk.search("在宅勤務で、社内システムが開けません")
    assert hits[0]["heading"] == "こんなとき"
    read = desk.material(hits)
    assert read[0]["doc"] == "VPNにつながらない" and "【手順】" in read[0]["text"] and "テザリング" in read[0]["text"]
    long = desk.add_manual("長い手順書", "## 概要\n" + "この手順書の説明です。" * 90 + "\n## 手順\n1. 承認印を押します。\n## 付録\n" + "付録の説明です。" * 90)
    read = desk.material(desk.search("長い手順書の承認印"))
    assert read[0]["manual_id"] == long["id"] and len("".join(p["text"] for p in read)) < 1400 and any("承認印を押します" in p["text"] for p in read)


def test_a_manual_learns_the_words_of_the_people(desk):
    m = desk.add_manual("Teamsのマイク設定", "## 手順\n1. デバイスの設定を開きます。")
    odd = "むこうに聞こえていないようです"
    assert not any(h["manual_id"] == m["id"] for h in desk.search(odd))
    t = desk.create(odd, None, "mail")
    desk.update(t["id"], status="self", manual_id=m["id"])
    assert desk.search(odd)[0]["manual_id"] == m["id"] and odd not in desk.search(odd)[0]["text"]
    assert not any(h["manual_id"] == m["id"] for h in desk.search(odd, learned=False))


def test_without_ai_the_manual_itself_is_shown(core, desk):
    _, by, _ = run(consult(core, desk, "パスワードを忘れました", None))
    assert by["triage"] == {"type": "triage", "category": "account", "by": "rule"}
    assert by["no_ai"]["code"] == "no_model" and "パスワードのリセット" in "".join(s["text"] for s in by["sources"]["sources"])


@pytest.mark.parametrize("text,category", [
    ("家からVPNにつながりません", "network"), ("サインインできません", "account"), ("複合機で紙が詰まりました", "device"), ("Excelの使い方", "software"),
    ("メールの署名を変えたい", "mail"), ("駐車場を予約したい", "other"), ("密码忘了", "account"), ("the printer is out of paper", "device")])
def test_category_by_rules(text, category):
    assert triage.by_rules(text) == category


def test_personal_data_stays_inside(core, desk, api, model):
    """Splitting by sensitivity is on: an inquiry with a name and a number is only read by the local model."""
    ready(core, model())
    keys.save("compatible", "test-key-12345")
    core.settings.update({"engine": "auto", "provider": "compatible", "provider_url": api.url + "/v1", "provider_model": "fake-1", "external_max": "internal", "confirm_external": False})
    _, by, _ = run(consult(core, desk, "田中太郎です。090-1234-5678に折り返してください。パスワードを忘れました", None))
    assert by["route"]["destination"] == "local" and "090-1234" not in api.sent and "田中" not in api.sent
    _, by, _ = run(consult(core, desk, "パスワードを忘れました", None))
    assert by["route"]["destination"] == "external"
    rows = {r["feature"]: r["destination"] for r in core.store.audit_rows()}
    assert rows["triage"] == "local"        # sorting never goes outside
    tid = by["start"]["id"]
    desk.update(tid, status="new")
    desk.update(tid, status="answered", answer="リセットの画面から変えてください。")
    drafts.make(core, desk, [tid])
    assert {r["feature"]: r["destination"] for r in core.store.audit_rows()}["manual_draft"] == "local"


# ---------------------------------------------------------------- answer -> manual -> answer
def test_one_answer_makes_the_next_inquiry_unnecessary(core, desk, model):
    ready(core, model())
    asker, staff = person(desk, "employee"), person(desk, "staff")
    _, by, _ = run(consult(core, desk, VOICE, asker))
    tid = by["start"]["id"]
    assert "not_found" in by or by["nearest"]["title"] != "会議で声が届かない"
    desk.update(tid, asker, status="new")
    desk.update(tid, staff, status="answered", staff=staff, answer="Teamsの「デバイスの設定」を開きます。マイクをヘッドセットに変えます。")
    m = drafts.make(core, desk, [tid])
    assert m["state"] == "draft" and m["info"]["ai"] and not m["info"]["doubtful"]
    assert all(h["manual_id"] != m["id"] for h in desk.search(VOICE))        # drafts are not used
    done = desk.publish(m["id"], m["version"], m["title"], m["body"])
    assert done["state"] == "public" and done["trial"] == {"asked": 1, "found": 1} and desk.ticket(tid)["manual_id"] == m["id"]
    _, by, text = run(consult(core, desk, "Web会議で、こちらの声が届かないようです", asker))
    assert by["sources"]["sources"][0]["manual_id"] == m["id"] and by["checked"]["ok"] and text


def test_added_content_is_pointed_out(core, desk, model, monkeypatch):
    monkeypatch.setenv("FAKE_LLAMA", "wrong")
    ready(core, model())
    t = next(t for t in desk.tickets("answered") if "Web会議" in t["text"])
    info = drafts.make(core, desk, [t["id"]])["info"]
    assert info["doubtful"] == ["管理者に3,980円を払います。"] and info["unknown_numbers"] == [{"number": "3,980"}]


def test_names_never_get_into_a_manual(core, desk, model):
    ready(core, model())
    t = desk.create("営業部の山田太郎です。電話は090-1234-5678です。会議で声が届きません", None, "mail")
    desk.update(t["id"], status="new")
    desk.update(t["id"], status="answered", answer="山田太郎さんのマイクをヘッドセットに変えます。")
    m = drafts.make(core, desk, [t["id"]])
    everything = json.dumps(m, ensure_ascii=False)
    assert "山田" not in everything and "090-1234" not in everything and m["info"]["masked"] >= 3


def test_draft_without_ai(core, desk):
    t = next(t for t in desk.tickets("answered") if "Web会議" in t["text"])
    m = drafts.make(core, desk, [t["id"]])
    assert not m["info"]["ai"] and m["info"]["reason"]["code"] == "no_model" and "1. Teamsの「デバイスの設定」で" in m["body"]


def test_adding_to_a_similar_manual(desk):
    target = next(m for m in desk.manuals() if m["title"] == "VPNにつながらない")
    draft = desk.add_manual("VPNが5分で切れる", "## 手順\n1. 省電力の設定を切ります。", "draft")
    done = desk.publish(draft["id"], draft["version"], draft["title"], draft["body"], target["id"])
    assert done["id"] == target["id"] and "## VPNが5分で切れる" in done["body"] and len(done["revisions"]) == 1
    assert all(m["id"] != draft["id"] for m in desk.manuals())
    assert desk.search("VPNが5分で切れる")[0]["heading"] == "VPNが5分で切れる"
    assert "## VPNが5分で切れる" not in desk.restore(done["id"], done["revisions"][0]["id"])["body"]


# ---------------------------------------------------------------- the desk
def test_states_and_versions(desk):
    t = desk.create("困っています", None, "other")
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
    text = desk.csv()
    rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))
    assert text.startswith("\ufeff") and rows[1][8].startswith("'=") and len(rows) == len(desk.tickets("all")) + 1


def test_repeated_questions_and_load(desk):
    r = insight.report(desk, 10)
    assert r["repeated"][0]["count"] >= 6 and "声" in r["repeated"][0]["question"] + r["repeated"][0]["tickets"][0]["text"]
    assert r["repeated"][0]["minutes"] == r["repeated"][0]["count"] * 10
    assert r["staff"][0]["name"] == "佐藤 健一" and r["staff"][0]["share"] >= 60 and abs(sum(s["share"] for s in r["staff"]) - 100) <= 1
    first, last = r["weeks"][:4], r["weeks"][-4:]
    rate = [sum(w["self"] for w in ws) / sum(w["self"] + w["staff"] for w in ws) for ws in (first, last)]
    assert rate[0] < 0.4 < 0.55 < rate[1]


def test_unfinished_inquiries_are_not_counted_as_solved(desk):
    before = insight.report(desk, 10)["weeks"][-1]
    desk.create("印刷できません", None, "device")
    assert insight.report(desk, 10)["weeks"][-1] == before


def test_removing_the_sample_keeps_own_data(desk):
    own = desk.create("自分の相談", None, "other")
    mine = desk.add_manual("自分の手順", "## 手順\n1. 押します。")
    desk.remove_samples()
    assert [t["id"] for t in desk.tickets("all")] == [own["id"]] and [m["id"] for m in desk.manuals()] == [mine["id"]]
    assert {p["role"] for p in desk.people()} == {"staff", "employee"} and not Desk().has_samples()
    desk.load_samples()
    assert len(desk.manuals()) == 9 and desk.ticket(own["id"])


def test_reset_for_the_next_demonstration(desk):
    desk.create("自分の相談", None, "other")
    desk.add_manual("自分の手順", "## 手順\n1. 押します。")
    desk.save_card("lost", {**desk.cards()["lost"], "contact": {"name": "総務", "phone": "内線 1", "night": ""}})
    desk.reset()
    fresh = {"tickets": len(desk.tickets("all")), "manuals": len(desk.manuals()), "people": len(desk.people())}
    assert fresh == {"tickets": 68, "manuals": 8, "people": 13} and desk.tickets("all")[-1]["id"] == 1
    assert desk.cards()["lost"]["contact"]["phone"] == "内線 1"


def test_manual_files_are_read():
    assert parse_manual("# 題名\n\n## 手順\n1. 押す") == ("題名", "## 手順\n1. 押す")


# ---------------------------------------------------------------- HTTP
def test_http_flow(http):
    people = http.get("/api/people").json()
    asker = next(p["id"] for p in people if p["role"] == "employee")
    staff = next(p["id"] for p in people if p["role"] == "staff")
    events = [json.loads(x) for x in http.post("/api/consult", json={"text": "パスワードを忘れました", "asker": asker}).text.splitlines()]
    tid = events[0]["id"]
    assert http.post(f"/api/tickets/{tid}/solved", json={"solved": True}).json()["minutes"] == 10
    month = time.strftime("%Y-%m")
    assert http.get(f"/core/savings?month={month}").json()["minutes"] == 10
    sent = http.post(f"/api/tickets/{tid}/send", json={"note": "リセットの画面が出ません"}).json()
    assert sent["status"] == "new" and http.get(f"/core/savings?month={month}").json()["minutes"] == 0       # not solved after all
    full = http.get(f"/api/tickets/{tid}").json()
    assert any(e["what"] == "not_solved" for e in full["events"]) and full["near"] and full["manual_id"] is None
    assert next(m for m in http.get("/api/manuals").json() if m["id"] == full["tried_id"])["failed"] == 1
    r = http.put(f"/api/tickets/{tid}", json={"version": full["version"], "who": staff, "staff": staff, "status": "answered", "answer": "Edgeで開いてください。", "from_draft": True})
    assert r.json()["status"] == "answered" and http.get(f"/core/savings?month={month}").json()["minutes"] == 5
    assert http.put(f"/api/tickets/{tid}", json={"version": full["version"], "category": "mail"}).status_code == 409
    m = http.post("/api/manuals/draft", json={"tickets": [tid]}).json()
    assert http.post(f"/api/manuals/{m['id']}/publish", json={"title": m["title"], "body": m["body"], "version": m["version"]}).json()["state"] == "public"
    with zipfile.ZipFile(io.BytesIO(http.get("/api/manuals.zip").content)) as z:
        assert len(z.namelist()) == 9 and all(n.endswith(".md") for n in z.namelist())
    assert http.get("/api/tickets.csv").headers["content-type"].startswith("text/csv")
    assert http.get("/api/tickets/99999").status_code == 404 and http.post("/api/consult", json={"text": "  "}).status_code == 400


def test_upload_and_foreign_pages(http):
    r = http.post("/api/manuals/file", files={"file": ("備品の借り方.txt", "受付で名前を書きます。\n返す日を伝えます。".encode("cp932"))})
    assert r.json()["title"] == "備品の借り方" and "返す日" in r.json()["body"]
    assert http.post("/api/manuals/file", files={"file": ("x.exe", b"MZ")}).json()["error"]["code"] == "doc_type"
    assert http.get("/api/tickets", headers={"Origin": "http://evil.example"}).status_code == 403
    assert http.get("/api/tickets", headers={"Host": "evil.example"}).status_code == 403


def test_mcp_gives_out_manuals_but_no_inquiries(http, home):
    def call(name, args):
        r = http.post("/mcp/", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}},
                      headers={"Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-06-18"})
        return r.text
    assert "テザリング" in call("search_manuals", {"query": "VPNにつながらない"})
    status = call("helpdesk_status", {})
    assert "emergencies" in status and "川口" not in status and "予定表" not in status
    assert "lost" in call("create_ticket", {"text": "会社のスマホを、電車に置き忘れました"})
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
