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
from helpers import SLOW_SAVES, start_without_ai, type_date

sync = pytest.importorskip("playwright.sync_api")

PORT = 8931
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
        model("qwen3.5-2b"), model("qwen3.5-4b")
    env = dict(os.environ, FAKE_REPLIES=str(Path(__file__).with_name("fake_replies.py")), GENBA_AI_HOME=str(home), LLAMA_SERVER=os.environ.get("LLAMA_SERVER", ""), PYTHONIOENCODING="utf-8")
    proc = subprocess.Popen([sys.executable, "-m", "insightdesk", "--no-browser", "--port", str(port)], env=env)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(600):         # a busy PC takes its time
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
    p.set_default_timeout(30000)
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
    assert not re.search(r"\b(?:ask|plan|note|result|chart|data|clean|report|fact|metric|grain|op|explain|target|fiscal|sample|setup|models|savings|audit|settings|feature|error|why|reason|common|nav)\.[a-z_]+\b", text), (name, text)
    assert "undefined" not in text and "NaN" not in text and not re.search(r"\{\w+\}", text), name
    english = page.evaluate("document.documentElement.lang") == "en"
    odd = [x for x in re.findall(r".*[\u3000-\u30ff\u3400-\u9fff\uff01-\uff5e].*", text) if not re.search("日本語|中文", x)]
    assert not (english and odd), (name, odd[:3])
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(SHOTS) / f"{name}.png"), full_page=True)


def button(page, name, exact=False):
    return page.get_by_role("button", name=name, exact=exact)


def ask(page, text):
    page.locator(".composer textarea").fill(text)
    page.keyboard.press("Enter")


