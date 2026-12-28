"""Makes the sample papers: what a fictional wholesaler gets from its suppliers in four countries and one that does not say where it is. Every company, person, number and account is invented.

    python scripts/make_samples.py        (needs Playwright's Chromium and the fonts Liberation, DejaVu, Carlito and Caladea)
The numbers cannot belong to anybody: the VAT numbers stand in a range that is not given out, sort codes begin with 00, phone numbers and postcodes are the ones for fiction.
"""
import json
import os
import random
import sys
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]
import paperlook  # noqa: E402

from invoicelantern import countries  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "invoicelantern" / "sample_data"
ME = "Brackenmoor Trading Ltd"
HERE = [ME, "4 Foundry Lane", "Ashcombe", "ZZ99 1AB"]
SANS, SERIF, MONO, SOFT, BOOK = "'Liberation Sans'", "'Liberation Serif'", "'Liberation Mono'", "Carlito", "Caladea"
D = Decimal


def number(land: str, seed: str) -> str:
    """The first invented number whose check digits are right."""
    rng = random.Random(seed)
    make = {"GB": lambda: "999" + f"{rng.randrange(10 ** 6):06d}", "DE": lambda: "999" + f"{rng.randrange(10 ** 6):06d}", "AU": lambda: "99000" + f"{rng.randrange(10 ** 6):06d}"}[land]
    return next(n for n in iter(make, None) if countries.judge_number(n, land) == "right")


def iban(land: str, rest: str) -> str:
    n = next(f"{land}{c:02d}{rest}" for c in range(2, 99) if countries.good_iban(f"{land}{c:02d}{rest}"))
    return " ".join(n[i:i + 4] for i in range(0, len(n), 4))


def m(n, comma=False) -> str:
    t = f"{D(n):,.2f}"
    return t.translate(str.maketrans(",.", ".,")) if comma else t


def q2(n) -> Decimal:
    return D(n).quantize(D("0.01"), ROUND_HALF_UP)


def row(name, qty, price, unit="", code=""):
    return {"name": name, "qty": D(str(qty)), "price": D(str(price)), "unit": unit, "code": code, "amount": q2(D(str(qty)) * D(str(price)))}


VAT = {k: number("GB", k) for k in ("quillmere", "tindlewood", "northmere", "ferndale", "harbour", "hollowbrook")}


def gb(k: str) -> str:
    n = VAT[k]
    return f"GB {n[:3]} {n[3:7]} {n[7:]}"


CSS = """*{margin:0;padding:0;box-sizing:border-box}@page{size:A4;margin:0}body{color:#111}.p{width:210mm;height:296.5mm;padding:16mm 17mm;position:relative;page-break-after:always;overflow:hidden;font-size:10pt;line-height:1.4}
table{border-collapse:collapse}th,td{text-align:left;vertical-align:top;font-weight:400}.r{text-align:right!important}.w{width:100%}.f{display:flex;justify-content:space-between}b,.b{font-weight:700}h1{font-weight:700}
.g th,.g td{border:1px solid #555;padding:1.5mm 2mm}.g th{background:#e8ecf1}.u th{border-bottom:2px solid #222;padding:1.6mm 1.5mm;font-weight:700}.u td{border-bottom:1px solid #ccc;padding:1.7mm 1.5mm}.s td{padding:.9mm 1.5mm}.k{color:#5b6573}"""


def lines(x) -> str:
    return "<br>".join(x)


def body(font: str, inner: str, more: str = "") -> str:
    return f'<div class=p style="font-family:{font};{more}">{inner}</div>'


def table(rows: list, heads: list[str], cells, css="g", style="margin-top:9mm") -> str:
    """heads: a heading with > in front stands on the right."""
    side = ["r" if h.startswith(">") else "" for h in heads]
    top = "".join(f"<th class='{c}'>{h.lstrip('>')}</th>" for h, c in zip(heads, side))
    return f"<table class='{css} w' style='{style}'><tr>{top}</tr>" + "".join("<tr>" + "".join(f"<td class='{c}'>{v}</td>" for v, c in zip(cells(x), side)) + "</tr>" for x in rows) + "</table>"


