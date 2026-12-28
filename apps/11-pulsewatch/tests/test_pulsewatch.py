"""What counts here: is a stop noticed, is the right change put first, and does nobody call a guess a fact. The little shop is really broken for it."""
import http.server
import json
import re
import socket
import sys
import threading
import time
import zipfile
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ai_core import keys
from ai_core.errors import AIError
from pulsewatch import ai, alert, cause, check, report
from pulsewatch.app import create_app
from pulsewatch.check import Result
from pulsewatch.desk import Desk, compare, read_settings, say

ROOT = Path(__file__).resolve().parents[1]
T0 = datetime(2026, 11, 5, 14, 0)


@pytest.fixture
def desk(home):
    d = Desk()
    d.remove_samples()
    yield d
    d.close()


@pytest.fixture
def site():
    """A page on this PC whose answer the test decides."""
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            s = self.server
            s.seen.append(dict(self.headers) | {"path": self.path, "method": self.command})
            time.sleep(s.wait)
            self.send_response(s.code)
            for k, v in s.head.items():
                self.send_header(k, v)
            self.end_headers()
            try:
                self.wfile.write(s.body)
            except OSError:
                pass
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    s.code, s.head, s.body, s.wait, s.seen = 200, {"Content-Type": "text/html"}, b"<h1>welcome</h1>", 0, []
    s.url = f"http://127.0.0.1:{s.server_port}/"
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()
    s.server_close()


def add(desk, name="web", needs=(), system="", every=60, **more):
    return desk.save({"name": name, "kind": "http", "target": "http://127.0.0.1:9/", "needs": list(needs), "system": system, "every": every, **more})


def feed(desk, mid, *results, start=None, step=60):
    at = start or time.time() - 3600
    for r in results:
        desk.take(desk.monitor(mid), r if isinstance(r, Result) else {"up": Result("up", ms=50), "down": Result("down", "http_5xx", 50, 500, "boom"), "slow": Result("slow", "slow", 4000)}[r], at)
        at += step
    return at


# ---------------------------------------------------------------- looking
def test_a_page_that_answers_and_what_it_says_about_itself(site):
    assert check.look("http", site.url).status == "up"
    assert site.seen[0]["User-Agent"] == "PulseWatch/0.1" and site.seen[0]["method"] == "GET" and "Cookie" not in site.seen[0]
    site.head, site.body = {"Content-Type": "application/json"}, b'{"version": "1.4.2", "disk_used_percent": 63, "requests_per_minute": 120, "x": 1}'
    assert check.look("http", site.url).facts == {"version": "1.4.2", "disk": 63.0, "traffic": 120.0}
    site.body = b'{"version": {"a": 1}, "disk_used_percent": true, "requests_per_minute": -4}'
    assert check.look("http", site.url).facts == {}


@pytest.mark.parametrize("code, body, symptom", [(500, b"<title>Oops</title><p>database gone</p>", "http_5xx"), (404, b"no", "http_4xx"), (200, b"other", "keyword_missing")])
def test_kinds_of_failure(site, code, body, symptom):
    site.code, site.body = code, body
    r = check.look("http", site.url, keyword="welcome")
    assert (r.status, r.symptom) == ("down", symptom)
    assert symptom != "http_5xx" or r.text == "Oops database gone"


def test_slow_hanging_and_closed(site):
    site.wait = .3
    assert check.look("http", site.url, slow_ms=200).status == "slow"
    site.wait = 3
    t = time.time()
    assert check.look("http", site.url, timeout=1).symptom == "timeout" and time.time() - t < 2
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        closed = s.getsockname()[1]
    assert check.look("tcp", f"127.0.0.1:{closed}").symptom == "connect_failed"
    assert check.look("tcp", f"127.0.0.1:{site.server_port}").status == "up"


def test_redirects_are_followed_five_times_and_never_to_a_forbidden_place(site):
    site.code, site.head = 302, {"Location": "/again"}
    assert check.look("http", site.url).symptom == "bad_response" and len(site.seen) == check.MAX_HOPS + 1
    site.head = {"Location": "http://169.254.169.254/latest/meta-data"}
    assert check.look("http", site.url).text == "address_refused"
    site.head = {"Location": "file:///etc/passwd"}
    assert check.look("http", site.url).status == "down"


