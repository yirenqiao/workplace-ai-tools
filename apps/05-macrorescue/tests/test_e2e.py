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
import zipfile
from pathlib import Path

import pytest

sync = pytest.importorskip("playwright.sync_api")

PORT = 8961
SHOTS = os.environ.get("SHOTS")
SAMPLES = Path(__file__).resolve().parents[1] / "macrorescue" / "sample_data"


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
def server(home, model):
    port = PORT + int(os.environ.get("PYTEST_XDIST_WORKER", "gw0")[2:])
    model("qwen3.5-2b"), model("qwen3.5-4b")
    env = dict(os.environ, GENBA_AI_HOME=str(home), LLAMA_SERVER=os.environ.get("LLAMA_SERVER", ""), PYTHONIOENCODING="utf-8")
    proc = subprocess.Popen([sys.executable, "-m", "macrorescue", "--no-browser", "--port", str(port)], env=env)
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
    context = browser.new_context(viewport={"width": width, "height": height}, locale="ja-JP", accept_downloads=True)
    context.add_init_script("try { localStorage.getItem('lang') || localStorage.setItem('lang', 'ja') } catch {}")  # these tests read the Japanese screens
    p = context.new_page()
    p.set_default_timeout(10000)
    p.problems = []
    p.on("pageerror", lambda e: p.problems.append(str(e)))
    p.on("console", lambda m: p.problems.append(m.text) if m.type in ("error", "warning") and not re.search(r"status of 4(00|04|09)", m.text) else None)
    p.on("request", lambda r: p.problems.append("outside: " + r.url) if "//127.0.0.1" not in r.url and not r.url.startswith(("data:", "blob:")) else None)
    yield p
    assert not p.problems
    context.close()


def shot(page, name):
    # nothing may stick out sideways and no key may be visible instead of a text
    wide = page.evaluate("[...document.querySelectorAll('body *')].filter((e) => e.getBoundingClientRect().right > innerWidth + 1 && !e.closest('.scroll, .tabs, .nav')).map((e) => e.tagName + '.' + e.className + ' ' + e.textContent.slice(0, 40))")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (name, wide[:5])
    text = page.inner_text("body")
    assert not re.search(r"\b(?:home|state|sample|lock|tab|start|sum|area|purpose|ask|code|rules|risks|risk|why_not|out|cmp|hand|note|open|setup|models|savings|audit|settings|feature|error|why|reason|common|nav|x|rule)\.[a-z_]{3,}\b", text), (name, text)
    assert "undefined" not in text and "NaN" not in text and "[object" not in text, name
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(SHOTS) / f"{name}.png"), full_page=True)


def button(page, name, exact=False):
    return page.get_by_role("button", name=name, exact=exact)


def tab(page, name):
    page.locator(".tabs a", has_text=name).click()
    page.locator(".tabs a[aria-current]", has_text=name).wait_for()


