"""Builds the three sample workbooks (all data is fictional) and records what the old macro makes of the first one.

    python scripts/make_samples.py

Needs XlsxWriter and LibreOffice. The macros stand in scripts/samples_src as text.
"""
from __future__ import annotations

import datetime as dt
import random
import sys
import tempfile
from pathlib import Path

import openpyxl
import xlsxwriter

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE), str(HERE / "libreoffice")]
import run as libreoffice  # noqa: E402
import vba_writer  # noqa: E402

from macrorescue import extract  # noqa: E402

OUT = HERE.parent / "macrorescue" / "sample_data"
SOURCE = HERE / "samples_src"
CLOCK = dt.datetime(2026, 12, 1, 10, 0)
CUSTOMERS = [("C001", "Tindlewood Stationers"), ("C003", "Pellbrook Design"), ("C004", "Quillmere Logistics"), ("C007", "Hollowbrook Café"), ("C009", "Fennick & Pask"), ("C012", "Larkwell School"), ("C015", "Northmere Packaging"), ("C018", "Wexcliffe Garden Centre"), ("C021", "Dunmere Dental Practice")]
GOODS = [("Copier paper A4, 5 reams", 15), ("Ballpoint pens, black, 50", 6.5), ("Paper cups 8 oz, 1000", 27.5), ("Napkins, white, 2000", 18), ("Envelopes C5, 500", 11.5), ("Staples 26/6, 5000", 1.25), ("Till rolls, 20", 9.75), ("Office chair, grey", 120)]


def book(name: str, macros: list[tuple[str, str, str]], sheets, buttons=()) -> Path:
    """sheets: [(sheet name, function that fills it)]"""
    path = OUT / f"{name}.xlsm"
    with tempfile.TemporaryDirectory() as folder:
        project = Path(folder) / "vbaProject.bin"
        project.write_bytes(vba_writer.project([("ThisWorkbook", "workbook", ""), *((f"Sheet{i}", "sheet", "") for i in range(1, len(sheets) + 1)), *macros]))
        with xlsxwriter.Workbook(path) as wb:
            wb.set_properties({"title": name, "comments": "Made-up data (a sample of MacroRescue)", "created": dt.datetime(2026, 11, 2)})
            wb.set_vba_name("ThisWorkbook")
            wb.add_vba_project(str(project))
            for i, (title, fill) in enumerate(sheets, 1):
                ws = wb.add_worksheet(title)
                ws.set_vba_name(f"Sheet{i}")
                fill(wb, ws)
                for sheet, cell, macro, caption in buttons:
                    if sheet == title:
                        ws.insert_button(cell, {"macro": macro, "caption": caption, "width": 130, "height": 32})
    return path


def table(wb, ws, heads: list[str], rows: list[list], widths: list[int], first: int = 0, formats: dict[int, str] | None = None) -> None:
    head = wb.add_format({"bold": True, "bg_color": "#DCE6F1", "border": 1})
    styles = {c: wb.add_format({"num_format": f}) for c, f in (formats or {}).items()}
    for c, (h, w) in enumerate(zip(heads, widths)):
        ws.set_column(c, c, w)
        ws.write(first, c, h, head)
    for r, row in enumerate(rows, first + 1):
        for c, v in enumerate(row):
            if isinstance(v, dt.date):
                ws.write_datetime(r, c, dt.datetime(v.year, v.month, v.day), styles.get(c))
            elif v is not None:
                ws.write(r, c, v, styles.get(c))


def sales() -> list[list]:
    rnd = random.Random(1395)          # with this seed the commission of two customers is an exact half (£26.50, £44.50), so the way of rounding shows
    day, rows, number = dt.date(2026, 10, 12), [], 24101
    while day <= dt.date(2026, 12, 1):
        for _ in range(rnd.choice([0, 1, 1, 2, 3]) if day.weekday() < 5 else 0):
            code, name = rnd.choice(CUSTOMERS)
            goods, price = rnd.choice(GOODS)
            n = rnd.choice([1, 2, 3, 4]) if price > 50 else rnd.choice([1, 2, 3, 4, 5, 6, 8, 10, 12, 20, 100, 120])
            rows.append([day, number, code, name, rnd.choice(["Aisha", "Beth", "Owen"]), goods, n, price])
            if rnd.random() < .16:
                rows.append([day, number, code, name, rows[-1][4], "Delivery", 1, 7.5])
            number += 1
        day += dt.timedelta(days=1)
    return rows


