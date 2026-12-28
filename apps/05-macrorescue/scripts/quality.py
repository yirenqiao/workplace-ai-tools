"""How well does the conversion do on macros that were written without knowledge of it?

    python scripts/quality.py                    the 50 British macros in tests/cases/en
    python scripts/quality.py b                     only b01-b20
    python scripts/quality.py ja                    the 40 Japanese macros in tests/cases/ja
    python scripts/quality.py folder path/to/macros         another folder with macros of the same kind
    python scripts/quality.py model b04 b14             lets the chosen model write the Python itself, for comparison
    python scripts/quality.py questions B            asks the chosen model the questions of tests/questions_B.json about the samples

The last two need the home of an app with a model in it (GENBA_AI_HOME). --out file.json keeps what the model wrote.

Same means: every cell of the resulting workbook, values and formulas, is what the macro makes. Formats are counted apart.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from macrorescue import compare, convert, run_new, vba, workbook  # noqa: E402

CASES = HERE / "tests" / "cases" / "en"
REGION = {"ja": "ja-JP"}


def told(result: dict) -> str:
    return f"{'same' if result['same'] else 'DIFFERENT'}  {result['changed_same']} of {result['changed']} changed cells, {result['differ']} wrong" + (f"; {result['looks']} cells with another format" if result["looks"] else "")


def by_rules(folder: Path) -> tuple[str, bool | None, str]:
    note = json.loads((folder / "note.json").read_text("utf-8"))
    region = REGION.get(folder.parent.name, "en-GB")
    done = convert.convert([vba.parse((folder / "macro.bas").read_text("utf-8"))], entry=note["entry"], region=region)
    if note["external"]:
        found = any(p.kind == "outside" for p in done.problems)
        return folder.name, None, "touches things outside: " + ("noticed, not run" if found else "NOT NOTICED")
    answers = [d["answer"] for d in note["dialogs"] if d.get("answer")]
    with tempfile.TemporaryDirectory() as t:
        out = run_new.run(done.code, done.lines, done.names[note["entry"]], folder / "input.xlsx", Path(t), dt.datetime.fromisoformat(note["today"] + "T10:00:00"), answers)
        if out["status"] != "ok":
            return folder.name, False, f"stopped: {out['error']['text']}"
        c = compare.compare(folder / "expected.xlsx", Path(out["output"]), folder / "input.xlsx", region=region)
    return folder.name, c["same"], told(c)


def by_model(runtime, folder: Path) -> tuple[bool, str, str]:
    note = json.loads((folder / "note.json").read_text("utf-8"))
    heads = "\n".join(f"Sheet \"{s}\": headings in row {h[0]}: " + ", ".join(f"column {k} = {v}" for k, v in h.items() if k) for s, h in workbook.heads(folder / "input.xlsx").items())
    answers = [d["answer"] for d in note["dialogs"] if d.get("answer")]
    prompt = (f"Write a Python program that gives the same result as the Excel VBA macro \"{note['entry']}\" below.\n\n- Use openpyxl only. Read the workbook sys.argv[1] and save the result as sys.argv[2].\n- Today's date is {note['today']}.\n"
              f"- Ignore MsgBox. The answers to InputBox are {answers}.\n- Return only the code, in ```python ```.\n\n{heads}\n\n```vb\n{(folder / 'macro.bas').read_text('utf-8')}\n```")
    messages = [{"role": "system", "content": "You are an engineer who turns Excel VBA into Python."}, {"role": "user", "content": prompt}]
    text = "".join(e["text"] for e in runtime.stream(messages, max_tokens=3500, temperature=0) if e["type"] == "delta")
    code = re.search(r"```(?:python)?\n(.*?)```", text, re.S)
    with tempfile.TemporaryDirectory() as t:
        program, out = Path(t) / "p.py", Path(t) / "out.xlsx"
        program.write_text(code[1] if code else text, "utf-8")
        try:
            done = subprocess.run([sys.executable, "-I", str(program), str(folder / "input.xlsx"), str(out)], capture_output=True, timeout=60, cwd=t)
            error = done.stderr.decode("utf-8", "replace").strip().split("\n")[-1]
        except subprocess.TimeoutExpired:
            error = "no end after 60 s"
        if not out.exists():
            return False, "stopped: " + error[:150], text
        c = compare.compare(folder / "expected.xlsx", out, folder / "input.xlsx")
        return c["same"], told(c), text


def answered(ask, macro_id: int, q: dict) -> dict:
    """One question, the way the screen asks it. right: the answer holds every figure and name that belongs into it; what is not in the code must not get an answer."""
    began, events = time.time(), list(ask.stream(macro_id, q["question"], "en"))
    text = "".join(e["text"] for e in events if e["type"] == "delta")
    last = next((e["type"] for e in reversed(events) if e["type"] in ("checked", "not_found", "no_ai")), "nothing")
    plain = re.sub(r"(?<=\d),(?=\d{3})", "", text)
    words = [str(w).replace(",", "") for w in q["must"]]          # Mcdonald is not McDonald: a piece with a capital letter has to stand there exactly like that
    right = last == "checked" and all(w in (plain.lower() if w == w.lower() else plain) for w in words) if q["in_code"] else last == "not_found"
    return {**q, "said": text, "end": last, "right": right, "seconds": round(time.time() - began, 1), "read": [[s["heading"], s["from"], s["to"]] for e in events if e["type"] == "sources" for s in e["sources"]]}


def with_model(args: list[str], out: Path | None) -> None:
    from ai_core.core import Core
    from macrorescue.ask import Ask
    from macrorescue.shelf import Shelf
    from macrorescue.work import Work
    core, results = Core("macrorescue"), []
    core.settings.update({"engine": "local"})
    core.runtime.start(core.settings["fast_model"] or "qwen3.5-4b")
    try:
        with tempfile.TemporaryDirectory() as t:
            if args[0] == "questions":
                shelf = Shelf(Path(t))
                ask, ids = Ask(core, shelf, Work(shelf)), {m["title"]: m["id"] for m in shelf.all()}
                for q in json.loads((HERE / "tests" / f"questions_{args[1]}.json").read_text("utf-8")):
                    r = answered(ask, ids[q["macro"]], q)
                    results.append(r)
                    print(f"{r['id']}  {r['seconds']:5.1f} s  {'right' if r['right'] else 'WRONG'}  {r['end']}\n   {r['question']}\n   {r['said']}\n   ({r['answer']})", flush=True)
            else:
                for name in args[1:]:
                    began = time.time()
                    ok, told_, text = by_model(core.runtime, CASES / name)
                    results.append({"id": name, "right": ok, "result": told_, "said": text, "seconds": round(time.time() - began, 1)})
                    print(f"{name}  {results[-1]['seconds']:.0f} s  {told_}", flush=True)
    finally:
        core.close()
    print(f"\n{args[0]}: {sum(r['right'] for r in results)} of {len(results)} right")
    if out:
        out.write_text(json.dumps(results, ensure_ascii=False, indent=1), "utf-8")


def main() -> None:
    args = sys.argv[1:]
    out = Path(args.pop(args.index("--out") + 1)) if "--out" in args else None
    args = [a for a in args if a != "--out"]
    if args[:1] in (["model"], ["questions"]):
        with_model(args, out)
        return
    cases = CASES.with_name("ja") if args[:1] == ["ja"] else Path(args[1]) if args[:1] == ["folder"] else CASES
    args = args[1:] if args[:1] == ["ja"] else args[2:] if args[:1] == ["folder"] else args
    folders = sorted(p for p in cases.iterdir() if (p / "note.json").exists() and (not args or p.name[0] in args or p.name in args))
    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(by_rules, folders))
    for name, _, text in results:
        print(name, text)
    judged = [ok for _, ok, _ in results if ok is not None]
    print(f"\nrules: {sum(judged)} of {len(judged)} the same")


if __name__ == "__main__":
    main()
