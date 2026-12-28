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

from ai_core import i18n, keys
from ai_core.core import Core
from ai_core.errors import AIError
from ai_core.files import read_file
from macrorescue import compare, convert, extract, flow, handover, new_worker, ovba, risks, rules, run_new, run_old, secret, vba, workbook
from macrorescue.app import LOCALES, create_app
from macrorescue.ask import Ask
from macrorescue.shelf import RECORDED, SAMPLE_FILES, SAMPLES, Shelf
from macrorescue.tell import Teller, Texts
from macrorescue.work import Work

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "scripts")]
import vba_writer  # noqa: E402

CASES = sorted(p.parent for p in (HERE / "cases").glob("*/*/note.json"))          # en: British macros, ja: Japanese ones
CLOCK = dt.datetime(2026, 12, 22, 10, 0)
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
LANGS = ("en", "ja", "zh")
REGION = {"en": "en-GB", "ja": "ja-JP"}
MONTH = {"entry": "MonthlySummary", "day": "2026-12-01"}


def module(code: str) -> vba.Module:
    return vba.parse(code + "\n")


def case_name(case: Path) -> str:
    return f"{case.parent.name}-{case.name}"


def converted(case: Path, entry: str = ""):
    return convert.convert([module((case / "macro.bas").read_text("utf-8"))], entry=entry, region=REGION[case.parent.name])


def function(expression: str, region: str = "en-GB"):
    """The value of a VBA expression, by way of the conversion"""
    done = convert.convert([module(f"Function F()\nF = {expression}\nEnd Function")], region=region)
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
    for row in [("Code", "Qty", "Amount", "Date"), ("A01", 10, 100, dt.datetime(2026, 4, 5)), ("B02", 20, 250), ("A03", 15, 300), ("B02", 30, 410), ("C05", 25, 90)]:
        ws.append(row)
    wb.create_sheet("Sheet2")
    wb.save(tmp_path / "in.xlsx")
    return tmp_path / "in.xlsx"


def macro_file(path: Path, *modules, page=1252) -> Path:
    """A workbook with macros, made without Excel"""
    plain = io.BytesIO()
    wb = openpyxl.Workbook()
    wb.active.title = "Table"
    wb.save(plain)
    with zipfile.ZipFile(plain) as a, zipfile.ZipFile(path, "w") as b:
        for n in a.namelist():
            b.writestr(n, a.read(n))
        b.writestr("xl/vbaProject.bin", vba_writer.project([("ThisWorkbook", "workbook", ""), *modules], page))
    return path


# ---------------------------------------------------------------- reading
@pytest.mark.parametrize("page,region,text,name,line", [
    (1252, "en-GB", 'Sub Total()\n    \'note "quoted"\n    MsgBox "VAT is 20%, £5 at the Café" & vbCrLf & "½ day"\nEnd Sub', "AVeryLongModule", "Row"),
    (932, "ja-JP", 'Sub 集計()\n    \'メモ "引用"\n    MsgBox "税率は10％です。" & vbCrLf & "①～③"\nEnd Sub', "長いモジュール", "行")])
def test_macros_come_out_of_a_workbook_as_they_were(tmp_path, page, region, text, name, line):
    """Two code pages: the one of a British and the one of a Japanese Windows. The language of the code tells how its PC wrote dates."""
    long = "\n".join(f"Sub Step{i}()\n    Cells({i}, 1).Value = \"{line}{i}\"\nEnd Sub" for i in range(600))          # more than one compressed chunk
    m = extract.read(macro_file(tmp_path / "a.xlsm", ("Module1", "standard", text), (name, "standard", long), page=page))
    assert [x.name for x in m.modules] == ["Module1", name] and m.texts["Module1"].strip() == text and m.texts[name].strip() == long
    assert len(m.modules[1].procs) == 600 and not m.locked and m.workbook and m.region == region


def test_compression_goes_both_ways():
    for data in (b"", b"a", b"abc" * 3000, bytes(range(256)) * 20, "£12.50 for the café".encode("cp1252") * 900):
        back = ovba.decompress(ovba.compress(data))
        assert back[:len(data)] == data and not back[len(data):].strip(b"\0")
    with pytest.raises(ValueError):
        ovba.decompress(b"\x02abc")


