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

PORT = 8951
SHOTS = os.environ.get("SHOTS")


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
def server(home, request, model):
    port = PORT + int(os.environ.get("PYTEST_XDIST_WORKER", "gw0")[2:])
    if getattr(request, "param", True):
        model("qwen3.5-2b"), model("qwen3.5-4b"), model("embeddinggemma-2")
    env = dict(os.environ, GENBA_AI_HOME=str(home), LLAMA_SERVER=os.environ.get("LLAMA_SERVER", ""), PYTHONIOENCODING="utf-8", FAKE_REPLIES=str(Path(__file__).with_name("fake_replies.py")))
    proc = subprocess.Popen([sys.executable, "-m", "shirubase", "--no-browser", "--port", str(port)], env=env)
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
    context = browser.new_context(viewport={"width": width, "height": height}, locale="en-GB")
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
    assert not re.search(r"\b(?:me|ask|notice|state|docs|doc|folder|checks|search|people|sample|setup|models|savings|audit|settings|feature|error|why|reason|common|nav)\.[a-z_]+\b", text), (name, text)
    assert "undefined" not in text and "NaN" not in text and not re.search(r"\{\w+\}", text), name
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(SHOTS) / f"{name}.png"), full_page=True)


def button(page, name, exact=False):
    return page.get_by_role("button", name=name, exact=exact)


def ask(page, text):
    page.locator(".composer textarea").fill(text)
    page.keyboard.press("Enter")


def look_as(page, who):
    page.locator(".who select").select_option(label=who)


SALES, HR, FINANCE = "Aisha Khan (Sales)", "Karen Whitfield (HR)", "Priya Nair (Finance)"
HOTEL = "How much can a hotel cost under section 7.1 of the Travel and Expenses Policy?"
KEY = "# Key {kind}\n\nDocument no.: T-{n}\nEffective from: 1 April 2026\nAudience: All staff\n\n1. Purpose\n1.1 This document is about the keys of the building.\n\n2. Returning keys\n2.1 Return the key to reception within {days} days after you have used it."


