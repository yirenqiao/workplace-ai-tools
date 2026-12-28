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
            b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None, args=["--lang=en-GB"])
        except sync.Error as exc:
            pytest.skip(f"no browser: {exc}")
        yield b
        b.close()


@pytest.fixture
def server(home, model, replies, request):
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
    context = browser.new_context(viewport={"width": width, "height": height}, locale="en-GB", accept_downloads=True)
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


def files(home, lang="en"):
    root = next((home / "flowforge/samples" / lang).iterdir())
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


@pytest.mark.parametrize("page", [(1280, 800), (390, 844)], indirect=True, ids=["pc", "phone"])
def test_whole_tour(page, server, home):
    size = "pc" if page.viewport_size["width"] > 500 else "phone"
    page.goto(server)
    button(page, "See the suggested model").click(timeout=60000)
    button(page, "Use this model").first.click(timeout=60000)
    button(page, "Open the app").click(timeout=60000)
    page.locator(".flow-card").first.wait_for()
    assert page.locator(".flow-card").count() == 3
    before = files(home)
    shot(page, f"{size}-01-flows")

    # words -> flow, each step with the words it came from
    go(page, "Make from words")
    page.get_by_label("What is the chore?").fill("Move the PDFs in Inbox to another folder. Tell the others on Slack")
    shot(page, f"{size}-02-make")
    button(page, "Make the flow").click()
    page.locator(".step").first.wait_for(timeout=60000)
    page.locator(".draft").get_by_text("Every step goes back to words you wrote.").wait_for()
    page.get_by_text("This app cannot do this: \"Tell the others on Slack\"").wait_for()
    page.locator(".step", has_text="Move").click()
    page.locator(".editor").get_by_text("From your words").wait_for()
    assert button(page, "Take a look").is_disabled()
    page.get_by_label("To folder").fill("Sorted/")
    page.get_by_label("To folder").press("End")
    button(page, "Month of the file", exact=True).click()
    page.locator(".step", has_text="Sorted/⟨Month of the file⟩").wait_for()
    page.wait_for_timeout(300)
    shot(page, f"{size}-03-flow")

    # first gate: made-up files
    button(page, "Start the rehearsal").click()
    page.get_by_text("every file came back as it was").wait_for()
    page.get_by_text("No file has arrived").wait_for()
    page.wait_for_timeout(600)
    assert files(home) == before
    shot(page, f"{size}-04-rehearsal")

    # second gate: the real folder is read, nothing moves
    page.locator(".gates").get_by_role("button", name="Take a look").click()
    page.get_by_text("Nothing has happened yet").wait_for()
    assert page.locator(".deed-table tr").count() == 5 and "5 moved" in page.locator(".big-count").first.inner_text() and files(home) == before
    page.get_by_text("Seen, and left alone (2)").click()
    shot(page, f"{size}-05-look")

    # third gate: only now
    button(page, "Run exactly this").first.click()
    page.locator("dialog").get_by_text("You can undo this for 30 days").wait_for()
    shot(page, f"{size}-06-agree")
    page.locator("dialog").get_by_role("button", name="Run exactly this").click()
    page.get_by_text("Done, exactly as shown").wait_for()
    after = files(home)
    assert len(after) == len(before) and sum(n.startswith("Sorted/") for n in after) == 5
    shot(page, f"{size}-07-done")
    button(page, "Undo this run").click()
    page.locator("dialog").get_by_role("button", name="Undo this run").click()
    page.get_by_text("The files are as they were before the run.").wait_for()
    assert files(home) == before

    # what changed since the look stops the run
    page.goto(f"{server}#flows")
    page.locator(".flow-card a", has_text="Draft an order").click()
    button(page, "Start the rehearsal").click()
    page.locator(".rehearsal").wait_for()
    page.wait_for_timeout(500)
    shot(page, f"{size}-08-fork")
    page.get_by_label("Look at the set time").check()
    page.get_by_text("Next:").wait_for()
    page.locator(".gates").get_by_role("button", name="Take a look").click()
    page.get_by_text("3: the condition holds").wait_for()
    shot(page, f"{size}-09-mail")
    stock = next(p for p in (home / "flowforge/samples/en").rglob("Stock list.xlsx"))
    kept = stock.read_bytes()
    stock.write_bytes(b"broken")
    button(page, "Run exactly this").first.click()
    page.locator("dialog").get_by_role("button", name="Run exactly this").click()
    page.get_by_text("The folder has changed since you looked").first.wait_for()
    page.get_by_text("Stock list.xlsx\" could not be opened").wait_for()
    shot(page, f"{size}-10-changed")
    stock.write_bytes(kept)

    go(page, "Runs")
    page.locator("table tbody tr").first.wait_for()
    shot(page, f"{size}-11-runs")
    go(page, "Folders")
    button(page, "Browse").click()
    page.locator(".browse button").first.wait_for()
    shot(page, f"{size}-12-browse")
    button(page, "Cancel").click()
    page.get_by_label("Path of the folder").fill(os.path.abspath(os.sep))
    button(page, "Add", exact=True).click()
    page.locator("#toast", has_text="cannot be chosen").wait_for()
    own = home.parent / "own"
    own.mkdir()
    page.get_by_label("Path of the folder").fill(str(own))
    button(page, "Add", exact=True).click()
    page.locator(".line", has_text="own").wait_for()
    shot(page, f"{size}-13-folders")
    for name in ("Models", "Savings", "Usage log", "Settings"):
        go(page, name)
        page.wait_for_timeout(400)
        shot(page, f"{size}-14-{name}")
    button(page, "Remove the sample").click()
    button(page, "Remove the sample").wait_for(state="detached")
    go(page, "Flows")
    page.locator(".flow-card").wait_for(state="detached", timeout=3000)


