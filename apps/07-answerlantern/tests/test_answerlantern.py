import csv
import datetime as dt
import io
import json
import re
import shutil
import subprocess
import sys
import threading
import time
import tomllib
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient

from ai_core import i18n, registry
from ai_core.core import Core
from ai_core.errors import AIError
from ai_core.files import read_file
from answerlantern import asked, connect, draft, export, forms, judge, lifecycle, pcs, plan, reading, review, specs, topics
from answerlantern.ai import Ask, _as_written, _reply
from answerlantern.app import LOCALES, create_app
from answerlantern.desk import SAMPLES, Desk

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "scripts")]
import quality  # noqa: E402

LANGS = ("en", "ja", "zh")
DAY = dt.date(2026, 12, 14)
FENNICK, PELLBROOK = "Fennick & Pask supplier questionnaire 2026.xlsx", "Pellbrook Design supplier form.docx"


@pytest.fixture
def client(home):
    with TestClient(create_app(autostart=False), base_url="http://127.0.0.1:8771") as c:
        yield c


def company(day=DAY, pc=(), **files) -> judge.Material:
    """A company with these papers: company(Policy="…"). A name that ends with _csv is a table."""
    names = [f"{name.removesuffix('_csv')}{'.csv' if name.endswith('_csv') else '.md'}" for name in files]
    return judge.Material([reading.read(str(i), name, read_file(name, text.encode())) for i, (name, text) in enumerate(zip(names, files.values()))], day, list(pc))


def found(key: str, m: judge.Material) -> str:
    return specs.judge(key, m)["status"]


def why(key: str, m: judge.Material) -> list[str]:
    return [w[0] for w in specs.judge(key, m)["why"]]


def ask_(question: str, m: judge.Material) -> dict:
    return asked.answer(question, asked.understand(question), m, asked.Finder(m), {})


def item(fid: int, no: str, client) -> int:
    return next(x["n"] for x in client.get(f"/api/forms/{fid}").json()["items"] if x["no"] == no)


# ---------------------------------------------------------------- the self-check
def test_every_item_has_a_rule_texts_and_a_source():
    d = topics.data()
    assert len(d["items"]) == 59 and {x["id"] for x in d["items"]} == set(specs.SPECS)
    assert {x["id"] for x in d["more"]} == set(specs.MORE)
    bundle = {lang: i18n.bundle(lang, LOCALES) for lang in LANGS}
    for x in d["items"]:
        assert set(x["title"]) == set(x["ask"]) == set(x["look"]) == set(LANGS) and x["ask"]["en"].endswith("?"), x["id"]
        assert x["csf"] and all(c in d["csf"]["outcomes"] for c in x["csf"])
    for x in [*d["items"], *d["more"]]:
        assert all(f"product.{x['product']}" in bundle[lang] for lang in LANGS), x["id"]
    assert "Republished courtesy of the National Institute of Standards and Technology" in json.dumps(d["csf"]) and "10.6028/NIST.CSWP.29" in json.dumps(d["csf"])
    assert not re.search(r"cyber essentials", json.dumps([d["items"], d["more"]]), re.I)          # the name of a scheme is no name for our own list


# ---------------------------------------------------------------- reading papers
@pytest.mark.parametrize("sentence, kind", [("A new account must be approved by the IT Manager.", "rule"), ("The firewall rules were checked on 12 June 2026.", "done"), ("Updates should be installed as soon as possible.", "weak"), ("We plan to train everybody in spring.", "weak")])
def test_the_kind_of_a_sentence(sentence, kind):
    assert reading.kind_of(sentence) == kind


def test_mails_and_drafts_are_told_apart():
    m = company(Mails="From: Liam <l@a.example>\nTo: All staff\nDate: 6 May 2026\nSubject: Passwords\n\nPlease use three random words.\n\n----------------------------------------\nFrom: Tom <t@a.example>\nTo: Warehouse\nDate: 2 December 2026\nSubject: Login\n\nAt goods in we all use the same login.\n",
                Personal_Devices="# Personal Devices Policy\nStatus: draft\n\n1.1 Private phones may be used after they have been registered with IT.\n")
    assert {u.day for u in m.units if u.day} >= {dt.date(2026, 5, 6), dt.date(2026, 12, 2)}
    assert next(p for p in m.papers if p.name.startswith("Personal")).draft and why("own-devices", m) == ["draft"]
    assert "shared" in why("own-account", m)


def test_a_rule_alone_does_not_show_that_it_is_kept():
    policy = "# Updates Policy\nVersion: 1.0\nEffective from: 1 April 2026\n\n1.1 Critical updates must be installed within 14 days.\n"
    assert found("patching", company(Policy=policy)) == "partly" and "rule_only" in why("patching", company(Policy=policy))
    assert found("patching", company(Policy=policy, Updates_csv="Released,Update,Severity,Installed on all computers\n08/12/2026,Windows updates December,Critical,10/12/2026\n")) == "met"


@pytest.mark.parametrize("length, status", [(12, "met"), (6, "partly")])
def test_the_length_of_passwords(length, status):
    m = company(Policy=f"# Password Policy\nVersion: 1.0\nEffective from: 1 April 2026\n\n1.1 Passwords must have at least {length} characters.\n")
    assert found("password-length", m) == status and ("low" in why("password-length", m)) == (length < 8)


@pytest.mark.parametrize("question, sentence", [
    ("Do you make daily backups?", "There is no backup of the server."), ("Do you use MFA?", "MFA is not switched on for the mailboxes."), ("Are laptops encrypted?", "The laptops are not encrypted."), ("Do staff get security training?", "There has been no security training."),
    ("Do you have a firewall?", "There is no firewall in the branch."), ("Do you have an incident response plan?", "We have no incident plan."), ("Do you use antivirus on all computers?", "The antivirus on PC 4 was switched off."), ("Do you use antivirus on all computers?", "We have no antivirus program."),
    ("Do you have an information security policy?", "There is no written security policy."), ("Is there a password manager?", "We have no password manager."), ("Do you use DMARC?", "We do not use DMARC yet."), ("Do you review admin rights?", "The admin rights have never been reviewed.")])
def test_a_denial_is_a_no_and_never_a_proof(question, sentence):
    got = ask_(question, company(Notes=f"# Office notes\n3 December 2026\n\n{sentence}\n"))
    assert got["status"] == "no" and got["why"][0][0] == "says_no" and got["evidence"][0]["quote"] == sentence


