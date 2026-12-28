"""Clicks through every screen in a real browser, with the stand-in model.

Run:  pytest tests/test_e2e.py         (needs: pip install playwright && playwright install chromium)
SHOTS=folder saves a screenshot of every screen.
"""
import gzip
import os
import re
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

import pytest
from helpers import start_without_ai, until

sync = pytest.importorskip("playwright.sync_api")

PORT = 9011
SHOTS = os.environ.get("SHOTS")
SAMPLES = Path(__file__).resolve().parents[1] / "vulndojo" / "sample_data"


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
    env = dict(os.environ, GENBA_AI_HOME=str(home), LLAMA_SERVER=os.environ.get("LLAMA_SERVER", ""), PYTHONIOENCODING="utf-8", LOGSENTINEL_PORT=str(port + 40))          # nobody there: the small check answers
    proc = subprocess.Popen([sys.executable, "-m", "vulndojo", "--no-browser", "--port", str(port)], env=env)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(100):
        try:
            opener.open(f"http://127.0.0.1:{port}/", timeout=1)
            break
        except OSError:
            time.sleep(0.2)
    yield f"http://127.0.0.1:{port}/"
    proc.terminate()
    proc.wait(20)


@pytest.fixture
def page(browser, request):
    width, height = getattr(request, "param", (1280, 800))
    context = browser.new_context(viewport={"width": width, "height": height}, locale="ja-JP", timezone_id="Asia/Tokyo", accept_downloads=True)
    context.add_init_script("try { localStorage.getItem('lang') || localStorage.setItem('lang', 'ja') } catch {}")  # these tests read the Japanese screens
    p = context.new_page()
    p.set_default_timeout(10000)
    p.problems = []
    p.on("pageerror", lambda e: p.problems.append(str(e)))
    p.on("console", lambda m: p.problems.append(m.text) if m.type in ("error", "warning") and not re.search(r"status of 4(00|04|09)", m.text) else None)
    p.on("request", lambda r: p.problems.append("outside: " + r.url) if "//127.0.0.1" not in r.url and not r.url.startswith(("data:", "blob:", "about:")) else None)
    yield p
    assert not p.problems
    context.close()


def shot(page, name):
    # nothing may stick out sideways and no key may be visible instead of a text
    wide = page.evaluate("[...document.querySelectorAll('body *')].filter((e) => e.getBoundingClientRect().right > innerWidth + 1 && !e.closest('.scroll, .tabs, .nav')).map((e) => e.tagName + '.' + e.className)")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (name, wide[:5])
    text = page.inner_text("body")
    assert not re.search(r"\b(?:kind|harm|repair|verdict|when|sight|reason|dojo|sentinel|got|lesson|reports|source|lab|report|paper|company|sample|setup|models|savings|audit|settings|feature|error|common|nav)\.[a-z_0-9]+\b", re.sub(r"[\w-]*\.(?:css|js|json|ini|sql|xml)\b", "", text)), name
    assert "undefined" not in text and "NaN" not in text and "[object" not in text, name
    if SHOTS:
        page.wait_for_timeout(500)          # the two pictures of the shop load by themselves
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
    page.locator("a.hole").first.wait_for(timeout=60000)