def sums(pairs: list, width="78mm") -> str:
    return f"<table class=s style='margin:5mm 0 0 auto;width:{width}'>" + "".join(f"<tr{' style=border-top:2px_solid_#111'.replace('_', ' ').replace('=', '=\"', 1) + chr(34) if big else ''}><td{' class=b' if big else ''}>{a}</td><td class='r{' b' if big else ''}'>{b}</td></tr>" for a, b, big in pairs) + "</table>"


# ---------------------------------------------------------------- the papers
def quillmere(no, day, due, rows, bank) -> str:
    net = sum(x["amount"] for x in rows)
    vat = q2(net * D("0.2"))
    return body(SANS, f"""<div class=f><div><b style="font-size:17pt;color:#23497f">Quillmere Logistics Ltd</b><br>Unit 6, Larch Trading Estate<br>Dunmere ZZ99 4QL<br>01632 960118 &nbsp; accounts@quillmere.example</div><h1 style="font-size:23pt;color:#8a929d">INVOICE</h1></div>
<div class=f style="margin-top:11mm"><div><span class=k>Invoice to</span><br>{lines(HERE)}</div><table class=s><tr><td>Invoice number</td><td><b>{no}</b></td></tr><tr><td>Invoice date</td><td>{day}</td></tr><tr><td>Payment due</td><td>{due}</td></tr><tr><td>VAT registration</td><td>{gb('quillmere')}</td></tr></table></div>
{table(rows, ['Description', '>Qty', '>Rate £', '>Amount £'], lambda x: (x['name'], f"{x['qty']:g}", m(x['price']), m(x['amount'])))}
{sums([('Net total', m(net), 0), ('VAT at 20%', m(vat), 0), ('Total to pay', '£' + m(net + vat), 1)])}
<p style="margin-top:14mm"><b>Payment by bank transfer</b><br>Account name: Quillmere Logistics Ltd<br>Bank: {bank[0]}<br>Sort code: {bank[1]}<br>Account number: {bank[2]}</p><p class=k style="position:absolute;bottom:14mm;font-size:8pt">Quillmere Logistics Ltd. Registered in England and Wales, company number 99120411. Registered office as above.</p>""")


def tindlewood(no, day, terms, rows, po) -> str:
    net = sum(x["amount"] for x in rows)
    vat = q2(net * D("0.2"))
    return body(SERIF, f"""<div style="text-align:center"><b style="font-size:21pt">Tindlewood Stationers Ltd</b><br>27 High Street, Wexcliffe ZZ99 7TS &nbsp;·&nbsp; Telephone 01632 960227<br>VAT No. {gb('tindlewood')}</div><hr style="margin:5mm 0">
<div class=f><div>{lines(HERE)}</div><div class=r><b style="font-size:14pt">Invoice {no}</b><br>Date / Tax point: {day}<br>Your order: {po}</div></div>
{table(rows, ['Item', '>Quantity', 'Unit', '>Unit price', '>Net'], lambda x: (x['name'], f"{x['qty']:g}", x['unit'], m(x['price']), m(x['amount'])), 'u')}
{sums([('Goods total', m(net), 0), ('VAT @ 20.00%', m(vat), 0), ('Amount due', '£' + m(net + vat), 1)])}
<p style="margin-top:12mm">Terms: strictly {terms} days net. BACS payments to Harbour &amp; Vale Bank, sort code 00-31-62, account 20418837, Tindlewood Stationers Ltd.</p>""", "font-size:11pt")


def harbour(no, day, due, rows, wrong) -> str:
    """The tax on the standard-rated goods has two digits the wrong way round."""
    std, zero = (sum(x["amount"] for x in rows if x["code"] == c) for c in "SZ")
    return body(SOFT, f"""<div class=f><div><b style="font-size:20pt">HARBOUR FOODS WHOLESALE LTD</b><br>Quayside, Saltmarsh Quay ZZ99 3HF<br>Telesales 01632 960341 &nbsp; VAT Reg. {gb('harbour')}</div><b style="border:2px solid #111;padding:2mm 6mm;font-size:13pt;height:12mm">SALES INVOICE</b></div>
<div class=f style="margin-top:8mm"><div><b>Invoice address</b><br>{lines(HERE)}</div><table class=g><tr><th>Document no.</th><th>Date</th><th>Pay by</th></tr><tr><td>{no}</td><td>{day}</td><td>{due}</td></tr></table></div>
{table(rows, ['Description', 'Pack', '>Qty', '>Price', '>Value', 'VAT'], lambda x: (x['name'], x['unit'], f"{x['qty']:g}", m(x['price']), m(x['amount']), x['code']), 'u')}
<div class=f style="margin-top:9mm"><table class=g><tr><th>Code</th><th class=r>Rate</th><th class=r>Goods</th><th class=r>VAT</th></tr><tr><td>S</td><td class=r>20.00%</td><td class=r>{m(std)}</td><td class=r>{m(wrong)}</td></tr><tr><td>Z</td><td class=r>0.00%</td><td class=r>{m(zero)}</td><td class=r>0.00</td></tr></table>
<table class=g><tr><td>Goods total</td><td class=r>{m(std + zero)}</td></tr><tr><td>VAT total</td><td class=r>{m(wrong)}</td></tr><tr><td><b>Invoice total</b></td><td class=r><b>£{m(std + zero + wrong)}</b></td></tr></table></div>
<p style="margin-top:8mm">Moorland Building Society, sort code 00-55-18, account 71120046, Harbour Foods Wholesale Ltd</p>""", "font-size:11pt")


