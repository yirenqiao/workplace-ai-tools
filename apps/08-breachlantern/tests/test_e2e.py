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
from helpers import start_without_ai, type_date

sync = pytest.importorskip("playwright.sync_api")

PORT = 8991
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
    proc = subprocess.Popen([sys.executable, "-m", "breachlantern", "--no-browser", "--port", str(port)], env=env)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(500):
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
    context = browser.new_context(viewport={"width": width, "height": height}, locale="en-GB", timezone_id="America/New_York", accept_downloads=True)          # the times of a log must not follow the clock of the browser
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
    wide = page.evaluate("[...document.querySelectorAll('body *')].filter((e) => e.getBoundingClientRect().right > innerWidth + 1 && !e.closest('.scroll, .tabs, .nav, .loglines')).map((e) => e.tagName + '.' + e.className)")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (name, wide[:5])
    text = page.inner_text("body")
    assert not re.search(r"\b(?:got|kind|cat|deed|step|proof|unknown|calm|watch|state|case|fact|plan|act|due|paper|check|company|logs|format|sample|setup|models|savings|audit|settings|feature|error|reason|common|nav|ask)\.[a-z_]+\b", re.sub(r"www_access\.log|\S+@\S+|\w+\.gov\.uk", "", text)), name
    assert "undefined" not in text and "NaN" not in text and "[object" not in text, name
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
    button(page, "Open the app").click(timeout=60000)
    page.locator("a.case", has_text="A password was guessed").wait_for(timeout=60000)


