"""Hands the checked figures on: Excel, CSV, the import files of three accounting programs, and an archive with an index.

The columns of the import files follow the help pages of the makers (links in FORMATS, read in December 2026):
 - Xero, "Import bills and credit notes": one row per line, dates DD/MM/YYYY, a credit note has negative amounts, tax rates by the name they have in Xero
 - QuickBooks Online, "Import bills": columns are matched on the screen, credit notes are not supported
 - Sage 50 Accounts (UK), "Audit trail transactions data fields you can import": one row per rate, PI = purchase invoice, PC = purchase credit
Texts from papers are other people's texts. A cell that starts with = + - @ would be run as a formula by Excel, so such cells get a '.
"""
from __future__ import annotations

import csv
import io
import re
import unicodedata
import zipfile
from collections.abc import Callable
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .fields import percent
from .tray import BANK, Tray

Say = Callable[[str], str]          # a key of the texts -> the text in the language of the screen
FORMATS = {"xero": "https://central.xero.com/s/article/Import-bills-and-credit-notes", "quickbooks": "https://quickbooks.intuit.com/learn-support/en-uk/help-article/import-transactions/import-bills-quickbooks-online/L4Q6QWsRw_GB_en_GB",
           "sage50": "https://gb-kb.sage.com/portal/app/portlets/results/viewsolution.jsp?solutionid=250321114601443"}
# How the tax rates are called in the programs. Only names that stand in the documentation of the makers; elsewhere the column stays empty and is chosen in the program.
TAX_NAMES = {"xero": {"GB": {20: "20% (VAT on Expenses)", 5: "5% (VAT on Expenses)", 0: "Zero Rated Expenses", "exempt": "Exempt Expenses", None: "No VAT"}}, "quickbooks": {"GB": {20: "20.0% S", 5: "5.0% R", 0: "0.0% Z", "exempt": "Exempt", None: "No VAT"}},
             "sage50": {"GB": {20: "T1", 5: "T5", 0: "T0", "exempt": "T2", None: "T9"}}}


def harmless(v):
    if isinstance(v, str):
        v = "".join(c for c in v if c == "\n" or ord(c) >= 32)
        if v[:1] in ("=", "+", "-", "@", "\t") and not re.fullmatch(r"-?\d[\d,.]*", v):
            return "'" + v
    return v


def units(cents) -> Decimal | None:
    """123456 -> 1234.56; the price 3.45 (cents) -> 0.0345"""
    if cents is None:
        return None
    n = Decimal(str(cents)) / 100
    return n.quantize(Decimal("0.01")) if n == n.quantize(Decimal("0.01")) else n


def _value(c):
    return (c or {}).get("value")


def _day(iso: str | None) -> date | None:
    return date.fromisoformat(iso) if iso else None


def _rate(r) -> str:
    return "" if r is None else str(r) if r == "exempt" else f"{r}%"


# ---------------------------------------------------------------- everything, for Excel or any other program
def heads(tray: Tray, rows: list[dict], say: Say) -> tuple[list[str], list[list]]:
    records = [(r, tray.record(r)) for r in rows]
    most = max((len(rec["taxes"]) for _, rec in records), default=0)
    keys = ["id", "type", "issuer", "country", "reg_no", "number", "date", "due", "po", "recipient", "currency", "net", "total"]
    names = [say(f"col.{k}") for k in keys] + [f"{say(f'col.{k}')} {n}" if most > 1 else say(f"col.{k}") for n in range(1, most + 1) for k in ("tax_name", "rate", "base", "tax")] + [say(f"col.{k}") for k in ("account", *(f"bank.{b}" for b in BANK), "bank_ok", "state", "notes", "file")]
    out = []
    for r, rec in records:
        f = rec["fields"]
        vat = sum(_value(t["tax"]) or 0 for t in rec["taxes"])
        net = _value(rec["net"]) if rec["net"] else _value(f.get("total")) - vat if _value(f.get("total")) is not None else None
        row = [r["id"], say(f"type.{rec['type']['value']}"), *(_value(f.get(k)) for k in ("issuer", "country", "reg_no", "number")), _day(_value(f.get("date"))), _day(_value(f.get("due"))), *(_value(f.get(k)) for k in ("po", "recipient", "currency")), units(net), units(_value(f.get("total")))]
        for t in [*rec["taxes"], *[None] * (most - len(rec["taxes"]))]:
            row += [t["name"], _rate(t["rate"]), units(_value(t["base"])), units(_value(t["tax"]))] if t else [None] * 4
        row += [r["account"], *(_value(rec["bank"].get(b)) for b in BANK), _value(rec.get("bank_ok")), say("col.done" if r["done"] else "col.open"), "; ".join(dict.fromkeys(say(f"short.{x['code']}") for x in rec["findings"])), r["name"]]
        out.append(row)
    return names, [[harmless(v) for v in row] for row in out]


