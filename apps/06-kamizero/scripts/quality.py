"""Compares what KamiZero reads with the right answers of a folder: files/ and labels.json.

    python scripts/quality.py <folder> [--show] [--json out.json]
    python scripts/quality.py tests/papers/b.json.gz          (the letters as they were read, without pictures and without models)
The number that matters most: of the values that were called certain, how many are wrong?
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
import unicodedata
from collections import Counter
from datetime import date
from pathlib import Path

from PIL import Image

sys.path[:0] = [str(Path(__file__).resolve().parents[1])]
from kamizero import check, fields, models, ocr, page  # noqa: E402

FIELDS = ("type", "issuer", "reg_no", "number", "date", "due", "recipient", "total")
_reader = None


def reader():
    global _reader
    _reader = _reader or models.reader()
    return _reader


def pages(path: Path):
    """Reading the letters takes seconds, the rules take milliseconds: the letters are kept until page.py or ocr.py changes."""
    raw = path.read_bytes()
    key = hashlib.sha256(raw + Path(page.__file__).read_bytes() + Path(ocr.__file__).read_bytes()).hexdigest()[:24]
    kept = Path(os.environ.get("KAMIZERO_CACHE", tempfile.gettempdir())) / f"kamizero-{key}.pickle"
    if kept.exists():
        return pickle.loads(kept.read_bytes())
    t = time.time()
    out = (page.load(path.name, raw, reader()), 0)
    out = (out[0], (time.time() - t) / len(out[0]))
    kept.write_bytes(pickle.dumps(out))
    return out


def plain(v) -> str:
    if v is None:
        return ""
    t = unicodedata.normalize("NFKC", str(v)).replace("㈱", "(株)")
    return re.sub(r"[\s・ー\-‐—–]", "", t.replace("株式会社", "(株)").replace("有限会社", "(有)")).lower()


def same(name: str, got, want) -> bool:
    if name == "total":
        return got is not None and want is not None and int(got) == int(want)
    if name == "reg_no":
        return (got or "") == unicodedata.normalize("NFKC", want or "")
    return plain(got) == plain(want)


def unpack(p: dict) -> page.Page:
    """A page from scripts/keep_letters.py: only the size of the picture is known."""
    lines = [ocr.Line(t, s, tuple(b), [ocr.Char(c, u, [(o, q) for o, q in other], x) for c, u, x, other in chars]) for t, s, b, chars in p["lines"]]
    return page.Page(Image.new("1", (p["w"], p["h"])), lines, p["source"], p["turned"], p["seals"])


def one(path: Path, want: dict, today: date) -> tuple[list, dict, float]:
    ps, seconds = pages(path)
    result = check.judge(fields.extract(ps, page.peek(ps, reader())), check.again(ps, reader()), today, {n: p.seals or [] for n, p in enumerate(ps)})
    return grade(path.name, result, want), result, seconds


def from_letters(name: str, kept: list, want: dict, today: date) -> tuple[list, dict, float]:
    ps = [unpack(p) for p in kept]
    result = check.judge(fields.extract(ps), None, today, {n: p.seals or [] for n, p in enumerate(ps)})
    return grade(name, result, want), result, 0.


def grade(file: str, result: dict, want: dict) -> list[dict]:
    rows = []

    def row(name, got, ok, right, wish):
        rows.append({"file": file, "how": want["how"], "field": name, "got": got, "want": wish, "right": right, "state": "missing" if got is None and wish is not None else "ok" if ok else "look"})
    for name in FIELDS:
        f = result["type"] if name == "type" else result["fields"].get(name)
        got, wish = (f or {}).get("value"), want.get(name)
        if got is None and wish is None:
            continue
        row(name, got, bool(f and f["ok"]), same(name, got, wish), wish)
        if got is None and f and not f["ok"]:
            rows[-1]["state"] = "look"
    taxes = {(t["rate"]): t for t in result["taxes"]}
    for t in want.get("taxes") or []:
        if not t.get("rate"):
            continue
        g = taxes.pop(t["rate"], None)
        got = (g["base"] or {}).get("value") if g else None, (g["tax"] or {}).get("value") if g else None
        row(f"tax{t['rate']}", got if g else None, bool(g and g["ok"]), got == (t["base"], t["tax"]), (t["base"], t["tax"]))
    for r, g in taxes.items():
        row(f"tax{r}", (r, (g["base"] or {}).get("value")), g["ok"], False, None)
    bank = want.get("bank") or {}
    for k in ("number", "bank", "branch"):
        got = (result["bank"].get(k) or {})
        if bank.get(k) or got:
            row(f"bank.{k}", got.get("value"), bool(got.get("ok")), plain(got.get("value")) == plain(bank.get(k)), bank.get(k))
    items = want.get("items") or []
    got = [{k: c["value"] for k, c in i["cells"].items()} | {"ok": i["ok"]} for i in result["items"]]
    left = list(got)
    for i in items:
        g = next((x for x in left if x.get("amount") == i.get("amount") and plain(x.get("name"))[:3] == plain(i["name"])[:3]), None) or next((x for x in left if x.get("amount") == i.get("amount")), None)
        if g is None:
            g = next((x for x in left if plain(x.get("name")) == plain(i["name"])), None)
        if g:
            left.remove(g)
        numbers = bool(g) and g.get("amount") == i.get("amount") and all(i.get(k) is None or g.get(k) == i.get(k) for k in ("qty", "price"))
        row("item", g and (g.get("name"), g.get("qty"), g.get("price"), g.get("amount")), bool(g and g["ok"]), numbers, (i["name"], i.get("qty"), i.get("price"), i.get("amount")))
        if g:
            row("item.name", g.get("name"), bool(g["ok"]), plain(re.sub(r"[※*＊]|\(軽\)", "", g.get("name") or "")) == plain(re.sub(r"[※*＊]|\(軽\)", "", i["name"])), i["name"])
    for g in left:
        row("item", (g.get("name"), g.get("qty"), g.get("price"), g.get("amount")), g["ok"], False, None)
    return rows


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
    rows, found, seconds, looks = [], {}, [], []
    for name, want in sorted(labels.items()):
        if o.only and o.only not in name:
            continue
        r, result, s = from_letters(name, kept["papers"][name], want, today) if kept else one(o.folder / "files" / name, want, today)
        rows += r
        found[name] = {"found": [x["code"] for x in result["findings"]], "want": want.get("problems", [])}
        seconds.append((want["how"], s))
        looks.append(sum(not f["ok"] for f in result["fields"].values()) + sum(not t["ok"] for t in result["taxes"]) + sum(not i["ok"] for i in result["items"]))
        if o.show:
            for x in r:
                if not x["right"]:
                    print(f"{name} [{x['how']}] {x['field']}: {x['state']}  got {x['got']!r}  want {x['want']!r}")
            print(f"{name} findings {found[name]['found']}  problems {found[name]['want']}")
    groups = {"header": [x for x in rows if not x["field"].startswith(("item", "bank"))], "bank": [x for x in rows if x["field"].startswith("bank")], "items": [x for x in rows if x["field"] == "item"], "item names": [x for x in rows if x["field"] == "item.name"]}
    for name, part in groups.items():
        c = Counter((x["state"], x["right"]) for x in part)
        ok = c["ok", True] + c["ok", False]
        print(f"{name:10} {len(part):4} values  right {sum(x['right'] for x in part)} = {sum(x['right'] for x in part) / max(1, len(part)):.0%}   called certain {ok}, of these wrong {c['ok', False]} = {c['ok', False] / max(1, ok):.1%}   to look at {c['look', True] + c['look', False]} (wrong {c['look', False]})   not found {c['missing', False]}")
    for name in FIELDS + ("tax10", "tax8"):
        part = [x for x in rows if x["field"] == name]
        print(f"   {name:10} {sum(x['right'] for x in part)}/{len(part)}   certain but wrong {sum(x['state'] == 'ok' and not x['right'] for x in part)}")
    how = Counter(x["how"].split("-")[0] for x in groups["header"])
    print("   " + "  ".join(f"{h} {sum(x['right'] for x in groups['header'] if x['how'].split('-')[0] == h)}/{n}" for h, n in how.items()))
    print(f"to look at per paper {sum(looks) / max(1, len(looks)):.1f}   papers without anything to look at {sum(n == 0 for n in looks)}/{len(looks)}   seconds per page (pictures) {sum(s for h, s in seconds if h != 'pdf') / max(1, sum(h != 'pdf' for h, _ in seconds)):.1f}")
    if o.json:
        o.json.write_text(json.dumps({"rows": rows, "findings": found}, ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    main()
