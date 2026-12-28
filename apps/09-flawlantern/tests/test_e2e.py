"""Clicks through every screen in a real browser, with the stand-in model.

Run:  pytest tests/test_e2e.py         (needs: pip install playwright && playwright install chromium)
SHOTS=folder saves a screenshot of every screen.
"""
import gzip
import os
import re
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

import pytest
from helpers import start_without_ai, until

sync = pytest.importorskip("playwright.sync_api")

PORT = 9011
SHOTS = os.environ.get("SHOTS")
SAMPLES = Path(__file__).resolve().parents[1] / "flawlantern" / "sample_data"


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
    env = dict(os.environ, GENBA_AI_HOME=str(home), LLAMA_SERVER=os.environ.get("LLAMA_SERVER", ""), PYTHONIOENCODING="utf-8", FAKE_REPLIES=str(Path(__file__).with_name("fake_replies.py")), BREACHLANTERN_PORT=str(port + 40))          # nobody there: the small check answers
    proc = subprocess.Popen([sys.executable, "-m", "flawlantern", "--no-browser", "--port", str(port)], env=env)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(600):
        try:
            opener.open(f"http://127.0.0.1:{port}/", timeout=1)
            break
        except OSError:
            time.sleep(0.2)
    yield f"http://127.0.0.1:{port}/"
    proc.terminate()
    proc.wait(20)


@pytest.fixture
def page(browser, request):
    width, height = getattr(request, "param", (1280, 800))
    context = browser.new_context(viewport={"width": width, "height": height}, locale="en-GB", timezone_id="Europe/London", accept_downloads=True)
    p = context.new_page()
    p.set_default_timeout(60000)          # a busy PC needs time
    p.problems = []
    p.on("pageerror", lambda e: p.problems.append(str(e)))
    p.on("console", lambda m: p.problems.append(m.text) if m.type in ("error", "warning") and not re.search(r"status of 4(00|04|09)", m.text) else None)
    p.on("request", lambda r: p.problems.append("outside: " + r.url) if "//127.0.0.1" not in r.url and not r.url.startswith(("data:", "blob:", "about:")) else None)
    yield p
    assert not p.problems
    context.close()


def shot(page, name):
    # nothing may stick out sideways and no key may be visible instead of a text
    wide = page.evaluate("[...document.querySelectorAll('body *')].filter((e) => e.getBoundingClientRect().right > innerWidth + 1 && !e.closest('.scroll, .tabs, .nav')).map((e) => e.tagName + '.' + e.className)")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (name, wide[:5])
    text = page.inner_text("body")
    assert not re.search(r"\b(?:kind|harm|repair|verdict|when|sight|reason|dojo|sentinel|got|lesson|reports|source|lab|report|paper|company|sample|setup|models|savings|audit|settings|feature|error|common|nav|doc)\.[a-z_0-9]+\b", re.sub(r"[\w-]*\.(?:css|js|json|ini|sql|xml)\b", "", text)), name
    assert "undefined" not in text and "NaN" not in text and "[object" not in text, name
    if SHOTS:
        page.wait_for_timeout(500)          # the two pictures of the shop load by themselves
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(SHOTS) / f"{name}.png"), full_page=True)


def button(page, name, exact=False):
    return page.get_by_role("button", name=name, exact=exact)


def go(page, name):
    page.locator(".nav a", has_text=name).first.click()
    page.locator(".top h1", has_text=name).wait_for()


def start(page, server):
    page.goto(server)
    button(page, "See the suggested model").click(timeout=120000)
    button(page, "Use this model").first.click(timeout=120000)
    button(page, "Open the app").click(timeout=120000)
    page.locator("a.hole").first.wait_for(timeout=120000)


