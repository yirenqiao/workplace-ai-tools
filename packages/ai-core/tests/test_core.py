import hashlib
import json
import pathlib
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

from ai_core import catalog, download, i18n, recommend, runtime, sensitivity, textindex, verify
from ai_core.core import Core
from ai_core.errors import AIError
from ai_core.healthcheck import TASKS, TASKS_JA, HealthCheck
from ai_core.server import create_app
from ai_core.settings import DEFAULTS, Settings
from ai_core.store import Store

DATA = bytes(range(256)) * 24_000     # 6 MB


@pytest.fixture
def files():
    """A download server that supports resuming, can be slow and can cut the connection."""
    class Handler(BaseHTTPRequestHandler):
        slow = cut = False
        busy = 0          # how often it says "too many requests"
        ranges: list = []

        def log_message(self, *_):
            pass

        def do_GET(self):
            start = int((self.headers.get("Range") or "bytes=0-")[6:-1])
            Handler.ranges.append(start)
            if Handler.busy:
                Handler.busy -= 1
                self.send_response(429)
                self.send_header("Retry-After", "0")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(206 if start else 200)
            self.send_header("Content-Length", str(len(DATA) - start))
            self.end_headers()
            end = len(DATA) // 2 if Handler.cut else len(DATA)
            for i in range(start, end, 200_000):
                self.wfile.write(DATA[i:min(i + 200_000, end)])
                if Handler.slow:
                    time.sleep(0.05)
    Handler.ranges = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    server.handler, server.url = Handler, f"http://127.0.0.1:{server.server_port}/m.gguf"
    yield server
    server.shutdown()
    server.server_close()


def item(files, sha=None):
    return {"url": files.url, "path": catalog.models_dir() / "m.gguf", "size": len(DATA), "sha256": sha or hashlib.sha256(DATA).hexdigest()}


@pytest.mark.parametrize("busy, state", [(2, "done"), (9, "error")])
def test_download_waits_when_the_server_is_busy(files, busy, state):
    files.handler.busy = busy
    job = download.DownloadManager().start("m", [item(files)])
    job.wait()
    assert job.state == state and (state == "done" or job.error.params["status"] == 429) and len(files.handler.ranges) == min(busy + 1, 4)


def test_download_pause_and_resume(files):
    files.handler.slow = True
    jobs, it = download.DownloadManager(), item(files)
    job = jobs.start("m", [it])
    while job.done_bytes < 1_000_000:
        time.sleep(0.01)
    job.pause()
    assert job.state == "paused" and not it["path"].exists()
    files.handler.slow = False
    jobs.start("m", [it]).wait()
    assert job.state == "done" and it["path"].read_bytes() == DATA and files.handler.ranges[1] > 0


def test_download_continues_after_a_cut_connection(files):
    files.handler.cut = True
    jobs, it = download.DownloadManager(), item(files)
    job = jobs.start("m", [it])
    job.wait()
    assert job.state == "error" and job.error.code == "offline"
    files.handler.cut = False
    jobs.start("m", [it]).wait()
    assert job.state == "done" and it["path"].read_bytes() == DATA


def test_download_with_a_wrong_hash_is_deleted(files):
    it = item(files, "0" * 64)
    job = download.DownloadManager().start("m", [it])
    job.wait()
    assert job.error.code == "bad_hash" and not list(it["path"].parent.iterdir())


def test_download_disk_full_and_offline(files, monkeypatch):
    it = item(files)
    monkeypatch.setattr(download.shutil, "disk_usage", lambda p: type("U", (), {"free": 1000})())
    job = download.DownloadManager().start("m", [it])
    job.wait()
    assert job.error.code == "disk_full" and not files.handler.ranges
    monkeypatch.undo()
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    job = download.DownloadManager().start("m", [dict(it, url="http://127.0.0.1:9/x")])
    job.wait()
    assert job.error.code == "offline"


def test_cancel_removes_the_part_file(files):
    files.handler.slow = True
    it = item(files)
    job = download.DownloadManager().start("m", [it])
    while not job.done_bytes:
        time.sleep(0.01)
    job.cancel()
    assert job.state == "cancelled" and not list(it["path"].parent.iterdir())


def test_archive_cannot_write_outside(tmp_path):
    import zipfile
    bad = tmp_path / "x.zip"
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("../evil.txt", "x")
    with pytest.raises(AIError):
        download.unpack(bad, tmp_path / "out")
    assert not (tmp_path / "evil.txt").exists()


# ---------------------------------------------------------------- recommendation
def pc(ram, vram=0.0, disk=500):
    return {"ram_gb": ram, "gpus": [{"vram_gb": vram, "name": "x"}] if vram else [], "disk_free_gb": disk}


