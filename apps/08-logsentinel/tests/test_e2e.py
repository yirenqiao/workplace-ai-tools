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
from helpers import start_without_ai, type_date

sync = pytest.importorskip("playwright.sync_api")

PORT = 8991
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
    proc = subprocess.Popen([sys.executable, "-m", "logsentinel", "--no-browser", "--port", str(port)], env=env)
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
    context = browser.new_context(viewport={"width": width, "height": height}, locale="ja-JP", timezone_id="America/New_York", accept_downloads=True)          # the times of a log must not follow the clock of the browser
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
    wide = page.evaluate("[...document.querySelectorAll('body *')].filter((e) => e.getBoundingClientRect().right > innerWidth + 1 && !e.closest('.scroll, .tabs, .nav, .loglines')).map((e) => e.tagName + '.' + e.className)")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (name, wide[:5])
    text = page.inner_text("body")
    assert not re.search(r"\b(?:got|kind|cat|deed|step|proof|unknown|calm|watch|state|case|fact|plan|act|due|paper|check|company|logs|format|sample|setup|models|savings|audit|settings|feature|error|reason|common|nav|ask)\.[a-z_]+\b", text.replace("www_access.log", "")), name
    assert "undefined" not in text and "NaN" not in text and "[object" not in text, name
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(SHOTS) / f"{name}.png"), full_page=True)


def button(page, name, exact=False):
    return page.get_by_role("button", name=name, exact=exact)


def go(page, name):
    page.locator(".nav a", has_text=name).first.click()
    page.locator(".top h1", has_text=name).wait_for()


def save(page, press, tmp_path):
    with page.expect_download() as d:
        press.click()
    path = tmp_path / d.value.suggested_filename
    d.value.save_as(path)
    return path


def start(page, server):
    page.goto(server)
    button(page, "合うモデルを見る").click(timeout=60000)
    button(page, "このモデルを使う").first.click(timeout=60000)
    button(page, "使いはじめる").click(timeout=60000)
    page.locator("a.case", has_text="パスワードを当てられた").wait_for(timeout=60000)


