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
from pulsewatch.desk import SAMPLES, Desk, compare, read_settings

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
    text = check.clean("<b>fail</b> postgres://app:sesame99@db/x password=hunter22, mail tom.baker@brackenmoor.example")
    assert "sesame99" not in text and "hunter22" not in text and "tom.baker" not in text and "fail" in text


@pytest.mark.parametrize("address", ["169.254.169.254", "0.0.0.0", "224.0.0.1", "::ffff:169.254.169.254", "fe80::1"])
def test_places_that_are_never_looked_at(address):
    with pytest.raises(AIError):
        check.place(address)


@pytest.mark.parametrize("kind, target", [("http", "ftp://a/"), ("http", "http://user:pw@shop.example/"), ("http", "shop.example"), ("http", "http://a b/"), ("tcp", "shop.example"), ("tcp", "shop.example:99999"), ("tcp", "a:1/x")])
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


@pytest.mark.parametrize("name, a, b", [("a.json", '{"db": {"port": 5432, "password": "before"}}', '{"db": {"port": 5433, "password": "after"}}'), ("a.ini", "[db]\nport = 5432\npassword=before\n", "[db]\nport = 5433\npassword=after\n"), ("a.conf", "db.port 5432;\npassword before;\n", "db.port 5433;\npassword after;\n")])
def test_settings_files_show_what_changed_but_no_password(tmp_path, name, a, b):
    f = tmp_path / name
    f.write_text(a)
    old = read_settings(f)
    f.write_text(b)
    found = compare(old, read_settings(f))
    assert "before" not in json.dumps(found) + json.dumps(old) and "after" not in json.dumps(found)
    if name != "a.conf":
        assert {(d["key"], d["from"], d["to"]) for d in found} == {("db.port", "5432", "5433"), ("db.password", "****", "****")}


# ---------------------------------------------------------------- which change was it?
def judged(symptom, error, *changes, service="web", depends=None, past=()):
    return cause.judge({"service": service, "started_at": T0, "symptom": symptom, "text": error}, [{"id": n, "at": T0 - timedelta(minutes=m), "kind": k, "target": t, "text": x} for n, (m, k, t, x) in enumerate(changes, 1)], depends or {"web": ["db"], "db": [], "mail": []}, list(past))


def test_the_last_change_is_not_always_the_cause():
    for disk, release in (("Shop server disk 96% full", "Rolled out v2"), ("使用率 96%", "v2 リリース")):
        r = judged("http_5xx", "No space left on device", (600, "disk", "web", disk), (5, "deploy", "web", release))
        assert r["found"] and r["candidates"][0]["id"] == 1 and any(w["code"] == "error_says" for w in r["candidates"][0]["why"])


@pytest.mark.parametrize("setting, restart", [("Raised the connection pool from 20 to 200, takes effect at the next restart", "Restarted the web server"), ("接続プールの上限を20→200に。反映は次の再起動のとき", "再起動")])
def test_a_setting_that_waited_for_the_restart(setting, restart):
    r = judged("timeout", "remaining connection slots are reserved", (3000, "config", "web", setting), (10, "os", "web", restart))
    assert r["candidates"][0]["id"] == 1 and any(w["code"] == "woke_up" for w in r["candidates"][0]["why"])


def test_harmless_and_foreign_changes_are_no_answer():
    for mail, page in (("Changed the signature", "Swapped the banner picture"), ("署名を変更", "バナー画像を差し替え")):
        r = judged("connect_failed", "", (3, "config", "mail", mail), (2000, "other", "", page))
        assert not r["found"] and r["looked_at"] == 2
    assert not judged("http_5xx", "")["found"]


@pytest.mark.parametrize("error, change, topic", [
    ("certificate has expired", "renewed the cert on the shop", "cert"), ("NXDOMAIN shop.example", "moved the A record to the new host", "dns"), ("getaddrinfo ENOTFOUND files01", "let the old domain lapse", "dns"), ("There is not enough space on the disk", "logs on D: 97% full", "disk"),
    ("Login failed for user 'svc_shop'", "new pw for svc_shop", "login"), ("401 invalid_client", "API keys rotated", "login"), ("530 5.7.0 Authentication required", "locked out the old service account", "login"), ("License has expired", "licence for the label software runs out in March", "licence"),
    ("sorry, too many clients already", "cut the connection pool to 10", "many"), ("429 Too Many Requests", "rate limit on the API set to 60 a minute", "many"), ("java.lang.OutOfMemoryError", "heap down to 1 GB", "memory"), ("Lock wait timeout exceeded", "month end job holds a lock on orders", "lock"),
    ("no cipher suites in common", "TLS 1.0 and 1.1 switched off", "cipher"), ("552 5.3.4 Message size exceeds fixed limit", "attachment limit in Outlook now 10 MB", "size"), ("On battery power", "electrician working on the breaker board", "power"), ("No route to host", "firewall rules tidied", "route")])
