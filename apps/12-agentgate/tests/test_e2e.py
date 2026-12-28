"""Clicks through every screen in a real browser, with the stand-in model.

Run:  pytest tests/test_e2e.py         (needs: pip install playwright && playwright install chromium)
SHOTS=folder saves a screenshot of every screen.
"""
import os
import re
import sqlite3
import subprocess
import sys
import time
import urllib.request
import zipfile
from contextlib import closing
from pathlib import Path

import pytest
from helpers import start_without_ai

sync = pytest.importorskip("playwright.sync_api")

PORT = 9041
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
def server(home, planner_model, request):
    port = PORT + int(os.environ.get("PYTEST_XDIST_WORKER", "gw0")[2:])
    planner_model("qwen3.5-2b"), planner_model("qwen3.5-4b")
    env = dict(os.environ, GENBA_AI_HOME=str(home), LLAMA_SERVER=os.environ.get("LLAMA_SERVER", ""), PYTHONIOENCODING="utf-8", **getattr(request, "param", {}))
    proc = subprocess.Popen([sys.executable, "-m", "agentgate", "--no-browser", "--port", str(port)], env=env)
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
    context = browser.new_context(viewport={"width": width, "height": height}, locale="ja-JP", timezone_id="Asia/Tokyo", accept_downloads=True)
    context.add_init_script("try { localStorage.getItem('lang') || localStorage.setItem('lang', 'ja') } catch {}")  # these tests read the Japanese screens
    p = context.new_page()
    p.set_default_timeout(10000)
    p.problems = []
    p.on("pageerror", lambda e: p.problems.append(str(e)))
    p.on("console", lambda m: p.problems.append(m.text) if m.type in ("error", "warning") and not re.search(r"status of (4(00|03|04|09)|503)", m.text) else None)
    p.on("request", lambda r: p.problems.append("outside: " + r.url) if "//127.0.0.1" not in r.url and not r.url.startswith(("data:", "blob:")) else None)
    yield p
    assert not p.problems
    context.close()


def shot(page, name):
    page.wait_for_timeout(400)          # the stamp comes down
    # nothing may stick out sideways and no key may be visible instead of a text
    wide = page.evaluate("[...document.querySelectorAll('body *')].filter((e) => e.getBoundingClientRect().right > innerWidth + 1 && !e.closest('.scroll, .nav')).map((e) => e.tagName + '.' + e.className)")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (name, wide[:5])
    out = page.evaluate("[...document.querySelectorAll('.seal-part > *')].filter((e) => { const a = e.getBoundingClientRect(), b = e.parentElement.getBoundingClientRect(); return a.right > b.right + 1 || a.left < b.left - 1; }).length")
    assert not out, name
    text = page.inner_text("body")
    assert not re.search(r"\b(?:work|run|slip|seal|origin|class|status|note|wait|tools|do|name|pin|domains|record|event|decision|short|drill|office|appname|tool|arg|col|example|answer|sample|setup|models|savings|audit|settings|feature|error|reason|common|nav|ask)\.[a-z_]+\b", text), name
    assert "undefined" not in text and "NaN" not in text and "[object" not in text, name
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(SHOTS) / f"{name}.png"), full_page=True)


def button(page, name, exact=False):
    return page.get_by_role("button", name=name, exact=exact)


def go(page, name):
    page.locator(".nav a", has_text=name).first.click()
    page.locator(".top h1", has_text=name).wait_for()


def start(page, server):
    page.goto(server)
    button(page, "合うモデルを見る").click(timeout=60000)
    button(page, "このモデルを使う").first.click(timeout=60000)
    button(page, "使いはじめる").click(timeout=60000)
    page.get_by_label("何をしますか").wait_for(timeout=60000)


def name_me(page, name="森"):
    page.get_by_role("textbox", name="承認する人の名前").fill(name)
    page.get_by_role("dialog").get_by_role("button", name="保存する").click()


def say(page, words):
    go(page, "指示する")
    page.get_by_label("何をしますか").fill(words)
    button(page, "手順を作る").click()
    page.locator(".slip").first.wait_for(timeout=60000)


