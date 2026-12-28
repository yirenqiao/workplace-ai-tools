"""The result files of pc_check.ps1: one small JSON file per PC."""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

from ai_core.errors import AIError

HERE = Path(__file__).resolve().parent / "pc"
_TEXT = {"name": 60, "maker": 80, "model": 80, "os": 80, "os_version": 20, "os_build": 30, "av": 80}
_FLAG = ("server", "firewall_on", "inbound_block", "guest_off", "autorun_off", "auto_update", "user_is_admin", "encrypted", "av_on", "av_realtime", "web_protection")
_NUMBER = ("min_password", "lockout_threshold", "av_signature_age", "scan_age", "admins")


def parse(raw: bytes) -> dict:
    """Only the known fields are taken over, with their types checked: the file may come from any PC. None = the PC could not say."""
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise AIError("pc_unknown") from exc
    if not isinstance(data, dict) or data.get("format") != "answerlantern-pc-1" or not str(data.get("name", "")).strip():
        raise AIError("pc_unknown")
    out: dict = {k: re.sub(r"[\x00-\x1f|]", " ", str(data.get(k) or ""))[:n].strip() for k, n in _TEXT.items()}
    out.update({k: data[k] if isinstance(data.get(k), bool) else None for k in _FLAG})
    out.update({k: data[k] if isinstance(data.get(k), int) and not isinstance(data.get(k), bool) and 0 <= data[k] < 1_000_000 else None for k in _NUMBER})
    for k in ("checked", "last_update"):
        try:
            out[k] = date.fromisoformat(str(data.get(k, ""))[:10]).isoformat()
        except ValueError:
            out[k] = ""
    if not out["checked"]:
        raise AIError("pc_unknown")
    return out


def available() -> bool:
    return sys.platform == "win32"


def this_pc() -> bytes:
    """Runs the check on the PC on which this program runs. Reading only."""
    if not available():
        raise AIError("pc_windows_only")
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "pc.json"
        try:
            subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(HERE / "pc_check.ps1"), "-Out", str(out)], check=False, capture_output=True, timeout=120,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise AIError("pc_failed") from exc
        if not out.is_file():
            raise AIError("pc_failed")
        return out.read_bytes()