def test_an_error_and_a_change_that_speak_of_the_same_thing(error, change, topic):
    assert topic in cause.topics(error) & cause.topics(change)


@pytest.mark.parametrize("text, stop, day", [          # written on Wednesday 4 November 2026 at 14:00
    ("provider maintenance on 5 November, 01:00-05:00", "2026-11-05T01:20", "2026-11-05"), ("Works at the exchange, night of 5th/6th", "2026-11-06T02:00", "2026-11-05"), ("cert valid until 08/11", "2026-11-08T00:10", "2026-11-08"), ("trial ends Nov 9", "2026-11-09T09:00", "2026-11-09"),
    ("new VAT codes from Monday", "2026-11-09T08:05", "2026-11-09"), ("old key works till Thurs evening", "2026-11-06T06:00", "2026-11-05"), ("free plan ends at the end of the month", "2026-12-01T00:05", "2026-12-01"), ("switches over tomorrow", "2026-11-05T10:00", "2026-11-05"), ("password expires in 3 days", "2026-11-07T09:00", "2026-11-07"),
    ("moving the server over the weekend", "2026-11-08T16:00", "2026-11-07"), ("line works tonight from 23:00", "2026-11-04T23:30", "2026-11-04"),
    ("new VAT codes from Monday", "2026-11-12T08:05", None), ("backup as every Thursday", "2026-11-05T10:00", None), ("last Thursday's list again", "2026-11-05T10:00", None), ("provider maintenance on 12 November", "2026-11-05T01:20", None), ("line works tonight from 23:00", "2026-11-05T15:00", None), ("Version 2.11 is out", "2026-11-05T15:00", None)])
def test_the_day_that_a_note_names(text, stop, day):
    found = cause._due(text, datetime(2026, 11, 4, 14, 0), datetime.fromisoformat(stop))
    assert (found and found.date().isoformat()) == day


@pytest.mark.parametrize("kind, text, big", [("disk", "/var 96%", True), ("disk", "C: 1.4 GB free of 120", True), ("disk", "only 3% left on D:", True), ("disk", "free space 2%", True), ("disk", "export folder 48 of 50 GB", True), ("disk", "D: 41% used", False), ("disk", "C: 61 GB free", False),
                                             ("traffic", "5x the usual visitors", True), ("traffic", "visitors tripled", True), ("traffic", "900 requests a minute (normally 60)", True), ("traffic", "a crawler is hammering the shop", True), ("traffic", "142 visits this hour, normal for a Tuesday", False), ("traffic", "from 200 to 220 a minute", False),
                                             ("cert", "expires in 1 day", True), ("cert", "ok, 339 days", False), ("cert", "47 days left", False)])
def test_how_much_is_a_lot(kind, text, big):
    assert (cause._size(kind, text, next((int(x) for x in re.findall(r"(\d+) days?", text)), None)) > 0) == big


def test_what_came_after_the_stop_is_no_cause():
    r = judged("http_5xx", "", (-10, "deploy", "web", "Rolled back to the version before"))
    assert r["candidates"] == []


def test_similar_needs_more_than_the_same_effect():
    past = [{"id": 1, "service": "web", "symptom": "http_5xx", "text": "No space left", "cause_kind": "disk", "cause": "Logs filled the disk", "fix": "Deleted them"}, {"id": 2, "service": "web", "symptom": "http_5xx", "text": "", "cause_kind": "deploy", "cause": "A bug in the new version", "fix": "Rolled back"}]
    f = {"service": "web", "symptom": "http_5xx", "text": "ENOSPC no space left on device", "changed": "Disk usage reached 100%"}
    assert [s["id"] for s in cause.similar(f, past, "disk")] == [1]


