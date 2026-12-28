"""How well are the questions of a customer found and answered? Compared with what an independent reader wrote down.

python scripts/quality.py tests/companies/a1 tests/companies/a2 [--day 2026-12-14] [--show]
python scripts/quality.py ... --model qwen3.5-4b --keep read.json [--form 1 or a part of the name] [--minutes 280]
    lets a model read again what the rules did not answer completely, and word an answer from what was found. Run it again to go on.

A folder holds files/, questionnaires/ and gold.json: {"<questionnaire>": {"questions": [{"at", "answer", "comment", "question", "status": "full" | "partly" | "no" | "none", "files", "quote"}]}}
"""
from __future__ import annotations

import argparse
import io
import json
import re
import sys
import time
import zipfile
from collections import Counter
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ai_core.files import read_file  # noqa: E402

from hoshicheck import asked, forms, reading  # noqa: E402
from hoshicheck.judge import Material  # noqa: E402

DAY = date(2026, 12, 14)
KINDS = ("full", "partly", "no", "none")
STATUS = {"met": "full", "partly": "partly", "no": "no", "none": "none"}
TEXT = "Yes <&> \"checked\", fine\nsecond line"


def material(folder: Path, day: date = DAY) -> Material:
    return Material([reading.read(str(i), p.name, read_file(p.name, p.read_bytes())) for i, p in enumerate(sorted((folder / "files").iterdir()))], day)


def answers(folder: Path, day: date = DAY) -> list[dict]:
    """One row for each question of the reader: what was expected, whether the question was found, and what the program says."""
    m, judged, out = material(folder, day), {}, []
    finder = asked.Finder(m)
    for name, sheet in json.loads((folder / "gold.json").read_text("utf-8")).items():
        seen = {x["at"]: x for x in forms.read(name, (folder / "questionnaires" / name).read_bytes())["items"]}
        for q in sheet["questions"]:
            x, about = seen.get(q["at"]), asked.understand(q["question"])
            found = asked.answer(q["question"], about, m, finder, judged)
            out.append({**q, "company": folder.name, "form": name, "seen": bool(x) and x["answer"] == q["answer"] and (x["comment"] or "") == (q["comment"] or ""), "topic": about["topic"], "found": found, "got": STATUS[found["status"]],
                        "right_file": bool({e["name"] for e in found["evidence"]} & set(q["files"])), "shown_file": bool({e["name"] for e in [*found["evidence"], *found["near"]]} & set(q["files"]))})
    return out


def figures(rows: list[dict]) -> dict:
    yes, proof = [r for r in rows if r["got"] == "full"], [r for r in rows if r["files"]]
    return {"questions": len(rows), "found": sum(r["seen"] for r in rows), "exact": sum(r["got"] == r["status"] for r in rows), "yes_or_not": sum((r["got"] == "full") == (r["status"] == "full") for r in rows),
            "said_yes": len(yes), "wrongly_yes": sum(r["status"] != "full" for r in yes), "with_file": len(proof), "right_file": sum(r["right_file"] for r in proof), "shown_file": sum(r["shown_file"] for r in proof)}


def untouched(name: str, raw: bytes) -> tuple[int, int, list]:
    """(answers written, of them read back, what else changed): every other cell and every other part of the file must be as before."""
    one = forms.read(name, raw)
    places = {x[k] for x in one["items"] for k in ("answer", "comment") if x[k]}
    new = forms.write(name, raw, dict.fromkeys(places, TEXT))
    old, now, same = forms.grids(name, raw), forms.grids(name, new), lambda t: re.sub(r"\s+", " ", t)
    other, back = [], 0
    for a, b in zip(old, now, strict=True):
        for r in range(len(a.rows)):
            for c in range(len(a.rows[r])):
                if forms.place(name, a.name, r, c) in places:
                    back += same(b.cell(r, c)) == same(TEXT)
                elif a.cell(r, c) != b.cell(r, c):
                    other.append(forms.place(name, a.name, r, c))
    if not name.lower().endswith(".csv"):
        a, b = zipfile.ZipFile(io.BytesIO(raw)), zipfile.ZipFile(io.BytesIO(new))
        other += sorted(set(a.namelist()) ^ set(b.namelist()))
        other += [n for n in a.namelist() if n in b.namelist() and a.read(n) != b.read(n) and not re.fullmatch(r"xl/worksheets/sheet\d+\.xml|xl/workbook\.xml|word/document\.xml", n)]
    return len(places), back, other