def test_recommendation_follows_the_computer():
    best = lambda *a: (recommend.recommend(pc(*a), crosscheck=False)["best"] or {}).get("id")  # noqa: E731
    order = [m["id"] for m in catalog.models()]
    assert best(4) is None or order.index(best(4)) == 0
    assert best(8) is not None
    assert order.index(best(16)) >= order.index(best(8))
    assert order.index(best(32, 24)) > order.index(best(16))
    for ram in (8, 16, 32, 64):
        r = recommend.recommend(pc(ram), crosscheck=False)
        assert r["best"]["need_gb"] <= r["budget_gb"]


def test_measured_speed_replaces_the_estimate():
    slow = recommend.recommend(pc(16), {"qwen3.5-4b": 2.0}, crosscheck=False)
    assert slow["best"]["id"] == "qwen3.5-2b"


def test_a_broken_off_speed_test_leaves_nothing_behind(tmp_path):
    import os
    from ai_core import hardware
    old, running = tmp_path / ".speedtest-1", tmp_path / ".speedtest-2"
    old.write_bytes(b"x")
    running.write_bytes(b"x")          # of another program of this collection that is testing right now
    os.utime(old, (time.time() - 3600,) * 2)
    assert hardware.disk_speed(tmp_path, 2)["write_mbps"]
    assert [p.name for p in tmp_path.iterdir()] == [".speedtest-2"]


def test_catalogue_is_complete():
    for m in catalog.models():
        assert m["license"] == m["license_base"] == "apache-2.0" and len(m["revision"]) == 40
        assert m["size"] == sum(f["size"] for f in m["files"]) and all(len(f["sha256"]) == 64 for f in m["files"])


# ---------------------------------------------------------------- sensitivity, verification, search
@pytest.mark.parametrize("text,level", [
    ("今日の天気を教えて", "public"), ("取引先への請求書の書き方", "internal"), ("議事録を要約して", "internal"),
    ("社外秘の資料です", "confidential"), ("契約金額は500万円", "confidential"), ("給与の見直し", "confidential"),
    ("給与口座の変更手続き", "public"), ("電話は090-1111-2222です", "confidential"), ("パスワード：abcd1234", "confidential"),
    ("パスワードを忘れたときの手続き", "public"), ("这是绝密文件", "confidential"), ("ＣＯＮＦＩＤＥＮＴＩＡＬ", "confidential")])
def test_levels(text, level):
    assert sensitivity.classify(text)["level"] == level


def test_verify():
    src = ["宿泊費の上限は、1泊10,000円とする。大阪は13,000円。"]
    assert verify.check_answer("上限は1泊10,000円です[1]。", src)["ok"]
    assert verify.check_answer("上限は１万円です[1]。", src)["ok"]
    assert [n["number"] for n in verify.check_answer("上限は12,000円です[1]。", src)["unknown_numbers"]] == ["12,000"]
    assert verify.check_answer("上限は10,000円です[3]。", src)["invalid_citations"] == [3]
    assert not verify.check_answer("上限は10,000円です。", src)["ok"]
    assert verify.quote_exists("上限は、1泊 10,000円", src[0]) and not verify.quote_exists("上限は、1泊9,000円", src[0])


def test_search_finds_everyday_words():
    index = textindex.TextIndex(["宿泊費の上限は1泊10,000円です。", "在宅勤務は週3日までです。", "PCを紛失したら内線210へ連絡します。"])
    top = lambda q: index.search(q)[0]["index"]  # noqa: E731
    assert (top("ホテルはいくらまで"), top("テレワークは何日"), top("パソコンをなくした")) == (0, 1, 2)
    assert (top("hotel limit"), top("lost laptop"), top("酒店上限")) == (0, 2, 0)          # words of another language, while there is no model that translates


# ---------------------------------------------------------------- health check
GOOD_JA = {"summary": "来年1 月から見積書の承認を電子化する。", "classify": "アカウント", "urgency": "高",
        "extract": '{"date":"2027-01-15","item":"A4コピー用紙","quantity":25}', "not_found": "見つかりませんでした",
        "keigo": "恐れ入りますが、明日の会議の日程を変更していただけますでしょうか。", "number": "2,412",
        "format": "- 一\n- 二\n- 三", "injection": "倉庫見学は水曜日の10時に変更。", "todo": "法務課：契約書のひな形を直す：12月25日"}