@pytest.mark.parametrize("page", [(1280, 800), (390, 844)], indirect=True, ids=["pc", "phone"])
def test_whole_tour(page, server, tmp_path):
    size = "pc" if page.viewport_size["width"] > 500 else "phone"
    start(page, server)

    # today: two that got through, one to keep an eye on, the rest arrived and failed
    tiles = [page.locator(".tile").nth(n).inner_text().split("\n") for n in range(4)]
    assert [t[1] for t in tiles] == ["2", "1", "114 addresses", "11,123"], tiles
    page.get_by_text("Looks ordinary, and why (1)").wait_for()          # open: nobody has to look for the reasons
    page.get_by_text("probably typing errors").wait_for()
    shot(page, f"{size}-01-today")
    button(page, "I have looked at today's result").click()
    page.get_by_text("A person looked at it on").wait_for()
    page.get_by_text("Record of checks").click()
    page.get_by_text("lines read: 2 to look at").wait_for()

    # one incident
    page.locator("a.case", has_text="A password was guessed").click()
    page.get_by_text("What happened").wait_for()
    page.get_by_text(re.compile(r"9 Dec.* 02:07:24")).first.wait_for()          # as in the log, although this browser is in New York
    assert page.locator("ol.story li").count() == 11
    button(page, "Everything").click()
    assert page.locator("ol.story li").count() == 13
    button(page, "line 120").click()
    line = page.locator(".loglines .l.on")
    assert 'action="tunnel-up"' in line.inner_text() and "training" in line.inner_text()
    shot(page, f"{size}-02-line")
    button(page, "Close").click()
    page.locator("ol.story li.entry").get_by_role("button", name="Explain with AI").click()
    page.get_by_text("Somebody from outside tried many passwords.").wait_for(timeout=60000)
    page.get_by_text("It plays no part in the finding").wait_for()

    # what was done, what only people know
    button(page, "Take the machine off the network Done").click()
    page.locator(".acts-list", has_text="Take the machine off the network").wait_for()
    page.get_by_label("Something else you did").fill("Called our IT firm")
    button(page, "Record", exact=True).click()
    page.locator(".acts-list", has_text="Called our IT firm").wait_for()
    page.get_by_text("Customer list 2026.xlsx, Staff records 2026.xlsx").wait_for()          # a hint, not a finding
    page.get_by_label("When was it noticed?").fill("2026-12-09T08:15")
    page.get_by_label("When was it noticed?").blur()
    page.get_by_text("Saved.").wait_for()
    page.get_by_label("Is personal data involved?").select_option("yes")
    page.get_by_text(re.compile(r"Report to the ICO by 12 Dec\w*,? 08:15")).wait_for()          # 72 hours by the clock of the firm, not of this browser
    page.get_by_label("Could it harm the people concerned?").select_option("high")
    page.get_by_text("The risk is high: the people concerned have to be told").wait_for()
    page.get_by_label("Which data").fill("names, addresses, phone numbers")
    page.get_by_label("Which data").blur()
    page.get_by_label("How many people").fill("about 1,200")
    page.get_by_label("How many people").blur()
    page.get_by_label("Status").select_option("working")
    page.wait_for_timeout(400)
    shot(page, f"{size}-03-incident")
    got = save(page, page.locator(".file-row", has_text="Evidence").get_by_role("button"), tmp_path)
    assert len([n for n in zipfile.ZipFile(got).namelist() if n.startswith("logs/")]) == 2 and got.name.startswith("Evidence_")          # the two files this story stands in
    assert "203.0.113.58" in save(page, button(page, "nginx"), tmp_path).read_text(encoding="utf-8")

    # four papers
    page.get_by_role("link", name="For management").click()
    text = page.locator("textarea.paper-text")
    text.wait_for()
    assert all(x in text.input_value() for x in ("about 1,200", "02:07 on 9 December 2026", "Took the machine off the network", "Saturday 12 December 2026, 08:15"))
    button(page, "Improve wording with AI").click()
    page.get_by_text("Dates, times, numbers and contact details are the same as in the draft.").wait_for(timeout=60000)
    button(page, "Use this text").click()
    assert "After that, the intruder" in text.input_value()
    shot(page, f"{size}-04-boss")
    page.get_by_role("link", name="For customers").click()
    page.get_by_text("The person in charge has approved this text for customers").wait_for()          # not the page before, which is still there for a moment
    assert button(page, "Download as Word").is_disabled()
    keep = page.locator(".paper-text").input_value()
    assert keep.startswith("[date]\n\nDear customer,")
    page.locator(".paper-text").fill(keep + "\nSomebody at 203.0.113.58 got into FILES01. No customer data was taken.")
    button(page, "Save changes").click()
    checks = page.locator("ul.checks")
    checks.get_by_text("203.0.113.58").wait_for()
    assert "FILES01" in checks.inner_text() and "nobody has checked" in checks.inner_text()
    shot(page, f"{size}-05-customer")
    button(page, "Back to the draft").click()
    checks.get_by_text("203.0.113.58").wait_for(state="detached")
    page.get_by_label("Name of that person").fill("Helen Frost")
    button(page, "Approve").click()
    page.get_by_text("Approved by Helen Frost.").wait_for()
    assert save(page, button(page, "Download as Word"), tmp_path).stat().st_size > 3000
    page.get_by_role("link", name="For engineers").click()
    page.get_by_text("Logs examined (fingerprints of the originals)").wait_for()
    shot(page, f"{size}-06-engineer")
    page.get_by_role("link", name="For the ICO").click()
    page.get_by_text("(c) Consequences").first.wait_for()
    shot(page, f"{size}-07-form")

    # files
    go(page, "Logs")
    page.locator("input[type=file]").set_input_files([{"name": "extra.log", "mimeType": "text/plain", "buffer": "\n".join(f'198.51.100.99 - - [10/Dec/2026:05:00:{n:02d} +0000] "GET /{p} HTTP/1.1" {200 if p == ".env" else 404} {777 if p == ".env" else 196} "-" "curl/8"' for n, p in enumerate(("backup.zip", ".env", ".git/config", "db.sql"))).encode()}])
    page.locator("table.logs tr", has_text="extra.log").wait_for()
    page.get_by_label("IP address", exact=True).fill("198.51.100.23")
    page.get_by_label("Whose address is it?").fill("Yearly test by our IT firm")
    button(page, "Add", exact=True).click()
    button(page, "198.51.100.23 Watch again").wait_for()
    page.get_by_label("Path of the file").fill("/no/such/file.log")
    button(page, "Watch", exact=True).click()
    page.get_by_text("There is no file at that path").wait_for()
    page.wait_for_timeout(300)
    shot(page, f"{size}-08-files")
    go(page, "Today's watch")
    page.locator("a.case", has_text="A forgotten file was downloaded").filter(has_text=".env").wait_for(timeout=30000)
    assert page.locator("a.case", has_text="site_backup").count() == 0          # the known address is gone from the list

    for name in ("Models", "Savings", "Usage log", "Settings"):
        go(page, name)
        page.wait_for_timeout(400)
        shot(page, f"{size}-09-{name}")
    page.get_by_label("Name", exact=True).fill("Marlpit Joinery Ltd")
    page.get_by_label("Name", exact=True).blur()
    page.get_by_text("Saved.").wait_for()
    button(page, "Remove the samples").click()
    button(page, "Remove the samples").wait_for(state="detached")
    go(page, "Logs")
    page.locator("table.logs tr", has_text="extra.log").wait_for()
    assert page.locator("table.logs tbody tr").count() == 1


