import datetime as dt
import hashlib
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
from hoshicheck import connect, draft, export, judge, lifecycle, official, pcs, plan, reading, review, specs
from hoshicheck.ai import Ask, _as_written, _reply
from hoshicheck.app import LOCALES, create_app
from hoshicheck.desk import SAMPLES, Desk

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "scripts")]
import quality  # noqa: E402

LANGS = ("ja", "zh", "en")
DAY = dt.date(2027, 1, 15)
CHECKS = official.bundled()["checks"]
KEYS = [c["key"] for c in CHECKS]


@pytest.fixture
def client(home):
    with TestClient(create_app(autostart=False), base_url="http://127.0.0.1:8771") as c:
        yield c


def company(day=DAY, pc=(), **files) -> judge.Material:
    """A company with these papers: company(規程="…") """
    return judge.Material([reading.read(str(i), f"{name}.md", text) for i, (name, text) in enumerate(files.items())], day, list(pc))


def found(key: str, m: judge.Material) -> str:
    return specs.judge(key, m)["status"]


def why(key: str, m: judge.Material) -> list[str]:
    return [w[0] for w in specs.judge(key, m)["why"]]


# ---------------------------------------------------------------- the official sheet
def test_the_official_sheet_is_the_unchanged_file_of_ipa():
    assert hashlib.sha256(official.SHEET.read_bytes()).hexdigest() == "4226914fd70ec9588294a4f93bf774c4ada68db6d00876d24f421a78a3456140"
    s = official.bundled()
    assert (len({c["req"] for c in CHECKS}), len({c["no"] for c in CHECKS}), len(CHECKS), sum(len(c["questions"]) for c in CHECKS), len(s["scope"])) == (26, 81, 107, 89, 15)
    second = next(c for c in CHECKS if c["key"] == "4-1-5-3②")
    assert second["met"].startswith("①で定めた社内ルール")            # only the number of the check itself is taken away
    assert len(next(c for c in CHECKS if c["key"] == "4-1-3-2①")["questions"]) == 2


def test_every_check_has_a_rule_a_title_and_texts_for_what_is_missing():
    assert list(specs.SPECS) == KEYS == list(plan.guide())
    assert all(set(g["title"]) == set(LANGS) and all(g["title"].values()) for g in plan.guide().values())
    assert set(plan.clauses()) <= set(KEYS) and {k for k, g in plan.guide().items() if g["kind"] == "rule"} <= set(plan.clauses())
    texts = i18n.bundle("ja", LOCALES)
    code = "".join((HERE.parent / "hoshicheck" / f).read_text("utf-8") for f in ("judge.py", "specs.py"))
    for c in set(re.findall(r'\.say\("([a-z_]+)"', code)):
        assert f"why.{c}" in texts, c
    for c in set(re.findall(r'say\("[a-z]+", "([a-z_]+)"', (HERE.parent / "hoshicheck" / "review.py").read_text("utf-8"))):
        assert f"remark.{c}" in texts, c
    for m in (company(), Desk().material(1)):
        for key in KEYS:
            assert all(f"need.{n}" in texts for n in specs.judge(key, m)["need"]), key
    assert {f"product.{g['product']}" for g in plan.guide().values()} <= set(texts)


def test_filling_in_changes_nothing_but_the_cells():
    s, raw = official.bundled(), official.SHEET.read_bytes()
    text = "規程 <第5条> & 体制図\n2行目\x07"
    new = official.fill(raw, {s["sheet"]: {"P19": "適合", "R19": text, "L20": "○", "P2": "みほん"}, s["scope_sheet"]: {"D3": "a. 法人全体"}})
    book = openpyxl.load_workbook(io.BytesIO(new))
    assert book[s["sheet"]]["R19"].value == "規程 <第5条> & 体制図\n2行目" and book[s["scope_sheet"]]["D3"].value == "a. 法人全体"
    old, now = zipfile.ZipFile(io.BytesIO(raw)), zipfile.ZipFile(io.BytesIO(new))
    assert old.namelist() == now.namelist()
    changed = [n for n in old.namelist() if old.read(n) != now.read(n)]
    assert len(changed) == 2 and all("worksheets/sheet" in n for n in changed)
    strip = lambda b: re.sub(rb'<c r="(?:P19|R19|L20|P2|D3)"[^>]*?(?:/>|>.*?</c>)', b"", b, flags=re.S)  # noqa: E731
    assert all(strip(old.read(n)) == strip(now.read(n)) for n in changed)
    assert official.difference(official.parse(new)) == {"added": [], "removed": [], "changed": []}


def test_a_newer_sheet_is_read_and_compared(client, tmp_path):
    s = official.bundled()
    newer = official.fill(official.SHEET.read_bytes(), {s["sheet"]: {"N19": "①新しい文です。", "I126": "7-1-1-9"}})
    info = client.post("/api/official", files={"file": ("新しい版.xlsx", newer)}).json()
    assert info["own"]["changed"] == ["1-2-1-1①"] and info["own"]["added"] and info["own"]["removed"]
    one = client.get("/api/projects/1/checks/1-2-1-1①").json()
    assert one["met"] == "新しい文です。"
    unknown = client.get(f"/api/projects/1/checks/{info['own']['added'][0]}").json()
    assert unknown["found"]["why"] == [["unknown_check", {}]]
    assert client.post("/api/official", files={"file": ("x.xlsx", b"PK no")}).json()["error"]["code"] == "sheet_unknown"
    assert client.delete("/api/official").json()["own"] is None and client.get("/api/projects/1/checks/1-2-1-1①").json()["met"] != "新しい文です。"


