"""Three fictional tables. The numbers have a fixed seed; the words come from the language file, so a new language brings its own samples.

visitors  visitors and shop sales of five sights of a harbour town, month by month: one drops at once, one passes another, summer repeats
energy    electricity of the buildings of a town, by fiscal year, as a cross table with a title, a unit and a total row
lunch     fourteen school kitchens side by side, without any time
"""
from __future__ import annotations

import csv
import io
import random

from .words import Words

NAMES = ("visitors", "energy", "lunch")
SEASON = [.62, .68, .92, 1.0, 1.16, .84, 1.22, 1.62, 1.04, 1.02, .92, .76]


def table(name: str, w: Words) -> tuple[str, bytes]:
    return globals()[f"_{name}"](w)


def _words(w: Words, key: str) -> list[str]:
    return w(f"sample.{key}").split("|")


def _book(rows: list[list], sheet: str, merge: str = "", percent: int = 0, wide: int = 14) -> bytes:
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
    if percent:
        for row in page.iter_rows(min_col=percent, max_col=percent):
            row[0].number_format = "0.0%"
    for i in range(1, page.max_column + 1):
        page.column_dimensions[chr(64 + i)].width = wide
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _visitors(w: Words) -> tuple[str, bytes]:
    rnd, sights = random.Random(14), _words(w, "visitors.groups")
    # aquarium, market, hot spring, lighthouse, museum: level at the start, growth per month, spending per visitor
    level, grow, spend = [21000, 6400, 11800, 9300, 4100], [.001, .019, .002, -.001, .0005], [820, 1150, 640, 210, 480]
    rows = [[w("sample.visitors.title")], _words(w, "visitors.columns")]
    for i in range(36):
        y, m = 2023 + (i + 3) // 12, (i + 3) % 12 + 1
        when = w("time.month", y=y, m=m, mon=w("time.months").split(",")[m - 1])
        for k, sight in enumerate(sights):
            swing = 1 + (SEASON[m - 1] - 1) * [1, .35, -.45, 1.05, .5][k]
            n = level[k] * (1 + grow[k]) ** i * swing * rnd.gauss(1, .018)
            if k == 0 and i >= 26:          # from June 2025 on
                n *= .52
            n = round(n)
            sales = round(n * spend[k] * (1 + .006 * i) * rnd.gauss(1, .02) / 1000)
            rows.append([when, f" {sight}" if i == 7 and k == 1 else sight, "".join(chr(ord(c) + 0xFEE0) for c in str(n)) if i == 4 and k == 3 and w.lang != "en" else n, sales])
    rows.append([w("sample.visitors.note")])
    return w("sample.visitors.file") + ".xlsx", _book(rows, w("sample.visitors.sheet"), "A1:D1", wide=18)


def _energy(w: Words) -> tuple[str, bytes]:
    rnd, names = random.Random(7), _words(w, "energy.groups")
    paths = [[812, 806, 798, 801, 795, 790], [640, 655, 648, 431, 402, 398], [388, 392, 401, 407, 412, 409], [251, 249, 262, 286, 313, 341], [174, 171, 168, 166, 160, 157]]
    head = [w("sample.energy.first"), *(w("time.fiscal", y=y) for y in range(2020, 2026))]
    rows = [[w("sample.energy.title"), *[""] * 4, w("sample.energy.unit")], head]
    body = [[name, *(v + rnd.choice((-1, 0, 1, 2)) for v in path)] for name, path in zip(names, paths)]
    rows += body + [[w("sample.total"), *(sum(r[i] for r in body) for i in range(1, 7))]]
    return w("sample.energy.file") + ".xlsx", _book(rows, w("sample.energy.sheet"), wide=16)


def _lunch(w: Words) -> tuple[str, bytes]:
    rnd, out = random.Random(3), io.StringIO()
    writer = csv.writer(out)
    writer.writerow(_words(w, "lunch.columns"))
    for i, name in enumerate(_words(w, "lunch.groups")):
        minutes = [20, 25, 18, 22, 15, 24, 19, 27, 21, 16, 23, 20, 26, 17][i]
        rate = 21.5 - .62 * minutes + rnd.gauss(0, .45)
        meals = [410, 265, 388, 190, 520, 305, 240, 158, 330, 612, 280, 350, 205, 455][i]
        writer.writerow([name, meals, minutes, f"{rate:.1f}%"])
    return w("sample.lunch.file") + ".csv", out.getvalue().encode("utf-8-sig")