@pytest.mark.parametrize("page", [(1280, 800), (390, 844)], indirect=True, ids=["pc", "phone"])
def test_whole_tour(page, server, tmp_path):
    size = "pc" if page.viewport_size["width"] > 500 else "phone"
    start(page, server)
    assert page.locator("a.hole").count() == 10
    page.get_by_text("Attacks reach only the shop that this program started itself").wait_for()
    page.get_by_text("A small check in this app takes its place").wait_for()
    assert page.locator("input").count() == 0          # no place for an address
    shot(page, f"{size}-01-dojo")

    # one hole, step by step
    page.locator("a.hole", has_text="The database can be read from outside").click()
    button(page, "Attack", exact=True).click()
    page.get_by_text("The attack got through").wait_for()
    page.locator(".stage", has_text="Does the monitoring notice?").get_by_text("Small check").wait_for()
    assert "DOJO-" in page.locator("code.box.hit").inner_text()
    page.frame_locator("iframe.screen").first.get_by_text("52 results").wait_for()
    shot(page, f"{size}-02-attack")
    button(page, "Fix it and restart the shop").click()
    page.get_by_text("The fixed program is in place").wait_for()
    button(page, "Attack again").click()
    page.get_by_text("The attack did not get through").wait_for()
    page.get_by_text("Normal use still works after the fix").wait_for()
    page.get_by_text("The same attack no longer gets through.").wait_for()
    page.frame_locator("iframe.screen").nth(1).get_by_text("0 results").wait_for()
    shot(page, f"{size}-03-again")

    # the same by itself, for a hole that no log shows
    page.goto(f"{server}#lesson/access")
    button(page, "Play it through").click()
    page.get_by_text("The monitoring cannot see this one").wait_for(timeout=90000)
    page.locator(".note.ok", has_text="The same attack no longer gets through.").wait_for(timeout=90000)
    button(page, "Play it through").wait_for(timeout=90000)
    shot(page, f"{size}-04-blind")

    # the others in one go
    go(page, "Practice ground")
    button(page, "Try every weak point that is still open").click()
    until(page, "() => [...document.querySelectorAll('.tile b')].map((x) => x.textContent)[0] === '10 of 10'", timeout=120)
    assert [x.inner_text() for x in page.locator(".tile b").all()] == ["10 of 10", "5 of 8", "3 of 8", "2 of 10"]
    shot(page, f"{size}-05-all")

    # the alerts of the scanner
    go(page, "Results")
    page.locator(".case", has_text="Wexcliffe Harbour Stores").locator("a").click()
    page.get_by_text("Found by this app's own checks and added: 5.").wait_for()
    row = page.locator("details.finding", has_text="Application Error Disclosure")
    row.locator("summary").first.click()
    row.get_by_text("These words are part of a text written for readers").first.wait_for()
    assert "You have an error in your SQL syntax" in row.locator("code.box").first.inner_text()
    row.locator("summary", has_text="Read the response").click()
    until(page, "() => document.querySelector('pre.answer').textContent.includes('About the fault in our search')", timeout=60)
    row = page.locator("details.finding", has_text="Absence of Anti-CSRF Tokens")
    row.locator("summary").first.click()
    button(page, "Ask the AI").last.click()
    page.get_by_text("The opinion alone changes nothing").wait_for(timeout=120000)
    shot(page, f"{size}-06-report")
    row.get_by_label("Note (goes into the report)").fill("Add a token in the next release")
    row.get_by_label("Note (goes into the report)").blur()
    page.get_by_text("Saved").wait_for()
    row.get_by_role("button", name="Real", exact=True).click()
    page.locator("details.finding.warn", has_text="Absence of Anti-CSRF Tokens").get_by_text("Decided by a person").wait_for()

    # the paper
    page.get_by_role("link", name="Make the report").click()
    text = page.get_by_label("Summary")
    text.wait_for()
    assert "5 vulnerabilities were missed by the scanner" in text.input_value() and "“Private files can be read”" in text.input_value()
    page.get_by_label("Customer").fill("Tindlewood Stationers")
    page.get_by_label("Customer").blur()
    text.fill(text.input_value() + "\n- We suggest a meeting next week.")
    with page.expect_download() as d:
        button(page, "Download as Word").click()
    path = tmp_path / "report.docx"
    d.value.save_as(path)
    word = zipfile.ZipFile(path).read("word/document.xml").decode()
    assert d.value.suggested_filename.startswith("Vulnerability assessment - Wexcliffe Harbour Stores - ") and "Vulnerability assessment report" in word
    assert "Tindlewood Stationers" in word and "We suggest a meeting next week." in word and "Add a token in the next release" in word and not re.search(r"[\u3040-\u30ff\u3400-\u9fff]", word)
    button(page, "Improve the wording with AI").click()
    page.locator(".paper-desk .panel .panel").wait_for(timeout=120000)
    shot(page, f"{size}-07-paper")

    # a report of one's own
    go(page, "Results")
    own = tmp_path / "Our own site.json"
    own.write_bytes(gzip.decompress((SAMPLES / "sample_juice.json.gz").read_bytes()))
    page.locator("input[type=file]").set_input_files(str(own))
    page.locator(".big-name", has_text="Our own site").wait_for(timeout=90000)
    go(page, "Results")
    page.locator(".case").nth(2).wait_for()
    page.get_by_text("With Docker: use the real tools").wait_for()
    shot(page, f"{size}-08-reports")
    button(page, "Our own site Delete").click()
    page.locator("dialog").get_by_role("button", name="Delete").click()
    page.locator(".case", has_text="Our own site").wait_for(state="detached")

    for name in ("Models", "Savings", "Usage log", "Settings"):
        go(page, name)
        page.wait_for_timeout(400)
        shot(page, f"{size}-09-{name}")
    button(page, "Remove the sample reports").click()
    button(page, "Remove the sample reports").wait_for(state="detached")
    button(page, "Restore the samples").click()
    page.locator(".case").nth(1).wait_for()