def test_the_measured_share_does_not_get_worse():
    """a and b in English and Japanese. b was never looked at while the rules were written; the numbers of the README are from its first run."""
    sys.path.insert(0, str(ROOT / "scripts"))
    from quality import score
    for name, first, first3, last, nothing in (("a", 40, 40, 13, 10), ("b", 28, 35, 13, 6), ("ja/a", 34, 38, 18, 8), ("ja/b", 31, 36, 13, 5)):
        got = score(ROOT / f"tests/records/{name}.json")
        assert (got["with_cause"], got["first"], got["first3"], got["last_change_first"], got["said_nothing_found"]) == (40, first, first3, last, nothing), name


def test_the_past_of_the_sample_shows_the_traps(home):
    """The release right before is not it, two changes at the same time, and a broken part after which nothing is found."""
    d = Desk()
    told = {p["cause"]: p for p in json.loads(SAMPLES.read_text(encoding="utf-8"))["past"]}
    for i in d.incidents():
        back, p = d.look_back(i["id"], report.words), told[i["cause"]["text"]]
        right = next((c["text"] for c in p["changes"] if c.get("cause")), "")
        assert back["found"] == bool(right), p["cause"]
        assert not right or back["candidates"][0]["id"] == i["cause"]["id"] and back["candidates"][0]["change"]["text"] == right, [(c["points"], c["change"]["text"]) for c in back["candidates"]]
    assert len(told) == 7 and sum(p["changes"][-1].get("cause") is None for p in told.values()) >= 5
    d.close()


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
        assert scene != "partner" or [x["name"] for x in back["chain"]][-1] == "Stock API"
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
    db = add(desk, "Order database")
    m = add(desk, "Order site", needs=[db])
    start = time.time() - 1800
    feed(desk, m, "up", start=start - 60)
    desk.write_change("deploy", "Rolled out v2.0", "Order site", start - 30)
    feed(desk, m, *[Result("down", "http_5xx", 40, 500, "KeyError: rate")] * 5, "up", start=start)
    return desk, desk.incidents()[0]["id"]


SAID = {"en": ("Cause (a guess, not confirmed yet)", "may have been the cause.", "Reasons:", "The cause was the new version.", "Cause (confirmed by a person)"),
        "ja": ("■ 原因（推測。まだ確認していません）", "可能性があります", "そう考えた根拠：", "原因は、新しい版でした。", "■ 原因（人が確認済み）"),
        "zh": ("■ 原因（推测，尚未确认）", "可能是原因", "依据：", "原因是新版本。", "■ 原因（已由人确认）")}


@pytest.mark.parametrize("lang", SAID)
def test_a_guess_is_called_a_guess_until_somebody_has_checked(stopped, lang):
    desk, iid = stopped
    guess, maybe, because, sure, confirmed = SAID[lang]
    i, back = report.look(desk, iid)
    text = report.inner(i, back, lang)
    assert guess in text and maybe in text and because in text and "Rolled out v2.0" in text
    assert [c["text"] for c in report.check("inner", f"{text}\n{sure}", i, back, lang) if c["code"] == "firm"] == [sure] and not [c for c in report.check("inner", text, i, back, lang) if c["code"] == "firm"]
    desk.edit(iid, cause_={"confirmed": True, "id": back["candidates"][0]["id"], "kind": "deploy", "text": "Nobody had added the new rate to the settings"})
    i, back = report.look(desk, iid)
    text = report.inner(i, back, lang)
    assert f"{confirmed}\nNobody had added the new rate to the settings" in text and guess not in text and maybe not in text


@pytest.mark.parametrize("text, firm", [("The new release may have been the cause.", 0), ("It is possible that the disk was the cause.", 0), ("The release was not the cause.", 0), ("The cause is not known yet.", 0), ("We are looking into the cause.", 0), ("The most likely cause is the full disk.", 0),
                                        ("The cause was a full disk.", 1), ("The outage was caused by the update.", 1), ("It was down to the firewall rule.", 1), ("The expired certificate was the root cause.", 1), ("The reason for the outage was a typing mistake.", 1)])
def test_who_is_sure_in_english(text, firm):
    assert len(report.firm(text)) == firm


def test_the_program_itself_is_never_sure():
    for lang in SAID:
        texts = json.loads((ROOT / f"pulsewatch/locales/{lang}.json").read_text(encoding="utf-8"))
        assert not [k for k, v in texts.items() if k.startswith(("why.", "chg.", "rep.", "act.")) and report.firm(v, lang)], lang


