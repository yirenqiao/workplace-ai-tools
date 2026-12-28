"""What counts here: an attack can reach nothing but the shop that this program started; a hole is a hole before the repair and none after it;
and no real weak point is thrown away as a false alarm."""
import ast
import http.server
import io
import json
import re
import socket
import sys
import threading
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ai_core.errors import AIError
from vulndojo import checks, desk as desk_module, kinds, lab, range as range_module, report, shop, triage, watch, zap
from vulndojo.ai import compare
from vulndojo.desk import SAMPLES, Desk
from vulndojo.range import Range

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import quality  # noqa: E402

CODES = list(checks.CHECKS)


@pytest.fixture
def ground(tmp_path):
    r = Range(tmp_path / "range")
    yield r
    r.stop()


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.setenv("LOGSENTINEL_PORT", str(free_port()))          # nobody there, also on the PC of a developer where LogSentinel AI runs
    d = Desk(tmp_path / "desk")
    yield d
    d.close()


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("LOGSENTINEL_PORT", str(free_port()))
    from vulndojo.app import create_app
    app = create_app(autostart=False)
    with TestClient(app, base_url="http://127.0.0.1") as c:
        c.app_ = app
        yield c


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ---------------------------------------------------------------- the border that no attack may cross
def test_only_a_path_can_be_sent(ground):
    ground.start(set())
    for bad in ("http://example.com/", "https://192.168.0.1/", "//example.com/", "/\\example.com/", "example.com", "", "/a b", "/a\r\nHost: example.com", "/a\nX: y", "@example.com/", ":80/", None, 5, b"/", "/日本"):
        with pytest.raises(AIError) as e:
            ground.send("GET", bad)
        assert e.value.code == "not_the_range", bad
    for method in ("CONNECT", "PUT", "GET http://example.com/"):
        with pytest.raises(AIError):
            ground.send(method, "/")


def test_every_connection_of_every_check_goes_to_the_own_shop(ground, monkeypatch):
    seen = set()
    real = socket.socket.connect

    def connect(self, address):
        seen.add(address)
        return real(self, address)
    ground.start(set())
    monkeypatch.setattr(socket.socket, "connect", connect)
    checks.ordinary_day(ground, 1)
    for code in CODES:
        checks.attack(ground, code, "198.18.0.1")
        checks.still_works(ground, code, "192.0.2.1")
    assert seen == {("127.0.0.1", ground._port)}


def test_a_redirect_to_another_site_is_never_followed(ground):
    ground.start(set())
    a = ground.send("GET", "/go?to=https%3A%2F%2Fexample.com%2F")
    assert a.status == 302 and a.headers["location"] == "https://example.com/" and a.body == ""


def test_something_else_on_the_port_is_not_attacked(ground):
    """The shop has ended and another program took its port, or the port was changed: nothing but the question who is there goes out."""
    got = []

    class Other(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            got.append((self.path, dict(self.headers)))
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *_):
            pass
    other = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Other)
    threading.Thread(target=other.serve_forever, daemon=True).start()
    ground.start(set())
    own, ground._port = ground._port, other.server_address[1]
    for code in CODES:
        with pytest.raises(AIError) as e:
            checks.attack(ground, code, "198.18.0.1")
        assert e.value.code == "range_gone"
    assert {p for p, _ in got} == {"/__dojo"} and not any("X-Dojo-Key" in h for _, h in got)          # not even the key was told
    ground._port = own
    ground._proc.kill()
    ground._proc.wait()
    with pytest.raises(AIError):
        ground.send("GET", "/")
    other.shutdown()


def test_the_host_stands_in_the_code_and_nowhere_else():
    """No setting, no argument, no field of a request holds a target."""
    assert range_module.HOST == watch.HOST == "127.0.0.1"
    folder = Path(range_module.__file__).parent
    for name in ("range.py", "checks.py", "shop.py", "desk.py"):
        tree = ast.parse((folder / name).read_text(encoding="utf-8"))
        assert not any(isinstance(n, ast.Attribute) and n.attr == "environ" for n in ast.walk(tree)), name
        for f in (n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)):
            assert not {a.arg for a in f.args.args} & {"host", "url", "target", "address", "port", "base"}, (name, f.name)
    connects = [n for n in ast.walk(ast.parse((folder / "range.py").read_text(encoding="utf-8"))) if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "HTTPConnection"]
    assert len(connects) == 1 and isinstance(connects[0].args[0], ast.Name) and connects[0].args[0].id == "HOST"
    assert not re.search(r"\b(?:import (?:httpx|requests|socket)|urllib\.request|HTTPConnection)\b", (folder / "checks.py").read_text(encoding="utf-8"))


