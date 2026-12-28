"""Turns a file into a table without losing where anything stood: every value keeps its row and column in the original sheet.

What is repaired (title rows, merged cells, total rows, full-width digits …) follows InsightDesk AI (apps/04-insightdesk); new here is
that nothing is moved: the article has to be able to say "cell F12".
"""
from __future__ import annotations

import csv
import io
import re
from collections import Counter
from pathlib import Path

from ai_core import files
from ai_core.errors import AIError

from . import values, when

MAX_ROWS, MAX_COLUMNS = 100_000, 120
TOTAL = re.compile(r"^(?:(?:grand|overall|sub|running|yearly|annual)[ -]?)?totals?\b(?! (?:fitness|care|wine|gas))|^all (?!others?\b|saints)[a-z][a-z ]{2,24}s$|(?:総合計|総合?計|合計|小計|中計|累計|(?<![統会家時設])計|総数|合计|小计|总计|\b(?:sub-?)?totals?)(?:\s*[(（].*)?$", re.I)
RESULT = re.compile(r"^(?:average|mean|avg\.?|median|target|平均)(?: \S+){0,2}$|^(?:surplus|deficit|net (?:surplus|deficit|profit|loss|income|result)|profit|loss|balance)\b", re.I)          # lines at the bottom that are no group
_MONEY_IN, _MONEY_OUT = re.compile(r"\bincome|receipts|revenue|\bsales", re.I), re.compile(r"expenditure|costs?\b|expenses|payments|spending|overheads", re.I)
_UNIT_LINE = re.compile(r"^\W*(?:all |the )?(?:figures|amounts|values|numbers|sales|costs)?(?: are| shown)? ?in ((?:£|GBP|pounds|thousands?|millions?)[^\n,;.)]{0,12})|単位\s*[:：]?\s*([^\s)）、,]{1,8})|(?:unit|单位)s?\s*[:：]\s*([^\n)）,;]{1,20})|(千円|百万円|万円)単位", re.I)
_NOTE = re.compile(r"^(?:[(（]?(?:注|備考|出典|資料|出所|来源|注释|source|notes?\b|n\.?b\.?\b|prepared by|compiled|figures? |data |extracted|\d\)|[¹²³†‡])|※|\*|＊)", re.I)
_YEAR_OF = re.compile(r"(?<!\d)(?:FY ?)?(?:19|20)\d{2}(?:\s?[/-]\s?\d{2,4})?(?!\d)", re.I)
_UNIT_NAME = re.compile(r"[(（\[［【]\s*([^()（）\[\]]{1,16})\s*[)）\]］】]\s*$")