@pytest.mark.parametrize("page", [(1280, 800), (390, 844)], indirect=True, ids=["pc", "phone"])
def test_whole_tour(page, server, tmp_path):
    size = "pc" if page.viewport_size["width"] > 500 else "phone"
    start(page, server)

    # today: two that got through, one to keep an eye on, the rest arrived and failed
    assert "2件" in page.locator(".tile").nth(0).inner_text() and "1件" in page.locator(".tile").nth(1).inner_text()
    assert "117か所" in page.locator(".tile").nth(2).inner_text()
    page.get_by_text("見たうえで、問題なしとしたもの").click()
    page.get_by_text("打ち間違いと見ています").wait_for()
    shot(page, f"{size}-01-today")
    button(page, "今日の分を見ました").click()
    page.get_by_text("人が確認しました").wait_for()
    page.get_by_text("確認の記録").last.click()
    page.get_by_text("行を読み、すぐ見る2件").wait_for()

    # one incident
    page.locator("a.case", has_text="パスワードを当てられた").click()
    page.get_by_text("何があったか").wait_for()
    page.get_by_text("12月9日 02:07:24").first.wait_for()          # as in the log, although this browser is in New York
    assert page.locator("ol.story li").count() == 11
    button(page, "すべて").click()
    assert page.locator("ol.story li").count() == 13
    button(page, "120行目").click()
    line = page.locator(".loglines .l.on")
    assert 'action="tunnel-up"' in line.inner_text() and "kensyu" in line.inner_text()
    shot(page, f"{size}-02-line")
    button(page, "閉じる").click()
    page.locator("ol.story li.entry").get_by_role("button", name="AIで説明").click()
    page.get_by_text("外部の者が、パスワードを何度も試しました。").wait_for(timeout=60000)
    page.get_by_text("判定には使っていません").wait_for()

    # what was done, what only people know
    button(page, "問題の機器をネットワークから切り離す した").click()
    page.locator(".acts-list", has_text="切り離す").wait_for()
    page.get_by_label("ほかにしたこと").fill("保守会社に電話した")
    button(page, "記録する").click()
    page.locator(".acts-list", has_text="保守会社に電話した").wait_for()
    page.get_by_text("顧客名簿_2026.xlsx、社員名簿.xlsx").wait_for()          # a hint, not a finding
    page.get_by_label("気づいた日時").fill("2026-12-09T08:15")
    page.get_by_label("気づいた日時").blur()
    page.get_by_text("保存しました").wait_for()
    page.get_by_label("個人情報は関係しますか").select_option("yes")
    page.get_by_text("確報：2027年2月8日 まで").wait_for()
    page.get_by_label("どんな情報か").fill("氏名、住所、電話番号")
    page.get_by_label("どんな情報か").blur()
    page.get_by_label("人数（例").fill("約1,200人")
    page.get_by_label("人数（例").blur()
    page.get_by_label("対応の状態").select_option("working")
    page.wait_for_timeout(400)
    shot(page, f"{size}-03-incident")
    got = save(page, page.locator(".file-row", has_text="証拠の控え").get_by_role("button"), tmp_path)
    assert len([n for n in zipfile.ZipFile(got).namelist() if n.startswith("logs/")]) == 2          # the two files this story stands in
    assert "203.0.113.58" in save(page, button(page, "nginx"), tmp_path).read_text(encoding="utf-8")

    # four papers
    page.get_by_role("link", name="上司へ").click()
    text = page.locator("textarea.paper-text")
    text.wait_for()
    assert "約1,200人" in text.input_value() and "2026年12月9日 02:07" in text.input_value() and "切り離す" in text.input_value()
    button(page, "AIで文を整える").click()
    page.get_by_text("日付、時刻、数字、連絡先は、下書きと同じです。").wait_for(timeout=60000)
    button(page, "この文を使う").click()
    shot(page, f"{size}-04-boss")
    page.get_by_role("link", name="お客様へ").click()
    page.get_by_text("お客様に出す文として、責任者が確認しました").wait_for()          # not the page before, which is still there for a moment
    assert button(page, "Word で受け取る").is_disabled()
    keep = page.locator(".paper-text").input_value()
    page.locator(".paper-text").fill(keep + "\nFILESV01 は 203.0.113.58 に入られました。漏えいはありません。")
    button(page, "直した文を保存する").click()
    checks = page.locator("ul.checks")
    checks.get_by_text("203.0.113.58").wait_for()
    assert "FILESV01" in checks.inner_text() and "言い切っています" in checks.inner_text()
    shot(page, f"{size}-05-customer")
    button(page, "下書きに戻す").click()
    checks.get_by_text("203.0.113.58").wait_for(state="detached")
    page.get_by_label("確認した人の名前").fill("森")
    button(page, "確認済みにする").click()
    page.get_by_text("森 さんが確認しました").wait_for()
    assert save(page, button(page, "Word で受け取る"), tmp_path).stat().st_size > 3000
    page.get_by_role("link", name="技術者へ").click()
    page.get_by_text("調べたログ（原本の指紋）").wait_for()
    shot(page, f"{size}-06-engineer")
    page.get_by_role("link", name="共通様式の下書き").click()
    page.get_by_text("別紙１（個人データの漏えい等報告）").wait_for()
    shot(page, f"{size}-07-form")

    # files
    go(page, "ログ")
    page.locator("input[type=file]").set_input_files([{"name": "extra.log", "mimeType": "text/plain", "buffer": "\n".join(f'198.51.100.99 - - [10/Dec/2026:05:00:{n:02d} +0900] "GET /{p} HTTP/1.1" {200 if p == ".env" else 404} {777 if p == ".env" else 196} "-" "curl/8"' for n, p in enumerate(("backup.zip", ".env", ".git/config", "db.sql"))).encode()}])
    page.locator("table.logs tr", has_text="extra.log").wait_for()
    page.get_by_label("住所（IPアドレス）").fill("198.51.100.23")
    page.get_by_label("だれの住所か").fill("委託先の点検")
    button(page, "加える").click()
    button(page, "198.51.100.23 見張りに戻す").wait_for()
    page.get_by_label("ファイルの場所").fill("/no/such/file.log")
    button(page, "見張る", exact=True).click()
    page.get_by_text("その場所にファイルがありません").wait_for()
    page.wait_for_timeout(300)
    shot(page, f"{size}-08-files")
    go(page, "今日の見張り")
    page.locator("a.case", has_text="持っていかれました").filter(has_text=".env").wait_for(timeout=30000)
    assert page.locator("a.case", has_text="site_backup").count() == 0          # the known address is gone from the list

    for name in ("モデル", "削減効果", "利用記録", "設定"):
        go(page, name)
        page.wait_for_timeout(400)
        shot(page, f"{size}-09-{name}")
    page.get_by_label("会社名").fill("架空精機株式会社")
    page.get_by_label("会社名").blur()
    page.get_by_text("保存しました").wait_for()
    button(page, "見本を消す").click()
    button(page, "見本を消す").wait_for(state="detached")
    go(page, "ログ")
    page.locator("table.logs tr", has_text="extra.log").wait_for()
    assert page.locator("table.logs tbody tr").count() == 1


