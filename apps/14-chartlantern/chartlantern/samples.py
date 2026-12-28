"""Three made-up tables, the same whatever the language of the screen. The numbers have a fixed seed.

visitors  visitors and shop sales of five attractions of a seaside town, month by month: one drops at once, one passes another, summer repeats
sales     sales of a wholesaler by product group and financial year, as a cross table with a title, a unit and a total row
rounds    fourteen delivery rounds side by side, without any time
"""
from __future__ import annotations

import csv
import io
import random

NAMES = ("visitors", "sales", "rounds")
SEASON = [.62, .68, .92, 1.0, 1.16, .84, 1.22, 1.62, 1.04, 1.02, .92, .76]
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def table(name: str) -> tuple[str, bytes]:
    return globals()[f"_{name}"]()


def _book(rows: list[list], sheet: str, merge: str = "", wide: int = 14, pounds: str = "") -> bytes:
    import openpyxl
    from openpyxl.styles import Alignment, Font
    book = openpyxl.Workbook()
    page = book.active
    page.title = sheet
    for r in rows:
        page.append(r)
    page["A1"].font = Font(bold=True, size=13)
    if merge:
        page.merge_cells(merge)
        page["A1"].alignment = Alignment(horizontal="center")
    for cell in page[pounds] if pounds else ():
        if isinstance(cell.value, int):
            cell.number_format = '"£"#,##0'
    for i in range(1, page.max_column + 1):
        page.column_dimensions[chr(64 + i)].width = wide
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _visitors() -> tuple[str, bytes]:
    rnd, places = random.Random(14), ["Wexcliffe Aquarium", "Harbour Market", "Winter Garden", "Old Lighthouse", "Town Museum"]
    # level at the start, growth per month, pence spent in the shop per visitor
    level, grow, spend = [21000, 6400, 11800, 9300, 4100], [.001, .019, .002, -.001, .0005], [430, 610, 340, 115, 255]
    rows = [["Wexcliffe: visitors at five attractions (made-up data)"], ["Month", "Attraction", "Visitors", "Shop sales"]]
    for i in range(36):
        y, m = 2023 + (i + 3) // 12, (i + 3) % 12 + 1
        for k, place in enumerate(places):
            swing = 1 + (SEASON[m - 1] - 1) * [1, .35, -.45, 1.05, .5][k]
            n = level[k] * (1 + grow[k]) ** i * swing * rnd.gauss(1, .018)
            if k == 0 and i >= 26:          # from June 2025 on
                n *= .52
            n = round(n)
            sales = round(n * spend[k] * (1 + .006 * i) * rnd.gauss(1, .02) / 100)
            rows.append([f"{MONTHS[m - 1]}-{y % 100}", f" {place}" if i == 7 and k == 1 else place, f"{n:,}" if i == 4 and k == 3 else n, sales])
    rows.append(["Note: the town and all the numbers are made up."])
    return "Wexcliffe_attractions.xlsx", _book(rows, "Monthly", "A1:D1", wide=20, pounds="D")


def _sales() -> tuple[str, bytes]:
    rnd, names = random.Random(7), ["Office supplies", "Ink and toner", "Catering supplies", "Packaging", "Office furniture"]
    paths = [[4872, 4836, 4788, 4806, 4770, 4740], [3840, 3930, 3888, 2586, 2412, 2388], [2328, 2352, 2406, 2442, 2472, 2454], [1506, 1494, 1572, 1716, 1878, 2046], [1044, 1026, 1008, 996, 960, 942]]
    head = ["Product group", *(f"{y}/{y - 1999}" for y in range(2020, 2026))]
    rows = [["Brackenmoor Trading Ltd: sales by product group (made-up data)"], ["Unit: £000"], [], head]
    body = [[name, *(v + rnd.randint(-9, 9) for v in path)] for name, path in zip(names, paths)]
    rows += body + [["Total", *(sum(r[i] for r in body) for i in range(1, 7))]]
    return "Sales_by_product_group.xlsx", _book(rows, "By year", wide=18)


def _rounds() -> tuple[str, bytes]:
    rnd, out = random.Random(3), io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["Delivery round", "Drops", "Round length (miles)", "Late rate"])
    names = ["Ashcombe North", "Ashcombe South", "Dunmere Town", "Dunmere Coast", "Wexcliffe Harbour", "Wexcliffe Hill", "Pellbrook", "Hollowbrook", "Northmere", "Quillmere", "Tindlewood", "Fennick Vale", "Merrowdale", "Saltern Bay"]
    miles = [48, 72, 41, 96, 57, 88, 64, 105, 79, 52, 84, 61, 112, 69]
    drops = [612, 455, 520, 190, 410, 265, 388, 158, 305, 350, 240, 330, 205, 280]
    for name, length, n in zip(names, miles, drops):
        writer.writerow([name, n, length, f"{.6 + .083 * length + rnd.gauss(0, .5):.1f}%"])
    return "Delivery_rounds.csv", out.getvalue().encode("utf-8-sig")