def test_dates_and_times_are_written_the_british_way(stopped):
    desk, iid = stopped
    i, back = report.look(desk, iid)
    d = datetime.fromtimestamp(i["start"])
    assert f"{d.day} {d:%B} {d.year}, {d:%H:%M:%S} to " in report.inner(i, back) and f"• {d.day} {d:%b}, {d:%H:%M:%S}  Order site: Server error (KeyError: rate)" in report.inner(i, back)
    assert report.span(45) == "45 s" and report.span(3900) == "65 min" and report.span(7500) == "2 h 5 min" and report.span(4 * 86400) == "4 days"


def test_nothing_found_is_said_in_these_words(desk):
    m = add(desk, "x")
    feed(desk, m, "up", "down", "down")
    i, back = report.look(desk, desk.incidents()[0]["id"])
    assert "Nothing was found." in report.inner(i, back) and "見つかりませんでした。" in report.inner(i, back, "ja") and "没有找到。" in report.inner(i, back, "zh")


NOTICE = {"en": ("Service restored: Order site", "Customers could not place orders.", "The cause was the server at 192.0.2.4, KeyError: rate. It hit 3,500 people."),
          "ja": ("復旧のお知らせ", "ご注文ができませんでした。", "原因はサーバー 192.0.2.4 の KeyError: rate でした。3,500人に影響。"),
          "zh": ("恢复通知", "客户无法下单。", "原因是服务器 192.0.2.4 的 KeyError: rate。3,500人受影响。")}


@pytest.mark.parametrize("lang", NOTICE)
def test_the_notice_for_customers_is_checked(stopped, lang):
    desk, iid = stopped
    title, affect, careless = NOTICE[lang]
    desk.edit(iid, facts={"affect": affect, "contact": "01632 960 100"})
    i, back = report.look(desk, iid)
    text = report.notice(i, back, lang)
    assert title in text and report.check("notice", text, i, back, lang) == [] and "KeyError" not in text
    assert {c["code"] for c in report.check("notice", f"{text}\n{careless}", i, back, lang)} == {"firm", "place", "inside", "jargon", "numbers"}


@pytest.mark.parametrize("lang, appendix, no_chance, face", [("en", "Appendix: changes in the seven days before the stop", "They are not a probability.", "Calibri"), ("ja", "付録：止まる前の7日間の変化", "確率ではありません", "Yu Gothic"), ("zh", "附录：停止前7天内的变化", "并非概率", "Microsoft YaHei")])
def test_word_file(stopped, lang, appendix, no_chance, face):
    desk, iid = stopped
    i, back = report.look(desk, iid)
    z = zipfile.ZipFile(BytesIO(report.word("inner", report.inner(i, back, lang), i, back, lang)))
    xml = z.read("word/document.xml").decode()
    assert appendix in xml and no_chance in xml and face in z.read("word/styles.xml").decode()
    assert xml.count('"Heading1"') == len(report.headings(report.inner(i, back, lang))) + 1 == 7 and "■" not in xml


def test_a_confirmed_cause_helps_the_next_time(stopped):
    desk, iid = stopped
    back = desk.look_back(iid, report.words)
    desk.edit(iid, facts={"fix": "Went back to the version before"}, cause_={"confirmed": True, "id": back["candidates"][0]["id"], "kind": "deploy", "text": "A setting was missing"})
    m = desk.monitors()[1]["id"]
    now = time.time() - 60
    desk.write_change("deploy", "Rolled out v2.1", "Order site", now - 20)
    feed(desk, m, "down", "down", start=now, step=20)
    back = desk.look_back(desk.incidents()[0]["id"], report.words)
    assert back["similar"][0]["id"] == iid and any(w["code"] == "seen_before" for w in back["candidates"][0]["why"])
    i, back = report.look(desk, back["similar"][0]["id"])
    assert "firm" not in [c["code"] for c in report.check("inner", report.inner(i, back), i, back)]


