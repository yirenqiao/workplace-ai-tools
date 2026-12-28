"""How often does the program judge the papers of a company as an independent reader does?

python scripts/quality.py <folder with files/ and labels.json> [--day 2027-01-15] [--show] [--json out.json]

labels.json: {"1-2-1-1①": {"status": "met" | "partly" | "none", "why": "..."}}
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ai_core.files import read_file  # noqa: E402

from hoshicheck import reading, specs  # noqa: E402
from hoshicheck.judge import Material  # noqa: E402

KINDS = ("met", "partly", "none")


def material(folder: Path, day: date) -> Material:
    papers = []
    for i, path in enumerate(sorted((folder / "files").rglob("*"))):
        if path.is_file():
            papers.append(reading.read(str(i), path.name, read_file(path.name, path.read_bytes())))
    return Material(papers, day)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path, nargs="+")
    p.add_argument("--day", default="2027-01-15")
    p.add_argument("--show", action="store_true")
    p.add_argument("--json", type=Path)
    a = p.parse_args()
    table, wrong, out = Counter(), [], {}
    for folder in a.folder:
        labels = json.loads((folder / "labels.json").read_text(encoding="utf-8"))
        m = material(folder, date.fromisoformat(a.day))
        for key in specs.SPECS:
            got, want = specs.judge(key, m), labels[key]["status"]
            table[want, got["status"]] += 1
            out[f"{folder.name}:{key}"] = {"want": want, "why": labels[key].get("why", ""), "files": labels[key].get("files", []), **got}
            if want != got["status"]:
                wrong.append((folder.name, key, want, got, labels[key]))
    n = sum(table.values())
    print("want \\ got   " + "  ".join(f"{k:>7}" for k in KINDS))
    for w in KINDS:
        print(f"{w:<12} " + "  ".join(f"{table[w, g]:>7}" for g in KINDS))
    same = sum(table[k, k] for k in KINDS)
    said = sum(table[w, "met"] for w in KINDS)
    print(f"same: {same}/{n} = {same / n:.0%}   'met' that is right: {table['met', 'met']}/{said}   gaps that were noticed: {sum(table[w, g] for w in KINDS[1:] for g in KINDS[1:])}/{sum(table[w, g] for w in KINDS[1:] for g in KINDS)}")
    if a.show:
        for name, key, want, got, label in wrong:
            print(f"\n[{name}] {key} want={want} got={got['status']} {got['why']} need={ {k: v for k, v in got['need'].items() if not v} }\n   label: {label.get('why', '')} {label.get('files', '')}")
            for e in got["evidence"][:4]:
                print(f"   - {e['name']}／{e['label'][:24]} [{e['need']}|{e['kind']}] {e['quote'][:110]}")
    if a.json:
        a.json.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