@pytest.mark.parametrize("page", [(1280, 800), (390, 844)], indirect=True, ids=["pc", "phone"])
def test_whole_tour(page, server):
    size = "pc" if page.viewport_size["width"] > 500 else "phone"
    page.add_init_script(SLOW_SAVES)
    page.goto(server)
    button(page, "See the suggested model").click(timeout=60000)
    button(page, "Use this model").first.click(timeout=60000)
    button(page, "Open the app").click(timeout=60000)

    # a question: conditions first, then the result, calculated twice
    page.get_by_text("Ask what you want to know in plain words").wait_for()
    shot(page, f"{size}-01-ask")
    button(page, "Sales by branch last month, compared with last year").click()
    page.get_by_text("Compared with the same period last year").wait_for()
    assert "calculates total net amount by branch" in page.locator(".explain").inner_text()
    shot(page, f"{size}-02-conditions")
    button(page, "Calculate", True).click()
    page.get_by_text("all 6 figures agree").wait_for()
    assert page.locator("tbody tr").count() == 3 and page.locator(".barrow").count() == 3 and re.search(r"£\d{2,3},\d{3}", page.locator("tbody").inner_text())
    shot(page, f"{size}-03-result")
    button(page, "This helped").click()
    page.get_by_text("Recorded as 10 minutes saved").wait_for()
    with page.expect_download() as file:
        button(page, "Export to Excel").click()
    assert file.value.suggested_filename == "Sales by branch last month, compared wit.xlsx"
    button(page, "Save", True).click()
    page.get_by_role("dialog").get_by_role("button", name="Save").click()
    page.get_by_text("Saved. It is also added").wait_for()

    # the SQL can be read and changed, but it cannot write
    page.get_by_text("See and change the SQL").click()
    sql = page.get_by_label("SQL", exact=True)
    assert 'GROUP BY' in sql.input_value()
    sql.fill('SELECT "Branch", COUNT(*) AS "n" FROM "Sales orders" GROUP BY 1')
    button(page, "Run this SQL").click()
    page.get_by_text("This is the result of changed SQL").wait_for()
    shot(page, f"{size}-04-sql")
    sql.fill('DELETE FROM "Sales orders"')
    button(page, "Run this SQL").click()
    page.get_by_text("Only SQL that reads data").wait_for()

    # the conditions are changed by hand
    button(page, "Change the conditions").click()
    page.get_by_label("Figure", exact=True).select_option("own:gross_margin")
    page.get_by_label("Compare with", exact=True).select_option("")
    button(page, "Add a condition").click()
    page.get_by_role("dialog").get_by_label("Ashcombe").check()
    page.get_by_role("dialog").get_by_role("button", name="Add a condition").click()
    assert "Branch is “Ashcombe”" in page.locator(".explain").inner_text()
    button(page, "Add a condition").click()
    page.get_by_role("dialog").get_by_label("Only rows where").first.select_option("Net amount")
    page.get_by_role("dialog").get_by_label("Only rows where").nth(1).select_option("gt")
    page.get_by_role("dialog").locator("[name=value]").fill("500")
    page.get_by_role("dialog").get_by_role("button", name="Add a condition").click()
    assert "Net amount more than £500" in page.locator(".explain").inner_text()
    button(page, "Calculate", True).click()
    page.locator(".said").wait_for()
    assert page.locator("tbody tr").count() == 1
    button(page, "Clear the screen").click()

    # a line over time; the month that is not over is named
    ask(page, "How have sales in Dunmere developed over the last 12 months?")
    button(page, "Calculate", True).click()
    page.locator(".lineplot").hover()
    page.locator(".tip b").first.wait_for()
    shot(page, f"{size}-05-line")
    ask(page, "Sales by branch this month compared with the month before")
    button(page, "Calculate", True).click()
    if page.get_by_role("button", name="Compare the same days").count():        # not on the last day of a month
        button(page, "Compare the same days").click()
    button(page, "Clear the screen").click()
    ask(page, "Our three best months")          # a ranking of months, not a line
    button(page, "Calculate", True).click()
    page.get_by_text("The largest is").wait_for()
    assert page.locator(".barrow").count() == 3 and not page.locator(".lineplot").count()

    # a word that no rule knows: the model says what it means, the person confirms, and it is remembered
    button(page, "Clear the screen").click()
    page.get_by_label("Data", exact=True).select_option(label="Overheads")
    ask(page, "courier bills by month")
    page.get_by_text("was read as the condition “Expense type is Delivery” (AI)").wait_for()
    shot(page, f"{size}-06-meaning")
    button(page, "Calculate", True).click()
    page.get_by_text("figures agree").wait_for()
    ask(page, "courier bills by branch")
    page.get_by_text("(confirmed before)").wait_for()
    button(page, "Clear the screen").click()
    ask(page, "Which products are low in stock?")
    page.get_by_text("This data has nothing about “stock”").wait_for()
    shot(page, f"{size}-07-not-in-data")

    # an untidy file
    page.goto(server + "#data")
    button(page, "Try with a practice file").click()
    page.get_by_text("off by £100.00").first.wait_for()
    shot(page, f"{size}-08-clean")
    button(page, "Do not do this").first.click()
    page.get_by_text("After (16 rows)").wait_for()
    button(page, "Do it after all").click()
    page.get_by_text("After (12 rows)").wait_for()
    button(page, "Store as new data").click()
    page.get_by_text("Stored (12 rows)").wait_for()
    button(page, "Add a calculation").click()
    page.get_by_label("Name of the calculation").fill("Price per unit")
    page.get_by_role("dialog").get_by_label("A", exact=True).last.select_option("sum:Net amount")
    page.get_by_role("dialog").get_by_label("B", exact=True).last.select_option("sum:Qty")
    page.get_by_role("dialog").get_by_role("button", name="Save").click()
    page.get_by_text("Price per unit").first.wait_for()
    shot(page, f"{size}-09-table")
    page.get_by_label("Currency").select_option("EUR")
    page.goto(server + "#data")
    page.get_by_role("link", name="Sales orders").wait_for()
    shot(page, f"{size}-10-data")
    page.get_by_role("link", name="Overheads").click()
    page.get_by_text("“courier”").wait_for()
    button(page, "Forget").click()
    page.get_by_text("None yet. When a question contains an unknown word").wait_for()

    # the monthly report
    page.goto(server + "#monthly")
    button(page, "Make the report for").click()
    page.get_by_text("Drafted by").wait_for(timeout=30000)
    assert "Marrowby Hotels" in page.locator(".sheet").inner_text()
    for text in ("Rows that are exact copies of others: 3", "To confirm: guesses about the reasons", "Figures", "By branch"):
        page.get_by_text(text).first.wait_for()
    shot(page, f"{size}-11-report")
    button(page, "Edit the text").click()
    page.get_by_role("dialog").locator("textarea").fill("The largest change is that a big customer in Dunmere has left.\n\nNext month we will make 30 more visits.")
    page.get_by_role("dialog").get_by_role("button", name="Save").click()
    page.get_by_text("Figures that are not in the facts: 30").wait_for()
    page.evaluate("delay = 600")          # confirmed right away, while the reason is still being removed
    button(page, "Remove", True).click()
    button(page, "I have checked this").click()
    page.get_by_text("Recorded as 60 minutes saved").wait_for()
    page.evaluate("delay = 0")
    shot(page, f"{size}-12-confirmed")
    page.emulate_media(media="print")
    assert not page.locator(".side").is_visible() and page.locator(".sheet").is_visible()
    page.emulate_media(media="screen")
    page.goto(server + "#monthly")
    page.get_by_text("Checked", exact=True).wait_for()
    shot(page, f"{size}-13-reports")

    page.goto(server + "#ask")
    page.get_by_text("Saved questions").wait_for()
    button(page, "Clear the screen").click()
    button(page, "Run", True).click()
    page.get_by_text("figures agree").wait_for()
    for name, text in (("savings", "Savings this month"), ("audit", "Check code"), ("models", "Models"), ("settings", "Start of the financial year")):
        page.goto(server + "#" + name)
        page.get_by_text(text).first.wait_for()
        page.wait_for_timeout(300)
        shot(page, f"{size}-14-{name}")

    # the other two languages, same screens
    for code in ("ja", "zh"):
        page.get_by_label(re.compile("Language|表示する言語|显示语言")).first.select_option(code)
        for name in ("ask", "monthly", "monthly/1", "data", "data/1", "savings", "audit", "settings"):
            page.goto(server + "#" + name)
            page.wait_for_timeout(500)
            shot(page, f"{size}-{code}-{name.replace('/', '-')}")