def test_samples_have_buttons_keys_and_sheet_names():
    a, b = extract.read(SAMPLES / SAMPLE_FILES[0]), extract.read(SAMPLES / SAMPLE_FILES[2])
    assert a.buttons == [{"sheet": "Summary", "label": "Run summary", "macro": "MonthlySummary"}] and a.sheets["Sheet1"] == "Sales lines"
    assert b.shortcuts == {"TidyMembers": "Ctrl+Shift+M"} and b.modules[-1].lines[0].startswith("' Trade Club members")          # the hidden Attribute lines are not counted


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


@pytest.mark.parametrize("name,data,code", [("a.xlsm", b"PK\x03\x04 broken", "macro_broken"), ("a.xls", b"no excel", "macro_not_excel"), ("a.pdf", b"x", "macro_type"), ("a.bas", b"Just a letter.", "macro_no_macros")])
def test_files_that_cannot_be_read(home, name, data, code):
    shelf = Shelf()
    before = len(shelf.all())
    with pytest.raises(AIError) as e:
        shelf.add(name, data)
    assert e.value.code == code and len(shelf.all()) == before


def test_exported_code_is_read_in_the_old_encoding(home):
    """cp932 is what a Japanese Excel exports; a British file is read as cp1252"""
    m = Shelf().add("月次.bas", 'Attribute VB_Name = "集計"\r\nSub 実行()\r\n Range("A1") = "済"\r\nEnd Sub\r\n'.encode("cp932"))
    r = Work(Shelf()).report(m["id"])
    assert r["modules"][0]["name"] == "集計" and r["entries"][0]["name"] == "実行" and not r["workbook"] and r["region"] == "ja-JP"
    m = Shelf().add("fees.bas", 'Attribute VB_Name = "Fees"\r\nSub Run()\r\n Range("A1") = "£5 – Café"\r\nEnd Sub\r\n'.encode("cp1252"))
    r = Work(Shelf()).report(m["id"])
    assert "£5 – Café" in "".join(r["modules"][0]["code"]) and r["region"] == "en-GB"


# ---------------------------------------------------------------- the parser
def test_no_line_gets_lost():
    m = module("Sub T()\nIf a Then If b Then c = 1\nmark:\nIf a Then x = 1: If b Then c = 1 Else c = 2\nd = 1\nGoTo mark\nEnd Sub")
    kinds = [(n.kind, n.line) for n in m.procs[0].body]
    assert kinds == [("If", 2), ("Label", 3), ("If", 4), ("Let", 5), ("GoTo", 6)] and not m.unknown


def test_every_independent_macro_is_read_completely():
    for case in CASES:
        m = module((case / "macro.bas").read_text("utf-8"))
        assert not m.unknown, (case_name(case), [u.text for u in m.unknown])


def test_a_line_that_cannot_be_read_is_reported():
    m = module("Sub T()\nx = = 3\ny = 1\nEnd Sub")
    done = convert.convert([m])
    assert [(p.line, p.kind) for p in done.problems] == [(2, "unknown")] and "not_converted(2" in done.code


# ---------------------------------------------------------------- the conversion
@pytest.mark.parametrize("part", range(4))
def test_expressions_have_the_value_of_vba(part):
    """256 expressions, most of them for a British Excel, some for an American and a Japanese one. 171 were compared with the documentation of VBA; the 85 about regional settings rest on knowledge of VBA (see README)."""
    known = [(region, e, v) for region, all_ in json.loads((HERE / "expressions.json").read_text("utf-8")).items() for e, v in all_.items()]
    wrong = {(region, e): (got, v) for region, e, v in known[part::4] if (got := function(e, region)) != v}
    assert not wrong


