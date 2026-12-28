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

PORT = 8951
SHOTS = os.environ.get("SHOTS")


@pytest.fixture(scope="module")
def browser():
    with sync.sync_playwright() as p:
        try:
            b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None, args=["--lang=ja-JP"])
        except sync.Error as exc:
            pytest.skip(f"no browser: {exc}")
        yield b
        b.close()


@pytest.fixture
def server(home, request, model):
    port = PORT + int(os.environ.get("PYTEST_XDIST_WORKER", "gw0")[2:])
    if getattr(request, "param", True):
        model("qwen3.5-2b"), model("qwen3.5-4b"), model("embeddinggemma-2")
    env = dict(os.environ, GENBA_AI_HOME=str(home), LLAMA_SERVER=os.environ.get("LLAMA_SERVER", ""), PYTHONIOENCODING="utf-8")
    proc = subprocess.Popen([sys.executable, "-m", "shirubase", "--no-browser", "--port", str(port)], env=env)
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
    context = browser.new_context(viewport={"width": width, "height": height}, locale="ja-JP")
    context.add_init_script("try { localStorage.getItem('lang') || localStorage.setItem('lang', 'ja') } catch {}")  # these tests read the Japanese screens
    p = context.new_page()
    p.set_default_timeout(10000)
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
    assert not re.search(r"\b(?:me|ask|notice|state|docs|doc|folder|checks|search|people|sample|setup|models|savings|audit|settings|feature|error|why|reason|common|nav)\.[a-z_]+\b", text), (name, text)
    assert "undefined" not in text and "NaN" not in text and not re.search(r"\{\w+\}", text), name
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(SHOTS) / f"{name}.png"), full_page=True)


def button(page, name, exact=False):
    return page.get_by_role("button", name=name, exact=exact)


def ask(page, text):
    page.locator(".composer textarea").fill(text)
    page.keyboard.press("Enter")


def look_as(page, who):
    page.locator(".who select").select_option(label=who)


SALES, HR, OFFICE = "佐藤 美穂（営業部）", "人事部", "総務部"