def test_a_page_without_end_does_not_fill_the_memory(site):
    site.body = b"a" * 3_000_000
    assert check.look("http", site.url).status == "up"


def test_an_error_text_keeps_no_secrets():
    text = check.clean("<b>fail</b> postgres://app:geheim99@db/x password=hunter22, mail taro@example.jp")
    assert "geheim99" not in text and "hunter22" not in text and "taro@example.jp" not in text and "fail" in text


@pytest.mark.parametrize("address", ["169.254.169.254", "0.0.0.0", "224.0.0.1", "::ffff:169.254.169.254", "fe80::1"])
def test_places_that_are_never_looked_at(address):
    with pytest.raises(AIError):
        check.place(address)


@pytest.mark.parametrize("kind, target", [("http", "ftp://a/"), ("http", "http://user:pw@example.jp/"), ("http", "example.jp"), ("http", "http://a b/"), ("tcp", "example.jp"), ("tcp", "example.jp:99999"), ("tcp", "a:1/x")])
def test_addresses_that_are_none(kind, target):
    with pytest.raises(AIError):
        check.split(kind, target)


# ---------------------------------------------------------------- what may be watched
def test_the_limits_for_a_new_address(desk):
    new = {"name": "x", "kind": "http", "target": "http://1.1.1.1/", "every": 60}
    for change, code in (({}, "not_confirmed"), ({"mine": True, "every": 59}, "too_often"), ({"target": "http://127.0.0.1/", "every": 4}, "too_often"), ({"target": "http://10.0.0.5/", "mine": True, "every": 29}, "too_often"),
                         ({"target": "http://169.254.169.254/", "mine": True}, "address_refused"), ({"name": " "}, "name_missing"), ({"target": "http://127.0.0.1/", "files": ["/no/such/file"]}, "file_missing"), ({"target": "http://127.0.0.1/", "files": ["\\\\server\\share\\a.ini"]}, "file_missing")):
        with pytest.raises(AIError) as e:
            desk.save(new | change)
        assert e.value.code == code
    assert desk.save(new | {"target": "http://127.0.0.1/", "every": 5})
    with pytest.raises(AIError) as e:
        desk.save(new | {"target": "http://127.0.0.1/"})
    assert e.value.code == "name_twice"


# ---------------------------------------------------------------- when is it an outage?
def test_one_failure_is_none_and_two_are(desk):
    m = add(desk)
    at = feed(desk, m, "up", "down", "up")
    assert desk.incidents() == []
    feed(desk, m, "down", "down", "down", "up", start=at)
    i, = desk.incidents()
    assert i["start"] == at and i["told"] == at + 60 and i["end"] == at + 180 and i["state"] == "ended"          # it began with the first failure, not with the message


def test_slow_only_after_three_in_a_row(desk):
    m = add(desk)
    at = feed(desk, m, "up", "slow", "slow", "up")
    assert not desk.incidents()
    feed(desk, m, "slow", "slow", "slow", start=at)
    assert desk.incidents()[0]["members"][0]["status"] == "slow" and desk.incidents()[0]["start"] == at


def test_what_stops_together_is_one_outage_and_the_root_is_named(desk):
    db = add(desk, "db")
    web = add(desk, "web", needs=[db])
    other = add(desk, "other")
    at = feed(desk, web, "up", "down", "down")
    feed(desk, db, "up", "down", "down", start=at - 170)
    feed(desk, other, "up", "down", "down", start=at - 170)
    both = next(i for i in desk.incidents() if len(i["members"]) == 2)
    assert len(desk.incidents()) == 2
    back = desk.look_back(both["id"], report.words)
    assert [x["name"] for x in back["chain"]] == ["web", "db"] and back["root"]["name"] == "db"
    feed(desk, web, "up", start=at)
    assert desk.incident(both["id"])["end"] is None          # the other half is still down
    feed(desk, db, "up", start=at + 5)
    assert desk.incident(both["id"])["end"]


def test_a_short_return_is_the_same_outage(desk):
    m = add(desk)
    at = feed(desk, m, "up", "down", "down", "up", "down", "down")
    assert len(desk.incidents()) == 1 and desk.incidents()[0]["end"] is None
    feed(desk, m, "up", start=at)
    feed(desk, m, "down", "down", start=at + 1200)
    assert len(desk.incidents()) == 2