# ---------------------------------------------------------------- reading papers
@pytest.mark.parametrize("sentence, kind", [("申請し、承認を受けなければならない。", "rule"), ("6月12日に点検しました。", "done"), ("14日以内に適用することが望ましい。", "weak"), ("手順は来年度に作成する予定です。", "weak"), ("バックアップは毎日2時に取得している。", "is"),
                                            ("貸与PCのみ使用可。", "rule"), ("使い回しはダメ", "rule"), ("細目は別にこれを定める。", "weak"), ("点検済", "done"), ("共有フォルダに置いてあります。", "is")])
def test_the_kind_of_a_sentence(sentence, kind):
    assert reading.kind_of(sentence) == kind


def test_mails_chats_boards_and_minutes_are_taken_apart():
    mails = reading.read("1", "メール綴.txt", "写し\n----------\n日時：2026年4月1日\n宛先：shain@example.com\n件名：一つ目\n\n本文です。\n----------\n日時：2026年5月2日\n宛先：全員\n件名：二つ目\n\n本文です。\n\nshain@example.com … 正社員だけ\n")
    assert [(u.kind, u.label, u.day.isoformat()) for u in mails.units] == [("notice", "一つ目", "2026-04-01"), ("notice", "二つ目", "2026-05-02")] and "正社員" in mails.units[0].context
    chat = reading.read("1", "Slack.txt", "#staff … 社員だけ\n==== #staff ====\n[2026-05-18 10:31] 山\nおはよう\n[2026-05-18 10:40] 川\nはい、見ました\n[2026-05-19 09:00] 山\nきまりを変えました\n")
    assert len(chat.units) == 3 and chat.units[2].day == dt.date(2026, 5, 19) and chat.units[0].context == "社員だけ"
    board = reading.read("1", "掲示板.txt", "見られる人：職員だけ\n--------\n2026/2/3 総務\n一つ目\n本文\n--------\n2026/3/3 総務\n二つ目\n本文\n--------\n2026/4/3 総務\n三つ目\n本文\n")
    assert [u.label for u in board.units] == ["一つ目", "二つ目", "三つ目"] and "職員だけ" in board.units[0].context
    minutes = reading.read("1", "委員会議事録.txt", "委員会 議事録\n日時：令和8年9月17日\n\n【議題1】体制と連絡先の年次確認\n別表の番号を順に確かめた。\n\n【議題2】その他\nなし。\n")
    assert minutes.units[0].day == dt.date(2026, 9, 17) or minutes.units[1].day == dt.date(2026, 9, 17)


def test_tables_dittos_and_remarks():
    p = reading.read("1", "台帳.md", "## 機器\n| 名前 | 型 | 場所 | 保守 | 備考 |\n|---|---|---|---|---|\n| A | X | 本社 | 甲社 | |\n| B | 同上 | 〃 | 調査中 | |\n| 2026-10-05 見直し | | | | |\n")
    u = next(u for u in p.units if u.rows)
    assert len(u.rows) == 2 and u.rows[1][1:3] == ["X", "本社"] and not reading.filled("調査中") and not reading.filled("まだ") and reading.filled("未満")


# ---------------------------------------------------------------- judging
REGULATION = "# 情報セキュリティ規程\n第1条（適用範囲）この規程は、{who}に適用する。\n第2条（秘密）業務上知り得た秘密を第三者に漏らしてはならない。\n第3条（パスワード）パスワードは{length}文字以上とし、{guard}。\n"


def test_who_is_covered():
    all_, staff = REGULATION.format(who="役員、従業員、派遣社員及び受入出向者", length=8, guard="10回間違えたらロックする"), REGULATION.format(who="従業員", length=8, guard="変更する")
    assert found("1-2-3-1①", company(規程=all_)) == "met" and found("1-2-3-1①", company(規程=staff)) == "partly"
    assert specs.judge("1-2-3-1①", company(規程=staff))["why"] == [["people", {"groups": ["officers", "temps", "seconded"]}]]
    assert found("1-2-3-1①", company(就業規則=staff, 規程=all_)) == found("1-2-3-1①", company(規程=all_, 就業規則=staff)) == "met"
    assert judge.who("すべての役職員") == set(judge.PEOPLE) and "temps" not in judge.who("社員と派遣社員。派遣社員は対象外とする。") and judge.who("派遣社員") == {"temps"}


@pytest.mark.parametrize("length, guard, status", [(8, "10回間違えたらロックする", "met"), (8, "必ず変更する", "partly"), (6, "10回間違えたらロックする", "partly"), (10, "英大文字、英小文字、数字を含める", "met"), (12, "多要素認証を使う", "met")])
def test_the_password_rule_follows_the_official_condition(length, guard, status):
    assert found("4-1-5-3①", company(規程=REGULATION.format(who="全員", length=length, guard=guard))) == status


