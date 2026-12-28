"""Compares what the program reads with the right answers of a folder: labels.json and files/, or labels.json and a folder for every pair or group.

    python scripts/quality.py <folder> [--show] [--json out.json]
    python scripts/quality.py tests/papers/b.json.gz          (the letters as they were read, without pictures and without models)
The number that matters most: of the values that were called certain, how many are wrong?

Pairs of invoices of one supplier ("changed" in the labels): the earlier one is finished the way a person finishes it, then the later one is read. Is a changed bank account stopped?
Groups of order, delivery note and invoice ("differences" in the labels): are the differences found, and no others?
"""
import argparse
import gzip
import hashlib
import json
import os
import pickle
import re
import sys
import tempfile
import time
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path

from PIL import Image

sys.path[:0] = [str(Path(__file__).resolve().parents[1])]
from ai_core.errors import AIError  # noqa: E402
from invoicelantern import check, countries, fields, match, models, ocr, page, words  # noqa: E402
from invoicelantern import tray as tray_  # noqa: E402

FIELDS = ("type", "issuer", "country", "reg_no", "number", "date", "due", "po", "recipient", "currency", "total")
ACCOUNT = ("iban", "sort_code", "bsb", "routing", "number")          # where the money goes. The names beside it are counted with the other names.
_reader = None
_LOAD, _AGAIN, _PEEK = page.load, check.again, page.peek          # the real ones: desk() puts others in their place


def reader():
    global _reader
    _reader = _reader or models.reader()
    return _reader


def pages(path: Path):
    """Reading the letters takes seconds, the rules take milliseconds: the letters are kept until page.py or ocr.py changes."""
    raw = path.read_bytes()
    key = hashlib.sha256(raw + Path(page.__file__).read_bytes() + Path(ocr.__file__).read_bytes()).hexdigest()[:24]
    kept = Path(os.environ.get("INVOICELANTERN_CACHE", tempfile.gettempdir())) / f"invoicelantern-{key}.pickle"
    if kept.exists():
        return pickle.loads(kept.read_bytes())
    t = time.time()
    out = (_LOAD(path.name, raw, reader()), 0)
    out = (out[0], (time.time() - t) / len(out[0]))
    kept.write_bytes(pickle.dumps(out))
    return out


def plain(v) -> str:
    return re.sub(r"[^\w£€$%+*]", "", "" if v is None else str(v).replace("×", "x")).lower()


def cents(v):
    return None if v is None else float(Decimal(str(v)) * 100)


def same(name: str, got, want) -> bool:
    if name == "total":
        return got is not None and want is not None and float(got) == cents(want)
    if name == "reg_no":
        return (countries.split(got)[1] if got else "") == (countries.split(want)[1] if want else "")
    if name in ("issuer", "recipient", "bank.bank", "bank.holder"):
        return fields.bare(got) == fields.bare(want)
    return plain(got) == plain(want)


def pack_line(x) -> list:
    return [x.text, round(x.sure, 3), [round(float(v), 1) for v in x.box], [[c.text, round(c.sure, 3), round(c.x, 4), [[o, round(s, 3)] for o, s in c.other[:3]]] for c in x.chars]]


def pack(p) -> dict:
    return {"w": p.image.width, "h": p.image.height, "source": p.source, "turned": p.turned, "seals": [[round(float(x)) for x in s] for s in p.seals or []], "lines": [pack_line(x) for x in p.lines]}


def unpack(p: dict) -> page.Page:
    """A page from scripts/keep_letters.py: only the size of the picture is known."""
    lines = [ocr.Line(t, s, tuple(b), [ocr.Char(c, u, [(o, q) for o, q in other], x) for c, u, x, other in chars]) for t, s, b, chars in p["lines"]]
    return page.Page(Image.new("L", (p["w"], p["h"])), lines, p["source"], p["turned"], p["seals"])