@pytest.mark.parametrize("page", [(1280, 800), (390, 844)], indirect=True, ids=["pc", "phone"])
def test_whole_tour(page, server, tmp_path):
    size = "pc" if page.viewport_size["width"] > 500 else "phone"
    start(page, server)
    assert page.locator("a.hole").count() == 10
    page.get_by_text("攻撃が届くのは、このソフトが自分で起動した店だけです").wait_for()
    page.get_by_text("代わりに、このソフトの簡易の見張りを使います").wait_for()
    assert page.locator("input").count() == 0          # no place for an address
    shot(page, f"{size}-01-dojo")

    # one hole, step by step
    page.locator("a.hole", has_text="データベースを外から読める").click()
    button(page, "攻撃する", exact=True).click()
    page.get_by_text("攻撃が通りました").wait_for()
    page.locator(".stage", has_text="見張りが気づくか").get_by_text("簡易の見張り").wait_for()
    assert "DOJO-" in page.locator("code.box.hit").inner_text()
    page.frame_locator("iframe.screen").first.get_by_text("52件").wait_for()
    shot(page, f"{size}-02-attack")
    button(page, "直して、店を起動し直す").click()
    page.get_by_text("直したプログラムに入れ替えて").wait_for()
    button(page, "もう一度、攻撃する").click()
    page.get_by_text("攻撃は通りませんでした").wait_for()
    page.get_by_text("ふつうの使い方は、直したあとも同じようにできます").wait_for()
    page.get_by_text("同じ攻撃が、もう通りません。").wait_for()
    page.frame_locator("iframe.screen").nth(1).get_by_text("0件").wait_for()
    shot(page, f"{size}-03-again")

    # the same by itself, for a hole that no log shows
    page.goto(f"{server}#lesson/access")
    button(page, "通しで見る").click()
    page.get_by_text("見張りでは気づけない弱点です").wait_for(timeout=30000)
    page.locator(".note.ok", has_text="同じ攻撃が、もう通りません。").wait_for(timeout=30000)
    button(page, "通しで見る").wait_for(timeout=20000)
    shot(page, f"{size}-04-blind")

    # the others in one go
    go(page, "練習場")
    button(page, "まだ直していない弱点を、まとめて試す").click()
    until(page, "() => [...document.querySelectorAll('.tile b')].map((x) => x.textContent)[0] === '10／10'", timeout=30)
    assert [x.inner_text() for x in page.locator(".tile b").all()] == ["10／10", "5／8", "3／8", "2／10"]
    shot(page, f"{size}-05-all")

    # the alerts of the scanner
    go(page, "診断の結果")
    page.locator(".case", has_text="みなと雑貨店").locator("a").click()
    page.get_by_text("自前の確認で、5つ加えました").wait_for()
    row = page.locator("details.finding", has_text="Application Error Disclosure")
    row.locator("summary").first.click()
    row.get_by_text("その文字は、読み物の一部です").first.wait_for()
    assert "You have an error in your SQL syntax" in row.locator("code.box").first.inner_text()
    row.locator("summary", has_text="応答を読む").click()
    until(page, "() => document.querySelector('pre.answer').textContent.includes('検索の不具合について')")
    row = page.locator("details.finding", has_text="Absence of Anti-CSRF Tokens")
    row.locator("summary").first.click()
    button(page, "AIの意見を聞く").last.click()
    page.get_by_text("AIの意見だけでは、判断は変わりません").wait_for(timeout=60000)
    shot(page, f"{size}-06-report")
    row.get_by_label("メモ（診断書に載ります）").fill("次の改修で合言葉を入れる")
    row.get_by_label("メモ（診断書に載ります）").blur()
    page.get_by_text("保存しました").wait_for()
    row.get_by_role("button", name="本物", exact=True).click()
    page.locator("details.finding.warn", has_text="Absence of Anti-CSRF Tokens").get_by_text("人が決めました").wait_for()

    # the paper
    page.get_by_role("link", name="診断書を作る").click()
    text = page.get_by_label("まとめ")
    text.wait_for()
    assert "見つけた弱点が5つ" in text.input_value()
    page.get_by_label("お客様（会社名）").fill("架空商事")
    page.get_by_label("お客様（会社名）").blur()
    text.fill(text.input_value() + "\n・来週、打ち合わせをします。")
    with page.expect_download() as d:
        button(page, "Word で受け取る").click()
    path = tmp_path / "report.docx"
    d.value.save_as(path)
    word = zipfile.ZipFile(path).read("word/document.xml").decode()
    assert "架空商事" in word and "来週、打ち合わせをします。" in word and "次の改修で合言葉を入れる" in word
    button(page, "AIで文を整える").click()
    page.locator(".paper-desk .panel .panel").wait_for(timeout=60000)
    shot(page, f"{size}-07-paper")

    # a report of one's own
    go(page, "診断の結果")
    own = tmp_path / "自社サイト.json"
    own.write_bytes(gzip.decompress((SAMPLES / "sample_juice.json.gz").read_bytes()))
    page.locator("input[type=file]").set_input_files(str(own))
    page.locator(".big-name", has_text="自社サイト").wait_for(timeout=30000)
    go(page, "診断の結果")
    page.locator(".case").nth(2).wait_for()
    page.get_by_text("Docker があるとき").wait_for()
    shot(page, f"{size}-08-reports")
    button(page, "自社サイト 削除").click()
    page.locator("dialog").get_by_role("button", name="削除").click()
    page.locator(".case", has_text="自社サイト").wait_for(state="detached")

    for name in ("モデル", "削減効果", "利用記録", "設定"):
        go(page, name)
        page.wait_for_timeout(400)
        shot(page, f"{size}-09-{name}")
    button(page, "見本の報告書を消す").click()
    button(page, "見本の報告書を消す").wait_for(state="detached")
    button(page, "見本を最初の状態に戻す").click()
    page.locator(".case").nth(1).wait_for()


