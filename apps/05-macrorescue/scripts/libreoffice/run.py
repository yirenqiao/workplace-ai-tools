"""Runs a macro in LibreOffice, a VBA engine that other people wrote. For development only.

It is not offered in the application: LibreOffice 24.2 differs from VBA in places that matter for a comparison
(CInt(2.5) gives 3 instead of 2, -2 ^ 2 gives 4 instead of -4, filled-down formulas do not move their references).
"""
from __future__ import annotations

import datetime as dt
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from basic import modules_for_libreoffice

HERE = Path(__file__).resolve().parent


def run(modules, entry: str, book: Path, output: Path, clock: dt.datetime, answers=(), locale: str = "en-GB", python: str = "/usr/bin/python3") -> dict:
    """python: the Python that has the module uno"""
    with tempfile.TemporaryDirectory() as folder:
        job, result = Path(folder) / "job.json", Path(folder) / "result.json"
        job.write_text(json.dumps({"soffice": shutil.which("soffice"), "profile": str(Path(folder) / "profile"), "input": str(book.resolve()), "output": str(output.resolve()), "result": str(result),
                                   "modules": modules_for_libreoffice(modules, entry, clock), "answers": list(answers), "locale": locale}, ensure_ascii=False), "utf-8")
        subprocess.run([python, str(HERE / "lo_worker.py"), str(job)], timeout=150, check=False)
        return json.loads(result.read_text("utf-8"))