def test_wishes_and_old_records_do_not_count_as_done():
    assert found("backup", company(Notes="# Notes\nWe should set up a daily backup of the server at some point.\n")) != "met"
    old = company(Training_csv="Name,Topic,Date\nA. Bell,Security and phishing,2025-03-02\nC. Dunn,Security and phishing,2025-03-02\n")
    assert "old" in why("training", old)


def test_devices_past_their_support_and_late_updates():
    m = company(Computers_csv="Asset no.,Type,Operating system\nPC-1,Desktop,Windows 11 Pro 25H2\nPC-2,Desktop,Windows 10 Pro 22H2\n", Updates_csv="Released,Update,Severity,Installed on all computers\n10/11/2026,Windows updates November,Critical,07/12/2026\n08/12/2026,Windows updates December,Critical,10/12/2026\n")
    expired = next(w for w in specs.judge("supported", m)["why"] if w[0] == "expired")
    assert expired[1]["count"] == 1 and "PC-2" in expired[1]["names"][0]
    late = next(w for w in specs.judge("patching", m)["why"] if w[0] == "late")
    assert late[1]["count"] == 1 and 27 in late[1].values()


@pytest.mark.parametrize("text, end", [("Windows 11 Pro 24H2", "2026-10-13"), ("Windows 11 Enterprise 24H2", "2027-10-12"), ("Windows 11 Pro", None), ("Windows 10 Pro 22H2", "2025-10-14"), ("Windows Server 2016", "2027-01-12"), ("Windows Server 2022", "2031-10-14"), ("Office supplies", None)])
def test_dates_of_support(text, end):
    got = lifecycle.end_of(text)
    assert (got.isoformat() if got else None) == end


# ---------------------------------------------------------------- questionnaires
def _book(rows: list[list], *more: tuple) -> bytes:
    b = openpyxl.Workbook()
    for r in rows:
        b.active.append(r)
    for title, rows_ in more:
        s = b.create_sheet(title)
        for r in rows_:
            s.append(r)
    out = io.BytesIO()
    b.save(out)
    return out.getvalue()


def test_questions_and_answer_cells_are_found():
    raw = _book([["Supplier form"], ["No.", "Question", "Your answer", "Comments"], [1, "Do you have a firewall?", None, None], [2, "Who is responsible for security?", None, None]], ("Read me", [["Please fill in the other sheet."]]))
    got = forms.read("form.xlsx", raw)["items"]
    assert [(x["no"], x["at"], x["answer"], x["comment"]) for x in got] == [("1", "Sheet!B3", "Sheet!C3", "Sheet!D3"), ("2", "Sheet!B4", "Sheet!C4", "Sheet!D4")]
    text = 'Ref;Control question;Response;Remarks\r\n"A;1";"Is ""MFA"" used?";;\r\nA2;How long are logs kept?;;x\r\n'
    got = forms.read("form.csv", text.encode())["items"]
    assert [(x["text"], x["answer"]) for x in got] == [('Is "MFA" used?', "R2C3"), ("How long are logs kept?", "R3C3")]
    new = forms.write("form.csv", text.encode(), {"R2C3": 'Yes; "always"'}).decode()
    assert new == text.replace('"Is ""MFA"" used?";;', '"Is ""MFA"" used?";"Yes; ""always""";') and [r[2] for r in csv.reader(io.StringIO(new), delimiter=";")] == ["Response", 'Yes; "always"', ""]
    raw = _book([["Due diligence"], ["If a question does not apply, say why."], ["Section", "Sub", "Question", "Answer", "Notes"], ["Access", "1.1", "Is MFA used?", None, None], [None, "1.2", "Are accounts reviewed?", None, None], ["Data", "2.1", "Where is data stored?", None, None]])
    assert [(x["no"], x["section"], x["answer"]) for x in forms.read("form.xlsx", raw)["items"]] == [("1.1", "Access", "Sheet!D4"), ("1.2", "Access", "Sheet!D5"), ("2.1", "Data", "Sheet!D6")]
    with pytest.raises(AIError) as e:
        forms.read("form.pdf", b"%PDF")
    assert e.value.code == "form_type"


def test_the_columns_can_be_corrected(client):
    raw = _book([["a", "b", "c"], ["Backup", "every day?", ""], ["Alarm", "is there one?", ""]])
    fid = client.post("/api/projects/1/forms", files={"file": ("odd.xlsx", raw)}).json()["id"]
    assert client.put(f"/api/forms/{fid}", json={"layout": {"Sheet": {"question": 1, "answer": 2, "comment": -1, "first": 1, "last": 2}}}).json()["questions"] == 2
    assert client.get(f"/api/forms/{fid}/layout").json()["first"][0]["answer"] == "Sheet!C2"
    assert client.put(f"/api/forms/{fid}", json={"layout": {"Sheet": {"question": 1}}}).json()["error"]["code"] == "bad_input"
    assert client.put(f"/api/forms/{fid}", json={"layout": {"Sheet": {"question": 1, "answer": 1, "comment": -1, "first": 1, "last": 2}}}).json()["error"]["code"] == "bad_input"          # an answer must never go over a question


@pytest.mark.parametrize("path", [*sorted((SAMPLES / "questionnaires").iterdir()), *sorted((HERE / "companies").glob("*/questionnaires/*"))], ids=lambda p: p.name[:20])
def test_only_the_answer_cells_of_a_file_are_changed(path):
    """Every other cell, every formula, format and other part of the file is compared with the file as it came."""
    wrote, back, other = quality.untouched(path.name, path.read_bytes())
    assert wrote == back > 0 and other == []


def test_formats_formulas_and_choices_stay_in_the_filled_workbook(client):
    raw, new = (SAMPLES / "questionnaires" / FENNICK).read_bytes(), client.get("/api/forms/2/filled").content
    a, b = openpyxl.load_workbook(io.BytesIO(raw)), openpyxl.load_workbook(io.BytesIO(new))
    assert a.sheetnames == b.sheetnames
    changed = []
    for s in a:
        t = b[s.title]
        assert [str(x.sqref) for x in s.data_validations.dataValidation] == [str(x.sqref) for x in t.data_validations.dataValidation] and s.freeze_panes == t.freeze_panes and s.merged_cells == t.merged_cells
        for row in s.iter_rows():
            for c in row:
                d = t[c.coordinate]
                assert repr((c.font, c.fill, c.border, c.alignment, c.number_format)) == repr((d.font, d.fill, d.border, d.alignment, d.number_format))
                if c.value != d.value:
                    changed.append(f"{s.title}!{c.coordinate}")
    assert changed and all(x.split("!")[1][0] in "DE" for x in changed)
    assert b["Technology"]["F6"].value == '=IF(D6="Yes",C6*2,IF(D6="Partially",C6,0))' and b["Technology"]["D6"].value == "Partially"
    assert "Source: Cloud Services" in b["Technology"]["E6"].value and b["Technology"]["D7"].value is None          # 3.2 is still open


