"""The record as a file that can be checked without AgentGate: the lines, and a small program that goes through the chain."""
from __future__ import annotations

import io
import json
import zipfile

from .ledger import Ledger

CHECK = '''"""python check.py   -> goes through records.jsonl and says whether every line fits the one before it. Needs only Python."""
import hashlib
import json
from pathlib import Path

prev, n = "0" * 64, 0
for text in Path(__file__).with_name("records.jsonl").read_text(encoding="utf-8").splitlines():
    r = json.loads(text)
    n += 1
    line = json.dumps([r["seq"], r["at"], r["kind"], r["request"], r["data"], r["prev"]], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if r["seq"] != n or r["prev"] != prev or hashlib.sha256(line.encode("utf-8", "surrogatepass")).hexdigest() != r["hash"]:
        raise SystemExit(f"WRONG: line {n} does not fit")
    prev = r["hash"]
print(f"OK: {n} lines, last fingerprint {prev[:16]}")
'''


def bundle(ledger: Ledger) -> bytes:
    with ledger._open() as db:
        rows = [dict(r) for r in db.execute("SELECT * FROM ledger ORDER BY seq")]
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("records.jsonl", "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
        z.writestr("check.py", CHECK)
        z.writestr("receipt.txt", Ledger.receipt(rows[-1] if rows else None) + "\n")
    return out.getvalue()
