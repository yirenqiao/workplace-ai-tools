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

sync = pytest.importorskip("playwright.sync_api")

PORT = 8891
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
    proc = subprocess.Popen([sys.executable, "-m", "helpdesk", "--no-browser", "--port", str(port)], env=env)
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
    p.on("console", lambda m: p.problems.append(m.text) if m.type in ("error", "warning") and not re.search(r"status of 4(00|09)", m.text) else None)
    p.on("request", lambda r: p.problems.append("outside: " + r.url) if "//127.0.0.1" not in r.url and not r.url.startswith(("data:", "blob:")) else None)
    yield p
    assert not p.problems
    context.close()


def shot(page, name):
    # nothing may stick out sideways and no key may be visible instead of a text
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
    text = page.inner_text("body")
    assert not re.search(r"\b(?:ask|mine|inbox|ticket|manuals|draft|insight|cards|alarm|kind|cat|state|event|people|sample|setup|models|savings|audit|settings|feature|error|why|reason|common|nav)\.[a-z_]+\b", text), (name, text)
    assert "undefined" not in text and "NaN" not in text and not re.search(r"\{\w+\}", text), name
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(SHOTS) / f"{name}.png"), full_page=True)


def button(page, name, exact=False):
    return page.get_by_role("button", name=name, exact=exact)


def write(page, text):
    page.locator(".composer textarea").fill(text)
    page.keyboard.press("Enter")