def ferndale(no, day, due, rows) -> str:
    net = sum(x["amount"] for x in rows)
    vat = q2(net * D("0.2"))
    return body("'DejaVu Sans'", f"""<div class=f><div><b style="font-size:17pt;color:#a63324">Ferndale Electrical</b><br><i>Commercial and industrial installations</i></div><div class=r style="font-size:8.5pt">9 Kiln Lane, Ashcombe ZZ99 2FE<br>Tel 01632 960455<br>office@ferndale.example</div></div><hr style="margin:4mm 0">
<div class=f><div><b>To:</b><br>{lines(HERE)}</div><div>Invoice no: <b>{no}</b><br>Date: {day}<br>VAT no: {gb('ferndale')}</div></div>
{table(rows, ['Work and materials', '>Qty / hrs', '>Each', '>Cost'], lambda x: (x['name'], f"{x['qty']:g}", '£' + m(x['price']), '£' + m(x['amount'])))}
{sums([('Total excluding VAT', '£' + m(net), 0), ('VAT @ 20%', '£' + m(vat), 0), ('Total including VAT', '£' + m(net + vat), 1)], '92mm')}
<p style="margin-top:9mm">Please pay by {due}. Payable to Ferndale Electrical, Fell &amp; Dale Bank, sort code 00-12-34, account number 41188203.</p>""", "font-size:9.5pt")


def pellbrook(rows) -> str:
    net = sum(x["amount"] for x in rows)
    return body(BOOK, f"""<b style="font-size:19pt">Pellbrook Design</b><br>Mara Pellbrook, 3 Orchard Close, Wexcliffe ZZ99 7PD<br>07700 900341 &nbsp; mara@pellbrook.example<p style="margin-top:12mm">{lines(HERE)}</p><p style="margin-top:8mm"><b style="font-size:13pt">Invoice 2026-19</b><br>1 December 2026</p>
{table(rows, ['What I did', '>Hours', '>Per hour', '>Amount'], lambda x: (x['name'], f"{x['qty']:g}", '£' + m(x['price']), '£' + m(x['amount'])), 'u')}{sums([('Total', '£' + m(net), 1)])}
<p style="margin-top:9mm">I am not registered for VAT.</p><p style="margin-top:4mm">Please pay within 30 days to Mara Pellbrook, sort code 00-44-07, account number 63310958. Thank you!</p>""", "font-size:11.5pt")


def order(rows) -> str:
    net = sum(x["amount"] for x in rows)
    return body(SANS, f"""<div class=f><div><b style="font-size:15pt">{ME}</b><br>{lines(HERE[1:])}<br>01632 960100</div><h1 style="font-size:19pt">PURCHASE ORDER</h1></div><div class=f style="margin-top:10mm"><div><b>Supplier</b><br>Northmere Packaging Ltd<br>14 Beacon Hill<br>Dunmere<br>ZZ99 4NP</div><table class=s><tr><td>Order number</td><td><b>BM-2026-118</b></td></tr><tr><td>Order date</td><td>12 November 2026</td></tr><tr><td>Deliver by</td><td>27 November 2026</td></tr><tr><td>Buyer</td><td>Tom Baker, Operations</td></tr></table></div>
{table(rows, ['Code', 'Description', '>Quantity', 'Unit', '>Unit price', '>Amount'], lambda x: (x['code'], x['name'], f"{x['qty']:g}", x['unit'], m(x['price']), m(x['amount'])))}
{sums([('Order total excluding VAT', '£' + m(net), 1)], '92mm')}<p style="margin-top:9mm">Please put our order number on the delivery note and on the invoice.</p>""")