def test_a_rule_is_not_a_record():
    rule = "# 規程\n第1条（点検）体制と連絡先は、年1回点検する。\n第2条（備品）備品を大切にする。\n"
    record = "# 点検記録\n| 点検日 | 内容 | 結果 |\n|---|---|---|\n| {d} | 体制と連絡先を確認 | 変更なし |\n"
    assert why("1-2-1-3①", company(規程=rule)) == ["rule_only"]
    assert found("1-2-1-3①", company(規程=rule, 点検記録=record.format(d="2026-06-12"))) == "met"
    old = specs.judge("1-2-1-3①", company(規程=rule, 点検記録=record.format(d="令和7年10月1日")))
    assert old["status"] == "partly" and old["why"] == [["old", {"day": "2025-10-01", "days": 471}]] and old["facts"]["cycle"] == "年1回"
    assert found("1-2-1-3①", company(day=dt.date(2025, 12, 1), 規程=rule, 点検記録=record.format(d="令和7年10月1日"))) == "met"
    assert found("1-2-1-3①", company(点検記録=record.format(d="2028-01-01"))) == "none"            # a day that is still to come


def test_wishes_drafts_and_denials_do_not_count():
    assert why("4-1-5-4①", company(規程="# 規程\n第1条（パスワード）パスワードの使い回しは避けることが望ましい。\n第2条（他）他を定める。\n")) == ["weak"]
    assert why("4-1-5-4①", company(**{"規程（案）": "# 規程（案）\n第1条（パスワード）パスワードを使い回してはならない。\n第2条（他）他を定める。\n"})) == ["draft"]
    m = company(設定メモ="# 設定メモ\n\n## 自動実行\nUSBメモリの自動実行の無効化はしていない。\n")
    assert found("4-4-1-2①", m) == "partly" and why("4-4-1-2①", m) == ["says_no"]


def test_what_speaks_against_it_is_looked_for():
    ledger = "# 管理者IDの台帳\n| 管理者ID | 使用者 | 状態 | 停止日 | 備考 |\n|---|---|---|---|---|\n| adm-a | 甲 | 有効 | | |\n| adm-b | 乙 | 停止 | {stop} | 2026/3/31退職 |\n"
    assert specs.judge("4-1-2-6①", company(台帳=ledger.format(stop="2026/8/7")))["why"] == [["late_removal", {"days": 129}]]
    assert found("4-1-2-6①", company(台帳=ledger.format(stop="2026/3/31"))) == "met"
    fw = "# ファイアウォール\n| 送信元 | 宛先 | 動作 | 状態 | 備考 |\n|---|---|---|---|---|\n| 旧FAX | 社内 | 許可 | 削除 | 不要になり削除 |\n| 甲社 | 社内 | 許可 | {state} | 2025年3月で取引終了 |\n"
    assert why("4-5-1-6①", company(設定=fw.format(state="有効"))) == ["concern"] and found("4-5-1-6①", company(設定=fw.format(state="削除"))) == "met"


def test_other_accidents_and_guest_passwords_are_something_else():
    assert found("6-1-1-1②", company(事故マニュアル="# 介護事故の手順\n\n## 転倒したとき\nけがを発見したら、すぐに看護師に報告する。\n医師の診察を受け、家族に最終報告をする。\n")) == "none"
    assert found("4-1-6-1①", company(お知らせ="日時：2026年7月1日\n宛先：全員\n件名：来客用Wi-Fiのパスワード\n\n新しいパスワードは紙に書いて、施錠した引出しに保管してください。\n")) == "none"


def test_devices_past_their_support():
    head = "# 機器台帳\n| 番号 | 製造元 | OS | ライセンス | 備考 |\n|---|---|---|---|---|\n"
    m = company(台帳=head + "| PC-1 | 甲 | Windows 11 Pro 25H2 | 有効 | |\n| PC-2 | 甲 | Windows 10 Pro 22H2 | 有効 | |\n")
    assert specs.judge("4-4-4-1①", m)["why"] == [["expired", {"count": 1, "names": ["PC-2（2025-10-14）"]}]]
    assert found("4-4-4-1①", company(台帳=head + "| PC-1 | 甲 | Windows 11 Pro 25H2 | 有効 | |\n| PC-2 | 甲 | Windows 10 Pro 22H2 | 有効 | ネットワークから切り離し |\n")) == "met"


@pytest.mark.parametrize("text, end", [("Windows 11 Pro 24H2", "2026-10-13"), ("Windows 11 Enterprise 24H2", "2027-10-12"), ("Windows 11 Pro", None), ("Windows 10 Pro 22H2", "2025-10-14"), ("Windows 10 Enterprise LTSC 2021", "2027-01-12"), ("Windows Server 2016 Standard", "2027-01-12"),
                                       ("Windows Server 2012 R2", "2023-10-10"), ("Windows 7 Professional", "2023-01-10"), ("Office 2019", "2025-10-14"), ("macOS 26", None), ("Ubuntu 24.04", None)])
def test_dates_of_support(text, end):
    assert lifecycle.end_of(text) == (dt.date.fromisoformat(end) if end else None)