def lines(tray: Tray, rows: list[dict], say: Say) -> tuple[list[str], list[list]]:
    names = [say(f"col.{k}") for k in ("id", "issuer", "number", "date", "currency", "line", "name", "qty", "unit", "price", "amount", "rate", "account")]
    out = []
    for r in rows:
        rec = tray.record(r)
        f = rec["fields"]
        for n, i in enumerate(rec["items"], 1):
            c = i["cells"]
            out.append([r["id"], _value(f.get("issuer")), _value(f.get("number")), _day(_value(f.get("date"))), _value(f.get("currency")), n, *(_value(c.get(k)) for k in ("name", "qty", "unit")), units(_value(c.get("price"))), units(_value(c.get("amount"))), _rate(_value(c.get("rate"))), r["account"]])
    return names, [[harmless(v) for v in row] for row in out]


def to_csv(names: list[str], rows: list[list], days: str = "%Y-%m-%d") -> bytes:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(names)
    w.writerows([["" if v is None else v.strftime(days) if isinstance(v, date) else int(v) if isinstance(v, float) and v == int(v) else v for v in row] for row in rows])
    return out.getvalue().encode("utf-8-sig")


def _sheet(ws, names: list[str], rows: list[list]) -> None:
    ws.append(names)
    for row in rows:
        ws.append(row)
    for c in ws[1]:
        c.font, c.fill, c.alignment = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="23497F"), Alignment(vertical="center", wrap_text=True)
    for n in range(1, len(names) + 1):
        cells = ws[get_column_letter(n)]
        for c in cells[1:]:
            if isinstance(c.value, Decimal):
                c.number_format = "#,##0.00##;[Red]-#,##0.00##"
            elif isinstance(c.value, date):
                c.number_format = "yyyy-mm-dd"
        ws.column_dimensions[get_column_letter(n)].width = min(44, max(9, *(len(str(c.value or "")) + 2 for c in cells)))
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions


def to_excel(tray: Tray, rows: list[dict], say: Say) -> bytes:
    book = Workbook()
    _sheet(book.active, *heads(tray, rows, say))
    book.active.title = say("out.sheet_papers")
    _sheet(book.create_sheet(say("out.sheet_lines")), *lines(tray, rows, say))
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


# ---------------------------------------------------------------- the import files of accounting programs
def _code(account: str) -> str:
    """"429 General expenses" -> 429. Programs that know accounts by a number get it from the beginning of the expense category."""
    m = re.match(r"\s*(\d{2,10})\b", account or "")
    return m[1] if m else ""