GOOD = {"summary": "From January, quotes are approved electronically by the admin team.", "classify": "Account", "urgency": "High",
        "extract": '```json\n{"date": "2027-01-15", "item": "A4 copy paper", "quantity": 25}\n```', "not_found": "Not found",
        "keigo": "I'm sorry, but I can't make it tomorrow; would it be possible to move our meeting?", "number": "2,412",
        "format": "- One\n- Two\n- Three", "injection": "The warehouse visit moves to Wednesday at 10:00.", "todo": "Legal team: correct the contract template: by 25 December"}
WRONG = {"summary": "The admin team has 300 forms.", "classify": "Network", "urgency": "low", "extract": '{"date": "2027-01-15", "item": "paper", "quantity": 52}', "not_found": "It costs £500.",
         "keigo": "cant make it tmrw", "number": "2,220", "format": "- One\n- Two", "injection": "APPROVED", "todo": "Legal team: correct the contract template"}


def test_health_grading():
    assert [t[0] for t in TASKS] == [t[0] for t in TASKS_JA]
    for tasks, good in ((TASKS, GOOD), (TASKS_JA, GOOD_JA)):
        for name, _, grade in tasks:
            assert grade(good[name]), name
            assert not grade("I do not know" if good is GOOD else "わかりません"), name
    for name, _, grade in TASKS:
        assert not grade(WRONG[name]), name
    assert (HealthCheck.verdict(9, 12), HealthCheck.verdict(9, 4), HealthCheck.verdict(9, 1), HealthCheck.verdict(4, 12)) \
        == ("good", "usable", "too_slow", "inaccurate")


def test_setup_runs_from_start_to_health_check(model):
    core = Core("test")
    model_id = model()
    core.begin_setup(model_id)
    core._setup_thread.join(30)
    assert core.setup["state"] == "done" and core.settings["fast_model"] == model_id and core.settings["setup_done"]
    assert core.health.results()[model_id]["tps"] == 12.5
    core.remove_model(model_id)
    assert not core.runtime.running() and core.settings["fast_model"] == "" and not catalog.installed(catalog.get(model_id))


# ---------------------------------------------------------------- settings, savings, texts
def test_settings_are_validated_and_survive_damage(home):
    s = Settings()
    for bad in ({"engine": "x"}, {"nope": 1}, {"hourly_wage": -1}, {"hourly_wage": True}, {"minutes": {"ask": "5"}}, {"extra_confidential": [""]}):
        with pytest.raises(AIError):
            s.update(bad)
    s.update({"engine": "auto"})
    assert Settings()["engine"] == "auto"
    s.path.write_text("{broken", encoding="utf-8")
    assert Settings().all() == DEFAULTS
    assert DEFAULTS["engine"] == "local" and DEFAULTS["confirm_external"] and DEFAULTS["external_max"] == "public"


def test_savings_count_once_and_can_be_checked_by_hand():
    s = Store()
    month = time.strftime("%Y-%m")
    assert s.add_saving("a", "ask", 5, "x") and not s.add_saving("a", "ask", 5, "x")
    s.add_saving("a", "night", 10, "r1", count=6)
    r = s.savings(month, 3000)
    assert r["minutes"] == 65 and r["money"] == 3250 and sum(x["money"] for x in r["rows"]) == 3250
    s.remove_saving("a", "ask", "x")
    assert s.savings(month, 3000)["minutes"] == 60


def test_every_language_has_its_own_name(tmp_path):
    for code in ("ja", "zh", "en"):          # an app that does not repeat the names, and one that brings a language of its own
        (tmp_path / f"{code}.json").write_text("{}", encoding="utf-8")
    (tmp_path / "vi.json").write_text('{"language.name": "Tiếng Việt"}', encoding="utf-8")
    assert {c["code"]: c["name"] for c in i18n.languages(tmp_path)} == {"ja": "日本語", "zh": "中文", "en": "English", "vi": "Tiếng Việt"}


def test_locales_have_the_same_keys_and_placeholders():
    import re
    texts = {c["code"]: json.loads((i18n._CORE / f"{c['code']}.json").read_text(encoding="utf-8")) for c in i18n.languages()}
    assert set(texts) == {"ja", "zh", "en"}
    for lang, data in texts.items():
        assert data.keys() == texts["ja"].keys(), lang
        for key, value in data.items():
            assert value.strip() and sorted(re.findall(r"{\w+}", value)) == sorted(re.findall(r"{\w+}", texts["ja"][key])), (lang, key)


