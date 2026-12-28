"""Tables out of CSV and Excel files as offices really keep them: a title above the headings, £1,200.50, (300), 14/12/2026, a total in the last row."""
from __future__ import annotations

import csv
import datetime as dt
import difflib
import hashlib
import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from ai_core import dates
from ai_core.errors import AIError
from ai_core.files import check_zip

MAX_ROWS = 200_000
_TOTAL = re.compile(r"(?i)^\s*(?:(?:grand |overall |sub[- ]?)?totals?(?: (?:for|in|to) .{1,40})?|sum|合\s*計|総\s*計|小\s*計|計|总计|合计|小计)\s*(?:\((?:£|gbp|\$|€|eur|usd)\))?\s*[:：]?\s*$")
_BLANK = {"", "-", "－", "ー", "―", "—", "–", "n/a", "nil"}
_TIME = r"(?:[ T]\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?)?"
_DATE = re.compile(rf"\s*((?:19|20|21)\d\d)\s*(?:[-/.年]\s*(\d{{1,2}})\s*[-/.月]\s*(\d{{1,2}})\s*日?|[-/年]\s*(\d{{1,2}})\s*月?){_TIME}\s*")          # 2026.11 may be an amount and is no month
_MONEY = re.compile(r"(?i)£|\bgbp\b|amount|price|cost|\btotal|\bnet\b|gross|\bvat\b|value|\bfees?\b|\bpaid\b")
_QUANTITY = re.compile(r"(?i)quantity|\bqty\b|\bunits?\b|hours|overtime|\bdays\b|taken|\bleft\b|\bcount\b|number of|数|量|件|時間|日数|金|額")
_UNIT = r"(?:hours?|hrs?|days?|pcs|pieces|items?|units?|boxes|box|packs?|cartons?|miles|people|kg|g|%|円|元|個|件|人|枚|本|台|箱|点|名|日|時間)"


def plain(value) -> str:
    """A cell as text."""
    if value is None:
        return ""
    if isinstance(value, dt.datetime):
        return value.date().isoformat() if value.time() == dt.time() else value.isoformat(" ", "minutes")
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, bool):
        return str(value).upper()
    if isinstance(value, float):
        value = Decimal(repr(value))
    if isinstance(value, Decimal):
        return f"{value.normalize():f}" if value else "0"
    return str(value).strip()


def number(value) -> Decimal | None:
    """£1,200.50 / 1,200 GBP / (300) / -£5 / 45 hours / △1,200円 -> a number. Blank -> None. Anything else -> ValueError."""
    if isinstance(value, bool):
        raise ValueError(value)
    if isinstance(value, (int, float, Decimal)):
        return Decimal(str(value))
    text = unicodedata.normalize("NFKC", plain(value)).strip()
    if text.lower() in _BLANK:
        return None
    m = re.fullmatch(rf"(?i)(?P<open>\()?\s*(?P<sign>[-+△▲▼−–])?\s*(?:[£$€¥\\]|GBP|EUR|USD|JPY|CNY|RMB)?\s*(?P<sign2>[-−–])?(?P<n>\d{{1,3}}(?:,\d{{3}})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)\s*(?:(?:GBP|EUR|USD|pounds?|euros?)\b|{_UNIT})?\s*(?P<close>\))?", text)
    if not m or bool(m["open"]) != bool(m["close"]):
        raise ValueError(text)
    try:
        n = Decimal(m["n"].replace(",", ""))
    except InvalidOperation as exc:
        raise ValueError(text) from exc
    return -n if m["open"] or m["sign2"] or (m["sign"] or "+") != "+" else n


def is_number(value) -> bool:
    try:
        return number(value) is not None
    except ValueError:
        return False


def date(value) -> dt.date | None:
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    if isinstance(value, (int, float, Decimal)) and not 19000101 <= value <= 21991231:
        return None
    text = unicodedata.normalize("NFKC", plain(value))
    m = _DATE.fullmatch(text)
    try:
        if m:
            return dt.date(int(m[1]), int(m[2] or m[4]), int(m[3] or 1))
        if m := re.fullmatch(r"(20\d{2})(\d{2})(\d{2})", text):
            return dt.date(int(m[1]), int(m[2]), int(m[3]))
        said = dates.day(text) if re.search(r"\d", text) else None          # 14/12/2026, 14 Dec 2026: the day comes first
        return dt.date.fromisoformat(said) if said else None
    except ValueError:
        return None


