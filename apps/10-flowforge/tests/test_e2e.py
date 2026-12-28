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

PORT = 9021
SHOTS = os.environ.get("SHOTS")
KEYS = r"\b(?:nav|sample|do|field|hint|choice|token|say|way|when|every|day|count|flows|by|state|make|flow|draft|gate|reh|day_of|outcome|mend|run|deed|step|seen|left|table|runs|folders|problem|error|fix|common|setup|models|savings|audit|settings|feature|data|tpl|made_up)\.[a-z_]+\b"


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
    proc = subprocess.Popen([sys.executable, "-m", "flowforge", "--no-browser", "--port", str(port)], env=env)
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
    p.on("console", lambda m: p.problems.append(m.text) if m.type in ("error", "warning") and not re.search(r"status of 4(00|03|04|09)", m.text) else None)
    p.on("request", lambda r: p.problems.append("outside: " + r.url) if "//127.0.0.1" not in r.url and not r.url.startswith(("data:", "blob:")) else None)
    yield p
    assert not p.problems
    context.close()


def shot(page, name):
    # nothing may stick out sideways and no key may be visible instead of a text
    wide = page.evaluate("[...document.querySelectorAll('body *')].filter((e) => e.getBoundingClientRect().right > innerWidth + 1 && !e.closest('.scroll, .tabs, .nav')).map((e) => e.tagName + '.' + e.className)")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (name, wide[:5])
    text = page.inner_text("body")
    assert not re.search(KEYS, text), (name, re.search(KEYS, text))
    assert "undefined" not in text and "NaN" not in text and "[object" not in text, name
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(SHOTS) / f"{name}.png"), full_page=True)


def button(page, name, exact=False):
    return page.get_by_role("button", name=name, exact=exact)


def go(page, name):
    page.locator(".nav a", has_text=name).first.click()
    page.locator(".top h1", has_text=name).wait_for()


def files(home, lang="ja"):
    root = next((home / "flowforge/samples" / lang).iterdir())
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


