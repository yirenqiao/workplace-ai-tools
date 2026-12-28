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
from ai_core import catalog  # noqa: E402

PORT = 8791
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
    env = dict(os.environ, GENBA_AI_HOME=str(home), LLAMA_SERVER=os.environ.get("LLAMA_SERVER", ""), PYTHONIOENCODING="utf-8")
    proc = subprocess.Popen([sys.executable, "-m", "localmind", "--no-browser", "--port", str(port)], env=env)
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
    p.on("console", lambda m: p.problems.append(m.text) if m.type in ("error", "warning")
         and "status of 400" not in m.text else None)     # a refused file is a 400 and is shown to the user
    p.on("request", lambda r: p.problems.append("outside: " + r.url) if "//127.0.0.1" not in r.url and not r.url.startswith(("data:", "blob:")) else None)
    yield p
    assert not p.problems
    context.close()


def shot(page, name):
    # nothing may stick out sideways and no key may be visible instead of a text
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
    text = page.inner_text("body")
    assert not re.search(r"\b(?:ask|docs|night|setup|models|hw|health|savings|audit|settings|error|why|reason|common|nav)\.[a-z_]+\b", text), (name, text)
    assert "undefined" not in text and "NaN" not in text and not re.search(r"\{\w+\}", text), name
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(SHOTS) / f"{name}.png"), full_page=True)


def button(page, name):
    return page.get_by_role("button", name=name)


def setup(page, server):
    page.goto(server)
    button(page, "See the suggested model").click(timeout=60000)
    button(page, "Use this model").first.click(timeout=60000)
    page.get_by_role("button", name="Open the app", exact=True).click(timeout=60000)
    page.locator("nav.nav").wait_for()


@pytest.mark.parametrize("page", [(1280, 800), (390, 844)], indirect=True, ids=["pc", "phone"])
def test_whole_tour(page, server):
    size = "pc" if page.viewport_size["width"] > 500 else "phone"
    page.goto(server)
    button(page, "See the suggested model").wait_for(timeout=60000)
    shot(page, f"{size}-01-check")
    button(page, "See the suggested model").click()
    button(page, "Use this model").first.wait_for(timeout=60000)
    shot(page, f"{size}-02-recommend")
    button(page, "Use this model").first.click()
    page.get_by_role("button", name="Open the app", exact=True).wait_for(timeout=60000)
    shot(page, f"{size}-03-ready")
    page.get_by_role("button", name="Open the app", exact=True).click()

    # question -> answer with source -> useful
    button(page, "How much can I spend on a hotel in London?").click()
    button(page, "This helped").click(timeout=20000)
    page.get_by_text("Recorded as 5 minutes saved").wait_for()
    assert "£155" in page.inner_text(".a .body")
    page.locator("button.cite").first.click()
    assert "up to £110 a night" in page.inner_text(".source.on")
    page.get_by_text("Why", exact=True).click()
    page.get_by_text("The settings keep everything in-house.").wait_for()
    shot(page, f"{size}-04-answer")
    page.locator("textarea").fill("What is on the canteen menu?")
    page.keyboard.press("Enter")
    page.get_by_text("Your documents do not contain the answer").wait_for()
    shot(page, f"{size}-05-not-found")
    page.get_by_label("Answer from my documents").uncheck()
    page.locator("textarea").fill("Write a thank-you email")
    page.keyboard.press("Enter")
    page.get_by_text("This answer does not use your documents").wait_for()

    # documents
    page.goto(server + "#docs")
    page.locator("input[type=file]").set_input_files([
        {"name": "Parking.txt", "mimeType": "text/plain", "buffer": "A parking space costs £5 a day.".encode()},
        {"name": "Broken.pdf", "mimeType": "application/pdf", "buffer": b"broken"}])
    page.get_by_text("1 added").wait_for()
    page.get_by_label("Sensitivity: Parking.txt").select_option("confidential")
    page.get_by_text("Saved").wait_for()
    button(page, "Parking.txt").click()
    page.get_by_role("dialog").get_by_text("A parking space costs £5 a day.").wait_for()
    button(page, "Close").click()
    row = page.get_by_role("row").filter(has_text="Parking.txt")
    row.get_by_role("button", name="Delete").click()
    page.get_by_role("dialog").get_by_role("button", name="Delete").click()
    row.wait_for(state="detached")
    shot(page, f"{size}-06-docs")

    # night analysis -> report -> confirm
    page.goto(server + "#night")
    button(page, "Analyse now").wait_for()
    page.get_by_label("Analyse every day at a fixed time").check()
    page.get_by_text("Runs every day at 22:00").wait_for()
    shot(page, f"{size}-07-night")
    button(page, "Analyse now").click()
    button(page, "I have checked this").click(timeout=40000)
    page.get_by_text("Recorded as 60 minutes saved").wait_for()
    assert "Off by 1,800" in page.inner_text("body") and "Both quotes verified" in page.inner_text("body")
    shot(page, f"{size}-08-report")
    page.get_by_text("Back to the list").click()
    page.get_by_text("Reports").wait_for()

    for name, text in (("models", "Models"), ("savings", "Savings this month"), ("audit", "Check code"), ("settings", "How to use AI")):
        page.goto(server + "#" + name)
        page.get_by_text(text).first.wait_for()
        page.wait_for_timeout(500)
        shot(page, f"{size}-09-{name}")
    page.goto(server + "#savings")
    assert "65 min ÷ 60" in page.inner_text(".page") or page.get_by_text("65 min ÷ 60").wait_for() is None

    # the other two languages: the same screens, and one question in each about the English documents
    words = {"ja": ("役に立った", "会話を消す", "ロンドンに出張するとき、ホテルは1泊いくらまでですか？", "今すぐ分析する"), "zh": ("有帮助", "清除对话", "去伦敦出差，酒店一晚最多多少钱？", "现在分析")}
    for code, (helped, clear, question, analyse) in words.items():
        page.get_by_label(re.compile("表示する言語|显示语言|Language")).first.select_option(code)
        page.goto(server + "#ask")
        button(page, helped).first.wait_for()          # answers from before the switch follow the language too
        button(page, clear).click()
        button(page, question).click()
        button(page, helped).wait_for(timeout=20000)
        assert "£155" in page.locator(".source").first.text_content()
        for name in ("ask", "docs", "night", "models", "savings", "audit", "settings"):
            page.goto(server + "#" + name)
            if name == "night":
                button(page, analyse).wait_for()
            page.wait_for_timeout(500)
            shot(page, f"{size}-{code}-{name}")