def money(value, head: str) -> str:
    """A number for reading: 1,234.50 in a column of money, 1,234.5 in one of hours."""
    n = value if isinstance(value, Decimal) else Decimal(str(value))
    return f"{n:,.2f}" if n != n.to_integral_value() and -n.as_tuple().exponent <= 2 and _MONEY.search(head) else f"{n:,}"


def same(text: str) -> str:
    """Total amount, total_amount and Total Amount (£) are meant to be the same heading; this takes away what does not count."""
    return re.sub(r"[\s　_・]+|[（(][^（）()]*[)）]$", "", unicodedata.normalize("NFKC", text)).casefold()


def closest(name: str, have: list[str]) -> str:
    """The heading that was probably meant, or nothing."""
    want = same(name)
    for h in have:
        if same(h) == want:
            return h
    inside = [h for h in have if want and same(h) and (want in same(h) or same(h) in want)]
    if len(inside) == 1:
        return inside[0]
    near = difflib.get_close_matches(want, [same(h) for h in have], 1, .6)
    return next((h for h in have if near and same(h) == near[0]), "")


@dataclass
class Table:
    heads: list[str]
    rows: list[list]
    notes: list[tuple[str, dict]] = field(default_factory=list)
    where: list[str] = field(default_factory=list)          # per row: "Sales_Dunmere.csv:12", for messages about a single cell
    foot: list[list] = field(default_factory=list)          # the line with the totals: written and shown, but never counted again

    def at(self, name: str) -> int:
        if name in self.heads:
            return self.heads.index(name)
        same_ones = [i for i, h in enumerate(self.heads) if same(h) == same(name)]
        if len(same_ones) == 1:
            return same_ones[0]
        raise AIError("no_column", column=name[:60], have=[h[:60] for h in self.heads[:30]], best=closest(name, self.heads))

    def with_rows(self, picks: list[int]) -> Table:
        return Table(self.heads, [self.rows[i] for i in picks], [], [self.where[i] for i in picks] if self.where else [])

    def only(self, columns: list[int]) -> Table:
        return Table([self.heads[c] for c in columns], [[r[c] for c in columns] for r in self.rows], [], self.where, [[r[c] for c in columns] for r in self.foot])

    def with_total(self, word: str) -> Table:
        """The same with a last line that adds up what can be added up: amounts, quantities and hours, not prices, levels or codes."""
        kinds = [kind for kind, _ in self.cells().values()]
        sums = [i for i, h in enumerate(self.heads) if kinds[i] == "number" and (_MONEY.search(h) or _QUANTITY.search(h)) and not re.search(r"(?i)price|rate|level|limit", h)] or [i for i, k in enumerate(kinds) if k == "number"]
        if not sums or not self.rows:
            return self
        line: list = [None] * len(self.heads)
        for i in sums:
            line[i] = sum((number(r[i]) or Decimal(0) for r in self.rows), Decimal(0))
        first = next((i for i in range(len(self.heads)) if i not in sums), None)
        if first is not None:
            line[first] = word
        return Table(self.heads, self.rows, self.notes, self.where, [line])

    def cells(self) -> dict[str, tuple[str, list[str]]]:
        """What stands in each column: number, date or word, and for words the different ones. For checking a draft on this computer; no model gets it."""
        out = {}
        for i, h in enumerate(self.heads):
            said = [x for r in self.rows[:3000] if (x := plain(r[i])) != ""]
            code = any(re.fullmatch(r"0\d+", x) for x in said)
            kind = "word" if not said or code else "date" if all(date(x) for x in said) else "number" if all(is_number(x) for x in said) else "word"
            out[h] = kind, list(dict.fromkeys(said))[:80] if kind == "word" else []
        return out

    def digest(self) -> str:
        """What the table says, without the time stamps that Excel files carry."""
        return hashlib.sha256(repr([self.heads, [[plain(c) for c in r] for r in [*self.rows, *self.foot]]]).encode()).hexdigest()

    def sample(self, n: int = 8) -> dict:
        return {"heads": self.heads[:12], "rows": [[(money(c, h).replace(",", "") if isinstance(c, (Decimal, float)) else plain(c))[:60] for c, h in zip(r[:12], self.heads)] for r in [*self.rows[:n], *(self.foot if len(self.rows) <= n else [])]], "count": len(self.rows), "columns": len(self.heads)}


