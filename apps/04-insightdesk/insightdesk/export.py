"""Excel files. Totals and differences are written as formulas, so that the reader can check them."""
from __future__ import annotations

import io

from ai_core import i18n


def _book():
    import openpyxl
    return openpyxl.Workbook()


def _safe(value):
    """Text that Excel would run as a formula stays text."""
    return "'" + value if isinstance(value, str) and value[:1] in "=+-@" else value


def _style(sheet, header_row: int, widths: list[int], formats: list[str | None], first: int, last: int) -> None:
    from openpyxl.styles import Alignment, Font, PatternFill
    for cell in sheet[header_row]:
        cell.font, cell.fill, cell.alignment = Font(bold=True), PatternFill("solid", fgColor="E9EFF8"), Alignment(vertical="center")
    for i, width in enumerate(widths):
        letter = sheet.cell(1, i + 1).column_letter
        sheet.column_dimensions[letter].width = width
        if formats[i]:
            for r in range(first, last + 1):
                sheet[f"{letter}{r}"].number_format = formats[i]


_FORMATS = {"yen": '#,##0"円"', "number": "#,##0.##", "percent": "0.0%"}


def result_file(result: dict, plan: dict, lang: str, locales) -> bytes:
    t = i18n.bundle(lang, locales)
    book = _book()
    sheet = book.active
    sheet.title = t["excel.result"]
    by, metrics = plan["by"], result["metrics"]
    compare = result["total_before"] is not None and bool(plan["compare"])
    head = [b["column"] for b in by] + [m["name"] for m in metrics] + ([t["excel.before"], t["excel.difference"]] if compare else [])
    sheet.append(head)
    for r in result["rows"]:
        row = [_safe(k) if k is not None else t["fact.blank"] for k in r["key"]] + list(r["values"])
        n = sheet.max_row + 1
        if compare:
            first = sheet.cell(1, len(by) + 1).column_letter
            old = sheet.cell(1, len(by) + len(metrics) + 1).column_letter
            row += [r["before"][0] if r["before"] else None, f"={first}{n}-{old}{n}"]
        sheet.append(row)
    last = sheet.max_row
    if by and all(result["additive"]) and not result["other"]:
        sheet.append([t["excel.total"]] + [None] * (len(by) - 1) + [f"=SUM({sheet.cell(1, i + 1).column_letter}2:{sheet.cell(1, i + 1).column_letter}{last})" for i in range(len(by), len(head))])
    formats = [None] * len(by) + [_FORMATS[m["format"]] for m in metrics] + ([_FORMATS[metrics[0]["format"]]] * 2 if compare else [])
    _style(sheet, 1, [22] * len(by) + [18] * (len(head) - len(by)), formats, 2, sheet.max_row)
    how = book.create_sheet(t["excel.how"])
    for s in result["sql"]:
        for line in s["sql"].splitlines():
            how.append([_safe(line)])
        how.append([])
    how.column_dimensions["A"].width = 100
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def report_file(report: dict, locales) -> bytes:
    from openpyxl.styles import Alignment, Font, PatternFill
    data = report["data"]
    t = i18n.bundle(data["lang"], locales)
    book = _book()
    sheet = book.active
    sheet.title = t["excel.summary"]
    y, m = data["month"].split("-")
    sheet.append([t["report.title"].replace("{y}", y).replace("{m}", str(int(m)))])
    sheet["A1"].font = Font(size=16, bold=True)
    sheet.append([data["set"]])
    sheet.append([])
    for s in data["summary"]:
        sheet.append([_safe(s["text"])])
    if data["guesses"]:
        sheet.append([])
        sheet.append([t["report.guesses"]])
        sheet.cell(sheet.max_row, 1).font = Font(bold=True)
        for g in data["guesses"]:
            sheet.append([f"{g['text']}　→ {g['check']}"])
            sheet.cell(sheet.max_row, 1).fill = PatternFill("solid", fgColor="FBF1DE")
    sheet.column_dimensions["A"].width = 110
    for row in sheet.iter_rows(min_row=2):
        row[0].alignment = Alignment(wrap_text=True, vertical="top")

    figures = book.create_sheet(t["excel.figures"])
    figures.append(["", t["excel.this"], t["excel.previous"], t["excel.previous_rate"], t["excel.prev_year"], t["excel.prev_year_rate"]])
    for k in data["kpis"]:
        n = figures.max_row + 1
        figures.append([k["name"], k["value"], k["previous"], f'=IF(C{n}="","",B{n}/C{n}-1)' if k["format"] != "percent" else f'=IF(C{n}="","",B{n}-C{n})', k["prev_year"], f'=IF(E{n}="","",B{n}/E{n}-1)' if k["format"] != "percent" else f'=IF(E{n}="","",B{n}-E{n})'])
        for letter in "BCE":
            figures[f"{letter}{n}"].number_format = _FORMATS[k["format"]]
        for letter in "DF":
            figures[f"{letter}{n}"].number_format = "+0.0%;-0.0%"
    figures.append([])
    figures.append([t["excel.month"], data["main"]["name"]])
    for r in data["trend"]:
        figures.append([r["month"], r["value"]])
        figures.cell(figures.max_row, 2).number_format = _FORMATS[data["main"]["format"]]
    _style(figures, 1, [26, 18, 18, 14, 18, 14], [None] * 6, 1, 1)

    for b in data["breakdowns"]:
        page = book.create_sheet(b["column"].replace("/", "・")[:28])
        page.append([b["column"], t["excel.this"], t["excel.previous"], t["excel.difference"], t["excel.share"]])
        last = len(b["rows"]) + 1
        for i, r in enumerate(b["rows"], 2):
            page.append([_safe(r["key"]) if r["key"] is not None else t["fact.blank"], r["value"], r["previous"], f"=B{i}-C{i}", f"=B{i}/B${last + 1}"])
        page.append([t["excel.total"], f"=SUM(B2:B{last})", f"=SUM(C2:C{last})", f"=B{last + 1}-C{last + 1}", None])
        money = _FORMATS[data["main"]["format"]]
        _style(page, 1, [28, 18, 18, 18, 12], [None, money, money, money, "0.0%"], 2, last + 1)
    basis = book.create_sheet(t["excel.facts"])
    for i, line in enumerate(data["facts"], 1):
        basis.append([i, line])
    basis.column_dimensions["B"].width = 120
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()