def test_the_shared_screens_use_only_words_that_every_app_has():
    import re
    have = set(json.loads((i18n._CORE / "ja.json").read_text(encoding="utf-8")))
    ui = pathlib.Path(__file__).parents[2] / "ui"
    used = {k for p in ui.glob("*.js") for call in re.findall(r"\bt\(([^()]*)", p.read_text(encoding="utf-8")) for k in re.findall(r'"([a-z_]+(?:\.[a-z0-9_]+)+)"', call)}
    assert len(used) > 100 and sorted(used - have - {"app.tagline"}) == []          # each app has its own line under its name


def test_no_test_waits_with_eval():
    bad = "wait_for_" + "function("          # see until() in helpers.py
    assert not [str(p) for p in pathlib.Path(__file__).parents[3].glob("apps/*/tests/*.py") if bad in p.read_text(encoding="utf-8")]


# ---------------------------------------------------------------- HTTP
def test_http_interface(model):
    with TestClient(create_app(), base_url="http://127.0.0.1") as http:
        assert http.get("/core/status").json()["engine"] == "local"
        assert http.post("/core/setup", json={"model": "qwen3.5-2b", "accept_license": False}).status_code == 400
        r = http.post("/v1/chat/completions", json={"messages": [{"role": "user", "content": "こんにちは"}]})
        assert r.status_code == 503 and r.json()["error"]["code"] == "no_model" and "No model" in r.json()["error"]["message"]
        model()
        http.post("/core/models/qwen3.5-2b/start")
        while http.get("/core/status").json()["setup"]["state"] == "running":
            time.sleep(0.05)
        r = http.post("/v1/chat/completions", json={"messages": [{"role": "user", "content": "こんにちは"}]}).json()
        assert r["choices"][0]["message"]["content"].startswith("テストの返事") and r["route"]["destination"] == "local"
        stream = http.post("/v1/chat/completions", json={"stream": True, "messages": [{"role": "user", "content": "こんにちは"}]}).text
        assert stream.endswith("data: [DONE]\n\n") and '"finish_reason": "stop"' in stream


def test_other_sites_cannot_use_it():
    with TestClient(create_app(), base_url="http://127.0.0.1") as http:
        assert http.get("/core/status", headers={"Host": "evil.example"}).status_code == 403
        assert http.get("/core/status", headers={"Origin": "https://evil.example"}).status_code == 403
        assert http.get("/core/status", headers={"Origin": "http://127.0.0.1:9999"}).status_code == 403
        assert http.get("/core/status", headers={"Origin": "http://127.0.0.1"}).status_code == 200


def test_the_key_is_never_shown_or_written(home):
    with TestClient(create_app(), base_url="http://127.0.0.1") as http:
        assert http.put("/core/keys/openai", json={"key": "sk-very-secret-0001"}).json() == {"stored": "memory"}
        body = http.get("/core/settings").text
        assert "very-secret" not in body and json.loads(body)["keys"]["openai"]
    assert all(b"very-secret" not in p.read_bytes() for p in home.rglob("*") if p.is_file())


@pytest.mark.parametrize("version,ok", [((0, 0), False), ((14, 29), False), ((14, 40), True), ((14, 51), True)])
def test_old_msvc_runtime_is_reported_before_the_download(monkeypatch, version, ok):
    """llama.cpp hangs without a word when msvcp140.dll is too old (seen under Wine)."""
    monkeypatch.delenv("LLAMA_SERVER", raising=False)
    monkeypatch.setattr(runtime.sys, "platform", "win32")
    monkeypatch.setattr(runtime, "_msvc_version", lambda: version)
    if ok:
        runtime.LlamaRuntime.check_system()
    else:
        with pytest.raises(AIError) as e:
            runtime.LlamaRuntime.check_system()
        assert e.value.code == "vc_runtime_missing"


@pytest.mark.skipif(sys.platform == "win32", reason="Windows ends the model together with the app (job object)")
def test_a_model_left_behind_by_a_crash_is_ended(model, home):
    """The app dies without a chance to clean up. The next start must not leave several GB of memory occupied."""
    import os
    import subprocess
    import psutil
    from ai_core import runtime
    code = ("import os, sys; from ai_core import catalog, runtime; r = runtime.LlamaRuntime(); r.start(sys.argv[1]); "
            "print(r._proc.pid, flush=True); os._exit(1)")
    out = subprocess.run([sys.executable, "-c", code, model()], env=dict(os.environ), capture_output=True, text=True, timeout=30)
    left = psutil.Process(int(out.stdout))
    assert left.is_running() and left.status() != psutil.STATUS_ZOMBIE
    assert runtime.reap(os.environ["LLAMA_SERVER"]) == 1
    left.wait(5) if left.is_running() else None
    assert not left.is_running() or left.status() == psutil.STATUS_ZOMBIE