def test_the_region_of_the_old_pc_counts_and_not_the_one_of_this_pc():
    assert [function('CDate("04/05/2026") + 0', r) for r in ("en-GB", "en-US")] == ["Date:04/05/2026", "Date:4/5/2026"]
    assert [function('Day(CDate("04/05/2026"))', r) for r in ("en-GB", "en-US")] == ["Long:4", "Long:5"] and function('Day("2026/4/5")', "ja-JP") == "Long:5"
    assert convert.convert([module("Sub T()\nEnd Sub")], region="xx").code.count('app.region = "en-GB"') == 1          # what is unknown is British


def test_rounding_goes_to_the_even_side():
    assert [function(f"Round({x})") for x in ("0.5", "1.5", "2.5", "-2.5")] == ["Double:0", "Double:2", "Double:2", "Double:-2"]
    assert function("Application.WorksheetFunction.Round(2.5, 0)") == "Double:3" and function("CInt(2.5) + CLng(3.5)") == "Long:6"


@pytest.mark.parametrize("part", range(4))
def test_common_ways_to_write_things(small, tmp_path, part):
    """122 short macros. The results were read one by one before they became the expected ones."""
    for item in json.loads((HERE / "idioms.json").read_text("utf-8"))[part::4]:
        region = item.get("region", "en-GB")
        done = convert.convert([module(item["vba"])], region=region)
        got = run_here(done, done.names["T"], small, tmp_path)
        assert got["status"] == item["status"], (item["vba"], got["error"])
        if got["status"] == "ok":
            c = compare.compare(small, Path(got["output"]), region=region)
            assert {f"{x['sheet']}!{x['cell']}": x["new"] for x in c["diffs"]} == item["cells"], item["vba"]
            assert item["looks"] is None or sorted(f"{x['sheet']}!{x['cell']}" for x in c["look_diffs"]) == item["looks"], item["vba"]
            assert c["only_new"] == item["new"] and c["only_old"] == item["gone"], item["vba"]


@pytest.mark.parametrize("case", CASES, ids=case_name)
def test_independent_macros_give_the_same_cells(case, tmp_path):
    """Written without knowledge of the converter. a01-a20 were used while it was built, b01-b20 only for one final measurement (see README)."""
    note = json.loads((case / "note.json").read_text("utf-8"))
    done = converted(case, note["entry"])
    if note["external"]:
        assert any(p.kind == "outside" for p in done.problems)
        return
    answers = [d["answer"] for d in note["dialogs"] if d.get("answer")]
    got = run_new.run(done.code, done.lines, done.names[note["entry"]], case / "input.xlsx", tmp_path, dt.datetime.fromisoformat(note["today"] + "T10:00:00"), answers)
    assert got["status"] == "ok", got["error"]
    c = compare.compare(case / "expected.xlsx", Path(got["output"]), case / "input.xlsx", got["writes"], REGION[case.parent.name])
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
        code = converted(case).code
        assert re.findall(r"^\s*(?:import|from) .*", code, re.M) == ["from vba_runtime import *  # noqa: F403"], case_name(case)


def test_names_in_a_made_up_workbook_cannot_smuggle_in_code(home, tmp_path):
    evil = 'M"""\nimport os\nos.system("x")\n"""'
    done = convert.convert([vba.parse('Sub T()\nRange("A1") = 1\nEnd Sub\n', evil), vba.parse("Sub U()\nEnd Sub\n", "B")], entry="T", title=evil)
    assert not run_new.suspicious(done.code) and "\nimport" not in done.code
    m = extract.read(macro_file(tmp_path / "e.xlsm", ('M"""x', "standard", 'Sub T()\nRange("A1") = 1\nEnd Sub')))
    assert m.modules[-1].name == "M___x"
    for code in ("import os", "from os import system", "from vba_runtime import *\nopen('x')", "from vba_runtime import *\napp.__class__", "eval('1')"):
        assert run_new.suspicious(code) and run_new.run(code, {}, "T", tmp_path / "e.xlsm", tmp_path)["status"] == "bug"
    for case in CASES:
        assert not run_new.suspicious(converted(case).code), case_name(case)