def test_deleting_and_pausing_end_an_outage(desk):
    m = add(desk)
    feed(desk, m, "down", "down")
    desk.pause(m, True)
    assert desk.incidents()[0]["end"]
    desk.remove(m)
    assert desk.monitors() == [] and len(desk.incidents()) == 1


def test_the_time_in_which_the_program_was_closed_is_not_counted_as_running(desk):
    m = add(desk)
    feed(desk, m, "up", "up", start=time.time() - 7200)
    desk.close()
    again = Desk()
    again.tick = lambda now: None
    again.start()
    assert again.states[m]["blind"] and [b for b in again.bars(m)[-1:]] == [None]
    again.close()


def test_a_job_that_does_not_report(desk):
    m = desk.save({"name": "backup", "kind": "beat", "every": 60, "timeout": 1})
    with pytest.raises(AIError):
        desk.beat("wrong")
    desk.beat(desk.monitor(m)["token"])
    desk._busy.add(m)
    desk._look(desk.monitor(m))
    assert desk.states[m]["status"] == "up"
    desk.states[m]["beat"] = time.time() - 100
    for _ in range(2):
        desk._look(desk.monitor(m))
    assert desk.incidents()[0]["members"][0]["symptom"] == "beat_missing"


# ---------------------------------------------------------------- changes that nobody wrote down
def test_version_disk_and_traffic_are_noticed(desk):
    m = add(desk)
    r = lambda **f: Result("up", ms=5, facts=f)          # noqa: E731
    feed(desk, m, *[r(version="1", disk=70, traffic=50)] * 6, r(version="2", disk=91, traffic=900), r(version="2", disk=89, traffic=800), r(version="2", disk=60, traffic=55))
    assert [c["code"] for c in reversed(desk.changes())] == ["version", "disk", "traffic", "disk_down", "traffic_down"]
    v = next(c for c in desk.changes() if c["code"] == "version")
    assert v["params"]["from"] == "1" and v["at"] < v["params"]["until"]          # some time between two looks


def test_the_end_of_a_certificate_is_told_step_by_step_and_once(desk):
    m, now = add(desk), time.time()
    end = now + 20 * 86400
    for day in (0, 5, 7, 7.1, 14, 18, 19.5, 20.1):
        desk.take(desk.monitor(m), Result("up", cert=end), now + day * 86400)
    assert [c["code"] for c in reversed(desk.changes())] == ["cert_soon", "cert_soon", "cert_soon", "cert_soon", "cert_over"]
    desk.take(desk.monitor(m), Result("up", cert=end + 9e6), now + 21 * 86400)
    assert desk.changes()[0]["code"] == "cert_new"


@pytest.mark.parametrize("name, a, b", [("a.json", '{"db": {"port": 5432, "password": "alt"}}', '{"db": {"port": 5433, "password": "neu"}}'), ("a.ini", "[db]\nport = 5432\npassword=alt\n", "[db]\nport = 5433\npassword=neu\n"), ("a.conf", "db.port 5432;\npassword alt;\n", "db.port 5433;\npassword neu;\n")])
def test_settings_files_show_what_changed_but_no_password(tmp_path, name, a, b):
    f = tmp_path / name
    f.write_text(a)
    old = read_settings(f)
    f.write_text(b)
    found = compare(old, read_settings(f))
    assert "alt" not in json.dumps(found) + json.dumps(old) and "neu" not in json.dumps(found)
    if name != "a.conf":
        assert {(d["key"], d["from"], d["to"]) for d in found} == {("db.port", "5432", "5433"), ("db.password", "****", "****")}


# ---------------------------------------------------------------- which change was it?
def judged(symptom, error, *changes, service="web", depends=None, past=()):
    return cause.judge({"service": service, "started_at": T0, "symptom": symptom, "text": error}, [{"id": n, "at": T0 - timedelta(minutes=m), "kind": k, "target": t, "text": x} for n, (m, k, t, x) in enumerate(changes, 1)], depends or {"web": ["db"], "db": [], "mail": []}, list(past))