@pytest.mark.parametrize("page", [(1280, 800), (390, 844)], indirect=True, ids=["pc", "phone"])
def test_whole_tour(page, server):
    size = "pc" if page.viewport_size["width"] > 500 else "phone"
    page.goto(server)
    button(page, "合うモデルを見る").click(timeout=60000)
    button(page, "このモデルを使う").first.click(timeout=60000)
    button(page, "使いはじめる").click(timeout=60000)

    # an answer from the manual, solved without the staff
    page.get_by_text("書かずに電話してください").wait_for()
    shot(page, f"{size}-01-ask")
    button(page, "家からVPNにつながりません").click()
    button(page, "解決した", True).click()
    page.get_by_text("担当者の10分を減らせました").wait_for()
    shot(page, f"{size}-02-solved")

    # an emergency: contact at once, no AI
    write(page, "会社のスマホを、電車に置き忘れました")
    page.get_by_text("この相談には、AIは答えません").wait_for()
    assert page.locator(".phone b").inner_text() == "内線 555" and page.locator(".alarm .route").count() == 0
    page.get_by_text("緊急の相談が1件あります").wait_for()
    shot(page, f"{size}-03-alarm")
    button(page, "電話した").click()
    page.get_by_text("電話したことを記録しました").wait_for()
    write(page, "USBメモリが見つからないです")
    button(page, "緊急ではないので").click()
    button(page, "担当者に送る").last.wait_for()

    # a question that no manual covers -> staff
    button(page, "画面から消す").click()
    button(page, "オンライン会議で、自分の声").click()
    button(page, re.compile("担当者に送る")).click()
    page.get_by_label("補足").fill("ヘッドセットを使っています")
    page.get_by_role("dialog").get_by_role("button", name="担当者に送る").click()
    page.get_by_text("担当者に送りました（受付番号").wait_for()
    shot(page, f"{size}-04-sent")

    # the staff: the emergency first
    page.goto(server + "#inbox")
    assert "紛失・盗難" in page.locator("tbody tr").first.inner_text()
    shot(page, f"{size}-05-inbox")
    page.locator("tbody a").first.click()
    button(page, "自分が対応する").click()
    page.get_by_text("対応を始めました").wait_for()
    assert not page.get_by_text("緊急の相談が1件あります").count() and not button(page, "AIに下書き").count()
    page.get_by_label("対応の記録").or_(page.locator("textarea")).first.fill("端末を止めました。駅に連絡済みです。")
    button(page, "対応を終える").click()
    page.get_by_text("回答済み").first.wait_for()
    shot(page, f"{size}-06-emergency-done")

    # reply from a draft -> manual -> the next person gets the answer
    page.goto(server + "#inbox")
    page.get_by_role("link", name="オンライン会議で、自分の声").click()
    page.get_by_text("ヘッドセットを使っています").wait_for()
    page.locator(".source").first.wait_for()
    shot(page, f"{size}-07-ticket")
    button(page, "AIに下書きを作らせる").click()
    button(page, "回答欄に入れる").click()
    assert len(page.get_by_label("回答").input_value()) > 5
    page.get_by_label("回答").fill("Teamsの「デバイスの設定」を開きます。マイクをヘッドセットに変えます。")
    button(page, "回答を送る").click()
    button(page, "手順書の下書きを作る").click()
    page.get_by_text("公開すると、次から同じ相談に").wait_for()
    shot(page, f"{size}-08-draft")
    button(page, "公開する", True).click()
    page.get_by_text("もとの相談1件で探したところ、1件で").wait_for()
    shot(page, f"{size}-09-published")
    page.goto(server + "#ask")
    button(page, "画面から消す").click()
    write(page, "Web会議で、こちらの声が届かないようです")
    button(page, "解決した", True).wait_for()
    assert "デバイスの設定" in page.locator(".sources").text_content()
    shot(page, f"{size}-10-next-person")

    # edit a manual, bring the old text back
    page.goto(server + "#manuals")
    page.get_by_role("link", name="複合機で印刷できない").click()
    button(page, "直す").click()
    page.get_by_label("題名").fill("複合機で印刷できないとき")
    button(page, "保存する").click()
    page.get_by_text("前の版（1件）").click()
    button(page, "この版に戻す").click()
    page.get_by_role("heading", name="複合機で印刷できない", exact=True).wait_for()
    page.goto(server + "#manuals")
    page.locator("input[type=file]").set_input_files([{"name": "備品の借り方.txt", "mimeType": "text/plain", "buffer": "受付で名前を書きます。返す日を伝えます。".encode()}])
    page.get_by_text("1件取り込みました").wait_for()
    shot(page, f"{size}-11-manuals")

    # overview and the cards
    page.goto(server + "#insight")
    page.get_by_text("くり返し来るのに").wait_for()
    page.locator(".plot .col").last.hover()
    page.locator(".tip").get_by_text("手順書で解決").wait_for()
    shot(page, f"{size}-12-insight")
    page.goto(server + "#cards")
    button(page, "書き換える").first.click()
    page.get_by_label("電話", exact=True).fill("内線 119")
    page.get_by_role("dialog").get_by_role("button", name="保存する").click()
    page.get_by_text("内線 119").first.wait_for()
    page.goto(server + "#mine")
    page.get_by_text("届いた").or_(page.get_by_text("回答済み")).first.wait_for()
    for name, text in (("savings", "今月の削減効果"), ("audit", "照合番号"), ("models", "モデルの一覧"), ("settings", "社員と担当者")):
        page.goto(server + "#" + name)
        page.get_by_text(text).first.wait_for()
        page.wait_for_timeout(300)
        shot(page, f"{size}-13-{name}")

    # the other two languages, same screens
    for code in ("zh", "en"):
        page.get_by_label(re.compile("表示する言語|显示语言|Language")).first.select_option(code)
        for name in ("ask", "mine", "inbox", "inbox/1", "manuals", "manuals/1", "insight", "cards", "savings", "audit", "settings"):
            page.goto(server + "#" + name)
            page.wait_for_timeout(400)
            shot(page, f"{size}-{code}-{name.replace('/', '-')}")


@pytest.mark.parametrize("server", [False], indirect=True)
def test_without_ai(page, server):
    page.goto(server)
    button(page, "AIなしで始める").click(timeout=60000)
    button(page, "パスワードを何回か").click()
    page.get_by_text("AIを使わずに、相談に近い手順書をそのまま表示します").wait_for()
    shot(page, "pc-20-no-ai")
    button(page, "解決した", True).click()
    page.goto(server + "#insight")
    button(page, "手順書の下書きを作る").first.click()
    page.get_by_text("AIを使わずに、回答を1文ずつ手順に分けました").wait_for()
    shot(page, "pc-21-draft-no-ai")
    page.goto(server + "#settings")
    button(page, "見本を削除する").click()
    page.get_by_role("dialog").get_by_role("button", name="見本を削除する").click()
    page.goto(server + "#inbox")
    page.get_by_text("未回答の相談はありません").wait_for()
    page.goto(server + "#insight")
    page.get_by_text("この30日間の回答は、まだありません").wait_for()
    shot(page, "pc-22-empty")