def test_damaged_files_give_a_message_and_not_a_crash(home, tmp_path):
    rnd, good = random.Random(5), zipfile.ZipFile(SAMPLES / SAMPLE_FILES[0]).read("xl/vbaProject.bin")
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
    first = shelf.all()[0]
    r = work.run(first["id"], MONTH["entry"], "recorded", "python", MONTH["day"])
    assert r["compare"]["same"] and r["compare"]["cells"] == 597 and r["compare"]["changed"] == 66 and not r["compare"]["looks"]
    assert [(m["line"], m["part"]) for m in r["missed"]] == [(43, True), (90, False)] and r["messages"][0]["text"] == "November is done: 9 customers"          # nobody sent anything back in this data
    assert work.cards()[0]["state"] == "same"


def test_differences_lead_to_the_rules_that_were_overlooked(home):
    work = Work(Shelf())
    first = work.shelf.all()[0]
    r = work.run(first["id"], MONTH["entry"], "recorded", "rewritten", MONTH["day"])
    known = {x["key"]: x for x in work.report(first["id"])["rules"]}
    assert r["compare"]["differ"] == 7 and {d["at"][1] for d in r["compare"]["diffs"]} == {45, 52, 53, 54, 65}
    assert ("G5", "£26.00", "£27.00") in {(d["cell"], d["old"], d["new"]) for d in r["compare"]["diffs"]}          # amounts as the sheet shows them
    assert "C015" in known[r["behind"]["modSummary:45"][0]]["text"] and any("rounded" in known[k]["text"] for k in r["behind"]["modSummary:54"][:2])


def test_a_macro_with_outside_effects_is_never_started(home, monkeypatch):
    work = Work(Shelf())
    m = work.shelf.all()[1]
    monkeypatch.setattr(run_new, "run", lambda *a, **k: pytest.fail("started"))
    monkeypatch.setattr(run_old, "with_excel", lambda *a, **k: pytest.fail("started"))
    for old, new in (("none", "python"), ("excel", "file")):
        with pytest.raises(AIError) as e:
            work.run(m["id"], "SendInvoices", old, new, files={"new": b""})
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
    first = work.shelf.all()[2]
    with zipfile.ZipFile(io.BytesIO(work.package(first["id"], "TidyMembers"))) as z:
        assert set(z.namelist()) == {"macro.py", "vba_runtime.py", "requirements.txt", "run.bat", "README.txt"}
        z.extractall(tmp_path / "x")
    if list(Path(sys.executable).parent.glob("python*._pth")):
        pytest.skip("the embedded Python of the Windows package does not look next to the program")
    done = subprocess.run([sys.executable, "-X", "utf8", "macro.py", str(SAMPLES / SAMPLE_FILES[2]), str(tmp_path / "out.xlsx")], cwd=tmp_path / "x", capture_output=True, timeout=60)
    assert done.returncode == 0, done.stderr.decode()
    ws = openpyxl.load_workbook(tmp_path / "out.xlsx").active
    assert [c.value for c in ws[4]][:4] == ["M0003", "Siobhan O'brien", "ZZ99 4CD", "07700900173"] and ws["G6"].value == "Gold" and ws["D5"].value == "01632960188"
    assert ws["E3"].value.date() == dt.date(2021, 5, 10) and ws["E4"].value.date() == dt.date(2016, 2, 29)          # joined on 5 October: Excel reads the text of the macro month first, and so does the new program


# ---------------------------------------------------------------- explaining
def explained(code: str, lang="en", heads=None) -> list[str]:
    macros = extract.Macros(modules=[module(code)])
    t = Teller(macros, heads, lang)
    return [s["text"] for p in macros.modules[0].procs for s in t.proc(p.name).steps]


def test_explanation_uses_the_headings_of_the_sheet():
    heads = {"Sales": {0: 1, 2: "Rep", 3: "Amount"}}
    out = explained('Sub T()\nSet ws = Worksheets("Sales")\nFor i = 2 To ws.Cells(ws.Rows.Count, 1).End(xlUp).Row\nIf ws.Cells(i, 3).Value >= 1000 And ws.Cells(i, 2) <> "" Then ws.Cells(i, 3).Value = 0\nNext\nEnd Sub', heads=heads)
    assert out[1] == "For each row from 2 to the last row with data in column A of sheet “Sales” (i is the row number)"
    assert out[2] == "If “Amount” (column C, row i) of sheet “Sales” is 1000 or more, and “Rep” (column B, row i) of sheet “Sales” is not empty"