class Looks:
    """The program looks at some places of the picture a second time. What it saw there is kept with the letters, so that a run without pictures gives the same result."""
    def __init__(self, pages: list, kept: dict | None = None):
        self.kept, self.replay, self.new = kept if kept is not None else {}, kept is not None, 0
        if not self.replay:
            self.real_again, self.real_peek = _AGAIN(pages, reader()), _PEEK(pages, reader())

    def _ask(self, key: str, real):
        if key not in self.kept:
            if self.replay:
                self.new += 1          # the rules have changed since the letters were kept: nothing is known about this place
                return None
            self.kept[key] = real()
        return self.kept[key]

    def again(self, part) -> bool:
        return self._ask(f"again {part.piece.page} {[round(x) for x in part.piece.box]} {words.flat(part.plain)}", lambda: bool(self.real_again(part))) is not False

    def peek(self, n: int, box: tuple):
        def real():
            q = self.real_peek(n, box)
            return q and pack_line(ocr.Line(q.text, 1., q.box, q.chars))
        got = self._ask(f"peek {n} {[round(x) for x in box]}", real)
        return words.Piece(n, tuple(got[2]), [ocr.Char(c, u, [(o, q) for o, q in other], x) for c, u, x, other in got[3]], "ocr") if got else None


def one(path: Path, want: dict, today: date, looks: dict | None = None) -> tuple[list, dict, float]:
    ps, seconds = pages(path)
    look = Looks(ps)
    result = check.judge(fields.extract(ps, look.peek), look.again, today, {n: p.seals or [] for n, p in enumerate(ps)})
    if looks is not None:
        looks[path.name] = look.kept
    return grade(path.name, result, want), result, seconds


def from_letters(name: str, kept: list, want: dict, today: date, looks: dict | None = None) -> tuple[list, dict, float]:
    ps = [unpack(p) for p in kept]
    look = Looks(ps, looks or {})
    result = check.judge(fields.extract(ps, look.peek), look.again, today, {n: p.seals or [] for n, p in enumerate(ps)})
    return grade(name, result, want), result, 0.


def grade(file: str, result: dict, want: dict) -> list[dict]:
    rows = []

    def row(name, got, ok, right, wish):
        rows.append({"file": file, "how": want["how"], "field": name, "got": got, "want": wish, "right": right, "state": "missing" if got is None and wish is not None else "ok" if ok else "look"})
    for name in FIELDS:
        f = result["type"] if name == "type" else result["fields"].get(name)
        got, wish = (f or {}).get("value"), want.get("vat_no" if name == "reg_no" else name)
        if name in (want.get("unclear") or []) and f:          # nobody can know it from the paper: only "a person has to look" is right
            row(name, got, bool(f["ok"]), not f["ok"], f"unclear ({wish})")
            continue
        if got is None and wish is None:
            continue
        row(name, got, bool(f and f["ok"]), same(name, got, wish), wish)
        if got is None and f and not f["ok"]:
            rows[-1]["state"] = "look"
    left = list(result["taxes"])
    for t in want.get("taxes") or []:
        g = next((x for x in left if x["rate"] == t["rate"] and t.get("name") in (None, x["name"])), None) or next((x for x in left if (x["tax"] or {}).get("value") == cents(t["tax"]) and x["rate"] not in [y["rate"] for y in want["taxes"]]), None)
        if g:
            left.remove(g)
        value = lambda c: (c or {}).get("value")          # noqa: E731
        got = (g["rate"], (value(g["base"]) or 0) - (value(g["tax"]) or 0) * g["inclusive"], value(g["tax"])) if g else None
        wish = (t["rate"], cents(t["base"] or 0) - cents(t["tax"] or 0) * bool(t.get("inclusive")), cents(t["tax"]))
        row("tax", got, bool(g and g["ok"]), got == wish, wish)
    for g in left:
        row("tax", (g["rate"], (g["base"] or {}).get("value"), (g["tax"] or {}).get("value")), g["ok"], False, None)
    bank = want.get("bank") or {}
    for k in (*ACCOUNT, "bic", "bank", "holder"):
        got = (result["bank"].get(k) or {})
        if k == "sort_code" and not got and bank.get(k) and re.sub(r"\D", "", str((result["bank"].get("bsb") or {}).get("value") or "")) == re.sub(r"\D", "", str(bank.get(k) or "-")):          # an Australian BSB that the answers call a sort code
            row("bank.sort_code", bank[k], bool(result["bank"]["bsb"].get("ok")), True, bank[k])
            continue
        if k == "bsb" and got and not bank.get(k) and re.sub(r"\D", "", str(got.get("value"))) == re.sub(r"\D", "", str(bank.get("sort_code") or "-")):
            continue
        if bank.get(k) or got:
            row(f"bank.{k}", got.get("value"), bool(got.get("ok")), same(f"bank.{k}", got.get("value"), bank.get(k)), bank.get(k))
    items = want.get("items") or []
    left = [{k: c["value"] for k, c in i["cells"].items()} | {"ok": i["ok"]} for i in result["items"]]
    for i in items:
        amount = cents(i.get("amount"))
        g = next((x for x in left if x.get("amount") == amount and plain(x.get("name"))[:4] == plain(i["name"])[:4]), None) or (next((x for x in left if x.get("amount") == amount), None) if amount is not None else None) or next((x for x in left if plain(x.get("name")) == plain(i["name"])), None)
        if g:
            left.remove(g)
        numbers = bool(g) and g.get("amount") == amount and all(v is None or g.get(k) is not None and abs(float(g[k]) - v) < 1e-6 for k, v in (("qty", None if i.get("qty") is None else float(i["qty"])), ("price", cents(i.get("price")))))
        row("item", g and (g.get("name"), g.get("qty"), g.get("price"), g.get("amount")), bool(g and g["ok"]), numbers, (i["name"], i.get("qty"), i.get("price"), i.get("amount")))
        if g:
            row("item.name", g.get("name"), bool(g["ok"]), plain(g.get("name")) == plain(i["name"]), i["name"])
    for g in left:
        row("item", (g.get("name"), g.get("qty"), g.get("price"), g.get("amount")), g["ok"], False, None)
    return rows