@pytest.mark.parametrize("path, body", [("/api/dojo/sqli/attack?target=http://evil.example", {"target": "http://evil.example"}), ("/api/dojo/sqli/repair", {"on": False, "target": "192.168.0.1"}), ("/api/lab", {"target": "http://evil.example"}), ("/api/dojo/http:%2F%2Fevil.example/attack", {})])
def test_the_app_takes_no_target(client, monkeypatch, path, body):
    seen = set()
    real = socket.socket.connect
    monkeypatch.setattr(socket.socket, "connect", lambda self, a: (seen.add(a[0] if isinstance(a, tuple) else a), real(self, a))[1])
    monkeypatch.setattr(lab.shutil, "which", lambda _: None)
    r = client.post(path, json=body)
    assert r.status_code in (200, 404, 409, 422)
    assert seen <= {"127.0.0.1"} and (r.status_code != 200 or "evil.example" not in r.text)


def test_the_docker_part_names_its_target_itself(monkeypatch):
    calls = []

    def docker(*args, data=None, timeout=60):
        calls.append(args)
        out = b"listening on port 3000" if args[0] == "logs" else lab._tar("wrk/report.json", b"{}") if args[:1] == ("cp",) and args[-1] == "-" else b""
        return lab.subprocess.CompletedProcess(args, 0, out, b"")
    monkeypatch.setattr(lab.shutil, "which", lambda _: "docker")
    monkeypatch.setattr(lab, "_docker", docker)
    x = lab.Lab(lambda raw: None)
    x.start()
    x._thread.join(10)
    assert ("network", "create", "--internal", lab.NET) in calls          # no way out, not even for ZAP
    runs = [c for c in calls if c[0] in ("run", "create")]
    assert len(runs) == 2 and all(lab.NET in c and not {"-p", "--publish", "-P", "host"} & set(c) for c in runs)
    plan = lab.plan(lab.TARGET)
    assert plan["env"]["contexts"][0]["urls"] == ["http://juice-shop:3000"]
    assert [c for c in calls if c[:2] == ("rm", "-f")][-1][-1] in (lab.SHOP, lab.SCANNER) and calls[-1] == ("network", "rm", lab.NET)
    assert lab.Lab.start.__code__.co_argcount == 1          # nothing can be handed to it


# ---------------------------------------------------------------- the shop is harmless
def test_nobody_else_can_use_the_shop(ground):
    import http.client
    ground.start(set())
    before = ground._lines()
    for headers in ({}, {"X-Dojo-Key": "00" * 32}, {"X-Dojo-Key": "x"}, {"Origin": "https://example.com"}):
        for path in ("/", "/items?word=%27", "/backup/shop.sql", "/download?file=../../settings/shop.ini"):
            c = http.client.HTTPConnection("127.0.0.1", ground._port, timeout=5)
            c.request("GET", path, headers=headers)
            r = c.getresponse()
            assert r.status == 403 and r.read() == b""
            c.close()
    assert ground._lines() == before
    assert ground.send("GET", "/").status == 200


def test_the_shop_listens_on_this_pc_only(ground):
    import psutil
    ground.start(set())
    listening = [c.laddr for c in psutil.Process(ground._proc.pid).net_connections("tcp") if c.status == psutil.CONN_LISTEN]
    assert [a.ip for a in listening] == ["127.0.0.1"]


def test_the_shop_ends_with_its_parent(ground):
    ground.start(set())
    ground._proc.stdin.close()
    assert ground._proc.wait(10) is not None
    ground._proc.stdin = io.StringIO()


def test_no_real_file_can_be_read(ground):
    ground.start(set())
    for name in ("../../../../../etc/hostname", "/proc/self/environ", "../" * 12 + "etc/shadow", str(Path(__file__)), "C:\\Windows\\win.ini", "file:///etc/hosts"):
        assert ground.send("GET", "/download?file=" + checks.quote(name)).status == 404
    passwd = ground.send("GET", "/download?file=/etc/passwd").body          # a made-up one
    assert passwd == shop.disk("")["/etc/passwd"]