# ---------------------------------------------------------------- AI answers that are not shown
@pytest.mark.parametrize("lang, answer, dropped", [
    ("en", {"pick": 2, "why": "It came right before the stop and may have been the cause [2].", "look": ["the settings"]}, ""), ("en", {"pick": 0, "why": "None of the changes fits [1].", "look": []}, ""),
    ("en", {"pick": 1, "why": "It may have been this [1].", "look": []}, "source"), ("en", {"pick": 2, "why": "It may have been this [9].", "look": []}, "source"), ("en", {"pick": 2, "why": "It may have been this.", "look": []}, "no_source"), ("en", {"pick": 2, "why": "The error says so [1].", "look": []}, "no_source"),
    ("en", {"pick": 2, "why": "It may be that 5,000 people used it [2].", "look": []}, "number"), ("en", {"pick": 2, "why": "This change was the cause [2].", "look": []}, "firm"), ("en", {"pick": 2, "why": "It was definitely the release [2].", "look": []}, "firm"), ("en", {"pick": 2, "why": "It is possible that this was the cause: the new rule caused the password to expire [2].", "look": []}, ""),
    ("en", {"pick": 2, "why": "止まる直前の変化なので、可能性があります[2]。", "look": []}, "json"), ("en", "nonsense", "json"),
    ("ja", {"pick": 2, "why": "止まる直前の変化なので、可能性があります[2]。", "look": ["設定"]}, ""), ("ja", {"pick": 2, "why": "これが原因です。[2]", "look": []}, "firm"), ("zh", {"pick": 2, "why": "停止之前的变化，可能是原因[2]。", "look": []}, "")])
def test_which_answers_are_thrown_away(lang, answer, dropped):
    text = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)
    assert ai.judge_answer(text, ["[1] SYMPTOM: x", "[2] CHANGE: rolled out v2"], {2: {}}, lang)["dropped"] == dropped


def test_what_the_model_gets(stopped):
    """English for English and Chinese answers, Japanese for Japanese ones; no addresses."""
    desk, iid = stopped
    desk.write_change("config", "database address is now 192.0.2.21:5433", "Order site", desk.incident(iid)["start"] - 300)
    i, back = report.look(desk, iid)
    asked = []
    gateway = type("G", (), {"text": lambda self, messages, *a, **k: (asked.append(messages), ('{"why": "It may be this [2].", "pick": 2, "look": []}', {}))[1]})()
    for lang, head, words_ in (("en", "FACTS\n[1] SYMPTOM: Order site is returning errors. Error text: \"KeyError: rate\"", "British English"), ("zh", "FACTS\n[1] SYMPTOM: ", "Simplified Chinese"), ("ja", "【事実】\n[1] 【症状】Order siteがエラーを返しています。", "日本語")):
        ai.weigh(gateway, i, back, lang)
        assert asked[-1][1]["content"].startswith(head) and words_ in asked[-1][0]["content"] and "192.0.2.21" not in asked[-1][1]["content"] and "Rolled out v2.0" in asked[-1][1]["content"]


def test_polishing_may_lose_nothing():
    draft = "Cause (a guess, not confirmed yet)\n“v2” (5 Nov, 14:00:00) may have been the cause. 40 orders were lost."
    assert ai.compare(draft + "\nThat is all.", draft)["ok"]
    bad = ai.compare("Cause\n“v2” (5 Nov, 15:00:00) was the cause. 40 orders were lost, 12 people waited.", draft)
    assert not bad["ok"] and {"a guess", "may have"} <= set(bad["firmer"]) and "14:00:00" in bad["missing"] and bad["new_numbers"]
    draft = "■ 原因（推測。まだ確認していません）\n11月5日 14:00:00 に止まりました。可能性があります。"
    assert ai.compare(draft + "以上です。", draft, "ja")["ok"]
    bad = ai.compare("■ 原因\n11月5日 15:00:00 に止まりました。12人です。", draft, "ja")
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
    mid = web.post("/api/monitors", json={"name": "Shop", "kind": "http", "target": site.url, "every": 5, "retries": 0}).json()["id"]
    wait_for(lambda: web.get("/api/now").json()["monitors"][0]["status"] == "up")
    assert web.post("/api/changes?by=hook", json={"kind": "deploy", "target": "Shop", "text": "v9"}).status_code == 200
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
    assert not web.put(f"/api/incidents/{iid}/papers/inner", json={"text": "Summary\nMended", "lang": "en"}).json()["stale"]
    assert web.put(f"/api/incidents/{iid}", json={"facts": {"affect": "Everybody"}}).status_code == 200
    p = web.get(f"/api/incidents/{iid}/papers/inner?lang=ja").json()          # a saved text keeps its language
    assert p["stale"] and (p["text"], p["lang"]) == ("Summary\nMended", "en")
    p = web.delete(f"/api/incidents/{iid}/papers/inner?lang=ja").json()
    assert "Everybody" in p["text"] and "■ 概要" in p["text"] and web.get(f"/api/incidents/{iid}/papers/inner").json()["text"].startswith("Summary\n")