@pytest.mark.parametrize("page", [(1280, 800), (390, 844)], indirect=True, ids=["pc", "phone"])
def test_whole_tour(page, server, tmp_path):
    size = "pc" if page.viewport_size["width"] > 500 else "phone"
    page.goto(server)
    button(page, "合うモデルを見る").click(timeout=60000)
    button(page, "このモデルを使う").first.click(timeout=60000)
    button(page, "使いはじめる").click(timeout=60000)

    page.get_by_role("link", name="月次売上集計").wait_for()
    shot(page, f"{size}-01-list")
    page.get_by_role("link", name="月次売上集計").click()
    page.get_by_role("heading", name="何のためのマクロか").wait_for()
    assert "シート「月次集計」のボタン「集計する」" in page.inner_text("body")
    shot(page, f"{size}-02-overview")

    # the AI sums it up; the summary goes into the handover document
    button(page, "AIにもまとめてもらう").click()
    button(page, "このまとめを引継書に入れる").click(timeout=30000)
    page.get_by_text("引継書の「目的」に入れました").wait_for()
    button(page, "どんなときに値引きしますか？").click()
    page.locator("article.a").last.locator(".note.ok, .note.bad").first.wait_for(timeout=30000)
    shot(page, f"{size}-03-asked")

    # line by line
    tab(page, "説明とコード")
    page.locator(".code [data-line='51']").wait_for()
    assert "丸めた値（ちょうど半分は偶数側）" in page.inner_text(".code")
    button(page, "Python", True).click()
    assert "税 = CCur(Round(" in page.inner_text(".code")
    button(page, "内容を確かめた").click()
    page.get_by_text("60分の削減として数えます").wait_for()
    shot(page, f"{size}-04-code")
    with page.expect_download() as d:
        page.get_by_role("link", name="Python 一式をダウンロード").click()
    d.value.save_as(tmp_path / "p.zip")
    assert "macro.py" in zipfile.ZipFile(tmp_path / "p.zip").namelist()

    # the buried rules, and an answer to one of them. The server is slow here: the note must not undo the click before it
    page.evaluate("() => { const f = window.fetch; window.fetch = (u, o) => o?.method === 'PUT' ? new Promise((r) => setTimeout(r, window.wait ?? 400)).then(() => f(u, o)) : f(u, o); }")
    tab(page, "埋もれた決まり")
    card = page.locator("article.rule", has_text="T015")
    card.get_by_role("button", name="人に聞く").click()
    card.locator("input").fill("営業課長に聞く")
    card.locator("input").press("Tab")
    page.get_by_text(re.compile("件のうち 1 件を確かめました")).wait_for()
    shot(page, f"{size}-05-rules")
    page.evaluate("wait = 1500")          # away and back again while the note is still being saved
    card.locator("input").fill("営業課長に聞く。")
    card.locator("input").press("Tab")
    card.get_by_role("link").first.click()
    page.locator(".code .on").first.wait_for()
    page.go_back()
    assert page.locator("article.rule", has_text="T015").locator("input").input_value() == "営業課長に聞く。"
    page.evaluate("wait = 400")
    tab(page, "注意")
    shot(page, f"{size}-06-risks")

    # old against new: the same, then with two mistakes
    tab(page, "古い版と比べる")
    button(page, "動かして比べる").click()
    page.get_by_text("57 マスを書きかえ、すべて同じ結果でした").wait_for(timeout=30000)
    page.get_by_text("このデータでは確かめられていない行").wait_for()
    shot(page, f"{size}-07-same")
    page.get_by_label("よくある間違いを2つ入れた版の結果").check()
    button(page, "動かして比べる").click()
    page.get_by_text("12 マスが違います").wait_for(timeout=30000)
    page.locator("td.diff").first.wait_for()
    assert page.locator("td.diff").count() == 12 and "T015" in page.locator(".cause", has_text="45行目").locator(".behind li").first.inner_text()
    shot(page, f"{size}-08-different")

    # a file of one's own: the workbook that was saved after the run
    page.reload()
    page.locator("fieldset input[type=file]").first.set_input_files(SAMPLES / "月次売上集計_実行後.xlsx")
    page.locator("details summary", has_text="細かい指定").click()
    page.get_by_label("古い版を動かした日").fill("2026-07-01")
    page.get_by_label("変換した Python を動かす").check()
    button(page, "動かして比べる").click()
    page.get_by_text("57 マスを書きかえ、すべて同じ結果でした").wait_for(timeout=30000)
    page.get_by_text("前の結果").click()
    assert page.locator("details ul.small li").count() == 3

    tab(page, "引継書")
    assert page.get_by_label("目的").input_value()
    page.get_by_label("今の担当").fill("経理課 山口")
    with page.expect_download() as d:
        button(page, "引継書をダウンロード").click()
    d.value.save_as(tmp_path / "h.docx")
    assert "経理課 山口" in zipfile.ZipFile(tmp_path / "h.docx").read("word/document.xml").decode()
    shot(page, f"{size}-09-handover")

    # a macro that touches things outside is explained, but not started
    page.goto(server + "#macros")
    page.get_by_role("link", name="請求書作成").click()
    tab(page, "古い版と比べる")
    page.get_by_text("自動では動かしません").wait_for()
    assert page.get_by_label("変換した Python を動かす").count() == 0
    shot(page, f"{size}-10-outside")
    page.goto(server + "#savings")
    page.get_by_text("新旧の見比べ").first.wait_for()
    shot(page, f"{size}-11-savings")


