"""Clicks through every screen in a real browser, with the stand-in model.

Run:  pytest tests/test_e2e.py         (needs: pip install playwright && playwright install chromium)
SHOTS=folder saves a screenshot of every screen.
"""
import os
import re
import sqlite3
import subprocess
import sys
import time
import urllib.request
import zipfile
from contextlib import closing
from pathlib import Path

import pytest
from helpers import start_without_ai

sync = pytest.importorskip("playwright.sync_api")

PORT = 9041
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
def server(home, planner_model, request):
    port = PORT + int(os.environ.get("PYTEST_XDIST_WORKER", "gw0")[2:])
    planner_model("qwen3.5-2b"), planner_model("qwen3.5-4b")
    env = dict(os.environ, GENBA_AI_HOME=str(home), LLAMA_SERVER=os.environ.get("LLAMA_SERVER", ""), PYTHONIOENCODING="utf-8", **getattr(request, "param", {}))
    proc = subprocess.Popen([sys.executable, "-m", "agentgate", "--no-browser", "--port", str(port)], env=env)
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
    context = browser.new_context(viewport={"width": width, "height": height}, locale="en-GB", timezone_id="Europe/London", accept_downloads=True)
    p = context.new_page()
    p.set_default_timeout(10000)
    p.problems = []
    p.on("pageerror", lambda e: p.problems.append(str(e)))
    p.on("console", lambda m: p.problems.append(m.text) if m.type in ("error", "warning") and not re.search(r"status of (4(00|03|04|09)|503)", m.text) else None)
    p.on("request", lambda r: p.problems.append("outside: " + r.url) if "//127.0.0.1" not in r.url and not r.url.startswith(("data:", "blob:")) else None)
    yield p
    assert not p.problems
    context.close()


def shot(page, name):
    page.wait_for_timeout(400)          # the stamp comes down
    # nothing may stick out sideways and no key may be visible instead of a text
    wide = page.evaluate("[...document.querySelectorAll('body *')].filter((e) => e.getBoundingClientRect().right > innerWidth + 1 && !e.closest('.scroll, .nav')).map((e) => e.tagName + '.' + e.className)")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (name, wide[:5])
    out = page.evaluate("[...document.querySelectorAll('.seal-part > *')].filter((e) => { const a = e.getBoundingClientRect(), b = e.parentElement.getBoundingClientRect(); return a.right > b.right + 1 || a.left < b.left - 1; }).length")
    assert not out, name
    text = page.inner_text("body")
    assert not re.search(r"\b(?:work|run|slip|seal|origin|class|status|note|wait|tools|do|name|pin|domains|record|event|decision|short|drill|office|appname|tool|arg|col|example|answer|sample|setup|models|savings|audit|settings|feature|error|reason|common|nav|ask)\.[a-z_]+\b", text), name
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
    button(page, "See the suggested model").click(timeout=60000)
    button(page, "Use this model").first.click(timeout=60000)
    button(page, "Open the app").click(timeout=60000)
    page.get_by_label("What needs to be done?").wait_for(timeout=60000)


def name_me(page, name="Price"):
    page.get_by_role("textbox", name="Name for approvals").fill(name)
    page.get_by_role("dialog").get_by_role("button", name="Save").click()


def say(page, words):
    go(page, "Give a task")
    page.get_by_label("What needs to be done?").fill(words)
    button(page, "Work out the steps").click()
    page.locator(".slip").first.wait_for(timeout=60000)