def with_model(folders: list[Path], day: date, model: str, keep: Path, form: str, minutes: float, word: bool, first: int = 1) -> None:
    """The model reads every question. What it shows is kept, so that a run can be cut into pieces."""
    from ai_core.core import Core
    from ai_core.errors import AIError

    from hoshicheck.ai import Ask
    from hoshicheck.desk import Desk
    done = json.loads(keep.read_text("utf-8")) if keep.is_file() else {}
    core, desk = Core("hoshicheck"), Desk()
    core.runtime.start(model)
    end = time.monotonic() + minutes * 60
    try:
        ask = Ask(core, desk)
        for folder in folders:
            names = {p["name"]: p["id"] for p in desk.projects()}
            pid = names.get(folder.name) or desk.new_project(folder.name)["id"]
            if folder.name not in names:
                desk.change_project(pid, {"base": day.isoformat()})
                for path in sorted((folder / "files").iterdir()):
                    desk.add_paper(pid, path.name, path.read_bytes())
                for path in sorted((folder / "questionnaires").iterdir()):
                    desk.add_form(pid, path.name, path.read_bytes())
            files = [f for f in desk.forms(pid) if f["kind"] == "file"]
            for f in [files[int(form) - 1]] if form.isdigit() else [f for f in files if form in f["name"]]:
                for x, g in zip(desk.items(f["id"]), desk.findings(f["id"])):
                    key = f"{folder.name}|{f['name']}|{x['at']}"
                    if key in done or x["n"] + 1 < first:
                        continue
                    if time.monotonic() > end:
                        print("time is up, run it again to go on:", len(done), "read")
                        return
                    began = time.monotonic()
                    hint = ask.read(f["id"], x["n"], local_only=True)
                    done[key] = {"quotes": hint["quotes"], "missing": hint["missing"], "dropped": hint["dropped"], "answer": hint["answer"], "passages": [h["name"] for h in ask.passages(desk.material(pid), x["text"], g)], "seconds": round(time.monotonic() - began, 1)}
                    if word:
                        began = time.monotonic()
                        try:
                            events = list(ask.word(f["id"], x["n"]))
                        except AIError:          # nothing was found that could be put into words
                            events = []
                    if word and events:
                        done[key]["worded"] = {"text": "".join(e["text"] for e in events if e["type"] == "delta"), "unknown_numbers": [n["number"] for n in events[-1].get("unknown_numbers", [])], "strong": events[-1].get("strong", []), "seconds": round(time.monotonic() - began, 1)}
                    keep.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")
        print("all read:", len(done))
    finally:
        core.close()