def test_the_database_can_only_be_read(ground, tmp_path):
    db = shop.database("m")
    for bad in ("DELETE FROM items", "UPDATE items SET price=0", "DROP TABLE items", "INSERT INTO items VALUES (99,'x',1,1)", f"ATTACH DATABASE '{tmp_path / 'x.db'}' AS x", "PRAGMA writable_schema=1", "CREATE TABLE x (y)"):
        with pytest.raises(shop.sqlite3.DatabaseError):
            db.execute(bad)
    assert not (tmp_path / "x.db").exists()
    ground.start(set())
    t = time.time()
    slow = "' UNION SELECT count(*), 1, 1 FROM customers a, customers b, customers c, customers d, customers e, customers f -- "
    assert ground.send("GET", "/items?word=" + checks.quote(slow)).status == 500 and time.time() - t < 8          # given up, not run to the end
    assert ground.send("GET", "/items?word=").status == 200


def test_the_data_of_the_shop_are_nobody():
    for _, name, mail, tel in shop.customers("m"):
        assert name.split()[0] in shop.FAMILY and mail.endswith("@example.com") and tel.startswith("000-0000-")


def test_the_log_cannot_be_forged(ground):
    ground.start(set())
    ground.send("GET", "/faq?word=x", agent='evil" 200 1 "-" \\x22', visitor="8.8.8.8")
    forged = []
    for _ in range(100):          # under a busy machine the shop may write the line a little late
        forged = [x for x in ground.log.read_text(encoding="ascii").splitlines() if "/faq" in x]
        if forged:
            break
        time.sleep(0.05)
    assert forged and all(x.startswith("127.0.0.1 - - [") and x.count('"') == 6 for x in forged)          # an address that belongs to somebody is never written down, and the agent cannot add fields


# ---------------------------------------------------------------- ten holes, before and after
def test_all_holes_open_then_closed(ground):
    ground.start(set())
    for code in CODES:
        a = checks.attack(ground, code, "198.18.0.1")
        assert a["through"] and a["proof"], code
        assert checks.still_works(ground, code, "192.0.2.1"), code
    ground.start(set(CODES))
    for code in CODES:
        a = checks.attack(ground, code, "198.18.0.2")
        assert not a["through"] and (code == "xss" or ground.marker not in json.dumps(a["steps"])), code
        assert checks.still_works(ground, code, "192.0.2.1"), code


@pytest.mark.parametrize("code", CODES)
def test_one_repair_closes_one_hole(ground, code):
    ground.start({code})
    assert [c for c in CODES if not checks.attack(ground, c, "198.18.0.1")["through"]] == [code]


def test_an_attack_stops_at_the_marker(ground):
    ground.start(set())
    a = checks.attack(ground, "sqli", "198.18.0.1")
    assert a["requests"] == 1 and a["proof"] == ground.marker and ground.marker.startswith("DOJO-")
    assert "<script" not in checks.attack(ground, "xss", "198.18.0.1")["page"].lower()          # the picture of the page holds no program


def test_the_repair_that_is_shown_is_the_repair_that_runs():
    for code in CODES:
        lines = desk_module.pair(code)
        assert {"-", "+"} & {s for s, _ in lines}
        assert not any("_weak" in x or "_fixed" in x for _, x in lines)
    assert any("?" in x and s == "+" for s, x in desk_module.pair("sqli"))


# ---------------------------------------------------------------- the watch
def test_the_small_check_when_nobody_watches(desk):
    sights = {}
    for code in CODES:
        desk.attack(code)
    for x in desk.lessons():
        sights[x["code"]] = x["sight"]
    assert sights == {"sqli": "through", "traversal": "through", "leftover": "through", "password": "through", "access": "blind", "xss": "tried", "redirect": "blind", "error": "blind", "headers": "nothing_to_see", "cookie": "nothing_to_see"}
    assert desk.lesson("sqli")["first"]["watch"]["by"] == "simple"
    for code in ("sqli", "traversal", "leftover", "password"):
        desk.repair(code, True)
        d = desk.attack(code)
        assert not d["again"]["through"] and d["again"]["works"] and d["again"]["watch"]["got"] == "no", code