@pytest.mark.parametrize("line,words", [
    ("x = Left(a, 1) & \" \" & b", "Set x to the first character of a followed by a space followed by b"), ("x = DateSerial(Year(d), Month(d) + 2, 0)", "Set x to the last day of the month after d"), ("If d < #4/1/2026# Then x = 1", "If d is before 1 April 2026"),
    ("x = Round(a * 0.2, 2)", "Set x to (a × 0.2) rounded to 2 decimals (exact halves go to the even side)"), ("x = WorksheetFunction.Round(a, 0)", "Set x to a rounded half up to a whole number"), ("Columns(\"C:E\").NumberFormat = \"@\"", "Make columns C to E a text field, so that nothing typed in is turned into a number"),
    ('Worksheets("Form").Copy After:=Worksheets(Worksheets.Count)', "Copy sheet “Form” and put the copy behind the last sheet")])
def test_plain_english(line, words):
    assert explained(f"Sub T()\n{line}\nEnd Sub")[0] == words


def test_a_variable_is_explained_by_the_column_it_came_from():
    """Also inside a function that only gets it handed over; and not when it can come from two places"""
    code = 'Sub T()\nSet ws = Worksheets("Sales")\nFor i = 2 To 9\nc = Trim(ws.Cells(i, 1).Value)\nn = ws.Cells(i, 2)\nIf i > 5 Then n = ws.Cells(i, 3)\nIf c = "" Or n > 3 Then x = Rate(c, n)\nNext\nEnd Sub\nFunction Rate(code, much)\nSelect Case code\nCase "C015": Rate = 0.12\nEnd Select\nIf much > 100 Then Rate = 0.05\nEnd Function'
    out = explained(code, heads={"Sales": {0: 1, 1: "Customer code", 2: "Qty", 3: "Boxes"}})
    assert "If c (“Customer code”) is empty, or n is more than 3" in out and "Depending on code (“Customer code”)" in out and "If much is more than 100" in out


def test_a_code_in_a_rule_gets_its_name_from_the_data(home):
    """C015 says nothing to the person who takes over; the sales lines tell who it is"""
    work = Work(Shelf())
    first = work.shelf.all()[0]
    assert {r["line"]: r["who"] for r in work.report(first["id"])["rules"] if r["who"]} == {81: "“C015” is “Northmere Packaging” in the data"}
    path = SAMPLES / SAMPLE_FILES[0]
    assert workbook.beside(path, "Sales lines", 3, "C999") == "" and workbook.beside(path, "Sales lines", 5, "Owen") == "" and workbook.beside(path, "none", 1, "x") == ""          # unknown, next to different goods, no such sheet
    assert next(p for p in work.report(first["id"])["procs"] if p["name"] == "MonthlySummary")["clears"] == ["Clear the contents of A5:H200 of sheet “Summary”"]


def test_the_same_line_in_japanese_and_chinese():
    code = 'Sub T()\nIf d < #4/1/2026# Then x = Round(a * 0.2, 0)\nEnd Sub'
    assert explained(code, "ja") == ["もし、dが 2026年4月1日 より前なら", "x は （a × 0.2）を整数に丸めた値（ちょうど半分は偶数側）"] and explained(code, "zh")[0] == "如果d早于2026年4月1日"


def test_every_sentence_exists_in_every_language():
    for case in CASES:
        macros = extract.Macros(modules=[module((case / "macro.bas").read_text("utf-8"))])
        heads = workbook.heads(case / "input.xlsx")
        for lang in LANGS:
            t = Teller(macros, heads, lang)
            told = [s for p in macros.modules[0].procs for s in t.proc(p.name).steps] + [{"text": r["text"], "kind": ""} for r in rules.find(t)]
            for s in told:
                assert not re.search(r"\b(?:x|rule)\.[a-z_.]+\b|\{\w+\}", s["text"]), (case_name(case), lang, s["text"])
            assert sum(s["kind"] == "unknown" for s in told) <= len(told) * .1, (case_name(case), [s["text"] for s in told if s["kind"] == "unknown"])