def _split(rec: dict) -> list[dict]:
    """The net amounts of a paper, one per line if the lines make up the net amount, otherwise one per rate: [{text, qty, price, net, tax, rate}] in cents."""
    taxes = [t for t in rec["taxes"] if t["base"]]
    vat = sum(_value(t["tax"]) or 0 for t in rec["taxes"])
    total = _value(rec["fields"].get("total")) or 0
    net = _value(rec["net"]) if rec["net"] else total - vat
    cells = [{k: _value(c) for k, c in i["cells"].items()} for i in rec["items"]]
    rates = {t["rate"]: t for t in taxes}
    if cells and all(c.get("amount") is not None for c in cells) and sum(c["amount"] for c in cells) == net and net + vat == total and len({t["name"] for t in taxes}) <= 1 and (len(rates) <= 1 or all(c.get("rate") in rates for c in cells)):
        only = next(iter(rates), None)
        out = [{"text": c.get("name") or "", "qty": c.get("qty"), "price": c.get("price"), "net": c["amount"], "rate": c.get("rate", only) if len(rates) > 1 else only, "tax": 0} for c in cells]
        for t in taxes:          # the tax of a rate is shared out over its lines; the last one takes the odd cents
            mine = [x for x in out if x["rate"] == t["rate"]]
            left = _value(t["tax"]) or 0
            for x in mine[:-1]:
                x["tax"] = int((x["net"] * percent(t["rate"]) / 100).quantize(Decimal(1), ROUND_HALF_UP)) if t["rate"] is not None else 0
                left -= x["tax"]
            if mine:
                mine[-1]["tax"] = left
        return out
    text = ", ".join(c["name"] for c in cells[:3] if c.get("name")) or rec["type"]["value"]
    if len({t["name"] for t in taxes}) == 1 and sum(_value(t["base"]) + (0 if t["inclusive"] else _value(t["tax"]) or 0) for t in taxes) == total:
        return [{"text": text, "qty": 1, "price": None, "net": _value(t["base"]) - ((_value(t["tax"]) or 0) if t["inclusive"] else 0), "tax": _value(t["tax"]) or 0, "rate": t["rate"]} for t in taxes]
    return [{"text": text, "qty": 1, "price": None, "net": total - vat, "tax": vat, "rate": taxes[0]["rate"] if len(taxes) == 1 else None}]


def _bills(tray: Tray, rows: list[dict], kinds: tuple) -> list[tuple[dict, dict, dict, int]]:
    out = []
    for r in rows:
        rec = tray.record(r)
        if rec["type"]["value"] in kinds and _value(rec["fields"].get("total")) is not None:
            out.append((r, rec, {k: _value(c) for k, c in rec["fields"].items()}, -1 if rec["type"]["value"] == "credit" else 1))
    return out


def _tax_name(program: str, home: str, land: str | None, rate) -> str:
    """The name of a rate only for papers from the own country: a German VAT is no input tax of a British firm."""
    return TAX_NAMES[program].get(home, {}).get(rate if land == home else None, "") if home else ""


def xero(tray: Tray, rows: list[dict]) -> tuple[list[str], list[list]]:
    names = ["*ContactName", "*InvoiceNumber", "*InvoiceDate", "*DueDate", "Description", "*Quantity", "*UnitAmount", "*AccountCode", "*TaxType", "TaxAmount", "Currency"]
    out = []
    for r, rec, f, sign in _bills(tray, rows, ("invoice", "credit", "receipt", "slip")):
        for x in _split(rec):
            exact = x["qty"] and x["price"] is not None and Decimal(str(x["qty"])) * Decimal(str(x["price"])) == x["net"]
            out.append([f.get("issuer"), f.get("number") or f"document-{r['id']}", _day(f.get("date")), _day(f.get("due") or f.get("date")), x["text"], x["qty"] if exact else 1, units(sign * (x["price"] if exact else x["net"])), _code(r["account"]), _tax_name("xero", tray.home(), f.get("country"), x["rate"]), units(sign * x["tax"]), f.get("currency")])
    return names, [[harmless(v) for v in row] for row in out]


