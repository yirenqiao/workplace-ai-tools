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

PORT = 8961
SHOTS = os.environ.get("SHOTS")
SAMPLES = Path(__file__).resolve().parents[1] / "invoicelantern" / "sample_data"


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
    env = dict(os.environ, GENBA_AI_HOME=str(home), LLAMA_SERVER=os.environ.get("LLAMA_SERVER", ""), PYTHONIOENCODING="utf-8")
    if "samples" not in request.fixturenames:          # these tests need no pictures: nothing is read in the background
        env.pop("INVOICELANTERN_MODELS", None)
    proc = subprocess.Popen([sys.executable, "-m", "invoicelantern", "--no-browser", "--port", str(port)], env=env)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(400):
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
    p.set_default_timeout(20000)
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
    assert not re.search(r"\b(?:state|sample|papers|paper|type|field|short|finding|why|proof|todo|mail|out|vendors|own|reading|ai|setup|models|savings|audit|settings|feature|error|reason|common|nav|ask|match|bank|proof|col)\.[a-z_]{3,}\b", text), (name, text)
    assert "undefined" not in text and "NaN" not in text and "[object" not in text, name
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(SHOTS) / f"{name}.png"), full_page=True)


def button(page, name, exact=False):
    return page.get_by_role("button", name=name, exact=exact)


def go(page, name):
    page.locator(".nav a", has_text=name).first.click()
    page.locator(".top h1", has_text=name).wait_for()


def save(page, card, tmp_path):
    with page.expect_download() as d:
        page.locator(".files > div", has_text=card).get_by_role("button").click()
    path = tmp_path / d.value.suggested_filename
    d.value.save_as(path)
    return path


def row(page, name):
    return page.locator("table.papers tr", has_text=name)


