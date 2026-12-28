import datetime as dt
import io
import json
import random
import re
import subprocess
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient

from ai_core import i18n
from ai_core.core import Core
from ai_core.errors import AIError
from ai_core.files import read_file
from macrorescue import compare, convert, extract, flow, handover, new_worker, ovba, risks, rules, run_new, run_old, secret, vba, workbook
from macrorescue.app import LOCALES, create_app
from macrorescue.ask import Ask
from macrorescue.shelf import SAMPLES, Shelf
from macrorescue.tell import Teller, Texts
from macrorescue.work import Work

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "scripts")]
import vba_writer  # noqa: E402

CASES = sorted(p.parent for p in (HERE / "cases").glob("*/note.json"))
CLOCK = dt.datetime(2026, 12, 22, 10, 0)
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
LANGS = ("ja", "zh", "en")


def module(code: str) -> vba.Module:
    return vba.parse(code + "\n")


def function(expression: str):
    """The value of a VBA expression, by way of the conversion"""
    done = convert.convert([module(f"Function F()\nF = {expression}\nEnd Function")])
    assert not done.problems, done.problems
    scope: dict = {}
    sys.path.insert(0, str(HERE.parent / "macrorescue"))
    try:
        exec(done.code.split("if __name__")[0], scope)
    finally:
        sys.path.pop(0)
    return f"{scope['TypeName'](scope['F']())}:{scope['text'](scope['F']())}"


def run_here(done, entry: str, book: Path, folder: Path, answers=()) -> dict:
    """Like run_new.run, but in this process: many small macros in a short time"""
    job, out, result = folder / "job.json", folder / "new.xlsx", folder / "result.json"
    job.write_text(json.dumps({"code": done.code, "lines": done.lines, "entry": entry, "input": str(book), "output": str(out), "result": str(result), "runtime": str(HERE.parent / "macrorescue"), "answers": list(answers), "clock": CLOCK.isoformat()}, ensure_ascii=False), "utf-8")
    new_worker.main(str(job))
    return {**json.loads(result.read_text("utf-8")), "output": str(out)}


@pytest.fixture
def small(tmp_path) -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    for row in [("コード", "数", "金額", "日付"), ("A01", 10, 100, dt.datetime(2026, 4, 5)), ("B02", 20, 250), ("A03", 15, 300), ("B02", 30, 410), ("C05", 25, 90)]:
        ws.append(row)
    wb.create_sheet("Sheet2")
    wb.save(tmp_path / "in.xlsx")
    return tmp_path / "in.xlsx"


def macro_file(path: Path, *modules, sheets=1) -> Path:
    """A workbook with macros, made without Excel"""
    plain = io.BytesIO()
    wb = openpyxl.Workbook()
    wb.active.title = "表"
    for i in range(1, sheets):
        wb.create_sheet(f"表{i + 1}")
    wb.save(plain)
    with zipfile.ZipFile(plain) as a, zipfile.ZipFile(path, "w") as b:
        for n in a.namelist():
            b.writestr(n, a.read(n))
        b.writestr("xl/vbaProject.bin", vba_writer.project([("ThisWorkbook", "workbook", ""), *modules]))
    return path


# ---------------------------------------------------------------- reading
def test_macros_come_out_of_a_workbook_as_they_were(tmp_path):
    text = 'Sub 集計()\n    \'メモ "引用"\n    MsgBox "税率は10％です。" & vbCrLf & "①～③"\nEnd Sub'
    long = "\n".join(f"Sub 手順{i}()\n    Cells({i}, 1).Value = \"行{i}\"\nEnd Sub" for i in range(600))          # more than one compressed chunk
    m = extract.read(macro_file(tmp_path / "a.xlsm", ("Module1", "standard", text), ("長いモジュール", "standard", long)))
    assert [x.name for x in m.modules] == ["Module1", "長いモジュール"] and m.texts["Module1"].strip() == text and m.texts["長いモジュール"].strip() == long
    assert len(m.modules[1].procs) == 600 and not m.locked and m.workbook