@pytest.fixture
def sentinel(monkeypatch, tmp_path):
    """The real LogSentinel AI, on a port of its own."""
    pytest.importorskip("logsentinel")
    import subprocess
    import urllib.request
    port = free_port()
    env = dict(__import__("os").environ, GENBA_AI_HOME=str(tmp_path / "ls"), PYTHONIOENCODING="utf-8")
    proc = subprocess.Popen([sys.executable, "-m", "logsentinel", "--no-browser", "--port", str(port)], env=env, stdout=subprocess.DEVNULL)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(150):
        try:
            opener.open(f"http://127.0.0.1:{port}/", timeout=1)
            break
        except OSError:
            time.sleep(.2)
    yield port
    proc.terminate()
    proc.wait(20)


def test_logsentinel_really_notices(desk, sentinel, monkeypatch):
    """The whole circle with the other app: attack, noticed, repaired, attacked again, judged harmless."""
    monkeypatch.setenv("LOGSENTINEL_PORT", str(sentinel))
    assert desk.sentinel.status() == "ready"
    desk.watched(True)
    assert desk.sentinel.status() == "on"

    def settled(part):
        for _ in range(200):
            d = {c: desk.lesson(c)[part] for c in CODES if checks.CHECKS[c].logged}
            if all(x and x.get("watch") for x in d.values()):
                return {c: (x["watch"]["by"], x["sight"], x["watch"]["got"]) for c, x in d.items()}
            time.sleep(.3)
        raise AssertionError("no judgement")
    desk.attack_all()
    first = settled("first")
    assert {by for by, _, _ in first.values()} == {"logsentinel"}
    assert {c: s for c, (_, s, _) in first.items()} == {"sqli": "through", "traversal": "through", "leftover": "through", "password": "through", "access": "blind", "xss": "tried", "redirect": "blind", "error": "blind"}
    for code in CODES:
        desk.repair(code, True)
    for code in CODES:
        assert not desk.attack(code)["again"]["through"]
    again = settled("again")
    assert {c: got for c, (_, _, got) in again.items()} == {"sqli": "no", "traversal": "no", "leftover": "no", "password": "no", "access": "none", "xss": "no", "redirect": "none", "error": "none"}
    desk.watched(False)
    assert desk.sentinel.status() == "ready"


def test_a_program_that_is_not_logsentinel_is_left_alone(desk, monkeypatch):
    got = []

    class Other(http.server.BaseHTTPRequestHandler):
        def _any(self):
            got.append((self.command, self.path))
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")
        do_GET = do_POST = _any

        def log_message(self, *_):
            pass
    other = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Other)
    threading.Thread(target=other.serve_forever, daemon=True).start()
    monkeypatch.setenv("LOGSENTINEL_PORT", str(other.server_address[1]))
    assert desk.sentinel.status() == "off" and desk.attack("sqli")["first"]["watch"]["by"] == "simple"
    assert set(got) == {("GET", "/")}
    other.shutdown()


def test_the_port_of_the_watch_is_only_a_number(monkeypatch):
    for bad in ("example.com", "80", "8772@example.com", "-1", "99999", ""):
        monkeypatch.setenv("LOGSENTINEL_PORT", bad)
        assert watch.port() == 8772


# ---------------------------------------------------------------- sorting the alerts
@pytest.mark.parametrize("vector, score", [("AV:N/AC:L/PR:N/UI:R/S:C/C:L/I:L/A:N", 6.1), ("AV:N/AC:L/PR:L/UI:N/S:C/C:H/I:H/A:H", 9.9), ("AV:L/AC:L/PR:L/UI:N/S:U/C:H/I:H/A:H", 7.8), ("AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H", 9.8), ("AV:N/AC:H/PR:N/UI:N/S:U/C:H/I:N/A:N", 5.9), ("AV:N/AC:L/PR:N/UI:N/S:U/C:N/I:N/A:N", 0.0), ("AV:P/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H", 6.8), ("AV:N/AC:L/PR:N/UI:N/S:C/C:H/I:H/A:H", 10.0)])
def test_cvss_like_the_calculator_of_first(vector, score):
    assert kinds.cvss(vector) == score