def test_the_last_change_is_not_always_the_cause():
    r = judged("http_5xx", "No space left on device", (600, "disk", "web", "使用率 96%"), (5, "deploy", "web", "v2 リリース"))
    assert r["found"] and r["candidates"][0]["id"] == 1 and any(w["code"] == "error_says" for w in r["candidates"][0]["why"])


def test_a_setting_that_waited_for_the_restart():
    r = judged("timeout", "remaining connection slots are reserved", (3000, "config", "web", "接続プールの上限を20→200に。反映は次の再起動のとき"), (10, "os", "web", "再起動"))
    assert r["candidates"][0]["id"] == 1 and any(w["code"] == "woke_up" for w in r["candidates"][0]["why"])


def test_harmless_and_foreign_changes_are_no_answer():
    r = judged("connect_failed", "", (3, "config", "mail", "署名を変更"), (2000, "other", "", "バナー画像を差し替え"))
    assert not r["found"] and r["looked_at"] == 2
    assert not judged("http_5xx", "")["found"]


def test_what_came_after_the_stop_is_no_cause():
    r = judged("http_5xx", "", (-10, "deploy", "web", "前の版に戻した"))
    assert r["candidates"] == []


def test_similar_needs_more_than_the_same_effect():
    past = [{"id": 1, "service": "web", "symptom": "http_5xx", "text": "No space left", "cause_kind": "disk", "cause": "ログでディスクが満杯", "fix": "消した"}, {"id": 2, "service": "web", "symptom": "http_5xx", "text": "", "cause_kind": "deploy", "cause": "版の誤り", "fix": "戻した"}]
    f = {"service": "web", "symptom": "http_5xx", "text": "ENOSPC no space left on device", "changed": "使用率 100%"}
    assert [s["id"] for s in cause.similar(f, past, "disk")] == [1]


def test_the_measured_share_does_not_get_worse():
    """The numbers of the README. b was never looked at while the rules were written."""
    sys.path.insert(0, str(ROOT / "scripts"))
    from quality import score
    b = score(ROOT / "tests/records/b.json")
    assert (b["first"], b["first3"], b["with_cause"]) == (31, 36, 40) and b["last_change_first"] == 13 and b["said_nothing_found"] == 5


# ---------------------------------------------------------------- the little shop, really broken
def wait_for(what, seconds=40):
    end = time.time() + seconds
    while time.time() < end:
        got = what()
        if got:
            return got
        time.sleep(.3)
    raise AssertionError("did not happen in time")


@pytest.mark.parametrize("scene, symptom, code, kind", [("deploy", "http_5xx", "version", "deploy"), ("config", "http_5xx", "setting", "config"), ("cert", "tls_error", "cert_over", "cert"), ("disk", "http_5xx", "disk", "disk"), ("traffic", "slow", "traffic", "traffic"), ("partner", "connect_failed", None, None), ("stop", "connect_failed", None, None), ("slow", "slow", None, None)])
def test_every_button_of_the_sample(home, scene, symptom, code, kind):
    d = Desk()
    d.start()
    try:
        wait_for(lambda: all(d.states[m["id"]].get("status") == "up" for m in d.monitors()))
        time.sleep(3)
        d.play(scene)
        mine = lambda: [i for i in d.incidents() if not i["sample"]]          # noqa: E731
        i = wait_for(mine)[0]
        if scene == "partner":
            wait_for(lambda: len(mine()[0]["members"]) >= 2)
        back = d.look_back(i["id"], report.words)
        assert back["root"]["symptom"] == symptom
        if code:
            assert back["found"] and back["candidates"][0]["change"]["code"] == code, [(c["points"], report.words(c["change"])) for c in back["candidates"]]
            assert back["similar"][0]["case"]["cause"]["kind"] == kind
        else:
            assert not back["found"], [(c["points"], report.words(c["change"])) for c in back["candidates"]]
        assert scene != "partner" or [say(x["name"]) for x in back["chain"]][-1] == "在庫API"
        assert i["told"] - i["start"] < 12
        d.play("restore")
        wait_for(lambda: mine()[0]["end"])
        if scene in ("deploy", "config"):          # it was put back, and then it worked: the strongest hint of all
            back = d.look_back(i["id"], report.words)
            assert back["candidates"][0]["change"]["code"] == code and any(w["code"] == "undone_cured" for w in back["candidates"][0]["why"])
    finally:
        d.close()