@pytest.mark.parametrize("lang, words", [("zh", ("今日看守", "密码被猜中", "只看重要的")), ("en", ("Today's watch", "A password was guessed", "Only the grave ones"))])
def test_other_languages(page, server, lang, words):
    page.add_init_script(f"localStorage.setItem('lang', '{lang}')")
    page.goto(server)
    page.locator(".wizard button.primary").first.click(timeout=60000)
    page.locator(".wizard button.primary").first.click(timeout=60000)
    page.locator(".wizard button.primary").last.click(timeout=60000)
    page.locator(".top h1", has_text=words[0]).wait_for()
    page.locator("a.case", has_text=words[1]).click(timeout=60000)
    page.get_by_role("button", name=words[2]).wait_for()
    shot(page, f"{lang}-incident")
    text = page.inner_text(".main")
    assert not re.search(r"[ぁ-んァ-ヶ]", re.sub(r"[「『].*?[」』]|[\w\\/.]+\.(?:xlsx|dwg|zip)|D:\S+|C:\S+|共有", "", text)), re.findall(r".{0,20}[ぁ-んァ-ヶ].{0,20}", text)[:5]
    for p in ("logs", "models", "savings", "settings"):
        page.goto(f"{server}#{p}")
        page.wait_for_timeout(500)
        shot(page, f"{lang}-{p}")


def test_what_is_being_typed_is_never_lost(page, server):
    """The answer to the first save arrives while the next field is being filled in."""
    page.goto(server)
    button(page, "AIなしで始める").first.click(timeout=60000)
    page.locator("a.case", has_text="パスワードを当てられた").click(timeout=60000)
    page.get_by_label("気づいた日時").wait_for()
    page.route("**/api/incidents/*", lambda r: (time.sleep(.6), r.continue_()) if r.request.method == "PUT" else r.continue_())
    page.get_by_label("影響のあるシステム").fill("ファイルサーバー")
    page.get_by_label("業務への影響").click()
    page.keyboard.type("受注が止まって", delay=60)
    page.get_by_label("個人情報は関係しますか").select_option("unsure")          # draws new fields into the same panel
    page.get_by_label("分かっている原因").click()
    page.keyboard.type("研修用アカウント", delay=120)
    page.get_by_label("どんな情報か").wait_for()
    assert page.get_by_label("分かっている原因").input_value() == "研修用アカウント" and page.get_by_label("業務への影響").input_value() == "受注が止まって"
    page.get_by_label("次の報告の予定").click()
    page.get_by_text("速報：").wait_for(state="detached")          # no time of noticing, no deadline
    page.wait_for_timeout(2500)
    page.reload()
    page.get_by_label("分かっている原因").wait_for()
    assert [page.get_by_label(x).input_value() for x in ("影響のあるシステム", "業務への影響", "分かっている原因")] == ["ファイルサーバー", "受注が止まって", "研修用アカウント"]
    assert "false" not in page.inner_text("body")