def test_updates_are_counted_in_days():
    log = "# 更新の記録\n| 公開日 | 適用日 | 内容 | 該当 |\n|---|---|---|---|\n| 2026-10-01 | 2026-10-08 | 甲 | あり |\n| 2026-11-01 | {d} | 乙 | あり |\n| 2026-12-01 | | 丙 | 該当機なし |\n"
    late = specs.judge("4-4-4-2③", company(記録=log.format(d="2026-11-28")))
    assert late["why"] == [["late", {"count": 1, "most": 27}]] and found("4-4-4-2③", company(記録=log.format(d="2026-11-15"))) == "met"


# the four companies were written by others who did not know this program (two of them were sealed until the rules were final)
@pytest.mark.parametrize("name, same, right", [("a1", 97, .88), ("a2", 89, .9), ("b1", 78, .77), ("b2", 67, .68)])
def test_companies_written_by_others(name, same, right):
    """Keeps what has been reached. These are not independent figures any more: the README gives the sealed ones."""
    folder = HERE / "companies" / name
    labels, m = json.loads((folder / "labels.json").read_text("utf-8")), quality.material(folder, DAY)
    got = {k: specs.judge(k, m)["status"] for k in KEYS}
    assert sum(got[k] == labels[k]["status"] for k in KEYS) >= same
    said = [k for k in KEYS if got[k] == "met"]
    assert sum(labels[k]["status"] == "met" for k in said) / len(said) >= right
    for k in KEYS:             # whatever is shown stands in the papers
        for e in specs.judge(k, m)["evidence"]:
            assert e["doc"] == "pc" or e["doc"] in m.by_id


# ---------------------------------------------------------------- PCs
def test_results_of_pcs_are_checked_before_they_are_believed():
    good = (SAMPLES / "files" / "pc_MSK-PC-09.json").read_bytes()
    p = pcs.parse(good)
    assert (p["name"], p["lockout_threshold"], p["autorun_off"], p["checked"]) == ("MSK-PC-09", 0, False, "2027-01-12")
    odd = pcs.parse(json.dumps({**json.loads(good), "min_password": "8; drop", "av_on": "yes", "name": "A|B\n" + "x" * 99, "extra": {"a": 1}}).encode())
    assert odd["min_password"] is None and odd["av_on"] is None and "|" not in odd["name"] and len(odd["name"]) <= 60 and "extra" not in odd
    for raw in (b"", b"[]", b"{}", b"\xff\xfe", json.dumps({"format": "hoshicheck-pc-1", "name": "a", "checked": "soon"}).encode()):
        with pytest.raises(AIError) as e:
            pcs.parse(raw)
        assert e.value.code == "pc_unknown"


def test_settings_of_pcs_count_for_more_than_papers():
    rule, pc = REGULATION.format(who="全員", length=8, guard="10回間違えたらロックする"), pcs.parse((SAMPLES / "files" / "pc_MSK-PC-01.json").read_bytes())
    assert "rule_only" in why("4-1-4-1①", company(規程=rule)) and found("4-1-4-1①", company(規程=rule, pc=[pc])) == "met"
    bad = specs.judge("4-1-4-1①", company(規程=rule, pc=[pc, {**pc, "name": "PC-2", "lockout_threshold": 0}]))
    assert bad["why"] == [["count", {"ok": 1, "of": 2, "names": ["PC-2"]}]]


def test_the_check_only_reads_and_collects_no_names():
    text = (HERE.parent / "hoshicheck" / "pc" / "pc_check.ps1").read_text("utf-8-sig")
    assert not re.search(r"\b(?:Set|New|Remove|Stop|Start|Add|Clear|Disable|Enable|Invoke|Send|Register|Rename|Copy|Move)-(?!Object\b)\w+|reg add|net user|DownloadString|https?://", re.sub(r"New-Object Text\.UTF8Encoding", "", text))
    assert not re.search(r"UserName|USERNAME|USERPROFILE|Get-LocalUser|SerialNumber|\.Name\b", text)


@pytest.mark.skipif(sys.platform != "win32", reason="needs a real Windows")
def test_the_check_runs_on_a_real_windows(client):
    done = client.post("/api/projects/1/pc")
    assert done.status_code == 200, done.text
    mine = next(p for p in client.get("/api/projects/1/papers").json()["pcs"] if not p["name"].startswith("MSK"))
    print(json.dumps(mine, ensure_ascii=False))
    assert "Windows" in mine["os"] and mine["os_build"].count(".") == 1 and mine["checked"] == dt.date.today().isoformat()
    text = subprocess.run(["net", "accounts"], capture_output=True, text=True, errors="replace").stdout
    values = [x.rsplit(":", 1)[1].strip() for x in text.splitlines() if ":" in x]
    assert mine["min_password"] == int(values[3]) and mine["lockout_threshold"] == (int(values[5]) if values[5].isdigit() else 0)


# ---------------------------------------------------------------- the sample, the drafts, the reviewer
def test_the_sample_shows_what_it_was_made_for(home):
    desk = Desk()
    f = desk.findings(1)
    assert {k: [w[0] for w in f[k]["why"]] for k in ("1-2-3-1①", "3-1-1-3②", "4-1-3-2①", "4-1-4-1①", "4-4-4-1①", "4-4-5-1①", "4-2-2-1②")} == {
        "1-2-3-1①": ["people"], "3-1-1-3②": ["weak", "missing"], "4-1-3-2①": ["count"], "4-1-4-1①": ["count"], "4-4-4-1①": ["expired"], "4-4-5-1①": ["count"], "4-2-2-1②": ["old"]}
    p, s = desk.project(1), desk.sheet()
    codes = {(r["code"], r["key"]) for r in review.look(p, s["checks"], f, desk.answers(1), s["scope"], desk.material(1), dt.date.fromisoformat(p["target"]))}
    assert {("old_version", "1-2-1-1①"), ("server_found", "3-1-1-2①"), ("rule_and_setting", "4-1-5-3②"), ("counts", "4-4-5-1①"), ("will_expire", "3-1-1-4①"), ("too_old", "4-2-2-1②"), ("empty_words", "4-3-4-2①")} <= codes


