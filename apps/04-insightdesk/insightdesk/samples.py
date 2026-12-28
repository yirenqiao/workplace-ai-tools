"""Brackenmoor Trading Ltd, a made-up wholesaler, with 20 months of orders. The random numbers have a fixed seed and the dates count back from today.

In the last full month several things are hidden, so that the monthly report has something to find: a large customer
stops buying, one quantity has a digit too many, some rows are entered twice, some have no sales person.
"""
from __future__ import annotations

import io
import random
from datetime import date, timedelta

from ai_core.periods import add_months, fiscal_year

PRODUCTS = [("Washing-up liquid 20 L", "Cleaning", 28.50, .62), ("Kitchen degreaser 5 L", "Cleaning", 12.95, .58), ("Floor polish 20 L", "Cleaning", 68.00, .68), ("Paper towels 3,000 sheets", "Washroom", 24.60, .71),
            ("Toilet rolls 48 pack", "Washroom", 19.80, .74), ("Copier paper A4 5 reams", "Paper & stationery", 17.95, .74), ("Lever arch files 10 pack", "Paper & stationery", 21.50, .58), ("Takeaway boxes 300 pack", "Catering disposables", 32.75, .64),
            ("Hot cups 12 oz 1,000 pack", "Catering disposables", 41.20, .63), ("Nitrile gloves 1,000 box", "Gloves & aprons", 38.40, .60), ("Disposable aprons 500 roll", "Gloves & aprons", 22.35, .55)]
BRANCHES = {"Ashcombe": (1.6, ["Aisha Khan", "George Lister", "Chloe Barnes"]), "Dunmere": (1.35, ["Ryan Fletcher", "Sophie Grant"]), "Wexcliffe": (1.0, ["Callum Reid", "Hannah Moore"])}
CUSTOMERS = {"Ashcombe": ["Tindlewood Stationers", "Pellbrook Design", "Fennick & Pask", "Hollowbrook Café", "Ivorydale Care Home", "Larkholm Dental Practice", "Vennholt Solicitors", "Copperlane Catering", "Ashcombe Primary School", "Haskerby Engineering"],
             "Dunmere": ["Marrowby Hotels", "Dovercombe Kitchens", "Kestrelmere Hotel", "Thornquay Surgery", "Brindlemere Nursery", "Dunmere Leisure Centre", "Ferrand & Low Accountants"],
             "Wexcliffe": ["Gullstone Bakery", "Wexcliffe Harbour Hotel", "Tidewell Fish Bar", "Pebblewick School", "Sandry Community Trust", "Cranmoor Event Catering"]}
LOST, NEW = "Marrowby Hotels", "Cranmoor Event Catering"
SEASON = [.92, .94, 1.08, 1.0, .98, 1.02, 1.03, .92, 1.04, 1.02, 1.05, 1.12]


def _column(name: str, kind: str) -> dict:
    return {"name": name, "kind": kind}


def tables(today: date) -> list[dict]:
    rnd = random.Random(20261214)
    first = date(fiscal_year(today, 4) - 1, 4, 1)
    last = add_months(today.replace(day=1), -1)         # the last full month
    rows, order, d = [], 10000, first
    while d <= today:
        if d.weekday() < 5:
            level = (1 + .006 * ((d.year - first.year) * 12 + d.month - first.month)) * SEASON[d.month - 1]
            for branch, (size, staff) in BRANCHES.items():
                for _ in range(max(1, round(rnd.gauss(4.2 * size * level, 1.1)))):
                    pool = [c for c in CUSTOMERS[branch] if not (c == LOST and d >= last) and not (c == NEW and d < last)]
                    customer = rnd.choices(pool, [3.0 if c == LOST else 2.0 if c == NEW else 1 for c in pool])[0]
                    name, group, price, cost = PRODUCTS[rnd.choices([0, 2], [3, 1])[0]] if customer == LOST else rnd.choice(PRODUCTS)
                    qty = max(1, round(rnd.lognormvariate(2.9, .55) * (1.6 if customer == LOST else 1)))
                    order += 1
                    rows.append([d.isoformat(), f"SO-{order}", branch, rnd.choice(staff), customer, group, name, qty, price, round(qty * price, 2), round(qty * price * cost, 2)])
        d += timedelta(days=1)
    month = [i for i, r in enumerate(rows) if r[0][:7] == last.isoformat()[:7]]
    r = rows[next(i for i in month if rows[i][2] == "Wexcliffe" and rows[i][6].startswith("Paper towels") and 19 <= rows[i][7] <= 40)]
    r[7] *= 10
    r[9], r[10] = round(r[7] * r[8], 2), round(r[7] * r[8] * .71, 2)
    for i in month[40:220:45]:
        rows[i][3] = None
    for i in sorted(month[60:200:60], reverse=True):
        rows.insert(i + 1, list(rows[i]))
    sales = {"name": "Sales orders", "currency": "GBP", "rows": rows, "columns": [_column(n, k) for n, k in (("Date", "date"), ("Order no.", "text"), ("Branch", "text"), ("Sales person", "text"), ("Customer", "text"), ("Product group", "text"),
             ("Product", "text"), ("Qty", "number"), ("Unit price", "number"), ("Net amount", "number"), ("Cost", "number"))]}

    costs, d = [], first
    base = {"Staff costs": 18_500, "Rent": 4_200, "Delivery": 3_400, "Marketing": 1_300, "Utilities": 950}
    while d <= today:
        end = add_months(d, 1) - timedelta(days=1)
        for branch, (size, _) in BRANCHES.items():
            for item, money in base.items():
                noise = 1 if item == "Rent" else rnd.gauss(1, .008 if item == "Staff costs" else .05)
                extra = 1.45 if item == "Delivery" and d == last else 1.0
                if end <= today:
                    costs.append([end.isoformat(), branch, item, round(money * (.5 + size / 2) * noise * extra, 2)])
        d = add_months(d, 1)
    return [sales, {"name": "Overheads", "currency": "GBP", "columns": [_column("Posting date", "date"), _column("Branch", "text"), _column("Expense type", "text"), _column("Amount", "number")], "rows": costs}]