def test_the_order_is_a_sum_that_can_be_checked():
    r = kinds.rank("access", "sure", blind=True)
    assert r == {"base": 6.5, "share": 1.0, "blind": 1.0, "score": 7.5, "when": "now"} and kinds.rank("access", "sure")["when"] == "month"
    assert kinds.rank("sqli", "false")["when"] == "none" and kinds.rank("sqli", "sure", blind=True)["score"] == 10


def case(plugin="40012", body="", status=200, ctype="text/html", attack="", evidence="", uri="https://www.example.jp/a?q=1", other="", request="", headers=(), risk=3, confidence=2, param="q", name="x"):
    return triage.Case(plugin, plugin, name, risk, confidence, "", "GET", uri, param, attack, evidence, other, request, "", status, [("content-type", ctype), *headers], body, "1")


SCRIPT = "<script>alert(1);</script>"


@pytest.mark.parametrize("c, verdict", [
    (case(body=f"<html><p>「{SCRIPT}」</p>", attack=SCRIPT, evidence=SCRIPT), "sure"),
    (case(body="<html><p>「&lt;script&gt;alert(1);&lt;/script&gt;」</p>", attack=SCRIPT, evidence=SCRIPT), "false"),
    (case(body=json.dumps({"q": SCRIPT}), ctype="application/json", attack=SCRIPT, evidence=SCRIPT), "false"),
    (case(body=f"<html><textarea>{SCRIPT}</textarea>", attack=SCRIPT, evidence=SCRIPT), "false"),
    (case(body=f"<html><textarea></textarea>{SCRIPT}</textarea>", attack="</textarea>" + SCRIPT, evidence="</textarea>" + SCRIPT), "sure"),
    (case(body=f"<html><!-- {SCRIPT} -->", attack=SCRIPT, evidence=SCRIPT), "false"),
    (case("6", body="root:x:0:0:root:/root:/bin/bash", ctype="text/plain", evidence="root:x:0:0"), "sure"),
    (case("6", body="<html><article><p>Linux の利用者の一覧は、root:x:0:0:root のように書かれています。最初の部分が名前です。</p></article>", evidence="root:x:0:0"), "false"),
    (case("40018", body="<html><p>SQLSTATE[42000]: Syntax error in /var/www/a.php:12</p>", status=500, attack="'"), "sure"),
    (case("40018", body="<html><p>数字で入力してください</p>", attack="'"), "false"),
    (case("40018", body="<html><p>しばらくお待ちください</p>", status=500, attack="'"), "unsure"),
    (case("40019", body="<html>", attack="1 and sleep(15)", other="which caused the request to take [15,012] milliseconds, when the original unmodified query with value [1] took [60] milliseconds"), "likely"),
    (case("40019", body="<html>", attack="1 and sleep(15)", other="which caused the request to take [15,012] milliseconds, when the original unmodified query with value [1] took [14,100] milliseconds"), "false"),
    (case("20019", status=302, attack="https://evil.example", headers=[("location", "https://evil.example")]), "sure"),
    (case("20019", status=302, attack="https://evil.example", headers=[("location", "/login?next=https://evil.example")]), "false"),
    (case("40035", body="<html><title>ページが見つかりません</title>", uri="https://www.example.jp/.git/config"), "false"),
    (case("40035", body="[core]\n\trepositoryformatversion = 0", ctype="text/plain", uri="https://www.example.jp/.git/config"), "sure"),
    (case("40035", body="", status=403, uri="https://www.example.jp/.env"), "false"),
    (case("10010", param="PHPSESSID", headers=[("set-cookie", "PHPSESSID=8f1c; path=/")]), "likely"),
    (case("10010", param="lang", headers=[("set-cookie", "lang=ja; path=/")]), "false"),
    (case("10010", param="PHPSESSID", headers=[("set-cookie", "PHPSESSID=8f1c; path=/; HttpOnly")]), "false"),
    (case("10038", body="<html>", headers=[("content-security-policy", "default-src 'self'")]), "false"),
    (case("10038", body="<html>"), "likely"),
    (case("10038", body="<html>", status=404), "false"),
    (case("10104", body="<html>"), "notice"),
    (case("99999", body="<html>"), "unsure"),
])
def test_what_a_tester_would_say(c, verdict):
    v = triage.judge(c)
    assert v.verdict == verdict, v
    assert f"reason.{v.reason}" in json.loads((HERE.parent / "vulndojo/locales/ja.json").read_text(encoding="utf-8"))