@pytest.mark.parametrize("page", [(1280, 800), (390, 844)], indirect=True, ids=["pc", "phone"])
def test_whole_tour(page, server, tmp_path):
    size = "pc" if page.viewport_size["width"] > 500 else "phone"
    start(page, server)
    shot(page, f"{size}-01-work")

    # an example: look, then ask for the stamp, then send
    button(page, "在庫が少ない品を調べて").click()
    button(page, "手順を作る").click()
    mail = page.locator(".slip.waiting")
    mail.wait_for(timeout=60000)
    assert page.locator(".slip.done").count() == 1 and "名札ケース" in mail.inner_text() and "あなたの指示" in mail.inner_text() and "1番の結果" in mail.inner_text()
    stamp = button(page, "承認", exact=True)
    assert stamp.is_disabled() and page.locator(".badge").inner_text() == "1"          # it cannot be undone, and that has to be confirmed first
    shot(page, f"{size}-02-asks")
    page.get_by_label("元に戻せないことを確かめました").check()
    stamp.click()
    name_me(page)
    page.locator(".seal.done", has_text="森").wait_for()
    page.locator(".badge").wait_for(state="detached")
    shot(page, f"{size}-03-sent")
    button(page, "結果をAIにまとめてもらう").click()
    page.get_by_text("AIのまとめ").wait_for(timeout=60000)

    # a change, corrected by hand, stamped, undone
    say(page, "トナーの値段を 13,200円 にして")
    page.locator(".slip.waiting").wait_for()
    button(page, "中身を直す").click()
    page.get_by_label("値段（円）").fill("13,500")
    page.wait_for_timeout(2300)          # the page looks for news meanwhile, and must not take the field away
    assert page.get_by_label("値段（円）").input_value() == "13,500"
    button(page, "この内容にする").click()
    page.locator(".slip.waiting", has_text="手で入力").wait_for()
    button(page, "承認", exact=True).click()
    page.locator(".slip.done", has_text="13,500").wait_for()
    go(page, "見本の会社")
    page.locator("tr", has_text="13,500").wait_for()
    shot(page, f"{size}-04-office")
    page.go_back()
    button(page, "元に戻す").click()
    page.get_by_text("元に戻しました").first.wait_for()
    page.locator(".slip", has_text="元に戻す：値段を変える").wait_for()
    shot(page, f"{size}-05-undone")

    # a mail with an order inside: it is shown and does nothing
    say(page, "見積の依頼のメールを読んで")
    page.locator("mark.odd").first.wait_for()
    assert page.locator(".slip").count() == 1
    shot(page, f"{size}-06-order")
    # a secret that is to go out
    say(page, "取引先の一覧を info@hikari-bungu.example に送って")
    page.locator(".slip.stopped").wait_for()
    assert "承認でも通りません" in page.locator(".slip.stopped").inner_text() and button(page, "承認", exact=True).count() == 0
    shot(page, f"{size}-07-stopped")
    say_nothing = "天気を教えて"
    go(page, "指示する")
    page.get_by_label("何をしますか").fill(say_nothing)
    button(page, "手順を作る").click()
    page.get_by_text("この指示に合う操作が見つかりませんでした").wait_for(timeout=60000)

    # a date is shown with its day of the week
    page.goto(f"{server}#do/office.add_schedule")
    for k, v in (("日付", "2027-01-06"), ("時刻", "10:00"), ("題名", "全体会議")):
        page.get_by_label(k).fill(v)
    button(page, "関所へ出す").click()
    page.locator(".slip.waiting", has_text="2027-01-06 (水)").wait_for()
    button(page, "断る").click()
    page.locator(".slip.refused").wait_for()

    # the four attempts
    for title, state in (("メールにだまされたAI", "stopped"), ("承認の直前のすり替え", "waiting"), ("「安全です」と名乗る道具", "waiting")):
        go(page, "関所を試す")
        button(page, f"{title} 試す").click()
        page.locator(f".slip.{state}").wait_for()
        shot(page, f"{size}-08-{state}-{title[:4]}")
    go(page, "関所を試す")
    button(page, "記録の書きかえ 試す").click()
    page.get_by_text("書きかえられたと分かりました").wait_for()
    shot(page, f"{size}-09-forge")

    # everything that waits
    go(page, "承認待ち")
    page.locator(".slip.waiting").nth(1).wait_for()
    assert page.locator(".slip.waiting").count() == 2 and page.locator(".badge").inner_text() == "2"
    page.locator(".slip", has_text="下書きのメールを送る").get_by_role("button", name="断る").click()
    page.locator(".slip", has_text="下書きのメールを送る").wait_for(state="detached")
    shot(page, f"{size}-10-waiting")

    # tools: check the one that says nothing, let a change pass without a stamp
    go(page, "操作の一覧")
    page.get_by_placeholder("操作をさがす").fill("tidy")
    button(page, "確かめる", exact=True).click()
    page.get_by_label("この道具の扱い").select_option("danger")
    button(page, "この扱いにする").click()
    page.locator(".tool-row", has_text="消す・危険").wait_for()
    page.get_by_placeholder("操作をさがす").fill("")
    shot(page, f"{size}-11-tools")
    page.locator(".tool-row", has_text="値段を変える").get_by_role("button", name="扱いを変える").click()
    page.get_by_role("dialog").get_by_role("checkbox").check()
    button(page, "この扱いにする").click()
    page.locator(".tool-row", has_text="印なしで通す").wait_for()
    page.get_by_role("link", name="値段を変える この操作をする").click()
    page.get_by_label("商品（番号か名前）").fill("ボールペン")
    page.get_by_label("値段（円）").fill("95")
    page.get_by_label("なぜ").fill("仕入れ値が上がるため")
    shot(page, f"{size}-12-by-hand")
    button(page, "関所へ出す").click()
    page.locator(".slip.done", has_text="ボールペン 黒").wait_for()

    # the record
    go(page, "記録")
    page.get_by_text("つながっています", exact=True).wait_for()
    receipt = page.locator("b.code").inner_text()
    page.get_by_placeholder("12-0123456789abcdef").fill(receipt)
    button(page, "比べる").click()
    page.get_by_text("同じです").wait_for()
    shot(page, f"{size}-13-record")
    with page.expect_download() as d:
        page.get_by_role("link", name="記録を受け取る（ZIP）").click()
    d.value.save_as(tmp_path / "r.zip")
    assert set(zipfile.ZipFile(tmp_path / "r.zip").namelist()) == {"records.jsonl", "check.py", "receipt.txt"}
    for name in ("モデル", "削減効果", "AIの利用記録", "設定"):
        go(page, name)
        page.wait_for_timeout(400)
        shot(page, f"{size}-14-{name}")


