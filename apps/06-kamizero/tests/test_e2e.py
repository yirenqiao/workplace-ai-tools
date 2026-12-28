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
from helpers import start_without_ai, type_date, until

sync = pytest.importorskip("playwright.sync_api")

PORT = 8961
SHOTS = os.environ.get("SHOTS")
SAMPLES = Path(__file__).resolve().parents[1] / "kamizero" / "sample_data"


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
    proc = subprocess.Popen([sys.executable, "-m", "kamizero", "--no-browser", "--port", str(port)], env=env)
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
    assert not re.search(r"\b(?:state|sample|papers|paper|type|field|short|finding|why|proof|todo|mail|out|vendors|own|reading|ai|setup|models|savings|audit|settings|feature|error|reason|common|nav|ask)\.[a-z_]{3,}\b", text), (name, text)
    assert "undefined" not in text and "NaN" not in text and "[object" not in text, name
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(SHOTS) / f"{name}.png"), full_page=True)


def button(page, name, exact=False):
    return page.get_by_role("button", name=name, exact=exact)



def go(page, name):
    page.locator(".nav a", has_text=name).first.click()
    page.locator(".top h1", has_text=name).wait_for()


def save(page, card, tmp_path):
    with page.expect_download() as d:
        page.locator(".files > div", has_text=card).get_by_role("button").click()
    path = tmp_path / d.value.suggested_filename
    d.value.save_as(path)
    return path


def row(page, name):
    return page.locator("table.papers tr", has_text=name)


@pytest.fixture
def ready(reading):
    """The tour reads scans and photos: it needs the real reading models."""


