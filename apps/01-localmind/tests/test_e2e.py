"""Clicks through every screen in a real browser, with the stand-in model.

Run:  pytest tests/test_e2e.py         (needs: pip install playwright && playwright install chromium)
SHOTS=folder saves a screenshot of every screen.
"""
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest
from helpers import start_without_ai

sync = pytest.importorskip("playwright.sync_api")
from ai_core import catalog  # noqa: E402

PORT = 8791
SHOTS = os.environ.get("SHOTS")


@pytest.fixture(scope="module")
def browser():
    with sync.sync_playwright() as p:
        try:
            b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None, args=["--lang=ja-JP"])
        except sync.Error as exc:
            pytest.skip(f"no browser: {exc}")
        yield b
        b.close()


@pytest.fixture
def server(home, request, model):
    port = PORT + int(os.environ.get("PYTEST_XDIST_WORKER", "gw0")[2:])
    if getattr(request, "param", True):
        model("qwen3.5-2b"), model("qwen3.5-4b")
    env = dict(os.environ, GENBA_AI_HOME=str(home), LLAMA_SERVER=os.environ.get("LLAMA_SERVER", ""), PYTHONIOENCODING="utf-8")
    proc = subprocess.Popen([sys.executable, "-m", "localmind", "--no-browser", "--port", str(port)], env=env)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(100):
        try:
            opener.open(f"http://127.0.0.1:{port}/", timeout=1)
            break
        except OSError:
            time.sleep(0.2)
    yield f"http://127.0.0.1:{port}/"
    proc.terminate()
    proc.wait(15)


@pytest.fixture
def page(browser, request):
    width, height = getattr(request, "param", (1280, 800))
    context = browser.new_context(viewport={"width": width, "height": height}, locale="ja-JP")
    context.add_init_script("try { localStorage.getItem('lang') || localStorage.setItem('lang', 'ja') } catch {}")  # these tests read the Japanese screens
    p = context.new_page()
    p.set_default_timeout(10000)
    p.problems = []
    p.on("pageerror", lambda e: p.problems.append(str(e)))
    p.on("console", lambda m: p.problems.append(m.text) if m.type in ("error", "warning")
         and "status of 400" not in m.text else None)     # a refused file is a 400 and is shown to the user
    p.on("request", lambda r: p.problems.append("outside: " + r.url) if "//127.0.0.1" not in r.url and not r.url.startswith(("data:", "blob:")) else None)
    yield p
    assert not p.problems
    context.close()


def shot(page, name):
    # nothing may stick out sideways and no key may be visible instead of a text
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
    text = page.inner_text("body")
    assert not re.search(r"\b(?:ask|docs|night|setup|models|hw|health|savings|audit|settings|error|why|reason|common|nav)\.[a-z_]+\b", text), (name, text)
    assert "undefined" not in text and "NaN" not in text and not re.search(r"\{\w+\}", text), name
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(SHOTS) / f"{name}.png"), full_page=True)


def button(page, name):
    return page.get_by_role("button", name=name)


def setup(page, server):
    page.goto(server)
    button(page, "合うモデルを見る").click(timeout=60000)
    button(page, "このモデルを使う").first.click(timeout=60000)
    button(page, "使いはじめる").click(timeout=60000)
    page.locator("nav.nav").wait_for()


