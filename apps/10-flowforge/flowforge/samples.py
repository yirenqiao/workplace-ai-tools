"""The sample office of an invented company, Brackenmoor Trading Ltd, and the flows that can be taken as a start.

Files, folders and headings are the same in every language of the screen; only the names of the flows and what they say come from the language files.
"""
from __future__ import annotations

import datetime as dt
import os
import random
import shutil
import unicodedata
from decimal import Decimal
from pathlib import Path

from . import flow as flows
from . import table, tokens, words

TEMPLATES = ("month_folders", "sales_sum", "archive_old", "low_stock", "split_branches", "scan_names", "daily_copy", "reports_in")
AT_START = ("month_folders", "sales_sum", "low_stock")
FOLDER = "Brackenmoor Trading (sample)"
MADE_UP = "Made-up sample. No such company, no such document."
BRANCHES = ("Ashcombe", "Dunmere", "Wexcliffe")
GOODS = (("Copy paper A4, box", "18.50"), ("Paper cups, 1,000", "42.00"), ("Ballpoint pens, 50", "9.95"), ("Till rolls, 20", "24.75"), ("Lever arch files, 10", "27.20"))
CUSTOMERS = ("Hollowbrook Café", "Fennick & Pask", "Pellbrook Design", "Northmere Packaging")
STOCK = (("Copy paper A4, box", 42, 30, "Tindlewood Stationers"), ("Paper cups, 1,000", 8, 20, "Northmere Packaging"), ("Ballpoint pens, 50", 65, 40, "Tindlewood Stationers"), ("Till rolls, 20", 3, 10, "Tindlewood Stationers"),
         ("Lever arch files, 10", 120, 80, "Tindlewood Stationers"), ("Sugar sachets, 1,000", 14, 15, "Northmere Packaging"), ("Envelopes DL, 500", 33, 12, "Tindlewood Stationers"), ("Blue roll, 6", 50, 25, "Northmere Packaging"))
OVERTIME = (("Aisha Khan", "Sales", 12), ("Beth Lowry", "Operations", 46.5), ("Colin Tate", "Operations", 45), ("Fiona Reid", "Finance", 8.5), ("Grace Okoro", "HR", 0), ("Ivan Petrov", "Operations", 31), ("Liam Doyle", "IT", 52), ("Marcus Hale", "Sales", 21.5), ("Nina Shaw", "Finance", 44.5), ("Tom Baker", "Operations", 58))
HOLIDAY = (("Aisha Khan", "Sales", 25, 19), ("Beth Lowry", "Operations", 25, 25), ("Colin Tate", "Operations", 27, 14), ("Fiona Reid", "Finance", 25, 22), ("Grace Okoro", "HR", 28, 16), ("Ivan Petrov", "Operations", 25, 11), ("Liam Doyle", "IT", 25, 24), ("Marcus Hale", "Sales", 25, 20), ("Nina Shaw", "Finance", 30, 27), ("Tom Baker", "Operations", 30, 21))
# number, customer, days since it fell due, amount, status
UNPAID = ((2207, "Fennick & Pask", 71, "1,480.00", "Reminded"), (2214, "Hollowbrook Café", 52, "96.40", "Reminded"), (2219, "Pellbrook Design", 40, "2,315.50", "Disputed"), (2226, "Hollowbrook Café", 33, "412.75", "Reminded"), (2231, "Northmere Packaging", 24, "1,000.00", ""),
          (2238, "Fennick & Pask", 16, "687.20", ""), (2240, "Pellbrook Design", 9, "1,129.99", ""), (2243, "Hollowbrook Café", 3, "58.10", ""), (2251, "Fennick & Pask", -7, "3,904.00", ""), (2256, "Northmere Packaging", -14, "240.00", ""))
