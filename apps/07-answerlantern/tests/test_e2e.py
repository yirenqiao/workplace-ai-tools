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

PORT = 8981
SHOTS = os.environ.get("SHOTS")
SAMPLES = Path(__file__).resolve().parents[1] / "answerlantern" / "sample_data"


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
    env = dict(os.environ, GENBA_AI_HOME=str(home), LLAMA_SERVER=os.environ.get("LLAMA_SERVER", ""), PYTHONIOENCODING="utf-8", FAKE_REPLIES=str(Path(__file__).with_name("fake_replies.py")))
    proc = subprocess.Popen([sys.executable, "-m", "answerlantern", "--no-browser", "--port", str(port)], env=env)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(450):
        try:
            opener.open(f"http://127.0.0.1:{port}/", timeout=1)
            break
        except OSError:
            time.sleep(0.2)
    yield f"http://127.0.0.1:{port}/"
    proc.terminate()
    proc.wait(60)


@pytest.fixture
def page(browser, request):
    width, height = getattr(request, "param", (1280, 800))
    context = browser.new_context(viewport={"width": width, "height": height}, locale="en-GB", accept_downloads=True)
    p = context.new_page()
    p.set_default_timeout(30000)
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
    assert not re.search(r"\b(?:home|form|columns|group|stale|wants|source|state|sample|found|kind|kindof|project|check|papers|pc|review|view|remark|plan|clause|product|hand|need|why|things|legal|setup|models|savings|audit|settings|feature|error|reason|common|nav|ask)\.(?!(?:docx|xlsx|csv|pdf|txt)\b)[a-z_]{3,}\b", text), (name, text)
    assert "undefined" not in text and "NaN" not in text and "[object" not in text, name
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(SHOTS) / f"{name}.png"), full_page=True)


def button(page, name, exact=False):
    return page.get_by_role("button", name=name, exact=exact)


def go(page, name):
    page.locator(".nav a", has_text=name).first.click()
    page.locator(".top h1", has_text=name).wait_for()


def save(page, name, tmp_path, exact=False):
    with page.expect_download() as d:
        button(page, name, exact).click()
    path = tmp_path / d.value.suggested_filename
    d.value.save_as(path)
    return path


SETUP = ("See the suggested model", "Use this model", "Open the app")


def begin(page, server):
    """The first start with the stand-in model."""
    page.goto(server)
    for name in SETUP:
        button(page, re.compile(rf"^{name}")).first.click(timeout=60000)
    page.locator("nav.nav").wait_for()


