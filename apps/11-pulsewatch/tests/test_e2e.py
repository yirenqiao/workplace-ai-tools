"""Clicks through every screen in a real browser, with the stand-in model and the little shop, which really breaks.

Run:  pytest tests/test_e2e.py         (needs: pip install playwright && playwright install chromium)
SHOTS=folder saves a screenshot of every screen.
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from helpers import start_without_ai, type_date, until

sync = pytest.importorskip("playwright.sync_api")

PORT = 9031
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
def server(home, model, request):
    port = PORT + int(os.environ.get("PYTEST_XDIST_WORKER", "gw0")[2:])
    model("qwen3.5-2b"), model("qwen3.5-4b")
    env = dict(os.environ, GENBA_AI_HOME=str(home), LLAMA_SERVER=os.environ.get("LLAMA_SERVER", ""), PYTHONIOENCODING="utf-8", FAKE_REPLIES=str(Path(__file__).with_name("fake_replies.py")), **getattr(request, "param", {}))
    proc = subprocess.Popen([sys.executable, "-m", "pulsewatch", "--no-browser", "--port", str(port)], env=env)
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
    width, height = getattr(request, "param", (1280, 800))
    context = browser.new_context(viewport={"width": width, "height": height}, locale="en-GB", accept_downloads=True)
    p = context.new_page()
    p.set_default_timeout(15000)
    p.problems = []
    p.on("pageerror", lambda e: p.problems.append(str(e)))
    p.on("console", lambda m: p.problems.append(m.text) if m.type in ("error", "warning") and not re.search(r"status of 4(00|04|09)", m.text) else None)
    p.on("request", lambda r: p.problems.append("outside: " + r.url) if "//127.0.0.1" not in r.url and not r.url.startswith(("data:", "blob:")) else None)
    yield p
    assert not p.problems
    context.close()


def shot(page, name, lang=""):
    # nothing may stick out sideways and no key may be visible instead of a text
    wide = page.evaluate("[...document.querySelectorAll('body *')].filter((e) => e.getBoundingClientRect().right > innerWidth + 1 && !e.closest('.scroll, .nav')).map((e) => e.tagName + '.' + e.className)")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (name, wide[:5])
    text = page.inner_text("body")
    assert not re.search(r"\b(?:symptom|effect|kind|chg|topic|why|level|span|act|by|now|play|inc|incs|alike|fact|chgs|mon|type|tells|ai|paper|check|hook|sample|setup|models|savings|audit|settings|feature|error|reason|common|nav)\.[a-z_]+\b|\{\w+\}", text.replace("settings.json", "").replace('{"text"', "")), (name, re.findall(r".{10}\b[a-z]+\.[a-z_]+\b", text)[:5])
    assert lang or not re.search(r"[ぁ-んァ-ヶ一-龠]", re.sub("日本語|中文", "", text)), name
    assert "undefined" not in text and "NaN" not in text and "[object" not in text and not re.search(r"\b(?:null|false)\b", text), name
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
    button(page, "See the suggested model").click(timeout=60000)
    button(page, "Use this model").first.click(timeout=60000)
    button(page, "Open the app").last.click(timeout=60000)
    page.get_by_text("Everything is running").wait_for(timeout=30000)


def ask(server, path, body=None, method=None):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    r = urllib.request.Request(server + path, json.dumps(body).encode() if body is not None else None, {"Content-Type": "application/json"}, method=method or ("POST" if body is not None else "GET"))
    return json.load(opener.open(r))


def break_it(page, name):
    """Presses a button of the sample and waits until the program has noticed the stop."""
    page.wait_for_timeout(3000)          # a few good looks before, as in real life
    button(page, name).click()
    page.locator("a.incident").first.wait_for(timeout=40000)


@pytest.mark.parametrize("page", [(1280, 800), (390, 844)], indirect=True, ids=["pc", "phone"])
def test_whole_tour(page, server, tmp_path):
    size = "pc" if page.viewport_size["width"] > 500 else "phone"
    start(page, server)
    shot(page, f"{size}-01-fine")

    # it breaks, and the change before it is named: not the last one, but the one that fits
    break_it(page, "Fill the disk")
    card = page.locator("a.incident").first
    card.get_by_text("Disk usage reached 100%").wait_for()
    assert "Online shop is returning errors" in card.inner_text() and "A guess" in card.inner_text()
    page.wait_for_timeout(500)
    shot(page, f"{size}-02-stopped")
    until(page, "document.title.startsWith('■')")
    card.click()
    page.locator(".cand").first.wait_for()
    assert page.title().startswith("■"), page.title()          # on the next page as well, without a gap
    first = page.locator(".cand").first.inner_text()
    assert "100%" in first and "Strong" in first and "disk space" in first
    assert "Version changed from 2.4.0 to 2.4.0-1" in page.locator(".cands").inner_text()          # the later release is there, but not first
    page.locator(".alike", has_text="put the log level back to normal").wait_for()
    page.locator(".cand summary").first.click()
    page.locator("table.points").first.wait_for()

    # the AI sees the same list, and its sources can be pressed
    button(page, "Ask", exact=True).click()
    page.locator(".a", has_text="The AI’s guess").wait_for(timeout=60000)
    page.locator("button.cite").first.click()
    page.locator(".fact.on", has_text="CHANGE, ").wait_for()

    # what was done
    button(page, "+ Looked at the screens and logs").click()
    page.locator(".acts-list", has_text="Looked at the screens and logs").wait_for()
    page.get_by_label("Something else").fill("Moved the old logs to files01")
    button(page, "Write down").click()
    page.locator(".acts-list", has_text="Moved the old logs to files01").wait_for()
    shot(page, f"{size}-03-outage")

    # put right: noticed as well
    go(page, "Right now")
    button(page, "Put it right").click()
    page.get_by_text("Over, but not closed yet").wait_for(timeout=30000)
    page.locator("a.incident.over").first.click()
    page.get_by_text("of undoing it, everything worked again").first.wait_for()
    page.get_by_label("Impact (who").fill("Customers could not place orders.")
    page.get_by_label("How it was put right").click()
    page.get_by_text("Saved").first.wait_for()

    # the report calls it a guess; after a person has checked, it does not
    page.get_by_role("link", name="Outage report (internal)").click()
    text = page.locator("textarea.paper-text")
    text.wait_for()
    assert "Cause (a guess, not confirmed yet)" in text.input_value() and "Moved the old logs to files01" in text.input_value()
    page.locator("ul.checks", has_text="still to be filled in").wait_for()
    button(page, "Polish with AI").click()
    page.get_by_text("Dates, times, numbers and headings are the same as in the draft.").wait_for(timeout=60000)
    text.fill(text.input_value() + "\nThe cause was the full disk.")
    button(page, "Save the text").click()
    page.locator("ul.checks", has_text="Certain about a cause").wait_for()
    shot(page, f"{size}-04-report")
    button(page, "Back to the draft").click()
    page.locator("ul.checks", has_text="Certain about a cause").wait_for(state="detached")
    page.get_by_role("link", name="Back to the outage").click()
    button(page, "This was the cause").first.click()
    button(page, "Confirm", exact=True).click()
    page.get_by_text("A person has checked this cause.").wait_for()
    page.get_by_role("link", name="Outage report (internal)").click()
    sync.expect(text).to_have_value(re.compile("confirmed by a person"))
    path = save(page, button(page, "Download as Word"), tmp_path)
    assert path.stat().st_size > 2000 and re.fullmatch(r"Outage report \d{4}-\d\d-\d\d\.docx", path.name)
    page.get_by_role("link", name="Notice for customers").click()
    page.get_by_text("Approved for customers by the person in charge").wait_for()
    assert button(page, "Download as Word").is_disabled() and "disk" not in text.input_value().lower().split("cause")[0]
    shot(page, f"{size}-05-notice")
    page.get_by_label("Name of the person").fill("Daniel Marsh")
    button(page, "Approve", exact=True).click()
    page.get_by_text("Approved by Daniel Marsh.").wait_for()
    assert save(page, button(page, "Download as Word"), tmp_path).stat().st_size > 2000
    page.get_by_role("link", name="Back to the outage").click()
    button(page, "Close it").click()
    page.get_by_text("● Closed").wait_for()

    # lists
    go(page, "Outages")
    page.locator("tbody tr").nth(7).wait_for()
    assert page.locator("tbody tr").count() == 8
    shot(page, f"{size}-06-outages")
    go(page, "Changes")
    page.get_by_label("What changed").fill("Added a firewall rule for the label printers")
    page.get_by_label("Kind").select_option("network")
    page.get_by_label("Where").select_option("Stock API")
    button(page, "Write down").click()
    page.locator("tr", has_text="Added a firewall rule for the label printers").get_by_text("Written by a person").wait_for()
    page.get_by_text("Let a script write it (").click()
    shot(page, f"{size}-07-changes")

    # something of one's own
    go(page, "What is watched")
    page.get_by_label("Name", exact=True).fill("My own page")
    page.get_by_label("Address", exact=True).fill(server)
    button(page, "Try it").click()
    page.locator(".note.ok", has_text="Running").wait_for()
    page.get_by_label("Every (seconds)").fill("3")
    button(page, "Save", exact=True).click()
    page.get_by_text("Too often.").wait_for()
    page.get_by_label("Every (seconds)").fill("5")
    button(page, "Save", exact=True).click()
    page.locator("tr", has_text="My own page").wait_for()
    shot(page, f"{size}-08-watched")

    for name in ("Models", "Savings", "Usage log", "Settings"):
        go(page, name)
        page.wait_for_timeout(400)
        shot(page, f"{size}-09-{name}")
    button(page, "Remove the sample").click()
    button(page, "Remove the sample").wait_for(state="detached")
    go(page, "Right now")
    page.locator(".watch", has_text="My own page").get_by_text("Running").wait_for()
    assert page.locator(".watch").count() == 1 and page.locator(".play").is_hidden()


@pytest.mark.parametrize("lang, words", [("zh", ("当前状态", "写满磁盘", "磁盘使用率达到 100%", "停止之前的变化", "推测，尚未确认")), ("ja", ("今の様子", "ディスクをいっぱいにする", "ディスクの使用率が 100% になった", "止まる前に変わったこと", "推測。まだ確認していません"))])
def test_other_languages(page, server, lang, words):
    page.add_init_script(f"localStorage.setItem('lang', '{lang}')")
    page.goto(server)
    page.locator(".wizard button.primary").first.click(timeout=60000)
    page.locator(".wizard button.primary").first.click(timeout=60000)
    page.locator(".wizard button.primary").last.click(timeout=60000)
    page.locator(".top h1", has_text=words[0]).wait_for()
    page.locator(".all-fine:not(.wait)").wait_for(timeout=30000)
    break_it(page, words[1])
    page.locator("a.incident", has_text=words[2]).click()
    page.locator("h2", has_text=words[3]).wait_for()
    page.locator(".alike li").first.wait_for()
    page.wait_for_timeout(500)
    shot(page, f"{lang}-outage", lang)
    page.locator(".panel", has=page.locator("h2", has_text="AI")).get_by_role("button").first.click()          # asked and answered in the language of the screen
    page.locator(".a .cite").first.wait_for(timeout=60000)
    page.locator("a[href^='#paper/'][href$='-inner']").click()          # and so is the report
    page.locator("textarea.paper-text").wait_for()
    assert words[4] in page.locator("textarea.paper-text").input_value()
    shot(page, f"{lang}-report", lang)
    for p in ("now", "incidents", "changes", "monitors", "savings", "settings"):
        page.goto(f"{server}#{p}")
        page.wait_for_timeout(700)
        shot(page, f"{lang}-{p}", lang)
        assert lang == "ja" or not re.search(r"[ぁ-んァ-ヶ]", re.sub("日本語|PulseWatch", "", page.inner_text(".page"))), p


def test_nothing_found_and_no_ai(page, server):
    page.goto(server)
    button(page, "Start without AI").first.click(timeout=60000)
    page.get_by_text("Everything is running").wait_for(timeout=30000)
    break_it(page, "Stop it for no reason")
    page.locator("a.incident", has_text="No change that would explain it was found").click()
    page.get_by_text("The program does not force an answer.").wait_for()
    button(page, "Ask", exact=True).click()
    page.locator(".note.warn", has_text="was found without AI and still stands").wait_for()
    shot(page, "noai-nothing")


@pytest.mark.parametrize("server", [{"FAKE_LLAMA": "wrong"}], indirect=True)
def test_an_ai_that_is_too_sure_is_not_shown(page, server):
    start(page, server)
    break_it(page, "Mistype a setting")
    page.locator("a.incident", has_text="db_port").click()
    button(page, "Ask", exact=True).click()
    page.locator(".note.bad", has_text="thrown away").wait_for(timeout=60000)
    assert "definitely" not in page.inner_text("body")


def test_what_is_being_typed_is_never_lost(page, server):
    """The outage goes on and is drawn anew, and the answer to the first save arrives while the next field is being filled in."""
    start_without_ai(page, server, 700)
    page.get_by_text("Everything is running").wait_for(timeout=30000)
    break_it(page, "Release a broken version")
    page.locator("a.incident").first.click()
    page.get_by_label("Impact (who").fill("Nobody can order")
    page.get_by_label("How many people or orders").click()
    page.keyboard.type("about thirty", delay=250)
    page.get_by_label("Something else").click()
    page.keyboard.type("Rang the supplier", delay=300)
    button(page, "+ Restarted it").click()
    page.locator(".acts-list", has_text="Restarted it").wait_for()
    assert page.get_by_label("Something else").input_value() == "Rang the supplier"
    page.get_by_label("How it was put right").click()
    page.keyboard.type("Rolled back", delay=300)
    page.get_by_label("How to prevent it").click()
    page.wait_for_timeout(2500)
    page.reload()
    page.get_by_label("How it was put right").wait_for()
    assert [page.get_by_label(x).input_value() for x in ("Impact (who", "How many people or orders", "How it was put right")] == ["Nobody can order", "about thirty", "Rolled back"]


def test_dates_can_be_typed(page, server):
    start_without_ai(page, server)
    go(page, "Changes")
    day = datetime.now() - timedelta(days=1)
    page.get_by_label("What changed").fill("Work of the day before")
    field = page.get_by_label("When")
    field.fill(f"{day:%Y-%m-%d}T08:15")
    type_date(page, field, day.year, day.month, day.day)
    assert field.input_value() == f"{day:%Y-%m-%d}T08:15"
    button(page, "Write down").click()
    page.locator("tr", has_text="Work of the day before").get_by_text("08:15:00").wait_for()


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