@pytest.mark.parametrize("page", [(1280, 800), (390, 844)], indirect=True, ids=["pc", "phone"])
def test_whole_tour(page, server, tmp_path):
    size = "pc" if page.viewport_size["width"] > 500 else "phone"
    page.goto(server)
    button(page, "See the suggested model").click(timeout=60000)
    button(page, "Use this model").first.click(timeout=60000)
    button(page, "Open the app").click(timeout=60000)

    # the small search model is offered on the first page
    page.get_by_text("Ask about company policies in your own words").wait_for()
    page.get_by_role("heading", name="Search by meaning").wait_for()
    shot(page, f"{size}-01-ask")
    button(page, "Use", True).click()
    page.get_by_role("heading", name="Search by meaning").wait_for(state="detached", timeout=30000)

    # an answer with the clause, and what the program knows about it
    ask(page, HOTEL)
    card = page.locator("article.a").last
    card.get_by_text("were checked against the text").wait_for(timeout=30000)
    text = card.inner_text()
    assert "Answered from the versions valid today" in text and "7.1 (Accommodation)" in text and "£110 a night" in text and re.search(r"Changes on 1 Apr\w* \d{4}", text), text
    shot(page, f"{size}-02-answer")
    button(page, "This helped").click()
    page.get_by_text("Recorded as 8 minutes saved").wait_for()
    ask(page, "What was the hotel limit under section 7.1 of the Travel and Expenses Policy last December?")
    card = page.locator("article.a").last
    card.get_by_text("were checked against the text").wait_for(timeout=30000)
    assert "Answered from the versions that were valid on" in card.inner_text() and "Changed since then, on" in card.inner_text() and "£95 a night" in card.inner_text()
    shot(page, f"{size}-03-past")
    card.get_by_role("link", name=re.compile("Travel and Expenses Policy")).first.click()
    page.locator(".clause.on").wait_for()
    button(page, "Correct what was read").wait_for(state="detached")        # not a document manager

    # documents: another department sees another list
    page.goto(server + "#docs")
    page.get_by_role("link", name="Quotation and Contract Guide").wait_for()
    page.get_by_text("Only document managers can add").wait_for()
    shot(page, f"{size}-04-docs")
    look_as(page, HR)
    page.get_by_role("link", name="Bonus and Appraisal Guidelines").wait_for()
    assert page.get_by_role("link", name="Quotation and Contract Guide").count() == 0
    look_as(page, FINANCE)
    button(page, "Try with a practice Word file").click()
    page.get_by_role("heading", name="Car Park Policy").wait_for()
    assert "3.1 (Applying)" in page.inner_text(".book")
    button(page, "Correct what was read").click()
    shot(page, f"{size}-05-edit")
    page.get_by_role("dialog").get_by_label("Version", exact=True).fill("2 draft")
    page.get_by_role("dialog").get_by_role("button", name="Save").click()
    page.get_by_text("2 draft").first.wait_for()

    # a revision and what it touches
    page.goto(server + "#docs")
    page.get_by_role("link", name="Travel and Expenses Policy").first.click()
    page.get_by_text("Other documents to look at because of this revision").wait_for()
    page.get_by_text("It still has “10 days”, the old value of 10.1 (Claiming expenses).").wait_for()
    page.get_by_text("It says “section 9 of the Travel and Expenses Policy”").wait_for()
    assert page.locator("ins").count() and page.locator("del").count() and "What changed since version 4" in page.inner_text("main")
    shot(page, f"{size}-06-revision")
    button(page, "I have looked at all of them").click()
    page.get_by_text("Recorded as 40 minutes saved").wait_for()

    # a shared folder
    folder = tmp_path / "Shared"
    folder.mkdir()
    (folder / "Key Policy.md").write_text(KEY.format(kind="Policy", n=1, days=7), "utf-8")
    (folder / "Key Guide.md").write_text(KEY.format(kind="Guide", n=2, days=10), "utf-8")
    page.goto(server + "#docs")
    page.get_by_label("Folder", exact=True).fill(str(folder))
    button(page, "Read this folder").click()
    page.get_by_text("2 added, 0 updated").wait_for()
    shot(page, f"{size}-07-folder")

    # contradictions
    page.goto(server + "#checks")
    page.get_by_text("Let the AI compare clauses").wait_for(timeout=30000)
    shot(page, f"{size}-08-checks")
    button(page, "Let the AI compare clauses").click()
    page.get_by_text("pairs of similar clauses were compared").wait_for(timeout=60000)
    card = page.locator("article.finding").filter(has_text="Key Guide").filter(has_text="Key Policy").first
    assert card.locator("mark").count() == 2 and "“Key Policy” normally takes precedence" in card.inner_text()
    shot(page, f"{size}-09-conflicts")
    card.get_by_label("Note").fill("The guide now says 7 days")
    card.get_by_label("Status").select_option("fixed")
    page.get_by_text("Recorded as 30 minutes saved").wait_for()
    page.locator(".finding.closed").filter(has_text="Key Guide").filter(has_text="Key Policy").wait_for()
    button(page, "Broken reference").click()
    page.get_by_text("In “Travel and Expenses Policy”, section 9 was “9 Daily allowance” and is now “9 Cancelled trips”.").wait_for()
    shot(page, f"{size}-10-references")
    look_as(page, SALES)
    page.get_by_text("Only document managers can start the comparison").count()

    for name, text in (("savings", "Savings this month"), ("audit", "Check code"), ("models", "Models"), ("settings", "People and departments")):
        page.goto(server + "#" + name)
        page.get_by_text(text).first.wait_for()
        page.wait_for_timeout(300)
        shot(page, f"{size}-11-{name}")
    assert not re.search(r"[\u3040-\u30ff\u3400-\u9fff]", re.sub("日本語|简体中文|中文", "", page.inner_text("body")))

    # the other two languages, same screens
    look_as(page, FINANCE)
    for code in ("zh", "ja"):
        page.get_by_label(re.compile("表示する言語|显示语言|Language")).first.select_option(code)
        for name in ("ask", "docs", "docs/3", "checks", "savings", "audit", "settings"):
            page.goto(server + "#" + name)
            page.wait_for_timeout(500)
            shot(page, f"{size}-{code}-{name.replace('/', '-')}")
        page.goto(server + "#ask")
        ask(page, HOTEL)
        page.locator("article.a .note.ok").last.wait_for(timeout=30000)
        assert page.locator("article.a .notice", has_text=re.compile("変わ|变更")).count() >= 1
        shot(page, f"{size}-{code}-answer")
        page.reload()