@pytest.mark.parametrize("page", [(1280, 800), (390, 844)], indirect=True, ids=["pc", "phone"])
def test_whole_tour(ready, page, server, tmp_path):
    size = "pc" if page.viewport_size["width"] > 500 else "phone"
    page.goto(server)
    button(page, "合うモデルを見る").click(timeout=60000)
    button(page, "このモデルを使う").first.click(timeout=60000)
    button(page, "使いはじめる").click(timeout=60000)

    # the samples are read in the background: 11 files, 13 papers
    page.locator(".tile", has_text="見てほしいところ").wait_for()
    page.get_by_text("すべて 13").wait_for(timeout=240000)
    page.locator(".tile", has_text="済んだ紙").wait_for(timeout=240000)
    assert "4か所" in page.locator(".tile").first.inner_text()
    shot(page, f"{size}-01-papers")
    button(page, "注意あり").click()
    row(page, "scan_001").wait_for(state="detached")
    assert row(page, "ひばり運輸").count() == 3
    button(page, "すべて", exact=False).first.click()

    # a digit that was repaired by the sums
    row(page, "scan_003.jpg").get_by_role("link").click()
    page.get_by_text("「15,500」と読めましたが、それでは計算が合いません。").wait_for()
    assert button(page, "済みにする").is_disabled()
    shot(page, f"{size}-02-repaired")
    button(page, "これでよい").click()
    page.get_by_text("見るところが").wait_for(state="detached")
    button(page, "済みにする").click()
    page.get_by_text("済みにしました").wait_for()
    until(page, "document.querySelectorAll('.shut').length > 3 && document.body.innerText.includes('実際')")
    button(page, "もう一度直す").click()
    until(page, "!document.querySelector('.shut')")
    page.get_by_label("番号", exact=True).fill("K26-999")
    page.get_by_label("番号", exact=True).press("Tab")
    until(page, "document.querySelector('.fields')?.innerText.includes('人が確認')")
    # the click on the paper gives back what stands there
    page.get_by_label("番号", exact=True).focus()
    page.locator(".piece[title*='K26-125']").first.click()
    until(page, "[...document.querySelectorAll('input')].some((x) => x.value === 'K26-125')")
    # a wrong amount is noticed at once
    page.get_by_label("10% 消費税").fill("15,000")
    page.get_by_label("10% 消費税").press("Tab")
    page.get_by_text("差は¥600です").or_(page.get_by_text("差は￥600です")).first.wait_for()
    page.get_by_label("10% 消費税").fill("15,600")
    page.get_by_label("10% 消費税").press("Tab")
    page.get_by_role("heading", name="気づいたこと").wait_for(state="detached")
    # one line more, and away with it again
    page.get_by_label("4 品名").fill("値引き")
    page.get_by_label("4 品名").press("Tab")
    page.get_by_label("4 金額").fill("-500")
    page.get_by_label("4 金額").press("Tab")
    page.get_by_text("読み落としか、紙の間違いです").wait_for()
    button(page, "4 削除").click()
    page.get_by_text("読み落としか、紙の間違いです").wait_for(state="detached")
    # the account title
    button(page, "科目の候補").click()
    until(page, "[...document.querySelectorAll('input[list=accounts]')].some((x) => x.value)", timeout=60)
    page.go_back()

    # another bank account than last month
    row(page, "ひばり運輸_12月分.pdf").get_by_role("link").click()
    page.get_by_text("前から知っている電話番号で取引先に確かめてください").first.wait_for()
    page.locator("details.letter summary").click()
    page.get_by_text("振込先の変更は、詐欺の手口でもあります").wait_for()
    button(page, "AIで文面を整える").click()
    page.get_by_text("数字、日付、番号は、下書きと同じです。").wait_for(timeout=60000)
    shot(page, f"{size}-03-account")
    page.get_by_role("link", name="もう1枚を見る").click()
    until(page, "document.body.innerText.includes('ひばり運輸_11月分.pdf')")

    # nothing to look for, and a paper without a registration number
    go(page, "受け取った紙")
    row(page, "つきみデザイン").get_by_role("link").click()
    page.get_by_text("消費税のうち70%を控除できる期間です").wait_for()
    button(page, "見つからない項目をAIで探す").click()
    page.get_by_text("AIも見つけられませんでした").or_(page.get_by_text("AIに頼む項目はありません")).or_(page.get_by_text("AIの候補")).first.wait_for(timeout=60000)

    # only what is uncertain, one after the other
    go(page, "見るところだけ")
    page.get_by_text("1 / 3").wait_for()
    until(page, "document.activeElement?.dataset?.k === 'issuer'")
    until(page, "document.querySelector('.shot img').naturalWidth > 50")
    shot(page, f"{size}-04-look")
    page.keyboard.press("Enter")
    page.get_by_text("2 / 3").wait_for()
    page.locator("[data-k=tax], [data-k=name]").first.wait_for()
    button(page, "あとで").click()
    page.get_by_text("3 / 3").wait_for()
    button(page, "これでよい").click()
    page.get_by_text("1か所を「あとで」にしました").wait_for()
    button(page, "残りを見る").click()
    page.get_by_text("1 / 1").wait_for()
    button(page, "これでよい").click()
    page.get_by_text("すべて見ました").wait_for()

    # finishing in one go leaves out what has a warning
    page.get_by_role("link", name="受け取った紙").last.click()
    button(page, "を済みにする").click()
    page.get_by_text("枚を済みにしました").wait_for()
    button(page, "済み", exact=False).last.click()
    row(page, "scan_004.jpg").wait_for(state="detached")
    assert row(page, "ひばり運輸").count() == 0 and row(page, "IMG_0420.jpg").count() == 1

    # strange files, and one that is fine
    button(page, "すべて", exact=False).first.click()
    good = (SAMPLES / "files" / "つきみデザイン_請求書.pdf").read_bytes()
    page.locator("input[type=file]").set_input_files([{"name": "表.xlsx", "mimeType": "application/octet-stream", "buffer": b"no"}, {"name": "壊れた.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-no"}, {"name": "十二月.pdf", "mimeType": "application/pdf", "buffer": good}])
    page.get_by_text("表.xlsx：").wait_for()
    row(page, "十二月.pdf").get_by_text("確かめる").wait_for(timeout=60000)          # the same paper came before
    page.get_by_text("ファイルを開けませんでした").wait_for(timeout=60000)
    shot(page, f"{size}-05-more")
    row(page, "十二月.pdf").get_by_role("link").click()
    page.get_by_text("二重に支払わないでください").wait_for()
    button(page, "削除", exact=True).click()
    page.locator("dialog").get_by_role("button", name="削除").click()
    page.locator(".tile").first.wait_for()
    row(page, "十二月.pdf").wait_for(state="detached")

    # handing on
    go(page, "書き出し")
    page.get_by_text("枚が対象です").wait_for()
    shot(page, f"{size}-06-out")
    import openpyxl
    book = openpyxl.load_workbook(save(page, "Excel（一覧と明細）", tmp_path))
    assert "かもめ電設株式会社" in [c.value for c in book["一覧"]["C"]] and "ひばり運輸株式会社" not in [c.value for c in book["一覧"]["C"]]
    page.get_by_label("対象", exact=True).select_option("all")
    page.get_by_label("日付の月").select_option("2026-12")
    assert "ひばり運輸株式会社" in save(page, "CSV（1枚1行）", tmp_path).read_text("utf-8-sig")
    assert "混載便" in save(page, "CSV（明細1行ずつ）", tmp_path).read_text("utf-8-sig")
    import zipfile
    with zipfile.ZipFile(save(page, "電子取引の保存用", tmp_path)) as z:
        assert "2026-12/20261218_ひばり運輸㈱_127930.pdf" in z.namelist() and "索引簿.xlsx" in z.namelist()

    # what is remembered
    go(page, "取引先の記憶")
    page.get_by_text("喫茶とまりぎ").first.wait_for()
    shot(page, f"{size}-07-vendors")
    button(page, "喫茶とまりぎ 忘れる").click()
    page.locator("dialog").get_by_role("button", name="忘れる").click()
    button(page, "喫茶とまりぎ 忘れる").wait_for(state="detached")

    for name, wait in (("削減効果", "紙の入力"), ("利用記録", "確認メールの文面"), ("モデル", "Qwen"), ("設定", "自社の名前")):
        go(page, name)
        page.get_by_text(wait).first.wait_for()
        shot(page, f"{size}-08-{name}")
    page.get_by_placeholder("例：みなと台精工株式会社").fill("べつの会社株式会社")
    page.get_by_placeholder("例：みなと台精工株式会社").press("Tab")
    page.get_by_text("保存しました").first.wait_for()
    go(page, "受け取った紙")
    page.get_by_text("宛名が自社ではない").first.wait_for()
    go(page, "設定")
    button(page, "見本を消す").click()
    button(page, "見本を消す").wait_for(state="detached")
    go(page, "受け取った紙")
    page.locator(".tile").first.wait_for()
    assert row(page, "ひばり運輸").count() == 0


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_other_languages(ready, page, server, lang):
    page.add_init_script(f"localStorage.setItem('lang', '{lang}')")          # before the page starts: it stores the language itself
    page.goto(server)
    page.locator(".wizard, dialog, main").first.wait_for()
    skip = {"zh": "不用AI|不使用AI", "en": "without AI"}[lang]
    page.get_by_role("button", name=re.compile(skip, re.I)).first.click(timeout=60000)
    page.locator(".tile .attn").wait_for(timeout=240000)
    until(page, "document.querySelectorAll('table.papers tbody tr').length === 13 && !document.querySelector('.tag.plain')", timeout=240)
    shot(page, f"{lang}-01-papers")
    for name in ("todo", "out", "vendors", "savings", "settings"):
        page.goto(f"{server}#{name}")
        page.wait_for_timeout(500)
        shot(page, f"{lang}-02-{name}")
    for name in ("scan_002.jpg", "scan_003.jpg", "ひばり運輸_12月分.pdf"):
        page.goto(f"{server}#papers")
        row(page, name).get_by_role("link").click()
        page.locator(".sheet img").wait_for()
        page.locator("details.letter").evaluate_all("(x) => x.forEach((d) => { d.open = true; })")
        shot(page, f"{lang}-03-{name[:8]}")