@pytest.mark.parametrize("page", [(1280, 800), (390, 844)], indirect=True, ids=["pc", "phone"])
def test_whole_tour(samples, page, server, tmp_path):
    size = "pc" if page.viewport_size["width"] > 500 else "phone"
    page.goto(server)
    button(page, "See the suggested model").click(timeout=60000)
    button(page, "Use this model").first.click(timeout=60000)
    button(page, "Open the app").click(timeout=60000)

    # 17 files, 19 papers
    page.get_by_text("All 19").wait_for()
    page.locator(".tile", has_text="Finished").wait_for()
    looks = int(page.locator(".tile b").first.inner_text())
    assert looks == len(page.request.get(f"{server}api/todo").json()) > 3
    shot(page, f"{size}-01-papers")
    page.locator(".seg button", has_text="Warnings").click()
    row(page, "scan_001").wait_for(state="detached")
    assert row(page, "Quillmere").count() == 3
    button(page, "All 19").click()

    # a digit that was repaired by the sums
    row(page, "scan_003.jpg").get_by_role("link").click()
    page.get_by_text("but then the sums are wrong. This is the value that makes them right.").first.wait_for()
    assert button(page, "Finish", exact=True).is_disabled()
    shot(page, f"{size}-02-repaired")
    while button(page, "That is right").count():
        n = button(page, "That is right").count()
        button(page, "That is right").first.click()
        until(page, f"[...document.querySelectorAll('button')].filter((x) => x.textContent === 'That is right').length < {n}")
    button(page, "Finish", exact=True).click()
    page.get_by_text("Finished", exact=True).first.wait_for()
    until(page, "document.querySelectorAll('.shut').length > 3 && document.body.innerText.includes('Edit again')")
    button(page, "Edit again").click()
    until(page, "!document.querySelector('.shut')")
    page.get_by_label("Number", exact=True).fill("FE-999")
    page.get_by_label("Number", exact=True).press("Tab")
    until(page, "document.querySelector('.fields')?.innerText.includes('confirmed by you')")
    # the click on the paper gives back what stands there
    page.get_by_label("Number", exact=True).focus()
    page.locator(".piece[title*='FE-0594']").first.click()
    until(page, "[...document.querySelectorAll('input')].some((x) => x.value === 'FE-0594')")
    # a wrong amount is noticed at once: 20% of 824.10 is 164.82
    page.get_by_label("VAT Tax", exact=True).fill("160.00")
    page.get_by_label("VAT Tax", exact=True).press("Tab")
    page.get_by_text("It should be £164.82. The difference is £4.82.").wait_for()
    page.get_by_label("VAT Tax", exact=True).fill("164.82")
    page.get_by_label("VAT Tax", exact=True).press("Tab")
    page.get_by_role("heading", name="Noticed").wait_for(state="detached")
    # one line more, and away with it again
    page.get_by_label("4 Item").fill("Discount")
    page.get_by_label("4 Item").press("Tab")
    page.get_by_label("4 Amount").fill("-5.00")
    page.get_by_label("4 Amount").press("Tab")
    page.get_by_text("Either a line was missed or the document is wrong.").wait_for()
    button(page, "4 Delete").click()
    page.get_by_text("Either a line was missed or the document is wrong.").wait_for(state="detached")
    # the expense category
    button(page, "Suggest").click()
    until(page, "[...document.querySelectorAll('input[list=accounts]')].some((x) => x.value)", timeout=60)
    page.go_back()

    # another bank account than last month: nothing goes on before a person has called
    row(page, "Quillmere_2026-12.pdf").get_by_role("link").click()
    page.get_by_role("heading", name="Stop: another bank account than last time").wait_for()
    page.get_by_text("Do not use the number on this document").wait_for()
    shot(page, f"{size}-03-account")
    button(page, "Finish", exact=True).click()
    page.locator("#toast.on", has_text="has changed").wait_for()
    button(page, "Confirmed by phone").click()
    page.locator("#toast.on", has_text="Write down who").wait_for()
    page.get_by_label("Who confirmed it, and when?").fill("J. Larch, by phone, 21 December")
    button(page, "Confirmed by phone").click()
    page.get_by_text("The bank account is new (…0264 instead of …7735). Confirmed: J. Larch").wait_for()
    page.get_by_role("link", name="See the other one").first.click()
    until(page, "document.body.innerText.includes('Quillmere_2026-11.pdf')")
    page.get_by_text("This is the first account that the program sees of this supplier.").wait_for()

    # order, delivery note and invoice
    go(page, "Documents")
    row(page, "Northmere_NP-30418.pdf").get_by_role("link").click()
    page.get_by_text("80 are billed, but only 64 were delivered.").wait_for()
    page.get_by_text("billed at £7.95, ordered at £7.45. That is £40.00 too much for this line.").wait_for()
    page.get_by_text("(£45.00) is billed, but does not stand on the order.").wait_for()
    assert page.locator(".match tbody tr:not(.about)").count() == 5 and page.locator(".match td.wrong").count() == 3
    assert "All lines compared (5). Lines that do not fit: 2." in page.locator("[data-part=match] [data-state=bad]").inner_text()
    page.locator("details.letter summary").click()
    button(page, "Let the AI polish it").click()
    page.get_by_text("Figures, dates and numbers are the same as in the draft.").wait_for(timeout=60000)
    shot(page, f"{size}-04-compared")

    # two days are possible, and several dollars
    go(page, "Documents")
    row(page, "Merrow_Spares").get_by_role("link").click()
    button(page, "4 Dec 2026").or_(button(page, "4 December 2026")).first.click()
    until(page, "[...document.querySelectorAll('input[type=date]')].some((x) => x.value === '2026-12-04')")
    button(page, "NZD", exact=True).click()
    until(page, "document.querySelector('[data-at=\"currency currency\"]').value === 'NZD'")
    button(page, "Let the AI look for what is missing").click()
    page.get_by_text("The AI found nothing either").or_(page.get_by_text("There is nothing to look for")).or_(page.get_by_text("Suggested by the AI")).first.wait_for(timeout=60000)

    # only what is uncertain, one after the other
    go(page, "Only what matters")
    total = len(page.request.get(f"{server}api/todo").json())
    page.get_by_text(f"1 of {total}").wait_for()
    until(page, "document.querySelector('.shot img').naturalWidth > 50")
    shot(page, f"{size}-05-look")
    page.keyboard.press("Enter")
    for n in range(2, total):
        page.get_by_text(f"{n} of {total}").wait_for()
        button(page, "That is right").click()
    page.get_by_text(f"{total} of {total}").wait_for()
    button(page, "Later").click()
    page.get_by_text("1 left for later").wait_for()
    button(page, "Look at the rest").click()
    page.get_by_text("1 of 1").wait_for()
    button(page, "That is right").click()
    page.get_by_text("All seen").wait_for()

    # finishing in one go leaves out what has a warning
    page.get_by_role("link", name="Documents").last.click()
    button(page, "without warnings").click()
    page.locator("#toast.on", has_text="finished").wait_for()
    button(page, "Finished", exact=False).last.click()
    row(page, "scan_004.jpg").wait_for(state="detached")
    assert row(page, "Quillmere").count() == 0 and row(page, "IMG_0420.jpg").count() == 1

    # strange files, one that is fine, and a photo that is read while the page is open
    button(page, "All 19").click()
    good, photo = ((SAMPLES / "files" / n).read_bytes() for n in ("Pellbrook_Design_2026-19.pdf", "IMG_0420.jpg"))
    page.locator("input[type=file]").set_input_files([{"name": "table.xlsx", "mimeType": "application/octet-stream", "buffer": b"no"}, {"name": "broken.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-no"}, {"name": "december.pdf", "mimeType": "application/pdf", "buffer": good}, {"name": "lunch.jpg", "mimeType": "image/jpeg", "buffer": photo}])
    page.get_by_text("table.xlsx: ").wait_for()
    row(page, "december.pdf").get_by_text("check this").wait_for(timeout=60000)          # the same paper came before
    row(page, "lunch.jpg").get_by_text("came twice").wait_for(timeout=400000)
    row(page, "broken.pdf").get_by_text("not readable").wait_for()
    shot(page, f"{size}-06-more")
    row(page, "december.pdf").get_by_role("link").click()
    page.get_by_text("Do not pay twice.").wait_for()
    button(page, "Delete", exact=True).last.click()
    page.locator("dialog").get_by_role("button", name="Delete").click()
    page.locator(".tile").first.wait_for()
    row(page, "december.pdf").wait_for(state="detached")

    # handing on
    go(page, "Hand on")
    page.get_by_text("documents", exact=False).first.wait_for()
    shot(page, f"{size}-07-out")
    import openpyxl
    book = openpyxl.load_workbook(save(page, "Excel (documents and lines)", tmp_path))
    assert "Ferndale Electrical" in [c.value for c in book["Documents"]["C"]] and "Quillmere Logistics Ltd" not in [c.value for c in book["Documents"]["C"]]
    page.get_by_label("Which documents", exact=True).select_option("all")
    page.get_by_label("Month", exact=True).select_option("2026-12")
    assert "Quillmere Logistics Ltd" in save(page, "CSV (one row per document)", tmp_path).read_text("utf-8-sig")
    assert "Pallet delivery" in save(page, "CSV (one row per line)", tmp_path).read_text("utf-8-sig")
    assert "QL-26127,18/12/2026,17/01/2027" in save(page, "Xero", tmp_path).read_text("utf-8-sig")
    assert save(page, "QuickBooks", tmp_path).read_text("utf-8-sig").startswith("Bill No,") and "\nPC,TINDLEWO," in save(page, "Sage 50", tmp_path).read_text("utf-8-sig").replace("\r", "")
    import zipfile
    with zipfile.ZipFile(save(page, "Archive (ZIP)", tmp_path)) as z:
        assert "2026-12/2026-12-18_Quillmere-Logistics-Ltd_736.80-GBP.pdf" in z.namelist() and "Index.xlsx" in z.namelist()

    # what is remembered
    go(page, "Known suppliers")
    page.get_by_text("Hollowbrook Café").first.wait_for()
    shot(page, f"{size}-08-suppliers")
    button(page, "Hollowbrook Café Forget").click()
    page.locator("dialog").get_by_role("button", name="Forget").click()
    button(page, "Hollowbrook Café Forget").wait_for(state="detached")

    for name, wait in (("Savings", "entered"), ("Usage log", "letter"), ("Models", "Qwen"), ("Settings", "Names of your company")):
        go(page, name)
        page.get_by_text(wait).first.wait_for()
        shot(page, f"{size}-09-{name}")
    page.get_by_label("Our country").select_option("GB")
    page.get_by_text("Saved").first.wait_for()
    page.get_by_label("Names of your company").fill("Another Company Ltd")
    page.get_by_label("Names of your company").press("Tab")
    until(page, "document.querySelector('#toast.on')")
    go(page, "Documents")
    page.get_by_text("addressed to someone else").first.wait_for()
    go(page, "Settings")
    assert page.get_by_label("Our country").input_value() == "GB"
    button(page, "Remove the sample").click()
    button(page, "Remove the sample").wait_for(state="detached")
    go(page, "Documents")
    page.locator(".tile").first.wait_for()
    assert row(page, "Quillmere").count() == 0