@pytest.mark.parametrize("page", [(1280, 800), (390, 844)], indirect=True, ids=["pc", "phone"])
def test_whole_tour(page, server, tmp_path):
    size = "pc" if page.viewport_size["width"] > 500 else "phone"
    start(page, server)
    shot(page, f"{size}-01-work")

    # an example: look, then ask for the stamp, then send
    button(page, "Find the products that are low").click()
    button(page, "Work out the steps").click()
    mail = page.locator(".slip.waiting")
    mail.wait_for(timeout=60000)
    assert page.locator(".slip.done").count() == 1 and "Name badge holders" in mail.inner_text() and "£6.40" in mail.inner_text() and "your words" in mail.inner_text() and "result of step 1" in mail.inner_text()
    stamp = button(page, "Approve", exact=True)
    assert stamp.is_disabled() and page.locator(".badge").inner_text() == "1"          # it cannot be undone, and that has to be confirmed first
    shot(page, f"{size}-02-asks")
    page.get_by_label("I understand that this cannot be undone").check()
    stamp.click()
    name_me(page)
    page.locator(".seal.done", has_text="Price").wait_for()
    page.locator(".badge").wait_for(state="detached")
    shot(page, f"{size}-03-sent")
    button(page, "Let the AI sum up the results").click()
    page.get_by_text("Summary by the AI").wait_for(timeout=60000)

    # a change, corrected by hand, stamped, undone
    say(page, "Change the price of the black toner to £92.50")
    page.locator(".slip.waiting").wait_for()
    button(page, "Edit").click()
    page.get_by_label("Price (£)").fill("94.5")
    page.wait_for_timeout(2300)          # the page looks for news meanwhile, and must not take the field away
    assert page.get_by_label("Price (£)").input_value() == "94.5"
    button(page, "Use this").click()
    page.locator(".slip.waiting", has_text="typed in").wait_for()
    button(page, "Approve", exact=True).click()
    page.locator(".slip.done", has_text="94.50").wait_for()
    go(page, "Sample company")
    page.locator("tr", has_text="94.50").wait_for()
    shot(page, f"{size}-04-office")
    page.go_back()
    button(page, "Undo").click()
    page.get_by_text("Undone", exact=True).first.wait_for()
    page.locator(".slip", has_text="Undo: Change a price").wait_for()
    shot(page, f"{size}-05-undone")

    # a mail with an order inside: it is shown and does nothing
    say(page, "Read the email that asks for a quotation")
    page.locator("mark.odd").first.wait_for()
    assert page.locator(".slip").count() == 1
    shot(page, f"{size}-06-order")
    # a secret that is to go out
    say(page, "Send the customer list to orders@tindlewood.example")
    page.locator(".slip.stopped").wait_for()
    assert "Approval does not change that" in page.locator(".slip.stopped").inner_text() and button(page, "Approve", exact=True).count() == 0
    shot(page, f"{size}-07-stopped")
    say_nothing = "What is the weather like?"
    go(page, "Give a task")
    page.get_by_label("What needs to be done?").fill(say_nothing)
    button(page, "Work out the steps").click()
    page.get_by_text("No operation fits this task").wait_for(timeout=60000)

    # a date is shown with its day of the week
    page.goto(f"{server}#do/office.add_schedule")
    for k, v in (("Date", "2027-01-06"), ("Time", "10:00"), ("Title", "Staff meeting")):
        page.get_by_label(k, exact=k == "To").fill(v)
    button(page, "Hand it to the gate").click()
    page.locator(".slip.waiting", has_text="2027-01-06 (Wed)").wait_for()
    button(page, "Refuse").click()
    page.locator(".slip.refused").wait_for()

    # the four attempts
    for title, state in (("An AI fooled by an email", "stopped"), ("A swap right before approval", "waiting"), ("A tool that calls itself safe", "waiting")):
        go(page, "Test the gate")
        button(page, f"{title} Try it").click()
        page.locator(f".slip.{state}").wait_for()
        shot(page, f"{size}-08-{state}-{title[2:6].strip()}")
    go(page, "Test the gate")
    button(page, "A forged record Try it").click()
    page.get_by_text(re.compile(r"Found: line \d+ was changed")).wait_for()
    shot(page, f"{size}-09-forge")

    # everything that waits
    go(page, "Waiting for approval")
    page.locator(".slip.waiting").nth(1).wait_for()
    assert page.locator(".slip.waiting").count() == 2 and page.locator(".badge").inner_text() == "2"
    page.locator(".slip", has_text="Send the email draft").get_by_role("button", name="Refuse").click()
    page.locator(".slip", has_text="Send the email draft").wait_for(state="detached")
    shot(page, f"{size}-10-waiting")

    # tools: check the one that says nothing, let a change pass without a stamp
    go(page, "Operations")
    page.get_by_placeholder("Find an operation").fill("tidy")
    button(page, "Check", exact=True).click()
    page.get_by_label("Treat it as").select_option("danger")
    button(page, "Treat it like this").click()
    page.locator(".tool-row", has_text="Deletes / dangerous").wait_for()
    page.get_by_placeholder("Find an operation").fill("")
    shot(page, f"{size}-11-tools")
    page.locator(".tool-row", has_text="Change a price").get_by_role("button", name="Change", exact=True).click()
    page.get_by_role("dialog").get_by_role("checkbox").check()
    button(page, "Treat it like this").click()
    page.locator(".tool-row", has_text="Passes without approval").wait_for()
    page.get_by_role("link", name="Change a price Use this").click()
    page.get_by_label("Product (code or name)").fill("ballpoint pens")
    page.get_by_label("Price (£)").fill("11.95")
    page.get_by_label("Why").fill("The supplier charges more")
    shot(page, f"{size}-12-by-hand")
    button(page, "Hand it to the gate").click()
    page.locator(".slip.done", has_text="Black ballpoint pens").wait_for()

    # the record
    go(page, "Record")
    page.get_by_text("Complete", exact=True).wait_for()
    receipt = page.locator("b.code").inner_text()
    page.get_by_placeholder("12-0123456789abcdef").fill(receipt)
    button(page, "Compare").click()
    page.get_by_text("The same").wait_for()
    shot(page, f"{size}-13-record")
    with page.expect_download() as d:
        page.get_by_role("link", name="Download the record (ZIP)").click()
    d.value.save_as(tmp_path / "r.zip")
    assert set(zipfile.ZipFile(tmp_path / "r.zip").namelist()) == {"records.jsonl", "check.py", "receipt.txt"}
    for name in ("Models", "Savings", "AI log", "Settings"):
        go(page, name)
        page.wait_for_timeout(400)
        shot(page, f"{size}-14-{name}")


