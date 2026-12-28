"""Starts the converted macro on a copy of the workbook, in a process of its own, with a time limit."""
from __future__ import annotations

import ast
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
_NEVER = {"eval", "exec", "compile", "open", "input", "breakpoint", "globals", "locals", "vars", "getattr", "setattr", "delattr", "__import__", "__builtins__"}
_NO_WINDOW = {"creationflags": 0x08000000} if sys.platform == "win32" else {}


def suspicious(code: str) -> str:
    """The converter only ever writes calls of the runtime. Anything else got in through the workbook and is not started."""
    for n in ast.walk(ast.parse(code)):
        if isinstance(n, ast.Import) or isinstance(n, ast.ImportFrom) and n.module != "vba_runtime":
            return "import"
        if isinstance(n, ast.Name) and n.id in _NEVER or isinstance(n, ast.Attribute) and n.attr.startswith("_"):
            return n.id if isinstance(n, ast.Name) else n.attr
    return ""


def run(code: str, lines: dict, entry: str, book: Path, folder: Path, clock: dt.datetime | None = None, answers: list[str] = (), timeout: float = 180) -> dict:
    """{status: ok | stopped | unknown | outside | timeout, error, output, writes, passed, messages}

    entry: the name of the function in ``code``"""
    found = suspicious(code)
    if found:
        return {"status": "bug", "error": {"text": f"not started: {found}", "at": None}, "writes": [], "passed": [], "messages": [], "paints": [], "events": []}
    job, output = folder / "new_job.json", folder / "new.xlsx"
    result = folder / "new_result.json"
    for f in (output, result):
        f.unlink(missing_ok=True)
    job.write_text(json.dumps({"code": code, "lines": lines, "entry": entry, "input": str(book), "output": str(output), "result": str(result), "runtime": str(HERE), "answers": list(answers), "clock": clock.isoformat() if clock else ""}, ensure_ascii=False), "utf-8")
    try:
        done = subprocess.run([sys.executable, "-X", "utf8", str(HERE / "new_worker.py"), str(job)], cwd=folder, capture_output=True, timeout=timeout, **_NO_WINDOW)
    except subprocess.TimeoutExpired:
        return {"status": "timeout", "error": {"text": "", "at": None}, "writes": [], "passed": [], "messages": [], "paints": [], "events": []}
    if not result.exists():
        return {"status": "stopped", "error": {"text": done.stderr.decode("utf-8", "replace")[-400:], "at": None}, "writes": [], "passed": [], "messages": [], "paints": [], "events": []}
    out = json.loads(result.read_text("utf-8"))
    out["output"] = str(output)
    return out
