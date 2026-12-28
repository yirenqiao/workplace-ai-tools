import gzip
import io
import json
import os
import random
import re
import sqlite3
import subprocess
import sys
import time
import tomllib
import zipfile
from datetime import date
from decimal import Decimal
from pathlib import Path

import openpyxl
import pypdfium2 as pdfium
import pytest
from fastapi.testclient import TestClient
from PIL import Image

import invoicelantern
from ai_core import i18n
from ai_core.errors import AIError
from invoicelantern import check, countries, export, fields, match, mcp_app, models, page, words
from invoicelantern.ai import ACCOUNTS, compare, letter
from invoicelantern.app import LOCALES, create_app
from invoicelantern.fields import bare
from invoicelantern.ocr import Char, Line
from invoicelantern.tray import SAMPLES, Tray, alike, read_value

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "scripts")]
import quality  # noqa: E402

LANGS = ("en", "ja", "zh")
TODAY = date(2026, 12, 21)
FILES = SAMPLES / "files"
NOVEMBER, DECEMBER, NORTHMERE, ORDER = "Quillmere_2026-11.pdf", "Quillmere_2026-12.pdf", "Northmere_NP-30418.pdf", "Order_BM-2026-118.pdf"
VAT, SWAPPED = "GB999123472", "GB999132472"          # nine digits that HMRC gives to nobody; two of them the wrong way round
IBAN = "DE88 0000 0000 9900 4172 63"


def say(key):
    return i18n.text("en", key, LOCALES)


def sheet(*lines, sure=1., source="text", size=20., others=None) -> page.Page:
    """A page out of (x, y, text): every letter is half as wide as it is high."""
    out = []
    for x, y, text in lines:
        chars = [Char(c, sure, (others or {}).get((text, n), []), (n + .5) / len(text)) for n, c in enumerate(text)]
        out.append(Line(text, sure, (x, y, x + len(text) * size / 2, y + size), chars))
    return page.Page(Image.new("1", (1654, 2339)), out, source)


def table(*rows, y=700, heads=("Description", "Qty", "Unit", "Unit price", "Amount"), at=(100, 700, 800, 950, 1200)):
    lines = [(x, y, h) for x, h in zip(at, heads)]
    for n, r in enumerate(rows, 1):
        lines += [(x, y + 40 * n, str(c)) for x, c in zip(at, r) if c not in ("", None)]
    return lines


def invoice(base="1,000.00", tax="200.00", total="1,200.00", rate="VAT 20%", extra=(), reg=f"VAT No. {VAT}", due="30 January 2027", rows=(("Part A", "10", "each", "100.00", "1,000.00"),), day="30 November 2026", sign="£", number="Invoice no. A-0042", sender="Testfield Supplies Ltd",
            address=("Unit 4, Mill Lane", "Dunmere ZZ99 4QL"), **kw) -> page.Page:
    lines = [(700, 60, "INVOICE"), (100, 160, "Bill to"), (100, 190, "Brackenmoor Trading Ltd"), (100, 220, "4 Foundry Lane"), (100, 250, "Ashcombe ZZ99 1AB"), (1000, 130, sender), *[(1000, 160 + 30 * n, a) for n, a in enumerate(address)], (1000, 280, number), (1000, 320, f"Invoice date: {day}"),
             (1000, 360, f"Due date: {due}"), *([(1000, 400, reg)] if reg else []), *table(*rows), (900, 1100, "Subtotal"), (1200, 1100, base), *([(900, 1140, rate), (1200, 1140, tax)] if tax else []), (900, 1200, "Total due"), (1200, 1200, f"{sign}{total}"), *extra]
    return sheet(*lines, **kw)


def judged(p, today=TODAY, again=None, home=""):
    return check.judge(fields.extract([p] if isinstance(p, page.Page) else p), again, today, home=home)


def codes(rec) -> list[str]:
    return [f["code"] for f in rec["findings"]]


def value(rec, key):
    return (rec["fields"].get(key) or {}).get("value")


# ---------------------------------------------------------------- tax numbers, bank numbers
@pytest.mark.parametrize("number", ["ATU10223006", "BE0776091951", "DE111111125", "DK88146328", "EE100207415", "FI09853608", "GB434031494", "HU21376414", "HU10597190", "IE8Z49289F", "IE3628739L", "IE3628739UA", "IT00000010215", "LT213179412", "LT290061371314", "LU10000356",
                                    "NL010000446B01", "NL123456789B13", "PL5260001246", "PT502757191", "SE556188840401", "SI15012557", "SK4030000007"])
def test_the_examples_of_the_published_rules_are_right_and_one_digit_more_is_wrong(number):
    """The examples stand in the document of the Austrian finance ministry in which the member states have published their rules (README)."""
    assert countries.judge_number(number, None) == "right"
    code, n = countries.split(number)
    at = next(i for i in range(6, -1, -1) if n[i].isdigit())
    other = n[:at] + str((int(n[at]) + 1) % 10) + n[at + 1:]
    assert countries.judge_number(other, code) == "wrong"


@pytest.mark.parametrize("number, country, state", [("51 824 753 556", "AU", "right"), ("51 824 753 557", "AU", "wrong"), ("49-091-850", "NZ", "right"), ("136-410-132", "NZ", "right"), ("9125568", "NZ", "wrong"), ("123456789 RT 0001", "CA", "form"), ("12345 RT 1", "CA", "wrong"), ("M2-1234567-K", "SG", "form"), ("29AAZCS9478E1Z7", "IN", "form"),
                                                     ("ESX1234567X", None, "form"), (VAT, None, "right"), (VAT[2:], "GB", "right"), (SWAPPED, None, "wrong"), ("GBGD123", None, "right"), ("GBGD623", "GB", "wrong"), ("999 999 999", None, "unknown"), ("12-3456789", "US", "unknown"), ("5551234567", "JP", "unknown")])
def test_a_number_is_only_called_wrong_where_its_country_has_published_a_rule(number, country, state):
    assert countries.judge_number(number, country) == state


def test_ibans_and_american_bank_numbers():
    assert countries.good_iban("GB82 WEST 1234 5698 7654 32") and countries.good_iban(IBAN) and not countries.good_iban(IBAN.replace("63", "36")) and not countries.good_iban("DE88")
    assert countries.good_routing("021000021") and not countries.good_routing("021000012") and not countries.good_routing("000000000")


@pytest.mark.parametrize("text, want", [("VAT Reg No GB 999 1234 72", VAT), ("VAT No. 999 1234 72", VAT[2:]), ("999123472", VAT[2:]), ("GB999123472", VAT), ("VAT registration number: 999-1234-72.", VAT[2:]), ("ABN 51 824 753 556", "51824753556"), ("IE VAT IE3628739UA", "IE3628739UA"), ("VAT ID: DE111111125", "DE111111125"),
                                        ("GST registration 123456789 RT0001", "123456789RT0001"), ("GSTIN 29AAZCS9478E1Z7", "29AAZCS9478E1Z7"), ("no number here", None)])
def test_tax_numbers_in_every_writing(text, want):
    assert read_value("reg_no", text) == want


# ---------------------------------------------------------------- amounts, days, currencies
@pytest.mark.parametrize("text, want", [("£1,234.56", 123456), ("GBP 1,234.56", 123456), ("1,234.56 USD", 123456), ("€1.234,56", 123456), ("€ 1 234,56", 123456), ("CHF 1'234.50", 123450), ("₹1,23,456.00", 12345600), ("-£12.00", -1200), ("£-12.00", -1200), ("(123.45)", -12345), ("12.00 CR", -1200), ("Total £7,780", 778000), ("$1,250", 125000), ("no amount", None)])
def test_amounts_in_every_writing(text, want):
    assert read_value("total", text) == want


@pytest.mark.parametrize("text, want", [("£0.0345", 3.45), ("142.9p", 142.9), ("28.417p per kWh", 28.417), ("1.234", 123.4)])
def test_a_price_may_have_parts_of_a_cent(text, want):
    assert read_value("price", text) == want


@pytest.mark.parametrize("text, want", [("No.0461", "0461"), ("INV-2026/118", "INV-2026/118"), ("Ref. TV/26/309", "TV/26/309"), ("SI 10422", "SI 10422"), ("No 10422", "10422"), ("nothing", None)])
def test_numbers_of_papers(text, want):
    assert read_value("number", text) == want


def test_what_is_no_money():
    def got(text):
        return [a.part.plain for a in words.amounts(words.pieces([sheet((0, 0, text))])[0]) if a.money]
    assert got("38.52 L @ 142.9p") == ["142.9p"] and got("30/11/2026 at 12:41") == [] and got("VAT @ 20.00% on £1,028.80") == ["£1,028.80"] and got("INV-2026.02") == [] and got("2 x £4.50") == ["£4.50"]


@pytest.mark.parametrize("text, order, want", [("1 December 2026", "", "2026-12-01"), ("1st Dec 26", "", "2026-12-01"), ("Dec 1, 2026", "", "2026-12-01"), ("01-Dec-2026", "", "2026-12-01"), ("2026-12-01", "", "2026-12-01"), ("25/12/2026", "", "2026-12-25"), ("12/25/2026", "", "2026-12-25"), ("25.12.26", "", "2026-12-25"), ("31/02/2026", "", None),
                                               ("03/04/2026", "dmy", "2026-04-03"), ("03/04/2026", "mdy", "2026-03-04"), ("03/04/2026", "", ["2026-04-03", "2026-03-04"]), ("04/04/2026", "", "2026-04-04")])
def test_days_in_every_writing(text, order, want):
    assert read_value("date", text, order) == want


def day_of(*lines, **kw):
    return judged(invoice(extra=lines, reg=None, sign="", **{"address": (), "day": "03/04/2026", "due": "17 June 2026", **kw}))["fields"]["date"]


def test_a_day_with_two_meanings_goes_to_a_person_unless_the_paper_decides():
    """03/04/2026: another date on the paper, "Net 30" or the country of the sender can tell. Otherwise nothing is guessed."""
    open_ = day_of()
    assert open_["value"] is None and not open_["ok"] and open_["why"] == ["day_or_month"] and [o["value"] for o in open_["others"]] == ["2026-04-03", "2026-03-04"]
    assert day_of((100, 1500, "Work done on 25/03/2026"))["value"] == "2026-04-03" and day_of((100, 1500, "Shipped 03/25/2026"))["value"] == "2026-03-04"
    assert day_of((100, 1500, "Terms: Net 30"), due="04/03/2026")["value"] == "2026-03-04"
    assert day_of(address=("12 Main Street", "Cedar Hollow, TX 00041"))["value"] == "2026-03-04"
    assert day_of(address=("Unit 4, Mill Lane", "Dunmere ZZ99 4QL"))["value"] == "2026-04-03"
    assert day_of(address=("12 Main Street", "Toronto, Canada"))["value"] is None          # both orders are in use there


@pytest.mark.parametrize("sign, address, want", [("£", (), "GBP"), ("€", (), "EUR"), ("US$", (), "USD"), ("A$", (), "AUD"), ("$", ("1 Main St", "Cedar Hollow, TX 00041"), "USD"), ("$", ("Lot 9 Mill Road", "Billabirra NSW 0099"), "AUD"), ("$", (), None), ("", ("Unit 4, Mill Lane", "Dunmere ZZ99 4QL"), "GBP")])
def test_the_currency(sign, address, want):
    r = judged(invoice(sign=sign, address=address, reg=None))["fields"]["currency"]
    assert r["value"] == want and (want is not None or r["why"] == ["which_dollar"] and "AUD" in [o["value"] for o in r["others"]])


def test_commas_before_the_cents():
    r = judged(invoice(base="1.000,00", tax="190,00", total="1.190,00", rate="VAT 19 %", sign="€ ", reg="VAT ID DE111111125", rows=(("Part A", "2,5", "m", "400,00", "1.000,00"),), address=("Werkstraße 12", "00417 Lindenau, Germany")))
    assert (value(r, "total"), value(r, "country"), value(r, "currency"), r["taxes"][0]["rate"]) == (119000, "DE", "EUR", 19) and r["items"][0]["cells"]["qty"]["value"] == 2.5 and r["items_ok"] and r["total_ok"] and not r["findings"]