def _decode(name: str, raw: bytes) -> str:
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", "replace")
    # two bytes make one sign in Japanese and Chinese; a £ or an é from an Excel on a British PC stands alone
    alone = not re.search(rb"[\x80-\xff]{2}", raw)
    for enc in ("utf-8-sig", *(("cp1252",) if alone else ()), "cp932", "gb18030", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise AIError("table_encoding", name=name)


def _csv(name: str, raw: bytes) -> list[list]:
    text = _decode(name, raw).replace("\x00", "")
    first = next((line for line in text.splitlines() if line.strip()), "")
    mark = max(",\t;", key=first.count)
    try:
        return [[c.strip() for c in r] for r in csv.reader(io.StringIO(text, newline=""), delimiter=mark)]
    except csv.Error as exc:
        raise AIError("table_broken", name=name) from exc


def _xlsx(name: str, raw: bytes) -> list[list]:
    import openpyxl
    try:
        check_zip(raw)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            formulas = any(re.search(rb"<f[ >/]", z.read(n)) for n in z.namelist() if n.startswith("xl/worksheets/sheet"))
        book = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        sheet = next((s for s in book.worksheets if s.sheet_state == "visible"), book.worksheets[0])
        rows = [list(r) for r in sheet.iter_rows(values_only=True, max_row=MAX_ROWS + 50)]
        title = sheet.title
        book.close()
        if formulas:          # a file that no Excel has saved yet knows its formulas, but not their results
            book = openpyxl.load_workbook(io.BytesIO(raw), read_only=True)
            for r, cells in enumerate(book[title].iter_rows(values_only=True, max_row=len(rows))):
                for c, v in enumerate(cells):
                    if isinstance(v, str) and v.startswith("=") and rows[r][c] is None:
                        raise AIError("table_not_calculated", name=name)
            book.close()
        return rows
    except AIError:
        raise
    except Exception as exc:  # noqa: BLE001 - damaged files fail in many ways
        raise AIError("table_broken", name=name) from exc


def read(name: str, raw: bytes) -> Table:
    base = name.rsplit("/", 1)[-1]
    suffix = base.rpartition(".")[2].lower()
    if suffix not in ("csv", "tsv", "txt", "xlsx", "xlsm"):
        raise AIError("table_kind", name=base)
    rows = _xlsx(base, raw) if suffix.startswith("xls") else _csv(base, raw)
    filled = [sum(plain(c) != "" for c in r) for r in rows]
    if not any(filled):
        raise AIError("table_empty", name=base)
    need = max(1, min(2, max(filled)), round(max(filled) * .6))
    top = next(i for i, n in enumerate(filled) if n >= need)          # the first row that is about as wide as the table: above it stand titles
    width = max(i + 1 for r in rows[top:] for i, c in enumerate(r) if plain(c) != "")
    heads, seen = [], {}
    for i in range(width):
        h = re.sub(r"\s+", " ", plain(rows[top][i]) if i < len(rows[top]) else "") or f"#{i + 1}"
        seen[h] = seen.get(h, 0) + 1
        heads.append(h if seen[h] == 1 else f"{h}_{seen[h]}")
    body, where, totals = [], [], 0
    for i, r in enumerate(rows[top + 1:], top + 2):
        r = (list(r) + [None] * width)[:width]
        first = next((plain(c) for c in r if plain(c) != ""), None)
        if first is None:
            continue
        if _TOTAL.match(first) and width > 1:          # added up by hand below the table: counted twice if it stays
            totals += 1
            continue
        body.append(r)
        where.append(f"{base}:{i}")
        if len(body) > MAX_ROWS:
            raise AIError("table_too_long", name=base, max=MAX_ROWS)
    return Table(heads, body, [("totals_left_out", {"n": totals, "name": base})] if totals else [], where)


def join(tables: list[tuple[str, Table]], gaps: str = "stop") -> Table:
    """One below the other, by heading and not by position."""
    heads = list(tables[0][1].heads)
    for name, t in tables[1:]:
        missing = [h for h in heads if not any(same(h) == same(x) for x in t.heads)]
        extra = [h for h in t.heads if not any(same(h) == same(x) for x in heads)]
        if (missing or extra) and gaps == "stop":
            raise AIError("heads_differ", name=name.rsplit("/", 1)[-1], other=tables[0][0].rsplit("/", 1)[-1], missing=missing[:8], extra=extra[:8])
        heads += extra
    rows, where, notes = [], [], []
    for _, t in tables:
        at = [next((i for i, x in enumerate(t.heads) if same(x) == same(h)), None) for h in heads]
        rows += [[r[i] if i is not None else None for i in at] for r in t.rows]
        where += t.where
        notes += t.notes
    if len(rows) > MAX_ROWS:
        raise AIError("table_too_long", name="", max=MAX_ROWS)
    return Table(heads, rows, notes, where)


_CANONICAL = re.compile(r"-?(?:0|[1-9]\d{0,14})(?:\.\d{1,10})?")


def _cell(value):
    """Numbers become numbers, 00123 stays 00123."""
    if isinstance(value, str) and _CANONICAL.fullmatch(value):
        value = Decimal(value)
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    return value


def _dates(rows: list[list], c: int, all_of_them: bool) -> bool:
    """Is everything in this column a day? In an Excel file it becomes a real date; in a CSV file only if two ways of writing it have met."""
    cells = [r[c] for r in rows if plain(r[c]) != ""]
    if not cells or not all(isinstance(x, dt.date) or isinstance(x, str) and re.search(r"[A-Za-z年/.-]", x) and not re.fullmatch(r"\D*\d{4}\D{0,2}|\d{4}[-/.年]\d{1,2}月?", x) and ":" not in x and date(x) for x in cells):
        return False
    return all_of_them or len({re.sub(r"[A-Za-z]+", "a", re.sub(r"\d+", "0", x)) if isinstance(x, str) else "real" for x in cells}) > 1


def _pounds(table: Table, c: int) -> bool:
    """Is everything in this column an amount in pounds, whether "£1,008.00" or 1008? An Excel file gets numbers that can be added up."""
    cells = [r[c] for r in table.rows if plain(r[c]).strip().lower() not in _BLANK]
    return bool(_MONEY.search(plain(table.heads[c]))) and any(isinstance(x, str) and "£" in x for x in cells) and all(is_number(x) and not re.search(r"(?i)[$€¥\\]|eur|usd|jpy|cny|rmb|\(", plain(x)) for x in cells)


def to_bytes(table: Table, suffix: str, now: dt.datetime) -> bytes:
    days = [c for c in range(len(table.heads)) if _dates(table.rows, c, suffix != "csv")]
    rows = [[date(v) if c in days and plain(v) != "" else v for c, v in enumerate(r)] for r in table.rows] if days else table.rows
    if suffix == "csv":
        out = io.StringIO()
        w = csv.writer(out, lineterminator="\r\n")
        # a text that Excel would take for a formula gets a ' in front
        w.writerows([[f"'{c}" if re.match(r"[=@]|[+-](?![\d.,]*$)", c) else c for c in map(plain, r)] for r in [table.heads, *rows, *table.foot]])
        return out.getvalue().encode("utf-8-sig")
    pounds = [c for c in range(len(table.heads)) if _pounds(table, c)]
    if pounds:
        rows = [[number(v) if c in pounds and plain(v).strip().lower() not in _BLANK else v for c, v in enumerate(r)] for r in rows]
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Sheet1"
    for r, row in enumerate([table.heads, *rows, *table.foot], 1):
        for c, value in enumerate(row, 1):
            value = value if r == 1 else _cell(value)
            if isinstance(value, str):
                value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", value)
            cell = sheet.cell(r, c, value)
            if isinstance(value, str):
                cell.data_type = "s"          # never a formula
            elif isinstance(value, dt.date):
                cell.number_format = "mm-dd-yy"          # Excel's own name for "short date": shown as 14/12/2026 on a British PC, as 2026/12/14 on a Japanese one
            elif (c - 1 in pounds or isinstance(value, float)) and isinstance(value, (int, float)) and round(value, 2) == value and _MONEY.search(plain(table.heads[c - 1])):
                cell.number_format = "#,##0.00"
            elif isinstance(value, int) and not isinstance(value, bool) and abs(value) >= 1000:
                cell.number_format = "#,##0"
    for c in range(1, len(table.heads) + 1):
        head = sheet.cell(1, c)
        head.font, head.fill, head.alignment = Font(bold=True), PatternFill("solid", fgColor="E9EFF8"), Alignment(vertical="center")
        width = max(sum(2 if ord(ch) > 0x2fff else 1 for ch in plain(r[c - 1])) for r in [table.heads, *rows[:200], *table.foot])
        sheet.column_dimensions[get_column_letter(c)].width = min(48, max(9, width + 3))
    sheet.freeze_panes = "A2"
    book.properties.creator, book.properties.created, book.properties.modified = "FlowForge AI", now, now
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