# ---------------------------------------------------------------- reports
@pytest.fixture
def stopped(desk):
    db = add(desk, "受注DB")
    m = add(desk, "受注サイト", needs=[db])
    start = time.time() - 1800
    feed(desk, m, "up", start=start - 60)
    desk.write_change("deploy", "v2.0 を出した", "受注サイト", start - 30)
    feed(desk, m, *[Result("down", "http_5xx", 40, 500, "KeyError: rate")] * 5, "up", start=start)
    return desk, desk.incidents()[0]["id"]


def test_a_guess_is_called_a_guess_until_somebody_has_checked(stopped):
    desk, iid = stopped
    i, back = report.look(desk, iid)
    text = report.inner(i, back)
    assert "■ 原因（推測。まだ確認していません）" in text and "可能性があります" in text and "そう考えた根拠：" in text and "v2.0 を出した" in text
    assert [c["code"] for c in report.check("inner", text + "\n原因は、新しい版でした。", i, back)].count("firm") == 1 and not [c for c in report.check("inner", text, i, back) if c["code"] == "firm"]
    desk.edit(iid, cause_={"confirmed": True, "id": back["candidates"][0]["id"], "kind": "deploy", "text": "料金の設定を足し忘れた"})
    i, back = report.look(desk, iid)
    text = report.inner(i, back)
    assert "■ 原因（人が確認済み）\n料金の設定を足し忘れた" in text and "推測" not in text


def test_nothing_found_is_said_in_these_words(desk):
    m = add(desk, "x")
    feed(desk, m, "up", "down", "down")
    i, back = report.look(desk, desk.incidents()[0]["id"])
    assert "見つかりませんでした。" in report.inner(i, back)


def test_the_notice_for_customers_is_checked(stopped):
    desk, iid = stopped
    desk.edit(iid, facts={"affect": "ご注文ができませんでした。", "contact": "受付 窓口"})
    i, back = report.look(desk, iid)
    text = report.notice(i, back)
    assert "復旧のお知らせ" in text and report.check("notice", text, i, back) == [] and "KeyError" not in text
    codes = {c["code"] for c in report.check("notice", text + "\n原因はサーバー 192.0.2.4 の KeyError: rate でした。3,500人に影響。", i, back)}
    assert codes == {"firm", "place", "inside", "jargon", "numbers"}


def test_word_file(stopped):
    desk, iid = stopped
    i, back = report.look(desk, iid)
    z = zipfile.ZipFile(BytesIO(report.word("inner", report.inner(i, back), i, back)))
    xml = z.read("word/document.xml").decode()
    assert "付録：止まる前の7日間の変化" in xml and "確率ではありません" in xml


def test_a_confirmed_cause_helps_the_next_time(stopped):
    desk, iid = stopped
    back = desk.look_back(iid, report.words)
    desk.edit(iid, facts={"fix": "前の版に戻した"}, cause_={"confirmed": True, "id": back["candidates"][0]["id"], "kind": "deploy", "text": "設定の足し忘れ"})
    m = desk.monitors()[1]["id"]
    now = time.time() - 60
    desk.write_change("deploy", "v2.1 を出した", "受注サイト", now - 20)
    feed(desk, m, "down", "down", start=now, step=20)
    back = desk.look_back(desk.incidents()[0]["id"], report.words)
    assert back["similar"][0]["id"] == iid and any(w["code"] == "seen_before" for w in back["candidates"][0]["why"])


# ---------------------------------------------------------------- AI answers that are not shown
@pytest.mark.parametrize("answer, dropped", [
    ({"pick": 2, "why": "止まる直前の変化なので、可能性があります[2]。", "look": ["設定"]}, ""), ({"pick": 0, "why": "合う変化はありません[1]。", "look": []}, ""),
    ({"pick": 1, "why": "可能性があります[1]。", "look": []}, "source"), ({"pick": 2, "why": "可能性があります[9]。", "look": []}, "source"), ({"pick": 2, "why": "可能性があります。", "look": []}, "no_source"),
    ({"pick": 2, "why": "5000人が使った可能性があります[2]。", "look": []}, "number"), ({"pick": 2, "why": "これが原因です。[2]", "look": []}, "firm"), ("nonsense", "json")])