# ---------------------------------------------------------------- the rules on whole papers
def test_a_clean_invoice_needs_nobody():
    r = judged(invoice())
    assert (r["type"]["value"], value(r, "issuer"), value(r, "reg_no"), value(r, "number"), value(r, "date"), value(r, "due"), value(r, "total"), value(r, "country"), value(r, "currency")) == ("invoice", "Testfield Supplies Ltd", VAT, "A-0042", "2026-11-30", "2027-01-30", 120000, "GB", "GBP")
    assert value(r, "recipient") == "Brackenmoor Trading Ltd" and r["items_ok"] and r["total_ok"] and not r["findings"]
    assert all(c["ok"] for c in r["fields"].values()) and all(t["ok"] for t in r["taxes"]) and all(i["ok"] for i in r["items"])


@pytest.mark.parametrize("tax, total, fine", [("200.10", "1,200.63", True), ("200.11", "1,200.64", True), ("200.09", "1,200.62", False), ("200.12", "1,200.65", False)])
def test_the_tax_may_be_rounded_up_or_down(tax, total, fine):
    """20% of 1,000.53 is 200.106."""
    r = judged(invoice(base="1,000.53", tax=tax, total=total, rows=(("Part A", "1", "each", "1,000.53", "1,000.53"),)))
    assert ("tax_wrong" in codes(r)) is not fine and r["taxes"][0]["ok"] is fine


def test_tax_that_was_rounded_line_by_line_is_right():
    r = judged(invoice(base="0.72", tax="0.15", total="0.87", rows=[(f"Part {x}", "1", "each", "0.24", "0.24") for x in "ABC"]))          # 4.8p each, rounded to 5p three times; 14.4p at once
    assert codes(r) == [] and r["taxes"][0]["ok"]


@pytest.mark.parametrize("rate, tax, total", [("Sales Tax (8.875%)", "88.75", "1,088.75"), ("HST 13%", "130.00", "1,130.00"), ("VAT @ 23%", "230.00", "1,230.00"), ("GST", "100.00", "1,100.00")])
def test_any_rate_and_any_name_of_a_tax(rate, tax, total):
    r = judged(invoice(rate=rate, tax=tax, total=total, reg=None, address=()))
    assert r["total_ok"] and r["taxes"][0]["name"] == fields.tax_name(rate) and "tax_wrong" not in codes(r) and (r["taxes"][0]["rate"] is None) == ("%" not in rate)


def test_two_taxes_on_the_same_goods():
    r = judged(invoice(tax=None, total="1,149.75", sign="C$", reg="GST No. 123456789 RT0001", address=(), extra=((900, 1130, "GST 5%"), (1200, 1130, "50.00"), (900, 1160, "QST 9.975%"), (1200, 1160, "99.75"))))
    assert sorted((t["name"], t["rate"], t["base"]["value"]) for t in r["taxes"]) == [("GST", 5, 100000), ("QST", 9.975, 100000)] and r["total_ok"] and r["findings"] == []


def test_a_wrong_total_and_a_wrong_line_are_found():
    assert "total_wrong" in codes(judged(invoice(total="1,300.00")))
    assert "total_wrong" in codes(judged(invoice(tax=None, total="1,010.00", reg=None)))          # without any tax as well
    r = judged(invoice(rows=(("Part A", "10", "each", "100.00", "1,000.00"), ("Part B", "1", "each", "5.00", "5.00"))))
    assert "items_wrong" in codes(r) and not r["items_ok"]
    assert "line_wrong" in codes(judged(invoice(rows=(("Part A", "9", "each", "100.00", "1,000.00"),))))


def test_discount_carriage_and_a_deposit_are_part_of_the_sum():
    r = judged(invoice(total="1,170.00", extra=((900, 1170, "Less deposit paid"), (1200, 1170, "-30.00"))))
    assert r["total_ok"] and codes(r) == [] and r["adjust"]["paid"]["value"] == -3000


def test_missing_wrong_and_late():
    assert "reg_missing" in codes(judged(invoice(reg=None))) and "reg_missing" not in codes(judged(invoice(reg=None, address=("1 Main St", "Cedar Hollow, TX 00041"), sign="$", rate="Sales tax 20%")))
    r = judged(invoice(reg=f"VAT No. {SWAPPED}"))
    assert codes(r) == ["reg_wrong"] and not r["fields"]["reg_no"]["ok"]
    assert "due_before" in codes(judged(invoice(due="31 October 2026")))
    assert [f["params"]["fields"] for f in judged(invoice(number="Thank you"))["findings"] if f["code"] == "missing"] == [["number"]]
    assert "iban_wrong" in codes(judged(invoice(extra=((100, 1500, f"IBAN {IBAN.replace('63', '36')}"),)))) and "iban_wrong" not in codes(judged(invoice(extra=((100, 1500, f"IBAN {IBAN}"),))))


def test_a_country_without_a_rule_is_checked_by_the_sums_and_the_screen_says_so():
    r = judged(invoice(reg="Tax No. 5551234567", sign="", extra=((100, 1500, "All amounts in JPY"),), address=("2-1 Minato", "Yokohama, Japan")))
    assert (value(r, "country"), value(r, "currency"), r["fields"]["reg_no"]["proof"], r["total_ok"]) == ("JP", "JPY", ["no_rule"], True) and r["fields"]["reg_no"]["ok"] and codes(r) == []


def test_the_own_country_adds_what_hmrc_asks_for():
    """VAT Notice 700, 16.3.1. Only for a firm that has said that it is in the United Kingdom, and only for papers from there."""
    p = invoice(rows=(), base="Thank you")
    assert "missing" not in codes(judged(p)) and [f["params"]["fields"] for f in judged(p, home="GB")["findings"] if f["code"] == "missing"] == [["items", "net"]]


def test_a_pro_forma_invoice_is_not_paid_like_an_invoice():
    p = invoice()
    p.lines[0] = sheet((700, 60, "PRO FORMA INVOICE")).lines[0]
    assert codes(judged(p)) == ["not_an_invoice"]


# ---------------------------------------------------------------- misread digits
def test_a_digit_is_repaired_only_when_the_sums_leave_one_way():
    def scan(others, total="1,200.00"):
        return judged(invoice(tax="290.00", total=total, source="ocr", sure=.99, others={("290.00", 1): others}))
    t = scan([("0", .3)])["taxes"][0]
    assert t["tax"]["value"] == 20000 and t["tax"]["read"] == 29000 and t["why"] == ["fixed"] and not t["ok"]          # a proposal: a person looks at it
    t = scan([("3", .3)])["taxes"][0]          # the second reading does not fit either: nothing is made up
    assert t["tax"]["value"] == 29000 and not t["ok"] and "read" not in t["tax"]


@pytest.mark.parametrize("text, good, place, digit, key", [(f"VAT No. {VAT}", VAT, 15, "7", "reg_no"), (f"IBAN {IBAN}", IBAN.replace(" ", ""), 20, "8", "iban")])
def test_a_misread_number_with_check_digits_is_only_proposed(text, good, place, digit, key):
    wrong = text[:place] + digit + text[place + 1:]
    assert wrong != text
    p = invoice(source="ocr", sure=.99, extra=((100, 1500, wrong),) if key == "iban" else (), reg=wrong if key == "reg_no" else None, others={(wrong, place): [(text[place], .2)]})
    r = judged(p)
    c = r["fields"][key] if key == "reg_no" else r["bank"][key]
    assert c["value"] == good and not c["ok"] and c["why"] == ["fixed"] and c["read"] != good


def test_every_line_gets_its_rate_only_if_there_is_one_way():
    def two(rows):
        lines = [(700, 60, "INVOICE"), (1000, 130, "Testfield Supplies Ltd"), (1000, 160, "Dunmere ZZ99 4QL"), (1000, 320, "Invoice date: 30 November 2026"), *table(*rows), (100, 1100, "20%"), (300, 1100, "20.00"), (500, 1100, "4.00"), (100, 1140, "0%"), (300, 1140, "10.80"), (500, 1140, "0.00"),
                 (900, 1100, "Net total"), (1200, 1100, "30.80"), (900, 1140, "VAT total"), (1200, 1140, "4.00"), (900, 1200, "Total"), (1200, 1200, "£34.80")]
        return [i["cells"].get("rate", {}).get("value") for i in judged(sheet(*lines))["items"]]
    assert two((("Tea", "1", "box", "10.80", "10.80"), ("Envelopes", "2", "box", "10.00", "20.00"))) == [0, 20]
    assert two((("Tea", "1", "box", "10.80", "10.80"), ("Milk", "1", "box", "10.80", "10.80"), ("Pens", "1", "box", "9.20", "9.20"))) == [None] * 3          # tea or milk? Both would do


# ---------------------------------------------------------------- tables
def test_names_that_begin_far_left_of_a_centred_heading():
    rows = (("Heavy duty storage boxes, blue, with lid", "4", "each", "100.00", "400.00"), ("Lid", "6", "each", "100.00", "600.00"))
    lines = [(120 if x == 420 and y > 700 else x, y, t) for x, y, t in table(*rows, at=(420, 700, 800, 950, 1200))]
    p = invoice(rows=())
    p.lines = [x for x in p.lines if x.box[1] != 700] + sheet(*lines).lines
    assert [i["cells"]["name"]["value"] for i in judged(p)["items"]] == [r[0] for r in rows]


def test_an_old_invoice_pad_has_columns_for_pounds_and_pence():
    p = sheet((700, 60, "INVOICE"), (100, 100, "D. Ockley"), (100, 130, "Plumbing & Heating"), (100, 160, "Tel. 07700 900318"), (100, 300, "Date 9 November 2026"), (100, 400, "Qty"), (300, 400, "Description"), (1000, 400, "£"), (1060, 400, "p"), (100, 440, "1"), (300, 440, "Call out"), (990, 440, "65"), (1050, 440, "00"), (100, 480, "2"), (300, 480, "Valves"), (990, 480, "19"), (1050, 480, "50"),
              (700, 600, "Total to pay"), (990, 600, "84"), (1050, 600, "50"))
    r = judged(p)
    assert value(r, "total") == 8450 and [i["cells"]["amount"]["value"] for i in r["items"]] == [6500, 1950] and value(r, "issuer") == "D. Ockley Plumbing & Heating" and r["items_ok"]


def test_a_price_per_hundred_and_a_discount():
    lines = table(("Coach bolt M10", "150", "100", "38.75", "30.00", "40.69"), ("Wood screw", "2000", "1000", "11.84", "25.00", "17.76"), heads=("Description", "Qty", "Per", "Price", "Disc %", "Net"), at=(100, 700, 800, 950, 1080, 1200))
    p = invoice(rows=(), base="58.45", tax="11.69", total="70.14")
    p.lines = [x for x in p.lines if x.box[1] != 700] + sheet(*lines).lines
    r = judged(p)
    assert codes(r) == [] and r["items_ok"]
    p.lines = [sheet((950, 740, "39.75")).lines[0] if x.text == "38.75" else x for x in p.lines]
    assert "line_wrong" in codes(judged(p))


def test_amounts_without_a_heading():
    lines = table(("Erect scaffold", "1", "640.00", "640.00"), ("Inspection", "2", "45.00", "135.00"), heads=("Work done", "No.", "Each"), at=(100, 700, 950, 1200))
    p = invoice(rows=(), base="775.00", tax="155.00", total="930.00")
    p.lines = [x for x in p.lines if x.box[1] != 700] + sheet(*lines).lines
    assert [f["params"]["n"] for f in judged(p)["findings"] if f["code"] == "line_wrong"] == [2]          # 2 x 45.00 is not 135.00


def test_tax_on_a_part_of_the_goods_only():
    r = judged(invoice(rows=(("Carriage charges", "1", "", "1,462.00", "1,462.00"), ("Fuel surcharge", "1", "", "124.27", "124.27")), base="1,586.27", tax="292.40", total="1,878.67"))
    assert [f["code"] for f in r["findings"]][:1] in (["tax_partly"], ["tax_wrong"])


def test_a_line_that_is_free_of_tax_may_follow_below_the_tax():
    """A solicitor's bill: fees, the VAT on them, and an insurance premium without VAT."""
    p = sheet((700, 60, "INVOICE"), (100, 100, "Coldbeck Yarrow Solicitors LLP"), (100, 130, "Minster Yard, Oakenfold ZZ99 6AA"), (100, 300, "Invoice no. 26/1187"), (100, 330, "25 September 2026"), (100, 500, "Our professional charges"), (1000, 500, "£1,150.00"), (100, 540, "Bank transfer fee"), (1000, 540, "£30.00"), (100, 580, "VAT on £1,180.00 at 20%"), (1000, 580, "£236.00"),
              (100, 620, "Indemnity insurance premium"), (1000, 620, "£85.00"), (100, 650, "(exempt from VAT)"), (700, 700, "Total"), (1000, 700, "£1,501.00"))
    r = judged(p)
    assert value(r, "total") == 150100 and not {"total_wrong", "items_wrong", "tax_wrong", "tax_partly"} & set(codes(r)) and [i["cells"]["amount"]["value"] for i in r["items"]] == [115000, 3000, 8500]


