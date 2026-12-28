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
            b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None, args=["--lang=en-GB"])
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
    for _ in range(5 * int(os.environ.get("PATIENCE", "20"))):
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
    context = browser.new_context(viewport={"width": width, "height": height}, locale="en-GB", accept_downloads=True)
    p = context.new_page()
    p.set_default_timeout(int(os.environ.get("PATIENCE", "10")) * 1000)          # more on a busy computer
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
    button(page, "See the suggested model").click(timeout=60000)
    button(page, "Use this model").first.click(timeout=60000)
    button(page, "Open the app").click(timeout=60000)

    page.get_by_role("link", name="Monthly sales summary").wait_for()
    shot(page, f"{size}-01-list")
    page.get_by_role("link", name="Monthly sales summary").click()
    page.get_by_role("heading", name="What it is for").wait_for()
    assert "the button “Run summary” on sheet “Summary”" in page.inner_text("body")
    shot(page, f"{size}-02-overview")

    # the AI sums it up; the summary goes into the handover document
    button(page, "Ask the AI to sum it up").click()
    button(page, "Put this summary into the handover document").click(timeout=60000)
    page.get_by_text("Added to the purpose in the handover document").wait_for()
    button(page, "Who gets a discount, and how much?").click()
    page.locator("article.a").last.locator(".note.ok, .note.bad").first.wait_for(timeout=60000)
    shot(page, f"{size}-03-asked")

    # line by line
    tab(page, "Explained code")
    page.locator(".code [data-line='51']").wait_for()
    assert "rounded to a whole number (exact halves go to the even side)" in page.inner_text(".code")
    button(page, "Python", True).click()
    assert "curVat = CCur(Round(" in page.inner_text(".code")
    button(page, "I have checked the content").click()
    page.get_by_text("60 minutes counted as saved").wait_for()
    shot(page, f"{size}-04-code")
    with page.expect_download() as d:
        page.get_by_role("link", name="Download the Python files").click()
    d.value.save_as(tmp_path / "p.zip")
    assert "macro.py" in zipfile.ZipFile(tmp_path / "p.zip").namelist()

    # the buried rules, and an answer to one of them. The server is slow here: the note must not undo the click before it
    page.evaluate("() => { const f = window.fetch; window.fetch = (u, o) => o?.method === 'PUT' ? new Promise((r) => setTimeout(r, window.wait ?? 400)).then(() => f(u, o)) : f(u, o); }")
    tab(page, "Buried rules")
    card = page.locator("article.rule", has_text="C015")
    card.get_by_role("button", name="ask somebody").click()
    card.locator("input").fill("ask Owen Price")
    card.locator("input").press("Tab")
    page.get_by_text(re.compile("^1 of \\d+ checked")).wait_for()
    shot(page, f"{size}-05-rules")
    page.evaluate("wait = 1500")          # away and back again while the note is still being saved
    card.locator("input").fill("ask Owen Price first")
    card.locator("input").press("Tab")
    card.get_by_role("link").first.click()
    page.locator(".code .on").first.wait_for()
    page.go_back()
    assert page.locator("article.rule", has_text="C015").locator("input").input_value() == "ask Owen Price first"
    page.evaluate("wait = 400")
    tab(page, "Risks")
    shot(page, f"{size}-06-risks")

    # old against new: the same, then with two mistakes
    tab(page, "Compare with the old one")
    button(page, "Run and compare").click()
    page.get_by_text("66 cells were changed, and all of them are the same").wait_for(timeout=60000)
    page.get_by_text("Lines this data says nothing about").wait_for()
    shot(page, f"{size}-07-same")
    page.get_by_label("The result of a version with two common mistakes").check()
    button(page, "Run and compare").click()
    page.get_by_text("7 cells are different").wait_for(timeout=60000)
    page.locator("td.diff").first.wait_for()
    assert page.locator("td.diff").count() == 7 and "C015" in page.locator(".cause", has_text="modSummary, line 45").locator(".behind li").first.inner_text()
    shot(page, f"{size}-08-different")

    # a file of one's own: the workbook that was saved after the run
    page.reload()
    page.locator("fieldset input[type=file]").first.set_input_files(SAMPLES / "Monthly sales summary - after the run.xlsx")
    page.locator("details summary", has_text="More settings").click()
    page.get_by_label("Day the old one was run").fill("2026-12-01")
    page.get_by_label("Run the converted Python").check()
    button(page, "Run and compare").click()
    page.get_by_text("66 cells were changed, and all of them are the same").wait_for(timeout=60000)
    page.get_by_text("Earlier results").click()
    assert page.locator("details ul.small li").count() == 3

    tab(page, "Handover")
    assert page.get_by_label("Purpose").input_value()
    page.get_by_label("In charge now").fill("Priya Nair, Finance")
    with page.expect_download() as d:
        button(page, "Download the handover document (Word)").click()
    d.value.save_as(tmp_path / "h.docx")
    assert "Priya Nair, Finance" in zipfile.ZipFile(tmp_path / "h.docx").read("word/document.xml").decode()
    shot(page, f"{size}-09-handover")

    # a macro that touches things outside is explained, but not started
    page.goto(server + "#macros")
    page.get_by_role("link", name="Invoices").click()
    tab(page, "Compare with the old one")
    page.get_by_text("it is not run automatically").wait_for()
    assert page.get_by_label("Run the converted Python").count() == 0
    shot(page, f"{size}-10-outside")
    page.goto(server + "#savings")
    page.get_by_text("Comparing old and new").first.wait_for()
    shot(page, f"{size}-11-savings")


