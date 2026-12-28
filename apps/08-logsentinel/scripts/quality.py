"""How well does it tell the attacks that got through? Runs over the invented logs of 24 small companies, written by an AI that never saw this program.

    python scripts/quality.py [tests/logs/a.tar.xz tests/logs/b.tar.xz]

a: used while the rules were written. b: was looked at only after the rules had stood still; the numbers of that first run are in the README.
"""
from __future__ import annotations

import json
import sys
import tarfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from logsentinel import judge, read

JST = timezone(timedelta(hours=9))
KEYS = ("intruders", "found", "surely", "right_entry", "false_alarms", "steps", "steps_found", "failed_attacks", "failed_seen")


def score(archive: str | Path, talk: bool = True) -> dict:
    total = dict.fromkeys(KEYS, 0)
    with tarfile.open(archive) as tar:
        files = {m.name.removeprefix("./"): tar.extractfile(m).read() for m in tar if m.isfile()}
    labels = json.loads(files["labels.json"])
    for case in sorted(k for k in labels if k.startswith("case")):
        names, events = sorted(labels[case]["files"]), []
        for n, name in enumerate(names):
            events += read.read(n, name, files[f"{case}/{name}"], JST, 2026)[1]
        a = judge.Analysis(names, events, zone=JST)
        found, used, missed = [i for i in a.incidents if i.got in ("yes", "maybe")], set(), []
        for want in labels[case]["incidents"]:
            who, accounts, start = set(want["who"]), {x.lower() for x in want["accounts"]}, datetime.fromisoformat(want["start"])
            if want["got_in"] != "yes":
                total["failed_attacks"] += 1
                total["failed_seen"] += any(who & set(i.who) for i in a.incidents)
                continue
            total["intruders"] += 1
            total["steps"] += len(want["afterwards"])
            hit = [i for i in found if who & set(i.who) or accounts & {x.lower() for x in i.accounts} and abs(i.start - start) < timedelta(days=3)]
            if not hit:
                missed.append(want["what"])
                continue
            used |= {id(i) for i in hit}
            total["found"] += 1
            total["surely"] += any(i.got == "yes" for i in hit)
            total["right_entry"] += any(i.entry and (names[i.entry.file], i.entry.line) == (want["entry"]["file"], want["entry"]["line"]) for i in hit)
            lines = {(names[s.file], n) for i in hit for s in i.steps for n in (s.line, *s.more)}
            for step in want["afterwards"]:
                if (step["file"], step["line"]) in lines:
                    total["steps_found"] += 1
                else:
                    missed.append(f"{step['file']}:{step['line']} {step['what']}")
        wrong = [i for i in found if id(i) not in used]
        total["false_alarms"] += len(wrong)
        if talk:
            print(case, f"{len(events):,} events", "ok" if not missed and not wrong else "", *(f"\n   missed: {m}" for m in missed), *(f"\n   false alarm: {i.kind} {i.who[:3]} {i.accounts[:3]}" for i in wrong))
    return total


if __name__ == "__main__":
    here = Path(__file__).resolve().parents[1] / "tests" / "logs"
    for f in sys.argv[1:] or (here / "a.tar.xz", here / "b.tar.xz"):
        print(f, "\n ", score(f), "\n")