def test_which_answers_are_thrown_away(answer, dropped):
    text = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)
    assert ai.judge_answer(text, ["[1] 【症状】x", "[2] 【変化】v2 を出した"], {2: {}})["dropped"] == dropped


def test_polishing_may_lose_nothing():
    draft = "■ 原因（推測。まだ確認していません）\n11月5日 14:00:00 に止まりました。可能性があります。"
    assert ai.compare(draft + "以上です。", draft)["ok"]
    bad = ai.compare("■ 原因\n11月5日 15:00:00 に止まりました。12人です。", draft)
    assert not bad["ok"] and "推測" in bad["firmer"] and bad["new_numbers"]


# ---------------------------------------------------------------- the web interface
@pytest.fixture
def web(home):
    app = create_app(autostart=False)
    app.state.desk.remove_samples()
    with TestClient(app, base_url="http://127.0.0.1:8775") as c:
        c.desk = app.state.desk
        c.put("/core/settings", json={"setup_done": True, "engine": "none"})
        yield c


def test_the_whole_way_without_ai(web, site):
    r = web.post("/api/look", json={"name": "x", "kind": "http", "target": site.url}).json()
    assert r["status"] == "up" and r["place"] == "this_pc"
    mid = web.post("/api/monitors", json={"name": "店", "kind": "http", "target": site.url, "every": 5, "retries": 0}).json()["id"]
    wait_for(lambda: web.get("/api/now").json()["monitors"][0]["status"] == "up")
    assert web.post("/api/changes?by=hook", json={"kind": "deploy", "target": "店", "text": "v9"}).status_code == 200
    site.code = 500
    i = wait_for(lambda: web.get("/api/now").json()["incidents"], 20)[0]
    assert i["guess"]["change"]["text"] == "v9" and i["guess"]["change"]["source"] == "hook"
    got = [json.loads(x) for x in web.post(f"/api/incidents/{i['id']}/guess", json={}).text.splitlines()]
    assert got[-1]["type"] == "error" and got[-1]["code"] == "engine_none"
    assert web.put(f"/api/incidents/{i['id']}", json={"state": "closed"}).json()["error"]["code"] == "still_stopped"
    assert web.get(f"/api/incidents/{i['id']}/papers/notice/word").json()["error"]["code"] == "not_approved"
    assert web.get(f"/api/incidents/{i['id']}/papers/inner/word").content[:2] == b"PK"
    full = web.put(f"/api/incidents/{i['id']}/cause", json={"id": i["guess"]["id"]}).json()
    assert full["incident"]["cause"]["confirmed"]
    assert {r["feature"] for r in web.get("/core/savings").json()["rows"]} == {"find_cause", "report_inner"}
    web.put(f"/api/incidents/{i['id']}/cause", json={"confirmed": False})
    assert {r["feature"] for r in web.get("/core/savings").json()["rows"]} == {"report_inner"}
    web.delete(f"/api/monitors/{mid}")
    assert web.get("/api/now").json()["monitors"] == []


def test_nobody_from_outside(web):
    assert web.get("/api/now", headers={"host": "evil.example"}).status_code == 403
    assert web.post("/api/changes", json={"text": "x"}, headers={"origin": "https://evil.example"}).status_code == 403


def test_a_saved_report_says_when_the_record_has_moved_on(web):
    m = add(web.desk, "a")
    feed(web.desk, m, "up", "down", "down")
    iid = web.desk.incidents()[0]["id"]
    assert not web.put(f"/api/incidents/{iid}/papers/inner", json={"text": "■ 概要\n直した"}).json()["stale"]
    assert web.put(f"/api/incidents/{iid}", json={"facts": {"affect": "全員"}}).status_code == 200
    p = web.get(f"/api/incidents/{iid}/papers/inner").json()
    assert p["stale"] and p["text"] == "■ 概要\n直した" and "全員" in web.delete(f"/api/incidents/{iid}/papers/inner").json()["text"]


