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
JAPANESE = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")


@pytest.fixture(scope="module")
def browser():
    with sync.sync_playwright() as p:
        try:
            b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None, args=["--lang=en-GB"])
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
    for _ in range(500):          # a busy PC needs a while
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
    context = browser.new_context(viewport={"width": width, "height": height}, locale="en-GB", accept_downloads=True)
    p = context.new_page()
    p.set_default_timeout(int(os.environ.get("E2E_TIMEOUT", "15000")))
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
    assert not re.search(r"\b(?:app_name|csv|ago|home|held|ask|person|try|how|near|entries|docs|readers|connect|prices|search|engine|sample|setup|models|savings|audit|settings|feature|error|reason|common|nav)\.[a-z_]+\b", text), name
    assert "undefined" not in text and "NaN" not in text and "[object" not in text, name
    if page.evaluate("document.documentElement.lang") == "en":
        assert not JAPANESE.search(text.replace("日本語", "").replace("中文", "")), name          # these two stand in the choice of the language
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
    button(page, "See the suggested model").click(timeout=60000)
    button(page, "Use this model").first.click(timeout=60000)
    button(page, "Open the app", exact=True).click(timeout=60000)
    page.locator(".hero .amount").wait_for(timeout=60000)


def saved(page):
    text = page.locator(".hero .amount").inner_text()
    assert text.startswith("£"), text
    return float(text[1:])


@pytest.mark.parametrize("page", [(1280, 800), (390, 844)], indirect=True, ids=["pc", "phone"])
def test_whole_tour(page, server, tmp_path):
    size = "pc" if page.viewport_size["width"] > 500 else "phone"
    start(page, server)

    # the amount, and how it is made
    before = saved(page)
    assert before > 1
    page.get_by_text("See how this is calculated").click()
    page.get_by_text("First row:").wait_for()
    assert "÷ 1,000,000 × 0.75 GBP per dollar" in page.locator(".formula").inner_text()
    assert page.locator("ul.held li").count() >= 5
    shot(page, f"{size}-01-home")
    with page.expect_download() as d:
        page.get_by_role("link", name="CSV").click()
    d.value.save_as(tmp_path / "a.csv")
    assert "claude-opus-5-6" in (tmp_path / "a.csv").read_text(encoding="utf-8-sig")

    # the small model that searches by meaning
    go(page, "Ask")
    page.get_by_text("only the very same question is recognised").wait_for()
    page.get_by_role("link", name="Set it up").click()
    page.locator("section.panel", has_text="Search by meaning").get_by_role("button", name="Use").click()
    page.get_by_text("Installed (EmbeddingGemma 2)").wait_for(timeout=60000)

    # an old answer, with its day and the question of that day
    go(page, "Ask")
    page.locator(".tries").wait_for()
    button(page, "What is the limit for hotel costs on a business trip?").first.click()
    old = page.locator("article.old")
    old.wait_for(timeout=60000)
    text = old.inner_text()
    assert "£130" in text and "12 days ago" in text and "Question then" in text and "The very same question" in text and "£0.00" in text.split("Saved (estimate)")[1][:20]          # £0.0087: less than a penny
    assert old.evaluate("(e) => e.getBoundingClientRect().top < innerHeight")          # not hidden below the edge
    old.locator(".cite").click()
    old.locator(".source.on").wait_for()
    button(page, "This helped").click()
    page.get_by_text("Recorded under time saved").wait_for()
    page.wait_for_timeout(300)
    shot(page, f"{size}-02-hit")

    # the same question again, this time by the AI
    button(page, "Do not use this, ask again").click()
    page.get_by_text("This answer is remembered.").wait_for(timeout=60000)
    shot(page, f"{size}-03-again")

    # worded differently; then alike, but another thing: the difference is marked and nobody sees the old answer
    question = page.get_by_label("Question", exact=True)
    question.fill("How much is the daily allowance, please?")
    button(page, "Ask", exact=True).click()
    old.wait_for()
    assert "Worded differently, the same question" in old.inner_text() and "£45" in old.inner_text()
    question.fill("How much is the daily allowance abroad?")
    page.keyboard.press("Enter")
    near = page.locator("article.near")
    near.wait_for()
    assert near.locator("mark.diff").all_inner_texts() == ["abroad"] and "£45" not in near.inner_text()
    shot(page, f"{size}-04-near")
    button(page, "The same question (show the old answer)").click()
    page.get_by_text("You said that it is the same question").wait_for()

    # "this month" of last month
    button(page, "When is the cut-off for expenses this month?").click()
    page.get_by_text("This answer is remembered.").wait_for(timeout=60000)
    # confidential: for HR only
    button(page, "Confidential: asked by HR").click()
    page.locator("article.old", has_text="a pay rise of 4%").wait_for()
    button(page, "Confidential: asked by another").click()
    page.locator("article.old").wait_for(state="detached")
    page.locator("article .route").wait_for(timeout=60000)
    page.wait_for_timeout(700)
    assert "4%" not in page.locator("article").first.inner_text()

    # what is remembered
    go(page, "Remembered answers")
    page.get_by_text("because this person may not see them: 1").wait_for()
    assert "4%" not in page.inner_text(".main")
    page.get_by_label("View as").select_option("hr")
    page.get_by_text("Staff rated A get a pay rise of 4%").wait_for()
    page.get_by_label("Filter by words").fill("daily allowance")
    page.locator(".item").nth(1).wait_for(state="detached")
    assert "How much is the daily allowance abroad?" in page.locator(".item").inner_text()
    page.get_by_label("Filter by words").fill("")
    shot(page, f"{size}-05-entries")
    button(page, "Out of use").click()
    page.get_by_text("Out of use: the document changed on").wait_for()
    button(page, "In use").click()
    button(page, "Can I use my own USB stick? Forget").click()
    button(page, "Can I use my own USB stick? Forget").wait_for(state="detached")

    # a document changes: its answers go
    go(page, "Documents")
    button(page, "Travel and Expenses Policy Edit").click()
    page.get_by_text("that go out of use when you save").wait_for()
    body = page.get_by_label("Text")
    body.fill(body.input_value().replace("£25", "£28"))
    shot(page, f"{size}-06-edit")
    button(page, "Save", exact=True).click()
    page.get_by_text("Outdated answers that are out of use now").wait_for()
    button(page, "Add a document").click()
    page.get_by_label("Name").fill("Car Park Rules")
    page.get_by_label("Text").fill("## Visitors\nVisitors book a parking space at reception.")
    button(page, "Save", exact=True).click()
    page.locator("section.panel", has_text="Car Park Rules").wait_for()
    shot(page, f"{size}-07-docs")
    go(page, "Ask")
    button(page, "How much may a hotel cost when I travel for work?").click()
    page.locator("article .route").wait_for(timeout=60000)          # the AI, not the memory
    assert page.locator("article.old").count() == 0

    # the other apps, and prices
    go(page, "Connect and prices")
    row = page.locator("table.switches tr", has_text="ShiruBase")
    assert row.get_by_label("Share answers").is_disabled()
    row.get_by_label("Use", exact=True).check()
    page.get_by_text("Saved", exact=True).first.wait_for()
    row.get_by_label("Share answers").check()
    page.get_by_label("One US dollar in GBP").fill("1.5")
    page.get_by_label("One US dollar in GBP").blur()
    page.wait_for_timeout(500)
    page.get_by_text("Official prices checked on").click()
    page.get_by_label("Model name").fill("my-model")
    page.locator("input[aria-label='Input']").fill("1")
    page.locator("input[aria-label='Output']").fill("2")
    button(page, "Add", exact=True).click()
    button(page, "my-model Delete").wait_for()
    shot(page, f"{size}-08-connect")
    go(page, "Saved this month")
    page.locator(".hero .amount").wait_for()
    assert saved(page) > before * 1.8          # twice the exchange rate

    for name in ("Models", "Time saved", "Usage log", "Settings"):
        go(page, name)
        page.wait_for_timeout(500)
        shot(page, f"{size}-09-{name.lower().replace(' ', '-')}")
    button(page, "Check for damage").click()
    page.get_by_text("all are correct").wait_for()
    button(page, "Remove the sample").click()
    button(page, "Remove the sample").wait_for(state="detached")
    go(page, "Documents")
    page.get_by_text("Car Park Rules").wait_for()
    assert page.locator("section.panel").count() == 2          # the new document, and the sample document that was edited: it belongs to the user now