@pytest.mark.parametrize("page", [(1280, 800), (390, 844)], indirect=True, ids=["pc", "phone"])
def test_whole_tour(page, server, home):
    size = "pc" if page.viewport_size["width"] > 500 else "phone"
    page.goto(server)
    button(page, "合うモデルを見る").click(timeout=60000)
    button(page, "このモデルを使う").first.click(timeout=60000)
    button(page, "使いはじめる").click(timeout=60000)
    page.locator(".flow-card").first.wait_for()
    assert page.locator(".flow-card").count() == 3
    before = files(home)
    shot(page, f"{size}-01-flows")

    # words -> flow, each step with the words it came from
    go(page, "ことばで作る")
    page.get_by_label("どんな作業ですか").fill("受信のPDFを別のフォルダーに移して。Slackにも知らせて")
    shot(page, f"{size}-02-make")
    button(page, "流れを作る").click()
    page.locator(".step").first.wait_for(timeout=60000)
    page.locator(".draft").get_by_text("どの作業も、書いた文の中に元の言葉があります。").wait_for()
    page.get_by_text("このソフトではできません：「Slack」").wait_for()
    page.locator(".step", has_text="移す").click()
    page.locator(".editor").get_by_text("もとの言葉").wait_for()
    assert button(page, "下見する").is_disabled()
    page.get_by_label("移す先のフォルダー").fill("整理済み/")
    page.get_by_label("移す先のフォルダー").press("End")
    button(page, "ファイルの年-月", exact=True).click()
    page.locator(".step", has_text="整理済み/⟨ファイルの年-月⟩").wait_for()
    page.wait_for_timeout(300)
    shot(page, f"{size}-03-flow")

    # first gate: made-up files
    button(page, "練習を始める").click()
    page.get_by_text("すべてのファイルが元どおりになりました").wait_for()
    page.get_by_text("ファイルが1つもない日").wait_for()
    page.wait_for_timeout(600)
    assert files(home) == before
    shot(page, f"{size}-04-rehearsal")

    # second gate: the real folder is read, nothing moves
    page.locator(".gates").get_by_role("button", name="下見する").click()
    page.get_by_text("まだ何も動いていません").wait_for()
    assert page.locator(".deed-table tr").count() == 5 and "5個を移す" in page.locator(".big-count").first.inner_text() and files(home) == before
    page.get_by_text("見たうえで、触らないファイル（2個）").click()
    shot(page, f"{size}-05-look")

    # third gate: only now
    button(page, "この内容で実行する").first.click()
    page.locator("dialog").get_by_text("30日の間は取り消せます").wait_for()
    shot(page, f"{size}-06-agree")
    page.locator("dialog").get_by_role("button", name="この内容で実行する").click()
    page.get_by_text("見たとおりに実行しました").wait_for()
    after = files(home)
    assert len(after) == len(before) and sum(n.startswith("整理済み/") for n in after) == 5
    shot(page, f"{size}-07-done")
    button(page, "実行を取り消す").click()
    page.locator("dialog").get_by_role("button", name="実行を取り消す").click()
    page.get_by_text("ファイルは、実行する前と同じ状態です。").wait_for()
    assert files(home) == before

    # what changed since the look stops the run
    page.goto(f"{server}#flows")
    page.locator(".flow-card a", has_text="発注メール").click()
    button(page, "練習を始める").click()
    page.locator(".rehearsal").wait_for()
    page.wait_for_timeout(500)
    shot(page, f"{size}-08-fork")
    page.get_by_label("予定の時刻に下見する").check()
    page.get_by_text("次は").wait_for()
    page.locator(".gates").get_by_role("button", name="下見する").click()
    page.get_by_text("3 なので、合います").wait_for()
    shot(page, f"{size}-09-mail")
    stock = next(p for p in (home / "flowforge/samples/ja").rglob("在庫表.xlsx"))
    kept = stock.read_bytes()
    stock.write_bytes(b"broken")
    button(page, "この内容で実行する").first.click()
    page.locator("dialog").get_by_role("button", name="この内容で実行する").click()
    page.get_by_text("下見のあとで、フォルダーの中身が変わりました").first.wait_for()
    page.get_by_text("「在庫表.xlsx」を開けませんでした").wait_for()
    shot(page, f"{size}-10-changed")
    stock.write_bytes(kept)

    go(page, "実行の記録")
    page.locator("table tbody tr").first.wait_for()
    shot(page, f"{size}-11-runs")
    go(page, "扱うフォルダー")
    button(page, "選んで加える").click()
    page.locator(".browse button").first.wait_for()
    shot(page, f"{size}-12-browse")
    button(page, "やめる").click()
    page.get_by_label("フォルダーの場所").fill(os.path.abspath(os.sep))
    button(page, "加える", exact=True).click()
    page.locator("#toast", has_text="は選べません").wait_for()
    own = home.parent / "own"
    own.mkdir()
    page.get_by_label("フォルダーの場所").fill(str(own))
    button(page, "加える", exact=True).click()
    page.locator(".line", has_text="own").wait_for()
    shot(page, f"{size}-13-folders")
    for name in ("モデル", "削減効果", "利用記録", "設定"):
        go(page, name)
        page.wait_for_timeout(400)
        shot(page, f"{size}-14-{name}")
    button(page, "見本を消す").click()
    button(page, "見本を消す").wait_for(state="detached")
    go(page, "流れ")
    page.locator(".flow-card").wait_for(state="detached", timeout=3000)


def test_a_mistake_is_explained_and_mended_with_one_press(page, server, home):
    start_without_ai(page, server, 0)
    page.locator(".flow-card a", has_text="発注メール").click()
    page.locator(".step", has_text="行をしぼる").click()
    page.get_by_label("列", exact=True).fill("在庫の数")
    page.get_by_label("列", exact=True).press("Tab")
    button(page, "練習を始める").click()
    page.locator(".rehearsal").wait_for()          # made-up tables have whatever the flow asks for …
    page.locator(".gates").get_by_role("button", name="下見する").click()
    page.get_by_text("「在庫の数」という列がありません").wait_for()          # … the real ones do not
    page.get_by_text("止まった作業：行をしぼる").wait_for()
    shot(page, "mend-1")
    button(page, "列を「在庫数」に直す").click()
    page.get_by_text("まだ何も動いていません").wait_for()
    page.get_by_text("3 なので、合います").wait_for()
    shot(page, "mend-2")


