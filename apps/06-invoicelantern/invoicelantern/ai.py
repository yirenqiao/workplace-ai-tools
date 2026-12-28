"""What the language model may do here: point at a line for a field that the rules did not find, choose an expense category from a list,
and smooth the wording of a letter. It reads no amounts into the books: every value it points at has to stand in the paper, and it is
always shown to a person first."""
from __future__ import annotations

import json
import re
from datetime import date

from ai_core import verify
from ai_core.errors import AIError

from .check import MUST, WANTED
from .tray import HEAD, Tray, alike, read_value
from .words import money

ASK = {"issuer": "the firm or shop that sent this paper (not the customer)", "reg_no": "the tax number of the sender (VAT number, ABN, GST number ...)", "number": "the number of this paper (invoice number, receipt number ...)", "date": "the day of this paper", "due": "the day by which it has to be paid",
       "po": "the order number of the customer", "recipient": "the firm that this paper is addressed to", "total": "the total amount to pay"}
ACCOUNT_OF = {"Goods for resale": "goods that are sold on, raw materials, parts for products", "Office supplies": "paper, pens, folders, toner, envelopes", "Cleaning and hygiene": "cleaning, cleaning products, waste collection, laundry", "Tools and small equipment": "tools, gloves, lamps, small devices",
              "Freight and delivery": "carriage, couriers, pallets, freight, packaging for sending goods", "Travel and accommodation": "trains, flights, taxis, hotels on business trips", "Vehicle costs": "fuel, repairs, servicing, vehicle hire, parking", "Rent": "rent for offices, warehouses, parking places",
              "Utilities": "electricity, gas, water, heating oil", "Telephone and internet": "phone, mobile, broadband, postage", "Repairs and maintenance": "electricians, plumbers, locksmiths, repairs of buildings and machines", "IT and software": "software, licences, cloud services, computers, IT support",
              "Professional fees": "solicitors, accountants, surveyors, consultants", "Marketing and design": "design, printing of leaflets, advertising, websites, photos", "Staff welfare and training": "courses, first aid, staff events, drinks for the staff room", "Meetings and entertaining": "meals with customers, catering, room hire, gifts",
              "Insurance": "insurance of any kind", "Subscriptions and books": "newspapers, journals, books, memberships", "Equipment hire": "hire or leasing of machines, copiers, skips", "Bank and payment charges": "charges of banks and card companies", "Other": "nothing else in the list fits"}
ACCOUNTS = tuple(ACCOUNT_OF)
_FIND = """You read business papers. In PAPER every line has a number. Find the line in which the value of each asked field stands.
1. Copy the value exactly as it stands in the line. Do not correct or calculate anything.
2. If the paper does not say it, answer line 0 and an empty text. Never guess.
3. Do not mix up the firm that sent the paper and the firm that it is addressed to."""
_MAIL = """You work in an accounts department. Improve the wording of the email in DRAFT so that it is polite, clear and natural British English.
Copy all figures, dates, names and numbers exactly from the draft. Do not add new facts, figures or promises. Write only the text of the email."""


def compare(reply: str, draft: str) -> dict:
    """Are the figures, days and numbers of the draft still there, and no others?"""
    text = re.sub(r"^```\w*\n|\n```$", "", reply.strip())
    new = verify.check_numbers(text, [draft])
    have = re.sub(r"\s", "", text)
    missing = [n for n in dict.fromkeys(m.strip(".,") for m in re.findall(r"\d{1,2} [A-Z][a-z]+ \d{4}|[\w£€$/-]*\d[\w./,-]*", draft)) if len(re.sub(r"\D", "", n)) > 1 and re.sub(r"\s", "", n) not in have]
    return {"text": text, "new_numbers": new, "missing": missing, "ok": not new and not missing}


