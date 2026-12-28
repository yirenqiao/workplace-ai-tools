"""Clicks through every screen in a real browser, with the stand-in model, and opens the exported file by itself.

Run:  pytest tests/test_e2e.py         (needs: pip install playwright && playwright install chromium)
SHOTS=folder saves a screenshot of every screen.
E2E_TIMEOUT=90000 gives a busy PC more time (milliseconds).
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
SETUP = ("See the suggested model", "Use this model", "Open the app")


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
def server(home, model, request):
    port = PORT + int(os.environ.get("PYTEST_XDIST_WORKER", "gw0")[2:])
    model("qwen3.5-2b"), model("qwen3.5-4b")
    env = dict(os.environ, GENBA_AI_HOME=str(home), LLAMA_SERVER=os.environ.get("LLAMA_SERVER", ""), FAKE_REPLIES=str(Path(__file__).with_name("fake_replies.py")), PYTHONIOENCODING="utf-8", **getattr(request, "param", {}))
    proc = subprocess.Popen([sys.executable, "-m", "chartlantern", "--no-browser", "--port", str(port)], env=env)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(400):          # a busy PC takes its time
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
    context = browser.new_context(viewport={"width": width, "height": height}, locale="en-GB", accept_downloads=True)
    p = context.new_page()
    p.set_default_timeout(int(os.environ.get("E2E_TIMEOUT", "10000")))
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


def make(page, sample="Attractions of a seaside town"):
    page.locator(".card", has_text=sample).get_by_role("button").click()
    page.locator(".roles").wait_for()
    button(page, "Make the article").click()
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


def start_with_ai(page, server):
    page.goto(server)
    button(page, SETUP[0]).click(timeout=60000)
    button(page, SETUP[1]).first.click(timeout=60000)
    button(page, SETUP[2]).click(timeout=60000)
    page.locator(".drop").wait_for()


@pytest.mark.parametrize("page", [(1366, 800), (390, 844)], indirect=True, ids=["pc", "phone"])
def test_whole_tour(page, server, tmp_path):
    size = "pc" if page.viewport_size["width"] > 500 else "phone"
    start_with_ai(page, server)
    shot(page, f"{size}-01-home")

    # how the file was read
    page.locator(".card", has_text="Attractions of a seaside town").get_by_role("button").click()
    page.get_by_text("Read as a title above the headings").wait_for()
    page.get_by_text("Numbers that were stored as text: 1 (for example 15,165").wait_for()
    shot(page, f"{size}-02-read")
    button(page, "Make the article").click()

    # writing: a number of another place is caught, explained and put right
    page.get_by_text(re.compile(r"All \d+ numbers agree with the table")).wait_for()
    frame = page.frame_locator("iframe")
    if size == "phone":
        button(page, "Preview", exact=True).click()
    frame.locator("h1", has_text="Wexcliffe Aquarium dropped sharply in June 2025").wait_for()
    if size == "phone":
        button(page, "Text", exact=True).click()
    part = page.locator(".part", has=page.locator(".name", has_text="sudden change"))
    field = part.locator("textarea").nth(1)
    field.click()
    field.fill("In June 2024, Harbour Market had 17,861 visitors.")
    page.get_by_text('belongs to "Wexcliffe Aquarium"').wait_for()
    page.get_by_text("Numbers that do not agree with the table: 1").wait_for()
    shot(page, f"{size}-03-caught")
    button(page, "Export as HTML").click()
    page.get_by_role("dialog").get_by_text("Not yet").wait_for()
    button(page, "Close").click()
    part.get_by_role("button", name="Change to").click()
    page.get_by_text(re.compile(r"All \d+ numbers agree with the table")).wait_for()
    assert field.input_value() == "In June 2024, Harbour Market had 7,814 visitors."

    # a reason that is not in the table, a number from elsewhere
    field.fill("In June 2024, Harbour Market had 7,814 visitors because of the rain. It opened 30 years ago.")
    page.get_by_text("the table does not say why").wait_for()
    button(page, "I have checked it").click()
    page.get_by_role("dialog").get_by_label("Who checked it").fill("Asked the market office by phone")
    button(page, "Save", exact=True).click()
    page.get_by_text("from outside the data: 1").wait_for()

    # AI
    button(page, "Rewrite with AI").click()
    button(page, "Start", exact=True).click()
    page.get_by_text(re.compile(r"rewrote \d+ passages")).wait_for(timeout=60000)
    page.get_by_text(re.compile(r"All \d+ numbers agree with the table")).wait_for()
    assert "opened 30 years ago" in page.locator(".part", has=page.locator(".name", has_text="sudden change")).locator("textarea").nth(1).input_value()

    # chapters
    names = [re.split(r": ", x, maxsplit=1)[1] for x in page.locator(".part .name", has_text=re.compile(r"^Chapter \d+")).all_inner_texts()]
    button(page, "Move chapter 2 up").click()
    until(page, "(n) => document.querySelectorAll('.part .name')[1].textContent.endsWith(n)", arg=names[1])
    button(page, "Take out 1").click()
    page.locator(".part.off", has_text="Every year brings a peak").wait_for()
    button(page, "Put in").first.click()
    page.get_by_label("Author or department").fill("Research team")
    page.get_by_label("Author or department").press("Tab")
    shot(page, f"{size}-04-write")
    button(page, "Export as HTML").click()          # one claim of a cause: the person is asked
    path = save(page, page.get_by_role("dialog").get_by_role("button", name="Export as HTML"), tmp_path)
    button(page, "List of numbers").wait_for()

    # the file, opened by itself like the reader does
    page.goto(path.as_uri())
    page.locator("h1").wait_for()
    assert "Research team" in page.inner_text("body") and "Made-up data" in page.inner_text(".hero") and not re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", page.inner_text("body"))
    shot(page, f"{size}-05-article")
    assert read_through(page) >= 12
    page.wait_for_timeout(900)
    shot(page, f"{size}-06-chapter")
    page.evaluate("scrollTo(0, 0)")
    page.locator(".lead .n").first.click()
    page.get_by_text("It agrees.").wait_for()
    page.get_by_text("See the rows").first.click()
    page.locator("dialog tbody tr").nth(19).wait_for()
    assert page.locator("dialog tbody tr").count() == 20
    button(page, re.compile("^Show ")).click()
    assert page.locator("dialog tbody tr").count() == 60
    shot(page, f"{size}-07-proof")
    page.keyboard.press("Escape")
    assert page.locator("dialog").count() == 0
    page.locator(".n.own").click()
    page.get_by_text("Asked the market office by phone").wait_for()
    button(page, "Close").click()

    # money saved, log
    page.goto(server + "#savings")
    page.locator("main h1, main h2").first.wait_for()
    page.locator("main").get_by_text("£").first.wait_for()
    shot(page, f"{size}-08-savings")
    page.goto(server + "#audit")
    page.locator("main").get_by_text("Rewriting an article").first.wait_for()
    shot(page, f"{size}-09-audit")


@pytest.mark.parametrize("lang, sample", [("en", "Attractions of a seaside town"), ("en", "Sales of a wholesaler"), ("en", "Delivery rounds"), ("ja", "海辺の町の観光施設"), ("zh", "批发公司的销售额")])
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
    wrong = page.evaluate("Object.values(chartlantern.D.exprs).map((x) => [x.v, chartlantern.work(x)]).filter(([a, b]) => b === null || Math.abs(a - b) > Math.max(1e-9, Math.abs(a) * 1e-9))")
    assert page.evaluate("Object.keys(chartlantern.D.exprs).length") >= 5 and wrong == []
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
    field = page.get_by_label("Lead", exact=True)
    field.click()
    field.fill("")
    for word in ("Wexcliffe Aquarium", " had ", "9,123", " visitors in", " June 2025."):
        field.press_sequentially(word, delay=20)
        page.wait_for_timeout(720)
    text = "Wexcliffe Aquarium had 9,123 visitors in June 2025."
    assert field.input_value() == text and page.evaluate("document.activeElement.getAttribute('aria-label')") == "Lead"
    until(page, "(t) => puts.length && puts.at(-1).text === t", arg=text)
    page.get_by_text("Checking…").wait_for(state="hidden")
    page.get_by_text(re.compile(r"All \d+ numbers agree with the table")).wait_for()
    page.reload()
    page.get_by_label("Lead", exact=True).wait_for()
    assert page.get_by_label("Lead", exact=True).input_value() == text
    button(page, "Take out 2").click()          # pressed at once after typing: both have to arrive
    page.locator(".part.off", has_text="Every year brings a peak").wait_for()


def test_an_export_waits_for_every_save(page, server, tmp_path):
    """The name of the writer, the order of the chapters, and what is written meanwhile: nothing is lost on a slow PC."""
    start_without_ai(page, server, 900)
    make(page)
    page.get_by_label("Line at the top").click()
    page.keyboard.press("Control+A")
    page.keyboard.type("Wexcliffe today")
    page.keyboard.press("Tab")          # saves, and the next field is being filled in when the answer comes
    page.keyboard.type("T. Baker", delay=220)
    assert page.get_by_label("Author or department").input_value() == "T. Baker"
    button(page, "Move chapter 2 up").click()
    lead = page.get_by_label("Lead", exact=True)
    lead.click()
    page.keyboard.press("Control+End")
    page.keyboard.type(" More below.", delay=220)
    at, text = page.evaluate("[document.activeElement.getAttribute('aria-label'), document.activeElement.value]")          # both at once: the field may just be drawn anew
    assert at == "Lead" and text.endswith("More below.")
    with page.expect_download() as d:
        button(page, "Export as HTML").click()
    d.value.save_as(tmp_path / "a.html")
    html = (tmp_path / "a.html").read_text("utf-8")
    assert "Wexcliffe today" in html and "T. Baker" in html and "More below." in html


def test_a_number_that_could_not_be_checked(page, server, tmp_path):
    """Not green, not red: the program says that it cannot tell, asks before the export, and the article says so too."""
    start_without_ai(page, server, 1280)
    make(page)
    lead = page.get_by_label("Lead", exact=True)
    lead.click()
    page.keyboard.press("Control+A")
    page.keyboard.type("The pool had 9,123 visitors in June 2025.")
    page.keyboard.press("Tab")
    issue = page.locator(".issue.soft", has_text="could not be checked")
    sync.expect(issue).to_contain_text("It would fit Wexcliffe Aquarium.")
    sync.expect(page.locator(".state.open")).to_contain_text("Could not be checked: 1")
    assert page.locator(".issue:not(.soft):not(.plain)").count() == 0
    shot(page, "pc-open")
    button(page, "Export as HTML").click()
    box = page.get_by_role("dialog")
    sync.expect(box).to_contain_text("9,123 visitors")
    shot(page, "pc-open-export")
    with page.expect_download() as d:
        box.get_by_role("button", name="Export as HTML").click()
    d.value.save_as(tmp_path / "a.html")
    assert "The program could not check this number against the table." in (tmp_path / "a.html").read_text("utf-8")


def test_no_motion_and_keyboard(browser, server, page, tmp_path):
    start_without_ai(page, server, 0)
    make(page)
    path = save(page, button(page, "Export as HTML"), tmp_path)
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
    p.locator("h1 .n").first.focus()
    p.keyboard.press("Enter")
    p.get_by_text("Where this number comes from").wait_for()
    p.keyboard.press("Escape")
    assert p.evaluate("document.activeElement.classList.contains('n')")
    p.locator(".chart").first.focus()
    p.keyboard.press("ArrowLeft")
    assert "February 2026" in p.locator(".chart .tip").first.inner_text()
    assert p.evaluate("[...document.querySelectorAll('.chart')].every((c) => c.getAttribute('aria-label').length > 10)")
    quiet.close()
    # without JavaScript the text is still there
    bare = browser.new_context(java_script_enabled=False)
    p = bare.new_page()
    p.goto(path.as_uri())
    assert "Wexcliffe Aquarium" in p.inner_text("h1") and p.locator(".step").count() >= 12
    bare.close()


@pytest.mark.parametrize("server", [{"FAKE_LLAMA": "wrong"}], indirect=True, ids=["model that invents"])
def test_invented_sentences_are_not_used(page, server):
    start_with_ai(page, server)
    make(page)
    before = page.locator(".write textarea").nth(3).input_value()
    button(page, "Rewrite with AI").click()
    button(page, "Start", exact=True).click()
    page.get_by_text(re.compile(r"rewrote \d+ passages")).wait_for(timeout=60000)
    page.get_by_text("A sentence from the AI was not used").first.wait_for()
    assert page.locator(".write textarea").nth(3).input_value() == before
    page.get_by_text(re.compile(r"All \d+ numbers agree with the table")).wait_for()
    shot(page, "pc-dropped")


def test_own_file_and_errors(page, server, tmp_path):
    start_without_ai(page, server, 0)
    good, bad = tmp_path / "Overtime by department.csv", tmp_path / "Letter.csv"
    good.write_text("Year,Finance,Sales,Warehouse\n" + "\n".join(f"{y}/{y - 1999},{100 + i},{200 + i * 30},{300 - i * 4}" for i, y in enumerate(range(2019, 2026))), encoding="cp1252")
    bad.write_text("Dear Ms Whitfield, how are you?", encoding="utf-8")
    page.locator("input[type=file]").set_input_files(str(bad))
    page.get_by_text("No table was found").wait_for()
    page.locator("input[type=file]").set_input_files(str(good))
    page.locator(".roles").wait_for()
    page.get_by_label("What to call it").fill("Overtime")
    page.get_by_label("What to call it").press("Tab")
    page.get_by_text("“Overtime” over 7 periods, 2019/20 to 2025/26").wait_for()
    page.get_by_label("Unit").fill("hours")
    page.get_by_label("Unit").press("Tab")
    button(page, "Make the article").click()
    page.get_by_text(re.compile(r"All \d+ numbers agree with the table")).wait_for()
    assert "Overtime" in page.get_by_label("Title", exact=True).input_value()
    page.goto(server + "#stories")
    page.locator(".works li").first.get_by_role("button", name="Delete").click()
    page.get_by_role("dialog").get_by_role("button", name="Delete").click()
    page.get_by_text("No articles yet").wait_for()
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


@pytest.mark.parametrize("lang, sample, make_it, ai, go, done, title", [("ja", "海辺の町の観光施設", "この読み方で、記事を作る", "AIで文章を整える", "始める", "か所を書き直しました", "Wexcliffe Aquariumは2025年6月に急減"), ("zh", "海滨小镇的观光设施", None, None, None, None, "Wexcliffe Aquarium在2025年6月骤减")])
def test_the_screen_in_japanese_and_chinese(page, server, lang, sample, make_it, ai, go, done, title):
    """The language of the screen is the language of the article; the sample table stays English."""
    start_with_ai(page, server)
    page.locator("header select").select_option(lang)
    page.locator(".card", has_text=sample).get_by_role("button").click()
    page.locator(".roles").wait_for()
    page.locator("button.primary", has_text=make_it).click() if make_it else page.locator("button.primary").click()
    page.frame_locator("iframe").locator("h1", has_text=title).wait_for()
    assert not page.locator(".state.bad").count()
    if ai:
        button(page, ai).click()
        button(page, go, exact=True).click()
        page.get_by_text(done).wait_for(timeout=60000)
    shot(page, f"{lang}-desk")