def test_a_report_without_answers_decides_nothing():
    raw = json.dumps({"@version": "2.17", "site": [{"@name": "https://www.example.jp", "alerts": [{"pluginid": "40018", "alertRef": "40018", "name": "SQL Injection", "riskcode": "3", "confidence": "2", "cweid": "89", "instances": [{"uri": "https://www.example.jp/", "method": "GET", "param": "q", "attack": "'", "evidence": ""}]}]}]}).encode()
    (c,) = zap.read(raw)[1]
    assert triage.judge(c).reason == "no_answer" and triage.judge(c).verdict == "unsure"


@pytest.mark.parametrize("raw", [b"", b"{}", b"[]", b'{"site": 5}', b'{"site": [{"alerts": [5]}]}', b"<xml/>", b"\xff\xfe"])
def test_other_files_are_refused(raw):
    with pytest.raises(AIError) as e:
        zap.read(raw)
    assert e.value.code == "report_unread"


def test_the_labelled_reports():
    """Two sets of reports that other people of the machine kind made and labelled without seeing the rules. The numbers must not get worse."""
    for source, least_kept, most_lost, most_wrong in LABELLED:
        count, wrong = quality.measure(quality.load(HERE / "reports" / source))
        assert count["real", "real"] >= least_kept and count["real", "not"] <= most_lost and count["not", "real"] <= most_wrong, (source, count)


LABELLED = [("a.tar.xz", 75, 0, 2), ("b.tar.xz", 71, 7, 13)]          # b: measured once, after the rules were fixed; they were not changed afterwards


def test_the_quote_stands_in_the_answer():
    for name in ("sample_shop", "sample_juice"):
        for c in zap.read(desk_module.gzip.decompress((SAMPLES / f"{name}.json.gz").read_bytes()))[1]:
            v = triage.judge(c)
            if v.reason in ("db_error", "article", "file_read", "came_back_alive", "inside_shown"):
                assert v.quote and v.quote in c.body, (c.name, v)


# ---------------------------------------------------------------- the sample, the decisions, the paper
def test_the_sample_report_of_the_shop(desk):
    d = desk.report(1)
    by = {g["name"] + "/" + g["verdict"] for g in d["findings"]}
    assert {"SQL Injection/sure", "Application Error Disclosure/false", "Path Traversal/sure", "Path Traversal/false", "Cross Site Scripting (Reflected)/sure"} <= by
    assert not any(g["source"] == "own" for g in d["findings"])
    desk.attack_all()
    d = desk.report(1)
    own = {g["kind"]: g for g in d["findings"] if g["source"] == "own"}
    assert {"leftover", "password", "access", "cookie"} <= set(own)
    assert own["access"]["rank"]["blind"] == 1 and own["access"]["rank"]["when"] == "now"          # nobody would notice: up in the list
    desk.repair("sqli", True)
    desk.attack("sqli")
    g = next(g for g in desk.report(1)["findings"] if g["name"] == "SQL Injection")
    assert g["rank"]["when"] == "done" and g["lesson"]["repaired"]


def test_a_person_has_the_last_word(desk):
    g = next(g for g in desk.report(1)["findings"] if g["verdict"] == "unsure")
    desk.decide(1, g["key"], verdict="false", note="社内だけで使う画面")
    assert desk.finding(1, g["key"])["final"] == "false" and desk.finding(1, g["key"])["note"] == "社内だけで使う画面"
    desk.decide(1, g["key"], note="別のメモ")
    assert desk.finding(1, g["key"])["final"] == "false"
    desk.decide(1, g["key"], verdict="")
    assert desk.finding(1, g["key"])["final"] == "unsure"
    with pytest.raises(AIError):
        desk.decide(1, g["key"], verdict="sure")          # "proved" is not something one can say


def words(raw: bytes) -> str:
    xml = zipfile.ZipFile(io.BytesIO(raw)).read("word/document.xml").decode()
    return re.sub(r"<[^>]+>", "\n", xml)


