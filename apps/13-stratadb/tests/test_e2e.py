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

PORT = 9051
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
def server(home, model):
    port = PORT + int(os.environ.get("PYTEST_XDIST_WORKER", "gw0")[2:])
    model("qwen3.5-2b"), model("qwen3.5-4b"), _search_model()
    env = dict(os.environ, GENBA_AI_HOME=str(home), LLAMA_SERVER=os.environ.get("LLAMA_SERVER", ""), PYTHONIOENCODING="utf-8")
    proc = subprocess.Popen([sys.executable, "-m", "stratadb", "--no-browser", "--port", str(port)], env=env)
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


def _search_model():
    from ai_core import catalog
    from helpers import _empty_file
    item = catalog.search_models()[0]
    for f in item["files"]:
        _empty_file(catalog.models_dir() / f["name"], f["size"])


@pytest.fixture
def page(browser, request):
    width, height = getattr(request, "param", (1280, 800))
    context = browser.new_context(viewport={"width": width, "height": height}, locale="ja-JP", accept_downloads=True)
    context.add_init_script("try { localStorage.getItem('lang') || localStorage.setItem('lang', 'ja') } catch {}")  # these tests read the Japanese screens
    p = context.new_page()
    p.set_default_timeout(15000)
    p.problems = []
    p.on("pageerror", lambda e: p.problems.append(str(e)))
    p.on("console", lambda m: p.problems.append(m.text) if m.type in ("error", "warning") and not re.search(r"status of 4(00|04|09)", m.text) else None)
    p.on("request", lambda r: p.problems.append("outside: " + r.url) if "//127.0.0.1" not in r.url and not r.url.startswith(("data:", "blob:")) else None)
    yield p
    assert not p.problems
    context.close()


def shot(page, name):
    # nothing may stick out sideways and no key may be visible instead of a text
    wide = page.evaluate("[...document.querySelectorAll('body *')].filter((e) => e.getBoundingClientRect().right > innerWidth + 1 && !e.closest('.scroll, .tabs, .nav')).map((e) => e.tagName + '.' + e.className)")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (name, wide[:5])
    text = page.inner_text("body")
    assert not re.search(r"\b(?:app_name|money|ago|home|held|ask|person|try|how|near|entries|docs|readers|connect|prices|search|engine|sample|setup|models|savings|audit|settings|feature|error|reason|common|nav)\.[a-z_]+\b", text), name
    assert "undefined" not in text and "NaN" not in text and "[object" not in text, name
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(SHOTS) / f"{name}.png"), full_page=True)


def button(page, name, exact=False):
    return page.get_by_role("button", name=name, exact=exact)


def go(page, name):
    page.locator(".nav a", has_text=name).first.click()
    page.locator(".top h1", has_text=name).wait_for()


def start(page, server):
    page.goto(server)
    button(page, "合うモデルを見る").click(timeout=60000)
    button(page, "このモデルを使う").first.click(timeout=60000)
    button(page, "使いはじめる").click(timeout=60000)
    page.locator(".hero .yen").wait_for(timeout=60000)


def yen_of(page):
    return int(re.sub(r"\D", "", page.locator(".hero .yen").inner_text()))