@pytest.mark.parametrize("page", [(1280, 800), (390, 844)], indirect=True, ids=["pc", "phone"])
def test_whole_tour(page, server):
    size = "pc" if page.viewport_size["width"] > 500 else "phone"
    page.goto(server)
    button(page, "合うモデルを見る").wait_for(timeout=60000)
    shot(page, f"{size}-01-check")
    button(page, "合うモデルを見る").click()
    button(page, "このモデルを使う").first.wait_for(timeout=60000)
    shot(page, f"{size}-02-recommend")
    button(page, "このモデルを使う").first.click()
    button(page, "使いはじめる").wait_for(timeout=60000)
    shot(page, f"{size}-03-ready")
    button(page, "使いはじめる").click()

    # question -> answer with source -> useful
    button(page, "大阪に出張するとき").click()
    button(page, "役に立った").click(timeout=20000)
    page.get_by_text("5分の削減として記録しました").wait_for()
    assert "13,000円" in page.inner_text(".a .body")
    page.locator("button.cite").first.click()
    assert "上限は1泊10,000円とする" in page.inner_text(".source.on")
    page.get_by_text("理由").click()
    page.get_by_text("「社内だけで処理する」設定です。").wait_for()
    shot(page, f"{size}-04-answer")
    page.locator("textarea").fill("社員食堂のメニューは？")
    page.keyboard.press("Enter")
    page.get_by_text("登録した資料に答えがありません").wait_for()
    shot(page, f"{size}-05-not-found")
    page.get_by_label("登録した資料をもとに答える").uncheck()
    page.locator("textarea").fill("お礼のメールを書いて")
    page.keyboard.press("Enter")
    page.get_by_text("資料を使わない答えです").wait_for()

    # documents
    page.goto(server + "#docs")
    page.locator("input[type=file]").set_input_files([
        {"name": "駐車場.txt", "mimeType": "text/plain", "buffer": "駐車場の料金は1日500円です。".encode()},
        {"name": "壊れた.pdf", "mimeType": "application/pdf", "buffer": b"broken"}])
    page.get_by_text("1件追加しました").wait_for()
    page.get_by_label("機密度: 駐車場.txt").select_option("confidential")
    page.get_by_text("保存しました").wait_for()
    button(page, "駐車場.txt").click()
    page.get_by_role("dialog").get_by_text("駐車場の料金は1日500円です。").wait_for()
    button(page, "閉じる").click()
    row = page.get_by_role("row").filter(has_text="駐車場.txt")
    row.get_by_role("button", name="削除").click()
    page.get_by_role("dialog").get_by_role("button", name="削除").click()
    row.wait_for(state="detached")
    shot(page, f"{size}-06-docs")

    # night analysis -> report -> confirm
    page.goto(server + "#night")
    button(page, "今すぐ分析する").wait_for()
    page.get_by_label("毎日、決まった時刻に分析する").check()
    page.get_by_text("毎日22:00に分析します").wait_for()
    shot(page, f"{size}-07-night")
    button(page, "今すぐ分析する").click()
    button(page, "内容を確認した").click(timeout=40000)
    page.get_by_text("60分の削減として記録しました").wait_for()
    assert "180の差" in page.inner_text("body") and "両方の原文で確認済み" in page.inner_text("body")
    shot(page, f"{size}-08-report")
    page.get_by_text("一覧に戻る").click()
    page.get_by_text("これまでのレポート").wait_for()

    for name, text in (("models", "モデルの一覧"), ("savings", "今月の削減効果"), ("audit", "照合番号"), ("settings", "AIの使い方")):
        page.goto(server + "#" + name)
        page.get_by_text(text).first.wait_for()
        page.wait_for_timeout(500)
        shot(page, f"{size}-09-{name}")
    page.goto(server + "#savings")
    assert "65分 ÷ 60" in page.inner_text(".page") or page.get_by_text("65分 ÷ 60").wait_for() is None

    # the other two languages, same screens
    for code in ("zh", "en"):
        page.get_by_label(re.compile("表示する言語|显示语言|Language")).first.select_option(code)
        for name in ("ask", "docs", "night", "models", "savings", "audit", "settings"):
            page.goto(server + "#" + name)
            page.wait_for_timeout(500)
            shot(page, f"{size}-{code}-{name}")
            if name == "ask":       # answers from before the switch follow the language too
                assert page.get_by_role("button", name={"zh": "有帮助", "en": "This helped"}[code]).count()


