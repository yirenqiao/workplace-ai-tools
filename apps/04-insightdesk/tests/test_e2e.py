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
from helpers import SLOW_SAVES, start_without_ai, type_date

sync = pytest.importorskip("playwright.sync_api")

PORT = 8931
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
    proc = subprocess.Popen([sys.executable, "-m", "insightdesk", "--no-browser", "--port", str(port)], env=env)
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
    wide = page.evaluate("[...document.querySelectorAll('body *')].filter((e) => e.getBoundingClientRect().right > innerWidth + 1).map((e) => e.tagName + '.' + e.className + ' ' + e.textContent.slice(0, 40))")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (name, wide[:5])
    text = page.inner_text("body")
    assert not re.search(r"\b(?:ask|plan|note|result|chart|data|clean|report|fact|metric|grain|op|explain|target|fiscal|sample|setup|models|savings|audit|settings|feature|error|why|reason|common|nav)\.[a-z_]+\b", text), (name, text)
    assert "undefined" not in text and "NaN" not in text and not re.search(r"\{\w+\}", text), name
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(SHOTS) / f"{name}.png"), full_page=True)


def button(page, name, exact=False):
    return page.get_by_role("button", name=name, exact=exact)


def ask(page, text):
    page.locator(".composer textarea").fill(text)
    page.keyboard.press("Enter")