# ---------------------------------------------------------------- understanding a question
@pytest.mark.parametrize("question, topic", [("Do you use MFA for remote access?", "mfa"), ("Is multi-factor authentication switched on for your cloud services?", "mfa"), ("How are old hard disks disposed of?", "disposal"), ("When did you last test whether a backup can be restored?", "restore-test"),
                                             ("Will you inform us if our data is affected by an incident?", "tell-customers"), ("Is your company certified according to ISO 27001?", "certificate"), ("Do visitors sign in at reception?", "visitors"), ("What colour is your logo?", "")])
def test_what_a_question_is_about(question, topic):
    assert asked.understand(question)["topic"] == topic


def test_ordinary_questions_are_understood():
    """Short questions as they stand in many questionnaires, each with the topic it belongs to."""
    rows = list(csv.DictReader((HERE / "questions.csv").open(encoding="utf-8", newline="")))
    assert len(rows) == 87 and not [r for r in rows if asked.understand(r["question"])["topic"] != r["topic"]]


def test_evidence_found_needs_two_signs():
    """A rule for the topic, and a search that knows no topic, have to lead to the same paper, and a record has to be there."""
    rule = "# Backup Procedure\nVersion: 1.0\n\n1.1 The server is backed up every night.\n"
    record = "Date,Backup of,Result\n2026-12-12,Server,successful\n2026-12-13,Server,successful\n"
    question = "Are backups of the server made every day?"
    alone, both = ask_(question, company(Procedure=rule)), ask_(question, company(Procedure=rule, Backup_report_csv=record))
    assert alone["status"] == "partly" and both["status"] == "met"
    d = draft.make({"text": question, "choices": ["Yes", "Partially", "No"]}, asked.understand("Are visitors accompanied?"), {**alone, "why": [["one_sign", {}]]}, company(Procedure=rule))
    assert (d["group"], d["state"], d["choice"]) == ("look", "", "") and d["text"]          # it may well be a yes: a person says so


@pytest.mark.parametrize("rules, why, verdict, status", [
    ("met", [], "yes", "met"), ("met", [], "partly", "met"), ("met", [], "no", "partly"), ("none", [], "yes", "met"), ("none", [], "partly", "partly"), ("none", [], "no", "no"), ("none", [], "nothing", "none"),
    ("partly", [["one_sign", {}]], "yes", "met"), ("partly", [["one_sign", {}]], "nothing", "none"), ("partly", [["count", {"ok": 3, "of": 4, "names": ["PC-2"]}]], "yes", "partly"), ("partly", [["old", {"day": "2025-01-01", "days": 712}]], "nothing", "partly")])
def test_rules_and_model_together(rules, why, verdict, status):
    """The "yes" of the model counts only where the rules have no objection. An objection of the rules always stays."""
    m = company(Policy="# Policy\n\n1.1 The doors are locked in the evening by the last one who leaves.\n")
    u = m.units[0]
    found = {"status": rules, "why": why, "need": {}, "facts": {}, "near": [], "others": [], "evidence": []}
    got = asked.with_model(found, {"answer": verdict, "missing": [], "quotes": [{"doc_id": u.doc, "label": u.label, "name": u.name, "text": "The doors are locked in the evening"}]}, m)
    assert got["status"] == status and ([w[0] for w in why if w[0] not in judge.SOFT] == [w[0] for w in got["why"]] or status in ("no", "partly"))
    assert not got["evidence"] if status == "none" else got["evidence"][0]["ai"] and got["evidence"][0]["name"] == "Policy.md"


def test_a_passage_that_was_found_is_no_yes(client):
    """In the measurement four of ten such passages did not show the whole answer. So nothing is proposed, and other documents stand beside it."""
    seen = 0
    for x in client.get("/api/forms/2").json()["items"]:
        c = client.get(f"/api/forms/2/items/{x['n']}").json()
        if c["found"]["status"] == "met":
            seen += 1
            assert (c["draft"]["state"], c["draft"]["choice"]) == ("", "") and c["draft"]["text"]
            docs = [e["doc"] for e in c["found"]["others"]]
            assert len(docs) == len(set(docs)) == 3 and not {e["doc"] for e in c["found"]["evidence"]} & set(docs)
        else:
            assert c["found"]["others"] == [] and c["draft"]["state"] != "yes"
    assert seen > 5


def test_the_exception_in_another_document_is_shown():
    m = company(Backup_report_csv="Date,Backup of,Result\n2026-12-12,Server,successful\n2026-12-13,Server,successful\n", Procedure="# Backup Procedure\nVersion: 1.0\n\n1.1 The server is backed up every night.\n",
                Meeting="# Team meeting\n7 September 2026\n\nThe mailboxes are in none of these copies, that is planned for January.\n")
    got = ask_("Are backups of the server made every day?", m)
    assert got["status"] == "met" and [e["name"] for e in asked.elsewhere(got)] == ["Procedure.md", "Meeting.md"]
    given = {"answer": "yes", "quotes": [], "missing": [], "given": [{"doc_id": u.doc, "label": u.label, "text": u.text} for u in m.units if u.name == "Meeting.md"]}
    assert asked.elsewhere(asked.with_model(got, given, m))[0]["name"] == "Meeting.md"          # what was found by meaning comes first


def test_every_question_leads_to_passages():
    """Words that no rule knows still lead to the paper, and a question in a chat is never evidence."""
    m = company(Rota="# Winter plan\n\n1.1 When the road is closed the carers walk to the clients in their own street.\n", Chat="# Team chat\n\nHas everyone got the two step thing now?\n")
    got = ask_("What do your carers do when a road is closed?", m)
    assert got["near"] and got["near"][0]["name"] == "Rota.md" or got["evidence"][0]["name"] == "Rota.md"
    assert ask_("Is two-factor login used by everybody?", m)["status"] == "none"