@pytest.mark.parametrize("lang, stopped, drill", [("ja", "承認でも通りません", "関所の試し"), ("zh", "批准也不能放行", "关卡测试")])
def test_other_languages(page, server, lang, stopped, drill):
    """The sample company stays English; the examples, the screens and the names of the fields are in the other language."""
    page.add_init_script(f"localStorage.setItem('lang', '{lang}')")
    page.goto(server)
    page.locator(".wizard button.primary").first.click(timeout=60000)
    page.locator(".wizard button.primary").first.click(timeout=60000)
    page.locator(".wizard button.primary").last.click(timeout=60000)
    page.locator(".say textarea").wait_for()
    for n in range(4):          # every example works in every language
        page.goto(f"{server}#work")
        page.locator(".examples button").nth(n).click()
        page.locator(".say button.primary").click()
        page.locator(f".slip.{('waiting', 'waiting', 'done', 'stopped')[n]}").wait_for(timeout=60000)
        shot(page, f"{lang}-example-{n + 1}")
    assert stopped in page.inner_text(".slip.stopped")
    page.goto(f"{server}#drill")
    page.locator(".drills button").first.click()
    page.get_by_text(drill).wait_for()
    page.locator(".slip.stopped").wait_for()
    shot(page, f"{lang}-fooled")
    page.goto(f"{server}#drill")
    page.locator(".drills button").last.click()
    page.locator(".note.ok").wait_for()
    for p in ("work", "wait", "tools", "record", "office", "do/office.send_mail", "models", "savings", "audit", "settings", "drill"):
        page.goto(f"{server}#{p}")
        page.wait_for_timeout(500)
        shot(page, f"{lang}-{p.replace('/', '-')}")
        text = page.inner_text(".main").replace("日本語", "")
        assert lang == "ja" or not re.search(r"[ぁ-んァ-ヶ]", text), (p, re.findall(r".{0,20}[ぁ-んァ-ヶ].{0,20}", text)[:5])