@pytest.mark.parametrize("page", [(1280, 800), (390, 844)], indirect=True, ids=["pc", "phone"])
def test_whole_tour(page, server):
    size = "pc" if page.viewport_size["width"] > 500 else "phone"
    page.add_init_script(SLOW_SAVES)
    page.goto(server)
    button(page, "合うモデルを見る").click(timeout=60000)
    button(page, "このモデルを使う").first.click(timeout=60000)
    button(page, "使いはじめる").click(timeout=60000)

    # a question: conditions first, then the result, calculated twice
    page.get_by_text("知りたいことを、ふだんの言葉で").wait_for()
    shot(page, f"{size}-01-ask")
    button(page, "先月の売上を、支店ごとに前年と比べて").click()
    page.get_by_text("前年の同じ期間と比べます").wait_for()
    assert "支店ごとに、金額の合計を計算します" in page.locator(".explain").inner_text()
    shot(page, f"{size}-02-conditions")
    button(page, "この内容で集計する").click()
    page.get_by_text("8個の数字がすべて一致しました").wait_for()
    assert page.locator("tbody tr").count() == 4 and page.locator(".barrow").count() == 4
    shot(page, f"{size}-03-result")
    button(page, "役に立った").click()
    page.get_by_text("10分の削減として記録しました").wait_for()
    with page.expect_download() as file:
        button(page, "Excelに書き出す").click()
    assert file.value.suggested_filename.endswith(".xlsx")
    button(page, "保存する").click()
    page.get_by_role("dialog").get_by_role("button", name="保存する").click()
    page.get_by_text("保存しました").wait_for()

    # the SQL can be read and changed, but it cannot write
    page.get_by_text("実行したSQLを見る").click()
    sql = page.get_by_label("SQL", exact=True)
    assert 'GROUP BY' in sql.input_value()
    sql.fill('SELECT "支店", COUNT(*) AS "件" FROM "売上明細" GROUP BY 1')
    button(page, "このSQLを実行する").click()
    page.get_by_text("手で直したSQLの結果です").wait_for()
    shot(page, f"{size}-04-sql")
    sql.fill('DELETE FROM "売上明細"')
    button(page, "このSQLを実行する").click()
    page.get_by_text("データを読むSQL（SELECT）だけ").wait_for()

    # the conditions are changed by hand
    button(page, "条件を変える").click()
    page.get_by_label("出す数字").select_option("own:粗利率")
    page.get_by_label("比べる相手").select_option("")
    button(page, "条件を足す").click()
    page.get_by_role("dialog").get_by_label("東京支店").check()
    page.get_by_role("dialog").get_by_role("button", name="条件を足す").click()
    assert "支店が「東京支店」" in page.locator(".explain").inner_text()
    button(page, "この内容で集計する").click()
    page.locator(".said").wait_for()
    assert page.locator("tbody tr").count() == 1
    button(page, "画面から消す").click()

    # a line over time; the month that is not over is named
    ask(page, "大阪の売上の推移、直近12か月")
    button(page, "この内容で集計する").click()
    page.locator(".lineplot").hover()
    page.locator(".tip b").first.wait_for()
    shot(page, f"{size}-05-line")
    ask(page, "今月の売上を支店ごとに前月と比べて")
    button(page, "この内容で集計する").click()
    if page.get_by_role("button", name="同じ日数で比べる").count():        # not on the last day of a month
        button(page, "同じ日数で比べる").click()

    # a word that no rule knows: the model says what it means, the person confirms, and it is remembered
    button(page, "画面から消す").click()
    page.get_by_label("使うデータ").select_option(label="経費明細")
    ask(page, "運送代を月ごとに")
    page.get_by_text("条件「費目が配送費」と読みました（AI）").wait_for()
    shot(page, f"{size}-06-meaning")
    button(page, "この内容で集計する").click()
    page.get_by_text("一致しました").wait_for()
    ask(page, "運送代を部門ごとに")
    page.get_by_text("前に確かめた言葉").wait_for()
    button(page, "画面から消す").click()
    ask(page, "在庫が少ない商品は？")
    page.get_by_text("「在庫」は、このデータにはありません").wait_for()
    shot(page, f"{size}-07-not-in-data")

    # an untidy file
    page.goto(server + "#data")
    button(page, "練習用のExcelで試す").click()
    page.get_by_text("1,000の差").first.wait_for()
    shot(page, f"{size}-08-clean")
    button(page, "この直しをやめる").first.click()
    page.get_by_text("整えたあと（15行）").wait_for()
    button(page, "やはり直す").click()
    page.get_by_text("整えたあと（11行）").wait_for()
    button(page, "新しいデータとして入れる").click()
    page.get_by_text("入れました（11行）").wait_for()
    button(page, "計算を足す").click()
    page.get_by_label("計算の名前").fill("1個あたり")
    page.get_by_role("dialog").get_by_label("A", exact=True).last.select_option("sum:金額")
    page.get_by_role("dialog").get_by_label("B", exact=True).last.select_option("sum:数量")
    page.get_by_role("dialog").get_by_role("button", name="保存する").click()
    page.get_by_text("1個あたり").first.wait_for()
    shot(page, f"{size}-09-table")
    page.goto(server + "#data")
    page.get_by_role("link", name="売上明細").wait_for()
    shot(page, f"{size}-10-data")
    page.get_by_role("link", name="経費明細").click()
    page.get_by_text("運送代").wait_for()
    button(page, "忘れる").click()
    page.get_by_text("まだありません。質問に知らない言葉").wait_for()

    # the monthly report
    page.goto(server + "#monthly")
    button(page, "の月報を作る").click()
    page.get_by_text("の下書きです").wait_for(timeout=30000)
    assert "なにわ清掃サービス" in page.locator(".sheet").inner_text()
    for text in ("まったく同じ行が3行あります", "要確認：理由の推測", "月報の数字", "支店ごと"):
        page.get_by_text(text).first.wait_for()
    shot(page, f"{size}-11-report")
    button(page, "文章を直す").click()
    page.get_by_role("dialog").locator("textarea").fill("大阪の大口の顧客がなくなったことが、いちばん大きな変化です。\n\n来月は訪問を30件増やします。")
    page.get_by_role("dialog").get_by_role("button", name="保存する").click()
    page.get_by_text("事実にない数字：30").wait_for()
    page.evaluate("delay = 600")          # confirmed right away, while the reason is still being removed
    button(page, "消す", True).click()
    button(page, "内容を確認した").click()
    page.get_by_text("60分の削減として記録しました").wait_for()
    page.evaluate("delay = 0")
    shot(page, f"{size}-12-confirmed")
    page.emulate_media(media="print")
    assert not page.locator(".side").is_visible() and page.locator(".sheet").is_visible()
    page.emulate_media(media="screen")
    page.goto(server + "#monthly")
    page.get_by_text("確認済み").wait_for()
    shot(page, f"{size}-13-reports")

    page.goto(server + "#ask")
    page.get_by_text("保存した集計").wait_for()
    button(page, "画面から消す").click()
    button(page, "集計する", True).click()
    page.get_by_text("一致しました").wait_for()
    for name, text in (("savings", "今月の削減効果"), ("audit", "照合番号"), ("models", "モデルの一覧"), ("settings", "年度の始まり")):
        page.goto(server + "#" + name)
        page.get_by_text(text).first.wait_for()
        page.wait_for_timeout(300)
        shot(page, f"{size}-14-{name}")

    # the other two languages, same screens
    for code in ("zh", "en"):
        page.get_by_label(re.compile("表示する言語|显示语言|Language")).first.select_option(code)
        for name in ("ask", "monthly", "monthly/1", "data", "data/1", "savings", "audit", "settings"):
            page.goto(server + "#" + name)
            page.wait_for_timeout(500)
            shot(page, f"{size}-{code}-{name.replace('/', '-')}")