def test_settings_and_external_api(page, server, api):
    """Splitting by sensitivity: confirm before sending, confidential stays inside, a dead API falls back."""
    setup(page, server)
    page.goto(server + "#settings")
    page.get_by_label("Split by sensitivity").check()
    page.get_by_label("Service").select_option("compatible")
    page.get_by_label("Address").fill(api.url + "/v1")
    page.get_by_label("API key").fill("test-key-12345")
    button(page, "Choose from the list").click()
    button(page, "Use this model").click()
    page.locator(".tag.warn", has_text="Split by sensitivity").wait_for()
    assert page.get_by_label("Model name").input_value() == "fake-1"
    shot(page, "pc-10-external")

    page.goto(server + "#ask")
    page.get_by_label("Answer from my documents").uncheck()
    page.locator("textarea").fill("One bank holiday?")
    page.keyboard.press("Enter")
    page.get_by_role("dialog").get_by_text("One bank holiday?").wait_for()
    shot(page, "pc-11-confirm")
    assert not [r for r in api.requests if r["raw"]]
    button(page, "Send this").click()
    page.get_by_text(api.reply).wait_for()
    page.get_by_text("External API").first.wait_for()
    sync.expect(page.get_by_role("button", name="Ask", exact=True)).to_be_enabled()       # a question during an answer is not sent

    page.locator("textarea").fill("Aisha Khan can be reached on 07700 900123. Write her a thank-you note")
    page.keyboard.press("Enter")
    page.get_by_text("This is a test answer").wait_for()
    sync.expect(page.get_by_role("button", name="Ask", exact=True)).to_be_enabled()
    assert "900123" not in api.sent

    # the conversation now contains a phone number, so nothing of it may go out any more
    page.locator("textarea").fill("Make it a little shorter")
    page.keyboard.press("Enter")
    page.get_by_text("This is a test answer").nth(1).wait_for()
    assert "900123" not in api.sent and "a little shorter" not in api.sent

    button(page, "Clear the conversation").click()
    page.get_by_label("Answer from my documents").uncheck()
    api.status = 401
    page.locator("textarea").fill("Two bank holidays?")
    page.keyboard.press("Enter")
    button(page, "Send this").click()
    page.get_by_text("The API key is wrong").wait_for()
    page.get_by_text("Two bank holidays?").nth(1).wait_for()
    assert page.locator(".route .tag").first.inner_text() == "Processed in-house"      # the local model answered, so the label says so
    shot(page, "pc-12-fallback")