@pytest.mark.parametrize("page", [(1280, 800), (390, 844)], indirect=True, ids=["pc", "phone"])
def test_whole_tour(page, server, tmp_path):
    size = "pc" if page.viewport_size["width"] > 500 else "phone"
    start(page, server)

    # the amount, and how it is made
    before = yen_of(page)
    assert before > 100
    page.get_by_text("計算の中身を見る").click()
    page.get_by_text("1行目の計算").wait_for()
    assert "÷ 1,000,000 × 1ドル150円" in page.locator(".formula").inner_text()
    assert page.locator("ul.held li").count() >= 5
    shot(page, f"{size}-01-home")
    with page.expect_download() as d:
        page.get_by_role("link", name="CSV").click()
    d.value.save_as(tmp_path / "a.csv")
    assert "claude-opus-5-6" in (tmp_path / "a.csv").read_text(encoding="utf-8-sig")

    # the small model that searches by meaning
    go(page, "質問する")
    page.get_by_text("まったく同じ質問だけを見つけます").wait_for()
    page.get_by_role("link", name="準備する").click()
    page.locator("section.panel", has_text="意味で探す").get_by_role("button", name="使う").click()
    page.get_by_text("入っています（EmbeddingGemma 2）").wait_for(timeout=60000)

    # an old answer, with its day and the question of that day
    go(page, "質問する")
    page.locator(".tries").wait_for()
    button(page, "出張の宿泊費の上限はいくらですか", exact=False).first.click()
    old = page.locator("article.old")
    old.wait_for(timeout=60000)
    text = old.inner_text()
    assert "15,000円" in text and "12日前" in text and "もとの質問" in text and "同じ質問でした" in text and "円" in text.split("節約（試算）")[1][:20]
    assert old.evaluate("(e) => e.getBoundingClientRect().top < innerHeight")          # not hidden below the edge
    old.locator(".cite").click()
    old.locator(".source.on").wait_for()
    button(page, "役に立った").click()
    page.get_by_text("削減効果に記録しました").wait_for()
    page.wait_for_timeout(300)
    shot(page, f"{size}-02-hit")

    # the same question again, this time by the AI
    button(page, "この答えを使わず、聞き直す").click()
    page.get_by_text("この答えを覚えました").wait_for(timeout=60000)
    shot(page, f"{size}-03-again")

    # alike, but another thing: the difference is marked and nobody sees the old answer
    page.get_by_label("質問", exact=True).fill("出張の日当はいくらですか")
    button(page, "質問する", exact=True).click()
    old.wait_for()
    page.get_by_label("質問", exact=True).fill("海外の出張の日当はいくらですか")
    page.keyboard.press("Enter")
    near = page.locator("article.near")
    near.wait_for()
    assert near.locator("mark.diff").all_inner_texts() == ["海外"] and "6,000円" not in near.inner_text()
    shot(page, f"{size}-04-near")
    button(page, "同じ質問（前の答えを見る）").click()
    page.get_by_text("同じ質問だと、あなたが確かめました").wait_for()

    # 「今月」 of last month
    button(page, "今月の経費の締め日はいつですか").click()
    page.get_by_text("この答えを覚えました").wait_for(timeout=60000)
    # confidential: for HR only
    button(page, "機密：人事部の社員が聞く").click()
    page.locator("article.old", has_text="昇給率は4％").wait_for()
    button(page, "機密：一般の社員が聞く").click()
    page.locator("article.old").wait_for(state="detached")
    page.locator("article .route").wait_for(timeout=60000)
    page.wait_for_timeout(700)
    assert "4％" not in page.locator("article").first.inner_text()

    # what is remembered
    go(page, "覚えた答え")
    page.get_by_text("見る権限のないものが 1件").wait_for()
    assert "4％" not in page.inner_text(".main")
    page.get_by_label("だれとして見るか").select_option("hr")
    page.get_by_text("評価がAの社員の昇給率は4％です").wait_for()
    page.get_by_label("言葉で絞り込む").fill("日当")
    page.locator(".item").nth(1).wait_for(state="detached")
    assert "海外の出張の日当はいくらですか" in page.locator(".item").inner_text()
    page.get_by_label("言葉で絞り込む").fill("")
    shot(page, f"{size}-05-entries")
    button(page, "使うのをやめた").click()
    page.get_by_text("資料が変わったので、使うのをやめました").wait_for()
    button(page, "使っている").click()
    button(page, "個人のUSBメモリは使えますか 忘れる").click()
    button(page, "個人のUSBメモリは使えますか 忘れる").wait_for(state="detached")

    # a text changes: its answers go
    go(page, "資料")
    button(page, "出張旅費規程 直す").click()
    page.get_by_text("を使わなくなります").wait_for()
    body = page.get_by_label("本文")
    body.fill(body.input_value().replace("2,500円", "3,000円"))
    shot(page, f"{size}-06-edit")
    button(page, "保存する").click()
    page.get_by_text("古くなった答え").wait_for()
    button(page, "資料を加える").click()
    page.get_by_label("名前").fill("駐車場の使い方")
    page.get_by_label("本文").fill("## 来客用\n来客用の駐車場は、受付に申し込む。")
    button(page, "保存する").click()
    page.locator("section.panel", has_text="駐車場の使い方").wait_for()
    shot(page, f"{size}-07-docs")
    go(page, "質問する")
    button(page, "出張のホテル代っていくらまで？").click()
    page.locator("article .route").wait_for(timeout=60000)          # the AI, not the memory
    assert page.locator("article.old").count() == 0

    # the other apps, and prices
    go(page, "つなぐ・単価")
    row = page.locator("table.switches tr", has_text="ShiruBase")
    assert row.get_by_label("答えを分け合う").is_disabled()
    row.get_by_label("使う", exact=True).check()
    page.get_by_text("保存しました").wait_for()
    row.get_by_label("答えを分け合う").check()
    page.get_by_label("1ドルは何円か").fill("300")
    page.get_by_label("1ドルは何円か").blur()
    page.wait_for_timeout(500)
    page.get_by_text("公式の単価").click()
    page.get_by_label("モデル名").fill("my-model")
    page.locator("input[aria-label='入力']").fill("1")
    page.locator("input[aria-label='出力']").fill("2")
    button(page, "加える", exact=True).click()
    button(page, "my-model 削除").wait_for()
    shot(page, f"{size}-08-connect")
    go(page, "今月の節約")
    page.locator(".hero .yen").wait_for()
    assert yen_of(page) > before * 1.8          # twice the exchange rate

    for name in ("モデル", "削減効果", "利用記録", "設定"):
        go(page, name)
        page.wait_for_timeout(500)
        shot(page, f"{size}-09-{name}")
    button(page, "こわれていないか点検する").click()
    page.get_by_text("すべて正しいことを確かめました").wait_for()
    button(page, "見本を消す").click()
    button(page, "見本を消す").wait_for(state="detached")
    go(page, "資料")
    page.get_by_text("駐車場の使い方").wait_for()
    assert page.locator("section.panel").count() == 2          # the new text, and the sample text that was edited: it belongs to the user now


