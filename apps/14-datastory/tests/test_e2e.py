"""Clicks through every screen in a real browser, with the stand-in model, and opens the exported file by itself.

Run:  pytest tests/test_e2e.py         (needs: pip install playwright && playwright install chromium)
SHOTS=folder saves a screenshot of every screen.
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest
from helpers import start_without_ai, until

sync = pytest.importorskip("playwright.sync_api")

PORT = 9061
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
def server(home, model, request):
    port = PORT + int(os.environ.get("PYTEST_XDIST_WORKER", "gw0")[2:])
    model("qwen3.5-2b"), model("qwen3.5-4b")
    env = dict(os.environ, GENBA_AI_HOME=str(home), LLAMA_SERVER=os.environ.get("LLAMA_SERVER", ""), PYTHONIOENCODING="utf-8", **getattr(request, "param", {}))
    proc = subprocess.Popen([sys.executable, "-m", "datastory", "--no-browser", "--port", str(port)], env=env)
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
    width, height = getattr(request, "param", (1366, 800))
    context = browser.new_context(viewport={"width": width, "height": height}, locale="ja-JP", accept_downloads=True)
    context.add_init_script("try { localStorage.getItem('lang') || localStorage.setItem('lang', 'ja') } catch {}")  # these tests read the Japanese screens
    p = context.new_page()
    p.set_default_timeout(10000)
    p.problems = []
    p.on("pageerror", lambda e: p.problems.append(str(e)))
    p.on("console", lambda m: p.problems.append(m.text) if m.type in ("error", "warning") and not re.search(r"status of 4(00|04|09)", m.text) else None)
    p.on("request", lambda r: p.problems.append("outside: " + r.url) if "//127.0.0.1" not in r.url and not r.url.startswith(("data:", "blob:", "file:")) else None)
    yield p
    assert not p.problems
    context.close()


def shot(page, name):
    # nothing may stick out sideways and no key may be visible instead of a text
    wide = page.evaluate("[...document.querySelectorAll('body *')].filter((e) => e.getBoundingClientRect().right > innerWidth + 1 && !e.closest('.scroll, .nav, .glass, svg')).map((e) => e.tagName + '.' + e.className)")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (name, wide[:5])
    text = page.inner_text("body")
    assert not re.search(r"\b(?:home|read|story|kind|why|drop|proof|page|calc|sample|setup|models|savings|audit|settings|feature|error|reason|common|nav|time|base|phrase)\.[a-z_]+\b", text), name
    assert "undefined" not in text and "NaN" not in text and "[object" not in text and not re.search(r"\b(?:false|null)\b", text), name
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(SHOTS) / f"{name}.png"))


def button(page, name, exact=False):
    return page.get_by_role("button", name=name, exact=exact)


def make(page, sample="港町の観光施設"):
    page.locator(".card", has_text=sample).get_by_role("button").click()
    page.locator(".roles").wait_for()
    button(page, "この読み方で、記事を作る").click()
    page.locator(".write textarea").first.wait_for()
    page.frame_locator("iframe").locator("h1").wait_for()


def save(page, press, tmp_path):
    with page.expect_download() as d:
        press.click()
    path = tmp_path / d.value.suggested_filename
    d.value.save_as(path)
    return path


def read_through(page):
    """Scrolls like a reader: every step must become the active one, and its chart must be drawn."""
    n = page.locator(".step").count()
    for i in range(n):
        page.evaluate("(i) => { const s = document.querySelectorAll('.step')[i], r = s.getBoundingClientRect(); scrollBy(0, innerWidth <= 860 ? r.top - innerHeight * .6 : r.top + r.height / 2 - innerHeight / 2); }", i)
        until(page, "(i) => document.querySelectorAll('.step')[i].classList.contains('on')", i)
        assert page.evaluate("(i) => document.querySelectorAll('.step')[i].closest('.scene').querySelector('.chart svg').childElementCount", i) > 0
    return n


@pytest.mark.parametrize("page", [(1366, 800), (390, 844)], indirect=True, ids=["pc", "phone"])
def test_whole_tour(page, server, tmp_path):
    size = "pc" if page.viewport_size["width"] > 500 else "phone"
    page.goto(server)
    button(page, "合うモデルを見る").click(timeout=60000)
    button(page, "このモデルを使う").first.click(timeout=60000)
    button(page, "使いはじめる").click(timeout=60000)
    page.locator(".drop").wait_for()
    shot(page, f"{size}-01-home")

    # how the file was read
    page.locator(".card", has_text="港町の観光施設").get_by_role("button").click()
    page.get_by_text("見出しの上の1行").wait_for()
    page.get_by_text("文字で書かれた数字1個を、数として読みました").wait_for()
    shot(page, f"{size}-02-read")
    button(page, "この読み方で、記事を作る").click()

    # writing: a number of another place is caught, explained and put right
    page.get_by_text("すべて表と一致").wait_for()
    frame = page.frame_locator("iframe")
    if size == "phone":
        button(page, "できあがり").click()
    frame.locator("h1", has_text="水族館は2025年6月に急減").wait_for()
    if size == "phone":
        button(page, "文章", exact=True).click()
    part = page.locator(".part", has=page.locator(".name", has_text="急な変化"))
    field = part.locator("textarea").nth(1)
    field.click()
    field.fill("2024年6月の朝市の来場者数は17,861人だった。")
    page.get_by_text("は「水族館」の数字です").wait_for()
    page.get_by_text("表と合わない数字が1個").wait_for()
    shot(page, f"{size}-03-caught")
    button(page, "HTMLで書き出す").click()
    page.get_by_role("dialog").get_by_text("まだ書き出せません").wait_for()
    button(page, "閉じる").click()
    part.get_by_role("button", name="に直す").click()
    page.get_by_text("すべて表と一致").wait_for()
    assert "17,861" not in field.input_value() and "朝市" in field.input_value()

    # a reason that is not in the table, a number from elsewhere
    field.fill("2024年6月の朝市は、雨の影響で7,814人だった。開設から30年になる。")
    page.get_by_text("理由はこの表に書かれていません").wait_for()
    button(page, "資料の外の数字にする").click()
    page.get_by_role("dialog").get_by_label("だれが").fill("朝市の組合に電話で確認")
    button(page, "保存する").click()
    page.get_by_text("資料の外の数字1個").wait_for()

    # AI
    button(page, "AIで文章を整える").click()
    button(page, "始める", exact=True).click()
    page.get_by_text("か所を書き直しました").wait_for(timeout=60000)
    page.get_by_text("すべて表と一致").wait_for()
    assert "開設から30年" in page.locator(".part", has=page.locator(".name", has_text="急な変化")).locator("textarea").nth(1).input_value()

    # chapters
    names = [re.split(r"\s", x, maxsplit=1)[1] for x in page.locator(".part .name", has_text=re.compile(r"^\d+章")).all_inner_texts()]
    button(page, "2章を上へ").click()
    until(page, "(n) => document.querySelectorAll('.part .name')[1].textContent.endsWith(n)", arg=names[1])
    button(page, "外す 1").click()
    page.locator(".part.off", has_text="毎年8月ごろ").wait_for()
    button(page, "入れる").first.click()
    page.get_by_label("書いた人・部署").fill("調査係")
    page.get_by_label("書いた人・部署").press("Tab")
    shot(page, f"{size}-04-write")
    button(page, "HTMLで書き出す").click()          # one claim of a cause: the person is asked
    path = save(page, page.get_by_role("dialog").get_by_role("button", name="HTMLで書き出す"), tmp_path)
    button(page, "数字の一覧").wait_for()

    # the file, opened by itself like the reader does
    page.goto(path.as_uri())
    page.locator("h1").wait_for()
    assert "調査係" in page.inner_text("body") and "架空データ" in page.inner_text(".hero")
    shot(page, f"{size}-05-article")
    assert read_through(page) >= 12
    page.wait_for_timeout(900)
    shot(page, f"{size}-06-chapter")
    page.evaluate("scrollTo(0, 0)")
    page.locator(".lead .n").first.click()
    page.get_by_text("一致しています").wait_for()
    page.get_by_text("もとの行を見る").first.click()
    page.locator("dialog tbody tr").nth(19).wait_for()
    assert page.locator("dialog tbody tr").count() == 20
    button(page, "残りの").click()
    assert page.locator("dialog tbody tr").count() == 60
    shot(page, f"{size}-07-proof")
    page.keyboard.press("Escape")
    assert page.locator("dialog").count() == 0
    page.locator(".n.own").click()
    page.get_by_text("朝市の組合に電話で確認").wait_for()
    button(page, "閉じる").click()

    # money saved, log
    page.goto(server + "#savings")
    page.get_by_text("計算の中身").wait_for()
    shot(page, f"{size}-08-savings")
    page.goto(server + "#audit")
    page.locator("main").get_by_text("記事の文を整える").first.wait_for()
    shot(page, f"{size}-09-audit")


@pytest.mark.parametrize("lang, sample", [("ja", "町の建物の電気使用量"), ("ja", "給食の食べ残し"), ("zh", "港口小镇的观光设施"), ("zh", "学校午餐的剩余"), ("en", "Sights of a harbour town"), ("en", "School lunch leftovers")])
def test_every_sample_calculates_the_same_in_the_browser(page, server, tmp_path, lang, sample):
    """The exported file works every number out again in JavaScript; Python and JavaScript have to agree on each."""
    start_without_ai(page, server, 0)
    page.locator("header select").select_option(lang)
    page.locator(".card", has_text=sample).get_by_role("button").click()
    page.locator(".roles").wait_for()
    shot(page, f"{lang}-read")
    page.locator("button.primary").click()
    page.locator(".write textarea").first.wait_for()
    shot(page, f"{lang}-write")
    assert not page.locator(".state.bad").count()
    path = save(page, page.locator("button.primary"), tmp_path)
    page.goto(path.as_uri())
    page.locator("h1").wait_for()
    wrong = page.evaluate("Object.values(datastory.D.exprs).map((x) => [x.v, datastory.work(x)]).filter(([a, b]) => b === null || Math.abs(a - b) > Math.max(1e-9, Math.abs(a) * 1e-9))")
    assert page.evaluate("Object.keys(datastory.D.exprs).length") >= 5 and wrong == []
    assert page.evaluate("document.documentElement.lang") == lang
    assert read_through(page) >= 5
    page.wait_for_timeout(900)
    shot(page, f"{lang}-article")
    for d in page.locator(".chapter .data summary").all():
        d.click()
    assert page.locator(".chapter .data tbody tr").count() >= 5


def test_typing_while_a_save_is_under_way(page, server):
    """Every save takes half a second here. What is typed meanwhile must stay, and the last text must win."""
    start_without_ai(page, server, 500)
    make(page)
    page.evaluate("puts.length = 0")
    field = page.get_by_label("リード文")
    field.click()
    field.fill("")
    for word in ("水族館の", "来場者数は、", "2025年6月に", "9,123人", "だった。"):
        field.press_sequentially(word, delay=20)
        page.wait_for_timeout(720)
    text = "水族館の来場者数は、2025年6月に9,123人だった。"
    assert field.input_value() == text and page.evaluate("document.activeElement.getAttribute('aria-label')") == "リード文"
    until(page, "(t) => puts.length && puts.at(-1).text === t", arg=text)
    page.get_by_text("確かめています").wait_for(state="hidden")
    page.get_by_text("すべて表と一致").wait_for()
    page.reload()
    page.get_by_label("リード文").wait_for()
    assert page.get_by_label("リード文").input_value() == text
    button(page, "外す 2").click()          # pressed at once after typing: both have to arrive
    page.locator(".part.off", has_text="毎年8月ごろ").wait_for()


def test_an_export_waits_for_every_save(page, server, tmp_path):
    """The name of the writer, the order of the chapters, and what is written meanwhile: nothing is lost on a slow PC."""
    start_without_ai(page, server, 900)
    make(page)
    page.get_by_label("いちばん上の言葉").click()
    page.keyboard.press("Control+A")
    page.keyboard.type("町のいま")
    page.keyboard.press("Tab")          # saves, and the next field is being filled in when the answer comes
    page.keyboard.type("調査係の田中", delay=220)
    assert page.get_by_label("書いた人・部署").input_value() == "調査係の田中"
    button(page, "2章を上へ").click()
    lead = page.get_by_label("リード文")
    lead.click()
    page.keyboard.press("Control+End")
    page.keyboard.type("くわしくは下へ。", delay=220)
    at, text = page.evaluate("[document.activeElement.getAttribute('aria-label'), document.activeElement.value]")          # both at once: the field may just be drawn anew
    assert at == "リード文" and text.endswith("くわしくは下へ。")
    with page.expect_download() as d:
        button(page, "HTMLで書き出す").click()
    d.value.save_as(tmp_path / "a.html")
    html = (tmp_path / "a.html").read_text("utf-8")
    assert "町のいま" in html and "調査係の田中" in html and "くわしくは下へ。" in html


def test_no_motion_and_keyboard(browser, server, page, tmp_path):
    start_without_ai(page, server, 0)
    make(page)
    path = save(page, button(page, "HTMLで書き出す"), tmp_path)
    quiet = browser.new_context(viewport={"width": 1280, "height": 800}, reduced_motion="reduce")
    p = quiet.new_page()
    p.goto(path.as_uri())
    p.locator(".step").nth(1).scroll_into_view_if_needed()
    p.locator(".chart svg").first.wait_for()
    assert p.locator("#still").get_attribute("aria-pressed") == "true"
    p.evaluate("document.querySelectorAll('.step')[1].scrollIntoView({ block: 'center' })")
    until(p, "() => document.querySelectorAll('.step')[1].classList.contains('on')")
    assert p.locator("#c1 .chart circle").first.is_visible() and p.evaluate("document.getAnimations().length") == 0          # the marks stand there at once
    # keyboard only: to a number, open, close, and the focus is back
    p.evaluate("scrollTo(0, 0)")
    p.locator("h1 .n").focus()
    p.keyboard.press("Enter")
    p.get_by_text("この数字の出どころ").wait_for()
    p.keyboard.press("Escape")
    assert p.evaluate("document.activeElement.classList.contains('n')")
    p.locator(".chart").first.focus()
    p.keyboard.press("ArrowLeft")
    assert "2026年2月" in p.locator(".chart .tip").first.inner_text()
    assert p.evaluate("[...document.querySelectorAll('.chart')].every((c) => c.getAttribute('aria-label').length > 10)")
    quiet.close()
    # without JavaScript the text is still there
    bare = browser.new_context(java_script_enabled=False)
    p = bare.new_page()
    p.goto(path.as_uri())
    assert "水族館" in p.inner_text("h1") and p.locator(".step").count() >= 12
    bare.close()


@pytest.mark.parametrize("server", [{"FAKE_LLAMA": "wrong"}], indirect=True, ids=["model that invents"])
def test_invented_sentences_are_not_used(page, server):
    page.goto(server)
    button(page, "合うモデルを見る").click(timeout=60000)
    button(page, "このモデルを使う").first.click(timeout=60000)
    button(page, "使いはじめる").click(timeout=60000)
    make(page)
    before = page.locator(".write textarea").nth(3).input_value()
    button(page, "AIで文章を整える").click()
    button(page, "始める", exact=True).click()
    page.get_by_text("か所を書き直しました").wait_for(timeout=60000)
    page.get_by_text("AI の文を使わず、もとの文を残しました").first.wait_for()
    assert page.locator(".write textarea").nth(3).input_value() == before
    page.get_by_text("すべて表と一致").wait_for()
    shot(page, "pc-dropped")


def test_own_file_and_errors(page, server, tmp_path):
    start_without_ai(page, server, 0)
    good, bad = tmp_path / "部門別.csv", tmp_path / "手紙.csv"
    good.write_text("年度,総務,営業,製造\n" + "\n".join(f"{y}年度,{100 + i},{200 + i * 30},{300 - i * 4}" for i, y in enumerate(range(2019, 2026))), encoding="cp932")
    bad.write_text("前略 お元気ですか。", encoding="utf-8")
    page.locator("input[type=file]").set_input_files(str(bad))
    page.get_by_text("表が見つかりませんでした").wait_for()
    page.locator("input[type=file]").set_input_files(str(good))
    page.locator(".roles").wait_for()
    page.get_by_label("記事での呼び名").fill("残業時間")
    page.get_by_label("記事での呼び名").press("Tab")
    page.get_by_text("「残業時間」。分け方は").wait_for()
    page.get_by_label("単位").fill("時間")
    page.get_by_label("単位").press("Tab")
    button(page, "この読み方で、記事を作る").click()
    page.get_by_text("すべて表と一致").wait_for()
    assert "残業時間" in page.get_by_label("題名").input_value()
    page.goto(server + "#stories")
    page.locator(".works li").first.get_by_role("button", name="削除").click()
    page.get_by_role("dialog").get_by_role("button", name="削除").click()
    page.get_by_text("まだ記事がありません").wait_for()
    assert json.loads(page.evaluate("fetch('/api/stories').then((r) => r.text())")) == []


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