def test_a_mistake_is_explained_and_mended_with_one_press(page, server, home):
    start_without_ai(page, server, 0)
    page.locator(".flow-card a", has_text="Draft an order").click()
    page.locator(".step", has_text="Keep some rows").click()
    page.get_by_label("Column", exact=True).fill("Stock")
    page.get_by_label("Column", exact=True).press("Tab")
    button(page, "Start the rehearsal").click()
    page.locator(".rehearsal").wait_for()          # made-up tables have whatever the flow asks for …
    page.locator(".gates").get_by_role("button", name="Take a look").click()
    page.get_by_text("There is no column \"Stock\"").wait_for()          # … the real ones do not
    page.get_by_text("Stopped at: Keep some rows").wait_for()
    shot(page, "mend-1")
    button(page, "Use the column \"In stock\"").click()
    page.get_by_text("Nothing has happened yet").wait_for()
    page.get_by_text("3: the condition holds").wait_for()
    shot(page, "mend-2")


def test_without_ai(page, server, home):
    start_without_ai(page, server, 0)
    go(page, "Make from words")
    page.locator(".examples button", has_text="Stock list").click()
    button(page, "Make the flow").click()
    page.get_by_text("You can build the same flow from a template without AI").wait_for()
    first = page.locator("section .template").first
    assert "Draft an order" in first.inner_text()
    shot(page, "noai-1")
    first.click()
    page.locator(".step", has_text="Check and branch").wait_for()
    # built by hand from nothing
    go(page, "Make from words")
    button(page, "Start from nothing").click()
    page.get_by_label("File names", exact=True).fill("*.pdf")
    page.get_by_label("Folder", exact=True).fill("Scans")
    page.locator(".add select").select_option("rename")
    page.locator(".add").get_by_role("button", name="Add", exact=True).click()
    page.get_by_text("1 thing needs fixing").wait_for()
    shot(page, "noai-2")
    page.get_by_label("New name", exact=True).fill("Delivery note {n}")
    page.get_by_label("New name", exact=True).press("Tab")
    page.locator(".note.bad").wait_for(state="detached")
    button(page, "Start the rehearsal").click()
    page.locator(".files li.new").first.wait_for()
    page.locator(".gates").get_by_role("button", name="Take a look").click()
    page.locator(".deed-table tr", has_text="scan0001.pdf").get_by_text("Delivery note 001.pdf").wait_for()