class Ask:
    def __init__(self, core, tray: Tray):
        self.core, self.tray = core, tray

    def find(self, pid: int, confirmed: bool = False) -> dict:
        """{"found": {field: {"value", "page", "box", "text"}}, "dropped": n, "model", "place"}"""
        r = self.tray.row(pid)
        rec = self.tray.record(r)
        if rec is None:
            raise AIError("paper_not_read")
        have = {k: (rec["fields"].get(k) or {}) for k in HEAD}
        # only what is missing. What was read but is doubtful is for a person: there the model was wrong more often than the rules
        wanted = [k for k in HEAD if k in ASK and have[k].get("value") is None and have[k].get("by") != "person" and (k in ("number", "po") or k in WANTED.get(rec["type"]["value"], MUST))]
        taken = {have[a].get("value") for a in ("issuer", "recipient", "date", "due", "reg_no", "number")} - {None} | set(self.tray.own())
        if not wanted:
            return {"found": {}, "dropped": 0, "asked": []}
        ps = [p for p in rec["pieces"] if p["text"].strip()][:160]
        text = "\n".join(f"[{n}] {p['text']}" for n, p in enumerate(ps, 1))
        schema = {"type": "object", "properties": {k: {"type": "object", "properties": {"line": {"type": "integer"}, "text": {"type": "string"}}, "required": ["line", "text"]} for k in wanted}, "required": wanted}
        ask = "\n".join(f"- {k}: {ASK[k]}" for k in wanted)
        reply, info = self.core.gateway.text([{"role": "system", "content": _FIND}, {"role": "user", "content": f"PAPER\n{text}\n\nFIELDS\n{ask}"}], "find_field", floor="confidential", confirmed=confirmed, max_tokens=500, schema=schema, temperature=0)
        try:
            data = json.loads(reply[reply.index("{"):reply.rindex("}") + 1])
        except ValueError as exc:
            raise AIError("model_error", status="JSON") from exc
        found, dropped = {}, 0
        for k in wanted:
            a = data.get(k) or {}
            n, said = a.get("line"), str(a.get("text") or "").strip()
            if not isinstance(n, int) or n == 0 or not said:
                continue
            source = ps[n - 1] if 1 <= n <= len(ps) and verify.quote_exists(said, ps[n - 1]["text"]) else next((p for p in ps if verify.quote_exists(said, p["text"])), None)
            value = read_value(k, said, rec["order"], rec["mark"]) if source else None
            if value is None or isinstance(value, list) or value in taken and k != "total" or k == "issuer" and any(alike(value, o) > .8 for o in taken if isinstance(o, str)):          # not in the paper, not what was asked for, or already another field
                dropped += 1
                continue
            found[k] = {"value": value, "page": source["page"], "box": source["box"], "text": source["text"]}
        return {"found": found, "dropped": dropped, "asked": wanted, "model": info.get("model", ""), "place": info.get("destination", "")}

    def account(self, pid: int, confirmed: bool = False) -> dict:
        """The expense category: the one that was used for this supplier before, otherwise a choice from the list."""
        r = self.tray.row(pid)
        rec = self.tray.record(r)
        if rec is None:
            raise AIError("paper_not_read")
        known = next((v for v in self.tray.vendors() if v["vkey"] == r["vkey"] and v["account"]), None)
        if known:
            return {"account": known["account"], "by": "vendor"}
        names = "; ".join(str((i["cells"].get("name") or {}).get("value") or "") for i in rec["items"][:12])
        issuer = (rec["fields"].get("issuer") or {}).get("value") or ""
        schema = {"type": "object", "properties": {"account": {"type": "string", "enum": list(ACCOUNTS)}}, "required": ["account"]}
        reply, info = self.core.gateway.text([{"role": "system", "content": "A firm has bought something. Choose the one expense category from LIST whose description fits best."}, {"role": "user", "content": "LIST\n" + "\n".join(f"{a}: {b}" for a, b in ACCOUNT_OF.items()) + f"\n\nBOUGHT\nSupplier: {issuer}\nItems: {names or '(no lines)'}"}], "pick_account", floor="confidential", confirmed=confirmed, max_tokens=40, schema=schema, temperature=0)
        picked = next((a for a in ACCOUNTS if a in reply), None)
        if picked is None:
            raise AIError("model_error", status="JSON")
        return {"account": picked, "by": "ai", "model": info.get("model", "")}

    def mail(self, pid: int, draft: str, confirmed: bool = False) -> dict:
        reply, info = self.core.gateway.text([{"role": "system", "content": _MAIL}, {"role": "user", "content": f"DRAFT\n{draft}"}], "write_mail", floor="confidential", confirmed=confirmed, max_tokens=700, temperature=.2)
        return compare(reply, draft) | {"model": info.get("model", "")}