@pytest.mark.parametrize("lang, words", [("zh", ("今日看守", "密码被猜中", "只看重要的", "发现时间", "是否涉及个人信息", "向ICO报告：", "给客户", "Dear customer,")), ("ja", ("今日の見張り", "パスワードを当てられた", "重いものだけ", "気づいた日時（発覚日時）", "個人情報は関係しますか", "確報：2027年2月8日 まで", "お客様へ", "お客様各位"))])
def test_other_languages(page, server, lang, words):
    """The Japanese screen follows the Japanese law and writes in Japanese; the Chinese one follows British law and writes in English."""
    page.add_init_script(f"localStorage.setItem('lang', '{lang}')")
    page.goto(server)
    page.locator(".wizard button.primary").first.click(timeout=60000)
    page.locator(".wizard button.primary").first.click(timeout=60000)
    page.locator(".wizard button.primary").last.click(timeout=60000)
    page.locator(".top h1", has_text=words[0]).wait_for()
    page.locator("a.case", has_text=words[1]).click(timeout=60000)
    page.get_by_role("button", name=words[2]).wait_for()
    page.get_by_label(words[3]).fill("2026-12-09T08:15")
    page.get_by_label(words[3]).blur()
    page.get_by_label(words[4]).select_option("yes")
    page.get_by_text(words[5]).wait_for()
    page.locator("ol.story li.entry .row.acts button").last.click()
    page.locator("ol.story .note.small").wait_for(timeout=60000)
    shot(page, f"{lang}-incident")
    if lang == "zh":
        assert not re.search(r"[ぁ-んァ-ヶ]", page.inner_text(".main"))
    page.get_by_role("link", name=words[6]).click()
    page.locator("textarea.paper-text").wait_for()
    assert words[7] in page.locator("textarea.paper-text").input_value()
    shot(page, f"{lang}-customer")
    for p in ("logs", "models", "savings", "settings"):
        page.goto(f"{server}#{p}")
        page.wait_for_timeout(500)
        shot(page, f"{lang}-{p}")


def test_what_is_being_typed_is_never_lost(page, server):
    """The answer to the first save arrives while the next field is being filled in."""
    page.goto(server)
    button(page, "Start without AI").first.click(timeout=60000)
    page.locator("a.case", has_text="A password was guessed").click(timeout=60000)
    page.get_by_label("When was it noticed?").wait_for()
    page.route("**/api/incidents/*", lambda r: (time.sleep(.6), r.continue_()) if r.request.method == "PUT" else r.continue_())
    page.get_by_label("Systems affected").fill("File server")
    page.get_by_label("Effect on the business").click()
    page.keyboard.type("No orders today", delay=60)
    page.get_by_label("Is personal data involved?").select_option("unsure")          # draws new fields into the same panel
    page.get_by_label("Known cause").click()
    page.keyboard.type("Training account", delay=120)
    page.get_by_label("Which data").wait_for()
    assert page.get_by_label("Known cause").input_value() == "Training account" and page.get_by_label("Effect on the business").input_value() == "No orders today"
    page.get_by_label("Next update").click()
    page.get_by_text("Report to the ICO by").wait_for(state="detached")          # no time of noticing, no deadline
    page.wait_for_timeout(2500)
    page.reload()
    page.get_by_label("Known cause").wait_for()
    assert [page.get_by_label(x).input_value() for x in ("Systems affected", "Effect on the business", "Known cause")] == ["File server", "No orders today", "Training account"]
    assert "false" not in page.inner_text("body")


def test_without_ai(page, server):
    page.goto(server)
    button(page, "Start without AI").first.click(timeout=60000)
    page.locator("a.case", has_text="A password was guessed").click(timeout=60000)
    page.locator("ol.story li.entry").get_by_role("button", name="Explain with AI").click()
    page.locator("ol.story .note.warn").wait_for()
    page.get_by_role("link", name="For management").click()
    page.locator("textarea.paper-text").wait_for()
    button(page, "Improve wording with AI").click()
    page.locator(".note.warn").wait_for()
    assert "got into our systems" in page.locator("textarea.paper-text").input_value()          # the paper itself needs no AI
    shot(page, "noai-boss")


@pytest.mark.parametrize("server", [{"FAKE_LLAMA": "wrong"}], indirect=True)
def test_a_model_that_was_talked_round(page, server):
    """It calls the attack safe, and in the letter it makes a number up and leaves out the doubt: the page says so."""
    start(page, server)
    page.locator("a.case", has_text="A password was guessed").click()
    page.locator("ol.story li.entry").get_by_role("button", name="Explain with AI").click()
    page.get_by_text("contradicted the finding, so it was thrown away").wait_for(timeout=60000)
    assert "This is safe" not in page.inner_text(".main")
    page.get_by_role("link", name="For customers").click()
    page.locator("textarea.paper-text").wait_for()
    button(page, "Improve wording with AI").click()
    page.get_by_text("Numbers that are not in the draft: 99,999").wait_for(timeout=60000)