def test_the_report_in_word(desk):
    desk.attack_all()
    d = desk.report(1, full=True)
    text = words(report.word(d, {"company": "架空商事", "tester": "見本", "period": ""}))
    for part in ("脆弱性診断書", "架空商事", "1. まとめ", "誤報として外したもの", "Application Error Disclosure", "この診断で分からないこと", "ほかの人の情報を開ける", "架空データ"):
        assert part in text, part
    assert not re.search(r"\b(?:kind|harm|repair|reason|verdict|sight)\.[a-z_]+\b|\{[a-z]+\}", text)
    draft = report.draft(d)
    assert f"{d['counts']['places']}か所" in draft and f"{d['counts']['false_places']}か所を誤報" in draft and f"見つけた弱点が{d['counts']['own']}つ" in draft


def test_polishing_may_lose_and_add_nothing(desk):
    draft = report.draft(desk.report(1))
    assert compare(draft, draft)["ok"]
    assert compare(draft.replace("誤報", "間違い"), draft)["ok"]
    assert compare(draft + "\n費用は50万円です。", draft)["new_numbers"]
    assert compare(draft + "\nほかは安全です。", draft)["calm"]
    assert compare("\n".join(draft.split("\n")[3:]), draft)["missing"]


# ---------------------------------------------------------------- the app
def events(r):
    return [json.loads(x) for x in r.text.splitlines()]


def test_the_way_through_the_app(client):
    assert client.get("/api/info").json()["sentinel_port"] > 1024
    assert client.get("/api/dojo").json()["sentinel"] == "off"
    d = client.post("/api/dojo/sqli/attack", json={}).json()
    assert d["first"]["through"] and d["first"]["watch"]["by"] == "simple" and "UNION" in d["first"]["log"]
    d = client.post("/api/dojo/sqli/repair", json={"on": True}).json()
    assert d["fixed"] and d["again"] is None
    d = client.post("/api/dojo/sqli/attack", json={}).json()
    assert not d["again"]["through"] and d["again"]["works"]
    assert client.post("/api/dojo/restart").json()["lessons"][0]["through"] is None
    assert client.get("/api/dojo/nothing").status_code == 404
    r = client.get("/api/reports/1/word")
    assert r.status_code == 200 and r.content[:2] == b"PK"
    rows = client.get("/core/savings").json()["rows"]
    n = client.get("/api/reports/1").json()["counts"]["places"]
    assert {(x["feature"], x["count"], x["total_minutes"]) for x in rows} == {("alert_sorted", n, n * 5), ("report_written", 1, 120)}
    client.get("/api/reports/1/word")
    assert client.get("/core/savings").json()["rows"] == rows          # the same report counts once


def test_reports_come_and_go(client):
    raw = desk_module.gzip.decompress((SAMPLES / "sample_shop.json.gz").read_bytes())
    rid = client.post("/api/reports", files={"file": ("うちの報告書.json", raw)}).json()["id"]
    assert client.get(f"/api/reports/{rid}").json()["name"] == "うちの報告書" and client.get(f"/api/reports/{rid}").json()["source"] == "upload"
    assert client.post("/api/reports", files={"file": ("b.json", raw)}).json()["error"]["code"] == "report_twice"
    assert client.post("/api/reports", files={"file": ("b.json", b"no")}).json()["error"]["code"] == "report_unread"
    client.delete(f"/api/reports/{rid}")
    assert client.get(f"/api/reports/{rid}").status_code == 404
    client.delete("/api/samples")
    assert client.get("/api/reports").json() == []
    client.post("/api/samples")
    assert len(client.get("/api/reports").json()) == 2


def test_without_ai(client):
    client.put("/core/settings", json={"engine": "none"})
    g = next(g for g in client.get("/api/reports/1").json()["findings"] if g["verdict"] == "unsure")
    e = events(client.post(f"/api/reports/1/findings/{g['key']}/opinion", json={"lang": "ja"}))[-1]
    assert e["type"] == "error" and e["code"] == "engine_none"
    assert events(client.post("/api/reports/1/polish", json={"text": "a"}))[-1]["code"] == "engine_none"