def delivery(sender, place, no, day, po, rows, font=SANS) -> str:
    return body(font, f"""<div class=f><div><b style="font-size:16pt">{sender}</b><br>{place}</div><h1 style="font-size:20pt">DELIVERY NOTE</h1></div><div class=f style="margin-top:10mm"><div><b>Deliver to</b><br>{lines(HERE)}</div><table class=g><tr><td>Delivery note no.</td><td>{no}</td></tr><tr><td>Date</td><td>{day}</td></tr><tr><td>Your order no.</td><td>{po}</td></tr></table></div>
{table(rows, ['Code', 'Description', '>Ordered', '>Delivered', '>To follow'], lambda x: (x['code'], x['name'], f"{x['ordered']:g}", f"{x['qty']:g}", f"{x['ordered'] - x['qty']:g}"))}
<p style="margin-top:14mm">Received in good condition: &nbsp; <i>T. Baker</i></p><p style="margin-top:5mm;font-size:8.5pt">This is not an invoice. Please report missing goods within 3 days.</p>""")


def northmere(rows) -> str:
    net = sum(x["amount"] for x in rows)
    vat = q2(net * D("0.2"))
    return body(SOFT, f"""<div class=f><div><b style="font-size:18pt;color:#1c6b45">Northmere Packaging Ltd</b><br>14 Beacon Hill, Dunmere ZZ99 4NP<br>sales@northmere.example &nbsp; 01632 960502</div><div class=r><b style="font-size:18pt">TAX INVOICE</b></div></div>
<div class=f style="margin-top:9mm"><div><span class=k>BILL TO</span><br>{lines(HERE)}</div><table class=s><tr><td class=k>INVOICE NO.</td><td>NP-30418</td></tr><tr><td class=k>DATE</td><td>30 November 2026</td></tr><tr><td class=k>DUE DATE</td><td>30 December 2026</td></tr><tr><td class=k>PO NUMBER</td><td>BM-2026-118</td></tr><tr><td class=k>VAT NO.</td><td>{gb('northmere')}</td></tr></table></div>
{table(rows, ['Code', 'Description', '>Qty', '>Unit price', '>Amount'], lambda x: (x['code'], x['name'], f"{x['qty']:g}", m(x['price']), m(x['amount'])), 'u')}
{sums([('Subtotal', m(net), 0), ('VAT 20%', m(vat), 0), ('TOTAL GBP', m(net + vat), 1)])}<p style="margin-top:12mm">Northmere Packaging Ltd, Northmere Bank plc, sort code 00-72-15, account number 10044719</p>""", "font-size:11pt")


def credit(rows) -> str:
    net = sum(x["amount"] for x in rows)
    vat = q2(net * D("0.2"))
    return body(SERIF, f"""<div style="text-align:center"><b style="font-size:21pt">Tindlewood Stationers Ltd</b><br>27 High Street, Wexcliffe ZZ99 7TS &nbsp;·&nbsp; Telephone 01632 960227<br>VAT No. {gb('tindlewood')}</div><hr style="margin:5mm 0"><h1 style="font-size:20pt">CREDIT NOTE</h1>
<div class=f style="margin-top:5mm"><div><b>Credit to</b><br>{lines(HERE)}</div><div>Credit note no: CN-0417<br>Date: 3 December 2026<br>Original invoice: TS-20385<br>Reason: 4 boxes returned, damaged</div></div>
{table(rows, ['Item', '>Quantity', '>Unit price', '>Net'], lambda x: (x['name'], f"{x['qty']:g}", m(x['price']), m(x['amount'])))}{sums([('Net credit', m(net), 0), ('VAT @ 20%', m(vat), 0), ('Total credit', '£' + m(net + vat), 1)])}""", "font-size:12pt")