def test_the_answer_is_held_against_what_the_customer_asks_for():
    m = company(Procedure="# Security Incident Procedure\nVersion: 1.2\nEffective from: 1 October 2025\n\n3.2 Customers whose data is affected are told within 72 hours.\n", Visitors="# Handbook\nVersion: 2\n\n10.1 In Ashcombe visitors sign in at reception and are accompanied.\n")
    codes = lambda q: [w[0] for w in ask_(q, m)["why"]]  # noqa: E731
    assert codes("Will you inform us within 72 hours if our data is affected by an incident?") == ["one_sign"]          # a rule alone is one sign
    late = ask_("Will you inform us within 24 hours if our data is affected by an incident?", m)
    assert late["status"] == "partly" and late["why"][-1][0] == "slower"
    assert codes("Are visitors accompanied?") == ["one_sign"] and codes("Are visitors accompanied at all of your offices?") == ["asks_more"]          # one office is not all of them
    assert ask_("Do you operate a bug bounty programme?", m)["status"] == "none"


def test_without_evidence_there_is_never_a_yes(home):
    """An empty company: not one of 467 questions of customers may be answered with yes."""
    m, finder = judge.Material([], DAY), asked.Finder(judge.Material([], DAY))
    for path in (HERE / "companies").glob("*/gold.json"):
        for sheet in json.loads(path.read_text("utf-8")).values():
            for q in sheet["questions"]:
                about = asked.understand(q["question"])
                got = asked.answer(q["question"], about, m, finder, {})
                d = draft.make({"text": q["question"], "choices": ["Yes", "Partially", "No"]}, about, got, m)
                assert got["status"] == "none" and d == {"state": "", "choice": "", "text": "", "sources": [], "group": "none"}, q["question"]


@pytest.mark.parametrize("choices, state, choice", [(["Yes", "Partially", "No", "Not applicable"], "partly", "Partially"), (["Y", "N", "N/A"], "out", "N/A"), (["Y", "N"], "partly", ""), (["Fully implemented", "Partly implemented", "Not implemented"], "yes", "Fully implemented"), (["0", "1", "2", "3"], "yes", "")])
def test_the_choices_of_the_customer(choices, state, choice):
    """When the list has nothing for "partly", nothing is chosen: a person decides."""
    assert draft.choose(state, choices) == choice


# ---------------------------------------------------------------- companies written by somebody who did not know the rules
@pytest.mark.parametrize("name, exact, wrongly", [("a1", 42, 0), ("a2", 59, 1), ("b1", 26, 0), ("b2", 35, 1), ("c1", 42, 6), ("c2", 32, 2)])
def test_companies_written_by_others(name, exact, wrongly):
    """Keeps what has been reached. The rules were tuned with a and b; c was opened once, afterwards. "Wrongly yes" is the number that must not grow."""
    rows = quality.answers(HERE / "companies" / name)
    f = quality.figures(rows)
    assert f["found"] == f["questions"] and f["exact"] >= exact and f["wrongly_yes"] <= wrongly
    m = quality.material(HERE / "companies" / name)
    for r in rows:             # whatever is shown stands in the papers
        for e in r["found"]["evidence"]:
            assert e["doc"] in m.by_id


# ---------------------------------------------------------------- PCs
def test_results_of_pcs_are_checked_before_they_are_believed():
    good = (SAMPLES / "files" / "pc_WH-PC-01.json").read_bytes()
    p = pcs.parse(good)
    assert (p["name"], p["lockout_threshold"], p["autorun_off"], p["checked"]) == ("WH-PC-01", 0, False, "2026-12-10")
    odd = pcs.parse(json.dumps({**json.loads(good), "min_password": "8; drop", "av_on": "yes", "name": "A|B\n" + "x" * 99, "extra": {"a": 1}}).encode())
    assert odd["min_password"] is None and odd["av_on"] is None and "|" not in odd["name"] and len(odd["name"]) <= 60 and "extra" not in odd
    for raw in (b"", b"[]", b"{}", b"\xff\xfe", json.dumps({"format": "answerlantern-pc-1", "name": "a", "checked": "soon"}).encode()):
        with pytest.raises(AIError) as e:
            pcs.parse(raw)
        assert e.value.code == "pc_unknown"


def test_settings_of_pcs_count_for_more_than_papers():
    rule, pc = "# Password Policy\nVersion: 1.0\n\n4.2 An account is locked after 10 wrong passwords.\n", pcs.parse((SAMPLES / "files" / "pc_HO-PC-02.json").read_bytes())
    assert found("lockout", company(Policy=rule, pc=[pc])) == "met"
    bad = specs.judge("lockout", company(Policy=rule, pc=[pc, {**pc, "name": "PC-2", "lockout_threshold": 0}]))
    assert ["count", {"ok": 1, "of": 2, "names": ["PC-2"]}] in bad["why"] and bad["status"] == "partly"


def test_the_check_only_reads_and_collects_no_names():
    text = (HERE.parent / "answerlantern" / "pc" / "pc_check.ps1").read_text("utf-8-sig")
    assert not re.search(r"\b(?:Set|New|Remove|Stop|Start|Add|Clear|Disable|Enable|Invoke|Send|Register|Rename|Copy|Move)-(?!Object\b)\w+|reg add|net user|DownloadString|https?://", re.sub(r"New-Object Text\.UTF8Encoding", "", text))
    assert not re.search(r"UserName|USERNAME|USERPROFILE|Get-LocalUser\b(?! -SID)|SerialNumber|\.Name\b", text)


@pytest.mark.skipif(sys.platform != "win32", reason="needs a real Windows")
def test_the_check_runs_on_a_real_windows(client):
    done = client.post("/api/projects/1/pc")
    assert done.status_code == 200, done.text
    sample = {json.loads(p.read_text("utf-8"))["name"] for p in (SAMPLES / "files").glob("pc_*.json")}
    mine = next(p for p in client.get("/api/projects/1/papers").json()["pcs"] if p["name"] not in sample)
    print(json.dumps(mine, ensure_ascii=False))
    assert "Windows" in mine["os"] and mine["os_build"].count(".") == 1 and mine["checked"] == dt.date.today().isoformat()
    text = subprocess.run(["net", "accounts"], capture_output=True, text=True, errors="replace").stdout
    values = [x.rsplit(":", 1)[1].strip() for x in text.splitlines() if ":" in x]
    assert mine["min_password"] == int(values[3]) and mine["lockout_threshold"] == (int(values[5]) if values[5].isdigit() else 0)