def practice_file(today: date) -> tuple[str, bytes]:
    """The kind of report that is really sent around: made to be printed, not to be calculated."""
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    month = add_months(today.replace(day=1), -1)
    y, m, name = month.year, month.month, f"{month:%B}"
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = f"{month:%b %Y}"
    sheet["A1"] = f"Brackenmoor Trading Ltd - Sales by branch, {name} {y}"
    sheet["A1"].font = Font(size=14, bold=True)
    sheet.merge_cells("A1:F1")
    sheet["A2"] = "Prepared by: Sales office (made-up data)"
    sheet.append([])
    sheet.append(["Branch", "Date", "Customer", "Product", "Qty", "Net amount"])
    for c in sheet[4]:
        c.font, c.fill = Font(bold=True), PatternFill("solid", fgColor="DDE5F0")
    slash, words, short = (lambda d: f"{d:02d}/{m:02d}/{y}"), (lambda d: f"{d} {name} {y}"), (lambda d: f"{d}-{month:%b}-{y % 100:02d}")
    data = {"Ashcombe": [(slash(3), "Fennick & Pask", "Copier paper", "40 boxes", "£718.00"), (slash(5), "Hollowbrook Café", "Hot cups", "12", "£494.40"), (words(12), "Fennick and Pask Ltd", "Lever arch files", "20", "£430.00"), (slash(17), "Pellbrook Design", "Copier paper", 15, "269.25"),
                         (slash(17), "Pellbrook Design", "Copier paper", 15, "269.25")],                                                               # entered twice
            "Dunmere": [(short(4), "Kestrelmere Hotel", "Washing-up liquid", "24", "£684.00"), (short(10), "DOVERCOMBE KITCHENS", "Takeaway boxes", "36 pcs", "£1,179.00"), (short(18), "Kestrelmere  Hotel ", "Paper towels", "30", "£738.00"),
                        (short(25), "Dovercombe Kitchens", "Takeaway boxes", "-4", "(£131.00)")],                                                      # a credit note
            "Wexcliffe": [(slash(6), "Gullstone Bakery", "Nitrile gloves", "18", "£691.20"), (words(11), "Tidewell Fish Bar", "Takeaway boxes", "60", "£1,965.00"), (slash(20), "Gullstone Bakery", "Disposable aprons", "16", "£357.60")]}
    row, everything = 5, 0.0
    for branch, lines in data.items():
        start, total = row, 0.0
        for day, customer, product, qty, money in lines:
            sheet.append([branch if row == start else None, day, customer, product, qty, money])
            total += float(money.strip("(£)").replace(",", "").replace("£", "")) * (-1 if money[0] == "(" else 1)
            row += 1
        sheet.merge_cells(start_row=start, start_column=1, end_row=row - 1, end_column=1)
        sheet.cell(start, 1).alignment = Alignment(vertical="center")
        written = total + (100 if branch == "Dunmere" else 0)       # one total was typed by hand, and wrongly
        sheet.append([f"{branch} subtotal", None, None, None, None, f"£{written:,.2f}"])
        everything += written
        row += 1
    sheet.append(["Grand total", None, None, None, None, f"£{everything:,.2f}"])
    for letter, size in zip("ABCDEF", (20, 18, 22, 20, 10, 14)):
        sheet.column_dimensions[letter].width = size
    buffer = io.BytesIO()
    book.save(buffer)
    return f"Sales_by_branch_{name}_{y}.xlsx", buffer.getvalue()