def lindenau(rows) -> str:
    net = sum(x["amount"] for x in rows)
    account = iban("DE", "000000009900417263")
    return body(SANS, f"""<div class=r><b style="font-size:16pt">Lindenau Kaffeetechnik GmbH</b></div><p class=k style="font-size:7.5pt;margin-top:12mm">Lindenau Kaffeetechnik GmbH · Werkstraße 12 · 00417 Lindenau</p><div class=f style="margin-top:2mm"><div>{lines(HERE)}<br>United Kingdom</div><table class=s><tr><td>Customer no.</td><td>70418</td></tr><tr><td>Your order</td><td>BM-2026-109</td></tr><tr><td>Date</td><td>24.11.2026</td></tr></table></div>
<p style="margin-top:12mm"><b style="font-size:13pt">Invoice no. RE-2026-4471</b></p>{table(rows, ['Pos.', 'Article', '>Quantity', '>Unit price EUR', '>Amount EUR'], lambda x: (x['code'], x['name'], f"{x['qty']:g}", m(x['price'], 1), m(x['amount'], 1)), 'u', 'margin-top:5mm')}
{sums([('Net amount', m(net, 1), 0), ('VAT 0 % (export delivery)', '0,00', 0), ('Invoice amount EUR', m(net, 1), 1)], '92mm')}<p style="margin-top:9mm">Payable without deduction until 24.12.2026.</p>
<div class="f k" style="position:absolute;bottom:14mm;left:17mm;right:17mm;font-size:8pt"><div>Lindenau Kaffeetechnik GmbH<br>Werkstraße 12, 00417 Lindenau, Germany<br>Phone +49 30 23125 417</div><div>VAT ID: DE{number('DE', 'lindenau')}<br>Managing director: J. Lindenau</div><div>Bankhaus Lindenau<br>IBAN {account}<br>BIC ZZZZDEZZXXX</div></div>""")


def cedar(rows) -> str:
    """The American order of month and day, and a sales tax on the goods but not on the freight."""
    goods = sum(x["amount"] for x in rows)
    freight, tax = D("185.00"), q2(goods * D("0.0825"))
    return body(SERIF, f"""<div class=f><div><b style="font-size:15pt">Cedar Hollow Restaurant Supply, Inc.</b><br>2210 County Road 9<br>Cedar Hollow, TX 00041<br>(512) 555-0142</div><div class=r><b style="font-size:21pt">Invoice</b><table class=g style="margin-top:2mm"><tr><th>Date</th><th>Invoice #</th></tr><tr><td>11/06/2026</td><td>118-2093</td></tr></table></div></div>
<div class=f style="margin-top:9mm"><table class=g style="width:80mm"><tr><th>Bill To</th></tr><tr><td>{lines(HERE)}<br>United Kingdom</td></tr></table><table class=g style="width:80mm"><tr><th>Ship To</th></tr><tr><td>{ME}<br>c/o Trade Fair Hall 2, Stand 14<br>Cedar Hollow, TX 00041</td></tr></table></div>
<table class="g w" style="margin-top:7mm"><tr><th>P.O. Number</th><th>Terms</th><th>Due Date</th></tr><tr><td>BM-2026-104</td><td>Net 30</td><td>12/06/2026</td></tr></table>
{table(rows, ['>Quantity', 'Description', '>Price Each', '>Amount'], lambda x: (f"{x['qty']:g}", x['name'], m(x['price']), m(x['amount'])), 'g', 'margin-top:4mm')}
{sums([('Subtotal', '$' + m(goods), 0), ('Sales Tax (8.25%)', '$' + m(tax), 0), ('Freight', '$' + m(freight), 0), ('Balance Due', '$' + m(goods + tax + freight), 1)])}<p style="margin-top:9mm">Remit to: Cedar Hollow Restaurant Supply, Inc., First Lantern Bank, routing number 990000084, account number 4417200938</p>""", "font-size:11pt")


def billabirra(rows) -> str:
    net = sum(x["amount"] for x in rows)
    n = number("AU", "billabirra")
    return body(SOFT, f"""<div style="border-bottom:3px solid #2f7d5b;padding-bottom:3mm" class=f><div><b style="font-size:19pt;color:#2f7d5b">Billabirra Bamboo Pty Ltd</b><br>Lot 9 Stringybark Road, Billabirra NSW 0099<br>ABN {n[:2]} {n[2:5]} {n[5:8]} {n[8:]}</div><b style="font-size:15pt">TAX INVOICE</b></div>
<div class=f style="margin-top:9mm"><div><b>Customer</b><br>{lines(HERE)}<br>United Kingdom</div><div>Invoice: BB-7702<br>Issued: 19 Nov 2026<br>Due: 19 Dec 2026<br>Order ref: BM-2026-111</div></div>
{table(rows, ['Product', '>Cartons', '>Price A$', '>Total A$'], lambda x: (x['name'], f"{x['qty']:g}", m(x['price']), m(x['amount'])), 'u')}
{sums([('Subtotal', m(net), 0), ('GST 0% (export)', '0.00', 0), ('Total AUD', 'A$' + m(net), 1)])}<p style="margin-top:12mm">Direct deposit: Billabirra Bamboo Pty Ltd, Southern Mutual Bank, BSB 000-417, account no. 7718 0432</p>""", "font-size:11.5pt")