def test_one_sign_for_two_letters_in_a_pdf():
    """Calibri has one sign for tt and ti. Word writes it into the PDF, and both letters come with the same box."""
    t = [("a", 0, 0, 10, 20), ("t", 10, 0, 16, 20)]
    assert [c[0] for c in page._apart([*t, ("O", 20, 0, 35, 20), ("t", 40, 0, 51, 20), ("t", 40, 0, 51, 20), ("i", 60, 0, 70, 20), ("t", 60, 0, 70, 20)])] == list("atOttit")
    assert [c[0] for c in page._apart([*t, ("t", 40, 0, 46, 20), ("t", 40, 0, 46, 20)])] == list("att")          # printed twice in one place to look bold


def test_papers_with_wrong_and_missing_letters_stop_nothing():
    """A quarter of the lines of the test papers is taken out, and letters are replaced by others: nothing certain is expected, only an answer."""
    rng = random.Random(7)
    data = json.loads(gzip.decompress((HERE / "papers" / "b.json.gz").read_bytes()))["papers"]
    for _ in range(60):
        pages = [quality.unpack(p) for p in data[rng.choice(sorted(data))]]
        for p in pages:
            p.lines = [x for x in p.lines if rng.random() > .25]
            for x in p.lines:
                if x.chars and rng.random() < .2:
                    x.chars[rng.randrange(len(x.chars))].text = rng.choice("0123456789.,-£$ %AZ/:")
                    x.text = "".join(c.text for c in x.chars)
        json.dumps(judged(pages))


def test_a_line_without_a_name_is_shown():
    r = judged(invoice(rows=(("", "10", "each", "100.00", "1,000.00"),)))
    assert r["items"][0]["why"] == ["no_name"] and not r["items"][0]["ok"]


@pytest.mark.parametrize("kept, least, wrong", [("a", 317, 1), ("b", 302, 2)])
def test_the_test_papers_stay_as_good_as_they_were(kept, least, wrong):
    """Letters as the reader saw them on papers that were made without knowledge of the rules (README: how it was measured)."""
    data = json.loads(gzip.decompress((HERE / "papers" / f"{kept}.json.gz").read_bytes()))
    rows, missed = [], []
    for name, want in data["labels"].items():
        r, result, _ = quality.from_letters(name, data["papers"][name], want, date(2026, 12, 31))
        rows += r
        if want.get("problems") and not codes(result):
            missed.append(name)
    head = [x for x in rows if not x["field"].startswith(("item", "bank"))]
    assert sum(x["right"] for x in head) >= least and sum(x["state"] == "ok" and not x["right"] for x in head) <= wrong and not missed
    assert all(x["right"] for x in rows if x["field"] in [f"bank.{k}" for k in quality.ACCOUNT])
    assert sum(x["state"] == "ok" and not x["right"] for x in rows if x["field"] == "item") <= 4


def kept(name, tmp_path, monkeypatch):
    monkeypatch.setattr(Tray, "load_samples", lambda self: None)
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    data = json.loads(gzip.decompress((HERE / "papers" / f"{name}.json.gz").read_bytes()))
    return None, data, data["labels"], False


def test_every_changed_account_of_the_test_pairs_is_stopped(tmp_path, monkeypatch):
    """README, "Changed bank account": 20 pairs that were opened once."""
    for n, x in quality.accounts(*kept("accounts", tmp_path, monkeypatch)).items():
        assert (x["says"], x["stopped"]) == (("changed", True) if x["changed"] else ("same", False)), n


def test_the_groups_stay_as_good_as_they_were(tmp_path, monkeypatch):
    """The 15 groups were opened once (README, first column), then the comparison was repaired with them."""
    out = quality.orders(*kept("orders", tmp_path, monkeypatch)).values()
    assert sum(x["found"] for x in out) == 18 and sum(x["wrong"] for x in out) == 0 and [x["fits"] for x in out] == [not x["want"] for x in out]


def test_the_new_groups_stay_as_good_as_they_were(tmp_path, monkeypatch):
    """README, second column: 20 groups that were opened once after the repairs. The page never says "they fit" when something does not."""
    out = quality.orders(*kept("orders2", tmp_path, monkeypatch)).values()
    assert sum(x["found"] for x in out) >= 18 and sum(x["wrong"] for x in out) <= 5 and not any(x["fits"] for x in out if x["want"])


def test_the_third_set_stays_as_good_as_it_was():
    """README, set C: opened once, and nothing was repaired afterwards."""
    data = json.loads(gzip.decompress((HERE / "papers" / "c.json.gz").read_bytes()))
    rows = [x for name, want in data["labels"].items() for x in quality.from_letters(name, data["papers"][name], want, date(2026, 12, 31), data["looks"].get(name))[0]]
    head = [x for x in rows if not x["field"].startswith(("item", "bank"))]
    assert sum(x["right"] for x in head) >= 287 and sum(x["state"] == "ok" and not x["right"] for x in head) <= 12


# ---------------------------------------------------------------- order, delivery note and invoice
def paper(*items):
    return {"items": [{"cells": {k: {"value": v} for k, v in zip(("code", "name", "qty", "price", "amount"), (c, n, q, p, None if q is None or p is None else q * p))}} for c, n, q, p in items]}


CUPS, LIDS = ("CUP-12", "Paper cups 12 oz", 120, 235), ("LID-12", "Lids for 12 oz cups", 60, 310)


def found(invoice, order=None, *notes):
    return [(f["code"], f["params"]["name"]) for f in match.compare(paper(*invoice), paper(*order) if order else None, [paper(*n) for n in notes])["findings"]]


def test_what_was_ordered_delivered_and_billed_fits():
    assert found([CUPS, LIDS], [CUPS, LIDS], [CUPS, LIDS]) == [] and found([CUPS], None, [CUPS]) == [] and found([CUPS], [CUPS]) == []
    assert found([CUPS], [CUPS], [(*CUPS[:2], 70, None)], [(*CUPS[:2], 50, None)]) == []          # two deliveries are added up
    cheaper = (*CUPS[:3], 200)
    assert found([cheaper], [CUPS], [CUPS]) == []          # nobody complains about that


@pytest.mark.parametrize("billed, ordered, delivered, want", [((120, 235), (120, 235), 100, ["match_delivered"]), ((130, 235), (120, 235), 130, ["match_ordered"]), ((120, 249), (120, 235), 120, ["match_price"]), ((130, 249), (120, 235), 100, ["match_delivered", "match_ordered", "match_price"])])
def test_too_much_and_too_expensive(billed, ordered, delivered, want):
    assert [c for c, _ in found([(*CUPS[:2], *billed)], [(*CUPS[:2], *ordered)], [(*CUPS[:2], delivered, None)])] == want


def test_missing_and_extra_lines():
    assert found([CUPS, LIDS], [CUPS], [CUPS, LIDS]) == [("match_extra", LIDS[1])] == found([CUPS, LIDS], [CUPS], [CUPS])          # nobody has ordered it, whether it came or not
    assert found([CUPS, LIDS], [CUPS, LIDS], [CUPS]) == [("match_delivered", LIDS[1])]          # billed, but it did not come
    assert found([CUPS, ("", "Carriage", 1, 900)], [CUPS], [CUPS]) == [("match_extra", "Carriage")]          # nobody delivers a carriage, but it was not agreed either
    out = match.compare(paper(CUPS), paper(CUPS, LIDS), [paper(CUPS, LIDS)])
    assert out["findings"] == [] and [(r["name"], r["ordered"], r["delivered"], r["billed"]) for r in out["rows"]] == [(CUPS[1], 120, 120, 120), (LIDS[1], 60, 60, None)]          # not billed yet: shown, no warning


def test_lines_are_matched_by_code_and_then_by_words():
    assert found([("CUP-12", "White paper cup", 120, 235)], [CUPS]) == [] and found([("", "12oz Paper Cups", 120, 235)], [CUPS]) == []
    assert match.alike("Paper cups 12 oz", "Paper cups 8 oz") < match.ALIKE and match.alike("Gloves, medium", "Gloves, large") < match.ALIKE and match.alike("A4 paper 80 g/m2", "A4 paper 80 gsm, white") >= match.ALIKE
    twice = [("", "Gloves, medium", 10, 500), ("", "Gloves, large", 20, 500)]
    assert found(twice[::-1], twice, twice) == []


def test_the_same_goods_under_another_name():
    a, b = ("", "Copier paper A4 white 80 gsm, box", 40, 1495), ("", "Paper A4 80g/m2 5 reams", 40, 1495)
    assert found([a], [b], [(*b[:3], None)]) == []
    assert found([("", "Ballpoint pens, blue", 40, 1495)], [b], [b]) == [("match_extra", "Ballpoint pens, blue")]          # other goods for the same money are no match


def goods(title, number, who, to, rows, *more, prices=True):
    heads, at = (("Description", "Qty", "Unit price", "Amount"), (100, 700, 950, 1200)) if prices else (("Description", "Quantity"), (100, 700))
    lines = [(700, 60, title), (100, 100, who), (100, 130, "Unit 4, Mill Lane"), (100, 160, "Dunmere ZZ99 4QL"), (100, 190, "Tel. 01632 960118"), (100, 300, "Supplier:" if "ORDER" in title else "Deliver to:" if "DELIVERY" in title else "Bill to"), (100, 330, to), (100, 360, "4 Foundry Lane"), (100, 390, "Ashcombe ZZ99 1AB"), (900, 300, number), (900, 340, "Date: 20 November 2026"), *more]
    return sheet(*lines, *table(*[(n, f"{q}", f"{p / 100:.2f}", f"{q * p / 100:,.2f}")[:len(at)] for n, q, p in rows], heads=heads, at=at), (950, 1400, "Total"), (1200, 1400, f"£{sum(q * p for _, q, p in rows) / 100:,.2f}")) if prices else sheet(*lines, *table(*[(n, f"{q}") for n, q, _ in rows], heads=heads, at=at))


def test_order_and_invoice_without_a_common_number_are_put_together_by_the_goods(tray):
    us, them = "Brackenmoor Trading Ltd", "Testfield Supplies Ltd"
    rows = [("Paper cups 12 oz", 120, 235), ("Lids for 12 oz cups", 60, 310), ("Napkins 40 cm", 50, 198)]
    order, note, bill_ = keep(tray, goods("PURCHASE ORDER", "Order no. BM-118", us, them, rows), goods("DELIVERY NOTE", "Delivery note no. 88120", them, us, [*rows[:2], (rows[2][0], 40, 0)], prices=False), goods("INVOICE", "Invoice no. A-0042", them, us, rows))
    for x in (order, note, bill_):
        tray._set(x, state="read")
    rec = tray.record(tray.row(bill_))
    assert (rec["match"]["order"], rec["match"]["notes"], rec["match"]["by_goods"]) == (order, [note], True) and [f["code"] for f in rec["findings"] if f["code"].startswith("match")] == ["match_delivered"]
    other, = keep(tray, goods("INVOICE", "Invoice no. A-0043", them, us, [("Gloves, large", 10, 500)], (900, 380, "PO number: BM-999")))
    m = tray.record(tray.row(other))["match"]
    assert (m["rows"], m["order"], m["notes"], m["po"], m["state"]) == ([], None, [], "BM-999", None)          # the screen says that nothing was found, and which papers of this supplier are there
    assert m["near"] == [{"id": order, "name": "BM-118"}] and m["left"] == [{"id": note, "name": "88120"}]


def full(*items, text=(), **more):
    """A paper for the comparison: (name, qty, price) or (name, qty, price, unit), and what else is printed on it."""
    out = {"items": [{"cells": {k: {"value": v} for k, v in (("name", n), ("qty", q), ("price", p), ("amount", None if q is None or p is None else round(q * p)), ("unit", u[0] if u else None)) if v is not None}} for n, q, p, *u in items]}
    return out | {"pieces": [{"page": 0, "box": [0, 2000 + 40 * n, 900, 2020 + 40 * n], "text": t} for n, t in enumerate(text)], **more}


def side(invoice, order, *notes):
    out = match.compare(invoice, order, list(notes))
    return [(f["code"][6:], f["params"]["name"]) for f in out["findings"] if "name" in f["params"]], out["state"], out["rows"]