def test_what_is_being_typed_is_never_lost(page, server):
    """The answer to the first save arrives while the next field is being filled in."""
    start_without_ai(page, server, 900)
    page.locator(".flow-card a", has_text="by month").click()
    page.get_by_label("File names", exact=True).fill("Invoice*.pdf")
    page.get_by_label("Folder", exact=True).click()
    page.keyboard.press("End")
    page.keyboard.type("/New", delay=350)          # the first save comes back in the middle of this
    assert page.get_by_label("Folder", exact=True).input_value() == "Inbox/New"
    page.locator(".step", has_text="Move").click()
    page.get_by_label("To folder").fill("Monthly")
    page.get_by_label("Name of the flow").fill("Another name")
    page.get_by_label("When").select_option("week")
    button(page, "Thu", exact=True).click()
    button(page, "Mon", exact=True).click()
    page.get_by_label("Time", exact=True).focus()
    page.get_by_label("Time", exact=True).fill("07:45")
    page.get_by_label("Time", exact=True).blur()
    for _ in range(60):
        if page.evaluate("puts.at(-1).flow?.schedule") == "45 7 * * 4":
            break
        page.wait_for_timeout(500)
    page.wait_for_timeout(1500)
    page.reload()
    page.locator(".step", has_text="Monthly").wait_for()
    page.locator(".step", has_text="Invoice*.pdf in Inbox/New").wait_for()
    assert page.get_by_label("Name of the flow").input_value() == "Another name" and page.get_by_label("Time", exact=True).input_value() == "07:45"
    assert button(page, "Thu", exact=True).get_attribute("aria-pressed") == "true" and button(page, "Mon", exact=True).get_attribute("aria-pressed") == "false"


@pytest.mark.parametrize("lang, words", [("zh", ("流程", "库存不足", "开始演练", "预览", "还没有任何变动")), ("ja", ("流れ", "発注メール", "練習を始める", "下見する", "まだ何も動いていません"))])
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
    assert lang == "ja" or not re.search(r"[ぁ-んァ-ヶ]", page.inner_text(".page"))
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


def test_the_english_screens_are_in_english(page, server, home):
    """No sign of another language, no text that is cut off, and pounds."""
    start_without_ai(page, server, 0)
    page.locator(".flow-card a", has_text="Add up sales").click()
    button(page, "Start the rehearsal").click()
    page.locator(".rehearsal").wait_for()
    page.wait_for_timeout(400)
    shot(page, "en-sum-flow")
    page.locator(".gates").get_by_role("button", name="Take a look").click()
    page.get_by_text(re.compile(r"Total sales: £[\d,]+\.\d\d")).wait_for()
    page.get_by_text("42 rows from 3 files (1 line with totals left out)").wait_for()
    shot(page, "en-sum-look")
    for p in ("flows", "make", "runs", "folders", "models", "savings", "audit", "settings"):
        page.goto(f"{server}#{p}")
        page.wait_for_timeout(500)
        text = page.inner_text("body")
        assert not re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", re.sub("日本語|简体中文", "", text)), (p, text)
        shot(page, f"en-{p}")


def test_two_times_a_day_and_the_last_working_day(page, server, home):
    start_without_ai(page, server, 0)
    page.locator(".flow-card a", has_text="by month").click()
    page.get_by_label("When").select_option("day")
    button(page, "+ another time").click()
    page.get_by_label("Another time").wait_for()
    page.wait_for_timeout(400)
    assert page.evaluate("puts.at(-1).flow.schedule") == "0 9,13 * * *"
    page.get_by_label("When").select_option("month_work")
    page.wait_for_timeout(400)
    assert page.evaluate("puts.at(-1).flow.schedule") == "0 9,13 LW * *"
    page.goto(f"{server}#flows")
    page.get_by_text("On the last working day of each month at 09:00, 13:00").wait_for()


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
