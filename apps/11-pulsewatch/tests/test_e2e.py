"""Clicks through every screen in a real browser, with the stand-in model and the little shop, which really breaks.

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
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from helpers import start_without_ai, type_date, until

sync = pytest.importorskip("playwright.sync_api")

PORT = 9031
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
def server(home, model, request):
    port = PORT + int(os.environ.get("PYTEST_XDIST_WORKER", "gw0")[2:])
    model("qwen3.5-2b"), model("qwen3.5-4b")
    env = dict(os.environ, GENBA_AI_HOME=str(home), LLAMA_SERVER=os.environ.get("LLAMA_SERVER", ""), PYTHONIOENCODING="utf-8", **getattr(request, "param", {}))
    proc = subprocess.Popen([sys.executable, "-m", "pulsewatch", "--no-browser", "--port", str(port)], env=env)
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
    context = browser.new_context(viewport={"width": width, "height": height}, locale="ja-JP", accept_downloads=True)
    context.add_init_script("try { localStorage.getItem('lang') || localStorage.setItem('lang', 'ja') } catch {}")  # these tests read the Japanese screens
    p = context.new_page()
    p.set_default_timeout(15000)
    p.problems = []
    p.on("pageerror", lambda e: p.problems.append(str(e)))
    p.on("console", lambda m: p.problems.append(m.text) if m.type in ("error", "warning") and not re.search(r"status of 4(00|04|09)", m.text) else None)
    p.on("request", lambda r: p.problems.append("outside: " + r.url) if "//127.0.0.1" not in r.url and not r.url.startswith(("data:", "blob:")) else None)
    yield p
    assert not p.problems
    context.close()


def shot(page, name):
    # nothing may stick out sideways and no key may be visible instead of a text
    wide = page.evaluate("[...document.querySelectorAll('body *')].filter((e) => e.getBoundingClientRect().right > innerWidth + 1 && !e.closest('.scroll, .nav')).map((e) => e.tagName + '.' + e.className)")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (name, wide[:5])
    text = page.inner_text("body")
    assert not re.search(r"\b(?:symptom|effect|kind|chg|topic|why|level|span|act|by|now|play|inc|incs|alike|fact|chgs|mon|type|tells|ai|paper|check|hook|sample|setup|models|savings|audit|settings|feature|error|reason|common|nav)\.[a-z_]+\b|\{\w+\}", text.replace("settings.json", "").replace('{"text"', "")), (name, re.findall(r".{10}\b[a-z]+\.[a-z_]+\b", text)[:5])
    assert "undefined" not in text and "NaN" not in text and "[object" not in text and not re.search(r"\b(?:null|false)\b", text), name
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
    button(page, "合うモデルを見る").click(timeout=60000)
    button(page, "このモデルを使う").first.click(timeout=60000)
    button(page, "使いはじめる").click(timeout=60000)
    page.get_by_text("すべて動いています").wait_for(timeout=30000)


def ask(server, path, body=None, method=None):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    r = urllib.request.Request(server + path, json.dumps(body).encode() if body is not None else None, {"Content-Type": "application/json"}, method=method or ("POST" if body is not None else "GET"))
    return json.load(opener.open(r))


def break_it(page, name):
    """Presses a button of the sample and waits until the program has noticed the stop."""
    page.wait_for_timeout(3000)          # a few good looks before, as in real life
    button(page, name).click()
    page.locator("a.incident").first.wait_for(timeout=40000)


@pytest.mark.parametrize("page", [(1280, 800), (390, 844)], indirect=True, ids=["pc", "phone"])
def test_whole_tour(page, server, tmp_path):
    size = "pc" if page.viewport_size["width"] > 500 else "phone"
    start(page, server)
    shot(page, f"{size}-01-fine")

    # it breaks, and the change before it is named: not the last one, but the one that fits
    break_it(page, "ディスクをいっぱいにする")
    card = page.locator("a.incident").first
    card.get_by_text("ディスクの使用率が 100% になった").wait_for()
    assert "受注サイトがエラーを返しています" in card.inner_text() and "推測" in card.inner_text()
    page.wait_for_timeout(500)
    shot(page, f"{size}-02-stopped")
    until(page, "document.title.startsWith('■')")
    card.click()
    page.locator(".cand").first.wait_for()
    assert page.title().startswith("■"), page.title()          # on the next page as well, without a gap
    first = page.locator(".cand").first.inner_text()
    assert "100%" in first and "有力" in first and "ディスクの空き" in first
    assert "版が 2.4.0 から 2.4.0-1 に変わった" in page.locator(".cands").inner_text()          # the later release is there, but not first
    page.locator(".alike", has_text="ログの細かさを元に戻した").wait_for()
    page.locator(".cand summary").first.click()
    page.locator("table.points").first.wait_for()

    # the AI sees the same list, and its sources can be pressed
    button(page, "AIに聞く").click()
    page.locator(".a", has_text="AIの推測").wait_for(timeout=60000)
    page.locator("button.cite").first.click()
    page.locator(".fact.on").wait_for()

    # what was done
    button(page, "+ 画面とログを確かめた").click()
    page.locator(".acts-list", has_text="画面とログを確かめた").wait_for()
    page.get_by_label("ほかにしたこと").fill("古いログを移した")
    button(page, "記録する").click()
    page.locator(".acts-list", has_text="古いログを移した").wait_for()
    shot(page, f"{size}-03-outage")

    # put right: noticed as well
    go(page, "今の様子")
    button(page, "元に戻す").click()
    page.get_by_text("直ったあと、まだ片づけていない障害").wait_for(timeout=30000)
    page.locator("a.incident.over").first.click()
    page.get_by_text("元に戻したあと").first.wait_for()
    page.get_by_label("影響（だれが").fill("お客様が、ご注文できませんでした。")
    page.get_by_label("どう直したか").click()
    page.get_by_text("保存しました").wait_for()

    # the report calls it a guess; after a person has checked, it does not
    page.get_by_role("link", name="障害報告書（社内）").click()
    text = page.locator("textarea.paper-text")
    text.wait_for()
    assert "推測。まだ確認していません" in text.input_value() and "古いログを移した" in text.input_value()
    page.locator("ul.checks", has_text="まだ書いていないところ").wait_for()
    button(page, "AIで文を整える").click()
    page.get_by_text("日付、時刻、数字、見出しは、下書きと同じです。").wait_for(timeout=60000)
    text.fill(text.input_value() + "\n原因はディスクでした。")
    button(page, "直した文を保存する").click()
    page.locator("ul.checks", has_text="言い切っています").wait_for()
    shot(page, f"{size}-04-report")
    button(page, "下書きに戻す").click()
    page.locator("ul.checks", has_text="言い切っています").wait_for(state="detached")
    page.get_by_role("link", name="障害の内容にもどる").click()
    button(page, "これが原因だった").first.click()
    button(page, "確認済みにする").click()
    page.get_by_text("この原因は、人が確かめたものです。").wait_for()
    page.get_by_role("link", name="障害報告書（社内）").click()
    sync.expect(text).to_have_value(re.compile("人が確認済み"))
    assert save(page, button(page, "Word で受け取る"), tmp_path).stat().st_size > 2000
    page.get_by_role("link", name="お客様へのお知らせ").click()
    page.get_by_text("お客様に出す文として、責任者が確認しました").wait_for()
    assert button(page, "Word で受け取る").is_disabled() and "ディスク" not in text.input_value().split("■ 原因")[0]
    shot(page, f"{size}-05-notice")
    page.get_by_label("確認した人の名前").fill("森")
    button(page, "確認済みにする").click()
    page.get_by_text("森 さんが確認しました").wait_for()
    assert save(page, button(page, "Word で受け取る"), tmp_path).stat().st_size > 2000
    page.get_by_role("link", name="障害の内容にもどる").click()
    button(page, "片づける").click()
    page.get_by_text("片づけ済み").wait_for()

    # lists
    go(page, "障害の記録")
    page.locator("tbody tr").nth(7).wait_for()
    assert page.locator("tbody tr").count() == 8
    shot(page, f"{size}-06-outages")
    go(page, "変化の記録")
    page.get_by_label("変わったこと").fill("ファイアウォールの規則を足した")
    page.get_by_label("種類").select_option("network")
    page.get_by_label("対象").select_option("在庫API")
    button(page, "記録する").click()
    page.locator("tr", has_text="ファイアウォールの規則を足した").get_by_text("人が記録").wait_for()
    page.get_by_text("自動で書く（").click()
    shot(page, f"{size}-07-changes")

    # something of one's own
    go(page, "見張る相手")
    page.get_by_label("名前", exact=True).fill("自分のページ")
    page.get_by_label("住所", exact=True).fill(server)
    button(page, "ためす").click()
    page.locator(".note.ok", has_text="動いています").wait_for()
    page.get_by_label("間隔（秒）").fill("3")
    button(page, "保存する").click()
    page.get_by_text("間隔が短すぎます。").wait_for()
    page.get_by_label("間隔（秒）").fill("5")
    button(page, "保存する").click()
    page.locator("tr", has_text="自分のページ").wait_for()
    shot(page, f"{size}-08-watched")

    for name in ("モデル", "削減効果", "利用記録", "設定"):
        go(page, name)
        page.wait_for_timeout(400)
        shot(page, f"{size}-09-{name}")
    button(page, "見本を消す").click()
    button(page, "見本を消す").wait_for(state="detached")
    go(page, "今の様子")
    page.locator(".watch", has_text="自分のページ").get_by_text("動いています").wait_for()
    assert page.locator(".watch").count() == 1 and page.locator(".play").is_hidden()


@pytest.mark.parametrize("lang, words", [("zh", ("当前状态", "发布有问题的版本", "版本从 2.4.0 变为 2.4.1", "停止之前的变化")), ("en", ("Right now", "Release a broken version", "Version changed from 2.4.0 to 2.4.1", "What changed before it stopped"))])
def test_other_languages(page, server, lang, words):
    page.add_init_script(f"localStorage.setItem('lang', '{lang}')")
    page.goto(server)
    page.locator(".wizard button.primary").first.click(timeout=60000)
    page.locator(".wizard button.primary").first.click(timeout=60000)
    page.locator(".wizard button.primary").last.click(timeout=60000)
    page.locator(".top h1", has_text=words[0]).wait_for()
    page.locator(".all-fine:not(.wait)").wait_for(timeout=30000)
    break_it(page, words[1])
    page.locator("a.incident", has_text=words[2]).click()
    page.locator("h2", has_text=words[3]).wait_for()
    page.locator(".alike li").first.wait_for()
    page.wait_for_timeout(500)
    shot(page, f"{lang}-outage")
    assert not re.search(r"[ぁ-んァ-ヶ]", page.inner_text(".main"))
    for p in ("now", "incidents", "changes", "monitors", "savings", "settings"):
        page.goto(f"{server}#{p}")
        page.wait_for_timeout(700)
        shot(page, f"{lang}-{p}")
        assert not re.search(r"[ぁ-んァ-ヶ]", re.sub("日本語|PulseWatch", "", page.inner_text(".page"))), p


def test_nothing_found_and_no_ai(page, server):
    page.goto(server)
    button(page, "AIなしで始める").first.click(timeout=60000)
    page.get_by_text("すべて動いています").wait_for(timeout=30000)
    break_it(page, "理由なく止める")
    page.locator("a.incident", has_text="見つかりませんでした").click()
    page.get_by_text("無理に原因を選びません").wait_for()
    button(page, "AIに聞く").click()
    page.locator(".note.warn", has_text="AIなしで出したものです").wait_for()
    shot(page, "noai-nothing")


@pytest.mark.parametrize("server", [{"FAKE_LLAMA": "wrong"}], indirect=True)
def test_an_ai_that_is_too_sure_is_not_shown(page, server):
    start(page, server)
    break_it(page, "設定を書き間違える")
    page.locator("a.incident", has_text="db_port").click()
    button(page, "AIに聞く").click()
    page.locator(".note.bad", has_text="捨てました").wait_for(timeout=60000)
    assert "間違いありません" not in page.inner_text("body")


def test_what_is_being_typed_is_never_lost(page, server):
    """The outage goes on and is drawn anew, and the answer to the first save arrives while the next field is being filled in."""
    start_without_ai(page, server, 700)
    page.get_by_text("すべて動いています").wait_for(timeout=30000)
    break_it(page, "失敗する版を出す")
    page.locator("a.incident").first.click()
    page.get_by_label("影響（だれが").fill("注文ができない")
    page.get_by_label("人数・件数").click()
    page.keyboard.type("およそ三十人", delay=250)
    page.get_by_label("ほかにしたこと").click()
    page.keyboard.type("保守会社に電話", delay=400)
    button(page, "+ 再起動した").click()
    page.locator(".acts-list", has_text="再起動した").wait_for()
    assert page.get_by_label("ほかにしたこと").input_value() == "保守会社に電話"
    page.get_by_label("どう直したか").click()
    page.keyboard.type("前の版へ", delay=300)
    page.get_by_label("再発防止").click()
    page.wait_for_timeout(2500)
    page.reload()
    page.get_by_label("どう直したか").wait_for()
    assert [page.get_by_label(x).input_value() for x in ("影響（だれが", "人数・件数", "どう直したか")] == ["注文ができない", "およそ三十人", "前の版へ"]


def test_dates_can_be_typed(page, server):
    start_without_ai(page, server)
    go(page, "変化の記録")
    day = datetime.now() - timedelta(days=1)
    page.get_by_label("変わったこと").fill("前の日の作業")
    field = page.get_by_label("日時")
    field.fill(f"{day:%Y-%m-%d}T08:15")
    type_date(page, field, day.year, day.month, day.day)
    assert field.input_value() == f"{day:%Y-%m-%d}T08:15"
    button(page, "記録する").click()
    page.locator("tr", has_text="前の日の作業").get_by_text("08:15:00").wait_for()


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