def test_a_delivery_in_several_parts_is_added_up():
    lamp, cable = "LED downlight 6 W IP65", "T&E 6242Y 2.5 mm² grey, 100 m drum"
    bill_, order = full((lamp, 60, 780), (cable, 6, 5890)), full((lamp, 60, 780), (cable, 6, 5890))
    parts = full((f"{lamp} - carton 1 to 3", 36, None), (f"{lamp} - carton 4 and 5", 24, None), (f"{cable} - batch 2608", 4, None), (f"{cable} (batch 2611)", 2, None))
    said, state, rows = side(bill_, order, parts)
    assert said == [] and state["open"] == 0 and [(r["delivered"], r["parts"]) for r in rows] == [(60, 2), (6, 2)]
    assert side(bill_, order, full((lamp, 36, None), (cable, 6, None)), full((lamp, 20, None)))[0] == [("delivered", lamp)]          # 56 of 60
    sizes = full(("Polo shirt navy, M", 5, 900), ("Polo shirt navy, L", 5, 900))
    assert len(side(sizes, sizes, sizes)[2]) == 2          # two sizes are two articles


@pytest.mark.parametrize("a, b", [("Exam glove nitrile, medium (200)", "Nitrile gloves powder free M, box of 200"), ("TRV angled 15 mm, white", "Thermostatic radiator valves 15mm angled"), ("Sack refuse HD blk (200)", "Black refuse sacks heavy duty, 200"), ("Twin & earth cable 2.5mm grey 100m", "T&E 6242Y 2.5 mm² grey, 100 m drum"), ("Paint masonry wht 10L", "Masonry paint, white, 10 litres")])
def test_the_words_of_the_supplier_and_of_the_customer(a, b):
    other = ("Safety boots size 9", 4, 4650)
    said, state, rows = side(full((a, 12, 790), other), full(other, (b, 20, 790)), full((a, 12, None), other))
    assert said == [] and state["open"] == 0 and rows[0]["ordered"] == 20


def test_probably_the_same_is_said_and_other_goods_are_not_taken_for_it():
    said, state, rows = side(full(("Rigger glove, cowhide", 60, 235)), full(("Rigger gloves, pairs, leather", 48, 235)))
    assert said == [("ordered", "Rigger glove, cowhide")] and rows[0]["order_name"] == "Rigger gloves, pairs, leather" and state["maybe"] == 1
    for a, b in (("Polo shirt navy, L", "Polo shirt navy, M"), ("Refuse sacks black", "Refuse sacks clear"), ("Hex bolt M10 x 50", "Hex bolt M10 x 80"), ("Fuel surcharge", "Refuse sacks clear")):
        assert side(full((a, 5, 900)), full((b, 7, 400)))[0] == [("extra", a)]
    unclear = side(full(("1G 2W plate switch wht", 5, 210)), full(("Light switches white, single", 4, 200)))
    assert unclear[0] == [] and unclear[1]["open"] == 1 and unclear[2][0]["open"] == ["order_unclear"]          # neither "the same" nor "not ordered"


@pytest.mark.parametrize("sentence, billed, want, open_", [("Carriage £9.95 as quoted by telephone, please add it to the invoice.", 995, [], []), ("Delivery charge of £9.95 agreed.", 1250, [("price", "Carriage")], []), ("Plus carriage at cost.", 995, [], ["agreed_amount"]),
                                                             ("Prices include delivery.", 995, [("extra", "Carriage")], []), ("Free delivery as agreed.", 995, [("extra", "Carriage")], []), ("Please deliver before 10 am.", 995, [("extra", "Carriage")], []), ("Deliver to: 4 Foundry Lane", 995, [("extra", "Carriage")], [])])
def test_carriage_that_stands_in_a_sentence_on_the_order(sentence, billed, want, open_):
    goods_ = ("Paper cups 12 oz", 120, 235)
    said, _, rows = side(full(goods_, ("Carriage", 1, billed)), full(goods_, text=[sentence]), full(goods_))
    assert said == want and rows[1]["open"] == open_
    below = full(goods_, adjust={"carriage": {"value": billed}})          # below the table, among the sums
    assert side(below, full(goods_, text=[sentence]), full(goods_))[0] == want


def test_other_units_are_converted_only_when_they_are_printed():
    assert side(full(("Hex bolt M10 zinc", 500, 7.9, "pcs")), full(("Hex bolts M10 zinc, box of 100", 5, 790, "box")))[0] == []
    assert side(full(("Hex bolt M10 zinc", 600, 7.9, "pcs")), full(("Hex bolts M10 zinc, box of 100", 5, 790, "box")))[0] == [("ordered", "Hex bolt M10 zinc")]
    towels = ("Towel C-fold blue 2 ply", 2, 4850)
    assert side(full(towels), full(towels), full(("Towel C-fold blue 2 ply", 1, None)))[0] == [("delivered", towels[0])]          # 2 ply is no pack of two
    assert side(full(("Tape 10 m", 1, 1000)), full(("Tape 10 m", 1, 100)))[0] == [("price", "Tape 10 m")]


@pytest.mark.parametrize("bill_, order, note, why", [(("A box", None, 500), ("A box", 5, 500), ("A box", 5, None), ["billed_qty"]), (("A box", 5, 500), ("A box", None, 500), ("A box", 5, None), ["order_qty"]), (("A box", 5, 500), ("A box", 5, 500), ("A box", None, None), ["note_qty"]),
                                                     ((None, 5, 500), ("A box", 5, 500), ("A box", 5, None), ["name"]), (("A box", 5, 500), (None, 5, 500), ("A box", 5, None), ["order_lines"]), (("A box", 5, 500), ("A box", 5, 500), (None, 5, None), ["note_lines"])])
def test_what_was_not_read_is_never_called_fine(bill_, order, note, why):
    other = ("Safety boots size 9", 4, 4650)
    out = match.compare(full(bill_, other), full(order, other), [full(note, other)])
    assert out["rows"][0]["open"] == why and out["state"]["open"] == 1 and out["state"]["lines"] == 2 and [f["code"] for f in out["findings"]] == ["match_open"] and out["findings"][0]["params"] == {"n": 1, "of": 2}


def test_a_line_that_was_not_read_as_one_is_not_called_missing():
    a, b = ("Safety boots size 9", 4, 4650), ("Hi-vis vest, yellow, L", 20, 420)
    assert side(full(a, b), full(a, b), full(a))[0] == [("delivered", b[0])]
    said, state, rows = side(full(a, b), full(a, b), full(a, text=["Hi-vis vest, yellow, L 20 ea"]))
    assert said == [] and rows[1]["open"] == ["note_lines"] and state["open"] == 1
    lost = match.compare(full(a, items_ok=False), full(a, b), [full(a, b)])          # the sum of the invoice says that a line is missing
    assert lost["state"]["sum"] is False and [f["code"] for f in lost["findings"]] == ["match_sum"]


def test_numbers_that_contradict_each_other_prove_nothing():
    odd = full(("A box", 5, 500))
    odd["items"][0]["cells"]["amount"]["value"] = 3100          # 5 x 5.00 is not 31.00: one of the three was misread
    said, state, rows = side(odd, full(("A box", 5, 500)))
    assert said == [] and rows[0]["open"] == ["billed_price"] and state["open"] == 1
    odd["items"][0]["cells"]["amount"]["value"] = 2125          # 15% discount
    assert side(odd, full(("A box", 5, 425)))[0] == [] and side(odd, full(("A box", 5, 400)))[0] == [("price", "A box")]


@pytest.mark.parametrize("on_note", [(900, 380, "Your order no. BM-118"), (100, 480, "Goods supplied to your purchase order BM-118 of 3 November 2026"), (900, 380, "Your ref. 118"), (900, 380, "PO Number: BM-II8"), ()])
def test_the_number_of_the_order_in_other_places_and_writings(tray, on_note):
    us, them, rows = "Brackenmoor Trading Ltd", "Testfield Supplies Ltd", [("Paper cups 12 oz", 120, 235), ("Lids for 12 oz cups", 60, 310)]
    order, note, bill_ = keep(tray, goods("PURCHASE ORDER", "Order no. BM-118", us, them, rows), goods("DELIVERY NOTE", "Delivery note no. 88120", them, us, [(n, q - 1, 0) for n, q, _ in rows], *([on_note] if on_note else []), prices=False), goods("INVOICE", "Invoice no. A-0042", them, us, rows, (900, 380, "PO number: BM-118")))
    m = tray.record(tray.row(bill_))["match"]
    assert (m["order"], m["notes"], m["state"]["wrong"]) == (order, [note], 2)


def test_the_same_number_at_another_supplier_and_a_note_that_was_scanned_twice(tray):
    us, them, rows = "Brackenmoor Trading Ltd", "Testfield Supplies Ltd", [("Paper cups 12 oz", 120, 235), ("Lids for 12 oz cups", 60, 310)]
    note = goods("DELIVERY NOTE", "Delivery note no. 88120", them, us, [("Paper cups 12 oz", 60, 0), ("Lids for 12 oz cups", 60, 0)], (900, 380, "Your order no. BM-118"), prices=False)
    first, second, other, bill_ = keep(tray, note, note, goods("PURCHASE ORDER", "Order no. BM-118", us, "Farley Paper Limited", [("Desk lamp", 2, 1999)]), goods("INVOICE", "Invoice no. A-0042", them, us, rows, (900, 380, "PO number: BM-118")))
    rec = tray.record(tray.row(bill_))
    assert rec["match"]["notes"] == [first] and [f["params"].get("delivered") for f in rec["findings"] if f["code"] == "match_delivered"] == [60]          # not 120
    assert rec["match"]["order"] is None and rec["match"]["other"] == [{"id": other, "name": "BM-118"}]


@pytest.mark.parametrize("heads", [("Goods", "Number", "Our price", "Value"), ("Plants", "How many", "£", "Total £"), ("Article", "Pieces", "Net price per 100", "Amount"), ("Equipment", "Count", "At", "Net")])
def test_headings_that_nobody_has_listed(heads):
    per = 100 if "100" in heads[2] else 1
    p = fields.extract([sheet((700, 60, "PURCHASE ORDER"), *table(*[(n, f"{q}", f"{a * per / 100:.2f}", f"{q * a / 100:,.2f}") for n, q, a in (("Copier paper", 200, 40), ("Oak board 27 mm", 500, 95), ("Fine sea salt", 300, 12))], heads=heads))])
    assert [(i.get("name"), i.get("qty"), i.get("price")) for i in p.items] == [("Copier paper", 200, 40), ("Oak board 27 mm", 500, 95), ("Fine sea salt", 300, 12)]


def test_what_came_counts_and_not_what_was_ordered():
    p = fields.extract([sheet((700, 60, "PACKING SLIP"), (100, 400, "Customer P.O."), (500, 400, "Ship via"), (900, 400, "Cartons"), (100, 430, "SCC-2207"), (500, 430, "Road"), (900, 430, "44"), *table(("25", "25", "0", "Crown cap 26 mm"), ("12", "8", "4", "Shrink film 18 in"), heads=("Ordered", "Shipped", "Back order", "Item")))])
    assert [(i.get("name"), i.get("qty")) for i in p.items] == [("Crown cap 26 mm", 25), ("Shrink film 18 in", 8)] and p.fields["po"].value == "SCC-2207"


def test_an_order_in_a_letter():
    p = fields.extract([sheet((700, 60, "PURCHASE ORDER"), (100, 500, "Please supply:"), (100, 540, "12 x Exam gloves nitrile, medium at £7.90"), (100, 580, "4 boxes face masks @ £2.95 each"), (100, 700, "Delivery by 12 November please."))])
    assert [(i.get("qty"), i.get("name"), i.get("price")) for i in p.items] == [(12, "Exam gloves nitrile, medium", 790), (4, "face masks", 295)]


@pytest.mark.parametrize("a, b, want", [("PO-4471", "4471", True), ("PO 4471", "po4471", True), ("4471", "14471", False), ("BM-2026-118", "BM-2026-119", False), ("", "", False), ("7", "7", False)])
def test_order_numbers_in_other_writings(a, b, want):
    assert match.same_number(a, b) is want


# ---------------------------------------------------------------- files
class NoReader:
    """Stands in for the reading models: the papers of these tests are PDFs that carry their own letters."""
    def __getattr__(self, name):
        raise AssertionError("the pictures of this test need no reading")


@pytest.fixture
def tray(home, monkeypatch):
    monkeypatch.setattr(Tray, "load_samples", lambda self: self.meta("samples", "1"))
    return Tray(reader=NoReader)


def put(tray, *names) -> list[int]:
    out = []
    for name in names:
        out.append(tray.add(name, (FILES / name).read_bytes()))
        tray.read(out[-1])
    return out