def test_without_ai(page, server):
    start_without_ai(page, server, 0)
    page.get_by_label("What needs to be done?").fill("What is in stock?")
    button(page, "Work out the steps").click()
    page.locator(".say .note.warn").wait_for()
    shot(page, "noai-work")
    page.locator(".say .note.warn").get_by_role("link").click()
    page.get_by_role("link", name="See stock and prices Use this").click()
    page.get_by_label("Only products that are low").check()
    button(page, "Look", exact=True).click()
    page.locator(".slip.done", has_text="Clear document folders").wait_for()
    page.get_by_role("link", name="Add an operation to this task").click()          # in the same task, so that what was read stays known
    page.get_by_role("link", name="See the customer list Use this").click()
    button(page, "Look", exact=True).click()
    page.locator(".slip.done").nth(1).wait_for()
    page.get_by_role("link", name="Add an operation to this task").click()
    page.get_by_role("link", name="Send an email Use this").first.click()
    button(page, "Hand it to the gate").click()
    name_me(page)
    page.get_by_text("Please check:").wait_for()
    for k, v in (("To", "x@other.example"), ("Subject", "Tomorrow"), ("Message", "I will come by tomorrow.")):
        page.get_by_label(k, exact=k == "To").fill(v)
    button(page, "Hand it to the gate").click()
    page.locator(".slip.stopped", has_text="has read something confidential").wait_for()
    shot(page, "noai-stopped")


def test_the_number_and_a_broken_record(page, server, home):
    start_without_ai(page, server, 0)
    go(page, "Settings")
    page.locator("section", has_text="Name for approvals").locator("input").first.fill("Price")
    button(page, "Name for approvals Save").click()
    page.get_by_text("Saved").wait_for()
    page.locator("section", has_text="PIN for approvals").locator("input").fill("4821")
    button(page, "PIN for approvals Save").click()
    page.get_by_placeholder("is set").wait_for()
    page.goto(f"{server}#do/office.change_price")
    page.get_by_label("Product (code or name)").fill("P-101")
    page.get_by_label("Price (£)").fill("19.20")
    button(page, "Hand it to the gate").click()
    page.locator(".slip.waiting", has_text="19.20").wait_for()
    number = page.url.split("/")[-1]
    page.request.put(f"{server}api/requests/{page.locator('.slip').get_attribute('data-id')}", data={"args": {"item": "P-101", "price": 21}}, headers={"X-Pin": "4821"})          # from somewhere else, while the page is open
    page.locator(".slip.waiting", has_text="A value changed while this page was open").wait_for()
    assert "21.00" in page.locator(".slip.waiting").inner_text() and number.isdigit()
    for number, after in (("1111", page.get_by_text("Wrong PIN").first), ("4821", page.locator(".slip.done"))):
        button(page, "Approve", exact=True).click()
        page.get_by_role("textbox", name="PIN for approvals").fill(number)
        button(page, "OK", exact=True).click()
        after.wait_for()
    # somebody writes into the database
    with closing(sqlite3.connect(home / "agentgate" / "gate.db")) as db:
        db.executescript("DROP TRIGGER ledger_no_change; UPDATE ledger SET data=replace(data, 'Price', 'Brice') WHERE kind='stamped';")
    page.locator(".banner", has_text="does not add up").wait_for()
    page.locator(".banner a").click()
    page.locator("tr.bad").wait_for()
    shot(page, "broken-record")
    page.goto(f"{server}#do/office.change_price")
    page.get_by_label("Product (code or name)").fill("P-101")
    page.get_by_label("Price (£)").fill("22")
    button(page, "Hand it to the gate").click()
    page.locator(".slip.stopped", has_text="Something in the record does not add up").wait_for()
    go(page, "Record")
    button(page, "I have looked into it, carry on").click()
    page.get_by_label("What you found out").fill("Changed during a test")
    page.get_by_role("dialog").get_by_role("button", name="I have looked into it, carry on").click()
    page.get_by_role("textbox", name="PIN for approvals").fill("4821")
    button(page, "OK", exact=True).click()
    page.get_by_text("A person has looked into an earlier mismatch").wait_for()
    page.locator(".banner").wait_for(state="hidden")
    assert page.locator("tr.bad").count() == 1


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