@pytest.mark.parametrize("lang, words", [("zh", ("练习场", "连续播放", "同样的攻击已经无法得手", "下载 Word", "漏洞检测报告")), ("ja", ("練習場", "通しで見る", "同じ攻撃が、もう通りません", "Word で受け取る", "脆弱性診断書"))])
def test_other_languages(page, server, lang, words, tmp_path):
    """The screens and the report in Japanese and in Chinese; the shop itself stays English."""
    page.add_init_script(f"if (window === top) localStorage.setItem('lang', '{lang}')")
    page.goto(server)
    page.locator(".wizard button.primary").first.click(timeout=120000)
    page.locator(".wizard button.primary").first.click(timeout=120000)
    page.locator(".wizard button.primary").last.click(timeout=120000)
    page.locator(".top h1", has_text=words[0]).wait_for()
    page.locator("a.hole").first.click()
    button(page, words[1]).click()
    page.locator(".note.ok", has_text=words[2]).wait_for(timeout=90000)
    shot(page, f"{lang}-lesson")
    for p in ("dojo", "reports", "report/1", "report/2", "paper/1", "models", "savings", "settings"):
        page.goto(f"{server}#{p}")
        page.wait_for_timeout(600)
        for d in page.locator("details.finding").all()[:4]:
            d.locator("summary").first.click()
        shot(page, f"{lang}-{p.replace('/', '-')}")
        text = "" if lang == "ja" or p.startswith("models") else page.evaluate("(() => { const c = document.querySelector('.main').cloneNode(true); c.querySelectorAll('code, pre, select').forEach((x) => x.remove()); return c.innerText + [...document.querySelectorAll('textarea')].map((x) => x.value).join(); })()")
        assert not re.search(r"[ぁ-んァ-ヶ]", text), (p, re.findall(r".{0,20}[ぁ-んァ-ヶ].{0,20}", text)[:5])
    page.goto(f"{server}#paper/1")
    with page.expect_download() as d:
        button(page, words[3]).click()
    d.value.save_as(tmp_path / "report.docx")
    assert words[4] in d.value.suggested_filename and words[4] in zipfile.ZipFile(tmp_path / "report.docx").read("word/document.xml").decode()


def test_without_ai(page, server):
    start_without_ai(page, server, 0)
    page.goto(f"{server}#report/1")
    row = page.locator("details.finding", has_text="Absence of Anti-CSRF Tokens")
    row.locator("summary").first.click()
    row.get_by_role("button", name="Ask the AI").click()
    row.locator(".note.warn").wait_for()
    page.goto(f"{server}#paper/1")
    button(page, "Improve the wording with AI").click()
    page.locator(".note.warn").wait_for()
    assert "# Conclusion" in page.get_by_label("Summary").input_value()          # the paper itself needs no AI


def test_what_is_being_typed_is_never_lost(page, server):
    """The answer to the first save arrives while the next field is being filled in."""
    start_without_ai(page, server, 700)
    page.goto(f"{server}#paper/1")
    page.get_by_label("Customer").click()
    page.keyboard.type("Tindlewood Stationers", delay=40)
    page.get_by_label("Tester").click()
    page.keyboard.type("Liam Doyle", delay=150)
    page.get_by_label("Test period").click()
    page.keyboard.type("December", delay=300)
    page.get_by_label("Customer").click()
    page.wait_for_timeout(2500)
    assert page.get_by_label("Tester").input_value() == "Liam Doyle" and page.get_by_label("Test period").input_value() == "December"
    page.reload()
    page.get_by_label("Tester").wait_for()
    assert [page.get_by_label(x).input_value() for x in ("Customer", "Tester", "Test period")] == ["Tindlewood Stationers", "Liam Doyle", "December"]
    page.goto(f"{server}#report/1")          # a note, while the page takes a decision about another alert
    rows = page.locator("details.finding")
    rows.nth(0).locator("summary").first.click()
    note = rows.nth(0).get_by_label("Note (goes into the report)")
    note.click()
    page.keyboard.type("For the developers", delay=60)
    rows.nth(0).get_by_role("button", name="Leave it open").click()
    page.locator("details.finding", has_text="Decided by a person").wait_for()
    page.wait_for_timeout(1200)
    page.reload()
    row = page.locator("details.finding", has_text="Decided by a person")
    row.locator("summary").first.click()
    assert row.get_by_label("Note (goes into the report)").input_value() == "For the developers"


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