@pytest.mark.parametrize("server", [False], indirect=True)
def test_without_ai(page, server):
    page.goto(server)
    button(page, "AIなしで始める").click(timeout=60000)
    button(page, "先月いちばん落ち込んだ顧客は").click()
    page.get_by_text("決まった規則だけで読み取りました").wait_for()
    button(page, "この内容で集計する").click()
    page.get_by_text("いちばん減ったのは「なにわ清掃サービス」").wait_for()
    shot(page, "pc-20-no-ai")
    page.goto(server + "#monthly")
    button(page, "の月報を作る").click()
    page.get_by_text("AIを使わず、計算した事実から作りました").wait_for()
    shot(page, "pc-21-report-no-ai")
    page.goto(server + "#settings")
    button(page, "見本を削除する").click()
    page.goto(server + "#data")
    page.get_by_text("データがまだありません").wait_for()
    shot(page, "pc-22-empty")
    page.goto(server + "#ask")
    ask(page, "先月の売上")
    page.get_by_text("データがありません。先に").wait_for()
    page.goto(server + "#settings")
    button(page, "すべて消して、最初に戻す").click()
    page.get_by_role("dialog").get_by_role("button", name="すべて消して").click()
    page.goto(server + "#data")
    page.get_by_role("link", name="売上明細").wait_for()


def test_the_period_can_be_typed(page, server):
    start_without_ai(page, server)
    page.goto(server + "#ask")
    page.locator(".composer textarea").fill("今年の売上は？")
    page.keyboard.press("Enter")
    start = page.locator(".conditions input[type=date]").first
    start.wait_for(timeout=60000)
    year = int(start.input_value()[:4])
    type_date(page, start, year, 4, 15)
    assert start.input_value() == f"{year}-04-15"
    page.keyboard.press("Enter")
    page.locator(".explain", has_text="4月15日").wait_for()          # the words above follow, once
    assert start.input_value() == f"{year}-04-15"


SLOW = """{ const real = window.fetch; window.delay = 0;          // a PC on which every save takes a moment
  window.fetch = async (url, o) => { if (o?.method && o.method !== "GET") await new Promise((r) => setTimeout(r, window.delay)); return real(url, o); }; }"""


def instead(page, field, text, delay=120):
    """Clicks into the field and writes something else, as a person does."""
    field.click()
    page.keyboard.press("Control+A")
    page.keyboard.type(text, delay=delay)


@pytest.mark.parametrize("server", [False], indirect=True)
def test_what_is_being_typed_is_never_lost(page, server):
    """The name of a table stays while the file is tidied up in another way."""
    page.add_init_script(SLOW)
    page.goto(server)
    button(page, "AIなしで始める").click(timeout=60000)
    page.locator("nav.nav").wait_for()
    page.goto(server + "#data")
    page.locator(".two section").nth(1).get_by_role("button").click()
    name, fixes = page.locator("label.field input[type=text]"), page.locator("ul.fixes button")
    name.fill("自分で付けた名前")
    fixes.first.click()
    page.locator("ul.fixes s").first.wait_for()
    assert name.input_value() == "自分で付けた名前"
    page.evaluate("delay = 600")
    page.locator("ul.fixes li.muted button").first.click()
    instead(page, name, "作業中に付けた名前", 130)
    page.locator("ul.fixes s").wait_for(state="detached")
    assert name.input_value() == "作業中に付けた名前" and name.evaluate("(x) => x === document.activeElement")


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