def test_a_report_saved_by_an_earlier_version_is_japanese(web):
    m = add(web.desk, "a")
    feed(web.desk, m, "up", "down", "down")
    iid = web.desk.incidents()[0]["id"]
    web.desk.edit(iid, reports={"inner": "■ 概要\n直した", "inner_from": "x"})
    p = web.get(f"/api/incidents/{iid}/papers/inner").json()
    assert (p["lang"], p["text"]) == ("ja", "■ 概要\n直した") and "%E9%9A%9C%E5%AE%B3%E5%A0%B1%E5%91%8A%E6%9B%B8" in web.get(f"/api/incidents/{iid}/papers/inner/word").headers["content-disposition"]


def test_mcp_gives_no_addresses_and_no_error_texts(web):
    m = add(web.desk, "Orders")
    feed(web.desk, m, "up", Result("down", "http_5xx", 1, 500, "inner secret"), Result("down", "http_5xx", 1, 500, "inner secret"))
    call = lambda n, **a: web.post("/mcp/", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": n, "arguments": a}}, headers={"accept": "application/json, text/event-stream"}).text          # noqa: E731
    text = call("system_status") + call("recent_outages")
    assert "Orders" in text and "127.0.0.1" not in text and "inner secret" not in text
    assert "error" not in call("write_change", kind="deploy", text="v3").lower() or web.get("/api/changes").json()["changes"][0]["text"] == "v3"


def test_the_message_to_a_chat(home, desk, monkeypatch):
    sent = []
    a = alert.Alert(ROOT / "pulsewatch/locales", desk)
    with pytest.raises(AIError):
        a.set("http://chat.example/hook")
    assert a.set("https://hooks.example/secret-part", "en")["host"] == "hooks.example" and "secret-part" not in json.dumps(a.state())
    monkeypatch.setattr(a, "send", sent.append)
    e = {"what": "stop", "id": 1, "name": "shop", "start": time.time(), "at": time.time(), "symptom": "timeout", "sample": False}
    a.tell(e)
    a.tell(e | {"sample": True})
    assert len(sent) == 1 and re.fullmatch(r"\[Stopped\] shop: No answer in time \(since \d{1,2} [A-Z][a-z]{2}, \d\d:\d\d\)", sent[0])
    a.set("")
    assert not keys.load(alert.NAME)


def test_nothing_leaves_the_pc_even_with_an_api_key(home, api, stopped):
    from ai_core.core import Core
    core = Core("pulsewatch")
    keys.save("compatible", "sk-test-000000000000")          # gitleaks:allow
    core.settings.update({"engine": "auto", "provider": "compatible", "provider_model": "fake-1", "provider_url": api.url + "/v1", "external_max": "internal", "confirm_external": False})
    desk, iid = stopped
    with pytest.raises(AIError):
        ai.Ask(core, desk).guess(iid)
    assert api.requests == []
    core.gateway.text([{"role": "user", "content": "Hello"}], "test")          # the same settings do send what is not confidential, so the check above can fail
    assert api.requests


# ---------------------------------------------------------------- languages
def test_the_three_languages_have_the_same_keys_and_places():
    files = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (ROOT / "pulsewatch/locales").glob("*.json")}
    assert set(files) == {"ja", "zh", "en"}
    for lang, texts in files.items():
        assert texts.keys() == files["ja"].keys(), lang
        for k, v in texts.items():
            assert v.strip() and sorted(set(re.findall(r"\{\w+\}", v))) == sorted(set(re.findall(r"\{\w+\}", files["ja"][k]))), (lang, k)
    assert not [k for k, v in files["en"].items() if re.search(r"[ぁ-んァ-ヶ一-龠]", v)] and not [k for k, v in files["zh"].items() if re.search(r"[ぁ-んァ-ヶ]", v)]
    sample = json.loads(SAMPLES.read_text(encoding="utf-8"))
    assert not re.search(r"[ぁ-んァ-ヶ一-龠]", json.dumps(sample, ensure_ascii=False)) and "Brackenmoor" in sample["system"]          # one sample for all languages


def test_a_sample_of_an_earlier_version_is_replaced(home):
    d = Desk()
    d.meta("samples", "1")
    d._do("UPDATE monitors SET name=? WHERE demo='web'", ('{"ja": "受注サイト"}',))
    d.close()
    d = Desk()
    assert [m["name"] for m in d.monitors()] == ["Product database", "Stock API", "Online shop", "Sales totals"] and len(d.incidents()) == 7
    d.remove_samples()
    d.close()
    d = Desk()
    assert d.monitors() == [] and d.changes() == []
    d.close()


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