def test_settings_and_external_api(page, server, api):
    """Splitting by sensitivity: confirm before sending, confidential stays inside, a dead API falls back."""
    setup(page, server)
    page.goto(server + "#settings")
    page.get_by_label("機密度で使い分ける").check()
    page.get_by_label("サービス").select_option("compatible")
    page.get_by_label("接続先").fill(api.url + "/v1")
    page.get_by_label("APIキー").fill("test-key-12345")
    button(page, "一覧から選ぶ").click()
    button(page, "このモデルにする").click()
    page.get_by_text("機密度で使い分け", exact=True).wait_for()
    assert page.get_by_label("モデル名").input_value() == "fake-1"
    shot(page, "pc-10-external")

    page.goto(server + "#ask")
    page.get_by_label("登録した資料をもとに答える").uncheck()
    page.locator("textarea").fill("日本の祝日を1つ教えて")
    page.keyboard.press("Enter")
    page.get_by_role("dialog").get_by_text("日本の祝日を1つ教えて").wait_for()
    shot(page, "pc-11-confirm")
    assert not [r for r in api.requests if r["raw"]]
    button(page, "この内容で送る").click()
    page.get_by_text(api.reply).wait_for()
    page.get_by_text("社外のAPI").first.wait_for()
    sync.expect(button(page, "質問する")).to_be_enabled()       # a question during an answer is not sent

    page.locator("textarea").fill("田中太郎さんの電話は090-1234-5678です。お礼の文を書いて")
    page.keyboard.press("Enter")
    page.get_by_text("テストの返事です").wait_for()
    sync.expect(button(page, "質問する")).to_be_enabled()
    assert "090-1234" not in api.sent

    # the conversation now contains a phone number, so nothing of it may go out any more
    page.locator("textarea").fill("もう少し短くして")
    page.keyboard.press("Enter")
    page.get_by_text("テストの返事です").nth(1).wait_for()
    assert "090-1234" not in api.sent and "短くして" not in api.sent

    button(page, "会話を消す").click()
    page.get_by_label("登録した資料をもとに答える").uncheck()
    api.status = 401
    page.locator("textarea").fill("日本の祝日を2つ教えて")
    page.keyboard.press("Enter")
    button(page, "この内容で送る").click()
    page.get_by_text("APIキーが正しくないか").wait_for()
    page.get_by_text("日本の祝日を2つ教えて").nth(1).wait_for()
    assert page.locator(".route .tag").first.inner_text() == "社内で処理"      # the local model answered, so the label says so
    shot(page, "pc-12-fallback")


@pytest.mark.parametrize("server", [False], indirect=True)
def test_without_ai(page, server):
    page.goto(server)
    button(page, "AIなしで始める").click(timeout=60000)
    button(page, "大阪に出張するとき").click()
    page.get_by_text("AIを使わずに、質問に近い箇所をそのまま表示します").wait_for()
    assert "13,000円" in page.inner_text(".source")
    shot(page, "pc-13-no-ai")
    page.goto(server + "#night")
    button(page, "今すぐ分析する").wait_for()
    late = []       # the analysis ends exactly between two questions of the page: "running" first, finished at the next look

    def still_running(route):
        if route.request.method != "GET" or late:
            return route.continue_()
        answer = route.fetch()
        late.append(1)
        route.fulfill(response=answer, json={**answer.json(), "progress": {"state": "running", "report": 1, "phase": "rules", "step": 0, "total": 1}})
    page.route("**/api/night", still_running)
    button(page, "今すぐ分析する").click()
    page.get_by_text("AIを使わずに、計算と期限だけを確かめました").wait_for(timeout=20000)
    assert late
    assert "180の差" in page.inner_text("body")
    shot(page, "pc-14-report-no-ai")


def test_the_savings_page_is_clean_before_anything_is_recorded(page, server):
    start_without_ai(page, server)
    page.goto(server + "#savings")
    page.get_by_text("まだ記録がありません").wait_for()
    assert page.evaluate("[...document.querySelectorAll('.page .stack')].flatMap((x) => [...x.childNodes]).filter((n) => n.nodeType === 3).map((n) => n.data)") == []


def test_a_new_answer_is_not_hidden_behind_the_input_box(page, server):
    start_without_ai(page, server, delay=0)
    page.goto(server + "#ask")
    box = page.locator(".composer textarea")
    for n, question in enumerate(("大阪のホテルは1泊いくらまで？", "出張費の締め切りは？", "パソコンをなくしたら？"), 1):
        box.fill(question)
        page.keyboard.press("Enter")
        page.locator(".thread .a").nth(n - 1).locator(".source").first.wait_for()
        page.wait_for_timeout(500)
        top, composer, asked = page.evaluate("[...document.querySelectorAll('.thread .a')].at(-1).getBoundingClientRect().top"), page.locator(".composer").bounding_box()["y"], page.locator(".thread .q").last.bounding_box()["y"]
        assert asked > 60 and top + 100 < composer, (n, asked, top, composer)          # the question and the first lines of the answer can be read