PETTY = ((2, "Milk and coffee", "Kitchen", "14.35"), (3, "Taxi to Dunmere", "Travel", "22.00"), (5, "Stamps", "Post", "31.50"), (5, "Stamps", "Post", "31.50"), (9, "Light bulbs", "Repairs", "18.99"), (12, "Milk and coffee", "Kitchen", "12.80"),
         (16, "Parking, Wexcliffe", "Travel", "9.60"), (17, "Birthday cake", "Kitchen", "16.00"), (20, "Key cutting", "Repairs", "12.00"), (20, "Key cutting", "Repairs", "12.00"), (24, "Special delivery", "Post", "8.75"), (27, "Milk and coffee", "Kitchen", "15.10"))
# name, days since the last change
CONTRACTS = (("Supply agreement Tindlewood_draft", 131), ("Supply agreement Tindlewood_draft v2", 117), ("Supply agreement Tindlewood_final", 109), ("Lease Dunmere_draft", 48), ("Lease Dunmere_final", 27), ("Courier terms Quillmere_final", 12), ("Cleaning contract Wexcliffe", 402), ("Non-disclosure agreement Pellbrook", 6))


def _pdf(*lines: str) -> bytes:
    """The smallest PDF that opens."""
    rows = [x.replace("\\", "").replace("(", "\\(").replace(")", "\\)") for x in (*lines, "", MADE_UP)]
    stream = ("BT /F1 14 Tf 60 760 Td 22 TL " + " ".join(f"({x}) Tj T*" for x in rows) + " ET").encode("cp1252", "replace")
    parts = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>", b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>", b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream), b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>"]
    out, at = b"%PDF-1.4\n", []
    for n, p in enumerate(parts, 1):
        at.append(len(out))
        out += b"%d 0 obj%s endobj\n" % (n, p)
    start = len(out)
    return out + b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % a for a in at) + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % start


def _bmp(wide: int, high: int) -> tuple[bytes, int]:
    """Head and length of an empty white picture: big, and nearly free of charge, because everything after the head is zeros."""
    head = b"BM" + (1078 + wide * high).to_bytes(4, "little") + bytes(4) + (1078).to_bytes(4, "little") + (40).to_bytes(4, "little") + wide.to_bytes(4, "little") + high.to_bytes(4, "little") + b"\1\0\x08\0" + bytes(24)
    return head + b"\xff\xff\xff\0" * 256, 1078 + wide * high