@pytest.fixture
def paper(page, server):
    """One paper that needs no reading models, on a PC where every save takes a moment."""
    start_without_ai(page, server)
    row(page, "ひばり運輸_12月分.pdf").get_by_text("確かめる").wait_for(timeout=60000)
    row(page, "ひばり運輸_12月分.pdf").get_by_role("link").click()
    page.locator(".sheet img").wait_for()
    page.evaluate("puts.length = 0, delay = 600")
    number = page.url.split("/")[-1]
    page.stored = lambda: page.request.get(f"{server}api/papers/{number}").json()
    page.field = lambda at: page.locator(f'[data-at="{at}"]')
    page.settled = lambda: page.wait_for_timeout(1500)
    return page


def test_typing_goes_on_while_the_field_before_is_saved(paper):
    paper.field("number number").fill("T-1")
    paper.field("recipient recipient").click()          # leaves the number: its save begins
    paper.keyboard.press("Control+A")
    paper.keyboard.type("架空精機株式会社御中", delay=100)          # the answer arrives in the middle of this
    assert paper.field("recipient recipient").input_value() == "架空精機株式会社御中"
    paper.field("total total").click()
    paper.settled()
    paper.keyboard.type("1")          # everything was selected or not: the caret is where it was, nothing is doubled
    fields = paper.stored()["record"]["fields"]
    assert (fields["number"]["value"], fields["recipient"]["value"]) == ("T-1", "架空精機株式会社御中")