@pytest.mark.parametrize("page", [(1280, 800), (390, 844)], indirect=True, ids=["pc", "phone"])
def test_whole_tour(page, server, tmp_path):
    size = "pc" if page.viewport_size["width"] > 500 else "phone"
    page.goto(server)
    button(page, "合うモデルを見る").click(timeout=60000)
    button(page, "このモデルを使う").first.click(timeout=60000)
    button(page, "使いはじめる").click(timeout=60000)

    # the small search model is offered on the first page
    page.get_by_text("規程について、ふだんの言葉で").wait_for()
    page.get_by_role("heading", name="意味で探す").wait_for()
    shot(page, f"{size}-01-ask")
    button(page, "使う", True).click()
    page.get_by_role("heading", name="意味で探す").wait_for(state="detached", timeout=30000)

    # an answer with the clause, and what the program knows about it
    ask(page, "出張旅費規程の第7条では、宿泊費はいくらまで？")
    card = page.locator("article.a").last
    card.get_by_text("条文と照合しました").wait_for(timeout=30000)
    assert "今日（" in card.inner_text() and "第7条（宿泊費）" in card.inner_text() and "から変わります" in card.inner_text()
    shot(page, f"{size}-02-answer")
    button(page, "役に立った").click()
    page.get_by_text("8分の削減として記録しました").wait_for()
    ask(page, "去年の12月に出張したときの、出張旅費規程の第7条の宿泊費は？")
    card = page.locator("article.a").last
    card.get_by_text("条文と照合しました").wait_for(timeout=30000)
    assert "の時点で有効だった版" in card.inner_text() and "そのあと、" in card.inner_text()
    shot(page, f"{size}-03-past")
    card.get_by_role("link", name=re.compile("出張旅費規程")).first.click()
    page.locator(".clause.on").wait_for()
    button(page, "読み取った内容を直す").wait_for(state="detached")        # not a keeper

    # documents: another department sees another list
    page.goto(server + "#docs")
    page.get_by_role("link", name="見積・契約の手引き").wait_for()
    page.get_by_text("管理担当の人だけです").wait_for()
    shot(page, f"{size}-04-docs")
    look_as(page, page.locator(".who option", has_text=HR).first.inner_text())
    page.get_by_role("link", name="人事評価・賞与の運用要領").wait_for()
    assert page.get_by_role("link", name="見積・契約の手引き").count() == 0
    keeper = page.locator(".who option", has_text=OFFICE).first.inner_text()
    look_as(page, keeper)
    button(page, "練習用のWordで試す").click()
    page.get_by_role("heading", name="駐車場利用規程").wait_for()
    assert "第3条（申請）" in page.inner_text(".book")
    button(page, "読み取った内容を直す").click()
    shot(page, f"{size}-05-edit")
    page.get_by_role("dialog").get_by_label("版", exact=True).fill("第2版")
    page.get_by_role("dialog").get_by_role("button", name="保存").click()
    page.get_by_text("第2版").first.wait_for()

    # a revision and what it touches
    page.goto(server + "#docs")
    page.get_by_role("link", name="出張旅費規程").first.click()
    page.get_by_text("この改定で見直しが必要な、ほかの規程").wait_for()
    page.get_by_text("と書いています").first.wait_for()
    assert page.locator("ins").count() and page.locator("del").count()
    shot(page, f"{size}-06-revision")
    button(page, "見直しを終えた").click()
    page.get_by_text("40分の削減として記録しました").wait_for()

    # a shared folder
    folder = tmp_path / "共有"
    folder.mkdir()
    (folder / "鍵の規程.md").write_text("# 鍵の規程\n\n文書番号：試-1\n施行日：2026年4月1日\n公開範囲：全社\n\n第1条（目的）\n鍵の扱いを定める。\n\n第2条（鍵の返却）\n鍵は、使い終わった日から7日以内に総務部へ返す。", "utf-8")
    (folder / "鍵の手順.md").write_text("# 鍵の手順\n\n文書番号：試-2\n施行日：2026年4月1日\n公開範囲：全社\n\n第1条（目的）\n鍵の扱いを定める。\n\n第2条（鍵の返却）\n鍵は、使い終わった日から10日以内に総務部へ返す。", "utf-8")
    page.goto(server + "#docs")
    page.get_by_label("フォルダーの場所").fill(str(folder))
    button(page, "このフォルダーを読む").click()
    page.get_by_text("追加 2件、更新 0件").wait_for()
    shot(page, f"{size}-07-folder")

    # contradictions
    page.goto(server + "#checks")
    page.get_by_text("AIに条文を読み比べさせる").wait_for(timeout=30000)
    shot(page, f"{size}-08-checks")
    button(page, "AIに条文を読み比べさせる").click()
    page.get_by_text("すべて読み比べました").wait_for(timeout=60000)
    card = page.locator("article.finding", has_text="鍵の返却").first
    assert card.locator("mark").count() == 2 and "「鍵の規程」は規程なので" in card.inner_text()
    shot(page, f"{size}-09-conflicts")
    card.get_by_label("メモ").fill("手順のほうを7日に直した")
    card.get_by_label("対応").select_option("fixed")
    page.get_by_text("30分の削減として記録しました").wait_for()
    page.locator(".finding.closed", has_text="鍵の返却").wait_for()
    button(page, "つながらない参照").click()
    page.get_by_text("は、改定で「").wait_for()
    shot(page, f"{size}-10-references")
    look_as(page, SALES)
    page.get_by_text("管理担当の人だけができます").count()

    for name, text in (("savings", "今月の削減効果"), ("audit", "照合番号"), ("models", "モデルの一覧"), ("settings", "見る人と部署")):
        page.goto(server + "#" + name)
        page.get_by_text(text).first.wait_for()
        page.wait_for_timeout(300)
        shot(page, f"{size}-11-{name}")

    # the other two languages, same screens
    look_as(page, keeper)
    for code in ("zh", "en"):
        page.get_by_label(re.compile("表示する言語|显示语言|Language")).first.select_option(code)
        for name in ("ask", "docs", "docs/3", "checks", "savings", "audit", "settings"):
            page.goto(server + "#" + name)
            page.wait_for_timeout(500)
            shot(page, f"{size}-{code}-{name.replace('/', '-')}")
        ask_page = server + "#ask"
        page.goto(ask_page)
        ask(page, "出張旅費規程の第7条では、宿泊費はいくらまで？")
        page.locator("article.a .note.ok").last.wait_for(timeout=30000)
        assert page.locator("article.a .notice", has_text=re.compile("変わ|变更|Changes")).count() == 1
        shot(page, f"{size}-{code}-answer")
        page.reload()