@pytest.mark.parametrize("page", [(1280, 800), (390, 844)], indirect=True, ids=["pc", "phone"])
def test_whole_tour(page, server, tmp_path):
    size = "pc" if page.viewport_size["width"] > 500 else "phone"
    begin(page, server)

    # all questionnaires; a new one is opened, and its columns are corrected
    page.get_by_role("heading", name="To be answered").wait_for()
    assert "7 of 30 answered" in page.inner_text("body") and "fictional data" in page.inner_text("body")
    shot(page, f"{size}-01-forms")
    book = tmp_path / "Tindlewood questionnaire.csv"
    book.write_text("No.,Question,Answer,Comment\n1,Are your backups made daily?,,\n2,Do you use DMARC for your email?,,\n", encoding="utf-8")
    page.locator("input[type=file]").first.set_input_files(str(book))
    page.get_by_text("2 questions found").wait_for()
    page.get_by_text("answered before").wait_for()
    page.get_by_role("link", name="Wrong questions or answer cells?").click()
    page.get_by_text("answer in R2C3, comment in R2C4").wait_for()
    shot(page, f"{size}-02-columns")
    button(page, "Read again with these columns").click()
    page.get_by_text(re.compile("2 questions")).first.wait_for()

    # the questions of the sample: the three numbers, and what a passage that was found promises
    page.get_by_label("Questionnaire", exact=True).select_option("2")
    page.get_by_text("Fennick & Pask: 30 questions").wait_for()
    numbers = page.locator(".tile b").all_inner_texts()
    assert sum(map(int, numbers[:3])) == 23 and numbers[3] == "7 / 30"
    shot(page, f"{size}-03-questions")
    page.locator(".tile.ready").click()
    assert page.locator(".line input").count() == 0          # each answer is decided on its own page
    page.get_by_role("link", name=re.compile("Who is responsible for information security")).click()
    page.get_by_role("heading", name="Read these too: they may name an exception").wait_for()
    assert page.locator(".others .proof").count() == 3 and page.locator(".others .proof").first.is_visible()
    assert page.locator(".decide [aria-pressed=true]").count() == 0 and page.locator(".cols select").input_value() == ""          # nothing is proposed ...
    green = page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--ok').trim()")
    rgb = "rgb(" + ", ".join(str(int(green[k:k + 2], 16)) for k in (1, 3, 5)) + ")"
    used = "[...document.querySelectorAll('.cols > .stack:first-child *, .cols > .stack:last-child > section:first-child *')].flatMap((e) => { const c = getComputedStyle(e); return [c.color, c.backgroundColor, c.borderTopColor, c.borderLeftColor]; })"
    assert rgb not in page.evaluate(used)          # ... and nothing is green before a person has decided
    shot(page, f"{size}-04-found")
    page.locator(".decide button.yes").click()
    page.locator(".decide button.yes[aria-pressed=true]").wait_for()
    assert rgb in page.evaluate(used)
    page.get_by_role("link", name="Back to the list").click()
    page.get_by_text("8 / 30").wait_for()

    # one question: what was found, the AI, the decision, what was said before
    page.locator("[data-f=all]").click()
    page.get_by_role("link", name=re.compile("minimum length of passwords")).click()
    page.get_by_role("heading", name="What your documents say").wait_for()
    until(page, "scrollY === 0")             # a page opens at its top ...
    page.go_back()
    page.locator(".lineto").first.wait_for()
    until(page, "scrollY > 100")             # ... and the way back leads to where one was
    page.go_forward()
    page.get_by_role("heading", name="Answered before").wait_for()
    body = page.inner_text("body")
    assert "only 3 of 4; not: SA-LT-05" in body and "Passwords must have at least 12 characters." in body and "At least 10 characters." in body and "has changed" in body
    button(page, "Let the AI read again").click()
    page.get_by_text("The AI thinks that the passages answer only a part of it.").wait_for(timeout=60000)
    page.locator(".cols textarea").first.fill("At least 12 characters. One laptop is still set to 8.")
    page.locator(".decide button.partly").click()
    page.locator(".decide button.partly[aria-pressed=true]").wait_for()
    until(page, "document.querySelector('.cols select').value === 'Partially'")          # the customer's own word for it
    page.get_by_label("Who", exact=True).fill("Liam Doyle")
    page.get_by_label("Notes for yourselves", exact=True).fill("Set the laptop to 12 characters")
    page.get_by_label("Notes for yourselves", exact=True).press("Tab")
    page.get_by_text("Saved").first.wait_for()
    assert button(page, re.compile("AI")).count() == 1          # the AI reads, and it writes nothing for a customer
    shot(page, f"{size}-04-question")
    page.get_by_role("link", name="Information Security Policy.docx").first.click()
    page.get_by_text("4.1 Passwords must have at least 12 characters.").wait_for()
    shot(page, f"{size}-05-paper")

    # documents: a new one closes a gap
    page.goto(server + "#question/2-20")
    page.get_by_text("No answer was recognised in the documents").wait_for()
    go(page, "Our documents")
    page.locator("input[type=file]").first.set_input_files([{"name": "Website monitoring.md", "mimeType": "text/markdown", "buffer": b"# Website monitoring\nVersion: 1.0\nEffective from: 1 June 2026\n\n1.1 Our website is monitored for changes around the clock by Fenwater IT Services.\n"},
                                                            {"name": "broken.docx", "mimeType": "application/octet-stream", "buffer": b"no"}])
    page.get_by_text("broken.docx: ").wait_for()
    page.get_by_role("link", name="Website monitoring.md").wait_for()
    assert "SA-LT-05" in page.inner_text("body")
    assert save(page, "Get the files for other PCs", tmp_path).name == "pc_check.zip"
    shot(page, f"{size}-06-papers")
    page.goto(server + "#question/2-20")
    page.get_by_text("Our website is monitored for changes around the clock").first.wait_for()

    # the last look
    go(page, "Final look")
    page.get_by_text("The rule says 12 characters, but PCs are set to 8 (SA-LT-05).").wait_for()
    assert "The answer names version 2.0 of “Information Security Policy”, but the document is version 3.0." in page.inner_text("body")
    page.locator(".views a", has_text="Consistent").click()
    button(page, "I went through the remarks").click()
    shot(page, f"{size}-07-review")

    # the plan
    go(page, "Plan")
    page.get_by_text("That is in time.").wait_for()
    page.get_by_label("Hours per week").fill("0.5")
    page.get_by_label("Hours per week").press("Tab")
    page.locator(".note.bad").wait_for()
    page.locator("details.task").first.locator("summary").click()
    shot(page, f"{size}-08-plan")
    plan, clauses = save(page, "Plan (Word)", tmp_path), save(page, "Drafts for what is missing (Word)", tmp_path)
    from ai_core.files import read_file
    assert "Second factor on every service" in read_file(plan.name, plan.read_bytes()) and "second factor for all users" in read_file(clauses.name, clauses.read_bytes())
    button(page, "Let the AI write a note for the management").click()
    page.locator("article.a .note.ok, article.a .note.bad").first.wait_for(timeout=60000)

    # the customer's file, filled in
    go(page, "Send back")
    page.get_by_text("21 of 30 questions are still open").wait_for()
    with page.expect_download() as d:
        button(page, "Download", exact=True).first.click()
    sheet = tmp_path / "filled.xlsx"
    d.value.save_as(sheet)
    import openpyxl
    new = openpyxl.load_workbook(sheet)
    assert d.value.suggested_filename == "Fennick & Pask supplier questionnaire 2026 - answered.xlsx"
    assert new["Technology"]["D7"].value == "Partially" and new["Technology"]["E7"].value.startswith("At least 12 characters. One laptop") and new["Technology"]["B7"].value == "What is the minimum length of passwords?"
    with page.expect_download() as d:
        button(page, "Download", exact=True).nth(1).click()
    assert d.value.suggested_filename.endswith("overview.xlsx")
    button(page, "Mark as sent").click()
    page.get_by_text("sent back").first.wait_for()
    shot(page, f"{size}-09-send")

    # a company of one's own, and removing it again
    button(page, "New company").click()
    page.locator("dialog input[type=text]").fill("Hollowbrook")
    button(page, "Save", exact=True).click()
    page.get_by_text("No documents yet.").wait_for()
    go(page, "Questionnaires")
    page.get_by_text("There are no documents yet").wait_for()
    shot(page, f"{size}-10-new")
    button(page, "Edit company").click()
    page.locator("dialog").get_by_role("button", name="Delete").click()
    page.locator("dialog").get_by_role("button", name="Delete").click()
    go(page, "Questionnaires")
    page.locator(".formcard", has_text="Fennick & Pask").wait_for()

    for name, wait in (("Savings", "Answering a question"), ("Usage log", "Reading evidence"), ("Models", "Qwen"), ("Settings", "Republished courtesy")):
        go(page, name)
        page.get_by_text(wait).first.wait_for()
        shot(page, f"{size}-11-{name}")
    button(page, re.compile("^(Restore|Put) the sample")).click()
    go(page, "Questionnaires")
    page.get_by_text("7 of 30 answered").wait_for()