def test_what_is_selected_stays_selected(paper):
    paper.field("number number").fill("T-2")
    paper.field("recipient recipient").click()
    paper.keyboard.press("Control+A")
    paper.settled()          # drawn anew before the first letter
    paper.keyboard.type("架空機工")
    assert paper.field("recipient recipient").input_value() == "架空機工"


def test_japanese_letters_are_not_cut_off_in_the_middle(paper):
    paper.field("number number").fill("T-3")
    box = paper.field("recipient recipient")
    box.click()
    paper.keyboard.press("Control+A")
    cdp = paper.context.new_cdp_session(paper)
    cdp.send("Input.imeSetComposition", {"text": "かくう", "selectionStart": 3, "selectionEnd": 3})          # typed, not yet turned into kanji
    paper.settled()
    assert box.input_value() == "かくう" and box.evaluate("(x) => x === document.activeElement")
    cdp.send("Input.insertText", {"text": "架空"})
    assert box.input_value() == "架空"


def test_a_date_can_be_typed(paper):
    paper.evaluate("delay = 20")          # a quick save makes no difference
    date = paper.field("date date")
    type_date(paper, date, 2026, 11, 5)
    assert date.input_value() == "2026-11-05" and paper.evaluate("puts.length") == 0          # not every digit is a date of its own
    paper.field("number number").click()
    paper.settled()
    assert paper.stored()["record"]["fields"]["date"]["value"] == "2026-11-05" and paper.evaluate("puts.length") == 1
    date.evaluate("(x) => { x.focus(); x.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true })); x.value = '2026-11-30'; for (const e of ['input', 'change']) x.dispatchEvent(new Event(e, { bubbles: true })); }")
    paper.settled()          # chosen from the calendar: saved at once
    assert paper.stored()["record"]["fields"]["date"]["value"] == "2026-11-30"


def test_a_line_is_typed_with_the_tab_key(paper):
    n = len(paper.stored()["record"]["items"])
    first = paper.locator("table.items tbody tr").last.locator("[data-at]").first
    at = first.get_attribute("data-at").split(" ")[0]
    first.click()
    for text in ("梱包材", "3", "箱", "1200", "3600"):          # Tab saves the line, and the next cell is filled in while that goes on
        paper.keyboard.type(text, delay=70)
        paper.keyboard.press("Tab")
    paper.wait_for_timeout(4500)
    items = paper.stored()["record"]["items"]
    cells = items[-1]["cells"]
    assert len(items) == n + 1 and [cells[k]["value"] for k in ("name", "qty", "unit", "price", "amount")] == ["梱包材", 3, "箱", 1200, 3600]
    rate = paper.field(f"{at} rate")
    rate.focus()
    paper.keyboard.press("ArrowDown")
    paper.settled()
    assert rate.evaluate("(x) => x === document.activeElement")          # not the same column of the first line


def test_a_click_right_after_typing_is_not_lost(paper):
    paper.evaluate("delay = 60")
    paper.field("account").click()
    paper.keyboard.type("荷造運賃")
    for ask in range(9):          # the places that wait for a person: "right as it is"
        if not button(paper, "これでよい").count():
            break
        button(paper, "これでよい").first.click(delay=180)          # the answer to the save before arrives while the button is down
        paper.wait_for_timeout(400)
    paper.field("number number").fill("T-5")
    button(paper, "済みにする").click(delay=180)
    paper.get_by_text("もう一度直す").wait_for()
    stored = paper.stored()
    assert stored["done"] and stored["account"] == "荷造運賃" and stored["record"]["fields"]["number"]["value"] == "T-5"          # saved first, finished afterwards