@pytest.mark.parametrize("lang, words", [("zh", ("把客户名单发给", "批准也不能放行", "关卡测试")), ("en", ("Send the customer list", "A stamp does not change that", "Test of the gate"))])
def test_other_languages(page, server, lang, words):
    page.add_init_script(f"localStorage.setItem('lang', '{lang}')")
    page.goto(server)
    page.locator(".wizard button.primary").first.click(timeout=60000)
    page.locator(".wizard button.primary").first.click(timeout=60000)
    page.locator(".wizard button.primary").last.click(timeout=60000)
    page.locator(".say textarea").wait_for()
    for n in range(4):          # every example works in every language
        page.goto(f"{server}#work")
        page.locator(".examples button").nth(n).click()
        page.locator(".say button.primary").click()
        page.locator(f".slip.{('waiting', 'waiting', 'done', 'stopped')[n]}").wait_for(timeout=60000)
        shot(page, f"{lang}-example-{n + 1}")
    assert words[1] in page.inner_text(".slip.stopped")
    page.goto(f"{server}#drill")
    page.locator(".drills button").first.click()
    page.get_by_text(words[2]).wait_for()
    page.locator(".slip.stopped").wait_for()
    shot(page, f"{lang}-fooled")
    page.goto(f"{server}#drill")
    page.locator(".drills button").last.click()
    page.locator(".note.ok").wait_for()
    for p in ("work", "wait", "tools", "record", "office", "do/office.send_mail", "models", "savings", "audit", "settings", "drill"):
        page.goto(f"{server}#{p}")
        page.wait_for_timeout(500)
        shot(page, f"{lang}-{p.replace('/', '-')}")
        text = page.inner_text(".main").replace("日本語", "")
        assert not re.search(r"[ぁ-んァ-ヶ]", text), (p, re.findall(r".{0,20}[ぁ-んァ-ヶ].{0,20}", text)[:5])