def test_drafts_copy_names_days_and_numbers(home):
    desk = Desk()
    f, m = desk.findings(1), desk.material(1)
    a = {c["key"]: draft.answers(c, f[c["key"]], m) for c in CHECKS}
    assert a["1-2-1-1①"] == {"19": "情報セキュリティ規程（第3版）第3条"}
    assert a["1-2-1-3①"] == {"22": "実施頻度：［記入してください］\n直近の実施日：2026年6月12日（点検記録）"}
    assert a["3-1-1-4①"]["39"].startswith("実施頻度：年1回\n直近の実施日：2026年2月20日")
    assert "8文字以上" in a["4-1-3-4①"]["68"] and a["7-1-1-1①"] == {}
    for key, rows in a.items():             # nothing in a draft that is not in the papers
        everything = " ".join(p["text"] for p in desk.papers(1, text=True)) + "2026年 2027年"
        for text in rows.values():
            for n in re.findall(r"\d{4}年\d+月\d+日", text):
                y, mo, d = re.findall(r"\d+", n)
                assert f"{y}-{int(mo):02}-{int(d):02}" in everything or n in everything, (key, n)


@pytest.mark.parametrize("answers, code", [({"1-2-1-1①": {"state": "ok"}}, "no_answer"), ({"1-2-1-1①": {"state": "out"}}, "no_reason"), ({"1-2-1-1①": {"state": "out", "reason": "x"}}, "no_condition"), ({"1-2-1-1①": {"state": "ok", "answers": {"19": "検討中"}}}, "empty_words"),
                                           ({"1-2-1-1①": {"state": "ok", "answers": {"19": "［記入してください］規程"}}}, "hole"), ({"1-2-1-3①": {"state": "ok", "answers": {"22": "年1回行っている"}}}, "no_date"), ({"1-2-1-3①": {"state": "ok", "answers": {"22": "直近：2026年10月1日"}}}, "no_cycle"),
                                           ({"1-2-1-3①": {"state": "ok", "answers": {"22": "年1回、2028年1月1日"}}}, "future"), ({"4-1-4-2①": {"state": "ok", "answers": {"70": "十分な長さ"}}}, "no_number"), ({"1-2-1-1①": {"state": "ok", "answers": {"19": "幻の規程"}}}, "unknown_paper"),
                                           ({"1-2-1-1①": {"state": "ng"}, "1-2-1-1②": {"state": "ok"}}, "second_without_first"), ({"4-1-5-2①": {"state": "out", "reason": "パスワードを使わない"}}, "password_half")])
def test_remarks_of_the_reviewer(home, answers, code):
    desk = Desk()
    desk.load_samples()
    pid = desk.new_project("甲")["id"]
    desk.change_project(pid, {"base": "2027-01-15"})
    desk.add_paper(pid, "規程.md", REGULATION.format(who="全員", length=8, guard="x").encode())
    for key, a in answers.items():
        desk.answer(pid, key, a)
    s = desk.sheet()
    assert code in {r["code"] for r in review.look(desk.project(pid), s["checks"], desk.findings(pid), desk.answers(pid), s["scope"], desk.material(pid), None)}


# ---------------------------------------------------------------- the plan
def test_the_plan_adds_up_and_respects_the_order(home):
    desk = Desk()
    f, s = desk.findings(1), desk.sheet()
    p = plan.summary(s["checks"], f, {}, DAY, dt.date(2027, 3, 31), 8)
    open_ = [k for k in KEYS if f[k]["status"] != "met"]
    assert sorted(k for t in p["tasks"] for k in t["keys"]) == sorted(open_)
    assert p["hours"] == sum(plan.hours_left(k, f[k]) for k in open_) == sum(t["hours"] for t in p["tasks"])
    names = [t["product"] for t in p["tasks"]]
    for later, before in plan.AFTER.items():
        assert all(names.index(b) < names.index(later) for b in before if later in names and b in names), later
    assert p["fits"] and p["tasks"][0]["from"] == "2027-01-15" and p["end"] == p["tasks"][-1]["to"]
    slow = plan.summary(s["checks"], f, {}, DAY, dt.date(2027, 3, 31), 1)
    assert not slow["fits"] and slow["needed_per_week"] == round(p["hours"] / (75 / 7), 1)
    decided = plan.summary(s["checks"], f, {k: {"state": "ok"} for k in open_}, DAY, None, 8)
    assert decided["tasks"] == [] and decided["hours"] == 0