def test_mcp_gives_no_addresses_and_no_error_texts(web):
    m = add(web.desk, "受注")
    feed(web.desk, m, "up", Result("down", "http_5xx", 1, 500, "geheimer Fehler"), Result("down", "http_5xx", 1, 500, "geheimer Fehler"))
    call = lambda n, **a: web.post("/mcp/", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": n, "arguments": a}}, headers={"accept": "application/json, text/event-stream"}).text          # noqa: E731
    text = call("system_status") + call("recent_outages")
    assert "受注" in text and "127.0.0.1" not in text and "geheim" not in text
    assert "error" not in call("write_change", kind="deploy", text="v3").lower() or web.get("/api/changes").json()["changes"][0]["text"] == "v3"


def test_the_message_to_a_chat(home, desk, monkeypatch):
    sent = []
    a = alert.Alert(ROOT / "pulsewatch/locales", desk)
    with pytest.raises(AIError):
        a.set("http://example.jp/hook")
    assert a.set("https://hooks.example.jp/secret-part", "en")["host"] == "hooks.example.jp" and "secret-part" not in json.dumps(a.state())
    monkeypatch.setattr(a, "send", sent.append)
    e = {"what": "stop", "id": 1, "name": "shop", "start": time.time(), "at": time.time(), "symptom": "timeout", "sample": False}
    a.tell(e)
    a.tell(e | {"sample": True})
    assert len(sent) == 1 and sent[0].startswith("[Stopped] shop: No answer in time")
    a.set("")
    assert not keys.load(alert.NAME)


def test_nothing_leaves_the_pc_even_with_an_api_key(home, api, stopped):
    from ai_core.core import Core
    core = Core("pulsewatch")
    keys.save("openai", "sk-test-000000000000")          # gitleaks:allow
    core.settings.update({"engine": "auto", "provider": "openai", "provider_model": "fake-1", "provider_url": api.url, "external_max": "internal", "confirm_external": False})
    desk, iid = stopped
    with pytest.raises(AIError):
        ai.Ask(core, desk).guess(iid)
    assert api.requests == []


# ---------------------------------------------------------------- languages
def test_the_three_languages_have_the_same_keys_and_places():
    files = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (ROOT / "pulsewatch/locales").glob("*.json")}
    assert set(files) == {"ja", "zh", "en"}
    for lang, texts in files.items():
        assert texts.keys() == files["ja"].keys(), lang
        for k, v in texts.items():
            assert v.strip() and sorted(set(re.findall(r"\{\w+\}", v))) == sorted(set(re.findall(r"\{\w+\}", files["ja"][k]))), (lang, k)
    assert not [k for k, v in files["en"].items() if re.search(r"[ぁ-んァ-ヶ一-龠]", v)] and not [k for k, v in files["zh"].items() if re.search(r"[ぁ-んァ-ヶ]", v)]
    sample = json.loads((ROOT / "pulsewatch/sample_data/samples.json").read_text(encoding="utf-8"))
    for x in [sample["system"], *(m["name"] for m in sample["monitors"]), *(p[k] for p in sample["past"] for k in ("cause", "fix", "prevent")), *(c["text"] for c in sample["changes"])]:
        assert set(x) == {"ja", "zh", "en"}


def test_every_code_has_its_words_and_no_text_stands_in_the_page():
    texts = json.loads((ROOT / "pulsewatch/locales/ja.json").read_text(encoding="utf-8"))
    code = (ROOT / "pulsewatch/cause.py").read_text(encoding="utf-8")
    used = {c for c in re.findall(r'(?<=, )"([a-z_]+)"(?=[,)])', "\n".join(x for x in code.splitlines() if "add(" in x and "why" not in x))} - set(cause.KINDS) - {"timeout"}
    for c in used | {"near", "before", "fit", "fit_weak", "big", "small_number", "rel_same", "rel_needed", "rel_likely", "rel_open", "rel_user", "rel_other", "near_now"}:
        assert f"why.{c}" in texts, c
    assert {"error_says", "woke_up", "undone_cured"} <= used
    for group, names in (("kind", cause.KINDS), ("symptom", check.SYMPTOMS), ("effect", check.SYMPTOMS), ("topic", cause._TOPIC)):
        assert all(f"{group}.{n}" in texts for n in names)
    for name in ("app.js", "index.html"):
        page = "\n".join(line.split("// ")[0] for line in (ROOT / "pulsewatch/static" / name).read_text(encoding="utf-8").splitlines())
        assert not re.search(r"[ぁ-んァ-ヶ一-龠]", page), name