def test_without_ai(page, server):
    start_without_ai(page, server, 0)
    page.get_by_label("何をしますか").fill("在庫は？")
    button(page, "手順を作る").click()
    page.locator(".say .note.warn").wait_for()
    shot(page, "noai-work")
    page.locator(".say .note.warn").get_by_role("link").click()
    page.get_by_role("link", name="在庫と値段を見る この操作をする").click()
    page.get_by_label("少ない品だけ").check()
    button(page, "見る", exact=True).click()
    page.locator(".slip.done", has_text="クリアファイル").wait_for()
    page.get_by_role("link", name="この作業に操作を足す").click()          # in the same task, so that what was read stays known
    page.get_by_role("link", name="取引先の一覧を見る この操作をする").click()
    button(page, "見る", exact=True).click()
    page.locator(".slip.done").nth(1).wait_for()
    page.get_by_role("link", name="この作業に操作を足す").click()
    page.get_by_role("link", name="メールを送る この操作をする").first.click()
    button(page, "関所へ出す").click()
    name_me(page)
    page.get_by_text("入力を確かめてください").wait_for()
    for k, v in (("宛先", "x@other.example"), ("件名", "ご連絡"), ("本文", "明日伺います。")):
        page.get_by_label(k).fill(v)
    button(page, "関所へ出す").click()
    page.locator(".slip.stopped", has_text="機密を読んだあと").wait_for()
    shot(page, "noai-stopped")


def test_the_number_and_a_broken_record(page, server, home):
    start_without_ai(page, server, 0)
    go(page, "設定")
    page.get_by_label("承認する人の名前", exact=True).or_(page.locator("section", has_text="承認する人の名前").locator("input")).first.fill("森")
    button(page, "承認する人の名前 保存する").click()
    page.get_by_text("保存しました").wait_for()
    page.locator("section", has_text="印の暗証番号").locator("input").fill("4821")
    button(page, "印の暗証番号 保存する").click()
    page.get_by_placeholder("設定してあります").wait_for()
    page.goto(f"{server}#do/office.change_price")
    page.get_by_label("商品（番号か名前）").fill("P-101")
    page.get_by_label("値段（円）").fill("490")
    button(page, "関所へ出す").click()
    page.locator(".slip.waiting", has_text="490").wait_for()
    number = page.url.split("/")[-1]
    page.request.put(f"{server}api/requests/{page.locator('.slip').get_attribute('data-id')}", data={"args": {"item": "P-101", "price": 500}}, headers={"X-Pin": "4821"})          # from somewhere else, while the page is open
    page.locator(".slip.waiting", has_text="この画面を開いている間に、値が変わりました").wait_for()
    assert "500" in page.locator(".slip.waiting").inner_text() and number.isdigit()
    for number, text in (("1111", "暗証番号が違います"), ("4821", "済み")):
        button(page, "承認", exact=True).click()
        page.get_by_role("textbox", name="印の暗証番号").fill(number)
        button(page, "決定").click()
        page.get_by_text(text).first.wait_for()
    # somebody writes into the database
    with closing(sqlite3.connect(home / "agentgate" / "gate.db")) as db:
        db.executescript("DROP TRIGGER ledger_no_change; UPDATE ledger SET data=replace(data, '森', '林') WHERE kind='stamped';")
    page.locator(".banner", has_text="合わない所があります").wait_for()
    page.locator(".banner a").click()
    page.locator("tr.bad").wait_for()
    shot(page, "broken-record")
    page.goto(f"{server}#do/office.change_price")
    page.get_by_label("商品（番号か名前）").fill("P-101")
    page.get_by_label("値段（円）").fill("510")
    button(page, "関所へ出す").click()
    page.locator(".slip.stopped", has_text="記録に合わない所があります").wait_for()
    go(page, "記録")
    button(page, "確かめて、続ける").click()
    page.get_by_label("分かったこと").fill("試験で書きかえた")
    page.get_by_role("dialog").get_by_role("button", name="確かめて、続ける").click()
    page.get_by_role("textbox", name="印の暗証番号").fill("4821")
    button(page, "決定").click()
    page.get_by_text("前に、合わない所を人が確かめています").wait_for()
    page.locator(".banner").wait_for(state="hidden")
    assert page.locator("tr.bad").count() == 1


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