SAY = {"ja": {"skip": "AIなし", "finish": "済みにする"}, "zh": {"skip": "不用AI|不使用AI", "finish": "完成"}}


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_other_languages(samples, page, server, lang):
    """The screen in Japanese and in Chinese: every page, and the main thing once. The papers and what was read from them stay English."""
    page.add_init_script(f"localStorage.setItem('lang', '{lang}')")          # before the page starts: it stores the language itself
    page.goto(server)
    page.get_by_role("button", name=re.compile(SAY[lang]["skip"], re.I)).first.click(timeout=60000)
    until(page, "document.querySelectorAll('table.papers tbody tr').length === 19 && !document.querySelector('.tag.plain')", timeout=60)
    shot(page, f"{lang}-01-papers")
    for name in ("todo", "out", "vendors", "savings", "settings"):
        page.goto(f"{server}#{name}")
        page.wait_for_timeout(500)
        shot(page, f"{lang}-02-{name}")
    for name in ("scan_002.jpg", "Northmere_NP-30418.pdf", "Quillmere_2026-12.pdf"):
        page.goto(f"{server}#papers")
        row(page, name).get_by_role("link").click()
        page.locator(".sheet img").wait_for()
        page.locator("details.letter").evaluate_all("(x) => x.forEach((d) => { d.open = true; })")
        shot(page, f"{lang}-03-{name[:8]}")
    page.locator(".stop h2").wait_for()
    page.locator("[data-at=bank_ok]").fill("J. Larch, 21/12")
    page.locator(".stop button").click()
    page.locator(".stop").wait_for(state="detached")
    page.locator("button.primary", has_text=SAY[lang]["finish"]).click()
    page.locator(".shut").first.wait_for()
    number = page.url.split("/")[-1]
    assert page.request.get(f"{server}api/papers/{number}").json()["done"]