@pytest.mark.parametrize("server", [False], indirect=True)
def test_without_ai(page, server):
    page.goto(server)
    button(page, "Start without AI").click(timeout=60000)
    button(page, "Which customer fell the most last month?").click()
    page.get_by_text("read by fixed rules only (no AI)").wait_for()
    button(page, "Calculate", True).click()
    page.get_by_text("“Marrowby Hotels” fell the most").wait_for()
    shot(page, "pc-20-no-ai")
    page.goto(server + "#monthly")
    button(page, "Make the report for").click()
    page.get_by_text("made from the calculated facts, without AI").wait_for()
    shot(page, "pc-21-report-no-ai")
    page.goto(server + "#settings")
    button(page, "Remove the sample").click()
    page.goto(server + "#data")
    page.get_by_text("There is no data yet").wait_for()
    shot(page, "pc-22-empty")
    page.goto(server + "#ask")
    ask(page, "sales last month")
    page.get_by_text("There is no data. Please add some").wait_for()
    page.goto(server + "#settings")
    button(page, "Clear everything and start over").click()
    page.get_by_role("dialog").get_by_role("button", name="Clear everything").click()
    page.goto(server + "#data")
    page.get_by_role("link", name="Sales orders").wait_for()


@pytest.mark.parametrize("server", [False], indirect=True)
@pytest.mark.parametrize("code, start, example, run, agree, report", [("ja", "AIなしで始める", "先月の売上を、支店ごとに前年と比べて", "この内容で集計する", "6個の数字がすべて一致しました", "の月報を作る"),
                                                                      ("zh", None, None, None, None, None)])
def test_the_main_thing_in_japanese_and_chinese(page, server, code, start, example, run, agree, report):
    """The same English sample: a question, its result and the monthly report on a Japanese and on a Chinese screen."""
    import json
    here = Path(__file__).resolve().parents[1]
    texts = {k: v for f in (here.parents[1] / "packages/ai-core/ai_core/locales", here / "insightdesk/locales") for k, v in json.loads((f / f"{code}.json").read_text("utf-8")).items()}
    page.goto(server)
    page.locator("#root select").first.select_option(code)
    button(page, start or texts["setup.without_ai"]).first.click(timeout=60000)
    button(page, example or texts["ask.example_1"]).click()
    button(page, run or texts["plan.run"]).click()
    page.get_by_text(agree or texts["result.check_ok"].replace("{groups}", "6").split("{")[0]).wait_for()
    assert page.locator("tbody tr").count() == 3 and "£" in page.locator("tbody").inner_text()
    shot(page, f"pc-30-{code}-result")
    page.goto(server + "#monthly")
    button(page, report or texts["report.make"].split("}")[1]).click()
    page.locator(".kpis").wait_for()
    assert "Marrowby Hotels" in page.locator(".sheet").inner_text()
    shot(page, f"pc-31-{code}-report")


def test_the_period_can_be_typed(page, server):
    start_without_ai(page, server)
    page.goto(server + "#ask")
    page.locator(".composer textarea").fill("What are the sales this year?")
    page.keyboard.press("Enter")
    start = page.locator(".conditions input[type=date]").first
    start.wait_for(timeout=60000)
    year = int(start.input_value()[:4])
    type_date(page, start, year, 4, 15)
    assert start.input_value() == f"{year}-04-15"
    page.keyboard.press("Enter")
    page.locator(".explain", has_text="15 Apr").wait_for()          # the words above follow, once
    assert start.input_value() == f"{year}-04-15"


SLOW = """{ const real = window.fetch; window.delay = 0;          // a PC on which every save takes a moment
  window.fetch = async (url, o) => { if (o?.method && o.method !== "GET") await new Promise((r) => setTimeout(r, window.delay)); return real(url, o); }; }"""


def instead(page, field, text, delay=120):
    """Clicks into the field and writes something else, as a person does."""
    field.click()
    page.keyboard.press("Control+A")
    page.keyboard.type(text, delay=delay)


@pytest.mark.parametrize("server", [False], indirect=True)
def test_what_is_being_typed_is_never_lost(page, server):
    """The name of a table stays while the file is tidied up in another way."""
    page.add_init_script(SLOW)
    page.goto(server)
    button(page, "Start without AI").click(timeout=60000)
    page.locator("nav.nav").wait_for()
    page.goto(server + "#data")
    page.locator(".two section").nth(1).get_by_role("button").click()
    name, fixes = page.locator("label.field input[type=text]"), page.locator("ul.fixes button")
    name.fill("a name of my own")
    fixes.first.click()
    page.locator("ul.fixes s").first.wait_for()
    assert name.input_value() == "a name of my own"
    page.evaluate("delay = 600")
    page.locator("ul.fixes li.muted button").first.click()
    instead(page, name, "a name typed meanwhile", 130)
    page.locator("ul.fixes s").wait_for(state="detached")
    assert name.input_value() == "a name typed meanwhile" and name.evaluate("(x) => x === document.activeElement")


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