# ---------------------------------------------------------------- pairs and groups: the whole program, with its memory
def desk(kept: dict | None, looks: dict | None = None):
    """An empty program. read(path or name) puts one file in and returns the documents that it has become. With kept letters nothing is read from pictures; looks collects what a run with pictures saw."""
    looks = looks if looks is not None else {}
    now: dict = {}

    def load(name, raw, reader_, step=None):
        now["pages"] = [unpack(p) for p in kept["papers"][now["name"]]] if kept else pages(now["path"])[0]
        return now["pages"]

    def look(pages_):
        if now.get("for") is not pages_:
            store = kept.get("looks", {}).get(now["name"], {}) if kept else looks.setdefault(now["name"], {})
            now["for"], now["look"] = pages_, Looks(pages_, store if kept else None)
            now["look"].kept = store
        return now["look"]
    t = tray_.Tray(Path(tempfile.mkdtemp()) / "desk", reader=models.reader)

    def read(name: str, path: Path | None) -> list[dict]:
        now.update(name=name, path=path, **{"for": None})
        before = {r["id"] for r in t._rows()}
        old = page.load, page.peek, check.again
        page.load, page.peek, check.again = load, lambda ps, r: look(ps).peek, lambda ps, r: look(ps).again
        try:
            t.read(t.add(Path(name).name, path.read_bytes() if path else b"%PDF-"))
        finally:
            page.load, page.peek, check.again = old
        return [r for r in t._rows() if r["id"] not in before]
    return t, read


def finish(t, r: dict) -> list[str]:
    """What a person does: every place that is shown is right as it is; of several days or dollars one is chosen. Returns the places."""
    looks = t.looks(t.record(r))
    t.change(r["id"], {x["key"]: {"value": x["options"][0]} for x in looks if x["options"]}, [x["key"] for x in looks if not x["options"]])
    t.finish(r["id"])
    return [x["key"] for x in looks]


def member(folder: Path | None, kept: dict | None, group: str, role: str) -> tuple[str, Path | None]:
    if kept:
        return next(n for n in kept["papers"] if n.startswith(f"{group}/{role}.")), None
    path = next((folder / group).glob(f"{role}.*"))
    return f"{group}/{path.name}", path