@pytest.mark.parametrize("lang, words", [("zh", ("练习场", "连续播放", "同样的攻击已经无法得手")), ("en", ("Practice ground", "Play it through", "The same attack no longer gets through"))])
def test_other_languages(page, server, lang, words):
    page.add_init_script(f"if (window === top) localStorage.setItem('lang', '{lang}')")
    page.goto(server)
    page.locator(".wizard button.primary").first.click(timeout=60000)
    page.locator(".wizard button.primary").first.click(timeout=60000)
    page.locator(".wizard button.primary").last.click(timeout=60000)
    page.locator(".top h1", has_text=words[0]).wait_for()
    page.locator("a.hole").first.click()
    button(page, words[1]).click()
    page.locator(".note.ok", has_text=words[2]).wait_for(timeout=30000)
    shot(page, f"{lang}-lesson")
    for p in ("dojo", "reports", "report/1", "report/2", "paper/1", "models", "savings", "settings"):
        page.goto(f"{server}#{p}")
        page.wait_for_timeout(600)
        for d in page.locator("details.finding").all()[:4]:
            d.locator("summary").first.click()
        shot(page, f"{lang}-{p.replace('/', '-')}")
        text = "" if p.startswith(("paper", "models")) else re.sub(r"みなと雑貨店", "", page.evaluate("(() => { const c = document.querySelector('.main').cloneNode(true); c.querySelectorAll('code, pre, textarea, select').forEach((x) => x.remove()); return c.innerText; })()"))
        assert not re.search(r"[ぁ-んァ-ヶ]", text), (p, re.findall(r".{0,20}[ぁ-んァ-ヶ].{0,20}", text)[:5])


def test_without_ai(page, server):
    start_without_ai(page, server, 0)
    page.goto(f"{server}#report/1")
    row = page.locator("details.finding", has_text="Absence of Anti-CSRF Tokens")
    row.locator("summary").first.click()
    row.get_by_role("button", name="AIの意見を聞く").click()
    row.locator(".note.warn").wait_for()
    page.goto(f"{server}#paper/1")
    button(page, "AIで文を整える").click()
    page.locator(".note.warn").wait_for()
    assert "■ 結論" in page.get_by_label("まとめ").input_value()          # the paper itself needs no AI


def test_what_is_being_typed_is_never_lost(page, server):
    """The answer to the first save arrives while the next field is being filled in."""
    start_without_ai(page, server, 700)
    page.goto(f"{server}#paper/1")
    page.get_by_label("お客様（会社名）").click()
    page.keyboard.type("架空商事", delay=40)
    page.get_by_label("診断した人").click()
    page.keyboard.type("見本太郎", delay=150)
    page.get_by_label("診断した期間").click()
    page.keyboard.type("12月", delay=300)
    page.get_by_label("お客様（会社名）").click()
    page.wait_for_timeout(2500)
    assert page.get_by_label("診断した人").input_value() == "見本太郎" and page.get_by_label("診断した期間").input_value() == "12月"
    page.reload()
    page.get_by_label("診断した人").wait_for()
    assert [page.get_by_label(x).input_value() for x in ("お客様（会社名）", "診断した人", "診断した期間")] == ["架空商事", "見本太郎", "12月"]
    page.goto(f"{server}#report/1")          # a note, while the page takes a decision about another alert
    rows = page.locator("details.finding")
    rows.nth(0).locator("summary").first.click()
    note = rows.nth(0).get_by_label("メモ（診断書に載ります）")
    note.click()
    page.keyboard.type("担当は開発部", delay=60)
    rows.nth(0).get_by_role("button", name="まだ決めない").click()
    page.locator("details.finding", has_text="人が決めました").wait_for()
    page.wait_for_timeout(1200)
    page.reload()
    row = page.locator("details.finding", has_text="人が決めました")
    row.locator("summary").first.click()
    assert row.get_by_label("メモ（診断書に載ります）").input_value() == "担当は開発部"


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