def merrow(rows) -> str:
    """An online shop that says nowhere where it is: 04/12/2026 and $ can both mean two things."""
    net = sum(x["amount"] for x in rows)
    return body(SANS, f"""<b style="font-size:16pt">Merrow Spares</b><br>www.merrowspares.example<div class=f style="margin-top:14mm"><div>Sold to<br>{lines(HERE)}</div><div>Online order 88-204<br>Invoice no. 5512<br>Invoice date: 04/12/2026</div></div>
{table(rows, ['Item', '>Qty', '>Price', '>Total'], lambda x: (x['name'], f"{x['qty']:g}", '$' + m(x['price']), '$' + m(x['amount'])), 'u')}{sums([('Total', '$' + m(net), 1)])}<p style="margin-top:9mm">Paid by card. Thank you for shopping with us.</p>""")


def slip() -> str:
    rows = [("Soup of the day x 6", "23.70"), ("Toasted sandwich x 6", "35.70"), ("Pot of tea x 4", "10.40"), ("Meeting room, 2 hours", "40.00")]
    total = sum(D(b) for _, b in rows)
    vat = q2(total * 20 / 120)
    return f"""<div style="width:80mm;padding:7mm 5mm;font-family:{MONO};font-size:9.5pt;line-height:1.35;background:#fff;color:#111" id=slip><p style="text-align:center"><b style="font-size:14pt">Hollowbrook Café</b><br>2 Bridge Street<br>Ashcombe ZZ99 1HC<br>VAT No {VAT['hollowbrook'][:3]} {VAT['hollowbrook'][3:7]} {VAT['hollowbrook'][7:]}</p><p style="margin-top:3mm">08/12/2026 12:41 &nbsp; Till 1<br>Receipt no. 4182</p>
<table class=w style="margin-top:2mm;border-top:1px dashed #000">{''.join(f'<tr><td>{a}</td><td class=r>{b}</td></tr>' for a, b in rows)}</table><table class=w style="border-top:1px dashed #000;margin-top:1mm"><tr style="font-size:13pt"><td><b>TOTAL</b></td><td class=r><b>£{m(total)}</b></td></tr><tr><td>Includes VAT @ 20%</td><td class=r>{m(vat)}</td></tr><tr><td>DEBIT CARD</td><td class=r>{m(total)}</td></tr></table><p style="text-align:center;margin-top:3mm">Thank you, see you soon!</p></div>"""


def flake(raw: bytes, img: Image.Image, text: str, n: int) -> Image.Image:
    """A flake of toner is missing: the lower left of one digit, so that a 6 looks like a 5."""
    page = pdfium.PdfDocument(raw)[0]
    letters, scale = page.get_textpage(), img.width / page.get_width()
    at, _ = letters.search(text).get_next()
    x0, y0, x1, y1 = letters.get_charbox(at + n)
    w, h, top = (x1 - x0) * scale, (y1 - y0) * scale, (page.get_height() - y1) * scale
    ImageDraw.Draw(img).rectangle((x0 * scale - 1, top + .55 * h, x0 * scale + .32 * w, top + .72 * h), fill=(255, 255, 255))
    return img