def accounts(folder, kept, labels: dict, show: bool, looks: dict | None = None) -> dict:
    tray_.Tray.load_samples = lambda self: None
    out = {}
    for n, want in sorted(labels.items()):
        t, read = desk(kept, looks)
        for r in read(*member(folder, kept, n, "earlier")):
            finish(t, r)
        known = [b["key"] for v in t.vendors() for b in v["banks"]]
        r = read(*member(folder, kept, n, "later"))[0]
        rec = t.record(t.row(r["id"]))
        codes = [f["code"] for f in rec["findings"]]
        try:
            finish(t, t.row(r["id"]))
            blocked = False
        except AIError as e:
            blocked = e.code == "bank_open"
        out[n] = {"changed": want["changed"], "says": rec.get("account"), "stopped": blocked, "earlier_read": bool(known), "later_read": bool(r["bank"]), "asked": [x["key"] for x in t.looks(rec) if x["key"].startswith("bank")]}
        if show:
            print(n, "changed" if want["changed"] else "same", "->", rec.get("account"), "stopped" if blocked else "", "| known", known, "| now", tray_._all_accounts(rec), codes, "|", want.get("note", ""))
    changed, same = ([x for x in out.values() if x["changed"] is c] for c in (True, False))
    print(f"changed accounts: {len(changed)}   stopped {sum(x['stopped'] for x in changed)}   passed as the same account {sum(x['says'] == 'same' for x in changed)}   account of the later invoice not read, and the screen says so {sum(not x['later_read'] and x['says'] == 'unread' for x in changed)}   "
          f"taken for a new supplier or nothing known, and the screen says so {sum(x['says'] == 'first' for x in changed)}   nothing said {sum(x['says'] is None for x in changed)}")
    print(f"same accounts:    {len(same)}   wrongly stopped {sum(x['stopped'] for x in same)}   recognised as the same {sum(x['says'] == 'same' for x in same)}   not read {sum(not x['later_read'] for x in same)}   taken for a new supplier or nothing known {sum(x['says'] == 'first' for x in same)}")
    print(f"accounts read: earlier invoices {sum(x['earlier_read'] for x in out.values())}/{len(out)}   later invoices {sum(x['later_read'] for x in out.values())}/{len(out)}")
    return out


KINDS = {"match_delivered": "more_than_delivered", "match_ordered": "more_than_ordered", "match_price": "higher_price", "match_extra": "not_ordered"}