def keep(tray, *pages) -> list[int]:
    """Papers as they are after the letters were read."""
    out = []
    for p in pages:
        out.append(tray.add("p.pdf", b"%PDF-"))
        tray._keep(out[-1], [p], None)
    return out


def finish(tray, pid):
    tray.change(pid, {}, [x["key"] for x in tray.looks(tray.record(tray.row(pid)))])
    tray.finish(pid)


def pile(*names) -> bytes:
    new = pdfium.PdfDocument.new()
    for n in names:
        new.import_pages(pdfium.PdfDocument(FILES / n))
    out = io.BytesIO()
    new.save(out)
    return out.getvalue()


def blank(pages=1, size=(595, 842)) -> bytes:
    doc = pdfium.PdfDocument.new()
    for _ in range(pages):
        doc.new_page(*size)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def state(tray, pid):
    r = tray.row(pid)
    return r["state"], json.loads(r["error"])["code"] if r["error"] else None


def shown(tray, pid) -> list[str]:
    return codes(tray.record(tray.row(pid)))


@pytest.mark.parametrize("name, raw, code", [("a.pdf", b"%PDF-1.7 broken", "doc_broken"), ("a.jpg", b"\xff\xd8\xff not a picture", "doc_broken"), ("a.png", b"GIF89a", "doc_broken"), ("long.pdf", blank(61), "doc_too_long")])
def test_strange_files_say_what_is_wrong_and_the_next_one_is_read(tray, name, raw, code):
    bad = tray.add(name, raw)
    tray.read(bad)
    assert state(tray, bad) == ("error", code)
    assert state(tray, put(tray, NOVEMBER)[0]) == ("read", None)


@pytest.mark.parametrize("name, raw, code", [("a.exe", b"MZ", "doc_type"), ("a.pdf", b"", "doc_empty"), ("noending", b"x", "doc_type")])
def test_files_that_are_not_taken_at_all(tray, name, raw, code):
    with pytest.raises(AIError) as e:
        tray.add(name, raw)
    assert e.value.code == code and not tray.all()


def test_a_huge_picture_and_a_huge_page_do_not_fill_the_memory(tray):
    out = io.BytesIO()
    Image.new("1", (20000, 20000)).save(out, "PNG")
    assert len(out.getvalue()) < 200_000
    bomb = tray.add("bomb.png", out.getvalue())
    tray.read(bomb)
    assert state(tray, bomb) == ("error", "doc_too_big")
    doc = pdfium.PdfDocument(blank(1, (14400, 14400)))
    w, h = doc[0].get_size()
    assert min(page.DPI / 72, (page.MAX_PIXELS / 4 / (w * h)) ** .5) ** 2 * w * h <= page.MAX_PIXELS / 4 + 1


def test_the_name_of_a_file_cannot_leave_the_folder(tray):
    pid = tray.add("..\\..\\evil/../invoice é.pdf", (FILES / NOVEMBER).read_bytes())
    assert tray.row(pid)["name"] == "invoice é.pdf" and tray.source(pid).resolve().is_relative_to(tray.folder.resolve())


def test_a_pile_in_one_file_becomes_single_papers(tray):
    pid = tray.add("pile.pdf", pile(NOVEMBER, DECEMBER))
    tray.read(pid)
    papers = tray.all()
    assert [p["total"] for p in papers] == [104730, 73680] and all(p["part"] for p in papers) and all(tray.picture(p["id"], 0).exists() for p in papers)
    tray._set(papers[1]["id"], state="waiting")
    tray.read(papers[1]["id"])          # read again: still the same part of the pile
    assert [p["total"] for p in tray.all()] == [104730, 73680]
    with zipfile.ZipFile(io.BytesIO(export.store(tray, tray._rows(), say))) as z:
        index = openpyxl.load_workbook(io.BytesIO(z.read("Index.xlsx"))).active
        assert index["I3"].value == "page 2 of the file"


def test_the_same_paper_twice(tray):
    a, b, c = put(tray, NOVEMBER, "Pellbrook_Design_2026-19.pdf", NOVEMBER)
    assert [shown(tray, x) for x in (a, b, c)] == [["twice"], [], ["twice"]]
    tray.delete(c)
    assert shown(tray, a) == []


def test_a_paper_for_somebody_else(tray):
    pid, = put(tray, NOVEMBER)
    tray.meta("own", "Another Company Ltd")
    assert shown(tray, pid) == ["other_company"]
    tray.meta("own", "BRACKENMOOR TRADING LIMITED")
    assert shown(tray, pid) == []


def test_papers_of_the_version_before_are_kept_and_read_again(home):
    """The version for Japan kept whole yen. Its files stay, what was read from them does not."""
    folder = home / "old"
    (folder / "files" / "7").mkdir(parents=True)
    (folder / "files" / "7" / "source.pdf").write_bytes((FILES / NOVEMBER).read_bytes())
    db = sqlite3.connect(folder / "invoicelantern.db")
    db.executescript("CREATE TABLE papers (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, file TEXT, sha TEXT, pages TEXT DEFAULT '', added TEXT, sample INTEGER DEFAULT 0, state TEXT, result TEXT, total INTEGER); CREATE TABLE vendors (vkey TEXT PRIMARY KEY); CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);"
                     "INSERT INTO papers (id,name,file,sha,added,state,result,total) VALUES (7,'n.pdf','source.pdf','x','2026-01-01T00:00:00','read','{\"old\":1}',175945); INSERT INTO meta VALUES ('own','Mine'); INSERT INTO meta VALUES ('samples','1');")
    db.commit()
    db.close()
    t = Tray(folder, reader=NoReader)
    r = t.row(7)
    assert (r["state"], r["result"], r["total"], t.own()) == ("waiting", "", None, ["Mine"])
    t.read(7)
    assert t.row(7)["total"] == 104730
    assert Tray(folder, reader=NoReader).row(7)["state"] == "read"          # only once


# ---------------------------------------------------------------- the bank account of a supplier
def bill(no, day, account=("00-18-62", "20417735"), reg=f"VAT No. {VAT}", sender="Testfield Supplies Ltd", extra=()):
    return invoice(number=f"Invoice no. {no}", day=day, due="28 February 2027", reg=reg, sender=sender, extra=((100, 1500, f"Sort code: {account[0]}"), (100, 1540, f"Account number: {account[1]}"), *extra) if account else extra)


OTHER = ("00-93-41", "88150264")


def test_a_changed_account_is_reported_and_has_to_be_confirmed(tray):
    a, b = keep(tray, bill("A-1", "30 November 2026"), bill("A-2", "18 December 2026", OTHER))
    assert shown(tray, a) == [] and shown(tray, b) == ["bank_changed"]
    p = tray.record(tray.row(b))["findings"][0]["params"]
    assert (p["paper"], p["date"], p["old"], p["new"]) == (a, "2026-11-30", "7735", "0264")
    with pytest.raises(AIError) as e:
        finish(tray, b)
    assert e.value.code == "bank_open" and not tray.row(b)["done"]
    tray.change(b, {"bank_ok": {"value": "called 01632 960118, spoke to J. Larch"}}, [])
    rec = tray.record(tray.row(b))
    assert codes(rec) == ["bank_confirmed"] and "J. Larch" in rec["findings"][0]["params"]["said"]
    finish(tray, b)
    c, d = keep(tray, bill("A-3", "20 December 2026", OTHER), bill("A-4", "21 December 2026", ("00-11-11", "12345678")))
    assert shown(tray, c) == [] and shown(tray, d) == ["bank_changed"]          # the confirmed one is known now, a third one is not


def test_a_forged_invoice_cannot_talk_its_way_around_the_check(tray):
    good, = keep(tray, bill("A-1", "30 November 2026"))
    finish(tray, good)
    forged = keep(tray, bill("A-2", "18 December 2026", OTHER), bill("A-3", "19 December 2026", OTHER), bill("A-4", "1 November 2026", OTHER), bill("A-5", "18 December 2026", OTHER, reg=None), bill("A-6", "18 December 2026", OTHER, sender="TESTFIELD SUPPLIES LIMITED", reg=None))
    assert all("bank_changed" in shown(tray, x) for x in forged)          # two that confirm each other, one with an old date, one without the tax number, one in another writing
    tray.delete(good)
    assert all("bank_changed" in shown(tray, x) for x in forged)          # the account of a finished paper stays known


def test_two_forged_invoices_before_the_first_one_was_finished(tray):
    a, b, c = keep(tray, bill("A-1", "30 November 2026"), bill("A-2", "1 December 2026", OTHER), bill("A-3", "2 December 2026", OTHER))
    assert [shown(tray, x) for x in (a, b, c)] == [[], ["bank_changed"], ["bank_changed"]]


def test_the_same_account_in_another_writing_is_no_change(tray):
    iban = next(f"GB{c:02d}ZZZZ00186220417735" for c in range(2, 99) if countries.good_iban(f"GB{c:02d}ZZZZ00186220417735"))
    a, b, c = keep(tray, bill("A-1", "30 November 2026"), bill("A-2", "1 December 2026", None, extra=((100, 1500, f"IBAN {iban[:4]} {iban[4:8]} {iban[8:12]} {iban[12:16]} {iban[16:20]} {iban[20:]}"),)), bill("A-3", "2 December 2026", None, extra=((100, 1540, "Fell & Dale Bank, account number: 0020417735"),)))
    assert [shown(tray, x) for x in (a, b, c)] == [[], [], ["bank_unread"]]          # without the sort code it is only half an account: at another bank the same number is another one
    d, = keep(tray, bill("A-4", "3 December 2026", OTHER, extra=((100, 1600, f"IBAN {iban}"),)))
    assert "bank_changed" in shown(tray, d)          # the old IBAN beside a new account number


def seen(tray, pid):
    return tray.record(tray.row(pid)).get("account")


def test_the_screen_always_says_what_the_comparison_found(tray):
    """Nobody may take silence for a yes: the first account, the same one, another one and one that could not be read are four different answers."""
    a, = keep(tray, bill("A-1", "30 November 2026"))
    assert seen(tray, a) == "first"
    b, c, d = keep(tray, bill("A-2", "1 December 2026"), bill("A-3", "2 December 2026", OTHER), bill("A-4", "3 December 2026", None))
    assert [seen(tray, x) for x in (a, b, c, d)] == ["first", "same", "changed", "unread"] and shown(tray, d) == ["bank_unread"]
    assert tray.record(tray.row(b))["account_date"] == "2026-11-30"
    finish(tray, a)
    assert [seen(tray, x) for x in (b, c, d)] == ["same", "changed", "unread"]


@pytest.mark.parametrize("lines", [["We have moved: our old account 20417735, sort code 00-18-62, is closed.", "Sort code: 00-93-41", "Account number: 88150264"],
                                   ["Sort code: 00-18-62", "Account number: 20417735 (closed)", "From now on please pay to sort code 00-93-41, account number 88150264"]])
def test_a_paper_that_names_the_old_and_the_new_account(tray, lines):
    """Whichever of them is read first, the new one has to be confirmed."""
    a, b = keep(tray, bill("A-1", "30 November 2026"), bill("A-2", "18 December 2026", None, extra=tuple((100, 1500 + 40 * n, x) for n, x in enumerate(lines))))
    assert shown(tray, a) == [] and shown(tray, b) == ["bank_changed"] and tray.record(tray.row(b))["findings"][0]["params"]["new"] == "0264"


def test_the_same_number_at_another_bank_is_another_account(tray):
    a, b = keep(tray, bill("A-1", "30 November 2026"), bill("A-2", "18 December 2026", ("00-93-41", "20417735")))
    f, = tray.record(tray.row(b))["findings"]
    assert f["code"] == "bank_changed" and (f["params"]["old"], f["params"]["new"]) == ("001862", "009341")


@pytest.mark.parametrize("name", ["Testfleld Supplies Ltd", "Testfield Supplies", "TESTFIELD SUPPLIES (UK) LIMITED"])
def test_a_name_that_was_read_a_little_differently_is_no_new_supplier(tray, name):
    a, b = keep(tray, bill("A-1", "30 November 2026"), bill("A-2", "18 December 2026", OTHER, reg=None, sender=name))
    assert "bank_changed" in shown(tray, b)
    c, = keep(tray, bill("C-1", "18 December 2026", ("00-11-11", "12345678"), reg="VAT No. GB434031494", sender="Testfield Supplies Ltd".replace("field", "wold")))
    assert seen(tray, c) == "first"          # another firm with a tax number of its own