def test_compression_goes_both_ways():
    for data in (b"", b"a", b"abc" * 3000, bytes(range(256)) * 20, "日本語の文".encode("cp932") * 900):
        back = ovba.decompress(ovba.compress(data))
        assert back[:len(data)] == data and not back[len(data):].strip(b"\0")
    with pytest.raises(ValueError):
        ovba.decompress(b"\x02abc")


def test_samples_have_buttons_keys_and_sheet_names():
    a, b = extract.read(SAMPLES / "月次売上集計.xlsm"), extract.read(SAMPLES / "会員名簿.xlsm")
    assert a.buttons == [{"sheet": "月次集計", "label": "集計する", "macro": "月次集計"}] and a.sheets["Sheet1"] == "売上明細"
    assert b.shortcuts == {"名簿整形": "Ctrl+Shift+M"} and b.modules[-1].lines[0].startswith("' 会員名簿")          # the hidden Attribute lines are not counted


def test_a_password_on_the_code_is_noticed():
    def seal(value: bytes, seed=0x5A, key=0xB4) -> str:          # MS-OVBA 2.4.3.2
        out, a, b = [seed, seed ^ 2, seed ^ key], seed ^ 2, seed ^ key
        plain = key
        for x in [*[7] * ((seed & 6) // 2), *len(value).to_bytes(4, "little"), *value]:
            c = x ^ ((a + plain) & 0xFF)
            out.append(c)
            a, b, plain = b, c, x
        return bytes(out).hex().upper()
    assert extract._locked(f'DPB="{seal(bytes(29))}"') and not extract._locked(f'DPB="{seal(bytes(1))}"') and not extract._locked("")


@pytest.mark.parametrize("name,data,code", [("a.xlsm", b"PK\x03\x04 broken", "macro_broken"), ("a.xls", b"no excel", "macro_not_excel"), ("a.pdf", b"x", "macro_type"), ("a.bas", "ただの文章です。".encode(), "macro_no_macros")])
def test_files_that_cannot_be_read(home, name, data, code):
    shelf = Shelf()
    before = len(shelf.all())
    with pytest.raises(AIError) as e:
        shelf.add(name, data)
    assert e.value.code == code and len(shelf.all()) == before


def test_exported_code_is_read_in_the_old_encoding(home):
    m = Shelf().add("月次.bas", 'Attribute VB_Name = "集計"\r\nSub 実行()\r\n Range("A1") = "済"\r\nEnd Sub\r\n'.encode("cp932"))
    r = Work(Shelf()).report(m["id"])
    assert r["modules"][0]["name"] == "集計" and r["entries"][0]["name"] == "実行" and not r["workbook"]


# ---------------------------------------------------------------- the parser
def test_no_line_gets_lost():
    m = module("Sub T()\nIf a Then If b Then c = 1\nmark:\nIf a Then x = 1: If b Then c = 1 Else c = 2\nd = 1\nGoTo mark\nEnd Sub")
    kinds = [(n.kind, n.line) for n in m.procs[0].body]
    assert kinds == [("If", 2), ("Label", 3), ("If", 4), ("Let", 5), ("GoTo", 6)] and not m.unknown


def test_every_independent_macro_is_read_completely():
    for case in CASES:
        m = module((case / "macro.bas").read_text("utf-8"))
        assert not m.unknown, (case.name, [u.text for u in m.unknown])


def test_a_line_that_cannot_be_read_is_reported():
    m = module("Sub T()\nx = = 3\ny = 1\nEnd Sub")
    done = convert.convert([m])
    assert [(p.line, p.kind) for p in done.problems] == [(2, "unknown")] and "not_converted(2" in done.code


# ---------------------------------------------------------------- the conversion
@pytest.mark.parametrize("part", range(4))
def test_expressions_have_the_value_of_vba(part):
    """171 expressions. The values were checked one by one against the documentation of VBA and a second engine."""
    known = json.loads((HERE / "expressions.json").read_text("utf-8"))
    wrong = {e: (function(e), v) for e, v in list(known.items())[part::4] if function(e) != v}
    assert not wrong


def test_rounding_goes_to_the_even_side():
    assert [function(f"Round({x})") for x in ("0.5", "1.5", "2.5", "-2.5")] == ["Double:0", "Double:2", "Double:2", "Double:-2"]
    assert function("Application.WorksheetFunction.Round(2.5, 0)") == "Double:3" and function("CInt(2.5) + CLng(3.5)") == "Long:6"


@pytest.mark.parametrize("part", range(4))
def test_common_ways_to_write_things(small, tmp_path, part):
    """104 short macros. The results were read one by one before they became the expected ones."""
    for item in json.loads((HERE / "idioms.json").read_text("utf-8"))[part::4]:
        done = convert.convert([module(item["vba"])])
        got = run_here(done, done.names["T"], small, tmp_path)
        assert got["status"] == item["status"], (item["vba"], got["error"])
        if got["status"] == "ok":
            c = compare.compare(small, Path(got["output"]))
            assert {f"{x['sheet']}!{x['cell']}": x["new"] for x in c["diffs"]} == item["cells"], item["vba"]
            assert sorted(f"{x['sheet']}!{x['cell']}" for x in c["look_diffs"]) == item["looks"] and c["only_new"] == item["new"] and c["only_old"] == item["gone"], item["vba"]


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.name)
def test_independent_macros_give_the_same_cells(case, tmp_path):
    """Written without knowledge of the converter. a01-a20 were used while it was built, b01-b20 only for one final measurement (see README)."""
    note = json.loads((case / "note.json").read_text("utf-8"))
    done = convert.convert([module((case / "macro.bas").read_text("utf-8"))], entry=note["entry"])
    if note["external"]:
        assert any(p.kind == "outside" for p in done.problems)
        return
    answers = [d["answer"] for d in note["dialogs"] if d.get("answer")]
    got = run_new.run(done.code, done.lines, done.names[note["entry"]], case / "input.xlsx", tmp_path, dt.datetime.fromisoformat(note["today"] + "T10:00:00"), answers)
    assert got["status"] == "ok", got["error"]
    c = compare.compare(case / "expected.xlsx", Path(got["output"]), case / "input.xlsx", got["writes"])
    assert c["same"] and not c["looks"] and not done.problems, c["diffs"][:5]


def test_what_is_not_known_stops_instead_of_guessing(small, tmp_path):
    done = convert.convert([module('Sub T()\nRange("G1") = 1\nRange("A1").Hyperlinks.Delete\nRange("G2") = 2\nEnd Sub')])
    got = run_here(done, "T", small, tmp_path)
    assert got["status"] == "unknown" and got["error"]["at"] == ["Module1", 3] and openpyxl.load_workbook(got["output"])["Sheet1"]["G2"].value is None


@pytest.mark.parametrize("line", ['Kill "C:\\a.txt"', 'Shell "calc.exe"', 'Workbooks.Open "b.xlsx"', 'ActiveWorkbook.SaveAs "x.xlsx"', 'Set o = CreateObject("WScript.Shell")', 'Open "a.txt" For Output As #1', "ActiveSheet.PrintOut", "SendKeys \"a\"", 'Set o = GetObject("winmgmts:")', "ActiveSheet.Copy", 'x = Dir("C:\\")', "MkDir \"a\""])
def test_nothing_outside_of_the_workbook_is_converted(line):
    done = convert.convert([module(f"Sub T()\nOn Error Resume Next\n{line}\nEnd Sub")])
    assert [p.kind for p in done.problems] == ["outside"] and "external(3" in done.code


def test_the_generated_program_has_no_way_out():
    """It imports the runtime and nothing else, and the runtime opens only the workbook that it is given."""
    runtime = (HERE.parent / "macrorescue" / "vba_runtime.py").read_text("utf-8")
    assert not re.search(r"^\s*(?:import|from) (?:os|subprocess|socket|urllib|shutil|requests|ctypes)\b", runtime, re.M) and not re.search(r"\b(?:eval|exec|__import__)\(", runtime)
    for case in CASES:
        code = convert.convert([module((case / "macro.bas").read_text("utf-8"))]).code
        assert re.findall(r"^\s*(?:import|from) .*", code, re.M) == ["from vba_runtime import *  # noqa: F403"], case.name


def test_names_in_a_made_up_workbook_cannot_smuggle_in_code(home, tmp_path):
    evil = 'M"""\nimport os\nos.system("x")\n"""'
    done = convert.convert([vba.parse('Sub T()\nRange("A1") = 1\nEnd Sub\n', evil), vba.parse("Sub U()\nEnd Sub\n", "B")], entry="T", title=evil)
    assert not run_new.suspicious(done.code) and "\nimport" not in done.code
    m = extract.read(macro_file(tmp_path / "e.xlsm", ('M"""x', "standard", 'Sub T()\nRange("A1") = 1\nEnd Sub')))
    assert m.modules[-1].name == "M___x"
    for code in ("import os", "from os import system", "from vba_runtime import *\nopen('x')", "from vba_runtime import *\napp.__class__", "eval('1')"):
        assert run_new.suspicious(code) and run_new.run(code, {}, "T", tmp_path / "e.xlsm", tmp_path)["status"] == "bug"
    for case in CASES:
        assert not run_new.suspicious(convert.convert([module((case / "macro.bas").read_text("utf-8"))]).code), case.name


def test_damaged_files_give_a_message_and_not_a_crash(home, tmp_path):
    rnd, good = random.Random(5), zipfile.ZipFile(SAMPLES / "月次売上集計.xlsm").read("xl/vbaProject.bin")
    for i in range(150):
        data = bytearray(good)
        for _ in range(rnd.choice([1, 4, 30])):
            data[rnd.randrange(len(data))] = rnd.randrange(256)
        with zipfile.ZipFile(tmp_path / "d.xlsm", "w") as z:
            z.writestr("xl/vbaProject.bin", bytes(data))
        try:
            m = extract.read(tmp_path / "d.xlsm")
            compile(convert.convert(m.modules, m.sheets).code, "x", "exec")
        except extract.MacroFileError:
            pass
    with pytest.raises(AIError) as e:
        shelf = Shelf()
        Work(shelf).report(shelf.add("deep.bas", ("Sub T()\nx = " + "1+" * 4000 + "1\nEnd Sub\n").encode())["id"])
    assert e.value.code in ("macro_broken", "macro_too_large")


# ---------------------------------------------------------------- comparing
def test_cells_are_compared_by_what_they_mean(tmp_path):
    a, b = openpyxl.Workbook(), openpyxl.Workbook()
    for ws, row in ((a.active, [1, 0.1 + 0.2, "=SUM( A1:A2 )", dt.datetime(2026, 4, 5), "", "2", True, "a_x000D_\nb"]), (b.active, [1.0, 0.3, "=sum(A1:A2)", 46117, None, 2, 1, "a\nb"])):
        ws.append(row)
    a.save(tmp_path / "a.xlsx")
    b.save(tmp_path / "b.xlsx")
    c = compare.compare(tmp_path / "a.xlsx", tmp_path / "b.xlsx")
    assert [d["cell"] for d in c["diffs"]] == ["F1", "G1"] and not c["same"]          # a text is not a number, and TRUE is not 1


def test_the_sample_is_the_same_in_two_engines(home):
    """LibreOffice recorded the old result (scripts/make_samples.py); the converted program makes the same one."""
    shelf = Shelf()
    work = Work(shelf)
    first = next(m for m in shelf.all() if m["title"] == "月次売上集計")
    r = work.run(first["id"], "月次集計", "recorded", "python", "2026-07-01")
    assert r["compare"]["same"] and r["compare"]["cells"] == 515 and r["compare"]["changed"] == 57 and not r["compare"]["looks"]
    assert [(m["line"], m["part"]) for m in r["missed"]] == [(43, True), (89, False)] and r["messages"][0]["text"] == "6月分を集計しました。9社"          # nobody sent anything back in this data
    assert work.cards()[0]["state"] == "same"


def test_differences_lead_to_the_rules_that_were_overlooked(home):
    work = Work(Shelf())
    first = next(m for m in work.shelf.all() if m["title"] == "月次売上集計")
    r = work.run(first["id"], "月次集計", "recorded", "rewritten", "2026-07-01")
    known = {x["key"]: x for x in work.report(first["id"])["rules"]}
    assert r["compare"]["differ"] == 12 and {d["at"][1] for d in r["compare"]["diffs"]} == {45, 52, 53, 64}
    assert "T015" in known[r["behind"]["集計:45"][0]]["text"] and any("丸めた" in known[k]["text"] for k in r["behind"]["集計:52"][:2])


def test_a_macro_with_outside_effects_is_never_started(home, monkeypatch):
    work = Work(Shelf())
    m = next(m for m in work.shelf.all() if m["title"] == "請求書作成")
    monkeypatch.setattr(run_new, "run", lambda *a, **k: pytest.fail("started"))
    monkeypatch.setattr(run_old, "with_excel", lambda *a, **k: pytest.fail("started"))
    for old, new in (("none", "python"), ("excel", "file")):
        with pytest.raises(AIError) as e:
            work.run(m["id"], "請求書作成", old, new, files={"new": b""})
        assert e.value.code == "macro_outside"
    assert not work.shelf.runs(m["id"])


def test_excel_only_gets_macros_in_which_everything_is_known(home, tmp_path, monkeypatch):
    shelf = Shelf()
    work = Work(shelf)
    asked = []
    monkeypatch.setattr(run_old, "with_excel", lambda entry, module, book, folder: (asked.append((entry, module, book.name)), openpyxl.load_workbook(book).save(folder / "old.xlsx"))[-1] or {"status": "ok", "error": ""})
    good = shelf.add("a.xlsm", macro_file(tmp_path / "a.xlsm", ("M", "standard", 'Sub T()\nRange("B1") = 1\nEnd Sub')).read_bytes())
    odd = shelf.add("b.xlsm", macro_file(tmp_path / "b.xlsm", ("M", "standard", 'Sub T()\nActiveSheet.Shapes(1).Delete\nEnd Sub')).read_bytes())
    r = work.run(good["id"], "T", "excel", "python")
    assert asked == [("T", "M", "excel.xlsm")] and r["compare"]["differ"] == 1
    with pytest.raises(AIError) as e:
        work.run(odd["id"], "T", "excel", "python")
    assert e.value.code == "macro_unsure" and len(asked) == 1


def test_an_endless_macro_is_stopped(small, tmp_path):
    done = convert.convert([module("Sub T()\nDo\nx = x + 1\nLoop\nEnd Sub")])
    assert run_new.run(done.code, done.lines, "T", small, tmp_path, timeout=3)["status"] == "timeout"


def test_the_download_runs_on_its_own(home, tmp_path):
    work = Work(Shelf())
    first = next(m for m in work.shelf.all() if m["title"] == "会員名簿")
    with zipfile.ZipFile(io.BytesIO(work.package(first["id"], "名簿整形"))) as z:
        assert set(z.namelist()) == {"macro.py", "vba_runtime.py", "requirements.txt", "run.bat", "README.txt"}
        z.extractall(tmp_path / "x")
    if list(Path(sys.executable).parent.glob("python*._pth")):
        pytest.skip("the embedded Python of the Windows package does not look next to the program")
    done = subprocess.run([sys.executable, "-X", "utf8", "macro.py", str(SAMPLES / "会員名簿.xlsm"), str(tmp_path / "out.xlsx")], cwd=tmp_path / "x", capture_output=True, timeout=60)
    assert done.returncode == 0, done.stderr.decode()
    ws = openpyxl.load_workbook(tmp_path / "out.xlsx").active
    assert [c.value for c in ws[4]][:4] == ["M0003", "Lee　Minho", "ﾘｰ ﾐﾝﾎ", "09000000173"] and ws["G6"].value == "ゴールド"


# ---------------------------------------------------------------- explaining
def explained(code: str, lang="ja", heads=None) -> list[str]:
    macros = extract.Macros(modules=[module(code)])
    t = Teller(macros, heads, lang)
    return [s["text"] for p in macros.modules[0].procs for s in t.proc(p.name).steps]


def test_explanation_uses_the_headings_of_the_sheet():
    heads = {"売上": {0: 1, 2: "担当", 3: "金額"}}
    out = explained('Sub T()\nSet ws = Worksheets("売上")\nFor i = 2 To ws.Cells(ws.Rows.Count, 1).End(xlUp).Row\nIf ws.Cells(i, 3).Value >= 1000 And ws.Cells(i, 2) <> "" Then ws.Cells(i, 3).Value = 0\nNext\nEnd Sub', heads=heads)
    assert out[1] == "2行目から売上のA列にデータがある最後の行まで、1行ずつくり返す（i が行番号）" and out[2] == "もし、売上の「金額」（C列 i 行目）が 1000 以上、かつ、売上の「担当」（B列 i 行目）が空でないなら"


def test_every_sentence_exists_in_every_language():
    for case in CASES:
        macros = extract.Macros(modules=[module((case / "macro.bas").read_text("utf-8"))])
        heads = workbook.heads(case / "input.xlsx")
        for lang in LANGS:
            t = Teller(macros, heads, lang)
            told = [s for p in macros.modules[0].procs for s in t.proc(p.name).steps] + [{"text": r["text"], "kind": ""} for r in rules.find(t)]
            for s in told:
                assert not re.search(r"\b(?:x|rule)\.[a-z_.]+\b|\{\w+\}", s["text"]), (case.name, lang, s["text"])
            assert sum(s["kind"] == "unknown" for s in told) <= len(told) * .1, (case.name, [s["text"] for s in told if s["kind"] == "unknown"])


def test_buried_rules_are_found_with_their_reason():
    code = 'Const 税率 = 0.1\nSub T()\nFor i = 2 To 10\n\'本社の指示\nIf Cells(i, 1) = "T015" Then Cells(i, 3) = Int(Cells(i, 2) * 0.12)\nIf Cells(i, 1) = "" Then Exit For\nCells(i, 4) = Round(Cells(i, 3) * 税率, 0)\nNext\nEnd Sub'
    found = rules.find(Teller(extract.Macros(modules=[module(code)])))
    assert [(r["kind"], r["line"]) for r in found] == [("constant", 1), ("condition", 5), ("rounding", 7)] and found[1]["comment"] == "本社の指示"          # looking for an empty cell is no rule


@pytest.mark.parametrize("line,code", [('On Error Resume Next', "error_hidden"), ('p = "\\\\server\\a\\"', "path"), ("x = Round(y, 0)", "bankers"), ('Range("A1:A500").ClearContents', "fixed_range"), ('ws.Protect "abc"', "password"), ("Application.EnableEvents = False", "left_off"), ('x = "taro@example.com"', "personal")])
def test_risks(line, code):
    m = extract.Macros(modules=[module(f"Sub T()\n{line}\nEnd Sub")])
    found = risks.find(m, convert.convert(m.modules))
    assert code in {r["code"] for r in found} and Texts("ja").has(f"risk.{code}") and Texts("ja").has(f"risk.{code}_do")


def test_a_typing_error_in_a_name_is_noticed():
    m = extract.Macros(modules=[module("Sub T()\nsaigo = 5\nFor i = 1 To saigo\nNext\nMsgBox saigou\nEnd Sub")])
    r = next(r for r in risks.find(m, convert.convert(m.modules)) if r["code"] == "typo")
    assert r["params"] == {"a": "saigou", "b": "saigo"} and r["line"] == 5


def test_passwords_are_shown_nowhere(home):
    work = Work(Shelf())
    ask = Ask(Core("macrorescue"), work.shelf, work)
    m = next(m for m in work.shelf.all() if m["title"] == "請求書作成")
    for lang in LANGS:
        assert "keiri2015" not in json.dumps(work.report(m["id"], lang), ensure_ascii=False)
    assert "keiri2015" not in json.dumps(ask.pieces(m["id"]), ensure_ascii=False) and secret.mask('cn.Open "Uid=a;Pwd=zz9;"') == 'cn.Open "Uid=a;Pwd=＊＊＊;"'


def test_values_are_followed_back_through_variables_columns_and_functions():
    m = module('Sub T()\nIf Cells(1, 1) = "X" Then a = 5\nCells(2, 4) = a\nb = Cells(2, 4) + F(1)\nCells(3, 1) = b\nEnd Sub\nFunction F(x)\nF = 9\nEnd Function')
    assert set(flow.Flow([m]).back("Module1", 5)) == {("Module1", n) for n in (5, 4, 3, 2, 8)}


# ---------------------------------------------------------------- handover, AI, addresses
def test_handover_document_in_three_languages(home):
    work = Work(Shelf())
    m = next(m for m in work.shelf.all() if m["title"] == "月次売上集計")
    work.run(m["id"], "月次集計", "recorded", "rewritten", "2026-07-01")
    rule = next(r for r in work.report(m["id"])["rules"] if "T015" in r["text"])
    work.shelf.update(m["id"], {"notes": {"purpose": "毎月の請求の準備"}, "rule": {"key": rule["key"], "state": "ask", "memo": "営業の佐藤さんに聞く"}})
    for lang in LANGS:
        text = read_file("h.docx", handover.build(work.report(m["id"], lang), work.shelf.runs(m["id"])[0], lang))
        assert "毎月の請求の準備" in text and "営業の佐藤さんに聞く" in text and "T015" in text and "1132421" in text
        assert not re.search(r"\b(?:doc|open|cmp|rules|risks|risk|note|hand|x|start|sample)\.[a-z_]+\b|\{\w+\}", text), lang


def test_question_is_answered_with_line_numbers(home, model):
    core = Core("macrorescue")
    work = Work(Shelf())
    core.settings.update({"engine": "local"})
    core.runtime.start(model("qwen3.5-4b"))
    try:
        m = next(m for m in work.shelf.all() if m["title"] == "月次売上集計")
        events = list(Ask(core, work.shelf, work).stream(m["id"], "コードが「T015」のとき、値引はいくらですか？"))
        kinds = [e["type"] for e in events]
        assert "checked" in kinds, kinds
        sources = next(e for e in events if e["type"] == "sources")["sources"]
        assert any("80行目" in s["text"] and s["from"] <= 80 <= s["to"] for s in sources)
        assert [e["type"] for e in Ask(core, work.shelf, work).purpose(m["id"])][0] == "sources"
    finally:
        core.close()


def test_without_ai_the_nearest_parts_are_shown(home):
    core = Core("macrorescue")
    work = Work(Shelf())
    core.settings.update({"engine": "none"})
    events = list(Ask(core, work.shelf, work).stream(work.shelf.all()[0]["id"], "消費税の端数は？"))
    assert events[0]["type"] == "sources" and events[-1]["type"] == "no_ai"


def test_confidential_macros_stay_on_this_pc(home, api):
    core = Core("macrorescue")
    work = Work(Shelf())
    m = work.shelf.all()[0]
    work.shelf.update(m["id"], {"level": "confidential"})
    core.settings.update({"engine": "auto", "provider": "openai", "provider_model": "x", "provider_url": api.url if hasattr(api, "url") else "", "external_max": "internal"})
    route = next((e for e in Ask(core, work.shelf, work).stream(m["id"], "値引は？") if e["type"] in ("route", "confirm")), {})
    assert route.get("destination") != "external"


@pytest.fixture
def client(home):
    with TestClient(create_app(autostart=False), base_url="http://127.0.0.1:8769") as c:
        yield c


def test_addresses(client, tmp_path):
    first = client.get("/api/macros").json()[0]
    assert first["title"] == "月次売上集計" and first["state"] == "new"
    form = {"entry": "月次集計", "old": "file", "new": "python", "day": "2026-07-01"}
    files = {"old_file": ("後.xlsx", (SAMPLES / "月次売上集計_実行後.xlsx").read_bytes(), XLSX)}
    r = client.post(f"/api/macros/{first['id']}/runs", data=form, files=files).json()
    assert r["compare"]["same"] and client.get(f"/api/macros/{first['id']}/runs/{r['id']}/new.xlsx").status_code == 200
    assert client.get(f"/api/macros/{first['id']}/runs/{r['id']}/cells", params={"which": "new", "sheet": "月次集計"}).json()["rows"][4][1] == "ひいらぎ工務店"
    assert client.post(f"/api/macros/{first['id']}/runs", data=form).json()["error"]["code"] == "bad_input"          # no file
    assert client.post(f"/api/macros/{first['id']}/runs", data=form, files={"old_file": ("x.xlsx", b"no", XLSX)}).json()["error"]["code"] == "macro_book_unreadable"
    assert len(client.get(f"/api/macros/{first['id']}").json()["runs"]) == 1          # a failed one leaves nothing behind
    for path in (f"/api/macros/{first['id']}/runs/{r['id']}/..%2F..%2Fsource.xlsx", f"/api/macros/{first['id']}/runs/{r['id']}/source.xlsx", "/api/macros/99"):
        assert client.get(path).status_code == 404
    assert client.get(f"/api/macros/{first['id']}/handover.docx").headers["content-type"].startswith("application/vnd.openxml")
    assert client.get("/api/macros", headers={"Origin": "http://evil.example"}).status_code in (200, 403)
    assert client.post("/api/samples", headers={"Origin": "http://evil.example"}).status_code == 403
    saved = client.get("/core/savings").json()
    assert {"macro_compared", "macro_handover"} <= set(re.findall(r"macro_\w+", json.dumps(saved)))


def test_answers_given_at_the_same_moment_are_all_kept(client):
    first = client.get("/api/macros").json()[0]
    keys = [r["key"] for r in client.get(f"/api/macros/{first['id']}").json()["rules"]]
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda k: client.put(f"/api/macros/{first['id']}", json={"rule": {"key": k, "state": "ask", "memo": k}}), keys))
    assert all(r["state"] == "ask" and r["memo"] == r["key"] for r in client.get(f"/api/macros/{first['id']}").json()["rules"])


