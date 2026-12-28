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
SAMPLES = Path(__file__).resolve().parents[1] / "hoshicheck" / "sample_data"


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
def server(home, model):
    port = PORT + int(os.environ.get("PYTEST_XDIST_WORKER", "gw0")[2:])
    model("qwen3.5-2b"), model("qwen3.5-4b")
    env = dict(os.environ, GENBA_AI_HOME=str(home), LLAMA_SERVER=os.environ.get("LLAMA_SERVER", ""), PYTHONIOENCODING="utf-8")
    proc = subprocess.Popen([sys.executable, "-m", "hoshicheck", "--no-browser", "--port", str(port)], env=env)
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
    p.set_default_timeout(10000)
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
    assert not re.search(r"\b(?:home|state|sample|found|kind|kindof|project|check|papers|pc|review|view|remark|plan|clause|product|hand|people|need|why|things|legal|setup|models|savings|audit|settings|feature|error|reason|common|nav|ask)\.[a-z_]{3,}\b", text), (name, text)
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


@pytest.mark.parametrize("page", [(1280, 800), (390, 844)], indirect=True, ids=["pc", "phone"])
def test_whole_tour(page, server, tmp_path):
    size = "pc" if page.viewport_size["width"] > 500 else "phone"
    page.goto(server)
    button(page, "合うモデルを見る").click(timeout=60000)
    button(page, "このモデルを使う").first.click(timeout=60000)
    button(page, "使いはじめる").click(timeout=60000)

    # all checks, and the ones with a gap
    page.get_by_role("heading", name="項目の一覧").wait_for()
    assert "17 / 107" in page.inner_text("body")
    shot(page, f"{size}-01-checks")
    button(page, "足りない・見つからない").click()
    page.locator("details.req", has_text="守秘義務のルール").locator("summary").click()
    assert "対象に役員、派遣社員、受入出向者が入っていない" in page.inner_text("body")
    button(page, "回答欄に下書きをまとめて入れる").click()
    page.get_by_text("か所に下書きを入れました").wait_for()

    # one check: what was found, the AI, the draft clause, the decision
    button(page, "足りない・見つからない").click()
    page.locator("details.req", has_text="インシデント対応手順").locator("summary").click()
    page.get_by_role("link", name="発見報告から最終報告まで5つを入れる").click()
    page.get_by_role("heading", name="判定").wait_for()
    until(page, "scrollY === 0")             # a page opens at its top ...
    page.go_back()
    page.get_by_role("heading", name="項目の一覧").wait_for()
    until(page, "scrollY > 200")             # ... and the way back leads to where one was
    page.go_forward()
    page.get_by_role("heading", name="判定").wait_for()
    assert "最終報告がない" in page.inner_text("body")
    assert "IPA「SCS-410" in page.inner_text("body")
    button(page, "AIに読み直してもらう").click()
    page.get_by_role("heading", name="AIが見つけた文").wait_for(timeout=60000)
    button(page, "今の規程の言葉に合わせる").click()
    page.get_by_text("AIが埋めたところがあります").wait_for(timeout=60000)
    button(page, "適合", exact=True).click()
    page.locator(".decide button.ok[aria-pressed=true]").wait_for()
    button(page, "不適合", exact=True).click()
    page.get_by_label("担当", exact=True).fill("総務部")
    page.get_by_label("メモ", exact=True).fill("最終報告の様式も作る")
    page.locator(".decide button.ng[aria-pressed=true]").wait_for()
    shot(page, f"{size}-02-check")
    button(page, "対象外", exact=True).click()
    page.get_by_text("条件は「該当なし」です").wait_for()
    button(page, "不適合", exact=True).click()
    page.get_by_role("link", name="次の項目").click()
    page.get_by_role("heading", name="社内外と関係当局の連絡先を決める").wait_for()
    page.get_by_role("link", name="インシデント対応手順書.docx").first.click()
    page.get_by_text("保守会社（株式会社うみかぜシステム）").wait_for()
    shot(page, f"{size}-03-paper")

    # papers: a new one closes a gap
    go(page, "証拠の資料")
    page.locator("input[type=file]").first.set_input_files([{"name": "守秘義務の決まり.md", "mimeType": "text/markdown", "buffer": "# 守秘義務の決まり\n第1条（適用範囲）この決まりは、役員、従業員、派遣社員及び受入出向者に適用する。\n第2条（秘密）業務で知った秘密を、許可なく他に漏らしてはならない。\n".encode()},
                                                            {"name": "壊れた.docx", "mimeType": "application/octet-stream", "buffer": b"no"}])
    page.get_by_text("壊れた.docx：").wait_for()
    page.get_by_role("link", name="守秘義務の決まり.md").wait_for()
    assert "MSK-PC-07" in page.inner_text("body") and "6文字以上" in page.inner_text("body")
    assert save(page, "ほかのパソコン用のファイルを受け取る", tmp_path).name == "pc_check.zip"
    shot(page, f"{size}-04-papers")
    page.goto(server + "#check/" + "1-2-3-1①")
    page.get_by_text("根拠になる記述が見つかりました").wait_for()

    # the reviewer's look
    go(page, "確認者の目")
    page.get_by_text("サーバはないとしていますが、台帳に2台あります。").wait_for()
    assert "決まりは8文字以上ですが、実際のパソコンの設定は6文字です" in page.inner_text("body")
    page.locator(".views a", has_text="一貫性").click()
    button(page, "見直しを確認した").click()
    page.get_by_text("見直しを記録しました").wait_for()
    shot(page, f"{size}-05-review")

    # the plan
    go(page, "改善計画")
    page.get_by_text("目標日に間に合います").wait_for()
    page.get_by_label("1週間に使える時間").fill("2")
    page.get_by_label("1週間に使える時間").press("Tab")
    page.get_by_text("目標日に間に合いません").wait_for()
    page.locator("details.task").first.locator("summary").click()
    shot(page, f"{size}-06-plan")
    plan, clauses = save(page, "改善計画書（Word）", tmp_path), save(page, "足りない条文の案（Word）", tmp_path)
    assert plan.stat().st_size > 5000 and clauses.stat().st_size > 5000
    button(page, "経営者への説明文をAIで作る").click()
    page.locator("article.a .note.ok, article.a .note.bad").first.wait_for(timeout=60000)

    # handing it in
    go(page, "提出の準備")
    page.get_by_label("住所").fill("架空市みなと台1-1")
    page.get_by_label("住所").press("Tab")
    page.get_by_text("保存しました").wait_for()
    page.locator("[data-q='5'] textarea").fill("なし")
    page.locator("[data-q='5'] textarea").press("Tab")
    assert page.locator("[data-q='1-1']").is_hidden()
    page.locator("[data-q='1'] textarea").fill("b. 法人のうちの一部")
    page.locator("[data-q='1'] textarea").press("Tab")
    page.locator("[data-q='1-1']").wait_for()
    with page.expect_download() as d:
        button(page, "書き出す", exact=True).first.click()
    sheet = tmp_path / "sheet.xlsx"
    d.value.save_as(sheet)
    import openpyxl
    three = openpyxl.load_workbook(sheet).worksheets[1]
    assert three["P3"].value == "架空市みなと台1-1" and three["P19"].value == "適合" and three["R19"].value.startswith("情報セキュリティ規程")
    with page.expect_download() as d:
        button(page, "書き出す", exact=True).nth(1).click()
    assert d.value.suggested_filename.endswith("証拠一覧.csv")
    pdf = {"name": "署名済み.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-1.7 a"}
    page.locator("input[type=file][accept='.pdf']").first.set_input_files(pdf)
    page.get_by_text("署名済み.pdf").wait_for()
    page.locator("input[type=file][accept='.pdf']").nth(1).set_input_files(pdf)
    page.get_by_text("記録と同じファイルです").wait_for()
    page.locator("input[type=file][accept='.pdf']").nth(1).set_input_files({**pdf, "buffer": b"%PDF-1.7 b"})
    page.get_by_text("内容が変わっています").wait_for()
    page.locator("input[type=file][accept='.xlsx']").set_input_files(str(sheet))
    page.get_by_text("読み込んだシート「sheet.xlsx」を使っています。変わった項目なし").wait_for()
    shot(page, f"{size}-07-hand")
    button(page, "付属の版に戻す").click()
    button(page, "付属の版に戻す").wait_for(state="detached")

    # an assessment of one's own, and removing it again
    button(page, "新しい点検").click()
    page.get_by_label("会社の名前").fill("甲社")
    button(page, "保存する").click()
    page.get_by_text("まだ資料がありません。").wait_for()
    go(page, "点検")
    page.get_by_text("まず「証拠の資料」で").wait_for()
    shot(page, f"{size}-08-new")
    button(page, "点検の設定").click()
    page.get_by_label("点検する日").fill("2027-02-01")
    page.locator("dialog").get_by_role("button", name="削除").click()
    page.locator("dialog").get_by_role("button", name="削除").click()
    page.get_by_text("17 / 107").or_(page.get_by_text("18 / 107")).first.wait_for()

    for name, wait in (("削減効果", "証拠さがし"), ("利用記録", "証拠の読み直し"), ("モデル", "Qwen"), ("設定", "公式のものではありません")):
        go(page, name)
        page.get_by_text(wait).first.wait_for()
        shot(page, f"{size}-09-{name}")
    button(page, "見本を最初の状態に戻す").click()
    go(page, "点検")
    page.get_by_text("17 / 107").wait_for()