def test_two_windows(page, server):
    """What the staff has open changes by itself, and a stale window cannot overwrite anything."""
    page.goto(server)
    button(page, "AIなしで始める").click(timeout=60000)
    page.locator("nav.nav").wait_for()
    page.goto(server + "#inbox")
    page.locator("tbody tr").first.wait_for()
    second = page.context.new_page()
    second.set_default_timeout(10000)
    second.goto(server + "#ask")
    write(second, "不審なメールが届きました")
    second.get_by_text("AIは答えません").wait_for()
    page.get_by_text("緊急の相談が1件あります").wait_for()
    page.get_by_role("link", name="不審なメールが届きました").first.wait_for()
    page.get_by_role("link", name="予定表を部署の").click()
    button(page, "自分が対応する").wait_for()
    url = page.url
    second.goto(url)
    second.reload()
    button(second, "自分が対応する").click()
    second.get_by_text("対応を始めました").wait_for()
    button(page, "自分が対応する").click()
    page.get_by_text("ほかの画面で先に変更されました").wait_for()
    second.close()


SLOW = """{ const real = window.fetch; window.delay = 0;          // a PC on which every save takes a moment
  window.fetch = async (url, o) => { if (o?.method && o.method !== "GET") await new Promise((r) => setTimeout(r, window.delay)); return real(url, o); }; }"""


def instead(page, field, text, delay=120):
    """Clicks into the field and writes something else, as a person does."""
    field.click()
    page.keyboard.press("Control+A")
    page.keyboard.type(text, delay=delay)


@pytest.mark.parametrize("server", [False], indirect=True)
def test_what_is_being_typed_is_never_lost(page, server):
    """An answer that is half written stays, whatever else is changed on the ticket."""
    page.add_init_script(SLOW)
    page.goto(server)
    button(page, "AIなしで始める").click(timeout=60000)
    page.locator("nav.nav").wait_for()
    page.goto(server + "#inbox")
    page.get_by_role("link", name="予定表を部署の").click()
    answer, category = page.get_by_label("回答", exact=True), page.locator(".desk select")
    answer.fill("先に書いた分。")
    old = category.input_value()
    category.select_option(next(v for v in category.locator("option").evaluate_all("(all) => all.map((o) => o.value)") if v != old))          # a quick PC makes no difference
    page.wait_for_timeout(700)
    assert answer.input_value() == "先に書いた分。"
    page.evaluate("delay = 600")
    category.select_option(old)
    button(page, "自分が対応する").click()          # two changes at once: the second must not be refused as made on an old version
    answer.click()
    page.keyboard.press("Control+End")
    page.keyboard.type("保存中に書いた分。", delay=200)
    page.locator(".row.between select").last.select_option(index=1)          # another member of the staff
    page.wait_for_timeout(1000)
    assert answer.input_value() == "先に書いた分。保存中に書いた分。"
    button(page, "回答を送る").click()
    page.get_by_role("heading", name="この回答を手順書にする").wait_for()
    stored = page.request.get(server + "api/tickets/" + page.url.split("/")[-1]).json()
    assert (stored["answer"], stored["status"], stored["category"]) == ("先に書いた分。保存中に書いた分。", "answered", old)

    page.goto(server + "#settings")
    people = page.locator("section.panel", has=page.get_by_role("heading", name="社員と担当者"))
    name, words = people.locator("input").first, page.locator(".field textarea")
    words.fill("社外秘の案件名")
    name.fill("架空 一郎")
    button(page, "追加").click()
    instead(page, name, "架空 二郎", 160)
    people.get_by_text("架空 一郎").wait_for()
    assert (name.input_value(), words.input_value()) == ("架空 二郎", "社外秘の案件名")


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