@pytest.fixture
def paper(page, server):
    """One paper that needs no reading models, on a PC where every save takes a moment."""
    start_without_ai(page, server)
    row(page, "Quillmere_2026-12.pdf").get_by_text("check this").wait_for(timeout=60000)
    row(page, "Quillmere_2026-12.pdf").get_by_role("link").click()
    page.locator(".sheet img").wait_for()
    page.evaluate("puts.length = 0, delay = 600")
    number = page.url.split("/")[-1]
    page.stored = lambda: page.request.get(f"{server}api/papers/{number}").json()
    page.field = lambda at: page.locator(f'[data-at="{at}"]')
    page.settled = lambda: page.wait_for_timeout(1500)
    return page


def test_typing_goes_on_while_the_field_before_is_saved(paper):
    paper.field("number number").fill("T-1")
    paper.field("recipient recipient").click()          # leaves the number: its save begins
    paper.keyboard.press("Control+A")
    paper.keyboard.type("Invented Trading Ltd", delay=100)          # the answer arrives in the middle of this
    assert paper.field("recipient recipient").input_value() == "Invented Trading Ltd"
    paper.field("total total").click()
    paper.settled()
    paper.keyboard.type("1")          # everything was selected or not: the caret is where it was, nothing is doubled
    fields = paper.stored()["record"]["fields"]
    assert (fields["number"]["value"], fields["recipient"]["value"]) == ("T-1", "Invented Trading Ltd")