def test_buried_rules_are_found_with_their_reason():
    code = 'Const VAT = 0.2\nConst FIRST_ROW = 5\nSub T()\nFor i = FIRST_ROW To 10\n\'agreed with head office\nIf Cells(i, 1) = "C015" Then Cells(i, 3) = Int(Cells(i, 2) * 0.12)\nIf Cells(i, 1) = "" Then Exit For\nCells(i, 4) = Round(Cells(i, 3) * VAT, 2)\nIf Cells(i, 2) > 0 Then Cells(i, 5) = Cells(i, 2) * 1.05\nNext\nEnd Sub'
    found = rules.find(Teller(extract.Macros(modules=[module(code)])))
    assert [(r["kind"], r["line"]) for r in found] == [("constant", 1), ("condition", 6), ("rounding", 8), ("number", 9)] and found[1]["comment"] == "agreed with head office"          # where a table begins and looking for an empty cell are no rules


@pytest.mark.parametrize("line,code", [('On Error Resume Next', "error_hidden"), ('p = "\\\\server\\a\\"', "path"), ("x = Round(y, 0)", "bankers"), ('Range("A1:A500").ClearContents', "fixed_range"), ('ws.Protect "abc"', "password"), ("Application.EnableEvents = False", "left_off"), ('x = "karen@example.com"', "personal"),
                                       ('Cells(2, 1) = Format(d, "dd/mm/yyyy")', "date_text"), ('x = DateDiff("yyyy", a, Date)', "years_counted"), ('x = DateDiff("m", a, Date)', "months_counted")])
def test_risks(line, code):
    m = extract.Macros(modules=[module(f"Sub T()\n{line}\nEnd Sub")])
    found = risks.find(m, convert.convert(m.modules))
    assert code in {r["code"] for r in found} and Texts("en").has(f"risk.{code}") and Texts("en").has(f"risk.{code}_do")


def test_only_japanese_macros_are_warned_about_the_order_of_japanese_words():
    for region in ("en-GB", "ja-JP"):
        m = extract.Macros(modules=[module('Sub T()\nRange("A1:B9").Sort Key1:=Range("A1")\nEnd Sub')], region=region)
        assert ("sort_kana" in {r["code"] for r in risks.find(m, convert.convert(m.modules))}) == (region == "ja-JP")


def test_a_typing_error_in_a_name_is_noticed():
    m = extract.Macros(modules=[module("Sub T()\nlastrow = 5\nFor i = 1 To lastrow\nNext\nMsgBox lastrw\nEnd Sub")])
    r = next(r for r in risks.find(m, convert.convert(m.modules)) if r["code"] == "typo")
    assert r["params"] == {"a": "lastrw", "b": "lastrow"} and r["line"] == 5


def test_passwords_are_shown_nowhere(home):
    work = Work(Shelf())
    ask = Ask(Core("macrorescue"), work.shelf, work)
    m = work.shelf.all()[1]
    for lang in LANGS:
        assert "accounts2015" not in json.dumps(work.report(m["id"], lang), ensure_ascii=False)
    assert all("accounts2015" not in json.dumps(ask.pieces(m["id"], lang), ensure_ascii=False) for lang in LANGS) and secret.mask('cn.Open "Uid=a;Pwd=zz9;"') == 'cn.Open "Uid=a;Pwd=***;"'
    assert secret.mask('strPW = "zz9": Passenger = "Smith"') == 'strPW = "***": Passenger = "Smith"'


def test_values_are_followed_back_through_variables_columns_and_functions():
    m = module('Sub T()\nIf Cells(1, 1) = "X" Then a = 5\nCells(2, 4) = a\nb = Cells(2, 4) + F(1)\nCells(3, 1) = b\nEnd Sub\nFunction F(x)\nF = 9\nEnd Function')
    assert set(flow.Flow([m]).back("Module1", 5)) == {("Module1", n) for n in (5, 4, 3, 2, 8)}