def column(n: int) -> str:
    """0 -> A, 27 -> AB"""
    s = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def sheets(name: str, raw: bytes) -> list[dict]:
    """[{name, rows, merged, percent}] — one entry per visible sheet with something in it. Row 0 is row 1 of the file."""
    suffix = Path(name).suffix.lower()
    if suffix not in (".xlsx", ".xlsm", ".csv", ".tsv", ".txt"):
        raise AIError("table_type", types=".xlsx .csv")
    if len(raw) > files.MAX_BYTES:
        raise AIError("doc_too_big", mb=files.MAX_BYTES // 1024 ** 2)
    if suffix in (".xlsx", ".xlsm"):
        found = _excel(raw)
    else:
        text = files.decode(raw)
        try:
            dialect = csv.Sniffer().sniff(text[:5000], ",\t;")
        except csv.Error:
            dialect = csv.excel
        found = [{"name": "", "rows": [list(r) for r in csv.reader(io.StringIO(text), dialect)], "merged": [], "percent": set(), "money": {}}]
    found = [s for s in found if sum(sum(not values.is_empty(c) for c in r) >= 2 for r in s["rows"]) >= 2]
    if not found:
        raise AIError("table_empty")
    if any(len(s["rows"]) > MAX_ROWS or max(map(len, s["rows"])) > MAX_COLUMNS for s in found):
        raise AIError("table_too_large", rows=MAX_ROWS, columns=MAX_COLUMNS)
    return found


def _excel(raw: bytes) -> list[dict]:
    import openpyxl
    try:
        files.check_zip(raw)
        book = openpyxl.load_workbook(io.BytesIO(raw), data_only=True)
        out = []
        for sheet in book.worksheets:
            if sheet.sheet_state != "visible":
                continue
            rows, percent, money = [], set(), {}
            for r, line in enumerate(sheet.iter_rows(max_row=min(sheet.max_row, MAX_ROWS + 1))):
                rows.append([c.value for c in line])
                percent |= {(r, c.column - 1) for c in line if isinstance(c.value, (int, float)) and "%" in (c.number_format or "")}
                money |= {(r, c.column - 1): sign for c in line if isinstance(c.value, (int, float)) and (sign := values.currency(c.value, c.number_format or ""))}
            merged = [(m.min_row - 1, m.min_col - 1, m.max_row - 1, m.max_col - 1) for m in sheet.merged_cells.ranges]
            out.append({"name": sheet.title, "rows": rows, "merged": merged, "percent": percent, "money": money})
        return out
    except AIError:
        raise
    except Exception as exc:  # noqa: BLE001 - damaged files fail in many ways
        raise AIError("doc_broken") from exc


def _is_data(cell) -> bool:
    return not values.is_empty(cell) and when.period(cell) is None and values.number(cell) is not None


def _heads(row: list) -> int:
    """How many cells could be headings. One number that is no year, and it is a row of data."""
    filled = [c for c in row if not values.is_empty(c)]
    return 0 if any(_is_data(c) for c in filled) else len(filled)


def _header(rows: list[list]) -> tuple[int, int]:
    """(first, last) row of the headings; (-1, -1) when there are none."""
    counts = Counter(sum(not values.is_empty(c) for c in r) for r in rows[:300])
    usual = max((n for n in counts if n >= 2), key=lambda n: (counts[n], n), default=2)
    first = next((i for i, r in enumerate(rows[:60]) if any(map(_is_data, r)) and sum(not values.is_empty(c) for c in r) >= max(2, usual * .5) and not any(_UNIT_LINE.search(values.norm(c)) for c in r)), -1)
    if first <= 0:
        return -1, -1
    last = next((i for i in range(first - 1, -1, -1) if _heads(rows[i]) >= max(2, usual * .5)), -1)
    if last < 0:
        return -1, -1
    top = last
    if last and _heads(rows[last - 1]) >= 1:          # a second row of headings above: 2024/25 | 2025/26 over the months
        above = [values.norm(c) for c in rows[last - 1] if not values.is_empty(c)]
        periods = sum(when.period(c) is not None for c in above)
        if len(set(above)) >= 2 and not any(_UNIT_LINE.search(a) for a in above) and (periods >= 2 or len(above) > len(set(above))):
            top = last - 1
    return top, last


def clean(sheet: dict, year: int | None = None) -> dict:
    """{columns: [{name, unit, col, kind}], rows: [(row number, [value])], raw: {(row, col): text}, …}. Rows and columns count from 0."""
    rows = [list(r) for r in sheet["rows"]]
    width = max(map(len, rows))
    rows = [r + [None] * (width - len(r)) for r in rows]
    fixes: dict[str, dict] = {}

    def fixed(kind: str, count: int = 1, example: str = "") -> None:
        entry = fixes.setdefault(kind, {"count": 0, "examples": []})
        entry["count"] += count
        if example and len(entry["examples"]) < 3 and example not in entry["examples"]:
            entry["examples"].append(example[:80])

    title_rows = {r0 for r0, c0, r1, c1 in sheet["merged"] if c1 - c0 + 1 >= width * .6}          # a title across the sheet is no heading
    for r0, c0, r1, c1 in sheet["merged"]:
        if r0 in title_rows or values.is_empty(rows[r0][c0]) or (r1 - r0 + 1) * (c1 - c0 + 1) > 5000 or TOTAL.search(values.norm(rows[r0][c0])) and c1 > c0 and r1 == r0:
            continue
        for r in range(r0, min(r1 + 1, len(rows))):
            for c in range(c0, c1 + 1):
                rows[r][c] = rows[r0][c0]
        fixed("merged", (r1 - r0 + 1) * (c1 - c0 + 1) - 1, values.norm(rows[r0][c0]))

    top, head = _header(rows)
    above = [re.sub(r"(?<=[A-Za-z]) \0(?=[A-Za-z])", ", ", " ".join(("\0" if c and not values.is_empty(r[c - 1]) else "") + values.norm(x) for c, x in enumerate(r) if not values.is_empty(x))).replace("\0", "") for r in rows[:max(top, 0)]]          # an English title with a comma falls into two cells of a CSV
    above = [a for a in above if a]
    title = next((a for a in above if not _UNIT_LINE.match(a)), "")
    unit = ""
    for line in above:
        fixed("title", 1, line)
    for line in above:          # "£ thousands, years to 31 March"
        first = values.unit_of(re.split(r"[,;:(]", line)[0])
        unit = unit or first or ""
    for line in [*above, sheet["name"], *(" ".join(values.norm(c) for c in r if not values.is_empty(c)) for r in rows[-4:])]:
        m = _UNIT_LINE.search(line)
        if m and not unit:
            unit = next(g for g in m.groups() if g).strip()
    title = _UNIT_LINE.sub("", title).strip(" 　")
    title = title[1:-1] if re.fullmatch(r"[(（][^()（）]*[)）]", title) else title
    if m := re.search(r"[(\[]([^()\[\]]{1,20})[)\]]", title):          # Sales by branch (£000)
        unit, title = unit or values.unit_of(m[1]) or "", title if values.unit_of(m[1]) is None else re.sub(r"\s+", " ", title[:m.start()] + title[m.end():]).strip()
    unit = values.unit_of(unit) or unit
    named = next((when.period(m.group().replace(" ", "")) for text in (*above, sheet["name"], sheet.get("file", "")) if (m := _YEAR_OF.search(text))), None)          # the year of "14 Dec"

    names = []
    for c in range(width):
        parts: list[str] = []
        for r in range(top, head + 1) if head >= 0 else []:
            text = values.norm(rows[r][c]).replace("\n", "")
            if r < head and not text and c:          # in a CSV the upper heading stands only once
                text = names[c - 1][0][0] if names[c - 1][0] and len(names[c - 1][0]) > 1 else ""
            if text and text not in parts:
                parts.append(text)
        names.append((parts,))
    parts = [p for (p,) in names]
    upper = {k for p in parts if len(p) > 1 for _a, _b, k in when.mentions(p[0])}
    lower = Counter(p[-1] for p in parts if p)
    for i, p in enumerate(parts):
        if len(p) > 1 and when.period(p[-1]) and not when.mentions(p[0]):          # Sales (£000) over 2024/25
            parts[i] = p[::-1]
        elif len(p) > 1 and len(upper) < 2 and lower[p[-1]] == 1:          # "Size" over "Floor area": the lower heading says enough
            parts[i] = p[-1:]
    names = [re.sub(r"\s+", " ", " ".join(p)) for p in parts]
    if head < 0:
        fixed("header", width)

    notes, body = [], []
    header = [values.norm(c) for c in rows[head]] if head >= 0 else None
    for r in range(head + 1, len(rows)):
        row = rows[r]
        filled = [c for c in row if not values.is_empty(c)]
        if not filled:
            continue
        first = next(c for c in range(width) if not values.is_empty(row[c]))
        if len(filled) == 1 and isinstance(filled[0], str) and r + 1 < len(rows) and not _NOTE.match(values.norm(filled[0])) and not values.is_empty(rows[r + 1][first]) and any(map(_is_data, rows[r + 1])):          # the name of a section, see _sections()
            body.append((r, row))
            continue
        if len(filled) == 1 and isinstance(filled[0], str) and width > 2 and not _is_data(filled[0]) and (_NOTE.match(values.norm(filled[0])) or len(values.norm(filled[0])) > 12 or r > len(rows) - 6):
            notes.append(values.norm(filled[0])[:300])
            continue
        if _NOTE.match(values.norm(filled[0])) and not any(map(_is_data, filled)):
            notes.append(" ".join(map(values.norm, filled))[:300])
            continue
        if header and [values.norm(c) for c in row] == header:
            fixed("repeated")
            continue
        body.append((r, row))
    dates, headed = {}, {}
    for c in range(width):          # 03/01/2022: which one is the month? The column tells
        cells = [row[c] for _r, row in body]
        filled = [x for x in cells if not values.is_empty(x)]
        if len(filled) >= 2 and not all(isinstance(x, (int, float)) for x in filled):
            keys, said = when.column([None if values.is_empty(x) else x for x in cells], names[c], named)
            if sum(k is not None for k in keys) >= max(2, len(filled) - 3 - len(filled) // 50):          # a total row and a note may stand in the column too
                dates[c] = {r: k for (r, _row), k in zip(body, keys)}
                for kind, example in said.items():
                    fixed(kind, len(filled), example)
    if head >= 0:
        keys, said = when.column([n or None for n in names], " ".join(above[-1:]), named)
        if sum(k is not None for k in keys) >= 3:
            headed = {c: k for c, k in enumerate(keys) if k}
            for kind, example in said.items():
                fixed(kind, len(headed), example)
    body, section, only = _sections(body)
    if only:
        fixed("section", 1, only)
    body, totals = _totals(body, names, section)
    for t in totals:
        fixed("total", 1, t["label"])
    if not body:
        raise AIError("table_empty")

    # a group name that is written only once, in the first of its rows
    for c in range(min(3, width)):
        blank = [k for k, (_r, row) in enumerate(body) if values.is_empty(row[c])]
        if .3 <= len(blank) / len(body) < .98 and not values.is_empty(body[0][1][c]) and not any(_is_data(row[c]) for _r, row in body):
            for k in blank:
                body[k][1][c] = body[k - 1][1][c]
            fixed("same", len(blank), names[c])

    columns, raw, blanks = [], {}, []
    out = [(r, []) for r, _row in body]
    for c in range(width):
        cells = [row[c] for _r, row in body]
        filled = [x for x in cells if not values.is_empty(x)]
        if not filled:
            continue
        name = names[c] or f"{column(c)}"
        bare, own = _name(name)
        keys = dates.get(c, {})
        dated = sum(keys[r] is not None if c in dates else when.period(x) is not None for (r, _row), x in zip(body, cells) if not values.is_empty(x))
        numeric = sum(values.number(x) is not None for x in filled)
        years = dated == len(filled) and all(isinstance(x, (int, float)) or values.norm(x).isdigit() for x in filled)
        if dated == len(filled) and (not years or re.search(r"年|year|期|月|date|^$", bare, re.I) or c == 0):
            kind = "time"
        elif re.search(r"番号|コード|(?<![a-z])ID$|\bNo\.?$|№|郵便|電話|編號|编号|\b(?:ref|reference|code|postcode|phone|barcode|sku)$|\b(?:order|invoice|account|ticket|job|case|customer|member|employee|bus|asset) number$|^(?:bus |tram |delivery )?(?:route|line|room|ward|gate|bay|bed|till|machine|van|round|unit|week|wk)$", bare, re.I):
            kind = "text"
        elif numeric >= len(filled) * .9:
            kind = "number"
        else:
            kind = "text"
        percent = kind == "number" and sum(values.norm(x).endswith("%") or (r, c) in sheet["percent"] for (r, _row), x in zip(body, cells) if not values.is_empty(x)) > len(filled) / 2
        if kind == "number" and not own and not percent:
            own = next((sign for sign in "£$€¥" if sum((sheet["money"].get((r, c)) or values.currency(x)) == sign for (r, _row), x in zip(body, cells)) > len(filled) / 2), "")
        if kind == "number" and not own and not percent:          # 件数 is counted in 件, 来館者数 in people
            said = re.search(r"(件|人|冊|台|本|回|個|枚|戸|食|泊)数$|(?:者|客|員|童|徒|民|人)(数)$|人(次|数)$", bare)
            own = "" if not said else said[1] or ("人" if said[2] else "人次" if said[3] == "次" else "人")
        columns.append({"name": bare[:60] or column(c), "unit": "%" if percent else own, "col": c, "kind": kind, **({"when": headed[c]} if c in headed else {})})
        empty = 0
        for (r, row), (_r, line) in zip(body, out):
            x, v = row[c], None
            if not values.is_empty(x):
                if kind == "number":
                    v = values.number(x)
                    if v is not None and (r, c) in sheet["percent"]:
                        v = round(v * 100, 10)
                        raw[r, c] = f"{v:g}%"
                    elif v is not None and isinstance(x, str) and not re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", x.strip()):
                        raw[r, c] = x.strip()
                        if not percent:
                            fixed("number", 1, f"{x.strip()} → {v}")
                elif kind == "time":
                    v = keys[r] if c in dates else when.period(x)
                    raw[r, c] = values.text(x)[:30]
                else:
                    v = values.norm(x)[:80]
            if v is None:
                empty += 1
            line.append(v)
        if empty and kind == "number":
            blanks.append({"column": bare or column(c), "count": empty})
    for i, col in enumerate(columns):
        if col["kind"] == "text":
            _one_spelling(out, i, fixed)
    if len({section.get(r) for r, _line in out} - {None}) > 1:
        columns.append({"name": "Section", "unit": "", "col": width, "kind": "text"})
        for r, line in out:
            line.append(section.get(r))
    seen = Counter()
    for col in columns:
        seen[col["name"]] += 1
        if seen[col["name"]] > 1:
            col["name"] += f"_{seen[col['name']]}"
    return {"title": title, "sheet": sheet["name"], "unit": unit, "columns": columns, "rows": out, "raw": raw, "fixes": fixes, "totals": totals, "notes": notes, "blanks": blanks, "year": year}


def _name(name: str) -> tuple[str, str]:
    """"Sales (£000)" -> ("Sales", "£000"); "weight_kg", "Rainfall mm", "% on time" too. Members (adults) stays as it is."""
    m = _UNIT_NAME.search(name)
    if m and when.period(m[1]) is None:
        own = values.unit_of(m[1]) if m[1].isascii() or m[1][0] in "£€" else m[1].strip()
        if own is not None:
            return _UNIT_NAME.sub("", name).strip(), own
    if re.search(r" (?:hours?|hrs|miles|litres|minutes)$", name, re.I):          # "Volunteer hours" is the whole name, and "1,747" enough after it
        return name, "minutes" if name.lower().endswith("minutes") else ""
    if m := re.search(r"(?:_|,? )(kg|km|kwh|yen|jpy|usd|eur|gbp|minutes?|mins?|hours?|hrs|pct|percent|mm|litres|£ ?['’]?(?:0{3}s?|k|m)?|%)$|_(g|t)$", name, re.I):          # weight_kg
        unit = m[1] or m[2]
        return name[:m.start()].strip(" _"), {"pct": "%", "percent": "%", "gbp": "£", "min": "minutes"}.get(unit.lower()) or values.unit_of(unit) or unit
    if re.match(r"%|per ?cent(?:age)?\b", name, re.I):
        return name, "%"
    if m := re.match(r"(days|weeks|hours|minutes) (?:to|taken|until|lost|per|waited|worked|open)\b", name, re.I):
        return name, m[1].lower()
    return name, ""


def _sections(body: list) -> tuple[list, dict[int, str], str]:
    """A name alone in its row, with its rows below it: Cask | Bitter 610 | Mild 210 | Cask total 820 | Keg | …

    Returns the rows without these names, and the section of each. Income and spending cannot be added up: then only the first of them is used.
    """
    lone = {}
    for k, (r, row) in enumerate(body):
        filled = [c for c, x in enumerate(row) if not values.is_empty(x)]
        below = body[k + 1][1] if k + 1 < len(body) else []
        if len(filled) == 1 and isinstance(row[filled[0]], str) and values.number(row[filled[0]]) is None and when.period(row[filled[0]]) is None and len(below) > filled[0] and not values.is_empty(below[filled[0]]) and any(map(_is_data, below)):
            lone[r] = values.norm(row[filled[0]])
    if len(lone) < 2:
        return body, {}, ""
    rest, section, now = [], {}, None
    for r, row in body:
        if r in lone:
            now = lone[r]
            continue
        rest.append((r, row))
        section[r] = now
        if any(isinstance(c, str) and TOTAL.search(values.norm(c)) for c in row[:3]):
            now = None
    first = next(iter(lone.values()))
    if _MONEY_IN.search(first) and any(_MONEY_OUT.search(x) for x in lone.values()):
        return [(r, row) for r, row in rest if section[r] == first], {}, first
    return rest, section, ""


def _totals(body: list, names: list[str], section: dict[int, str]) -> tuple[list, list[dict]]:
    """Takes the total rows out, or everything would count twice, and adds up what they claim. "Trading total" names the rows above it."""
    rest, totals, block, over = [], [], [], []
    for r, row in body:
        words = [values.norm(c) if c.isascii() else values.norm(c).replace(" ", "") for c in row[:4] if isinstance(c, str) and not values.is_empty(c)]
        label = next((w for w in words if len(w) <= 40 and TOTAL.search(w)), "")
        if not label and words and RESULT.search(words[0]) and any(map(_is_data, row)) and (totals or r == body[-1][0]):          # an average or a result, not a sum
            totals.append({"label": words[0], "row": r + 1, "wrong": [], "result": True})
            continue
        if not label:
            rest.append((r, row))
            block.append(row)
            over.append(r)
            continue
        partial = bool(re.search(r"小計|中計|小计|sub-? ?total", label, re.I)) or not re.search(r"^(?:総|合計|計|合计|总|grand|overall|all|totals?$|total \D{0,3}\d)", label, re.I)
        sources, wrong = [block, [x for _r, x in rest]] if partial else [[x for _r, x in rest], block], []
        for c, cell in enumerate(row):
            written = values.number(cell)
            if written is None or re.search(r"単価|率|平均|%|\brates?\b|average|avg|mean|price|per |ratio|score|satisfaction", names[c], re.I):
                continue
            added = []
            for source in sources:          # "Total 2024/25" under its twelve months, or under everything
                parts = [(v, values.rounding(x[c])) for x in source if (v := values.number(x[c])) is not None]
                if parts and abs(written - sum(v for v, _e in parts)) < max(1, abs(written) * 1e-6) + values.rounding(cell) + sum(e for _v, e in parts):
                    break
                added += [round(sum(v for v, _e in parts), 6)] if parts else []
            else:
                if added:
                    wrong.append({"column": names[c], "written": written, "added": added[0]})
        totals.append({"label": label, "row": r + 1, "wrong": wrong[:5]})
        if partial and not section.get(over[0] if over else None) and not wrong and (named := re.sub(r"\b(?:sub-?)?totals?\b", "", label, flags=re.I).strip()) and named.isascii() and not re.match(r"(?:for|to|so|of|in|year|month|\d)", named, re.I):
            section |= dict.fromkeys(over, named)
        block, over = [], []
    return rest, totals


def _one_spelling(rows: list, i: int, fixed) -> None:
    """" Dunmere" and "dunmere " are one branch. The most frequent spelling wins."""
    groups: dict[str, Counter] = {}
    for _r, line in rows:
        if line[i] is not None:
            groups.setdefault(re.sub(r"\s+", "", line[i]).lower(), Counter())[line[i]] += 1
    if len(groups) > 3000:
        return
    best = {k: c.most_common(1)[0][0] for k, c in groups.items() if len(c) > 1}
    for _r, line in rows:
        if line[i] is not None and best:
            k = re.sub(r"\s+", "", line[i]).lower()
            if k in best and line[i] != best[k]:
                fixed("spelling", 1, f"{line[i]} → {best[k]}")
                line[i] = best[k]