def test_without_ai(page, server, home):
    start_without_ai(page, server, 0)
    go(page, "ことばで作る")
    page.locator(".examples button", has_text="在庫表").click()
    button(page, "流れを作る").click()
    page.get_by_text("AIがなくても、ひな形から同じ流れを作れます").wait_for()
    first = page.locator("section .template").first
    assert "発注メール" in first.inner_text()
    shot(page, "noai-1")
    first.click()
    page.locator(".step", has_text="数を確かめて分かれる").wait_for()
    # built by hand from nothing
    go(page, "ことばで作る")
    button(page, "まっさらから作る").click()
    page.get_by_label("ファイルの名前", exact=True).fill("*.pdf")
    page.get_by_label("フォルダー", exact=True).fill("スキャン")
    page.locator(".add select").select_option("rename")
    page.locator(".add").get_by_role("button", name="足す").click()
    page.get_by_text("直すところが1つあります").wait_for()
    shot(page, "noai-2")
    page.get_by_label("新しい名前", exact=True).fill("新しい_{n}")
    page.get_by_label("新しい名前", exact=True).press("Tab")
    page.locator(".note.bad").wait_for(state="detached")
    button(page, "練習を始める").click()
    page.locator(".files li.new").first.wait_for()
    page.locator(".gates").get_by_role("button", name="下見する").click()
    page.locator(".deed-table tr", has_text="scan0001.pdf").get_by_text("新しい_001.pdf").wait_for()


def test_what_is_being_typed_is_never_lost(page, server):
    """The answer to the first save arrives while the next field is being filled in."""
    start_without_ai(page, server, 900)
    page.locator(".flow-card a", has_text="月ごとに整理").click()
    page.get_by_label("ファイルの名前", exact=True).fill("請求書*.pdf")
    page.get_by_label("フォルダー", exact=True).click()
    page.keyboard.press("End")
    page.keyboard.type("トレイ", delay=350)          # the first save comes back in the middle of this
    assert page.get_by_label("フォルダー", exact=True).input_value() == "受信トレイ"
    page.locator(".step", has_text="移す").click()
    page.get_by_label("移す先のフォルダー").fill("月別")
    page.get_by_label("流れの名前").fill("新しい名前")
    page.get_by_label("いつ").select_option("week")
    button(page, "木", exact=True).click()
    button(page, "月", exact=True).click()
    page.get_by_label("時刻", exact=True).focus()
    page.get_by_label("時刻", exact=True).fill("07:45")
    page.get_by_label("時刻", exact=True).blur()
    for _ in range(60):
        if page.evaluate("puts.at(-1).flow?.schedule") == "45 7 * * 4":
            break
        page.wait_for_timeout(500)
    page.wait_for_timeout(1500)
    page.reload()
    page.locator(".step", has_text="月別").wait_for()
    page.locator(".step", has_text="受信トレイ の 請求書*.pdf").wait_for()
    assert page.get_by_label("流れの名前").input_value() == "新しい名前" and page.get_by_label("時刻", exact=True).input_value() == "07:45"
    assert button(page, "木", exact=True).get_attribute("aria-pressed") == "true" and button(page, "月", exact=True).get_attribute("aria-pressed") == "false"


@pytest.mark.parametrize("lang, words", [("zh", ("流程", "库存不足", "开始演练", "预览", "还没有任何变动")), ("en", ("Flows", "Draft an order", "Start the rehearsal", "Take a look", "Nothing has happened yet"))])
def test_other_languages(page, server, home, lang, words):
    page.add_init_script(f"localStorage.setItem('lang', '{lang}')")
    page.goto(server)
    page.locator(".wizard button.primary").first.click(timeout=60000)
    page.locator(".wizard button.primary").first.click(timeout=60000)
    page.locator(".wizard button.primary").last.click(timeout=60000)
    page.locator(".top h1", has_text=words[0]).wait_for()
    shot(page, f"{lang}-flows")
    page.locator(".flow-card a", has_text=words[1]).click()
    button(page, words[2]).click()
    page.locator(".rehearsal").wait_for()
    page.wait_for_timeout(500)
    shot(page, f"{lang}-flow")
    page.locator(".gates").get_by_role("button", name=words[3]).click()
    page.get_by_text(words[4]).wait_for()
    shot(page, f"{lang}-look")
    text = page.inner_text(".page")
    assert not re.search(r"[ぁ-んァ-ヶ]" if lang == "zh" else r"[ぁ-んァ-ヶ一-龠]", text), text
    page.goto(f"{server}#make")
    for n in range(4):          # the examples work without a model as well
        page.goto(f"{server}#make")
        page.locator(".examples button").nth(n).click()
        assert page.locator("textarea.wish").input_value()
    page.locator("section button.primary").click()
    page.locator(".step").first.wait_for(timeout=60000)
    for p in ("make", "runs", "folders", "models", "savings", "settings"):
        page.goto(f"{server}#{p}")
        page.wait_for_timeout(500)
        shot(page, f"{lang}-{p}")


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