@pytest.mark.parametrize("server", [False], indirect=True)
def test_without_ai(page, server):
    page.goto(server)
    button(page, "Start without AI").click(timeout=60000)
    button(page, "How much can I spend on a hotel in London?").click()
    page.get_by_text("Without AI, the passages closest to your question are shown as they are").wait_for()
    assert "£155" in page.inner_text(".source")
    shot(page, "pc-13-no-ai")
    page.goto(server + "#night")
    button(page, "Analyse now").wait_for()
    late = []       # the analysis ends exactly between two questions of the page: "running" first, finished at the next look

    def still_running(route):
        if route.request.method != "GET" or late:
            return route.continue_()
        answer = route.fetch()
        late.append(1)
        route.fulfill(response=answer, json={**answer.json(), "progress": {"state": "running", "report": 1, "phase": "rules", "step": 0, "total": 1}})
    page.route("**/api/night", still_running)
    button(page, "Analyse now").click()
    page.get_by_text("Made without AI: only totals and deadlines were checked").wait_for(timeout=20000)
    assert late
    assert "Off by 1,800" in page.inner_text("body")
    shot(page, "pc-14-report-no-ai")


def test_the_savings_page_is_clean_before_anything_is_recorded(page, server):
    start_without_ai(page, server)
    page.goto(server + "#savings")
    page.get_by_text("Nothing yet.").wait_for()
    assert page.evaluate("[...document.querySelectorAll('.page .stack')].flatMap((x) => [...x.childNodes]).filter((n) => n.nodeType === 3).map((n) => n.data)") == []


def test_a_new_answer_is_not_hidden_behind_the_input_box(page, server):
    start_without_ai(page, server, delay=0)
    page.goto(server + "#ask")
    box = page.locator(".composer textarea")
    for n, question in enumerate(("How much is a hotel in London?", "What is the deadline for travel expenses?", "What if I lose my laptop?"), 1):
        box.fill(question)
        page.keyboard.press("Enter")
        page.locator(".thread .a").nth(n - 1).locator(".source").first.wait_for()
        page.wait_for_timeout(500)
        top, composer, asked = page.evaluate("[...document.querySelectorAll('.thread .a')].at(-1).getBoundingClientRect().top"), page.locator(".composer").bounding_box()["y"], page.locator(".thread .q").last.bounding_box()["y"]
        assert asked > 60 and top + 100 < composer, (n, asked, top, composer)          # the question and the first lines of the answer can be read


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


@pytest.mark.parametrize("server", [False], indirect=True)
def test_what_is_being_typed_is_never_lost(page, server):
    """The pages that every app shares, and the time for the night: the answer to a save arrives while the next field is being filled in."""
    page.add_init_script(SLOW)
    page.goto(server)
    button(page, "Start without AI").click(timeout=60000)
    page.locator("nav.nav").wait_for()
    page.goto(server + "#settings")
    words = page.locator(".field textarea")
    words.wait_for()
    page.evaluate("delay = 600")
    words.fill("Project Seagull")          # not saved yet
    page.get_by_label("Split by sensitivity").check()
    page.get_by_label("Service").select_option("anthropic")
    instead(page, page.get_by_label("API key"), "test-key-0123456789", 60)
    page.get_by_role("group").locator("input[type=radio]:not(:checked)").click()
    instead(page, page.get_by_label("Model name"), "test-model", 120)
    page.wait_for_timeout(1500)
    assert [f.input_value() for f in (words, page.get_by_label("API key"), page.get_by_label("Model name"))] == ["Project Seagull", "test-key-0123456789", "test-model"]
    page.locator(".field button", has_text="Save").click()
    page.wait_for_timeout(1000)
    stored = page.request.get(server + "core/settings").json()
    assert (stored["extra_confidential"], stored["engine"], stored["provider"]) == (["Project Seagull"], "auto", "anthropic")
    assert page.get_by_label("API key").input_value() == "test-key-0123456789"          # has a button of its own

    page.goto(server + "#savings")
    fields = page.locator("input[type=number]")
    fields.first.fill("3000")
    page.locator("button.primary", has_text="Save").click()
    instead(page, fields.nth(1), "12345", 180)
    page.wait_for_timeout(1000)
    assert fields.nth(1).input_value() == "12345" and page.request.get(server + "core/settings").json()["hourly_wage"] == 3000

    page.goto(server + "#night")
    time_ = page.locator("input[type=time]")
    time_.wait_for()
    for delay in (0, 600):          # a quick PC makes no difference
        page.evaluate(f"delay = {delay}")
        want = by_keyboard(page, time_, "time", "0315" if delay else "0420")
        page.wait_for_timeout(2500)
        assert time_.input_value() == want == page.request.get(server + "api/night").json()["schedule"]["at"]
        page.locator("label.check input").first.focus()          # the next round begins at the first part again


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