def main() -> None:
    OUT.mkdir(exist_ok=True)
    text = {n: (SOURCE / f"{n}.bas").read_text("utf-8") for n in ("monthly summary", "invoices", "membership list")}

    def summary(wb, ws) -> None:
        ws.write("A1", "Monthly sales summary by customer", wb.add_format({"bold": True, "font_size": 14}))
        ws.write("A2", "Month")
        ws.write_datetime("B2", dt.datetime(2026, 11, 1), wb.add_format({"num_format": "mmmm yyyy", "bg_color": "#FFF9DB", "border": 1, "align": "left"}))
        table(wb, ws, ["Code", "Customer", "Net", "Discount", "VAT", "Total", "Commission", "Note"], [], [10, 26, 13, 11, 11, 13, 12, 14], 3)
    first = book("Monthly sales summary", [("modSummary", "standard", text["monthly summary"])],
                 [("Sales lines", lambda wb, ws: table(wb, ws, ["Date", "Invoice no.", "Code", "Customer", "Rep", "Product", "Qty", "Unit price"], sales(), [12, 11, 9, 26, 8, 28, 8, 11], 0, {0: "dd/mm/yyyy", 7: "£#,##0.00"})), ("Summary", summary)],
                 [("Summary", "J2", "MonthlySummary", "Run summary")])

    customers = [["C001", "Tindlewood Stationers", "accounts@tindlewood.example", 1287.6, 0], ["C004", "Quillmere Logistics", "invoices@quillmere.example", 0, 0], ["C015", "Northmere Packaging", "ledger@northmere.example", 4323.12, 1], ["C021", "Dunmere Dental Practice", "office@dunmere-dental.example", 584.1, 0]]

    def form(wb, ws) -> None:
        ws.set_column(0, 3, 18)
        for cell, v in (("A1", "INVOICE"), ("A2", "Brackenmoor Trading Ltd, 4 Tanner's Row, Ashcombe ZZ99 1AB"), ("C3", "Invoice date"), ("C10", "Amount due"), ("C11", "Please pay by")):
            ws.write(cell, v)
        ws.protect("accounts2015")
    book("Invoices", [("Module1", "standard", text["invoices"])], [("Customers", lambda wb, ws: table(wb, ws, ["Code", "Customer", "E-mail", "Amount due", "Terms"], customers, [10, 26, 32, 13, 8], 0, {3: "£#,##0.00"})), ("Template", form)], [("Customers", "G2", "SendInvoices", "Send invoices")])

    members = [["M0001", "harriet  LOWE", "zz991ab", "01632 960 101", dt.date(2012, 4, 2)], ["M0002", "Ravi Menon ", "ZZ99 2BD", "(01632) 960142", dt.date(2021, 10, 5)], ["M0003", "siobhan o'brien", "zz99 4 cd", "07700 900173", dt.date(2016, 2, 29)], ["M0004", "Gareth pugh", "ZZ988EF", 1632960188, dt.date(2024, 7, 15)], ["M0005", "  MEGAN   Ashdown", "zz98 1gh", "+44 7700 900119", dt.date(2009, 12, 23)]]
    book("Membership list", [("Module1", "standard", 'Attribute TidyMembers.VB_ProcData.VB_Invoke_Func = "M\\n14"\n' + text["membership list"])], [("Members", lambda wb, ws: table(wb, ws, ["Member no.", "Name", "Postcode", "Phone", "Joined", "Years", "Level"], members, [11, 22, 11, 18, 12, 8, 10], 0, {4: "dd/mm/yyyy"}))])

    macros = extract.read(first)
    out = OUT / "Monthly sales summary - after the run.xlsx"
    done = libreoffice.run([m for m in macros.modules if m.name == "modSummary"], "MonthlySummary", first, out, CLOCK)
    print("LibreOffice:", done["status"], done.get("error"), done.get("messages"))
    wb = openpyxl.load_workbook(out)
    for r in wb["Summary"].iter_rows(values_only=True, max_col=8, max_row=16):
        print(r)

    rewritten(first, macros)


def rewritten(first: Path, macros) -> None:
    """What a person might write anew, with two mistakes on purpose: ordinary rounding, and the rule for C015 overlooked"""
    from macrorescue import convert, run_new
    done = convert.convert([m for m in macros.modules if m.name == "modSummary"], macros.sheets, "MonthlySummary")
    code = done.code
    for old, new in (("Round(curNet * 0.025, 0)", "int(curNet * 0.025 + 0.5)"), ('if strCode == "C015":', 'if strCode == "":')):
        if code.count(old) != 1:
            raise SystemExit(f"not found: {old}\n{code}")
        code = code.replace(old, new)
    with tempfile.TemporaryDirectory() as folder:
        out = run_new.run(code, done.lines, done.names["MonthlySummary"], first, Path(folder), CLOCK)
        if out["status"] != "ok":
            raise SystemExit(out["error"])
        (OUT / "Monthly sales summary - rewritten.xlsx").write_bytes(Path(out["output"]).read_bytes())


if __name__ == "__main__":
    main()