def test_a_confirmation_belongs_to_one_account(tray):
    a, b = keep(tray, bill("A-1", "30 November 2026"), bill("A-2", "18 December 2026", OTHER))
    tray.change(b, {"bank_ok": {"value": "J. Larch"}}, [])
    assert shown(tray, b) == ["bank_confirmed"]
    tray.change(b, {"bank.number": {"value": "11112222"}}, [])
    assert shown(tray, b) == ["bank_changed"]


def test_an_older_paper_that_comes_later_confirms_the_known_account(tray):
    """The invoice of November comes once more on paper after the forged one of December: only the forged one is reported."""
    a, b, c = keep(tray, bill("A-1", "30 November 2026"), bill("A-2", "18 December 2026", OTHER), bill("A-1", "30 November 2026"))
    assert [shown(tray, x) for x in (a, b, c)] == [["twice"], ["bank_changed"], ["twice"]]
    d, = keep(tray, bill("A-0", "1 November 2026", ("00-11-11", "12345678")))          # another account under the oldest date: nobody can say yet which one is right
    assert all("bank_changed" in shown(tray, x) for x in (a, c, d))


@pytest.mark.parametrize("lines, want", [(["Sort code 00-18-62, account no. 20417735"], "001862|20417735"), (["A/C 20417735", "S/C 00-18-62"], "001862|20417735"), (["Routing number 021000021", "Account # 4417200938"], "021000021|4417200938"), (["BSB 062-000", "Acc 12345678"], "062000|12345678"), (["Bank account 12-0123-0012345-00"], "|1201230012345"),
                                         (["Transit 00417, institution 004, account 1234567"], "|1234567"), (["HDFC Bank A/C No. 50100234567891"], "|50100234567891"), (["Remit to First Lantern Bank, routing number 021000021, account", "number 4417200938"], "021000021|4417200938"), ([f"IBAN: {IBAN}"], IBAN.replace(" ", "")), (["Your account no. 88120417"], "")])
def test_bank_accounts_of_many_countries(tray, lines, want):
    """What is not read cannot be compared."""
    pid, = keep(tray, bill("A-1", "30 November 2026", None, extra=tuple((100, 1500 + 30 * n, x) for n, x in enumerate(lines))))
    assert tray.row(pid)["bank"] == want


def test_half_an_account_has_to_be_completed(tray):
    """Otherwise a number that could not be read would switch the comparison off."""
    a, b = keep(tray, bill("A-1", "30 November 2026"), bill("A-2", "1 December 2026", None, extra=((100, 1500, "Sort code: 00-93-41"),)))
    finish(tray, a)
    look, = tray.looks(tray.record(tray.row(b)))
    assert look["key"] == "bank.number" and look["value"] is None and shown(tray, b) == ["bank_unread"]
    with pytest.raises(AIError):
        tray.finish(b)
    tray.change(b, {"bank.number": {"value": "8815 0264"}}, [])
    assert shown(tray, b) == ["bank_changed"]


def test_a_paper_without_the_tax_number_does_not_make_it_unknown(tray):
    a, b = keep(tray, bill("A-1", "30 November 2026"), bill("A-2", "1 December 2026", None, reg=None))
    finish(tray, a)
    finish(tray, b)
    v, = tray.vendors()
    assert v["reg_no"] == VAT[2:] and len(v["banks"]) == 1 and v["papers"] == 1
    c, = keep(tray, bill("A-3", "2 December 2026", OTHER))
    assert "bank_changed" in shown(tray, c)


def test_two_suppliers_have_two_accounts(tray):
    a, b = keep(tray, bill("A-1", "30 November 2026"), bill("B-1", "1 December 2026", OTHER, reg=None, sender="Farley Paper Ltd"))
    assert "bank_changed" not in shown(tray, a) + shown(tray, b)


# ---------------------------------------------------------------- corrections, and what is learned from them
def test_corrections_are_counted_again_and_the_first_reading_is_kept(tray):
    pid, = put(tray, NOVEMBER)
    first = tray.row(pid)["result"]
    tray.change(pid, {"tax.0": {"value": {"name": "VAT", "rate": 20, "base": "87,275", "tax": "16,000"}}}, [])
    assert {"tax_wrong", "total_wrong"} <= set(shown(tray, pid))
    tray.change(pid, {"tax.0": {"value": {"name": "VAT", "rate": 20, "base": 87275, "tax": 17455}}}, [])
    assert shown(tray, pid) == [] and tray.row(pid)["result"] == first
    tray.change(pid, {"item.0": {"value": None}}, [])
    rec = tray.record(tray.row(pid))
    assert len(rec["items"]) == 2 and "items_wrong" in codes(rec) and not rec["items_ok"]
    tray.change(pid, {"item.9": {"value": {"name": "One more delivery", "qty": 14, "price": 3850, "amount": 53900, "rate": 20}}}, [])
    rec = tray.record(tray.row(pid))
    assert rec["items_ok"] and [i["cells"]["name"]["value"] for i in rec["items"]][-1] == "One more delivery"


def test_a_tax_that_was_confirmed_keeps_its_name_and_rate(tray):
    pid, = keep(tray, invoice(tax="290.00", source="ocr", sure=.99, others={("290.00", 1): [("0", .3)]}))
    assert [x["key"] for x in tray.looks(tray.record(tray.row(pid)))] == ["tax.0"]
    tray.change(pid, {}, ["tax.0"])
    rec = tray.record(tray.row(pid))
    t, = rec["taxes"]
    assert (t["name"], t["rate"], t["base"]["value"], t["tax"]["value"], t["ok"]) == ("VAT", 20, 100000, 20000, True) and codes(rec) == []


@pytest.mark.parametrize("key, v", [("total", "a lot"), ("total", 12.5), ("date", "2026-02-30"), ("type", "love letter"), ("nothing", 1), ("tax.9", {"base": "x", "tax": 1}), ("tax.0", {"name": "VAT", "rate": 120}), ("total", 1e15), ("item.0", {"name": "x", "amount": "abc"}), ("currency", "XXX"), ("country", "Atlantis")])
def test_nonsense_is_refused(tray, key, v):
    pid, = put(tray, NOVEMBER)
    with pytest.raises(AIError) as e:
        tray.change(pid, {key: {"value": v}}, [])
    assert e.value.code == "bad_input" and tray.row(pid)["edits"] == "{}"


def test_a_number_that_a_person_typed_wrong_is_still_checked(tray):
    pid, = put(tray, NOVEMBER)
    tray.change(pid, {"reg_no": {"value": SWAPPED}}, [])
    assert "reg_wrong" in shown(tray, pid)


def test_an_unclear_day_cannot_be_waved_through(tray):
    pid, = put(tray, "Merrow_Spares_5512.pdf")
    looks = {x["key"]: x for x in tray.looks(tray.record(tray.row(pid)))}
    assert looks["date"]["options"] == ["2026-12-04", "2026-04-12"] and "USD" in looks["currency"]["options"]
    tray.change(pid, {}, ["date", "currency"])
    with pytest.raises(AIError) as e:
        tray.finish(pid)
    assert e.value.code == "still_open"
    tray.change(pid, {"date": {"value": "2026-12-04"}, "currency": {"value": "NZD"}}, ["type"])
    tray.finish(pid)


def test_finished_means_that_everything_was_looked_at(tray):
    pid, = keep(tray, invoice(source="ocr", sure=.5))
    left = [x["key"] for x in tray.looks(tray.record(tray.row(pid)))]
    assert left
    with pytest.raises(AIError) as e:
        tray.finish(pid)
    assert e.value.code == "still_open" and e.value.params["n"] == len(left)
    tray.change(pid, {}, left)
    tray.finish(pid, 12)
    with pytest.raises(AIError) as e:
        tray.change(pid, {"total": {"value": 1}}, [])
    assert e.value.code == "paper_done"
    tray.reopen(pid)
    tray.change(pid, {"total": {"value": 120000}}, [])


def test_a_place_that_was_shown_once_is_found_again(tray):
    """A person points at the number of a supplier who prints it without a word beside it. The next paper of this supplier needs nobody."""
    ids = []
    for no, day in (("X-881/a", "30 November 2026"), ("X-902/a", "20 December 2026")):
        ids += keep(tray, invoice(number=no, day=day, due="20 January 2027"))
        if len(ids) == 1:
            rec = tray.record(tray.row(ids[0]))
            assert value(rec, "number") is None
            q = next(x for x in rec["pieces"] if x["text"] == no)
            tray.change(ids[0], {"number": {"value": no, "page": 0, "box": q["box"]}}, [], account="Office supplies")
            finish(tray, ids[0])
    rec = tray.record(tray.row(ids[1]))
    assert value(rec, "number") == "X-902/a" and rec["fields"]["number"]["ok"]
    v, = tray.vendors()
    assert (v["name"], v["reg_no"], v["account"], v["papers"]) == ("Testfield Supplies Ltd", VAT[2:], "Office supplies", 2)
    tray.forget(v["vkey"])
    assert not tray.vendors()


def test_nothing_is_learned_from_an_own_order(tray):
    pid, = put(tray, ORDER)
    finish(tray, pid)
    assert tray.vendors() == []


def test_the_same_company_in_other_writings():
    assert bare("Quillmere Logistics Ltd") == bare("QUILLMERE LOGISTICS LIMITED") == bare("Quillmere Logistics Ltd.") and alike("Smith & Sons Ltd", "Smith and Sons Limited") > .9
    assert alike("Quillmere Logistics Ltd", "Harbour Foods Ltd") < .6


def test_a_paper_that_was_being_read_when_the_program_closed(tray):
    pid = tray.add(NOVEMBER, (FILES / NOVEMBER).read_bytes())
    tray._set(pid, state="reading")
    again = Tray(tray.folder, reader=NoReader)
    again.start()
    for _ in range(200):
        if again.row(pid)["state"] == "read":
            break
        time.sleep(.1)
    again.close()
    assert again.row(pid)["state"] == "read"


# ---------------------------------------------------------------- handing on
def test_a_paper_that_is_deleted_before_it_is_read_stops_nobody(tray):
    pid = tray.add(NOVEMBER, (FILES / NOVEMBER).read_bytes())
    tray.delete(pid)
    tray.read(pid)
    assert state(tray, put(tray, DECEMBER)[0]) == ("read", None)


def test_excel_and_csv(tray):
    put(tray, NOVEMBER, "Lindenau_RE-2026-4471.pdf")
    rows = tray._rows()
    book = openpyxl.load_workbook(io.BytesIO(export.to_excel(tray, rows, say)))
    assert book.sheetnames == ["Documents", "Lines"]
    head = [c.value for c in book["Documents"][1]]
    first, second = (dict(zip(head, [c.value for c in book["Documents"][n]])) for n in (2, 3))
    assert (first["Supplier"], first["Total"], first["Net"], first["Tax"], first["Currency"], first["State"]) == ("Quillmere Logistics Ltd", 1047.3, 872.75, 174.55, "GBP", "open")
    assert (second["Supplier"], second["Total"], second["Currency"], second["Country"]) == ("Lindenau Kaffeetechnik GmbH", 4944.4, "EUR", "DE") and second["IBAN"].startswith("DE")
    raw = export.to_csv(*export.lines(tray, rows, say))
    assert raw.startswith(b"\xef\xbb\xbf") and "Pallet delivery, Ashcombe to Wexcliffe,14,,38.50,539.00" in raw.decode("utf-8-sig").replace('"', "")
    assert "発行元" in export.to_csv(*export.heads(tray, rows, lambda k: i18n.text("ja", k, LOCALES))).decode("utf-8-sig")          # in the language of the screen


@pytest.mark.parametrize("text, safe", [("=HYPERLINK(1)", "'=HYPERLINK(1)"), ("+44 1632 960118", "'+44 1632 960118"), ("-12.00", "-12.00"), ("@SUM(A1)", "'@SUM(A1)"), ("-cmd|' /C calc'!A0", "'-cmd|' /C calc'!A0"), ("ordinary", "ordinary"), (5, 5)])
def test_texts_of_strangers_never_become_formulas(text, safe):
    assert export.harmless(text) == safe


def program(tray, name, *ids):
    names, rows = export.PROGRAMS[name](tray, [tray.row(i) for i in ids])
    return [dict(zip(names, r)) for r in rows]