@pytest.mark.parametrize("lang, words", [("ja", {"nav": ("質問票", "質問", "自社の資料", "最後の確認", "改善計画", "返送"), "read": "AIに読み直してもらう", "found": "AIの見立て"}),
                                         ("zh", {"nav": ("问卷", "问题", "公司资料", "最后检查", "改善计划", "回传"), "read": "让AI重新阅读", "found": "AI认为"})])
def test_japanese_and_chinese(page, server, lang, words):
    """The other two languages: every page once, and the main thing done once."""
    begin(page, server)
    page.get_by_label(re.compile("Language")).first.select_option(lang)
    page.locator(".top h1", has_text=words["nav"][0]).wait_for()
    for w in words["nav"]:
        go(page, w)
        page.wait_for_timeout(400)
        shot(page, f"{lang}-{w}")
        assert not re.search(r"\b(?:Passage found|Needs a look|What your documents say|Save)\b", page.inner_text("main")), w
    page.goto(server + "#question/2-10")
    page.locator(".verdict").wait_for()
    button(page, words["read"]).click()
    page.get_by_text(words["found"]).first.wait_for(timeout=60000)
    page.locator(".decide button.partly").click()
    page.locator(".decide button.partly[aria-pressed=true]").wait_for()
    shot(page, f"{lang}-question")
    assert page.request.get(server + "api/forms/2/items/10").json()["answer"]["choice"] == "Partially"          # the customer's file stays in the customer's language


def test_reading_all_open_questions(page, server):
    begin(page, server)
    page.goto(server + "#questions/2")
    button(page, "Let the AI read again").click()
    page.get_by_text("The AI has finished.").wait_for(timeout=90000)
    page.reload()
    page.get_by_text("read by the AI").first.wait_for(state="attached")