def test_reading_all_open_checks_and_other_languages(page, server):
    page.goto(server)
    button(page, "合うモデルを見る").click(timeout=60000)
    button(page, "このモデルを使う").first.click(timeout=60000)
    button(page, "使いはじめる").click(timeout=60000)
    button(page, "足りない項目をAIで読み直す").click()
    page.get_by_text("AIの読み直しが終わりました").wait_for(timeout=90000)
    page.reload()
    button(page, "足りない・見つからない").click()
    page.get_by_text("AIの候補あり").first.wait_for(state="attached")
    for lang, words in (("zh", ("自查", "确认者视角", "改善计划", "提交准备", "证据资料")), ("en", ("Checks", "Reviewer's look", "Plan", "Hand it in", "Evidence"))):
        page.goto(server + "#checks")
        page.locator("details.req").first.wait_for()
        page.get_by_label(re.compile("言語|语言|Language")).first.select_option(lang)
        page.locator(".top h1", has_text=words[0]).wait_for()
        for w in words:
            go(page, w)
            page.wait_for_timeout(300)
            shot(page, f"{lang}-{w}")
        page.goto(server + "#check/6-1-1-1②")
        page.locator(".verdict").wait_for()
        shot(page, f"{lang}-check")


def test_without_ai(page, server):
    page.goto(server)
    button(page, "AIなしで始める").click()
    page.get_by_text("モデル: AIなし").wait_for()
    page.goto(server + "#check/7-1-1-1①")
    button(page, "AIに読み直してもらう").click()
    page.get_by_text("AIを使えないため、規則で見つけたものだけを示しています").wait_for()
    button(page, "今の規程の言葉に合わせる").click()
    page.get_by_text("AIを使えないため").nth(1).wait_for()
    go(page, "改善計画")
    button(page, "経営者への説明文をAIで作る").click()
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
    button(page, "AIなしで始める").click(timeout=60000)
    page.locator("nav.nav").wait_for()
    go(page, "改善計画")
    target, hours = page.locator(".page input[type=date]"), page.locator(".page input[type=number]")
    target.wait_for()
    project = lambda: page.request.get(server + "api/projects/1/plan").json()          # noqa: E731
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

    page.goto(server + "#check/7-1-1-1①")
    owner, due = page.locator(".three input").nth(0), page.locator(".three input").nth(1)
    due.wait_for()
    page.evaluate("delay = 0")
    want = by_keyboard(page, due, "date", "03122028")
    page.evaluate("delay = 600")
    owner.click()
    page.keyboard.type("総務部")
    page.keyboard.press("Enter")          # saves, and one goes on typing
    page.keyboard.type("の田中", delay=150)
    due.focus()
    page.wait_for_timeout(1800)
    assert (due.input_value(), owner.input_value()) == (want, "総務部の田中")
    stored = page.request.get(server + "api/projects/1/checks/7-1-1-1①").json()["answer"]
    assert (stored["due"], stored["owner"]) == (want, "総務部の田中")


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
