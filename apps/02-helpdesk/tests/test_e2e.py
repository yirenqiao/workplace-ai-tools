"""Clicks through every screen in a real browser, with the stand-in model.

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
from pathlib import Path

import pytest

sync = pytest.importorskip("playwright.sync_api")

PORT = 8891
SHOTS = os.environ.get("SHOTS")
LOCALES = Path(__file__).resolve().parents[1] / "helpdesk" / "locales"
WAIT = int(os.environ.get("E2E_WAIT", 10000))       # milliseconds; more on a busy PC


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
    proc = subprocess.Popen([sys.executable, "-m", "helpdesk", "--no-browser", "--port", str(port)], env=env)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(max(100, WAIT // 200)):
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
    p.set_default_timeout(WAIT)
    p.problems = []
    p.on("pageerror", lambda e: p.problems.append(str(e)))
    p.on("console", lambda m: p.problems.append(m.text) if m.type in ("error", "warning") and not re.search(r"status of 4(00|09)", m.text) else None)
    p.on("request", lambda r: p.problems.append("outside: " + r.url) if "//127.0.0.1" not in r.url and not r.url.startswith(("data:", "blob:")) else None)
    yield p
    assert not p.problems
    context.close()


def shot(page, name):
    # nothing may stick out sideways and no key may be visible instead of a text
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
    text = page.inner_text("body")
    assert not re.search(r"\b(?:ask|mine|inbox|ticket|manuals|draft|insight|cards|alarm|kind|cat|state|event|people|sample|setup|models|savings|audit|settings|feature|error|why|reason|common|nav|csv)\.[a-z_]+\b", text), (name, text)
    assert "undefined" not in text and "NaN" not in text and not re.search(r"\{\w+\}", text), name
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(SHOTS) / f"{name}.png"), full_page=True)


def button(page, name, exact=False):
    return page.get_by_role("button", name=name, exact=exact)


def start(page, server):
    page.goto(server)
    button(page, "See the suggested model").click(timeout=60000)
    button(page, "Use this model").first.click(timeout=60000)
    button(page, "Open the app").click(timeout=60000)
    page.get_by_text("Model: Qwen").wait_for(timeout=60000)        # before that, a question is answered without AI


def language(page, code):
    """Switches the language and waits until the screen has been drawn again. What is clicked before that belongs to the old screen."""
    page.get_by_label(re.compile("表示する言語|显示语言|Language")).first.select_option(code)
    page.locator("nav a", has_text=json.loads((LOCALES / f"{code}.json").read_text(encoding="utf-8"))["nav.ask"]).first.wait_for(state="attached")


def write(page, text):
    page.locator(".composer textarea").fill(text)
    page.keyboard.press("Enter")


@pytest.mark.parametrize("page", [(1280, 800), (390, 844)], indirect=True, ids=["pc", "phone"])
def test_whole_tour(page, server):
    size = "pc" if page.viewport_size["width"] > 500 else "phone"
    start(page, server)

    # an answer from the manual, solved without the help desk
    page.get_by_text("Do not write here, call:").wait_for()
    shot(page, f"{size}-01-ask")
    button(page, "I can't connect to the VPN from home").click()
    button(page, "This solved it", True).click()
    page.get_by_text("saved the help desk about 10 minutes").wait_for()
    shot(page, f"{size}-02-solved")

    # an emergency: contact at once, no AI
    write(page, "I've left my work phone on the train")
    page.get_by_text("AI does not answer this").wait_for()
    assert page.locator(".phone b").inner_text() == "ext. 210" and page.locator(".alarm .route").count() == 0
    page.get_by_text("Emergencies waiting: 1").wait_for()
    shot(page, f"{size}-03-alarm")
    button(page, "I have called").click()
    page.get_by_text("Call recorded").wait_for()
    write(page, "can't find my USB stick")
    button(page, "It is not an emergency").click()
    button(page, re.compile("end (?:it )?to the help desk")).last.wait_for()

    # a question that no manual covers -> the help desk
    button(page, "Clear the screen").click()
    button(page, "Nobody can hear my microphone").click()
    button(page, re.compile("end (?:it )?to the help desk")).click()
    page.get_by_label("Additional details").fill("I use a headset")
    page.get_by_role("dialog").get_by_role("button", name="Send to the help desk").click()
    page.get_by_text("Sent to the help desk (number").wait_for()
    shot(page, f"{size}-04-sent")

    # the help desk: the emergency first
    page.goto(server + "#inbox")
    assert "Lost or stolen" in page.locator("tbody tr").first.inner_text()
    shot(page, f"{size}-05-inbox")
    page.locator("tbody a").first.click()
    page.get_by_text("The limit is 72 hours").wait_for()
    button(page, "I will handle this").click()
    page.get_by_text("started working on it").wait_for()
    assert not page.get_by_text("Emergencies waiting").count() and not button(page, "Let AI write a draft").count()
    page.get_by_label("What was done").or_(page.locator("textarea")).first.fill("Locked the phone and rang the station.")
    button(page, "Finish").click()
    page.get_by_text("Answered").first.wait_for()
    shot(page, f"{size}-06-emergency-done")

    # reply from a draft -> manual -> the next person gets the answer
    page.goto(server + "#inbox")
    page.get_by_role("link", name="Nobody can hear my microphone").click()
    page.get_by_text("I use a headset").wait_for()
    page.locator(".source").first.wait_for()
    shot(page, f"{size}-07-ticket")
    button(page, "Let AI write a draft").click()
    button(page, "Put it into the reply").click()
    draft = page.get_by_label("Reply").input_value()
    assert len(draft) > 5 and "[" not in draft
    page.get_by_label("Reply").fill('Open "Device settings" in Teams. Set the microphone to your headset.')
    button(page, "Send the reply").click()
    button(page, "Draft a manual").click()
    page.get_by_text("Once published, the same question").wait_for()
    shot(page, f"{size}-08-draft")
    button(page, "Publish", True).click()
    page.get_by_text("the 1 original questions were searched again: this manual came first for 1 of them").wait_for()
    shot(page, f"{size}-09-published")
    page.goto(server + "#ask")
    button(page, "Clear the screen").click()
    write(page, "On Teams calls nobody hears my microphone")
    button(page, "This solved it", True).wait_for()
    assert "Device settings" in page.locator(".sources").text_content()
    shot(page, f"{size}-10-next-person")

    # edit a manual, bring the old text back
    page.goto(server + "#manuals")
    page.get_by_role("link", name="Nothing comes out of the printer").click()
    button(page, "Edit").click()
    page.get_by_label("Title").fill("When nothing comes out of the printer")
    button(page, "Save").click()
    page.get_by_text("Earlier versions (1)").click()
    button(page, "Bring this back").click()
    page.get_by_role("heading", name="Nothing comes out of the printer", exact=True).wait_for()
    page.goto(server + "#manuals")
    page.locator("input[type=file]").set_input_files([{"name": "Borrowing equipment.txt", "mimeType": "text/plain", "buffer": b"Write your name in the book at reception. Say when you bring it back."}])
    page.get_by_text("1 imported").wait_for()
    shot(page, f"{size}-11-manuals")

    # overview and the cards
    page.goto(server + "#insight")
    page.get_by_text("Questions that keep coming without a manual").wait_for()
    page.locator(".plot .col").last.hover()
    page.locator(".tip").get_by_text("Solved with a manual").wait_for()
    shot(page, f"{size}-12-insight")
    page.goto(server + "#cards")
    page.get_by_text("Open Government Licence v3.0").wait_for()
    button(page, "Edit").first.click()
    page.get_by_label("Phone", exact=True).fill("ext. 119")
    page.get_by_role("dialog").get_by_role("button", name="Save").click()
    page.get_by_text("ext. 119").first.wait_for()
    page.goto(server + "#mine")
    page.get_by_text("Answered").first.wait_for()
    for name, text in (("savings", "Savings this month"), ("audit", "Check code"), ("models", "Models"), ("settings", "People")):
        page.goto(server + "#" + name)
        page.get_by_text(text).first.wait_for()
        page.wait_for_timeout(300)
        shot(page, f"{size}-13-{name}")

    # the other two languages, same screens
    for code in ("zh", "ja"):
        language(page, code)
        for name in ("ask", "mine", "inbox", "inbox/1", "manuals", "manuals/1", "insight", "cards", "savings", "audit", "settings"):
            page.goto(server + "#" + name)
            page.wait_for_timeout(400)
            shot(page, f"{size}-{code}-{name.replace('/', '-')}")


def test_ask_in_japanese_and_chinese(page, server):
    """Screens, questions and emergencies in the other two languages. The manuals stay English."""
    start(page, server)
    for code, question, solved, lost, no_ai in (("ja", "家からVPNにつながりません", "解決した", "会社のスマホを、電車に置き忘れました", "AIは答えません"), ("zh", "在家连不上VPN", "已解决", "把公司的手机忘在电车上了", "AI不回答")):
        page.goto(server + "#ask")
        page.reload()          # an empty screen: the answers of the other language are gone
        page.locator(".composer textarea").fill(question)
        language(page, code)
        field = page.locator(".composer textarea")
        field.wait_for()
        assert field.input_value() == question          # half-written questions stay when the language changes
        field.press("Enter")
        button(page, solved, True).wait_for()
        assert "The VPN will not connect" in page.locator(".sources").text_content()
        write(page, lost)
        page.get_by_text(no_ai).wait_for()
        assert page.locator(".phone b").inner_text() == "ext. 210"
        shot(page, f"pc-30-{code}")


@pytest.mark.parametrize("server", [False], indirect=True)
def test_without_ai(page, server):
    page.goto(server)
    button(page, "Start without AI").click(timeout=60000)
    button(page, "I typed my password wrong").click()
    page.get_by_text("Without AI, the closest manuals are shown as they are").wait_for()
    shot(page, "pc-20-no-ai")
    button(page, "This solved it", True).click()
    page.goto(server + "#insight")
    button(page, "Draft a manual").first.click()
    page.get_by_text("Made without AI: every sentence of the reply became a step").wait_for()
    shot(page, "pc-21-draft-no-ai")
    page.goto(server + "#settings")
    button(page, "Remove the sample").click()
    page.get_by_role("dialog").get_by_role("button", name="Remove the sample").click()
    page.goto(server + "#inbox")
    page.get_by_text("Nothing is waiting").wait_for()
    page.goto(server + "#insight")
    page.get_by_text("No replies in the last 30 days").wait_for()
    shot(page, "pc-22-empty")


def test_two_windows(page, server):
    """What the staff has open changes by itself, and a stale window cannot overwrite anything."""
    page.goto(server)
    button(page, "Start without AI").click(timeout=60000)
    page.locator("nav.nav").wait_for()
    page.goto(server + "#inbox")
    page.locator("tbody tr").first.wait_for()
    second = page.context.new_page()
    second.set_default_timeout(WAIT)
    second.goto(server + "#ask")
    write(second, "Got a suspicious email")
    second.get_by_text("AI does not answer this").wait_for()
    page.get_by_text("Emergencies waiting: 1").wait_for()
    page.get_by_role("link", name="Got a suspicious email").first.wait_for()
    page.get_by_role("link", name="how can i let the whole team").click()
    button(page, "I will handle this").wait_for()
    url = page.url
    second.goto(url)
    second.reload()
    button(second, "I will handle this").click()
    second.get_by_text("started working on it").wait_for()
    button(page, "I will handle this").click()
    page.get_by_text("Somebody changed this in the meantime").wait_for()
    second.close()


SLOW = """{ const real = window.fetch; window.delay = 0;          // a PC on which every save takes a moment
  window.fetch = async (url, o) => { if (o?.method && o.method !== "GET") await new Promise((r) => setTimeout(r, window.delay)); return real(url, o); }; }"""


def instead(page, field, text, delay=120):
    """Clicks into the field and writes something else, as a person does."""
    field.click()
    page.keyboard.press("Control+A")
    page.keyboard.type(text, delay=delay)


@pytest.mark.parametrize("server", [False], indirect=True)
def test_what_is_being_typed_is_never_lost(page, server):
    """An answer that is half written stays, whatever else is changed on the ticket."""
    page.add_init_script(SLOW)
    page.goto(server)
    button(page, "Start without AI").click(timeout=60000)
    page.locator("nav.nav").wait_for()
    page.goto(server + "#inbox")
    page.get_by_role("link", name="how can i let the whole team").click()
    answer, category = page.get_by_label("Reply", exact=True), page.locator(".desk select")
    answer.fill("Written first. ")
    old = category.input_value()
    category.select_option(next(v for v in category.locator("option").evaluate_all("(all) => all.map((o) => o.value)") if v != old))          # a quick PC makes no difference
    page.wait_for_timeout(700)
    assert answer.input_value() == "Written first. "
    page.evaluate("delay = 600")
    category.select_option(old)
    button(page, "I will handle this").click()          # two changes at once: the second must not be refused as made on an old version
    answer.click()
    page.keyboard.press("Control+End")
    page.keyboard.type("Written while saving.", delay=200)
    page.locator(".row.between select").last.select_option(index=1)          # another member of the staff
    page.wait_for_timeout(1000)
    assert answer.input_value() == "Written first. Written while saving."
    button(page, "Send the reply").click()
    page.get_by_role("heading", name="Turn this reply into a manual").wait_for()
    stored = page.request.get(server + "api/tickets/" + page.url.split("/")[-1]).json()
    assert (stored["answer"], stored["status"], stored["category"]) == ("Written first. Written while saving.", "answered", old)

    page.goto(server + "#settings")
    people = page.locator("section.panel", has=page.get_by_role("heading", name="People"))
    name, words = people.locator("input").first, page.locator(".field textarea")
    words.fill("Project Bluebell")
    name.fill("Made-up One")
    button(page, "Add", True).click()
    instead(page, name, "Made-up Two", 160)
    people.get_by_text("Made-up One").wait_for()
    assert (name.input_value(), words.input_value()) == ("Made-up Two", "Project Bluebell")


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