def fill(root: Path, now: dt.datetime) -> None:
    """Makes the folder anew. Dates count back from today, so that "older than 90 days" always finds something."""
    rnd = random.Random(7)
    shutil.rmtree(root, ignore_errors=True)
    last = now.replace(day=1) - dt.timedelta(days=1)
    before = last.replace(day=1) - dt.timedelta(days=1)
    day = lambda d: f"{d:%d/%m/%Y}"          # noqa: E731 - as the British write it
    ago = lambda n: now - dt.timedelta(days=n)          # noqa: E731

    def put(name: str, data: bytes | table.Table, days: float, length: int = 0) -> None:
        p = root / unicodedata.normalize("NFC", name)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(table.to_bytes(data, p.suffix[1:], now) if isinstance(data, table.Table) else data)
        if length:
            os.truncate(p, length)
        os.utime(p, (ago(days).timestamp(),) * 2)
    for n, (kind, who, d, style, what, amount) in enumerate((("Invoice", "Tindlewood Stationers", last, "%d-%m-%Y", "40 boxes of copy paper", "£592.00"), ("Invoice", "Northmere Packaging", last - dt.timedelta(days=6), "%d-%m-%Y", "12 cartons of paper cups", "£403.20"),
                                                             ("Quote", "Quillmere Logistics", last - dt.timedelta(days=11), "%d %b %Y", "Daily run to Dunmere and Wexcliffe", "£1,150.00 a month"), ("Invoice", "Tindlewood Stationers", before, "%d-%m-%Y", "60 lever arch files", "£131.40"),
                                                             ("Quote", "Pellbrook Design", before - dt.timedelta(days=9), "%d %b %Y", "Price list 2027, 24 pages", "£980.00"))):
        put(f"Inbox/{kind} {who} {d.strftime(style)}.pdf", _pdf(who, f"{kind.upper()} to Brackenmoor Trading Ltd, Ashcombe", f"{d.day} {d:%B %Y}", what, f"Total {amount}"), 2 + n)
    put("Inbox/Meeting notes.txt", "Shelving for Dunmere, 10:30 with Tom Baker\r\n\r\n- Measure the back wall by the end of next week (Tom)\r\n- Ask Quillmere Logistics for a Saturday delivery (Aisha)\r\n\r\nMade-up sample.\r\n".encode("utf-8-sig"), 4)
    put(f"Inbox/Order {last:%Y-%m}.xlsx", table.Table(["Item", "Quantity"], [["Copy paper A4, box", 40], ["Paper cups, 1,000", 12]]), 5)
    for nth, branch in enumerate(BRANCHES):
        rows = []
        for i in range(14):
            item, price = GOODS[rnd.randint(0, 4)]
            who, quantity = CUSTOMERS[rnd.randint(0, 3)], rnd.randint(2, 30)
            amount, d = quantity * Decimal(price), last.replace(day=1) + dt.timedelta(days=i * 2 + nth % 2)
            rows.append([d.date() if nth == 2 else day(d), branch, who, item, quantity, f"£{amount:,}" if nth == 1 else amount if nth else str(amount)])
        t = table.Table(["Date", "Branch", "Customer", "Item", "Quantity", "Amount"], rows)
        if nth == 2:          # as people send it: with the total in the last line
            t.foot = [["Total", None, None, None, None, sum(r[5] for r in rows)]]
        name = f"Sales/Sales_{branch}_{last:%Y%m}"
        put(f"{name}.xlsx" if nth == 2 else f"{name}.csv", t if nth == 2 else table.to_bytes(t, "csv", now).decode("utf-8-sig").encode("cp1252"), 9 + nth)          # Excel on a British PC writes a plain CSV in this code
    put("Stock/Stock list.xlsx", table.Table(["Code", "Item", "In stock", "Reorder level", "Supplier"], [[f"00{101 + n}", item, have, level, who] for n, (item, have, level, who) in enumerate(STOCK)]), .5)
    for n in (1, 2, 5, 33, 61, 95, 101, 118, 140, 163, 199):
        d = ago(n)
        put(f"Daily reports/Report_{d:%Y-%m-%d}.txt", f"Warehouse report, Ashcombe, {d.day} {d:%B %Y}\r\n\r\nDeliveries in: {n % 7 + 6}\r\nOrders out: {n % 11 + 31}\r\nReturns: {n % 3}\r\nTom Baker\r\n\r\nMade-up sample.\r\n".encode("utf-8-sig"), n - .1)
    for n in range(1, 6):
        put(f"Scans/scan{n:04d}.pdf", _pdf(f"Delivery note {4410 + n}", "Quillmere Logistics", "Received by the warehouse, Ashcombe"), 3 + n)
    put(f"HR/Overtime_{last:%Y%m}.xlsx", table.Table(["Name", "Department", "Overtime"], [list(r) for r in OVERTIME]), 7)
    put("HR/Holiday.xlsx", table.Table(["Name", "Department", "Allowance", "Taken", "Left"], [[*r, r[2] - r[3]] for r in HOLIDAY]), 3)
    put("Finance/Unpaid invoices.csv", table.Table(["Invoice", "Customer", "Due", "Amount", "Status"], [[f"BT-{no}", who, day(ago(n)), f"£{amount}", status] for no, who, n, amount, status in UNPAID]), 1)
    put(f"Finance/Petty cash_{last:%Y%m}.csv", table.Table(["Date", "What for", "Category", "Amount"], [[day(last.replace(day=n)), what, kind, amount] for n, what, kind, amount in PETTY]), 10)
    for name, n in CONTRACTS:
        put(f"Contracts/{name}.pdf", _pdf(name.split("_")[0], "Brackenmoor Trading Ltd, Ashcombe", *(["DRAFT, not signed"] if "_draft" in name else [])), n)
    put("Marketing/Spring leaflet.pdf", _pdf("Spring offers", "Paper cups, 1,000: £39.50 until 30 April"), 64)
    put(f"Marketing/Price list {now.year + 1}.xlsx", table.Table(["Item", "Price"], [[item, Decimal(price)] for item, price in GOODS]), 15)
    head, length = _bmp(4000, 3000)
    put("Marketing/Shop front Wexcliffe.bmp", head, 210, length)