def test_own_file_without_ai_and_in_other_languages(page, server, tmp_path):
    page.goto(server)
    button(page, "AIなしで始める").first.click(timeout=20000)
    page.locator("input[type=file]").wait_for(state="attached")
    (tmp_path / "日報.bas").write_bytes('Attribute VB_Name = "日報"\r\nSub 日報集計()\r\n\' 1時間未満は切り捨て\r\nIf InputBox("何月ですか？") = "" Then Exit Sub\r\nRange("A1").Value = Int(Range("B1").Value)\r\nEnd Sub\r\n'.encode("cp932"))
    page.locator("input[type=file]").set_input_files(tmp_path / "日報.bas")
    page.get_by_role("heading", name="日報", exact=True).wait_for()
    tab(page, "古い版と比べる")
    page.get_by_text("このファイルはコードだけなので").wait_for()
    assert page.get_by_label("何月ですか？").is_visible()
    page.get_by_label("比べずに、新しい版だけ動かす").check()
    button(page, "動かす", True).click()
    page.get_by_text("実行前のブック（.xlsx）を選んでください").wait_for()
    for lang, word in (("zh", "与旧版对比"), ("en", "Compare with the old one")):
        page.get_by_label(re.compile("言語|语言|Language")).select_option(lang)
        page.goto(server + "#macros")
        page.get_by_role("link", name="月次売上集計").click()
        page.locator(".tabs a", has_text=word).wait_for()
        for i in range(1, 6):
            page.locator(".tabs a").nth(i).click()
            page.locator(f".tabs a:nth-child({i + 1})[aria-current]").wait_for()
            shot(page, f"{lang}-{i}")


SLOW = """{ const real = window.fetch; window.delay = 0;          // a PC on which every save takes a moment
  window.fetch = async (url, o) => { if (o?.method && o.method !== "GET") await new Promise((r) => setTimeout(r, window.delay)); return real(url, o); }; }"""


def instead(page, field, text, delay=120):
    """Clicks into the field and writes something else, as a person does."""
    field.click()
    page.keyboard.press("Control+A")
    page.keyboard.type(text, delay=delay)


def test_what_is_being_typed_is_never_lost(page, server):
    """The notes for the handover are written on while they are saved, and stay when the macro gets another name."""
    page.add_init_script(SLOW)
    page.goto(server)
    button(page, "AIなしで始める").first.click(timeout=60000)
    page.get_by_role("link", name="月次売上集計").click()
    tab(page, "引継書")
    fields = page.locator("label.field input[type=text]")
    fields.first.wait_for()
    page.evaluate("delay = 600")
    fields.nth(0).fill("営業部")
    page.locator("section.panel button", has_text="保存").click()
    instead(page, fields.nth(1), "毎月5日に実行する", 150)
    page.wait_for_timeout(1000)
    assert [fields.nth(n).input_value() for n in (0, 1)] == ["営業部", "毎月5日に実行する"]
    page.locator("button.quiet").first.click()
    page.get_by_role("dialog").locator("input").fill("月次売上集計（新）")
    page.get_by_role("dialog").locator("button.primary").click()
    page.get_by_role("heading", name="月次売上集計（新）").wait_for()
    assert fields.nth(1).input_value() == "毎月5日に実行する"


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