# ---------------------------------------------------------------- handover, AI, addresses
def test_handover_document_in_three_languages(home):
    work = Work(Shelf())
    m = work.shelf.all()[0]
    work.run(m["id"], MONTH["entry"], "recorded", "rewritten", MONTH["day"])
    rule = next(r for r in work.report(m["id"])["rules"] if "C015" in r["text"])
    work.shelf.update(m["id"], {"notes": {"purpose": "Figures for the monthly sales meeting"}, "rule": {"key": rule["key"], "state": "ask", "memo": "ask Owen Price in sales"}})
    for lang in LANGS:
        text = read_file("h.docx", handover.build(work.report(m["id"], lang), work.shelf.runs(m["id"])[0], lang))
        assert "Figures for the monthly sales meeting" in text and "ask Owen Price in sales" in text and "C015" in text and "£9,570.42" in text and ("1 December 2026" if lang == "en" else "2026-12-01") in text
        assert not re.search(r"\b(?:doc|open|cmp|rules|risks|risk|note|hand|x|start|sample)\.[a-z_]+\b|\{\w+\}", text), lang


def test_question_is_answered_with_line_numbers(home, model):
    core = Core("macrorescue")
    work = Work(Shelf())
    core.settings.update({"engine": "local"})
    core.runtime.start(model("qwen3.5-4b"))
    try:
        m = work.shelf.all()[0]
        events = list(Ask(core, work.shelf, work).stream(m["id"], "What discount does customer C015 get?"))
        kinds = [e["type"] for e in events]
        assert "checked" in kinds, kinds
        sources = next(e for e in events if e["type"] == "sources")["sources"]
        assert any("Line 81, in LineDiscount:" in s["text"] and "0.12 (12%)" in s["text"] and s["from"] <= 81 <= s["to"] for s in sources)
        assert [e["type"] for e in Ask(core, work.shelf, work).purpose(m["id"])][0] == "sources"
        sources = next(e for e in Ask(core, work.shelf, work).stream(m["id"], "割引はいくらですか？", "ja") if e["type"] == "sources")["sources"]
        assert any("81行目（LineDiscount）：" in s["text"] for s in sources)          # an answer in Japanese is made from the Japanese explanation
    finally:
        core.close()


def test_without_ai_the_nearest_parts_are_shown(home):
    core = Core("macrorescue")
    work = Work(Shelf())
    core.settings.update({"engine": "none"})
    events = list(Ask(core, work.shelf, work).stream(work.shelf.all()[0]["id"], "How is the VAT rounded?"))
    assert events[0]["type"] == "sources" and events[-1]["type"] == "no_ai"


def test_confidential_macros_stay_on_this_pc(home, api):
    core = Core("macrorescue")
    work = Work(Shelf())
    m = work.shelf.all()[0]
    work.shelf.update(m["id"], {"level": "confidential"})
    keys.save("compatible", "sk-test-000000000000")          # gitleaks:allow
    core.settings.update({"engine": "auto", "provider": "compatible", "provider_model": "fake-1", "provider_url": api.url + "/v1", "external_max": "internal", "confirm_external": False})
    list(Ask(core, work.shelf, work).stream(m["id"], "Who gets a discount?"))
    assert api.requests == []
    work.shelf.update(m["id"], {"level": "internal"})          # the same settings do send when the level allows it, so the check above can fail
    list(Ask(core, work.shelf, work).stream(m["id"], "Who gets a discount?"))
    assert api.requests


@pytest.fixture
def client(home):
    with TestClient(create_app(autostart=False), base_url="http://127.0.0.1:8769") as c:
        yield c