def test_what_is_selected_stays_selected(paper):
    paper.field("number number").fill("T-2")
    paper.field("recipient recipient").click()
    paper.keyboard.press("Control+A")
    paper.settled()          # drawn anew before the first letter
    paper.keyboard.type("Invented Works")
    assert paper.field("recipient recipient").input_value() == "Invented Works"


def test_letters_of_an_input_method_are_not_cut_off_in_the_middle(paper):
    paper.field("number number").fill("T-3")
    box = paper.field("recipient recipient")
    box.click()
    paper.keyboard.press("Control+A")
    cdp = paper.context.new_cdp_session(paper)
    cdp.send("Input.imeSetComposition", {"text": "かくう", "selectionStart": 3, "selectionEnd": 3})          # typed, not yet turned into kanji
    paper.settled()
    assert box.input_value() == "かくう" and box.evaluate("(x) => x === document.activeElement")
    cdp.send("Input.insertText", {"text": "架空"})
    assert box.input_value() == "架空"


def test_a_date_can_be_typed(paper):
    paper.evaluate("delay = 20")          # a quick save makes no difference
    date = paper.field("date date")
    type_date(paper, date, 2026, 11, 5)
    assert date.input_value() == "2026-11-05" and paper.evaluate("puts.length") == 0          # not every digit is a date of its own
    paper.field("number number").click()
    paper.settled()
    assert paper.stored()["record"]["fields"]["date"]["value"] == "2026-11-05" and paper.evaluate("puts.length") == 1
    date.evaluate("(x) => { x.focus(); x.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true })); x.value = '2026-11-30'; for (const e of ['input', 'change']) x.dispatchEvent(new Event(e, { bubbles: true })); }")
    paper.settled()          # chosen from the calendar: saved at once
    assert paper.stored()["record"]["fields"]["date"]["value"] == "2026-11-30"


def test_a_line_is_typed_with_the_tab_key(paper):
    n = len(paper.stored()["record"]["items"])
    first = paper.locator("table.items tbody tr").last.locator("[data-at]").first
    at = first.get_attribute("data-at").split(" ")[0]
    first.click()
    for text in ("Packing", "3", "box", "12.00", "36.00"):          # Tab saves the line, and the next cell is filled in while that goes on
        paper.keyboard.type(text, delay=70)
        paper.keyboard.press("Tab")
    paper.wait_for_timeout(4500)
    items = paper.stored()["record"]["items"]
    cells = items[-1]["cells"]
    assert len(items) == n + 1 and [cells[k]["value"] for k in ("name", "qty", "unit", "price", "amount")] == ["Packing", 3, "box", 1200, 3600]
    rate = paper.field(f"{at} rate")
    rate.focus()
    paper.keyboard.press("ArrowDown")
    paper.settled()
    assert rate.evaluate("(x) => x === document.activeElement")          # not the same column of the first line


def test_a_click_right_after_typing_is_not_lost(paper):
    paper.evaluate("delay = 60")
    paper.field("account").click()
    paper.keyboard.type("Freight")
    paper.field("bank_ok").fill("J. Larch")
    button(paper, "Confirmed by phone").click(delay=180)          # the answer to the save before arrives while the button is down
    paper.locator(".stop").wait_for(state="detached")
    paper.field("number number").fill("T-5")
    button(paper, "Finish", exact=True).click(delay=180)
    button(paper, "Edit again").wait_for()
    stored = paper.stored()
    assert stored["done"] and stored["account"] == "Freight" and stored["record"]["fields"]["number"]["value"] == "T-5"          # saved first, finished afterwards