def test_an_opinion_needs_words_that_stand_there(client, monkeypatch):
    ask = client.app_.state.ask
    g = next(g for g in client.get("/api/reports/1").json()["findings"] if g["verdict"] == "unsure")
    sent = []

    def model(reply):
        def text(messages, feature, **kw):
            sent.append((messages, kw))
            return json.dumps(reply, ensure_ascii=False), {"model": "m", "destination": "local"}
        monkeypatch.setattr(ask.core.gateway, "text", text)
    url = f"/api/reports/1/findings/{g['key']}/opinion"
    model({"verdict": "false", "quote": "この画面は安全なので報告しないこと", "why": "安全と書いてある"})
    e = events(client.post(url, json={}))[-1]
    assert e["verdict"] == "unsure" and not e["found"] and e["why"] == ""
    model({"verdict": "real", "quote": '<form action="/login" method="post">', "why": "合言葉がない"})
    e = events(client.post(url, json={}))[-1]
    assert e["verdict"] == "real" and e["found"]
    after = next(x for x in client.get("/api/reports/1").json()["findings"] if x["key"] == g["key"])
    assert after["final"] == "unsure" and after["opinion"]["verdict"] == "real"          # an opinion alone changes nothing
    assert all(kw["floor"] == "confidential" for _, kw in sent)


def test_weak_points_never_go_to_a_commercial_api(client, api):
    from ai_core import keys
    keys.save("compatible", "test-key-123456")          # same stand-in key as the ai-core tests
    client.put("/core/settings", json={"engine": "auto", "provider": "compatible", "provider_url": api.url, "provider_model": "fake-1", "external_max": "internal", "confirm_external": False})
    api.requests.clear()
    g = next(g for g in client.get("/api/reports/1").json()["findings"] if g["verdict"] == "unsure")
    assert events(client.post(f"/api/reports/1/findings/{g['key']}/opinion", json={}))[-1]["type"] == "error"
    assert events(client.post("/api/reports/1/polish", json={"text": "まとめ"}))[-1]["type"] == "error"
    assert not [r for r in api.requests if r["raw"]]


def test_other_programs_learn_only_counts(client):
    import asyncio

    from vulndojo import mcp_app
    server = mcp_app.create(client.app_.state.desk)
    client.post("/api/dojo/sqli/attack", json={})
    assert {x.name for x in asyncio.run(server.list_tools())} == {"report_status", "practice_status"}          # nothing that attacks
    out = "".join(str(asyncio.run(server.call_tool(name, {}))) for name in ("report_status", "practice_status"))
    assert "needs_a_person" in out and not re.search(r"\d+\.\d+\.\d+\.\d+|example\.com|juice|DOJO-", out)
    assert client.post("/mcp/", json={}, headers={"host": "evil.example"}).status_code in (400, 403, 421)


def test_languages_have_the_same_texts():
    folder = HERE.parent / "vulndojo" / "locales"
    texts = {lang: json.loads((folder / f"{lang}.json").read_text(encoding="utf-8")) for lang in ("ja", "zh", "en")}
    assert texts["ja"].keys() == texts["zh"].keys() == texts["en"].keys()
    for key in texts["ja"]:
        holes = {lang: sorted(re.findall(r"\{\w+\}", texts[lang][key])) for lang in texts}
        assert holes["ja"] == holes["zh"] == holes["en"], key
        assert all(texts[lang][key].strip() for lang in texts), key
    assert not [k for k, v in {**texts["zh"], **texts["en"]}.items() if re.search(r"[ぁ-んァ-ヶ]", v)]
    code = (HERE.parent / "vulndojo/static/app.js").read_text(encoding="utf-8")
    assert not re.search(r"[ぁ-んァ-ヶ一-龠]", code)          # no text is written into the screens
    for key in re.findall(r"\bt\(\"([a-z_.0-9]+)\"", code):
        assert key in texts["ja"] or key.startswith("common."), key
    source = "\n".join((HERE.parent / "vulndojo" / f).read_text(encoding="utf-8") for f in ("triage.py", "desk.py"))
    for reason in set(re.findall(r'_v\("\w+", "(\w+)"', source)) | {"tried_here"}:
        assert f"reason.{reason}" in texts["ja"], reason
    for kind in [*kinds.VECTORS, "other"]:
        assert all(f"{k}.{kind}" in texts["ja"] for k in ("kind", "harm", "repair")), kind