SLOW = """{ const real = window.fetch; window.delay = 0;          // a PC on which every save takes a moment
  window.fetch = async (url, o) => { if (o?.method && o.method !== "GET") await new Promise((r) => setTimeout(r, window.delay)); return real(url, o); }; }"""


def instead(page, field, text, delay=120):
    """Clicks into the field and writes something else, as a person does."""
    field.click()
    page.keyboard.press("Control+A")
    page.keyboard.type(text, delay=delay)


def by_keyboard(page, field, kind, keys):
    """Types a date or a time, and says what the same keys give in a field that nobody saves: which part comes first depends on the language of the browser."""
    page.evaluate("([kind, value]) => { const x = document.createElement('input'); x.type = kind; x.id = 'probe'; x.value = value; document.body.append(x); x.focus(); }", [kind, field.input_value()])
    page.keyboard.type(keys)
    want = page.evaluate("() => { const v = probe.value; probe.remove(); return v; }")
    field.focus()
    page.keyboard.type(keys, delay=90)
    return want


@pytest.mark.parametrize("server", [False], indirect=True)
def test_what_is_being_typed_is_never_lost(page, server):
    """The pages that every app shares, and the time for the night: the answer to a save arrives while the next field is being filled in."""
    page.add_init_script(SLOW)
    page.goto(server)
    button(page, "AIなしで始める").click(timeout=60000)
    page.locator("nav.nav").wait_for()
    page.goto(server + "#settings")
    words = page.locator(".field textarea")
    words.wait_for()
    page.evaluate("delay = 600")
    words.fill("社外秘の案件名")          # not saved yet
    page.get_by_label("機密度で使い分ける").check()
    page.get_by_label("サービス").select_option("anthropic")
    instead(page, page.get_by_label("APIキー"), "test-key-0123456789", 60)
    page.get_by_role("group").locator("input[type=radio]:not(:checked)").click()
    instead(page, page.get_by_label("モデル名"), "test-model", 120)
    page.wait_for_timeout(1500)
    assert [f.input_value() for f in (words, page.get_by_label("APIキー"), page.get_by_label("モデル名"))] == ["社外秘の案件名", "test-key-0123456789", "test-model"]
    page.locator(".field button", has_text="保存").click()
    page.wait_for_timeout(1000)
    stored = page.request.get(server + "core/settings").json()
    assert (stored["extra_confidential"], stored["engine"], stored["provider"]) == (["社外秘の案件名"], "auto", "anthropic")
    assert page.get_by_label("APIキー").input_value() == "test-key-0123456789"          # has a button of its own

    page.goto(server + "#savings")
    fields = page.locator("input[type=number]")
    fields.first.fill("3000")
    page.locator("button.primary", has_text="保存").click()
    instead(page, fields.nth(1), "12345", 180)
    page.wait_for_timeout(1000)
    assert fields.nth(1).input_value() == "12345" and page.request.get(server + "core/settings").json()["hourly_wage"] == 3000

    page.goto(server + "#night")
    time_ = page.locator("input[type=time]")
    time_.wait_for()
    for delay in (0, 600):          # a quick PC makes no difference
        page.evaluate(f"delay = {delay}")
        want = by_keyboard(page, time_, "time", "0315" if delay else "0420")
        page.wait_for_timeout(2500)
        assert time_.input_value() == want == page.request.get(server + "api/night").json()["schedule"]["at"]
        page.locator("label.check input").first.focus()          # the next round begins at the first part again


def test_first_start_is_in_english(browser, server):
    """A visitor who has chosen nothing sees English, whatever the language of the browser. Japanese and Chinese stay one click away."""
    context = browser.new_context(locale="ja-JP")
    p = context.new_page()
    p.goto(server)
    choice = p.locator("#root select").first
    choice.wait_for()
    assert p.evaluate("document.documentElement.lang") == "en"
    assert choice.input_value() == "en" and sorted(choice.locator("option").evaluate_all("all => all.map((o) => o.value)")) == ["en", "ja", "zh"]
    context.close()