def main() -> None:
    files = OUT / "files"
    files.mkdir(parents=True, exist_ok=True)
    for f in files.iterdir():
        f.unlink()
    note: dict[str, str] = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None)
        page = browser.new_page(device_scale_factor=1)

        def pdf(*bodies) -> bytes:
            page.set_content(f"<html lang=en-GB><style>{CSS}</style>{''.join(bodies)}</html>")
            return page.pdf(format="A4", print_background=True)

        def picture(inner: str) -> Image.Image:
            return pdfium.PdfDocument(pdf(inner))[0].render(scale=200 / 72).to_pil().convert("RGB")

        def keep(name: str, why: str, raw=None, img=None, quality: int = 82) -> None:
            if raw:
                (files / name).write_bytes(raw)
            else:
                img.save(files / name, **({"quality": quality} if name.endswith("jpg") else {}))
            note[name] = why

        bank = ("Fell & Dale Bank", "00-18-62", "20417735")
        first = quillmere("QL-26110", "30 November 2026", "30 December 2026", [row("Pallet delivery, Ashcombe to Wexcliffe", 14, "38.50"), row("Pallet delivery, Ashcombe to Dunmere", 9, "31.75"), row("Tail-lift surcharge", 4, "12.00")], bank)
        keep("Quillmere_2026-11.pdf", "a clean PDF from a mail: nothing to look at", pdf(first))
        keep("Quillmere_2026-12.pdf", "the bank account differs from the one of last month", pdf(quillmere("QL-26127", "18 December 2026", "17 January 2027", [row("Pallet delivery, Ashcombe to Wexcliffe", 11, "38.50"), row("Pallet delivery, Ashcombe to Dunmere", 6, "31.75")], ("Moorland Building Society", "00-93-41", "88150264"))))

        paper = [row("A4 copier paper 80 gsm, white", 40, "14.95", "box"), row("Lever arch files, black", 60, "1.89", "each"), row("Ballpoint pens, blue, box of 50", 12, "6.40", "box"), row("Address labels 63.5 x 38.1 mm", 10, "9.75", "pack")]
        img = paperlook.stamp(picture(tindlewood("TS-20385", "24 November 2026", 30, paper, "BM-2026-114")), (690, 95), ["RECEIVED", "27 NOV 2026"], 40, 3)
        keep("scan_001.jpg", "a scan with a stamp over the name of the supplier", img=paperlook.scan(img, 11, "normal"))

        food = [row("Ground coffee, dark roast 1 kg", 24, "9.85", "bag", "Z"), row("English breakfast tea bags x 1100", 6, "23.95", "box", "Z"), row("Sparkling water 24 x 500 ml", 10, "6.90", "tray", "S"), row("Chocolate biscuits 4 x 2 kg", 5, "21.40", "case", "S"), row("Sugar sticks x 1000", 4, "8.65", "box", "Z")]
        keep("scan_002.jpg", "the tax does not fit the rate: 35.20 was printed as 32.50", img=paperlook.scan(picture(harbour("HF-81127", "20/11/2026", "20/12/2026", food, D("32.50"))), 12, "normal"))

        work = [row("Replace distribution board, warehouse", 1, "1860.00"), row("Circuit breakers 3-pole 63 A", 4, "73.50"), row("Cable 16 mm², per metre", 35, "6.40"), row("Electrician, hours", 14, "48.00")]
        keep("IMG_0412.jpg", "a photo, taken sideways", img=paperlook.photo(picture(ferndale("FE-0588", "28 November 2026", "28 December 2026", work)), 21, "normal").rotate(90, expand=True), quality=80)

        keep("Pellbrook_Design_2026-19.pdf", "a designer who is not registered for VAT: no tax, and that is right", pdf(pellbrook([row("Autumn catalogue, layout and corrections", 17.5, "42.00"), row("Labels for the coffee range", 6, "42.00")])))

        cups = [("CUP-12", "Paper cups 12 oz, white, sleeve of 50", 120, "2.35"), ("LID-12", "Lids for 12 oz cups, sleeve of 100", 60, "3.10"), ("BOX-09", "Sugar cane food box 9 inch, pack of 50", 80, "7.45"), ("NAP-40", "Napkins 40 cm, 2-ply, pack of 100", 50, "1.98")]
        keep("Order_BM-2026-118.pdf", "our own order to Northmere", pdf(order([row(b, c, d, "pack", a) for a, b, c, d in cups])))
        sent = {"BOX-09": 64}          # 16 packs of the 80 are still to follow
        pile = [delivery("Tindlewood Stationers Ltd", "27 High Street, Wexcliffe ZZ99 7TS", "D-7741", "23/11/2026", "BM-2026-114", [{**x, "ordered": x["qty"], "code": f"T{n}04"} for n, x in enumerate(paper, 1)], SERIF),
                delivery("Northmere Packaging Ltd", "14 Beacon Hill, Dunmere ZZ99 4NP", "NP-D-9120", "26/11/2026", "BM-2026-118", [{"code": a, "name": b, "ordered": D(c), "qty": D(sent.get(a, c))} for a, b, c, d in cups]),
                delivery("Tindlewood Stationers Ltd", "27 High Street, Wexcliffe ZZ99 7TS", "D-7802", "02/12/2026", "BM-2026-121", [{"code": "T611", "name": "Whiteboard markers, assorted, pack of 10", "ordered": D(15), "qty": D(15)}, {"code": "T118", "name": "Desk calendars 2027", "ordered": D(40), "qty": D(40)}], SERIF)]
        scans = [paperlook.scan(picture(x), 41 + n, "light") for n, x in enumerate(pile)]
        scans[0].save(files / "Delivery_notes_scan.pdf", save_all=True, append_images=scans[1:], resolution=200, quality=72)
        note["Delivery_notes_scan.pdf"] = "three delivery notes in one file; the second one belongs to the order"
        billed = [row(b, c, "7.95" if a == "BOX-09" else d, "", a) for a, b, c, d in cups] + [row("Printing plate, one-off", 1, "45.00", "", "PLT")]
        keep("Northmere_NP-30418.pdf", "bills 80 boxes although 64 were delivered, at a higher price than ordered, and a line that nobody ordered", pdf(northmere(billed)))

        page.set_content(f"<html lang=en-GB><style>{CSS}</style>{slip()}</html>")
        page.locator("#slip").screenshot(path=str(files / "slip.png"))
        till = Image.open(files / "slip.png").convert("RGB")
        till = till.resize((till.width * 2, till.height * 2), Image.LANCZOS)
        (files / "slip.png").unlink()
        keep("IMG_0420.jpg", "a photo of a till receipt", img=paperlook.photo(till, 23, "light"), quality=85)

        # a flake of toner is missing in one digit of the tax: it is read wrong, and the sums tell what it was
        lamps = [row("LED panels 600 x 600, office", 13, "46.50"), row("Scissor lift, one day", 1, "165.00"), row("Disposal of old fittings", 13, "4.20")]
        raw = pdf(ferndale("FE-0594", "10 December 2026", "9 January 2027", lamps))
        img = flake(raw, picture(ferndale("FE-0594", "10 December 2026", "9 January 2027", lamps)), "£164.82", 2)
        keep("scan_003.jpg", "a flake of toner is missing in the tax", img=paperlook.scan(img, 13, "normal"))
        keep("scan_004.jpg", "the same invoice came once more on paper", img=paperlook.scan(picture(first), 14, "light"))
        keep("copy_1203.png", "a credit note as a poor black and white copy", img=paperlook.copy(picture(credit([row("A4 copier paper 80 gsm, white", 4, "14.95")])), 31).convert("1"))

        keep("Lindenau_RE-2026-4471.pdf", "Germany: euros, 1.234,56, an IBAN and a German VAT number", pdf(lindenau([row("Espresso machine LK-2, two groups", 1, "3480.00", "", "1"), row("Coffee grinder LK-G1", 2, "615.50", "", "2"), row("Water filter set", 6, "38.90", "", "3")])))
        keep("CedarHollow_118-2093.pdf", "United States: month before day, and sales tax on the goods but not on the freight", pdf(cedar([row("Folding display table, 6 ft", 6, "89.95"), row("Beverage dispenser, 3 gal", 4, "124.50"), row("Stand banner, printed", 2, "210.00")])))
        keep("Billabirra_BB-7702.pdf", "Australia: Australian dollars, ABN and BSB", pdf(billabirra([row("Bamboo cutlery sets, 500 per carton", 24, "61.40"), row("Bamboo stirrers 14 cm, 10,000 per carton", 12, "48.75")])))
        keep("Merrow_Spares_5512.pdf", "which day is 04/12/2026, and which dollar? Only a person can say", pdf(merrow([row("Gasket for coffee machine", 6, "4.75"), row("Temperature sensor", 2, "31.00")])))
        browser.close()
    (OUT / "samples.json").write_text(json.dumps({"company": ME, "today": "2026-12-21", "files": note}, ensure_ascii=False, indent=1) + "\n", "utf-8")
    print(sum(f.stat().st_size for f in files.iterdir()) // 1024, "KB", len(note), "files")


if __name__ == "__main__":
    main()