def test_the_import_file_for_xero(tray):
    a, b = put(tray, NOVEMBER, "Pellbrook_Design_2026-19.pdf")
    tray.change(a, {}, [], account="425 Freight")
    assert {r["*TaxType"] for r in program(tray, "xero", a, b)} == {""}          # nobody has said yet in which country the books are kept
    tray.meta("home", "GB")
    rows = program(tray, "xero", a, b)
    assert [(r["Description"], r["*Quantity"], r["*UnitAmount"], r["TaxAmount"], r["*TaxType"], r["*AccountCode"]) for r in rows[:3]] == [("Pallet delivery, Ashcombe to Wexcliffe", 14, Decimal("38.50"), Decimal("107.80"), "20% (VAT on Expenses)", "425"), ("Pallet delivery, Ashcombe to Dunmere", 9, Decimal("31.75"), Decimal("57.15"), "20% (VAT on Expenses)", "425"), ("Tail-lift surcharge", 4, Decimal("12.00"), Decimal("9.60"), "20% (VAT on Expenses)", "425")]
    assert sum(int(r["*Quantity"]) * r["*UnitAmount"] + r["TaxAmount"] for r in rows[:3]) == Decimal("1047.30") and {r["*TaxType"] for r in rows[3:]} == {"No VAT"}
    text = export.to_csv(*export.xero(tray, [tray.row(a)]), days="%d/%m/%Y").decode("utf-8-sig")
    assert text.splitlines()[1].startswith("Quillmere Logistics Ltd,QL-26110,30/11/2026,30/12/2026,")


def credit(**kw):
    p = invoice(due="", number="Credit note no. C-7", **kw)
    p.lines = [x for x in p.lines if x.text not in ("INVOICE", "Due date: ")] + sheet((700, 60, "CREDIT NOTE")).lines
    return p


def test_a_credit_note_is_handed_on_as_a_credit(tray):
    pid, = keep(tray, credit())
    assert tray.summary(tray.row(pid))["type"] == "credit"
    x, = program(tray, "xero", pid)
    s, = program(tray, "sage50", pid)
    assert (x["*UnitAmount"], x["TaxAmount"]) == (Decimal("-100.00"), Decimal("-200.00")) and (s["Transaction Type"], s["Net"], s["Tax"], s["T/C"]) == ("PC", Decimal("1000.00"), Decimal("200.00"), "T1")
    assert program(tray, "quickbooks", pid) == []          # Intuit: credit notes cannot be imported


def test_the_import_file_for_sage_has_one_row_per_rate_and_only_pounds(tray):
    two = invoice(rate="VAT 20% on 800.00", tax="160.00", total="1,160.00", rows=(("Pens", "1", "box", "800.00", "800.00"), ("Books", "1", "box", "200.00", "200.00")), extra=((900, 1170, "VAT 0% on 200.00"), (1200, 1170, "0.00")))
    a, = keep(tray, two)
    b, = put(tray, "Lindenau_RE-2026-4471.pdf")
    rows = program(tray, "sage50", a, b)
    assert [(r["Transaction Type"], r["Account"], r["Net"], r["T/C"], r["Tax"], r["Exchange Rate"]) for r in rows] == [("PI", "TESTFIEL", Decimal("800.00"), "T1", Decimal("160.00"), 1), ("PI", "TESTFIEL", Decimal("200.00"), "T0", Decimal("0.00"), 1)]


def test_the_folder_with_an_index(tray):
    ids = put(tray, NOVEMBER, NOVEMBER, DECEMBER)
    tray.change(ids[2], {"issuer": {"value": "../../Quill:mere*Ltd"}}, [])
    with zipfile.ZipFile(io.BytesIO(export.store(tray, tray._rows(), say))) as z:
        names = z.namelist()
        assert names[:3] == ["2026-11/2026-11-30_Quillmere-Logistics-Ltd_1047.30-GBP.pdf", "2026-11/2026-11-30_Quillmere-Logistics-Ltd_1047.30-GBP_2.pdf", "2026-12/2026-12-18_Quill-mere-Ltd_736.80-GBP.pdf"]
        assert z.read(names[0]) == (FILES / NOVEMBER).read_bytes()
        index = openpyxl.load_workbook(io.BytesIO(z.read("Index.xlsx"))).active
        assert [c.value for c in index[2]][2:8] == [1047.3, "GBP", "Quillmere Logistics Ltd", "Invoice", "QL-26110", names[0]]
    assert not any(".." in n or n.startswith("/") for n in names)


# ---------------------------------------------------------------- the letter
def test_the_letter_names_only_what_the_supplier_has_to_correct(tray):
    pid, = put(tray, NOVEMBER)
    assert letter(tray.record(tray.row(pid)), "Brackenmoor Trading Ltd") is None
    r = judged(invoice(tax="210.00", total="1,300.00"))
    m = letter(r, "Brackenmoor Trading Ltd")
    assert m["subject"] == "Question about your invoice A-0042" and "dated 30 November 2026" in m["body"] and "The VAT at 20% on £1,000.00 is shown as £210.00. We make it £200.00." in m["body"] and "£1,300.00" in m["body"] and m["body"].endswith("Brackenmoor Trading Ltd")


def test_the_letter_never_asks_the_sender_about_a_changed_account(tray):
    """Whoever sent the wrong account would answer the letter."""
    _, b = put(tray, NOVEMBER, DECEMBER)
    rec = tray.record(tray.row(b))
    assert codes(rec) == ["bank_changed"] and letter(rec, "Brackenmoor Trading Ltd") is None


# ---------------------------------------------------------------- the web application
@pytest.fixture
def client(home, monkeypatch):
    monkeypatch.setattr(Tray, "load_samples", lambda self: self.meta("samples", "1"))
    with TestClient(create_app(autostart=False, reader=NoReader), base_url="http://127.0.0.1:8770") as c:
        yield c


def send(client, *names) -> list[int]:
    ids = [client.post("/api/papers", files={"file": (n, (FILES / n).read_bytes())}).json()["id"] for n in names]
    for _ in range(300):
        if all(p["state"] in ("read", "error") for p in client.get("/api/papers").json()["papers"]):
            break
        time.sleep(.1)
    return ids


def test_from_the_file_to_the_finished_paper(client):
    pid, = send(client, NOVEMBER)
    p = client.get(f"/api/papers/{pid}").json()
    assert p["total"] == 104730 and p["looks"] == 0 and p["todo"] == [] and p["letter"] is None and len(p["record"]["pages"]) == 1
    assert client.get(f"/api/papers/{pid}/page/0.jpg").headers["content-type"] == "image/jpeg"
    box = p["record"]["fields"]["total"]["box"]
    assert client.get(f"/api/papers/{pid}/crop/0", params=dict(zip(("x0", "y0", "x1", "y1"), box))).content[:2] == b"\xff\xd8"
    assert client.get(f"/api/papers/{pid}/file").content == (FILES / NOVEMBER).read_bytes()
    assert client.get("/api/export.csv").status_code == 409          # nothing is finished yet
    assert client.post("/api/done", json={"seconds": 6}).json() == {"done": [pid]}
    assert "Quillmere Logistics Ltd" in client.get("/api/export.csv").content.decode("utf-8-sig")
    assert client.get("/api/export/xero.csv").content.decode("utf-8-sig").startswith("*ContactName,") and client.get("/api/export/evil.csv").status_code == 400
    assert client.put(f"/api/papers/{pid}", json={"values": {"total": {"value": 1}}}).status_code == 409
    v, = client.get("/api/vendors").json()
    assert v["name"] == "Quillmere Logistics Ltd" and v["banks"] == [{"tail": "7735", "date": "2026-11-30", "said": ""}]


def test_warnings_are_never_finished_in_one_go(client):
    a, b = send(client, NOVEMBER, DECEMBER)
    assert client.post("/api/done", json={}).json() == {"done": [a]}          # the other one has a new bank account
    assert client.post(f"/api/papers/{b}/done", json={}).json()["error"]["code"] == "bank_open"
    client.put(f"/api/papers/{b}", json={"values": {"bank_ok": {"value": "called 01632 960118"}}})
    assert client.post(f"/api/papers/{b}/done", json={}).json()["done"]


def test_order_note_and_invoice_on_the_screen(client):
    order, bill_ = send(client, ORDER, NORTHMERE)
    p = client.get(f"/api/papers/{bill_}").json()
    assert [f["code"] for f in p["findings"]] == ["match_price", "match_extra"]          # the delivery note is a scan and is not here
    assert p["record"]["match"]["order"] == order and [r["wrong"] for r in p["record"]["match"]["rows"]] == [[], [], ["price"], [], ["extra"]]
    assert "£7.95, our order says £7.45" in p["letter"]["body"] and "Printing plate" in p["letter"]["body"]


def test_the_country_of_the_books_is_chosen_and_checked(client):
    assert client.get("/api/papers").json()["home"] == ""
    assert client.put("/api/own", json={"names": ["A Ltd"], "home": "GB"}).json() == {"own": ["A Ltd"], "home": "GB"}
    assert client.put("/api/own", json={"names": [], "home": "QQ"}).status_code == 400 and client.get("/api/papers").json()["home"] == "GB"


def test_a_typed_day_with_two_meanings_comes_back_as_two(client):
    def typed(text, **more):
        return client.post("/api/read_value", json={"kind": "date", "text": text, **more}).json()
    assert typed("03/04/2026") == {"value": None, "options": ["2026-04-03", "2026-03-04"]} and typed("25/12/2026") == {"value": "2026-12-25", "options": []}
    pid, = send(client, "CedarHollow_118-2093.pdf")
    assert typed("03/04/2026", paper=pid)["value"] == "2026-03-04"          # an American paper


def test_savings_are_minutes_of_typing_minus_the_real_time(client):
    pid, = send(client, NOVEMBER)

    def saved():
        return {r["feature"]: r for r in client.get("/core/savings").json()["rows"]}
    lines = client.get(f"/api/papers/{pid}").json()["items"]
    client.put(f"/api/papers/{pid}", json={"seconds": 30})
    client.post(f"/api/papers/{pid}/done", json={"seconds": 30})
    client.post(f"/api/papers/{pid}/done", json={"seconds": 30})          # a second click changes nothing
    row = saved()["paper_done"]
    assert row["count"] == 1 and row["total_minutes"] == pytest.approx(3 + .4 * lines - 1, abs=.06)          # 60 seconds were really spent
    client.delete(f"/api/papers/{pid}/done")
    assert saved() == {}


def test_unknown_papers_and_bad_input(client):
    for path in ("/api/papers/99", "/api/papers/99/page/0.jpg", "/api/papers/99/file"):
        assert client.get(path).json()["error"]["code"] == "paper_missing"
    pid, = send(client, NOVEMBER)
    assert client.get(f"/api/papers/{pid}/page/7.jpg").status_code == 404
    assert client.get(f"/api/papers/{pid}/crop/0?x0=0&y0=0&x1=-5000&y1=-5000").status_code == 400
    assert client.put(f"/api/papers/{pid}", json={"right": ["../x"]}).status_code == 400
    assert client.post("/api/papers", files={"file": ("x.html", b"<script>")}).json()["error"]["code"] == "doc_type"


def test_samples_can_be_removed_and_come_back(home):
    with TestClient(create_app(autostart=False, reader=NoReader), base_url="http://127.0.0.1:8770") as c:
        info = c.get("/api/papers").json()
        assert len(info["papers"]) >= 17 and info["own"] == ["Brackenmoor Trading Ltd"] and all(p["sample"] for p in info["papers"])
        c.delete("/api/samples")
        assert c.get("/api/papers").json()["papers"] == [] and c.get("/api/papers").json()["own"] == []


# ---------------------------------------------------------------- AI
def events(reply) -> dict:
    return [json.loads(x) for x in reply.text.splitlines()][-1]


@pytest.fixture
def unclear(client):
    """A paper on which the rules find no number: it stands behind a word that they do not know."""
    tray = client.app.state.tray
    pid, = keep(tray, invoice(number="Slip: QX-77/b"))
    tray._set(pid, state="read")
    return pid


def test_the_ai_can_only_point_at_letters_of_the_paper(client, model, unclear):
    client.app.state.core.runtime.start(model("qwen3.5-2b"))
    e = events(client.post(f"/api/papers/{unclear}/find", json={}))
    assert e["type"] == "result" and "number" in e["asked"] and e["found"]["number"]["value"] == "QX-77/b"
    for k, v in e["found"].items():
        assert v["text"] in [q["text"] for q in client.get(f"/api/papers/{unclear}").json()["record"]["pieces"]], k
    assert value(client.get(f"/api/papers/{unclear}").json()["record"], "number") is None          # nothing is filled in before a person says so


def test_what_the_ai_makes_up_is_dropped(client, model, unclear, monkeypatch):
    monkeypatch.setenv("FAKE_LLAMA", "wrong")
    client.app.state.core.runtime.start(model("qwen3.5-2b"))
    e = events(client.post(f"/api/papers/{unclear}/find", json={}))
    assert e["found"] == {} and e["dropped"] == len(e["asked"]) > 0