def template(name: str, lang: str) -> dict:
    """A flow for the sample office. What it is called and what it writes is in the words of this language."""
    say = words.of(lang)

    def step(sid: str, do: str, after: str = "", when: str = "ok", **values) -> dict:
        return {"id": sid, "do": do, "after": after.split() if after else [], "when": when, "set": values}
    steps, schedule = {
        "month_folders": ([step("s1", "find", folder="Inbox", names="*.pdf"), step("s2", "move", "s1", to="Sorted/{file_month}")], ""),
        "sales_sum": ([step("s1", "find", folder="Sales", names="Sales_*"), step("s2", "read", "s1"), step("s3", "sum", "s2", by=["Branch"], how="sum", columns=["Amount"], total=True),
                       step("s4", "save", "s3", name="Reports/Sales total_{last_yyyymm}.xlsx"), step("s5", "note", "s4", text=say("tpl.sales_sum_note"))], "0 9 1 * *"),
        "archive_old": ([step("s1", "find", folder="Daily reports", names="Report_*", older=90, unit="day"), step("s2", "zip", "s1", name="Archive/Reports_{yyyymmdd}.zip", remove=True)], "0 18 L * *"),
        "low_stock": ([step("s1", "find", folder="Stock", names="Stock list*"), step("s2", "read", "s1"), step("s3", "keep", "s2", column="In stock", op="<", value="[Reorder level]"), step("s4", "check", "s3", what="rows", op=">=", n=1),
                       step("s5", "mail", "s4", to="orders@example.com", subject=say("tpl.low_stock_subject"), text=say("tpl.low_stock_text"), name="Drafts/Order_{today}.eml"), step("s6", "note", "s4", "else", text=say("tpl.low_stock_none"))], "30 8 * * 1"),
        "split_branches": ([step("s1", "find", folder="Sales", names="Sales_*"), step("s2", "read", "s1"), step("s3", "sort", "s2", column="Date"), step("s4", "save", "s3", name="By branch/Sales_{value}.xlsx", split="Branch")], ""),
        "scan_names": ([step("s1", "find", folder="Scans", names="*.pdf"), step("s2", "rename", "s1", name="Scan_{file_date}_{n}")], ""),
        "daily_copy": ([step("s1", "find", folder="Stock", names="*"), step("s2", "copy", "s1", to="Copies/{today}")], "0 18 * * *"),
        "reports_in": ([step("s1", "find", folder="Daily reports", names="Report_*", newer=2, unit="day"), step("s2", "check", "s1", what="files", op=">=", n=3), step("s3", "note", "s2", "else", text=say("tpl.reports_in_note"))], "0 10 * * 1-5"),
    }[name]
    return flows.tidy({"name": say(f"tpl.{name}"), "schedule": schedule, "steps": steps, "say": say(f"tpl.{name}_say")})


def _pairs(text: str) -> set[str]:
    text = "".join(ch for ch in unicodedata.normalize("NFKC", text).casefold() if ch.isalnum() or ch == " ")
    out = set()
    for w in text.split():
        out |= {w} if w.isascii() else {w[i:i + 2] for i in range(len(w) - 1)} or {w}
    return out


def near(text: str, lang: str) -> list[dict]:
    """Without AI: the templates whose example is most like what was written. The words of the template count more than its small words."""
    say, want, out = words.of(lang), _pairs(text), []
    for name in TEMPLATES:
        example, marks = _pairs(say(f"tpl.{name}_say")), [w for w in say(f"tpl.{name}_words").split() if w.casefold() in unicodedata.normalize("NFKC", text).casefold()]
        score = len(want & example) / max(1, len(want | example)) + .15 * len(marks)
        out.append({"name": name, "score": round(score, 3), "same": text.strip() == say(f"tpl.{name}_say").strip()})
    return sorted(out, key=lambda x: (not x["same"], -x["score"]))


__all__ = ["AT_START", "TEMPLATES", "fill", "near", "template", "tokens"]