def test_without_ai(page, server):
    page.goto(server)
    button(page, "AIなしで始める").first.click(timeout=60000)
    page.locator("a.case", has_text="パスワードを当てられた").click(timeout=60000)
    page.locator("ol.story li.entry").get_by_role("button", name="AIで説明").click()
    page.locator("ol.story .note.warn").wait_for()
    page.get_by_role("link", name="上司へ").click()
    page.locator("textarea.paper-text").wait_for()
    button(page, "AIで文を整える").click()
    page.locator(".note.warn").wait_for()
    assert "入られました" in page.locator("textarea.paper-text").input_value()          # the paper itself needs no AI
    shot(page, "noai-boss")


def test_the_time_of_noticing_can_be_typed(page, server):
    start_without_ai(page, server)
    page.locator("a.case", has_text="パスワードを当てられた").click(timeout=60000)
    noticed = page.get_by_label("気づいた日時")
    noticed.wait_for()
    noticed.fill("2026-12-08T08:15")
    noticed.blur()
    page.get_by_text("保存しました").wait_for()
    page.evaluate("puts.length = 0")
    type_date(page, noticed, 2026, 12, 9)          # the time stays as it is
    assert noticed.input_value() == "2026-12-09T08:15" and page.evaluate("puts.length") == 0
    page.get_by_label("影響のあるシステム").click()
    page.wait_for_timeout(1500)
    assert page.evaluate("puts.map((x) => x.facts.noticed)") == ["2026-12-09T08:15"]


SLOW = """{ const real = window.fetch; window.delay = 0;          // a PC on which every save takes a moment
  window.fetch = async (url, o) => { if (o?.method && o.method !== "GET") await new Promise((r) => setTimeout(r, window.delay)); return real(url, o); }; }"""


def test_unfinished_letters_and_texts_stay(page, server):
    """Japanese letters that are not yet turned into kanji, texts that are not saved yet, and an address beside a list that changes by itself."""
    page.add_init_script(SLOW)
    page.goto(server)
    button(page, "AIなしで始める").first.click(timeout=60000)
    page.locator("a.case", has_text="パスワードを当てられた").click(timeout=60000)
    page.get_by_label("気づいた日時").wait_for()
    key = page.url.split("/")[-1]
    page.evaluate("delay = 600")
    cdp = page.context.new_cdp_session(page)
    for before, field in ((lambda: page.get_by_label("個人情報は関係しますか").select_option("unsure"), "分かっている原因"), (lambda: page.get_by_label("業務への影響").fill("受注"), "ほかにしたこと")):
        before()
        page.get_by_label(field, exact=True).click()
        cdp.send("Input.imeSetComposition", {"text": "かくう", "selectionStart": 3, "selectionEnd": 3})
        page.wait_for_timeout(1500)          # the answer arrives in the middle of the word
        cdp.send("Input.insertText", {"text": "架空"})
        assert page.get_by_label(field, exact=True).input_value() == "架空"
    page.get_by_label("影響のあるシステム").fill("受注")
    page.keyboard.press("Enter")          # saves, and one goes on typing
    page.keyboard.type("サーバー", delay=150)
    page.wait_for_timeout(1000)
    assert page.get_by_label("影響のあるシステム").input_value() == "受注サーバー"

    page.goto(f"{server}#paper/{key}-customer")
    text = page.locator("textarea.paper-text")
    text.click()
    page.keyboard.press("Control+End")
    page.keyboard.type("保存する文。")
    button(page, "直した文を保存する").click()
    text.click()
    page.keyboard.press("Control+End")
    page.keyboard.type("保存中に書いた続き。", delay=120)
    page.wait_for_timeout(800)
    assert text.input_value().endswith("保存する文。保存中に書いた続き。")
    name = page.locator("section.panel .row input[type=text]")
    name.fill("架空 太郎")
    name.locator("xpath=following-sibling::button").click()
    page.get_by_text("架空 太郎 さんが確認しました").wait_for()
    paper = page.request.get(f"{server}api/incidents/{key}/papers/customer").json()
    assert paper["approved"] == "架空 太郎" and paper["body"] == text.input_value()          # what was approved is what stood on the page
    assert paper["body"].endswith("保存する文。保存中に書いた続き。")

    page.goto(server + "#logs")
    address = page.locator("input[maxlength='45']")
    address.fill("192.0.2.10")
    page.locator("table.logs select").first.select_option("+03:00")
    page.wait_for_timeout(2500)
    assert address.input_value() == "192.0.2.10"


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