# ---------------------------------------------------------------- the letter, without a model
def _day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {d:%B %Y}"


KIND = {"invoice": "invoice", "credit": "credit note", "receipt": "receipt", "proforma": "pro forma invoice"}


def letter(rec: dict, own: str) -> dict | None:
    """A letter to the supplier about what does not fit. Only what the supplier can put right, all figures from the program. A changed bank account is no matter for a mail:
    whoever sent the wrong account would answer it."""
    f = {k: (c or {}).get("value") for k, c in rec["fields"].items()}
    kind, points = rec["type"]["value"], []

    def m(n):
        return money(n, f.get("currency") or "")
    for x in rec["findings"]:
        p, code = x["params"], x["code"]
        if code in ("tax_wrong", "tax_partly"):
            points.append(f"The {p['name']} at {p['rate']}% on {m(p['base'])} is shown as {m(p['tax'])}. We make it {m(p['right'])}." + (" Are some of the items not taxable?" if code == "tax_partly" else ""))
        elif code == "total_wrong":
            points.append(f"The total is shown as {m(p['total'])}, but the amounts above it add up to {m(p['right'])}.")
        elif code == "items_wrong":
            points.append(f"The lines add up to {m(p['sum'])}, but the net amount is shown as {m(p['right'])}.")
        elif code == "line_wrong":
            points.append(f"Line {p['n']}: {p['qty']:g} at {m(p['price'])} is not {m(p['amount'])}.")
        elif code == "match_delivered":
            points.append(f"\"{p['name']}\": the invoice charges for {p['billed']:g}, our delivery note shows {p['delivered']:g}.")
        elif code == "match_ordered":
            points.append(f"\"{p['name']}\": the invoice charges for {p['billed']:g}, we ordered {p['ordered']:g}.")
        elif code == "match_price":
            points.append(f"\"{p['name']}\": the price is {m(p['billed'])}, our order says {m(p['ordered'])}.")
        elif code == "match_extra":
            points.append(f"\"{p['name']}\"{' (' + m(p['amount']) + ')' if p['amount'] is not None else ''} is not on our order.")
        elif code == "reg_wrong":
            points.append(f"The tax number {p['number']} does not seem to be right: its check digits do not match.")
        elif code == "reg_missing":
            points.append("We cannot find your tax registration number on it, although tax is charged.")
        elif code == "due_before":
            points.append(f"The due date ({_day(p['due'])}) is before the date of the {KIND.get(kind, 'document')} ({_day(p['date'])}).")
        elif code == "missing":
            points.append("We cannot find the following on it: " + ", ".join({"issuer": "your full name", "number": "the number", "date": "the date", "total": "the total", "recipient": "our name", "items": "a description of the goods or services", "net": "the total without tax"}[k] for k in p["fields"]) + ".")
    if not points or kind not in KIND:
        return None
    number_, day = f" {f['number']}" if f.get("number") else "", f" dated {_day(f['date'])}" if f.get("date") else ""
    body = f"Dear {f.get('issuer') or '(name of the supplier)'},\n\nThank you for your {KIND[kind]}{number_}{day}. Before we can pay it, could you please check the following?\n\n" + "\n".join(f"{n}. {t}" for n, t in enumerate(points, 1))
    body += f"\n\nIf there is a mistake, please send us a corrected {KIND[kind]}. If we have misread something, please let us know.\n\nKind regards,\nAccounts department\n{own or '(name of your firm)'}"
    return {"subject": f"Question about your {KIND[kind]}{number_}", "body": body}
