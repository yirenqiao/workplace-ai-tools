"""How well does the conversion do on macros that were written without knowledge of it?

    python scripts/quality.py                    the 40 British macros in tests/cases/en
    python scripts/quality.py b                     only b01-b20
    python scripts/quality.py ja                    the 40 Japanese macros in tests/cases/ja
    python scripts/quality.py folder path/to/macros         another folder with macros of the same kind
    python scripts/quality.py model http://127.0.0.1:8099 b04 b14     lets a model (llama-server) write the Python itself, for comparison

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
import urllib.request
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


def by_model(address: str, folder: Path) -> tuple[bool, str]:
    note = json.loads((folder / "note.json").read_text("utf-8"))
    heads = "\n".join(f"Sheet \"{s}\": headings in row {h[0]}: " + ", ".join(f"column {k} = {v}" for k, v in h.items() if k) for s, h in workbook.heads(folder / "input.xlsx").items())
    answers = [d["answer"] for d in note["dialogs"] if d.get("answer")]
    prompt = (f"Write a Python program that gives the same result as the Excel VBA macro \"{note['entry']}\" below.\n\n- Use openpyxl only. Read the workbook sys.argv[1] and save the result as sys.argv[2].\n- Today's date is {note['today']}.\n"
              f"- Ignore MsgBox. The answers to InputBox are {answers}.\n- Return only the code, in ```python ```.\n\n{heads}\n\n```vb\n{(folder / 'macro.bas').read_text('utf-8')}\n```")
    body = {"messages": [{"role": "system", "content": "You are an engineer who turns Excel VBA into Python."}, {"role": "user", "content": prompt}], "temperature": 0, "max_tokens": 3500, "chat_template_kwargs": {"enable_thinking": False}}
    request = urllib.request.Request(address + "/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"})
    text = json.load(urllib.request.urlopen(request, timeout=1500))["choices"][0]["message"]["content"]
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
            return False, "stopped: " + error[:150]
        c = compare.compare(folder / "expected.xlsx", out, folder / "input.xlsx")
        return c["same"], told(c)


def main() -> None:
    args = sys.argv[1:]
    if args[:1] == ["model"]:
        right = n = 0
        for name in args[2:]:
            began = time.time()
            ok, text = by_model(args[1], CASES / name)
            right, n = right + ok, n + 1
            print(f"{name}  {time.time() - began:4.0f} s  {text}", flush=True)
        print(f"\nmodel: {right} of {n} the same")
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