def test_without_ai(page, server):
    page.goto(server)
    button(page, "Start without AI").click(timeout=60000)
    page.locator(".top", has_text=re.compile("Model: (?:Without|No) AI")).wait_for()
    page.goto(server + "#question/2-21")
    button(page, "Let the AI read again").click()
    page.locator(".note.warn", has_text="only what the rules found").first.wait_for()
    go(page, "Plan")
    button(page, "Let the AI write a note for the management").click()
    page.locator("article.a .note.warn").wait_for()
    shot(page, "noai-plan")


def test_the_plan_leaves_the_fields_alone_while_it_is_worked_out_again(page, server):
    start_without_ai(page, server)
    page.goto(server + "#plan")
    target, hours = page.locator(".page input[type=date]"), page.locator(".page input[type=number]")
    target.wait_for()
    type_date(page, target, 2027, 4, 30)
    assert target.input_value() == "2027-04-30" and page.evaluate("puts.length") == 0          # not every digit is a date of its own
    hours.click()          # the date is saved now, and meanwhile the hours are typed
    page.keyboard.press("Control+A")
    page.keyboard.type("12.5", delay=250)
    assert hours.input_value() == "12.5" and page.evaluate("puts.length") == 1
    page.keyboard.press("Tab")
    page.wait_for_timeout(1500)
    page.reload()
    target.wait_for()
    assert (target.input_value(), hours.input_value()) == ("2027-04-30", "12.5")


SLOW = """{ const real = window.fetch; window.delay = 0;          // a PC on which every save takes a moment
  window.fetch = async (url, o) => { if (o?.method && o.method !== "GET") await new Promise((r) => setTimeout(r, window.delay)); return real(url, o); }; }"""


def instead(page, field, text, delay=120):
    """Clicks into the field and writes something else, as a person does."""
    field.click()
    page.keyboard.press("Control+A")
    page.keyboard.type(text, delay=delay)


def by_keyboard(page, field, kind, keys):
    """Types a date or a time, and says what the same keys give in a field that nobody saves: which part comes first depends on the language of the browser."""
    page.evaluate("([kind, value]) => { const x = document.createElement('input'); x.type = kind; x.id = 'probe'; x.value = value; document.body.append(x); x.focus(); }", [kind, field.input_value()])
    page.keyboard.type(keys)
    want = page.evaluate("() => { const v = probe.value; probe.remove(); return v; }")
    field.focus()
    page.keyboard.type(keys, delay=90)
    return want


def test_what_is_being_typed_is_never_lost(page, server):
    """The plan is counted anew while the next field is being filled in, and a date can be typed digit by digit."""
    page.add_init_script(SLOW)
    page.goto(server)
    button(page, "Start without AI").click(timeout=60000)
    page.locator("nav.nav").wait_for()
    page.goto(server + "#questions/2")
    page.locator(".lineto").first.wait_for()
    go(page, "Plan")
    target, hours = page.locator(".page input[type=date]"), page.locator(".page input[type=number]")
    target.wait_for()
    project = lambda: page.request.get(server + "api/forms/2/plan").json()          # noqa: E731
    page.evaluate("delay = 600")
    target.fill("2027-06-30")
    instead(page, hours, "12.5", 250)
    assert hours.input_value() == "12.5" and hours.evaluate("(x) => x === document.activeElement")
    target.focus()          # leaves the field: saved
    page.wait_for_timeout(1500)
    assert (project()["target"], project()["per_week"]) == ("2027-06-30", 12.5)
    hours.focus()
    for delay, keys in ((0, "03122028"), (300, "04112029")):          # a quick PC makes no difference
        page.evaluate(f"delay = {delay}")
        want = by_keyboard(page, target, "date", keys)
        hours.focus()
        page.wait_for_timeout(3000 if delay else 1000)
        assert target.input_value() == want == project()["target"]

    page.goto(server + "#question/2-21")
    owner, due = page.locator(".three input").nth(0), page.locator(".three input").nth(1)
    due.wait_for()
    page.evaluate("delay = 0")
    want = by_keyboard(page, due, "date", "03122028")
    page.evaluate("delay = 600")
    owner.click()
    page.keyboard.type("Liam")
    page.keyboard.press("Enter")          # saves, and one goes on typing
    page.keyboard.type(" Doyle", delay=150)
    due.focus()
    page.wait_for_timeout(1800)
    assert (due.input_value(), owner.input_value()) == (want, "Liam Doyle")
    stored = page.request.get(server + "api/forms/2/items/21").json()["answer"]
    assert (stored["due"], stored["owner"]) == (want, "Liam Doyle")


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