@pytest.mark.parametrize("server", [False], indirect=True)
def test_without_ai(page, server):
    page.goto(server)
    button(page, "Start without AI").click(timeout=60000)
    page.get_by_text("Ask about company policies in your own words").wait_for()
    ask(page, "How much can a hotel cost?")
    page.get_by_text("The nearest clauses are shown as they are, without AI.").wait_for()
    assert "7.1 (Accommodation)" in page.locator("article.a").inner_text() and "so the words were compared" in page.locator("article.a").inner_text()
    shot(page, "pc-20-no-ai")
    page.goto(server + "#checks")
    page.get_by_text("They may be fine.").wait_for()
    shot(page, "pc-21-suspicions")
    page.goto(server + "#settings")
    page.get_by_text("Not used, because AI is switched off.").wait_for()
    with page.expect_event("load"):
        button(page, "Remove the sample").click()
    page.get_by_role("button", name="Restore the sample").wait_for()
    page.goto(server + "#docs")
    page.get_by_text("There are no documents yet.").wait_for()
    shot(page, "pc-22-empty")
    page.goto(server + "#ask")
    ask(page, "How much can a hotel cost?")
    page.locator("article.a .note, article.a .body").first.wait_for()
    page.wait_for_timeout(500)
    shot(page, "pc-23-nothing")
    page.goto(server + "#settings")
    button(page, "Clear everything and start over").click()
    with page.expect_event("load"):         # the page starts again by itself
        page.get_by_role("dialog").get_by_role("button", name="Clear everything").click()
    page.get_by_text("People and departments").wait_for()
    page.goto(server + "#docs")
    page.get_by_role("link", name="Travel and Expenses Policy").first.wait_for()


def test_the_next_note_can_be_written_while_the_one_before_is_saved(page, server):
    start_without_ai(page, server)
    page.locator(".who select").wait_for()
    look_as(page, FINANCE)
    page.goto(server + "#checks")
    notes = page.locator("article.finding input")
    notes.nth(1).wait_for()
    notes.nth(0).fill("The first note")
    notes.nth(1).click()
    page.keyboard.type("The second note", delay=110)
    assert notes.nth(1).input_value() == "The second note"
    page.keyboard.press("Enter")          # saved; now the page may be drawn anew
    page.wait_for_timeout(2000)
    page.reload()
    notes.nth(1).wait_for()
    assert [notes.nth(n).input_value() for n in (0, 1)] == ["The first note", "The second note"]


SLOW = """{ const real = window.fetch; window.delay = 0;          // a PC on which every save takes a moment
  window.fetch = async (url, o) => { if (o?.method && o.method !== "GET") await new Promise((r) => setTimeout(r, window.delay)); return real(url, o); }; }"""


def instead(page, field, text, delay=120):
    """Clicks into the field and writes something else, as a person does."""
    field.click()
    page.keyboard.press("Control+A")
    page.keyboard.type(text, delay=delay)


@pytest.mark.parametrize("server", [False], indirect=True)
def test_what_is_being_typed_is_never_lost(page, server):
    """The note on one finding is written while another one is saved."""
    page.add_init_script(SLOW)
    page.goto(server)
    button(page, "Start without AI").click(timeout=60000)
    page.locator("nav.nav").wait_for()
    look_as(page, FINANCE)
    page.goto(server + "#checks")
    cards = page.locator("article.finding")
    cards.nth(2).wait_for()
    titles = [cards.nth(n).inner_text().split("\n")[1] for n in range(3)]
    page.evaluate("delay = 600")
    cards.nth(1).get_by_label("Note").fill("The first note")
    third = cards.nth(2).get_by_label("Note")
    instead(page, third, "Typing the second note", 130)
    assert third.input_value() == "Typing the second note" and third.evaluate("(x) => x === document.activeElement")
    cards.nth(0).locator("select").select_option("fine")          # its card goes to the end of the list
    note = page.locator("article.finding", has_text=titles[2]).first.get_by_label("Note") if titles.count(titles[2]) == 1 else cards.nth(1).get_by_label("Note")
    instead(page, note, "A note after the status", 150)
    page.wait_for_timeout(1500)
    assert page.evaluate("document.activeElement.value") == "A note after the status"
    page.locator("h2").first.click()
    page.wait_for_timeout(1500)
    me = page.locator(".who select").input_value()
    notes = {f["note"]: f["state"] for f in page.request.get(f"{server}api/checks?me={me}").json()["findings"]}
    assert {"The first note", "A note after the status"} <= set(notes) and "fine" in notes.values()
    assert "closed" in cards.last.get_attribute("class")

    page.goto(server + "#settings")
    people = page.locator("section.panel", has=page.get_by_role("heading", name="People and departments"))
    name, words = people.locator("input[type=text]").first, page.locator(".field textarea")
    words.fill("Project Kingfisher")
    name.fill("Morgan Example")
    people.locator("input[type=text]").nth(1).fill("Finance")
    button(page, "Add", True).click()
    instead(page, name, "Robin Example", 160)
    people.get_by_text("Morgan Example").wait_for()
    assert (name.input_value(), words.input_value()) == ("Robin Example", "Project Kingfisher")
    assert page.locator(".who option", has_text="Morgan Example").count() == 1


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