def test_addresses(client, tmp_path):
    first = client.get("/api/macros").json()[0]
    assert first["title"] == "Monthly sales summary" and first["state"] == "new"
    form = {**MONTH, "old": "file", "new": "python"}
    files = {"old_file": ("after.xlsx", (SAMPLES / RECORDED["after"]).read_bytes(), XLSX)}
    r = client.post(f"/api/macros/{first['id']}/runs", data=form, files=files).json()
    assert r["compare"]["same"] and client.get(f"/api/macros/{first['id']}/runs/{r['id']}/new.xlsx").status_code == 200
    assert client.get(f"/api/macros/{first['id']}/runs/{r['id']}/cells", params={"which": "new", "sheet": "Summary"}).json()["rows"][4][:6] == ["C001", "Tindlewood Stationers", "£1,060.00", "£0.00", "£212.00", "£1,272.00"]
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


def test_the_region_can_be_changed(client):
    """A macro from an American PC: 04/05/2026 is 5 April there"""
    file = b'Sub T()\r\nRange("A1").Value = CDate("04/05/2026")\r\nRange("A2").Value = Format(2, "Currency")\r\nEnd Sub\r\n'
    m = client.post("/api/macros", files={"file": ("us.bas", file, "text/plain")}).json()
    book = io.BytesIO()
    openpyxl.Workbook().save(book)

    def cells():
        r = client.post(f"/api/macros/{m['id']}/runs", data={"entry": "T", "old": "none", "new": "python"}, files={"before_file": ("b.xlsx", book.getvalue(), XLSX)}).json()
        return [x[0] for x in client.get(f"/api/macros/{m['id']}/runs/{r['id']}/cells", params={"which": "new", "sheet": "Sheet"}).json()["rows"]]
    assert client.get(f"/api/macros/{m['id']}").json()["region"] == "en-GB" and cells() == ["04/05/2026", "£2.00"]
    assert client.put(f"/api/macros/{m['id']}", json={"region": "en-US"}).json()["region"] == "en-US" and cells() == ["04/05/2026", "$2.00"]
    assert 'app.region = "en-US"' in "".join(x["text"] for x in client.get(f"/api/macros/{m['id']}").json()["python"])
    assert client.put(f"/api/macros/{m['id']}", json={"region": "xx"}).status_code == 400


def test_answers_given_at_the_same_moment_are_all_kept(client):
    first = client.get("/api/macros").json()[0]
    keys = [r["key"] for r in client.get(f"/api/macros/{first['id']}").json()["rules"]]
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda k: client.put(f"/api/macros/{first['id']}", json={"rule": {"key": k, "state": "ask", "memo": k}}), keys))
    assert all(r["state"] == "ask" and r["memo"] == r["key"] for r in client.get(f"/api/macros/{first['id']}").json()["rules"])


def test_code_with_a_password_waits_for_a_yes(client, monkeypatch, tmp_path):
    monkeypatch.setattr(extract, "_locked", lambda _p: True)
    file = macro_file(tmp_path / "k.xlsm", ("M", "standard", 'Sub T()\nRange("A1") = "the secret formula"\nEnd Sub'))
    m = client.post("/api/macros", files={"file": ("k.xlsm", file.read_bytes(), XLSX)}).json()
    r = client.get(f"/api/macros/{m['id']}").json()
    assert r["locked"] and "the secret formula" not in json.dumps(r, ensure_ascii=False)
    assert client.get(f"/api/macros/{m['id']}/handover.docx").status_code == 403 and client.get(f"/api/macros/{m['id']}/python.zip?entry=T").status_code == 403
    assert not client.put(f"/api/macros/{m['id']}", json={"allowed": True}).json()["locked"]


def test_mcp_tools_only_read_and_leave_out_confidential_ones(client):
    def call(name, **arguments):
        r = client.post("/mcp/", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}}, headers={"Accept": "application/json, text/event-stream"}).json()
        return json.dumps(r, ensure_ascii=False)
    first = client.get("/api/macros").json()[0]
    assert "Monthly sales summary" in call("list_macros") and "C015" in call("explain_macro", macro_id=first["id"])
    client.put(f"/api/macros/{first['id']}", json={"level": "confidential"})
    assert "Monthly sales summary" not in call("list_macros") and "C015" not in call("explain_macro", macro_id=first["id"])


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