# ---------------------------------------------------------------- the sample, the last look, the plan
def test_the_sample_shows_what_it_was_made_for(home):
    desk = Desk()
    f = {x["topic"]: x for x in desk.findings(1)}
    codes = {k: [w[0] for w in f[k]["why"]] for k in ("own-devices", "own-account", "leavers", "mfa", "password-length", "lockout", "supported", "patching", "malware", "training", "autorun", "admin-separate")}
    assert codes["own-devices"] == ["draft"] and codes["own-account"] == ["shared"] and "late_removal" in codes["leavers"] and "count" in codes["mfa"] and "count" in codes["password-length"] and "count" in codes["lockout"]
    assert codes["supported"] == ["expired"] and "late" in codes["patching"] and codes["malware"] == ["count"] and codes["training"] == ["old"] and "count" in codes["autorun"] and "count" in codes["admin-separate"]
    q = {desk.items(2)[i]["no"]: x for i, x in enumerate(desk.findings(2))}
    assert q["4.6"]["status"] == "none" and q["2.3"]["status"] == "no" and q["1.1"]["draft"]["text"].startswith("Brackenmoor Trading Ltd, 12 Mill Lane")
    assert q["2.1"]["before"]["stale"] == [] and [c for c, _ in q["2.5"]["before"]["stale"]] == ["old"] and [c for c, _ in q["3.2"]["before"]["stale"]] == ["changed"] and [c for c, _ in q["5.6"]["before"]["stale"]] == ["gone"]
    groups = [x["draft"]["group"] for x in desk.findings(2)]
    assert min(map(groups.count, ("ready", "look", "none"))) >= 1


def test_the_last_look_finds_the_planted_mistakes(home):
    desk = Desk()
    look = lambda: review.look(desk.form(2), desk.items(2), desk.findings(2), desk.answers(2), desk.material(1), dt.date(2027, 1, 29))  # noqa: E731
    points = {(p["code"], desk.items(2)[p["n"]]["no"]) for p in look()}
    assert {("old_version", "2.2"), ("empty_words", "3.6"), ("evidence_short", "4.3"), ("support_ends", "4.3"), ("rule_and_setting", "3.2"), ("counts", "4.1"), ("two_answers", "4.7"), ("other_customer", "4.7")} <= points
    n = {x["no"]: x["n"] for x in desk.items(2)}
    for no, answer, code in (("4.6", {"state": "yes", "text": "Yes."}, None), ("5.2", {"state": "yes", "text": "Yes, every night [name of the system]."}, "hole"), ("5.3", {"state": "yes", "text": "It was tested on 3 March 2027."}, "future"), ("4.5", {"state": "out", "text": "We have no firewall."}, "out_but_found"), ("2.6", {"state": "no", "text": ""}, "no_text"),
                             ("5.4", {"state": "yes", "text": "See the Crisis Communication Plan (version 4)."}, "unknown_paper")):
        desk.answer(2, n[no], answer)
        if code:
            assert (code, n[no]) in {(p["code"], p["n"]) for p in look()}, code


def test_the_plan_adds_up_and_respects_the_order(home):
    desk = Desk()
    items, f, said = desk.items(1), desk.findings(1), desk.answers(1)
    s = plan.summary(items, f, said, DAY, dt.date(2027, 3, 31), 6)
    assert s["hours"] == sum(t["hours"] for t in s["tasks"]) and s["tasks"][0]["from"] == "2026-12-14" and s["end"] == s["tasks"][-1]["to"]
    open_ = {x["n"] for x, g in zip(items, f) if plan.is_open((said.get(x["key"]) or {}).get("state", ""), g)}
    assert {n for t in s["tasks"] for n in t["items"]} == open_
    place = {t["product"]: i for i, t in enumerate(s["tasks"])}
    for late, early in plan.AFTER.items():
        assert all(place[e] < place[late] for e in early if e in place and late in place)
    assert not plan.summary(items, f, said, DAY, dt.date(2026, 12, 15), 1)["fits"]


def test_an_earlier_answer_is_offered_and_checked_against_the_papers(client):
    raw = _book([["No.", "Question", "Answer", "Comment"], [1, "Are your backups made daily?", None, None], [2, "Is there cyber insurance, and what amount does it cover?", None, None]])
    fid = client.post("/api/projects/1/forms", files={"file": ("new.xlsx", raw)}).json()["id"]
    one = client.get(f"/api/forms/{fid}/items/0").json()
    assert one["before"]["customer"] == "Pellbrook Design" and one["before"]["stale"] == [] and one["before"]["text"].startswith("Yes, every night")
    paper = next(p for p in client.get("/api/projects/1/papers").json()["papers"] if p["name"] == "Backup Procedure.docx")
    client.delete(f"/api/projects/1/papers/{paper['id']}")
    assert [c for c, _ in client.get(f"/api/forms/{fid}/items/0").json()["before"]["stale"]] == ["gone"]
    assert client.get(f"/api/forms/{fid}/items/0").json()["answer"]["state"] == ""          # it is offered, never taken over by itself


# ---------------------------------------------------------------- languages
def test_languages_have_the_same_keys_and_places():
    all_ = {lang: json.loads((LOCALES / f"{lang}.json").read_text("utf-8")) for lang in LANGS}
    assert set(all_["ja"]) == set(all_["zh"]) == set(all_["en"])
    for key, text in all_["en"].items():
        assert {frozenset(re.findall(r"\{(\w+)\}", all_[lang][key])) for lang in LANGS} == {frozenset(re.findall(r"\{(\w+)\}", text))}, key
    used = set(re.findall(r'\b(?:t|named)\("([a-z_]+\.[a-z_0-9]+)"', (HERE.parent / "answerlantern" / "static" / "app.js").read_text("utf-8")))
    assert len(used) > 100 and not used - set(i18n.bundle("en", LOCALES))
    assert not [k for k, x in all_["en"].items() if re.search(r"[\u3040-\u30ff\u4e00-\u9fff¥]", x)]


def test_the_name_stands_in_one_place():
    """The product may get another name: nothing but NAME may carry it on the screen."""
    for path in [*LOCALES.glob("*.json"), HERE.parent / "answerlantern" / "static" / "app.js", HERE.parent / "answerlantern" / "static" / "index.html", HERE.parent / "answerlantern" / "topics.json", HERE.parent / "answerlantern" / "clauses.json"]:
        assert "AnswerLantern" not in path.read_text("utf-8"), path.name