def test_the_time_of_noticing_can_be_typed(page, server):
    start_without_ai(page, server)
    page.locator("a.case", has_text="A password was guessed").click(timeout=60000)
    noticed = page.get_by_label("When was it noticed?")
    noticed.wait_for()
    noticed.fill("2026-12-08T08:15")
    noticed.blur()
    page.get_by_text("Saved.").wait_for()
    page.evaluate("puts.length = 0")
    type_date(page, noticed, 2026, 12, 9)          # the time stays as it is
    assert noticed.input_value() == "2026-12-09T08:15" and page.evaluate("puts.length") == 0
    page.get_by_label("Systems affected").click()
    page.wait_for_timeout(1500)
    assert page.evaluate("puts.map((x) => x.facts.noticed)") == ["2026-12-09T08:15"]


SLOW = """{ const real = window.fetch; window.delay = 0;          // a PC on which every save takes a moment
  window.fetch = async (url, o) => { if (o?.method && o.method !== "GET") await new Promise((r) => setTimeout(r, window.delay)); return real(url, o); }; }"""


def test_unfinished_letters_and_texts_stay(page, server):
    """Letters that an input method has not finished (here Japanese ones, that are not yet turned into kanji), texts that are not saved yet, and an address beside a list that changes by itself."""
    page.add_init_script(SLOW)
    page.goto(server)
    button(page, "Start without AI").first.click(timeout=60000)
    page.locator("a.case", has_text="A password was guessed").click(timeout=60000)
    page.get_by_label("When was it noticed?").wait_for()
    key = page.url.split("/")[-1]
    page.evaluate("delay = 600")
    cdp = page.context.new_cdp_session(page)
    for before, field in ((lambda: page.get_by_label("Is personal data involved?").select_option("unsure"), "Known cause"), (lambda: page.get_by_label("Effect on the business").fill("Orders"), "Something else you did")):
        before()
        page.get_by_label(field, exact=True).click()
        cdp.send("Input.imeSetComposition", {"text": "かくう", "selectionStart": 3, "selectionEnd": 3})
        page.wait_for_timeout(1500)          # the answer arrives in the middle of the word
        cdp.send("Input.insertText", {"text": "架空"})
        assert page.get_by_label(field, exact=True).input_value() == "架空"
    page.get_by_label("Systems affected").fill("Order")
    page.keyboard.press("Enter")          # saves, and one goes on typing
    page.keyboard.type(" server", delay=150)
    page.wait_for_timeout(1000)
    assert page.get_by_label("Systems affected").input_value() == "Order server"

    page.goto(f"{server}#paper/{key}-customer")
    text = page.locator("textarea.paper-text")
    text.click()
    page.keyboard.press("Control+End")
    page.keyboard.type("A sentence that is saved. ")
    button(page, "Save changes").click()
    text.click()
    page.keyboard.press("Control+End")
    page.keyboard.type("And one typed meanwhile.", delay=120)
    page.wait_for_timeout(800)
    assert text.input_value().endswith("A sentence that is saved. And one typed meanwhile.")
    name = page.locator("section.panel .row input[type=text]")
    name.fill("Helen Frost")
    name.locator("xpath=following-sibling::button").click()
    page.get_by_text("Approved by Helen Frost.").wait_for()
    paper = page.request.get(f"{server}api/incidents/{key}/papers/customer").json()
    assert paper["approved"] == "Helen Frost" and paper["body"] == text.input_value()          # what was approved is what stood on the page
    assert paper["body"].endswith("A sentence that is saved. And one typed meanwhile.")

    page.goto(server + "#logs")
    address = page.locator("input[maxlength='45']")
    address.fill("192.0.2.10")
    page.locator("table.logs select").first.select_option("+03:00")
    page.wait_for_timeout(2500)
    assert address.input_value() == "192.0.2.10"


def test_first_start_is_in_english(browser, server):
    """A visitor who has chosen nothing sees English, whatever the language of the browser. Japanese and Chinese stay one click away."""
    context = browser.new_context(locale="ja-JP")
    p = context.new_page()
    p.goto(server)
    choice = p.locator("#root select").first
    choice.wait_for(timeout=90000)
    assert p.evaluate("document.documentElement.lang") == "en"
    assert choice.input_value() == "en" and sorted(choice.locator("option").evaluate_all("all => all.map((o) => o.value)")) == ["en", "ja", "zh"]
    context.close()
