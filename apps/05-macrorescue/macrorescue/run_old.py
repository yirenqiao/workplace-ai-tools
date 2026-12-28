"""Runs the old macro in the Excel of this PC. Without Excel the person hands in the file that was saved after the run.

A macro from an unknown author is only started when every single command in it is known to stay inside the workbook.
That is a list of what is allowed, not of what is forbidden: anything the converter does not know keeps it from running
(see Work.run). LibreOffice is not used: it differs from VBA in places that matter, see scripts/libreoffice/run.py.
"""
from __future__ import annotations

import functools
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
_NO_WINDOW = {"creationflags": 0x08000000} if sys.platform == "win32" else {}


@functools.lru_cache(maxsize=1)
def excel() -> bool:
    if sys.platform != "win32":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "Excel.Application\\CLSID"):
            return True
    except OSError:
        return False


def with_excel(entry: str, module: str, book: Path, folder: Path, timeout: float = 300) -> dict:
    """The real one. Excel is shown, so that the person can answer its message boxes."""
    output, result = folder / "old.xlsx", folder / "old_result.json"
    for f in (output, result):
        f.unlink(missing_ok=True)
    job = folder / "old_job.json"
    job.write_text(json.dumps({"input": str(book), "output": str(output), "result": str(result), "macro": f"{module}.{entry}"}, ensure_ascii=False), "utf-8")
    try:
        subprocess.run([sys.executable, "-X", "utf8", str(HERE / "excel_worker.py"), str(job)], cwd=folder, capture_output=True, timeout=timeout, **_NO_WINDOW)
    except subprocess.TimeoutExpired:
        return {"status": "timeout", "error": ""}
    if not result.exists():
        return {"status": "failed", "error": ""}
    return {**json.loads(result.read_text("utf-8")), "output": str(output)}