# ---------------------------------------------------------------- the program from outside
def test_a_new_customer_from_start_to_end(client):
    pid = client.post("/api/projects", json={"name": "Tindlewood Stationers"}).json()["id"]
    client.put(f"/api/projects/{pid}", json={"base": "2026-12-14", "hours": 6})
    for name, text in (("Accounts Policy.md", "# Accounts Policy\nVersion: 1.0\nApproved by: A. Bell, Director\nEffective from: 1 May 2026\n\n1.1 Everybody has a user account of their own. Accounts must not be shared.\n1.2 The director is responsible for security.\n"), ("Backup report.csv", "Date,Backup of,Result\n2026-12-13,Files,successful\n")):
        assert client.post(f"/api/projects/{pid}/papers", files={"file": (name, text.encode())}).status_code == 200
    raw = _book([["No.", "Question", "Answer", "Evidence"], [1, "Does everybody have a personal account?", None, None], [2, "Do you make backups?", None, None], [3, "Do you use DMARC for your email?", None, None], [4, "Are critical updates installed within 14 days?", None, None]])
    r = client.post(f"/api/projects/{pid}/forms", files={"file": ("customer.xlsx", raw)}).json()
    fid = r["id"]
    assert r["questions"] == 4
    f = client.get(f"/api/forms/{fid}").json()
    assert f["count"]["none"] >= 1 and f["count"]["done"] == 0 and f["items"][2]["status"] == "none"
    ready = [x["n"] for x in f["items"] if x["group"] == "ready"]
    assert ready and client.post(f"/api/forms/{fid}/confirm", json={"items": ready}).status_code in (404, 405)          # there is no way to confirm several at once
    draft_ = client.get(f"/api/forms/{fid}/items/{ready[0]}").json()["draft"]
    client.put(f"/api/forms/{fid}/items/{ready[0]}", json={"state": "yes", "text": draft_["text"]})
    client.put(f"/api/forms/{fid}/items/2", json={"state": "no", "text": "Not yet. We plan it for spring 2027.", "owner": "A. Bell", "due": "2027-03-01"})
    book = openpyxl.load_workbook(io.BytesIO(client.get(f"/api/forms/{fid}/filled").content)).active
    assert book["C4"].value.startswith("No") and "spring 2027" in book["C4"].value and book[f"C{ready[0] + 2}"].value and "Source: " in book[f"D{ready[0] + 2}"].value
    for lang in LANGS:
        for name in ("plan", "clauses"):
            text = read_file("x.docx", client.get(f"/api/forms/{fid}/{name}.docx?lang={lang}").content)
            assert len(text) > 100 and not re.search(r"\b(?:plan|clause|why|need|product|state|file)\.[a-z_]+|\{\w+\}", text), (lang, name)
        over = openpyxl.load_workbook(io.BytesIO(client.get(f"/api/forms/{fid}/overview.xlsx?lang={lang}").content))
        cells = [str(c) for s in over for row in s.iter_rows(values_only=True) for c in row if c]
        assert any(re.fullmatch(r"[0-9a-f]{64}", c) for c in cells) and not [c for c in cells if re.search(r"\b(?:why|need|state|file|overview)\.[a-z_]+|\{\w+\}", c)], lang
    client.put(f"/api/forms/{fid}/sent", json={"sent": True})
    assert client.get(f"/api/forms/{fid}").json()["sent"]
    assert client.delete(f"/api/projects/{pid}").json()["ok"] and client.get(f"/api/projects/{pid}/forms").status_code == 404


def test_bad_input_is_refused(client):
    for path, body in (("/api/projects/1", {"base": "tomorrow"}), ("/api/forms/2", {"due": "2027-13-01"}), ("/api/forms/2/items/3", {"state": "maybe"}), ("/api/forms/2/items/3", {"due": "soon"})):
        assert client.put(path, json=body).json()["error"]["code"] == "bad_input", (path, body)
    assert client.put("/api/forms/2/items/999", json={"state": "yes"}).status_code == 404 and client.get("/api/forms/77").status_code == 404 and client.get("/api/forms/1/filled").json()["error"]["code"] == "bad_input"
    assert client.post("/api/projects", json={"name": "  "}).json()["error"]["code"] == "bad_input"
    for name, raw, code in (("x.exe", b"MZ", "doc_type"), ("x.json", b"{}", "pc_unknown"), ("x.docx", b"no", "doc_broken"), ("x.txt", b"", "doc_empty")):
        assert client.post("/api/projects/1/papers", files={"file": (name, raw)}).json()["error"]["code"] == code, name
    for name, raw, code in (("x.pdf", b"%PDF", "form_type"), ("x.xlsx", b"no", "doc_broken"), ("x.docx", b"PK\x03\x04", "doc_broken")):
        assert client.post("/api/projects/1/forms", files={"file": (name, raw)}).json()["error"]["code"] == code, name
    before = {p["name"] for p in client.get("/api/projects/1/papers").json()["papers"]}
    client.post("/api/projects/1/papers", files={"file": ("../../evil.md", b"# Rules\n1.1 Doors must be locked.")})
    assert {p["name"] for p in client.get("/api/projects/1/papers").json()["papers"]} - before == {"evil.md"}


def test_answers_given_at_the_same_moment_are_all_kept(client):
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda x: client.put("/api/forms/2/items/5", json=x), [{"memo": "a"}, {"owner": "b"}, {"state": "no"}, {"due": "2027-02-01"}, {"text": "c"}] * 3))
    a = client.get("/api/forms/2/items/5").json()["answer"]
    assert (a["memo"], a["owner"], a["state"], a["due"], a["text"]) == ("a", "b", "no", "2027-02-01", "c")


def test_savings_count_what_people_did_not_what_they_looked_at(client):
    def counted():
        return {r["feature"]: r["count"] for r in client.get("/core/savings").json()["rows"]}
    client.get("/api/forms/2/review")
    client.get("/api/forms/2/plan")
    client.get("/api/forms/2/items/5")
    assert counted() == {}
    for _ in range(2):          # twice the same is still one
        client.post("/api/forms/2/review")
        client.get("/api/forms/2/plan.docx")
        client.put("/api/forms/2/items/5", json={"state": "no"})
    assert counted() == {"answers_reviewed": 1, "plan_written": 1, "answer_confirmed": 1}


def test_samples_can_be_removed_and_come_back(client):
    client.delete("/api/samples")
    assert client.get("/api/projects").json() == []
    client.post("/api/samples")
    assert [(p["sample"], p["name"]) for p in client.get("/api/projects").json()] == [(True, "Brackenmoor Trading Ltd")]