@pytest.mark.parametrize("lang, words", [("zh", ("本月省下的钱", "提问", "出差住宿费的上限是多少？", "原来的问题")), ("en", ("Saved this month", "Ask", "What is the limit for hotel costs on a business trip?", "Question then"))])
def test_other_languages(page, server, lang, words):
    page.add_init_script(f"localStorage.setItem('lang', '{lang}')")
    page.goto(server)
    page.locator(".wizard button.primary").first.click(timeout=60000)
    page.locator(".wizard button.primary").first.click(timeout=60000)
    page.locator(".wizard button.primary").last.click(timeout=60000)
    page.locator(".top h1", has_text=words[0]).wait_for()
    page.locator(".hero .yen").wait_for()
    shot(page, f"{lang}-home")
    go(page, words[1])
    button(page, words[2]).first.click()
    page.locator("article.old", has_text=words[3]).wait_for(timeout=60000)
    shot(page, f"{lang}-hit")
    own = page.locator("article.old").inner_text().split("出張旅費規程")[0]
    assert not re.search(r"[ぁ-んァ-ヶ]", own), own
    for p in ("entries", "docs", "connect", "models", "savings", "settings"):
        page.goto(f"{server}#{p}")
        page.wait_for_timeout(500)
        shot(page, f"{lang}-{p}")


def test_without_ai(page, server):
    """The very same question is answered from memory, everything else shows the passages, and nothing breaks."""
    start_without_ai(page, server)
    go(page, "質問する")
    button(page, "出張の宿泊費の上限はいくらですか").first.click()
    page.locator("article.old").wait_for()
    page.get_by_label("質問", exact=True).fill("個人のUSBメモリを持ってきてもいいですか")
    button(page, "質問する", exact=True).click()
    page.locator("article .note.warn").wait_for()
    assert "USB" in page.locator("article .source").first.inner_text()
    shot(page, "noai-ask")


def test_quick_changes_are_all_saved(page, server):
    """The next box is ticked while the save before it is still under way."""
    start_without_ai(page, server, delay=600)
    go(page, "つなぐ・単価")
    row = page.locator("table.switches tr", has_text="LocalMind")
    row.get_by_label("使う", exact=True).check()
    row.get_by_label("答えを分け合う").check()
    page.get_by_label("答えを覚えておく日数").click()
    page.keyboard.press("Control+A")
    page.keyboard.type("120", delay=80)
    row.get_by_label("機密も覚える").check()
    page.wait_for_timeout(2600)
    assert page.get_by_label("答えを覚えておく日数").input_value() == "120"
    page.reload()
    row.get_by_label("使う", exact=True).wait_for()
    assert [row.get_by_label(x, exact=True).is_checked() for x in ("使う", "答えを分け合う", "機密も覚える")] == [True] * 3
    assert page.get_by_label("答えを覚えておく日数").input_value() == "120"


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