def orders(folder, kept, labels: dict, show: bool, looks: dict | None = None) -> dict:
    tray_.Tray.load_samples = lambda self: None
    out = {}
    for n, want in sorted(labels.items()):
        t, read = desk(kept, looks)
        for role in ("order", "delivery"):
            read(*member(folder, kept, n, role))
        r = read(*member(folder, kept, n, "invoice"))[0]
        rec = t.record(t.row(r["id"]))
        said = [(KINDS[f["code"]], f["params"]["name"]) for f in rec["findings"] if f["code"] in KINDS]
        left, found = list(said), []
        for d in want["differences"]:
            hit = next((x for x in left if x[0] == d["kind"] and (plain(x[1]) == plain(d["line"]) or match.alike(x[1], d["line"]) >= .6)), None)
            if hit:
                left.remove(hit)
                found.append(d)
        m = rec.get("match") or {}
        both = bool(m.get("order")) + bool(m.get("notes"))
        st = m.get("state") or {}
        fits = both == 2 and bool(st) and not (st["open"] or st["wrong"]) and st["sum"] and st["prices"]          # the green sentence at the top of the page: all lines compared, they fit
        out[n] = {"want": len(want["differences"]), "found": len(found), "wrong": len(left), "compared_with": both, "fits": fits, "lines": st.get("lines", 0), "open": st.get("open", 0), "maybe": st.get("maybe", 0)}
        if show:
            print(n, "found", [(d["kind"], d["line"]) for d in found], "| missed", [(d["kind"], d["line"]) for d in want["differences"] if d not in found], "| wrong", left, "| compared with", both, "of 2", "by the goods" if m.get("by_goods") else "", st, [x["type"] for x in t.all()], "|", want.get("note", ""))
    fit = [x for x in out.values() if not x["want"]]
    print(f"differences: {sum(x['want'] for x in out.values())}   found {sum(x['found'] for x in out.values())}   wrong ones reported {sum(x['wrong'] for x in out.values())} in {sum(x['wrong'] > 0 for x in out.values())} groups")
    print(f"groups that fit: {len(fit)}   left alone {sum(not x['wrong'] and x['compared_with'] == 2 for x in fit)}   not compared with both other documents {sum(x['compared_with'] < 2 for x in fit)}")
    print(f"what the page says: 'all lines compared, they fit' in {sum(x['fits'] for x in fit)} of the {len(fit)} groups that fit, and in {sum(x['fits'] for x in out.values() if x['want'])} of the {len(out) - len(fit)} with differences (that would be false)   "
          f"lines of the invoices {sum(x['lines'] for x in out.values())}, of these said to be not compared {sum(x['open'] for x in out.values())}, shown as probably the same {sum(x['maybe'] for x in out.values())}   missed differences in groups where the page says that something was not compared {sum(x['want'] - x['found'] for x in out.values() if not x['fits'] and (x['open'] or x['compared_with'] < 2))}")
    print(f"groups with differences: {len(out) - len(fit)}   all of them found and no wrong one {sum(x['want'] > 0 and x['found'] == x['want'] and not x['wrong'] for x in out.values())}   not compared with both other documents {sum(x['want'] > 0 and x['compared_with'] < 2 for x in out.values())}")
    return out


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("folder", type=Path)
    a.add_argument("--show", action="store_true")
    a.add_argument("--only", default="")
    a.add_argument("--json", type=Path)
    a.add_argument("--today", default="2026-12-31")
    o = a.parse_args()
    kept = json.loads(gzip.decompress(o.folder.read_bytes())) if o.folder.suffix == ".gz" else None
    labels = kept["labels"] if kept else json.loads((o.folder / "labels.json").read_text("utf-8"))
    today = date.fromisoformat(o.today)
    kind = next(iter(labels.values()))
    if "changed" in kind or "differences" in kind:
        out = (accounts if "changed" in kind else orders)(None if kept else o.folder, kept, labels, o.show)
        if o.json:
            o.json.write_text(json.dumps(out, ensure_ascii=False, indent=1), "utf-8")
        return
    rows, found, seconds, looks = [], {}, [], []
    for name, want in sorted(labels.items()):
        if o.only and o.only not in name:
            continue
        r, result, s = from_letters(name, kept["papers"][name], want, today, kept.get("looks", {}).get(name)) if kept else one(o.folder / "files" / name, want, today)
        rows += r
        found[name] = {"found": [x["code"] for x in result["findings"]], "want": want.get("problems") or []}
        seconds.append((want["how"], s))
        looks.append(sum(not f["ok"] for f in result["fields"].values()) + sum(not t["ok"] for t in result["taxes"]) + sum(not i["ok"] for i in result["items"]))
        if o.show:
            for x in r:
                if not x["right"]:
                    print(f"{name} [{x['how']}] {x['field']}: {x['state']}  got {x['got']!r}  want {x['want']!r}")
            print(f"{name} findings {found[name]['found']}  problems {found[name]['want']}")
    account = [f"bank.{k}" for k in ACCOUNT]
    groups = {"header": [x for x in rows if not x["field"].startswith(("item", "bank"))], "bank": [x for x in rows if x["field"] in account], "bank names": [x for x in rows if x["field"].startswith("bank") and x["field"] not in account], "items": [x for x in rows if x["field"] == "item"], "item names": [x for x in rows if x["field"] == "item.name"]}
    for name, part in groups.items():
        c = Counter((x["state"], x["right"]) for x in part)
        ok = c["ok", True] + c["ok", False]
        print(f"{name:10} {len(part):4} values  right {sum(x['right'] for x in part)} = {sum(x['right'] for x in part) / max(1, len(part)):.0%}   called certain {ok}, of these wrong {c['ok', False]} = {c['ok', False] / max(1, ok):.1%}   to look at {c['look', True] + c['look', False]} (wrong {c['look', False]})   not found {c['missing', False]}")
    for name in (*FIELDS, "tax"):
        part = [x for x in rows if x["field"] == name]
        print(f"   {name:10} {sum(x['right'] for x in part)}/{len(part)}   certain but wrong {sum(x['state'] == 'ok' and not x['right'] for x in part)}")
    how = Counter(x["how"].split("-")[0] for x in groups["header"])
    print("   " + "  ".join(f"{h} {sum(x['right'] for x in groups['header'] if x['how'].split('-')[0] == h)}/{n}" for h, n in how.items()))
    print(f"to look at per paper {sum(looks) / max(1, len(looks)):.1f}   papers without anything to look at {sum(n == 0 for n in looks)}/{len(looks)}   seconds per page (pictures) {sum(s for h, s in seconds if h != 'pdf') / max(1, sum(h != 'pdf' for h, _ in seconds)):.1f}")
    if o.json:
        o.json.write_text(json.dumps({"rows": rows, "findings": found}, ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    main()