def test_the_files_for_other_pcs(client):
    z = zipfile.ZipFile(io.BytesIO(client.get("/api/pc_check.zip").content))
    assert sorted(z.namelist()) == ["pc_check/pc_check.bat", "pc_check/pc_check.ps1"] and z.read("pc_check/pc_check.ps1").startswith(b"\xef\xbb\xbf")        # Windows PowerShell needs the mark


# ---------------------------------------------------------------- AI
@pytest.fixture
def ask(home, model, monkeypatch):
    monkeypatch.setenv("FAKE_REPLIES", str(HERE / "fake_replies.py"))
    core, desk = Core("answerlantern"), Desk()
    core.runtime.start(model("qwen3.5-2b"))
    yield Ask(core, desk)
    core.close()


def test_the_ai_can_only_show_what_stands_in_a_paper(ask):
    n = next(x["n"] for x in ask.desk.items(2) if x["no"] == "4.6")
    out = ask.read(2, n)
    assert out["quotes"] and out["dropped"] == 0 and out["place"] == "local"
    squeeze = lambda s: re.sub(r"[\s|]", "", s)  # noqa: E731
    texts = {str(p["id"]): squeeze(p["text"]) for p in ask.desk.papers(1, text=True)}
    assert all(squeeze(q["text"])[:12] in texts[q["doc_id"]] or ": " in q["text"] for q in out["quotes"])
    mine = ask.desk.answers(2)[ask.desk.items(2)[n]["key"]]
    assert mine["hint"] == out and mine["state"] == ""            # a hint is no decision


def test_an_invented_quote_is_dropped_and_an_invented_number_in_the_note_is_named(home, model, monkeypatch):
    monkeypatch.setenv("FAKE_LLAMA", "wrong")
    monkeypatch.setenv("FAKE_REPLIES", str(HERE / "fake_replies.py"))
    core, desk = Core("answerlantern"), Desk()
    core.runtime.start(model("qwen3.5-2b"))
    try:
        ask = Ask(core, desk)
        out = ask.read(2, 5)
        assert out["quotes"] == [] and out["dropped"] == 1
        last = list(ask.report(["There are 30 questions. 7 are answered."], "en"))[-1]          # the only text that the model writes: from counted figures, for the management
        assert [n["number"] for n in last["unknown_numbers"]] == ["98,765"]
    finally:
        core.close()


def test_a_reply_that_was_cut_off():
    assert _reply('{"quotes": [{"n": 1, "text": "The \\"first\\" one"}, {"n": 2, "text": "The second is cut') == {"quotes": [{"n": 1, "text": 'The "first" one'}], "missing": [], "answer": "partly"}
    for text in ("", "Sorry.", '{"quotes": [{"n": 1, "text": "The first is'):
        with pytest.raises(AIError) as e:
            _reply(text)
        assert e.value.code == "model_error"


def test_quotes_are_shown_as_written():
    source = "We went through the ‘Contacts’ page with 3 people.\nNobody had moved – all numbers were right. Next time in a year."
    assert _as_written("We went through the 'Contacts' page with 3 people. Nobody had moved - all numbers were right", source) == "We went through the ‘Contacts’ page with 3 people. Nobody had moved – all numbers were right."
    assert _as_written("Not in there", source) == "Not in there"


def test_reading_everything_that_is_open(ask):
    said = ask.desk.answers(2)
    todo = [x["key"] for x in ask.desk.items(2) if not said.get(x["key"], {}).get("state")]
    ask.read_open(2)
    with pytest.raises(AIError):
        ask.read_open(2)
    for _ in range(600):
        if ask.progress["state"] != "running":
            break
        time.sleep(.1)
    assert ask.progress["state"] == "done" and ask.progress["done"] == ask.progress["total"] == len(todo) == 23
    before = [f["status"] for f in ask.desk.findings(2)]
    ask.desk.add_paper(1, "New rule.md", b"# New rule\n1.1 Doors must be locked.")          # the papers have changed: what the model read before does not count any more
    assert [f["status"] for f in ask.desk.findings(2)] == [f["status"] for f in ask.desk.findings(2, rules_only=True)] != before


def test_without_ai_everything_else_works(client):
    events = [json.loads(x) for x in client.post("/api/forms/2/items/5/read", json={}).text.splitlines()]
    assert events[-1]["type"] == "error" and events[-1]["code"] in ("no_model", "engine_none")
    assert client.post("/api/forms/2/read", json={}).json()["error"]["code"] == "no_model"
    assert json.loads(client.post("/api/forms/2/plan/report", json={}).text.splitlines()[-1])["type"] == "no_ai"
    assert client.get("/api/forms/2/review").json()["points"] and client.get("/api/forms/2/plan").json()["tasks"] and client.get("/api/forms/2/filled").status_code == 200


def test_nothing_confidential_leaves_the_pc(client, api):
    core = client.app.state.core
    core.settings.update({"engine": "auto", "external_max": "internal", "confirm_external": False, "provider": "compatible", "provider_url": api.url + "/v1", "provider_model": "fake-1"})
    from ai_core import keys
    keys.save("compatible", "sk-test-1234567890")
    desk = client.app.state.desk
    for p in desk.papers(1):
        desk.paper_level(1, p["id"], "confidential")
    client.post("/api/forms/2/items/16/read", json={"confirmed": True})
    assert api.requests == []
    for p in desk.papers(1):          # the way out is open: without the mark the same question goes there
        desk.paper_level(1, p["id"], "internal")
    client.post("/api/forms/2/items/16/read", json={"confirmed": True})
    assert api.requests


def test_what_is_shown_before_is_what_is_sent(client, api):
    """Whoever allows a commercial API sees the text first. It has to be the same text, and a counted line has the level of the list it comes from."""
    core, desk = client.app.state.core, client.app.state.desk
    core.settings.update({"engine": "auto", "external_max": "internal", "confirm_external": True, "provider": "compatible", "provider_url": api.url + "/v1", "provider_model": "fake-1"})
    from ai_core import keys
    keys.save("compatible", "sk-test-1234567890")
    for p in desk.papers(1):
        desk.paper_level(1, p["id"], "internal")
    first = [json.loads(x) for x in client.post("/api/forms/2/items/16/read", json={}).text.splitlines()][-1]
    assert first["type"] == "confirm" and api.requests == []
    client.post("/api/forms/2/items/16/read", json={"confirmed": True})
    shown = next(m["content"] for m in first["outgoing"] if m["role"] == "user")
    assert "COUNTED IN THE LISTS" in shown and shown in [m["content"] for q in api.requests if q["raw"] for m in json.loads(q["raw"])["messages"]]
    log = next(p for p in desk.papers(1) if p["name"] == "Update log 2026.csv")
    desk.paper_level(1, log["id"], "confidential")
    ask = client.app.state.ask
    ask.passages = lambda *a: [h for h in Ask.passages(ask, *a) if h["name"] != log["name"]]          # even when the list itself is not among the passages
    assert ask.prepare(2, 16)[2] == "confidential"