def test_enter_does_not_end_the_typing(paper):
    paper.field("account").fill("Fre")
    paper.keyboard.press("Enter")          # saves, and one goes on typing
    paper.keyboard.type("ight", delay=150)
    paper.field("number number").click()
    paper.settled()
    assert paper.field("account").input_value() == "Freight" == paper.stored()["account"]


def test_a_save_that_fails_takes_nothing_with_it(paper):
    paper.route("**/api/papers/*", lambda r: r.fulfill(status=400, json={"error": {"code": "bad_input", "params": {"field": "x"}}}) if r.request.method == "PUT" and "T-6" in r.request.post_data else r.continue_())
    paper.field("number number").fill("T-6")
    paper.field("recipient recipient").click()
    paper.keyboard.press("Control+A")
    paper.keyboard.type("Invented Goods", delay=250)
    paper.locator("#toast.on").wait_for()
    paper.field("account").click()
    paper.settled()
    assert paper.stored()["record"]["fields"]["recipient"]["value"] == "Invented Goods" and paper.field("recipient recipient").input_value() == "Invented Goods"


def test_a_letter_that_was_rewritten_stays(paper):
    paper.field("reg_no reg_no").fill("GB999015378")          # its check digits are wrong: something to write about
    paper.field("account").click()
    paper.locator("details.letter summary").click()
    letter = paper.locator("details.letter textarea")
    letter.fill("A text of my own.")
    paper.field("account").fill("Freight")
    paper.field("account").blur()
    paper.settled()
    assert letter.input_value() == "A text of my own." and letter.is_visible()


def test_enter_pressed_twice_passes_over_nothing(paper):
    base = paper.url.split("#")[0]
    paper.goto(f"{base}#papers")
    row(paper, "Merrow_Spares").get_by_text("to look at").wait_for(timeout=60000)
    paper.goto(f"{base}#todo")
    count = paper.locator("form.look .muted", has_text=" of ")
    count.wait_for()
    paper.evaluate("puts.length = 0, delay = 400")
    first = int(count.inner_text().split(" of ")[0])
    paper.locator("[data-k]").first.evaluate("(x) => { if (x.type === 'date') x.value = '2026-12-04'; else if (x.tagName === 'SELECT' && !x.value) x.value = 'NZD'; x.focus(); }")
    paper.keyboard.press("Enter")
    paper.wait_for_timeout(80)
    paper.keyboard.press("Enter")
    paper.settled()
    assert count.inner_text().startswith(f"{first + 1} of ") and paper.evaluate("puts.length") == 1


def test_without_the_reading_models(page, home):
    """Nothing is downloaded without being asked. PDFs that carry their letters are read all the same."""
    port = PORT + 10 + int(os.environ.get("PYTEST_XDIST_WORKER", "gw0")[2:])
    env = {k: v for k, v in os.environ.items() if k != "INVOICELANTERN_MODELS"} | {"GENBA_AI_HOME": str(home), "HF_ENDPOINT": "http://127.0.0.1:9", "PYTHONIOENCODING": "utf-8"}
    proc = subprocess.Popen([sys.executable, "-m", "invoicelantern", "--no-browser", "--port", str(port)], env=env)
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for _ in range(400):
            try:
                opener.open(f"http://127.0.0.1:{port}/", timeout=1)
                break
            except OSError:
                time.sleep(0.2)
        page.goto(f"http://127.0.0.1:{port}/")
        page.get_by_role("button", name=re.compile("without AI")).first.click(timeout=60000)
        page.get_by_role("heading", name="The part that reads letters").wait_for()
        row(page, "Quillmere_2026-12.pdf").get_by_text("check this").wait_for(timeout=60000)
        assert row(page, "scan_001.jpg").get_by_text("waiting").count() == 1
        shot(page, "none-01-papers")
        button(page, "Download").click()          # this address does not answer: it says so and nothing breaks
        page.locator(".note.bad").wait_for(timeout=60000)
        shot(page, "none-02-failed")
    finally:
        proc.terminate()
        proc.wait(60)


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