def report_model(folders: list[Path], day: date, rows: list[dict], done: dict) -> list[dict]:
    """The same rows with the model added, as the program shows them when the AI has read the papers."""
    out = []
    for folder in folders:
        m = material(folder, day)
        ids = {p.name: p.id for p in m.papers}
        for r in rows:
            if r["company"] == folder.name and (hint := done.get(f"{r['company']}|{r['form']}|{r['at']}")):
                found = asked.with_model(r["found"], {**hint, "quotes": [{"label": "", **q, "doc_id": ids[q["name"]]} for q in hint["quotes"]]}, m)
                named = {e["name"] for e in found["evidence"]} | {q["name"] for q in hint["quotes"]}
                out.append({**r, "found": found, "got": STATUS[found["status"]], "right_file": bool(named & set(r["files"])), "shown_file": bool((named | {e["name"] for e in found["near"]}) & set(r["files"])), "hint": hint})
    if out:
        hints = [r["hint"] for r in out]
        print(f"read by the model: {len(out)} questions, {sum(h['seconds'] for h in hints) / len(hints):.0f} s each; sentences that stand in no paper, not shown: {sum(h['dropped'] for h in hints)}; right paper among the passages it was given: {sum(bool(set(r['hint'].get('passages', [])) & set(r['files'])) for r in out if r['files'])}/{sum(bool(r['files']) for r in out)}")
        if worded := [h["worded"] for h in hints if "worded" in h]:
            print(f"answers worded by the model: {len(worded)}, {sum(w['seconds'] for w in worded) / len(worded):.0f} s each; pointed out on the screen: a number that stands in no source {sum(bool(w['unknown_numbers']) for w in worded)}, words that go further than the papers {sum(bool(w['strong']) for w in worded)}")
    return out


def table(title: str, rows: list[dict], folders: list[Path]) -> None:
    count = Counter((r["status"], r["got"]) for r in rows)
    print(f"\n{title}\nreader \\ program  " + " ".join(f"{k:>7}" for k in KINDS))
    for want in KINDS:
        print(f"{want:<17} " + " ".join(f"{count[want, got]:>7}" for got in KINDS))
    for name, part in [*((f.name, [r for r in rows if r["company"] == f.name]) for f in folders), ("all", rows)]:
        if part:
            f = figures(part)
            print(f"{name}: questions found {f['found']}/{f['questions']}, same status {f['exact']}/{f['questions']} = {f['exact'] / f['questions']:.0%}, yes or not yes {f['yes_or_not']}/{f['questions']} = {f['yes_or_not'] / f['questions']:.0%}, wrongly yes {f['wrongly_yes']} of {f['said_yes']}, "
                  f"right file {f['right_file']}/{f['with_file']} = {f['right_file'] / max(1, f['with_file']):.0%}, with the closest passages {f['shown_file']}/{f['with_file']} = {f['shown_file'] / max(1, f['with_file']):.0%}")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path, nargs="+")
    p.add_argument("--day", type=date.fromisoformat, default=DAY)
    p.add_argument("--show", action="store_true")
    p.add_argument("--model")
    p.add_argument("--keep", type=Path, nargs="*", default=[], help="what the model said; a run with --model adds to the first file")
    p.add_argument("--form", default="")
    p.add_argument("--first", type=int, default=1, help="begin with this question of the questionnaire")
    p.add_argument("--word", action="store_true", help="let the model word the answers as well")
    p.add_argument("--minutes", type=float, default=280)
    a = p.parse_args()
    if a.model:
        with_model(a.folder, a.day, a.model, a.keep[0], a.form, a.minutes, a.word, a.first)
    rows = [r for folder in a.folder for r in answers(folder, a.day)]
    table("without AI", rows, a.folder)
    if a.keep:
        done = {k: v for p_ in a.keep for k, v in (json.loads(p_.read_text("utf-8")) if p_.is_file() else {}).items()}
        rows = report_model(a.folder, a.day, rows, done)
        table("with AI", rows, a.folder)
    for folder in a.folder:
        for path in sorted((folder / "questionnaires").iterdir()):
            wrote, back, other = untouched(path.name, path.read_bytes())
            print(f"{folder.name}/{path.name}: {back} of {wrote} cells written and read back, changed elsewhere: {other or 'nothing'}")
    for r in rows if a.show else ():
        if r["got"] != r["status"]:
            print(f"\n[{r['company']}] {r['question']}\n   reader: {r['status']} {r['files']} {r['quote'][:140]!r}\n   program: {r['got']} ({r['topic'] or 'search'}) {r['found']['why']}")
            for e in r["found"]["evidence"][:3]:
                print(f"   - {e['name']}, {e['label'][:30]}: {e['quote'][:140]}")


if __name__ == "__main__":
    main()