@pytest.mark.parametrize("server", [False], indirect=True)
def test_without_ai(page, server):
    page.goto(server)
    button(page, "AIなしで始める").click(timeout=60000)
    page.get_by_text("規程について、ふだんの言葉で").wait_for()
    ask(page, "宿泊費の上限は？")
    page.get_by_text("AIを使わずに、質問に近い条文を").wait_for()
    assert "第7条（宿泊費）" in page.locator("article.a").inner_text() and "言葉の一致で探しました" in page.locator("article.a").inner_text()
    shot(page, "pc-20-no-ai")
    page.goto(server + "#checks")
    page.get_by_text("食い違いとは限りません").wait_for()
    shot(page, "pc-21-suspicions")
    page.goto(server + "#settings")
    page.get_by_text("「AIを使わない」設定のため").wait_for()
    with page.expect_event("load"):
        button(page, "見本を削除する").click()
    page.get_by_role("button", name="見本を入れ直す").wait_for()
    page.goto(server + "#docs")
    page.get_by_text("規程がまだありません").wait_for()
    shot(page, "pc-22-empty")
    page.goto(server + "#ask")
    ask(page, "宿泊費の上限は？")
    page.locator("article.a .note, article.a .body").first.wait_for()
    page.wait_for_timeout(500)
    shot(page, "pc-23-nothing")
    page.goto(server + "#settings")
    button(page, "すべて消して、最初に戻す").click()
    with page.expect_event("load"):         # the page starts again by itself
        page.get_by_role("dialog").get_by_role("button", name="すべて消して").click()
    page.get_by_text("見る人と部署").wait_for()
    page.goto(server + "#docs")
    page.get_by_role("link", name="出張旅費規程").first.wait_for()


def test_the_next_note_can_be_written_while_the_one_before_is_saved(page, server):
    start_without_ai(page, server)
    page.locator(".who select").wait_for()
    look_as(page, page.locator(".who option", has_text=OFFICE).first.inner_text())
    page.goto(server + "#checks")
    notes = page.locator("article.finding input")
    notes.nth(1).wait_for()
    notes.nth(0).fill("一つ目のメモ")
    notes.nth(1).click()
    page.keyboard.type("二つ目のメモです", delay=110)
    assert notes.nth(1).input_value() == "二つ目のメモです"
    page.keyboard.press("Enter")          # saved; now the page may be drawn anew
    page.wait_for_timeout(2000)
    page.reload()
    notes.nth(1).wait_for()
    assert [notes.nth(n).input_value() for n in (0, 1)] == ["一つ目のメモ", "二つ目のメモです"]


SLOW = """{ const real = window.fetch; window.delay = 0;          // a PC on which every save takes a moment
  window.fetch = async (url, o) => { if (o?.method && o.method !== "GET") await new Promise((r) => setTimeout(r, window.delay)); return real(url, o); }; }"""


def instead(page, field, text, delay=120):
    """Clicks into the field and writes something else, as a person does."""
    field.click()
    page.keyboard.press("Control+A")
    page.keyboard.type(text, delay=delay)


@pytest.mark.parametrize("server", [False], indirect=True)
def test_what_is_being_typed_is_never_lost(page, server):
    """The note on one finding is written while another one is saved."""
    page.add_init_script(SLOW)
    page.goto(server)
    button(page, "AIなしで始める").click(timeout=60000)
    page.locator("nav.nav").wait_for()
    look_as(page, page.locator(".who option", has_text=OFFICE).first.inner_text())
    page.goto(server + "#checks")
    cards = page.locator("article.finding")
    cards.nth(2).wait_for()
    titles = [cards.nth(n).inner_text().split("\n")[1] for n in range(3)]
    page.evaluate("delay = 600")
    cards.nth(1).get_by_label("メモ").fill("一つ目のメモ")
    third = cards.nth(2).get_by_label("メモ")
    instead(page, third, "二つ目のメモを入力", 130)
    assert third.input_value() == "二つ目のメモを入力" and third.evaluate("(x) => x === document.activeElement")
    cards.nth(0).locator("select").select_option("fine")          # its card goes to the end of the list
    note = page.locator("article.finding", has_text=titles[2]).first.get_by_label("メモ") if titles.count(titles[2]) == 1 else cards.nth(1).get_by_label("メモ")
    instead(page, note, "状態のあとに書いたメモ", 150)
    page.wait_for_timeout(1500)
    assert page.evaluate("document.activeElement.value") == "状態のあとに書いたメモ"
    page.locator("h2").first.click()
    page.wait_for_timeout(1500)
    me = page.locator(".who select").input_value()
    notes = {f["note"]: f["state"] for f in page.request.get(f"{server}api/checks?me={me}").json()["findings"]}
    assert {"一つ目のメモ", "状態のあとに書いたメモ"} <= set(notes) and "fine" in notes.values()
    assert "closed" in cards.last.get_attribute("class")

    page.goto(server + "#settings")
    people = page.locator("section.panel", has=page.get_by_role("heading", name="見る人と部署"))
    name, words = people.locator("input[type=text]").first, page.locator(".field textarea")
    words.fill("社外秘の案件名")
    name.fill("架空 一郎")
    people.locator("input[type=text]").nth(1).fill("総務部")
    button(page, "追加").click()
    instead(page, name, "架空 二郎", 160)
    people.get_by_text("架空 一郎").wait_for()
    assert (name.input_value(), words.input_value()) == ("架空 二郎", "社外秘の案件名")
    assert page.locator(".who option", has_text="架空 一郎").count() == 1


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