def test_own_file_without_ai(page, server, tmp_path):
    page.goto(server)
    button(page, "Start without AI").first.click(timeout=20000)
    page.locator("input[type=file]").wait_for(state="attached")
    (tmp_path / "Hours.bas").write_bytes('Attribute VB_Name = "Hours"\r\nSub AddHours()\r\nIf InputBox("Which month?") = "" Then Exit Sub\r\n\' less than an hour does not count \u2013 agreed 2012\r\nRange("A1").Value = Int(Range("B1").Value)\r\nEnd Sub\r\n'.encode("cp1252"))
    page.locator("input[type=file]").set_input_files(tmp_path / "Hours.bas")
    page.get_by_role("heading", name="Hours", exact=True).wait_for()
    assert "less than an hour does not count \u2013 agreed 2012" in (tab(page, "Buried rules"), page.inner_text("article.rule"))[1]
    tab(page, "Compare with the old one")
    page.get_by_text("This file holds only code").wait_for()
    assert page.get_by_label("Which month?").is_visible()
    page.get_by_label("Do not compare, only run the new one").check()
    button(page, "Run", True).click()
    page.get_by_text("Choose the workbook to start from (.xlsx)").wait_for()
    # another region: dates and money are read as on that PC
    button(page, "Name, level and region").click()
    page.get_by_role("dialog").get_by_label("Region set in Windows on the old PC").select_option("en-US")
    page.get_by_role("dialog").locator("button.primary").click()
    tab(page, "Explained code")
    button(page, "Name, level and region").click()
    assert page.get_by_role("dialog").get_by_label("Region set in Windows on the old PC").input_value() == "en-US"
    shot(page, "region")


def test_the_main_thing_in_japanese_and_chinese(page, server):
    """The samples stay British, the screen and the explanation change"""
    page.goto(server)
    button(page, "Start without AI").first.click(timeout=20000)
    for lang, word, run, same, says in (("ja", "古い版と比べる", "動かして比べる", "66 マスを書きかえ、すべて同じ結果でした", "丸めた値（ちょうど半分は偶数側）"), ("zh", "与旧版对比", "运行并对比", "66", "正好一半时取偶数")):
        page.get_by_label(re.compile("言語|语言|Language")).select_option(lang)
        page.goto(server + "#macros")
        page.get_by_role("link", name="Monthly sales summary").click()
        page.locator(".tabs a", has_text=word).click()
        button(page, run).click()
        page.locator(".verdict.ok", has_text=same).wait_for(timeout=60000)
        for i in range(1, 6):
            page.locator(".tabs a").nth(i).click()
            page.locator(f".tabs a:nth-child({i + 1})[aria-current]").wait_for()
            shot(page, f"{lang}-{i}")
            assert i != 1 or says in page.inner_text(".code")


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
    button(page, "Start without AI").first.click(timeout=60000)
    page.get_by_role("link", name="Monthly sales summary").click()
    tab(page, "Handover")
    fields = page.locator("label.field input[type=text]")
    fields.first.wait_for()
    page.evaluate("delay = 600")
    fields.nth(0).fill("Sales")
    page.locator("section.panel button", has_text="Save").click()
    instead(page, fields.nth(1), "on the 5th of every month", 150)
    page.wait_for_timeout(1000)
    assert [fields.nth(n).input_value() for n in (0, 1)] == ["Sales", "on the 5th of every month"]
    page.locator("button.quiet").first.click()
    page.get_by_role("dialog").locator("input").fill("Monthly sales summary 2027")
    page.get_by_role("dialog").locator("button.primary").click()
    page.get_by_role("heading", name="Monthly sales summary 2027").wait_for()
    assert fields.nth(1).input_value() == "on the 5th of every month"


def test_first_start_is_in_english(browser, server):
    """A visitor who has chosen nothing sees English, whatever the language of the browser. Japanese and Chinese stay one click away."""
    context = browser.new_context(locale="ja-JP")          # even here
    p = context.new_page()
    p.goto(server)
    choice = p.locator("#root select").first
    choice.wait_for()
    assert p.evaluate("document.documentElement.lang") == "en"
    assert choice.input_value() == "en" and sorted(choice.locator("option").evaluate_all("all => all.map((o) => o.value)")) == ["en", "ja", "zh"]
    context.close()