@pytest.mark.parametrize("lang, words", [("ja", ("今月の節約", "質問する", "出張の宿泊費の上限はいくらですか", "もとの質問")), ("zh", ("本月省下的钱", "提问", "出差住宿费的上限是多少？", "原来的问题"))])
def test_other_languages(page, server, lang, words):
    """The same English documents, with questions and answers in the language of the screen."""
    page.add_init_script(f"localStorage.setItem('lang', '{lang}')")
    page.goto(server)
    page.locator(".wizard button.primary").first.click(timeout=60000)
    page.locator(".wizard button.primary").first.click(timeout=60000)
    page.locator(".wizard button.primary").last.click(timeout=60000)
    page.locator(".top h1", has_text=words[0]).wait_for()
    page.locator(".hero .amount").wait_for()
    shot(page, f"{lang}-home")
    go(page, words[1])
    button(page, words[2]).first.click()
    page.locator("article.old", has_text=words[3]).wait_for(timeout=60000)
    shot(page, f"{lang}-hit")
    assert JAPANESE.search(page.locator("article.old .body").inner_text()) and "130" in page.locator("article.old .body").inner_text()
    for p in ("entries", "docs", "connect", "models", "savings", "settings"):
        page.goto(f"{server}#{p}")
        page.wait_for_timeout(500)
        shot(page, f"{lang}-{p}")


def test_without_ai(page, server):
    """The very same question is answered from memory, everything else shows the passages, and nothing breaks."""
    start_without_ai(page, server)
    go(page, "Ask")
    button(page, "What is the limit for hotel costs on a business trip?").first.click()
    page.locator("article.old").wait_for()
    page.get_by_label("Question", exact=True).fill("May I bring a private USB stick?")
    button(page, "Ask", exact=True).click()
    page.locator("article .note.warn").wait_for()
    assert "USB" in page.locator("article .source").first.inner_text()
    shot(page, "noai-ask")


def test_quick_changes_are_all_saved(page, server):
    """The next box is ticked while the save before it is still under way."""
    start_without_ai(page, server, delay=600)
    go(page, "Connect and prices")
    row = page.locator("table.switches tr", has_text="LocalMind")
    row.get_by_label("Use", exact=True).check()
    row.get_by_label("Share answers").check()
    page.get_by_label("Days to keep an answer").click()
    page.keyboard.press("Control+A")
    page.keyboard.type("120", delay=80)
    row.get_by_label("Keep confidential").check()
    page.wait_for_timeout(2600)
    assert page.get_by_label("Days to keep an answer").input_value() == "120"
    page.reload()
    row.get_by_label("Use", exact=True).wait_for()
    assert [row.get_by_label(x, exact=True).is_checked() for x in ("Use", "Share answers", "Keep confidential")] == [True] * 3
    assert page.get_by_label("Days to keep an answer").input_value() == "120"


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