def test_code_with_a_password_waits_for_a_yes(client, monkeypatch, tmp_path):
    monkeypatch.setattr(extract, "_locked", lambda _p: True)
    file = macro_file(tmp_path / "k.xlsm", ("M", "standard", 'Sub T()\nRange("A1") = "秘密の式"\nEnd Sub'))
    m = client.post("/api/macros", files={"file": ("k.xlsm", file.read_bytes(), XLSX)}).json()
    r = client.get(f"/api/macros/{m['id']}").json()
    assert r["locked"] and "秘密の式" not in json.dumps(r, ensure_ascii=False)
    assert client.get(f"/api/macros/{m['id']}/handover.docx").status_code == 403 and client.get(f"/api/macros/{m['id']}/python.zip?entry=T").status_code == 403
    assert not client.put(f"/api/macros/{m['id']}", json={"allowed": True}).json()["locked"]


def test_mcp_tools_only_read_and_leave_out_confidential_ones(client):
    def call(name, **arguments):
        r = client.post("/mcp/", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}}, headers={"Accept": "application/json, text/event-stream"}).json()
        return json.dumps(r, ensure_ascii=False)
    first = client.get("/api/macros").json()[0]
    assert "月次売上集計" in call("list_macros") and "T015" in call("explain_macro", macro_id=first["id"])
    client.put(f"/api/macros/{first['id']}", json={"level": "confidential"})
    assert "月次売上集計" not in call("list_macros") and "T015" not in call("explain_macro", macro_id=first["id"])


def test_languages_have_the_same_keys():
    texts = {p.stem: json.loads(p.read_text("utf-8")) for p in LOCALES.glob("*.json")}
    assert set(texts) >= set(LANGS) and all(set(t) == set(texts["ja"]) for t in texts.values())
    for key, ja in texts["ja"].items():
        for lang in ("zh", "en"):
            assert set(re.findall(r"\{\w+\}", ja)) == set(re.findall(r"\{\w+\}", texts[lang][key])), (lang, key)
    code = "".join((HERE.parent / "macrorescue" / f).read_text("utf-8") for f in ("static/app.js", "handover.py", "work.py"))
    everything = i18n.bundle("ja", LOCALES)
    for key in set(re.findall(r'\bt\("([a-z_]+\.[a-z_]+)"', code)):
        assert key in everything, key