def test_enter_does_not_end_the_typing(paper):
    paper.field("account").fill("荷造")
    paper.keyboard.press("Enter")          # saves, and one goes on typing
    paper.keyboard.type("運賃", delay=150)
    paper.field("number number").click()
    paper.settled()
    assert paper.field("account").input_value() == "荷造運賃" == paper.stored()["account"]


def test_a_save_that_fails_takes_nothing_with_it(paper):
    paper.route("**/api/papers/*", lambda r: r.fulfill(status=400, json={"error": {"code": "bad_input", "params": {"field": "x"}}}) if r.request.method == "PUT" and "T-6" in r.request.post_data else r.continue_())
    paper.field("number number").fill("T-6")
    paper.field("recipient recipient").click()
    paper.keyboard.press("Control+A")
    paper.keyboard.type("架空精機", delay=250)
    paper.locator("#toast.on").wait_for()
    paper.field("account").click()
    paper.settled()
    assert paper.stored()["record"]["fields"]["recipient"]["value"] == "架空精機" and paper.field("recipient recipient").input_value() == "架空精機"


def test_a_letter_that_was_rewritten_stays(paper):
    paper.locator("details.letter summary").click()
    letter = paper.locator("details.letter textarea")
    letter.fill("自分で書いた文です。")
    paper.field("account").fill("荷造運賃")
    paper.field("account").blur()
    paper.settled()
    assert letter.input_value() == "自分で書いた文です。" and letter.is_visible()


def test_enter_pressed_twice_passes_over_nothing(ready, paper):
    base = paper.url.split("#")[0]
    end = time.time() + 240
    while len(paper.request.get(f"{base}api/todo").json()) < 3:          # the scans are still being read
        assert time.time() < end
        time.sleep(.5)
    paper.goto(f"{base}#todo")
    count = paper.locator("form.look .muted", has_text=" / ")
    count.wait_for()
    paper.evaluate("puts.length = 0, delay = 400")
    assert count.inner_text().startswith("1 / ")
    paper.keyboard.press("Enter")
    paper.wait_for_timeout(80)
    paper.keyboard.press("Enter")
    paper.settled()
    assert count.inner_text().startswith("2 / ") and paper.evaluate("puts.length") == 1


def test_without_the_reading_models(page, home, tmp_path):
    """Nothing is downloaded without being asked. PDFs that carry their letters are read all the same."""
    port = PORT + 10 + int(os.environ.get("PYTEST_XDIST_WORKER", "gw0")[2:])
    env = {k: v for k, v in os.environ.items() if k != "KAMIZERO_MODELS"} | {"GENBA_AI_HOME": str(home), "HF_ENDPOINT": "http://127.0.0.1:9", "PYTHONIOENCODING": "utf-8", "PYTHONPATH": str(tmp_path)}
    proc = subprocess.Popen([sys.executable, "-m", "kamizero", "--no-browser", "--port", str(port)], env=env)
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for _ in range(100):
            try:
                opener.open(f"http://127.0.0.1:{port}/", timeout=1)
                break
            except OSError:
                time.sleep(0.2)
        page.goto(f"http://127.0.0.1:{port}/")
        page.get_by_role("button", name=re.compile("AIなし")).first.click(timeout=60000)
        page.get_by_role("heading", name="文字を読み取る部品").wait_for()
        row(page, "ひばり運輸_12月分.pdf").get_by_text("確かめる").wait_for(timeout=60000)
        assert row(page, "scan_001.jpg").get_by_text("順番待ち").count() == 1
        shot(page, "none-01-papers")
        button(page, "ダウンロードする").click()          # this address does not answer: it says so and nothing breaks
        page.locator(".note.bad").wait_for(timeout=60000)
        shot(page, "none-02-failed")
    finally:
        proc.terminate()
        proc.wait(15)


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