# ---------------------------------------------------------------- the application
def test_languages_have_the_same_keys_and_places():
    all_ = {lang: json.loads((LOCALES / f"{lang}.json").read_text("utf-8")) for lang in LANGS}
    assert set(all_["ja"]) == set(all_["zh"]) == set(all_["en"])
    for key, text in all_["ja"].items():
        assert {frozenset(re.findall(r"\{(\w+)\}", all_[lang][key])) for lang in LANGS} == {frozenset(re.findall(r"\{(\w+)\}", text))}, key
    used = set(re.findall(r'\bt\("([a-z_]+\.[a-z_0-9]+)"', (HERE.parent / "hoshicheck" / "static" / "app.js").read_text("utf-8")))
    assert not used - set(i18n.bundle("ja", LOCALES))


def test_a_new_assessment_from_start_to_end(client):
    pid = client.post("/api/projects", json={"name": "甲社"}).json()["id"]
    assert client.get(f"/api/projects/{pid}").json()["papers"] == 0
    client.put(f"/api/projects/{pid}", json={"base": "2027-01-15", "target": "2027-03-31", "hours": 6, "about": {"company": "甲社", "unit": "法人全体"}, "scope": {"1": "a. 法人全体", "99": "x"}})
    for name, text in (("規程.md", REGULATION.format(who="全員", length=8, guard="10回間違えたらロックする")), ("台帳.csv", "番号,製造元,OS\nPC-1,甲,Windows 11 Pro 25H2\n")):
        assert client.post(f"/api/projects/{pid}/papers", files={"file": (name, text.encode())}).status_code == 200
    seen = client.get(f"/api/projects/{pid}/papers").json()
    assert {p["name"]: bool(p["used"]) for p in seen["papers"]} == {"規程.md": True, "台帳.csv": True}
    one = client.get(f"/api/projects/{pid}/checks/4-1-5-3①").json()
    assert one["found"]["status"] == "met" and one["drafts"] == {"73": "規程第3条"} or "第3条" in one["drafts"]["73"]
    assert client.post(f"/api/projects/{pid}/accept").json()["filled"] > 0
    client.put(f"/api/projects/{pid}/checks/4-1-5-3①", json={"state": "ok"})
    client.put(f"/api/projects/{pid}/checks/3-1-1-2①", json={"state": "out", "reason": "サーバを持っていない"})
    book = openpyxl.load_workbook(io.BytesIO(client.get(f"/api/projects/{pid}/sheet.xlsx").content))
    s = official.bundled()
    sheet = book[s["sheet"]]
    row = next(c["row"] for c in CHECKS if c["key"] == "4-1-5-3①")
    out = next(c["row"] for c in CHECKS if c["key"] == "3-1-1-2①")
    assert sheet[f"P{row}"].value == "適合" and "第3条" in sheet[f"R{row}"].value and sheet[f"L{out}"].value == "○" and sheet[f"M{out}"].value == "サーバを持っていない" and sheet["P2"].value == "甲社"
    assert sheet["P8"].value is None and sheet["P15"].value is None and book[s["scope_sheet"]]["D3"].value == "a. 法人全体"          # signatures are for people
    for lang in LANGS:
        for name in ("plan", "clauses"):
            text = read_file("x.docx", client.get(f"/api/projects/{pid}/{name}.docx?lang={lang}").content)
            assert len(text) > 300 and not re.search(r"\b(?:plan|clause|why|need|product|state)\.[a-z_]+|\{\w+\}", text), (lang, name)
    lines = client.get(f"/api/projects/{pid}/evidence.csv").content.decode("utf-8-sig").splitlines()
    assert len(lines) == 3 and "4-1-5-3①" in lines[1] + lines[2] and re.search(r"[0-9a-f]{64}", lines[1])
    assert client.delete(f"/api/projects/{pid}").json()["ok"] and client.get(f"/api/projects/{pid}").status_code == 404


def test_bad_input_is_refused(client):
    for path, body in (("/api/projects/1", {"base": "tomorrow"}), ("/api/projects/1", {"target": "2027-13-01"}), ("/api/projects/1/checks/1-2-1-1①", {"state": "yes"}), ("/api/projects/1/checks/1-2-1-1①", {"due": "soon"})):
        assert client.put(path, json=body).json()["error"]["code"] == "bad_input", (path, body)
    assert client.put("/api/projects/1/checks/9-9-9-9①", json={"state": "ok"}).status_code == 404 and client.get("/api/projects/77").status_code == 404
    assert client.post("/api/projects", json={"name": "  "}).json()["error"]["code"] == "bad_input"
    for name, raw, code in (("x.exe", b"MZ", "doc_type"), ("x.json", b"{}", "pc_unknown"), ("x.docx", b"no", "doc_broken"), ("x.txt", b"", "doc_empty")):
        assert client.post("/api/projects/1/papers", files={"file": (name, raw)}).json()["error"]["code"] == code, name
    before = {p["name"] for p in client.get("/api/projects/1/papers").json()["papers"]}
    client.post("/api/projects/1/papers", files={"file": ("../../evil.md", "# 規程\n第1条（甲）乙とする。".encode())})
    assert {p["name"] for p in client.get("/api/projects/1/papers").json()["papers"]} - before == {"evil.md"}


