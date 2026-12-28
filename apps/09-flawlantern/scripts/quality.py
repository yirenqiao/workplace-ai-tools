"""How well are alerts sorted? Compares the rules with reports whose answers are known.

    python scripts/quality.py [folder with *.json and answers.json] [--wrong]          (default: both sets in tests/reports)

real   = worth repairing, the rules say "sure" or "likely"
not    = false alarm or remark, the rules say "false" or "notice"
"unsure" is neither: a person gets it.
"""
import json
import sys
import tarfile
from collections import Counter
from pathlib import Path

from flawlantern import triage, zap

HERE = Path(__file__).resolve().parents[1] / "tests" / "reports"


def load(source: Path) -> dict[str, bytes]:
    if source.is_dir():
        return {p.name: p.read_bytes() for p in source.glob("*.json")}
    with tarfile.open(source) as t:
        return {m.name: t.extractfile(m).read() for m in t.getmembers() if m.isfile()}


def measure(files: dict[str, bytes]) -> tuple[Counter, list]:
    answers, count, wrong = json.loads(files["answers.json"]), Counter(), []
    for name, raw in sorted(files.items()):
        if name == "answers.json":
            continue
        for c in zap.read(raw)[1]:
            a, v = answers[name][f"{c.plugin}/{c.id}"], triage.judge(c)
            truth = "real" if a["label"] == "real" else "not"
            said = {"sure": "real", "likely": "real", "unsure": "unsure"}.get(v.verdict, "not")
            count[truth, said] += 1
            count[truth, "sure"] += v.verdict == "sure"
            if said != truth:
                wrong.append((name, c, a, v, said))
    return count, wrong


def show(name: str, count: Counter) -> None:
    real, other = (sum(count[t, s] for s in ("real", "unsure", "not")) for t in ("real", "not"))
    print(f"{name}: {real + other} alerts, {real} real, {other} not")
    print(f"  real ones: kept {count['real', 'real']}, left to a person {count['real', 'unsure']}, WRONGLY THROWN AWAY {count['real', 'not']}")
    print(f"  the others: taken out {count['not', 'not']}, left to a person {count['not', 'unsure']}, wrongly kept {count['not', 'real']}")
    print(f"  'proved': {count['real', 'sure'] + count['not', 'sure']}, of which right {count['real', 'sure']}")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    for source in [Path(a) for a in args] or sorted(HERE.glob("*.tar.xz")):
        count, wrong = measure(load(source))
        show(source.name, count)
        for name, c, a, v, said in wrong if "--wrong" in sys.argv else ():
            print(f"  - {name} {c.plugin}/{c.id} {c.name[:40]} | truth {a['label']}, said {v.verdict}/{v.reason} | {a['why'][:230]} | {v.quote[:120]!r}")