def test_the_account_comes_from_memory_before_the_ai_is_asked(client, model):
    a, b = send(client, NOVEMBER, DECEMBER)
    assert events(client.post(f"/api/papers/{a}/account", json={}))["type"] == "error"          # no model, and nothing remembered
    client.put(f"/api/papers/{a}", json={"account": "425 Freight"})
    client.post(f"/api/papers/{a}/done", json={})
    assert events(client.post(f"/api/papers/{b}/account", json={})) == {"type": "result", "account": "425 Freight", "by": "vendor"}
    client.app.state.core.runtime.start(model("qwen3.5-2b"))
    t, = send(client, "Pellbrook_Design_2026-19.pdf")
    e = events(client.post(f"/api/papers/{t}/account", json={}))
    assert e["by"] == "ai" and e["account"] in ACCOUNTS


@pytest.mark.parametrize("mode, ok", [("", True), ("wrong", False)])
def test_the_polished_letter_is_compared_with_the_draft(client, model, monkeypatch, mode, ok):
    monkeypatch.setenv("FAKE_LLAMA", mode)
    client.app.state.core.runtime.start(model("qwen3.5-2b"))
    _, b = send(client, ORDER, NORTHMERE)
    draft = client.get(f"/api/papers/{b}").json()["letter"]["body"]
    e = events(client.post(f"/api/papers/{b}/mail", json={"draft": draft}))
    assert e["ok"] is ok and "Many thanks for" in e["text"]
    if not ok:
        assert "99,999" in json.dumps(e["new_numbers"], ensure_ascii=False)


def test_a_lost_or_changed_figure_in_a_letter_is_seen():
    draft = "Your invoice NP-30418 dated 30 November 2026: the price is £7.95, our order says £7.45."
    assert compare("Thank you for invoice NP-30418 dated 30 November 2026. Our order says £7.45, you charge £7.95.", draft)["ok"]
    assert compare(draft.replace("7.45", "7.54"), draft)["missing"] == ["£7.45"] and not compare(draft.replace("30 November", "31 November"), draft)["ok"]


def test_nothing_leaves_the_pc(client, api, unclear):
    """Even with a commercial model set up: papers are confidential, and there is no other model here."""
    from ai_core import keys
    core = client.app.state.core
    core.settings.update({"engine": "auto", "external_max": "internal", "confirm_external": False, "provider": "compatible", "provider_url": api.url + "/v1", "provider_model": "fake-1"})
    keys.save("compatible", "sk-test-1234567890")
    for path in ("find", "account", "mail"):
        e = events(client.post(f"/api/papers/{unclear}/{path}", json={"confirmed": True, "draft": "Quillmere Logistics Ltd £1,047.30"}))
        assert e["type"] == "error", (path, e)
    assert not api.requests
    core.gateway.text([{"role": "user", "content": "Hello"}], "test")          # with the same settings something harmless does leave
    assert api.requests


def test_other_programs_learn_only_counts(client):
    import asyncio
    send(client, NOVEMBER, "Lindenau_RE-2026-4471.pdf")
    client.post("/api/done", json={})
    server = mcp_app.create(client.app.state.tray)
    out = ""
    for name in ("paper_status", "monthly_sums"):
        out += str(asyncio.run(server.call_tool(name, {})))
    assert "1047.3" in out and "4944.4" in out and "EUR" in out and "Quillmere" not in out and "20417735" not in out and "QL-" not in out
    assert client.post("/mcp/", json={}, headers={"host": "evil.example"}).status_code in (400, 403, 421)


# ---------------------------------------------------------------- texts, packing
def test_languages_have_the_same_keys_and_places():
    all_ = {lang: json.loads((LOCALES / f"{lang}.json").read_text("utf-8")) for lang in LANGS}
    assert all_["ja"].keys() == all_["zh"].keys() == all_["en"].keys()
    for k in all_["en"]:
        assert len({tuple(sorted(re.findall(r"\{(\w+)\}", all_[lang][k]))) for lang in LANGS}) == 1, k
        assert all(all_[lang][k].strip() for lang in LANGS), k


def test_every_text_that_is_used_exists():
    have = i18n.bundle("en", LOCALES)
    src = (HERE.parent / "invoicelantern" / "static" / "app.js").read_text("utf-8")
    code = "".join((HERE.parent / "invoicelantern" / f).read_text("utf-8") for f in ("check.py", "tray.py", "fields.py", "match.py"))
    found_ = set(re.findall(r'(?:say\(|"code": )"(\w+)"', code)) | {"tax_wrong", "tax_partly", "bank_changed", "bank_confirmed"}
    used = set(re.findall(r'\bt\(\s*"([a-z_]+\.[\w.]+)"', src))
    used |= {f"finding.{c}" for c in found_} | {f"short.{c}" for c in found_} | {f"field.{k}" for k in ("issuer", "country", "reg_no", "number", "date", "due", "po", "recipient", "currency", "total", "name", "qty", "unit", "price", "amount", "rate", *(f"bank.{b}" for b in ("bank", "holder", "iban", "bic", "sort_code", "bsb", "routing", "number")))}
    used |= {f"why.{w}" for w in re.findall(r'why(?:\.append\(|\s*[+=]+\s*\[|"\]\s*=\s*\[)"(\w+)"', code)} | {"why.day_or_month", "why.which_dollar"}
    used |= set(re.findall(r'say\(f?"((?:col|out|type)\.\w+)"\)', (HERE.parent / "invoicelantern" / "export.py").read_text("utf-8")))
    assert not sorted(k for k in used if k not in have)


def test_the_name_of_the_product_stands_in_one_place():
    """The page says how the product is called; everything else reads it there."""
    root = HERE.parent / "invoicelantern"
    assert invoicelantern.NAME == re.search(r"<title>([^<]+)</title>", (root / "static" / "index.html").read_text("utf-8"))[1]
    texts = [*root.glob("*.py"), *(LOCALES / f"{lang}.json" for lang in LANGS), root / "static" / "app.js", root / "static" / "app.css"]
    assert [f.name for f in texts if invoicelantern.NAME in f.read_text("utf-8")] == []


def test_an_installed_copy_has_every_file():
    pats = tomllib.loads((HERE.parent / "pyproject.toml").read_text("utf-8"))["tool"]["setuptools"]["package-data"]["invoicelantern"]
    root = HERE.parent / "invoicelantern"
    packed = {f for p in pats for f in root.glob(p) if f.is_file()}
    assert {f for f in root.rglob("*") if f.is_file() and f.suffix not in (".py", ".pyc") and "reading" not in f.parts} == packed
    about = json.loads((SAMPLES / "samples.json").read_text("utf-8"))
    assert set(about["files"]) == {f.name for f in FILES.iterdir()}


def test_the_download_is_fixed_to_one_version(home, monkeypatch):
    monkeypatch.delenv("INVOICELANTERN_MODELS", raising=False)
    for f, i in zip(models.FILES, models.items()):
        assert re.fullmatch(r"[0-9a-f]{40}", f["revision"]) and re.fullmatch(r"[0-9a-f]{64}", f["sha256"]) and f["revision"] in i["url"] and i["url"].startswith("https://huggingface.co/PaddlePaddle/")


# ---------------------------------------------------------------- with the real reading models
def test_the_samples_show_what_they_were_made_for(samples_read):
    """The numbers are the ones that scripts/make_samples.py printed on the 17 files."""
    t = Tray(samples_read, reader=NoReader)
    got = {}
    for p in t.all():
        got.setdefault(p["name"], []).append((p["type"], p["issuer"], p["currency"], p["total"], p["looks"], [f["code"] for f in p["findings"]]))
    assert len(got) == 17 and sum(map(len, got.values())) == 19
    assert got[NOVEMBER] == [("invoice", "Quillmere Logistics Ltd", "GBP", 104730, 0, ["twice"])]
    assert got[DECEMBER] == [("invoice", "Quillmere Logistics Ltd", "GBP", 73680, 0, ["bank_changed"])]
    assert got["scan_004.jpg"][0][5] == ["twice"]
    assert got["scan_002.jpg"][0][:4] == ("invoice", "Harbour Foods Wholesale Ltd", "GBP", 62320) and got["scan_002.jpg"][0][5] == ["tax_wrong"]
    assert got["IMG_0412.jpg"][0][:4] == ("invoice", "Ferndale Electrical", "GBP", 366000)          # taken sideways
    assert got["Pellbrook_Design_2026-19.pdf"] == [("invoice", "Pellbrook Design", "GBP", 98700, 0, [])]          # no tax, and that is right
    assert sorted((x[0], x[1]) for x in got["Delivery_notes_scan.pdf"]) == [("delivery", "Northmere Packaging Ltd"), ("delivery", "Tindlewood Stationers Ltd"), ("delivery", "Tindlewood Stationers Ltd")]
    assert got[NORTHMERE][0][5] == ["match_delivered", "match_price", "match_extra"]
    assert got["IMG_0420.jpg"][0][:4] == ("slip", "Hollowbrook Café", "GBP", 10980)
    assert got["copy_1203.png"][0][:4] == ("credit", "Tindlewood Stationers Ltd", "GBP", 7176)
    assert [got[n][0][2:4] for n in ("Lindenau_RE-2026-4471.pdf", "CedarHollow_118-2093.pdf", "Billabirra_BB-7702.pdf", "Merrow_Spares_5512.pdf")] == [("EUR", 494440), ("USD", 176296), ("AUD", 205860), (None, 9050)]
    rows = {r["name"]: r for r in t._rows()}
    stamp = next(x for x in t.looks(t.record(rows["scan_001.jpg"])) if x["key"] == "issuer")
    assert stamp["value"] == "Tindlewood Stationers Ltd" and stamp["why"] == ["under_seal"]
    flake = t.record(rows["scan_003.jpg"])["taxes"][0]
    assert flake["tax"]["value"] != flake["tax"]["read"] and flake["why"] == ["fixed"]
    assert {x["key"] for x in t.looks(t.record(rows["Merrow_Spares_5512.pdf"]))} >= {"date", "currency"}


def test_a_picture_is_turned_and_read(reader):
    img = Image.open(FILES / "scan_002.jpg").convert("RGB")
    for angle in (90, 180, 270):
        p = page.read_picture(img.rotate(angle, expand=True), reader)
        assert "HARBOURFOODSWHOLESALELTD" in "".join(x.text for x in p.lines).replace(" ", ""), angle


def test_a_picture_without_letters(reader):
    p = page.read_picture(Image.new("RGB", (800, 1000), "white"), reader)
    assert p.lines == []
    r = check.judge(fields.extract([p]), today=TODAY)
    assert r["type"]["value"] == "unknown" and not r["type"]["ok"]


def test_the_reader_knows_only_the_letters_of_western_europe():
    from invoicelantern.ocr import _latin
    assert _latin("A") == _latin("£") == _latin("€") == _latin("₹") == 1 and 0 < _latin("é") < 1 and _latin("録") == _latin("Ж") == 0


def test_without_the_reading_models_pdfs_with_letters_are_read(home, monkeypatch):
    monkeypatch.setattr(models, "folder", lambda: home / "nowhere")
    own = sorted(f.name for f in FILES.iterdir() if f.suffix == ".pdf" and f.name != "Delivery_notes_scan.pdf")
    t = Tray()
    t.start()
    for _ in range(300):
        if sum(r["state"] == "read" for r in t._rows()) == len(own):
            break
        time.sleep(.1)
    time.sleep(.5)
    t.close()
    assert sorted(r["name"] for r in t._rows() if r["state"] == "read") == own
    assert {r["state"] for r in t._rows()} == {"read", "waiting"}


def test_the_reader_reports_to_nobody(reading, tmp_path):
    """Without the switch, onnxruntime makes a folder Microsoft/DeveloperTools with a device number and a queue of events."""
    env = {k: v for k, v in os.environ.items() if k != "ORT_DISABLE_TELEMETRY"} | {k: str(tmp_path) for k in ("HOME", "XDG_CACHE_HOME", "LOCALAPPDATA", "APPDATA", "USERPROFILE")}
    code = "import os; from invoicelantern import models; r = models.reader(); from PIL import Image; r.find(Image.new('RGB', (200, 200), 'white')); print(os.environ['ORT_DISABLE_TELEMETRY'])"
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=300)
    assert out.stdout.strip().endswith("1"), out.stderr
    assert not [p for p in tmp_path.rglob("*") if "onnxruntime" in p.name.lower() or p.name == "deviceid"]