# ---------------------------------------------------------------- the other programs
def test_only_this_pc_is_contacted(home):
    for url in ("http://example.com/mcp", "https://127.0.0.1:1/mcp", "http://127.0.0.1.example.com/mcp", "http://[::1]/mcp"):
        with pytest.raises(AIError) as e:
            connect.Client(url)
        assert e.value.code == "connect_refused"
    registry.register("shirubase", "http://192.0.2.9:8767/mcp", [])
    assert not next(a for a in connect.apps() if a["app"] == "shirubase")["running"]
    with pytest.raises(AIError):
        connect.fetch(Desk(), 1, "shirubase")


@pytest.fixture
def neighbour(home):
    """Starts another program of the series on this PC."""
    import uvicorn
    running = []

    def start(create, port: int):
        server = uvicorn.Server(uvicorn.Config(create(autostart=False), host="127.0.0.1", port=port, log_level="error"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        running.append((server, thread))
        for _ in range(100):
            if server.started:
                return
            time.sleep(.1)
    yield start
    for server, thread in running:
        server.should_exit = True
        thread.join(10)


def test_rules_from_shirubase_and_passwords_from_macrorescue(neighbour, monkeypatch):
    shirubase, macrorescue = pytest.importorskip("shirubase.app"), pytest.importorskip("macrorescue.app")
    monkeypatch.setenv("GENBA_PORT", "8967")
    neighbour(shirubase.create_app, 8967)
    monkeypatch.setenv("GENBA_PORT", "8969")
    neighbour(macrorescue.create_app, 8969)
    desk = Desk()
    pid = desk.new_project("Hollowbrook")["id"]
    assert {a["app"]: a["running"] for a in connect.apps()} == {"shirubase": True, "macrorescue": True, "localmind": False, "helpdesk": False}
    assert connect.fetch(desk, pid, "shirubase")["papers"] >= 1
    papers = desk.papers(pid, text=True)
    assert papers and all(p["source"] == "shirubase" for p in papers)
    count = connect.fetch(desk, pid, "macrorescue")["papers"]
    again = connect.fetch(desk, pid, "macrorescue")["papers"]
    assert count == again and sum(p["source"] == "macrorescue" for p in desk.papers(pid)) == count
    if count:
        assert next(f for f in desk.findings(desk.basics(pid)["id"]) if f["topic"] == "password-help")["status"] != "met"


def test_what_this_program_tells_others(client):
    def call(tool, **arguments):
        r = client.post("/mcp/", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": arguments}}, headers={"Accept": "application/json, text/event-stream"})
        result = r.json()["result"]
        data = result.get("structuredContent") or json.loads(result["content"][0]["text"])
        return data.get("result", data) if isinstance(data, dict) else data
    s = call("assessment_status")
    assert (s["id"], s["questions"], s["answered"]) == (2, 30, 7) and s["passage_found"] + s["needs_a_look"] + s["nothing_recognised"] == 23
    assert call("assessment_status", form=1)["questions"] == 59 and call("assessment_status", form=99) == {"error": "not found"}
    rows = call("open_checks", limit=5)
    assert len(rows) == 5 and set(rows[0]) == {"check", "title", "found", "missing"}
    assert not re.search(r"Fennick|Brackenmoor|Marsh|WH-PC", json.dumps([s, rows]))          # no customer, no person, no text of a paper
    assert set(registry.all_apps()["answerlantern"]) == {"url", "tools"}


def test_an_installed_copy_has_every_file():
    package = HERE.parent / "answerlantern"
    patterns = tomllib.loads((HERE.parent / "pyproject.toml").read_text("utf-8"))["tool"]["setuptools"]["package-data"]["answerlantern"]
    packed = {f for p in patterns for f in package.glob(p)}
    assert not {f.relative_to(package).as_posix() for f in package.rglob("*") if f.is_file() and f.suffix not in (".py", ".pyc")} - {f.relative_to(package).as_posix() for f in packed}


def test_the_sample_files_are_made_by_the_script(tmp_path, monkeypatch):
    import make_samples

    def texts(root):
        return {p.relative_to(root).as_posix(): p.read_text("utf-8") if p.suffix in (".json", ".txt") else read_file(p.name, p.read_bytes()) for p in root.rglob("*") if p.is_file()}
    kept = texts(SAMPLES)
    monkeypatch.setattr(make_samples, "OUT", tmp_path / "s")
    monkeypatch.setattr(make_samples, "FILES", tmp_path / "s" / "files")
    monkeypatch.setattr(make_samples, "FORMS", tmp_path / "s" / "questionnaires")
    make_samples.main()
    assert texts(tmp_path / "s") == kept
    shutil.rmtree(tmp_path / "s")


def test_the_samples_are_made_up_and_say_so(client):
    everything = "\n".join(read_file(p.name, p.read_bytes()) for p in (SAMPLES / "files").iterdir() if p.suffix != ".json")
    assert set(re.findall(r"@([\w.-]+)", everything)) == {"brackenmoor.example"} and not re.search(r"[\u3040-\u30ff\u4e00-\u9fff¥]", everything)
    assert all(x.startswith(("01632 960", "07700 900")) for x in re.findall(r"\b0\d{4} ?\d{6}\b", everything)) and client.get("/api/projects").json()[0]["sample"]


def test_texts_for_the_files(home):
    t = {lang: export.T(lang) for lang in LANGS}
    assert "9 October 2025" in t["en"].why("old", {"day": "2025-10-09", "days": 431}) and "2025年10月9日" in t["ja"].why("old", {"day": "2025-10-09", "days": 431})
    assert t["en"].why("missing", {"items": ["back", "last"]}).startswith("missing: ") and "、" not in t["en"].why("missing", {"items": ["back", "last"]})