def test_answers_given_at_the_same_moment_are_all_kept(client):
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda x: client.put("/api/projects/1/checks/1-2-3-1①", json=x), [{"memo": "甲"}, {"owner": "乙"}, {"state": "ng"}, {"due": "2027-02-01"}, {"answers": {"23": "丙"}}] * 3))
    a = client.get("/api/projects/1/checks/1-2-3-1①").json()["answer"]
    assert (a["memo"], a["owner"], a["state"], a["due"], a["answers"]) == ("甲", "乙", "ng", "2027-02-01", {"23": "丙"})


def test_the_fingerprint_of_the_signed_pdf(client):
    pdf = b"%PDF-1.7 signed"
    sha = client.post("/api/projects/1/sealed", files={"file": ("署名済み.pdf", pdf)}).json()["sha"]
    assert sha == hashlib.sha256(pdf).hexdigest()
    assert client.post("/api/projects/1/sealed/check", files={"file": ("a.pdf", pdf)}).json()["match"]["name"] == "署名済み.pdf"
    assert client.post("/api/projects/1/sealed/check", files={"file": ("a.pdf", pdf + b" ")}).json()["match"] is None
    assert client.post("/api/projects/1/sealed", files={"file": ("a.txt", b"hello")}).json()["error"]["code"] == "seal_pdf"
    assert not list((client.app.state.desk.folder / "files").rglob("*.pdf"))           # the PDF itself is not kept


def test_savings_count_what_people_did_not_what_they_looked_at(client):
    def counted():
        return {r["feature"]: r["count"] for r in client.get("/core/savings").json()["rows"]}
    client.get("/api/projects/1/review")
    client.get("/api/projects/1/plan")
    assert counted() == {}
    for _ in range(2):          # twice the same is still one
        client.post("/api/projects/1/review")
        client.get("/api/projects/1/plan.docx")
        client.put("/api/projects/1/checks/1-2-3-1①", json={"state": "ng"})
    assert counted() == {"sheet_reviewed": 1, "plan_written": 1, "check_evidence": 1}


def test_samples_can_be_removed_and_come_back(client):
    client.delete("/api/samples")
    assert client.get("/api/projects").json() == []
    client.post("/api/samples")
    assert [p["sample"] for p in client.get("/api/projects").json()] == [True]


def test_the_files_for_other_pcs(client):
    z = zipfile.ZipFile(io.BytesIO(client.get("/api/pc_check.zip").content))
    assert sorted(z.namelist()) == ["pc_check/pc_check.bat", "pc_check/pc_check.ps1"] and z.read("pc_check/pc_check.ps1").startswith(b"\xef\xbb\xbf")        # Windows PowerShell needs the mark


# ---------------------------------------------------------------- AI
@pytest.fixture
def ask(home, model):
    core, desk = Core("hoshicheck"), Desk()
    core.runtime.start(model("qwen3.5-2b"))
    yield Ask(core, desk)
    core.close()


def test_the_ai_can_only_show_what_stands_in_a_paper(ask, monkeypatch):
    out = ask.read(1, "7-1-1-1①")
    assert out["quotes"] and out["dropped"] == 0 and out["place"] == "local"
    texts = {str(p["id"]): p["text"] for p in ask.desk.papers(1, text=True)}
    assert all(re.sub(r"[\s|]", "", q["text"])[:12] in re.sub(r"[\s|]", "", texts[q["doc_id"]]) or "：" in q["text"] for q in out["quotes"])
    assert ask.desk.answers(1)["7-1-1-1①"]["hint"] == out and ask.desk.answers(1)["7-1-1-1①"]["state"] == ""            # a hint is no decision


def test_an_invented_quote_is_dropped(home, model, monkeypatch):
    monkeypatch.setenv("FAKE_LLAMA", "wrong")
    core, desk = Core("hoshicheck"), Desk()
    core.runtime.start(model("qwen3.5-2b"))
    try:
        ask = Ask(core, desk)
        out = ask.read(1, "7-1-1-1①")
        assert out["quotes"] == [] and out["dropped"] == 1
        last = list(ask.clause(1, "6-1-1-2②"))[-1]
        assert last["type"] == "checked" and [n["number"] for n in last["unknown_numbers"]] == ["99"]
    finally:
        core.close()


def test_a_reply_that_was_cut_off():
    assert _reply('{"quotes": [{"n": 1, "text": "一つ目\\"文"}, {"n": 2, "text": "二つ目が途中で') == {"quotes": [{"n": 1, "text": '一つ目"文'}], "missing": []}
    for text in ("", "だめ", '{"quotes": [{"n": 1, "text": "途中'):
        with pytest.raises(AIError) as e:
            _reply(text)
        assert e.value.code == "model_error"


def test_quotes_are_shown_as_written():
    source = "wikiの「体制と連絡先」を3人で見た。人も番号も\n変わりなし。次は来年。"
    assert _as_written("wiki の「体制と連絡先」を 3 人で見た。人も番号も変わりなし", source) == "wikiの「体制と連絡先」を3人で見た。人も番号も 変わりなし。"
    assert _as_written("ない文", source) == "ない文"


def test_reading_everything_that_is_open(ask):
    monkey = [k for k, f in ask.desk.findings(1).items() if f["status"] != "met" and ask.desk.answers(1).get(k, {}).get("state", "") in ("", "ng")]
    ask.read_open(1)
    with pytest.raises(AIError):
        ask.read_open(1)
    for _ in range(600):
        if ask.progress["state"] != "running":
            break
        time.sleep(.1)
    assert ask.progress["state"] == "done" and ask.progress["done"] == ask.progress["total"] == len(monkey)