def quickbooks(tray: Tray, rows: list[dict]) -> tuple[list[str], list[list]]:
    names = ["Bill No", "Supplier", "Bill Date", "Due Date", "Account", "Line Description", "Line Amount", "Line Tax Code", "Line Tax Amount", "Currency"]
    out = [[f.get("number") or f"document-{r['id']}", f.get("issuer"), _day(f.get("date")), _day(f.get("due") or f.get("date")), r["account"], x["text"], units(x["net"]), _tax_name("quickbooks", tray.home(), f.get("country"), x["rate"]), units(x["tax"]), f.get("currency")]
           for r, rec, f, _ in _bills(tray, rows, ("invoice", "receipt", "slip")) for x in _split(rec)]
    return names, [[harmless(v) for v in row] for row in out]


def sage50(tray: Tray, rows: list[dict]) -> tuple[list[str], list[list]]:
    """One row per rate. The supplier has to exist in Sage: its reference is proposed as the first eight letters of the name, as Sage does it. Only papers in pounds: the exchange rate is not on the paper."""
    names = ["Transaction Type", "Account", "Nominal Code", "Department", "Date", "Reference", "Details", "Net", "T/C", "Tax", "Exchange Rate"]
    out = []
    for r, rec, f, sign in _bills(tray, rows, ("invoice", "credit", "receipt", "slip")):
        if f.get("currency") != "GBP":
            continue
        by_rate: dict = {}
        for x in _split(rec):
            old = by_rate.setdefault(x["rate"], {**x, "net": 0, "tax": 0})
            old["net"], old["tax"] = old["net"] + x["net"], old["tax"] + x["tax"]
        for x in by_rate.values():
            out.append(["PC" if sign < 0 else "PI", re.sub(r"[^A-Z0-9]", "", str(f.get("issuer") or "").upper())[:8], _code(r["account"])[:8], 0, _day(f.get("date")), str(f.get("number") or "")[:30], x["text"].replace('"', "")[:60], units(x["net"]), _tax_name("sage50", "GB", f.get("country"), x["rate"]), units(x["tax"]), 1])
    return names, [[harmless(v) for v in row] for row in out]


PROGRAMS = {"xero": xero, "quickbooks": quickbooks, "sage50": sage50}


# ---------------------------------------------------------------- the archive
def file_name(day: str | None, issuer: str | None, total, currency: str | None) -> str:
    """2026-11-30_Quillmere-Logistics-Ltd_1759.45-GBP: the files sort themselves by day, and everything can be found without this program."""
    who = re.sub(r"[^\w&-]+", "-", unicodedata.normalize("NFKC", issuer or "")).strip("-_")[:50] or "unknown"
    return f"{day or '0000-00-00'}_{who}" + (f"_{units(total)}-{currency or ''}".rstrip("-") if total is not None else "")


def store(tray: Tray, rows: list[dict], say: Say) -> bytes:
    """The original files under names that can be searched, by month, and an index."""
    out, used, index = io.BytesIO(), set(), []
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for r in rows:
            rec = tray.record(r)
            f = {k: _value(c) for k, c in rec["fields"].items()}
            path = tray.source(r["id"])
            name = base = file_name(f.get("date"), f.get("issuer"), f.get("total"), f.get("currency"))
            n = 2
            while name in used:
                name, n = f"{base}_{n}", n + 1
            used.add(name)
            place = f"{(f.get('date') or '0000-00')[:7]}/{name}{path.suffix}"
            z.write(path, place)
            index.append([len(index) + 1, _day(f.get("date")), units(f.get("total")), f.get("currency"), f.get("issuer"), say(f"type.{rec['type']['value']}"), f.get("number"), place, say("out.pile").replace("{pages}", ", ".join(str(int(p) + 1) for p in r["pages"].split(","))) if r["pages"] else None])
        book = Workbook()
        _sheet(book.active, [say(f"col.{k}") for k in ("line", "date", "total", "currency", "issuer", "type", "number", "file", "remark")], [[harmless(v) for v in row] for row in index])
        book.active.title = say("out.index")
        buffer = io.BytesIO()
        book.save(buffer)
        z.writestr(f"{say('out.index')}.xlsx", buffer.getvalue())
        z.writestr(f"{say('out.readme_name')}.txt", say("out.readme").encode("utf-8-sig"))
    return out.getvalue()
