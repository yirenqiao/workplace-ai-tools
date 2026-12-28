"""The sample folder of an invented company, and the flows that can be taken as a start. Names come from the language files."""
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

TEMPLATES = ("month_folders", "sales_sum", "archive_old", "low_stock", "split_shops", "scan_names", "daily_copy", "reports_in")
AT_START = ("month_folders", "sales_sum", "low_stock")


def _pdf(text: str) -> bytes:
    """The smallest PDF that opens."""
    stream = f"BT /F1 20 Tf 60 760 Td ({text}) Tj ET".encode("latin-1", "replace")
    parts = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>", b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>", b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream), b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    out, at = b"%PDF-1.4\n", []
    for n, p in enumerate(parts, 1):
        at.append(len(out))
        out += b"%d 0 obj%s endobj\n" % (n, p)
    start = len(out)
    return out + b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % a for a in at) + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % start


def fill(root: Path, lang: str, now: dt.datetime) -> None:
    """Makes the folder anew. Dates count back from today, so that "older than 90 days" always finds something."""
    say, rnd = words.of(lang), random.Random(7)
    shutil.rmtree(root, ignore_errors=True)
    last = now.replace(day=1) - dt.timedelta(days=1)
    before = last.replace(day=1) - dt.timedelta(days=1)

    def put(folder: str, name: str, data: bytes, days: float) -> None:
        p = root / say(f"sample.{folder}") / unicodedata.normalize("NFC", name)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        os.utime(p, ((now - dt.timedelta(days=days)).timestamp(),) * 2)
    note = "FICTITIOUS SAMPLE"
    for n, (kind, day) in enumerate((("invoice", last), ("invoice", last - dt.timedelta(days=6)), ("estimate", last - dt.timedelta(days=11)), ("invoice", before), ("estimate", before - dt.timedelta(days=9)))):
        put("inbox", f"{say(f'sample.{kind}')}_{say(f'sample.supplier{n % 3 + 1}')}_{day:%Y%m%d}.pdf", _pdf(f"{note} {n + 1}"), 2 + n)
    put("inbox", f"{say('sample.memo')}.txt", (say("sample.memo_text") + "\n").encode("utf-8-sig"), 4)
    put("inbox", f"{say('sample.order')}_{last:%Y%m}.xlsx", table.to_bytes(table.Table([say("sample.item"), say("sample.qty")], [[say("sample.item1"), 10], [say("sample.item2"), 4]]), "xlsx", now), 5)
    for shop in (1, 2, 3):
        name, rows = say(f"sample.shop{shop}"), []
        for i in range(14):
            n = rnd.randint(1, 5)
            qty = rnd.randint(2, 30)
            price = (480, 1200, 350, 2600, 90)[n - 1]
            rows.append([(last.date().replace(day=1) + dt.timedelta(days=i * 2)).isoformat(), name, say(f"sample.item{n}"), qty, f"{qty * price:,}" if shop == 2 else qty * price])
        t = table.Table([say(f"sample.{c}") for c in ("date", "shop", "item", "qty", "amount")], rows)
        if shop == 3:          # as people send it: with a title above and a total below
            t.foot = [[say("data.total"), None, None, None, sum(Decimal(r[4]) for r in rows)]]
        put("sales", f"{say('sample.sales')}_{name}_{last:%Y%m}.{'xlsx' if shop == 3 else 'csv'}", table.to_bytes(t, "xlsx" if shop == 3 else "csv", now), 8 + shop)
    stock = [(1, 42, 30), (2, 8, 20), (3, 65, 40), (4, 3, 10), (5, 120, 80), (6, 14, 15), (7, 33, 12), (8, 50, 25)]
    put("stock", f"{say('sample.stock_table')}.xlsx", table.to_bytes(table.Table([say(f"sample.{c}") for c in ("code", "item", "now", "point", "supplier")], [[f"00{100 + n}", say(f"sample.item{n}"), have, point, say(f"sample.supplier{n % 3 + 1}")] for n, have, point in stock]), "xlsx", now), .5)
    for days in (1, 2, 5, 33, 61, 95, 101, 118, 140, 163, 199):
        d = now - dt.timedelta(days=days)
        put("daily", f"{say('sample.daily_report')}_{d:%Y%m%d}.txt", (say("sample.daily_text", day=d.date().isoformat()) + "\n").encode("utf-8-sig"), days - .1)
    for n in range(1, 6):
        put("scans", f"scan{n:04d}.pdf", _pdf(f"{note} scan {n}"), 3 + n)


def template(name: str, lang: str) -> dict:
    """A flow in the words of this language: folders, headings and all."""
    say = words.of(lang)
    s = lambda k: say(f"sample.{k}")          # noqa: E731

    def step(sid: str, do: str, after: str = "", when: str = "ok", **values) -> dict:
        return {"id": sid, "do": do, "after": after.split() if after else [], "when": when, "set": values}
    sales = f"{s('sales')}_*"
    steps, schedule = {
        "month_folders": ([step("s1", "find", folder=s("inbox"), names="*.pdf"), step("s2", "move", "s1", to=f"{s('sorted')}/{{file_month}}")], ""),
        "sales_sum": ([step("s1", "find", folder=s("sales"), names=sales), step("s2", "read", "s1"), step("s3", "sum", "s2", by=[s("shop")], how="sum", columns=[s("amount")], total=True),
                       step("s4", "save", "s3", name=f"{s('reports')}/{s('sales_total')}_{{last_yyyymm}}.xlsx"), step("s5", "note", "s4", text=say("tpl.sales_sum_note", amount=s("amount")))], "0 9 1 * *"),
        "archive_old": ([step("s1", "find", folder=s("daily"), names=f"{s('daily_report')}_*", older=90, unit="day"), step("s2", "zip", "s1", name=f"{s('archive')}/{s('daily_report')}_{{yyyymmdd}}.zip", remove=True)], "0 18 L * *"),
        "low_stock": ([step("s1", "find", folder=s("stock"), names=f"{s('stock_table')}*"), step("s2", "read", "s1"), step("s3", "keep", "s2", column=s("now"), op="<", value=f"[{s('point')}]"), step("s4", "check", "s3", what="rows", op=">=", n=1),
                       step("s5", "mail", "s4", to="order@example.com", subject=say("tpl.low_stock_subject"), text=say("tpl.low_stock_text"), name=f"{s('drafts')}/{s('order')}_{{today}}.eml"), step("s6", "note", "s4", "else", text=say("tpl.low_stock_none"))], "30 8 * * 1"),
        "split_shops": ([step("s1", "find", folder=s("sales"), names=sales), step("s2", "read", "s1"), step("s3", "sort", "s2", column=s("date")), step("s4", "save", "s3", name=f"{s('by_shop')}/{s('sales')}_{{value}}.xlsx", split=s("shop"))], ""),
        "scan_names": ([step("s1", "find", folder=s("scans"), names="*.pdf"), step("s2", "rename", "s1", name=f"{s('scan')}_{{file_date}}_{{n}}")], ""),
        "daily_copy": ([step("s1", "find", folder=s("stock"), names="*"), step("s2", "copy", "s1", to=f"{s('copies')}/{{today}}")], "0 18 * * *"),
        "reports_in": ([step("s1", "find", folder=s("daily"), names=f"{s('daily_report')}_*", newer=2, unit="day"), step("s2", "check", "s1", what="files", op=">=", n=3), step("s3", "note", "s2", "else", text=say("tpl.reports_in_note"))], "0 10 * * 1-5"),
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