def test_without_ai_everything_else_works(client):
    events = [json.loads(x) for x in client.post("/api/projects/1/checks/7-1-1-1①/read", json={}).text.splitlines()]
    assert events[-1]["type"] == "error" and events[-1]["code"] in ("no_model", "engine_none")
    assert client.post("/api/projects/1/read").json()["error"]["code"] == "no_model"
    assert json.loads(client.post("/api/projects/1/plan/report", json={}).text.splitlines()[-1])["type"] == "no_ai"
    assert client.get("/api/projects/1/review").json()["points"] and client.get("/api/projects/1/plan").json()["tasks"]


def test_nothing_confidential_leaves_the_pc(client, api):
    core = client.app.state.core
    core.settings.update({"engine": "auto", "external_max": "internal", "confirm_external": False, "provider": "openai", "provider_url": api.url, "provider_model": "fake-1"})
    from ai_core import keys
    keys.save("openai", "sk-test-1234567890")
    desk = client.app.state.desk
    for p in desk.papers(1):
        desk.paper_level(1, p["id"], "confidential")
    for path in ("checks/7-1-1-1①/read", "checks/6-1-1-2②/clause"):
        client.post(f"/api/projects/1/{path}", json={"confirmed": True})
    assert api.requests == []


# ---------------------------------------------------------------- the other programs
def test_only_this_pc_is_contacted(home):
    for url in ("http://example.com/mcp", "https://127.0.0.1:1/mcp", "http://127.0.0.1.example.com/mcp", "http://[::1]/mcp"):
        with pytest.raises(AIError) as e:
            connect.Client(url)
        assert e.value.code == "connect_refused"
    registry.register("shirubase", "http://192.168.0.9:8767/mcp", [])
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
    pid = desk.new_project("甲")["id"]
    assert {a["app"]: a["running"] for a in connect.apps()} == {"shirubase": True, "macrorescue": True, "localmind": False, "helpdesk": False}
    assert connect.fetch(desk, pid, "shirubase")["papers"] >= 2
    papers = desk.papers(pid, text=True)
    assert all(p["source"] == "shirubase" for p in papers) and any("第" in p["text"] and "条" in p["text"] for p in papers)
    assert any(f["evidence"] for f in desk.findings(pid).values())
    count = connect.fetch(desk, pid, "macrorescue")["papers"]
    again = connect.fetch(desk, pid, "macrorescue")["papers"]
    assert count == again and sum(p["source"] == "macrorescue" for p in desk.papers(pid)) == count
    if count:
        assert "says_no" in [w[0] for w in desk.findings(pid)["4-1-6-1①"]["why"]] or desk.findings(pid)["4-1-6-1①"]["status"] != "met"


def test_what_this_program_tells_others(client):
    def call(tool, **arguments):
        r = client.post("/mcp/", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": arguments}}, headers={"Accept": "application/json, text/event-stream"})
        result = r.json()["result"]
        data = result.get("structuredContent") or json.loads(result["content"][0]["text"])
        return data.get("result", data) if isinstance(data, dict) else data
    s = call("assessment_status")
    assert s["checks"] == 107 and s["met"] + s["not_met"] + s["not_applicable"] + s["undecided"] == 107 and s["sample"]
    rows = call("open_checks", limit=5)
    assert len(rows) == 5 and set(rows[0]) == {"check", "title", "found", "missing"}
    assert "みなと台" not in json.dumps([s, rows], ensure_ascii=False)
    assert set(registry.all_apps()["hoshicheck"]) == {"url", "tools"}


def test_an_installed_copy_has_every_file():
    package = HERE.parent / "hoshicheck"
    patterns = tomllib.loads((HERE.parent / "pyproject.toml").read_text("utf-8"))["tool"]["setuptools"]["package-data"]["hoshicheck"]
    packed = {f for p in patterns for f in package.glob(p)}
    assert not {f.name for f in package.rglob("*") if f.is_file() and f.suffix not in (".py", ".pyc")} - {f.name for f in packed}


def test_the_sample_files_are_made_by_the_script(tmp_path, monkeypatch):
    import make_samples
    kept = {p.name: read_file(p.name, p.read_bytes()) if p.suffix != ".json" else p.read_text("utf-8") for p in (SAMPLES / "files").iterdir()}
    monkeypatch.setattr(make_samples, "OUT", tmp_path)
    monkeypatch.setattr(make_samples, "FILES", tmp_path / "files")
    make_samples.main()
    new = {p.name: read_file(p.name, p.read_bytes()) if p.suffix != ".json" else p.read_text("utf-8") for p in (tmp_path / "files").iterdir()}
    assert new == kept and (tmp_path / "project.json").read_text("utf-8") == (SAMPLES / "project.json").read_text("utf-8")
    shutil.rmtree(tmp_path)


def test_texts_for_the_files(home):
    t = {lang: export.T(lang) for lang in LANGS}
    assert t["ja"].why("old", {"day": "2025-12-05", "days": 406}) == "最後の実施が2025年12月5日で、406日前"
    assert t["en"].why("missing", {"items": ["back", "last"]}).startswith("missing: ") and "，" not in t["en"].why("missing", {"items": ["back", "last"]})
